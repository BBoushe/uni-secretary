#!/usr/bin/env python3
"""Key dates of a run as a markdown table, for the course README (intro mode).

Usage:
    python3 scripts/keydates.py <run-file> [--include-pending]

One row per create or update op of the run that has a due date and status done.
With --include-pending, status pending rows are included too. A row's due date is
the op's due, or for an update the new value of changes.due. Columns: Date (YYYY-MM-DD,
with HH:MM when the op has a time), What (content, or the key when the op has none),
Key, Source. Rows are sorted by date, then time, then key. Pipes are escaped.

Exit codes: 0 ok (the table is printed; a header alone when there are no rows),
2 usage error or unreadable run file.
"""

import argparse
import json
import re
import sys

HEADER = "| Date | What | Key | Source |"
RULE = "|------|------|-----|--------|"
INCLUDED_STATUSES = ("done",)
PENDING_STATUS = "pending"


class UsageError(Exception):
    """Unreadable run file or bad arguments. Exit code 2."""


def cell(value):
    text = "" if value is None else str(value)
    return re.sub(r"[\r\n]+", " ", text).replace("|", "\\|").strip()


def due_of(op):
    """The op's due value, or for an update the new due. None when there is none."""
    due = op.get("due")
    if not due and isinstance(op.get("changes"), dict):
        change = op["changes"].get("due")
        if isinstance(change, list) and len(change) == 2:
            due = change[1]
    return due or None


def row_of(op):
    """(sort key, cells) for one op, or None when it is not a key-date row."""
    if op.get("op") not in ("create", "update"):
        return None
    status = op.get("status")
    if status not in INCLUDED_STATUSES and status != PENDING_STATUS:
        return None
    due = due_of(op)
    if not due:
        return None
    text = str(due)
    date, _, time = text.partition("T")
    shown = f"{date} {time}" if time else date
    what = op.get("content") or op.get("key", "")
    cells = [shown, what, op.get("key", ""), op.get("source", "")]
    return (date, time, str(op.get("key", ""))), cells


def build_table(run, include_pending):
    rows = []
    for op in run.get("todoist_ops") or []:
        if not isinstance(op, dict):
            continue
        if op.get("status") == PENDING_STATUS and not include_pending:
            continue
        found = row_of(op)
        if found is not None:
            rows.append(found)
    rows.sort(key=lambda item: item[0])
    lines = [HEADER, RULE]
    for _, cells in rows:
        lines.append("| " + " | ".join(cell(value) for value in cells) + " |")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Key dates of a run as a markdown table.")
    parser.add_argument("run_file", help="path to the run file")
    parser.add_argument("--include-pending", action="store_true",
                        help="also list pending ops, not only done ones")
    args = parser.parse_args(argv)
    try:
        table = build_table(load_run(args.run_file), args.include_pending)
    except UsageError as exc:
        sys.stderr.write(f"keydates.py: {exc}\n")
        return 2
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
