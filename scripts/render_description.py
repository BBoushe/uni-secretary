#!/usr/bin/env python3
"""Fill the Todoist description of every create op in a run file.

Usage:
    python3 scripts/render_description.py <run-file> [--readme SECTION=PATH ...]

The description layout lives here and nowhere else, so the model never writes
it. validate_config.py rebuilds the text with render(op) and compares it with
the stored description. Every create op is re-rendered on each run, so running
the script twice changes nothing.

A derived Submit (a create op without parent_key or about whose content starts
with "Submit ") gets its about first: "Upload <assignment>", then the Submission
and Late policy values of its section's README when --readme SECTION=PATH gives
that README (repeat it for each unit section in the run). The about is cut to
160 characters. It is stored in the run file, so render(op) still matches it.
A stored about of that derived form is rebuilt on a later run that gives the
README, so a Submission or Late policy value added since then reaches the ticket.
Any other about is left as it is.

render(op) is the pure function: it returns the text for one op. It raises
ValueError when a create op without parent_key has no about or no created_on.

A create op with parent_key is a resource sub-task (task-policy section 4). Its
description is exactly two lines, with no about and no provenance block:

    key: <key>
    source: <source>

Every other create op uses this layout (the channel part only when the op has
one, the due part only when it has a due date):

    <about>
    📄 <source>[ · 🕐 <due as YYYY-MM-DD or YYYY-MM-DD HH:MM>][ · <channel>]

    key: <key>
    source: <source>
    ---
    <created_on>: created (source: <source>)

Exit codes: 0 ok (prints "rendered N"), 1 an op cannot be rendered (a message
per op on stdout; nothing written), 2 unreadable run file or README, or usage
error.
"""

import argparse
import json
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from _common import ReadError, load_json_object, write_atomic  # noqa: E402
from readme_check import field_value  # noqa: E402

LINE_BREAKS = re.compile(r"[\r\n]+")
ABOUT_LIMIT = 160


class UsageError(Exception):
    """The run file cannot be read or is not a JSON object. Exit code 2."""


def clean(value):
    """Free text on one line. Line breaks would forge layout lines such as 'key:'."""
    return LINE_BREAKS.sub(" ", str(value)).strip()


def format_due(value):
    """'2026-11-09T23:59' becomes '2026-11-09 23:59'. A date stays as it is."""
    if not value:
        return ""
    return clean(value).replace("T", " ", 1)


def render(op):
    """The description text for one create op.

    Raises ValueError when a create op without parent_key has no about or no
    created_on, and KeyError when key or source is missing (the schema requires both).
    """
    source = clean(op["source"])
    if op.get("parent_key"):
        return f"key: {op['key']}\nsource: {source}"

    if not op.get("about"):
        raise ValueError("about is required for a create op without parent_key")
    if not op.get("created_on"):
        raise ValueError("created_on is required for a create op")

    lines = [clean(op["about"])]
    where = f"📄 {source}"
    due = format_due(op.get("due"))
    if due:
        where += f" · 🕐 {due}"
    if op.get("channel"):
        where += f" · {clean(op['channel'])}"
    lines.append(where)

    lines += ["", f"key: {op['key']}", f"source: {source}", "---"]

    lines.append(f"{clean(op['created_on'])}: created (source: {source})")
    return "\n".join(lines)


def derived_about(op, readme=None):
    """The about of a Submit ticket that has none: 'Upload <assignment>', then the README's
    Submission and Late policy values when it has them."""
    about = f"Upload {clean(op['content'][len('Submit '):])}"
    if readme is not None:
        submission = field_value(readme, "Recurring rules", "Submission")
        late = field_value(readme, "Recurring rules", "Late policy")
        if submission:
            about += f": {submission}"
        if late:
            about += f"; late: {late}"
    about = clean(about)
    return about if len(about) <= ABOUT_LIMIT else about[:ABOUT_LIMIT - 1] + "…"


def is_derived(op):
    """True when the op's about is one derived_about built: 'Upload <assignment>' alone, or
    followed by the Submission (': ') or Late policy ('; late: ') part."""
    base = f"Upload {clean(op['content'][len('Submit '):])}"
    about = str(op.get("about", ""))
    return about == base or about.startswith((base + ": ", base + "; late: "))


def readme_spec(value):
    """'SECTION=PATH' becomes (SECTION, text of the README at PATH)."""
    section, sep, path = value.partition("=")
    if not sep or not section or not path:
        raise argparse.ArgumentTypeError(f"expected SECTION=PATH, got {value!r}")
    try:
        with open(path, encoding="utf-8") as handle:
            return section, handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise argparse.ArgumentTypeError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")


def load_run(path):
    try:
        return load_json_object(path)
    except ReadError as exc:
        raise UsageError(str(exc))


def write_run(run, path):
    """Write atomically, keeping the file's permissions."""
    write_atomic(path, json.dumps(run, ensure_ascii=False, indent=2) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Render the Todoist description of every create op.",
        epilog="Exit codes: 0 ok, 1 an op cannot be rendered (nothing written), 2 usage or read error.",
    )
    parser.add_argument("run_file", help="path to the run file")
    parser.add_argument("--readme", type=readme_spec, action="append", default=[], metavar="SECTION=PATH",
                        help="the unit README of a section, for the Submit tickets (repeatable)")
    args = parser.parse_args(argv)
    readmes = dict(args.readme)

    try:
        run = load_run(args.run_file)
    except UsageError as exc:
        sys.stderr.write(f"render_description.py: {exc}\n")
        return 2

    problems = []
    rendered = 0
    todoist_ops = run.get("todoist_ops")
    for index, op in enumerate(todoist_ops if isinstance(todoist_ops, list) else []):
        if not isinstance(op, dict) or op.get("op") != "create":
            continue
        if not op.get("parent_key") and str(op.get("content", "")).startswith("Submit "):
            readme = readmes.get(op.get("section"))
            # A derived about is rebuilt when a README is given, so a later README answer reaches it.
            if not op.get("about") or (readme is not None and is_derived(op)):
                op["about"] = derived_about(op, readme)
        try:
            text = render(op)
        except (KeyError, ValueError) as exc:
            problems.append(f"error: todoist_ops[{index}]: cannot render ({exc})")
            continue
        op["description"] = text
        rendered += 1

    if problems:
        for line in problems:
            print(line)
        return 1

    try:
        write_run(run, args.run_file)
    except OSError as exc:
        sys.stderr.write(f"render_description.py: cannot write {args.run_file}: {exc.strerror or exc}\n")
        return 2

    print(f"rendered {rendered}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
