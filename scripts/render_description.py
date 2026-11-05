#!/usr/bin/env python3
"""Fill the Todoist description of every create op in a run file.

Usage:
    python3 scripts/render_description.py <run-file>

The description layout lives here and nowhere else, so the model never writes
it. validate_config.py rebuilds the text with render(op) and compares it with
the stored description. Every create op is re-rendered on each run, so running
the script twice changes nothing.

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
per op on stdout; nothing written), 2 unreadable run file or usage error.
"""

import argparse
import json
import os
import re
import stat
import sys
import tempfile

LINE_BREAKS = re.compile(r"[\r\n]+")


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


def load_run(path):
    try:
        with open(path, encoding="utf-8") as handle:
            run = json.load(handle)
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise UsageError(f"{path} is not valid JSON: {exc}")
    if not isinstance(run, dict):
        raise UsageError(f"{path} must contain a JSON object")
    return run


def write_run(run, path):
    """Write atomically, keeping the file's permissions."""
    directory = os.path.dirname(os.path.abspath(path))
    mode = stat.S_IMODE(os.stat(path).st_mode)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".secretary-run-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(run, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.lexists(tmp_path):
            os.unlink(tmp_path)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Render the Todoist description of create ops that have an action.",
        epilog="Exit codes: 0 ok, 1 an op cannot be rendered (nothing written), 2 usage or read error.",
    )
    parser.add_argument("run_file", help="path to the run file")
    args = parser.parse_args(argv)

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
