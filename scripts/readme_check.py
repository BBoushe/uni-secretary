#!/usr/bin/env python3
"""Check a course README against the structured template.

Usage:
    python3 scripts/readme_check.py <README.md> [--json]

Required fields (reference/templates/course-README.md):
    ## Facts              Full name, Professor(s), Platform, Assessment
    ## Recurring rules    Deliverables, Group work, Submission

A field is missing when it is absent, empty, "-", or still holds a template
placeholder. "unknown" is a filled value, but the script reports it on its own
line ("unknown: <field>"), so help and the daily brief can nudge once a week.

The Group work value should start with a keyword: group, individual, split or
unknown, then free text ("split — everyone does the lab, the group uploads one
PDF"). The script prints "work: <keyword>", or "work: unknown" when the value
does not start with one. This does not affect completeness. A placeholder is a whole value that is a single <...> (for example
<names>) or that starts with <e.g. . Other angle brackets are ordinary text, so
"exam (<= 90 min) and <5 students>" is a real value, and an angle-bracket
address with an @ is a value too. "none" is an accepted value. HTML comments are
ignored.

A field whose value is empty on its own line takes the indented or bullet lines
under it as its value (up to a blank line or the next field).

A README with no "## Facts" heading (the old template) reports all five fields
missing.

The first stdout line is "state: <state>":
    missing    no required field is filled (also: file missing or unreadable)
    template   every required field still holds its template placeholder
    partial    some required fields are filled
    complete   every required field is filled

A "work: <keyword>" line follows the state line. Then one "missing: <field>" line
per missing field, one "unknown: <field>" line per field whose value is "unknown",
and "ok" when complete. With --json the output is one line:
{"complete", "missing", "unknown", "work", "state"}.

Exit codes: 0 complete, 1 any other state, 2 file missing or unreadable
(state: missing is still printed first).

Other scripts read one field with field_value(text, section, label): its value,
or None when it is missing, a placeholder, unknown or none.
"""

import argparse
import json
import re
import sys

REQUIRED = (
    ("Facts", "Full name"),
    ("Facts", "Professor(s)"),
    ("Facts", "Platform"),
    ("Facts", "Assessment"),
    ("Recurring rules", "Deliverables"),
    ("Recurring rules", "Group work"),
    ("Recurring rules", "Submission"),
)

COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,2})\s+(.*\S)\s*$")
WHOLE_PLACEHOLDER_RE = re.compile(r"^<[^<>]+>$")
EG_PLACEHOLDER_RE = re.compile(r"^<e\.g\.", re.IGNORECASE)
WORK_HINT_PLACEHOLDER_RE = re.compile(r"^<group\s*\|\s*individual", re.IGNORECASE)
WORK_RE = re.compile(r"^(group|individual|split|unknown)\b", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*[-*+]\s+")
FIELD_LABEL_RE = re.compile(r"\*\*[^*]+?:?\*\*")


def level_two_sections(text):
    """Map each '## ' heading (lowercased) to its lines, as (text) lists.

    A level-one heading ends the current section without starting one.
    """
    sections = {}
    current = None
    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match:
            if len(match.group(1)) == 1:
                current = None
            else:
                current = match.group(2).strip().lower()
                sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def continuation(lines, start):
    """Indented or bullet lines after lines[start], stopping at a blank line or a new field."""
    collected = []
    for line in lines[start:]:
        if not line.strip():
            break
        if FIELD_LABEL_RE.search(line) and BULLET_RE.match(line):
            break
        if line[:1].isspace() or BULLET_RE.match(line):
            collected.append(BULLET_RE.sub("", line).strip())
            continue
        break
    return " ".join(part for part in collected if part)


def value_in_lines(lines, label):
    """The value of '**<label>:**': the text after it on its line, or the continuation lines
    when that text is empty. None when the label is absent."""
    pattern = re.compile(r"\*\*" + re.escape(label) + r":?\*\*:?\s*(.*)$")
    for index, line in enumerate(lines):
        match = pattern.search(line)
        if match:
            value = match.group(1).strip()
            if value:
                return value
            return continuation(lines, index + 1)
    return None


def field_value(text, section, label):
    """The value of one field in a '## <section>' of a README, or None when it is missing,
    a placeholder, or 'unknown' or 'none'."""
    lines = level_two_sections(COMMENT_RE.sub("", text)).get(section.lower())
    value = value_in_lines(lines, label) if lines is not None else None
    if is_missing(value) or value.strip().lower() in ("unknown", "none"):
        return None
    return value.strip()


def is_placeholder(value):
    if value is None:
        return False
    text = value.strip()
    if not text:
        return False
    if EG_PLACEHOLDER_RE.match(text) or WORK_HINT_PLACEHOLDER_RE.match(text):
        return True
    return WHOLE_PLACEHOLDER_RE.match(text) is not None and "@" not in text


def is_missing(value):
    if value is None:
        return True
    text = value.strip()
    return not text or text == "-" or is_placeholder(text)


def is_unknown(value):
    return value is not None and value.strip().lower() == "unknown"


def work_keyword(value):
    """The keyword a Group work value starts with, or 'unknown'."""
    if value is None:
        return "unknown"
    match = WORK_RE.match(value.strip())
    return match.group(1).lower() if match else "unknown"


def field_values(text):
    """(missing labels, values) for the required fields."""
    text = COMMENT_RE.sub("", text)
    sections = level_two_sections(text)
    if "facts" not in sections:
        return [label for _, label in REQUIRED], {}
    values = {}
    for section, label in REQUIRED:
        lines = sections.get(section.lower())
        values[label] = value_in_lines(lines, label) if lines is not None else None
    missing = [label for _, label in REQUIRED if is_missing(values[label])]
    return missing, values


def readme_state(text):
    """(state, missing labels, unknown labels)."""
    missing, values = field_values(text)
    unknown = [label for _, label in REQUIRED if is_unknown(values.get(label))]
    if not missing:
        return "complete", missing, unknown
    if values and all(is_placeholder(values.get(label)) for _, label in REQUIRED):
        return "template", missing, unknown
    if len(missing) == len(REQUIRED) and not text.strip():
        return "missing", missing, unknown
    return "partial", missing, unknown


def missing_fields(text):
    return field_values(text)[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check a course README against the structured template.",
        epilog="Exit codes: 0 complete, 1 not complete, 2 file missing or unreadable.",
    )
    parser.add_argument("readme", help="path to the course README.md")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of lines")
    args = parser.parse_args(argv)

    try:
        with open(args.readme, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        if args.json:
            print(json.dumps({"complete": False, "missing": [label for _, label in REQUIRED],
                              "unknown": [], "work": "unknown", "state": "missing"}, ensure_ascii=False))
        else:
            print("state: missing")
        sys.stderr.write(f"readme_check.py: cannot read {args.readme}: {getattr(exc, 'strerror', None) or exc}\n")
        return 2

    state, missing, unknown = readme_state(text)
    work = work_keyword(field_values(text)[1].get("Group work"))
    if args.json:
        print(json.dumps({"complete": state == "complete", "missing": missing, "unknown": unknown,
                          "work": work, "state": state}, ensure_ascii=False))
    else:
        print(f"state: {state}")
        print(f"work: {work}")
        for label in missing:
            print(f"missing: {label}")
        for label in unknown:
            print(f"unknown: {label}")
        if state == "complete":
            print("ok")
    return 0 if state == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
