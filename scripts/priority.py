#!/usr/bin/env python3
"""Todoist priority for a task, from its due date. Stdlib only.

Rule (calendar days from today to the due date; the time of day is ignored):
    no due date, or an empty one   p4
    days <= 10 (including overdue)  p1
    days 11..14                     p2
    days 15..30                     p3
    days > 30                       p4

Todoist priorities: p1 is the highest. A due value with a time suffix (for
example 2026-11-09T23:59) is accepted, and only its date part is used.

Usage:
    python3 scripts/priority.py --today YYYY-MM-DD --due YYYY-MM-DD
        prints pN

    python3 scripts/priority.py --today YYYY-MM-DD
        no due date: prints p4

    python3 scripts/priority.py --today YYYY-MM-DD --file tasks.tsv
        tasks.tsv has one line per task: id<TAB>due<TAB>current
        (due may be empty; a header line whose first column is "id" is skipped).
        Prints only the rows whose target differs from current:
        id<TAB>current<TAB>target

Exit codes: 0 success, 2 usage or parse error (message on stderr).
"""

import argparse
import datetime
import re
import sys

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
PRIORITIES = ("p1", "p2", "p3", "p4")


class ParseError(Exception):
    """A value that cannot be read as a date or priority. Exit code 2."""


def parse_date(value):
    """Date from 'YYYY-MM-DD' or 'YYYY-MM-DD<separator><time>'. Empty gives None."""
    text = value.strip()
    if not text:
        return None
    date_part = text[:10]
    rest = text[10:]
    time_part = rest[1:].strip() if rest else ""
    if not DATE_RE.fullmatch(date_part) or (rest and (rest[0] not in "T " or not time_part[:1].isdigit())):
        raise ParseError(f"not a date: {value!r} (expected YYYY-MM-DD, optionally followed by T and a time)")
    try:
        return datetime.date.fromisoformat(date_part)
    except ValueError:
        raise ParseError(f"not a real calendar date: {value!r}")


def priority_for(today, due):
    """Priority for a due date (or None) measured from today. Returns 'p1'..'p4'."""
    if due is None:
        return "p4"
    days = (due - today).days
    if days <= 10:
        return "p1"
    if days <= 14:
        return "p2"
    if days <= 30:
        return "p3"
    return "p4"


def read_rows(path, today):
    """Parse a tasks file into (id, current, target, line_number) rows that differ."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ParseError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")

    changed = []
    for number, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        fields = raw.split("\t")
        if fields[0].strip().lower() == "id":
            continue
        if len(fields) != 3:
            raise ParseError(
                f"line {number}: expected 3 tab-separated columns (id, due, current), got {len(fields)}"
            )
        task_id, due_text, current = (field.strip() for field in fields)
        if not task_id:
            raise ParseError(f"line {number}: empty id")
        try:
            due = parse_date(due_text)
        except ParseError as exc:
            raise ParseError(f"line {number}: {exc}")
        if current and current not in PRIORITIES:
            raise ParseError(f"line {number}: current priority {current!r} is not p1..p4 or empty")
        target = priority_for(today, due)
        if target != current:
            changed.append((task_id, current, target, number))
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Todoist priority from the due date (p1 within 10 days, p2 within 14, p3 within 30, p4 later or no due date)."
    )
    parser.add_argument("--today", required=True, help="today's date, YYYY-MM-DD")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--due", help="due date (YYYY-MM-DD, or with a time suffix); empty or omitted means no due date")
    source.add_argument("--file", help="tasks file: id<TAB>due<TAB>current per line")
    args = parser.parse_args(argv)

    try:
        today = parse_date(args.today)
        if today is None:
            raise ParseError("--today is required and must be YYYY-MM-DD")
        if args.file is not None:
            for task_id, current, target, _ in read_rows(args.file, today):
                print(f"{task_id}\t{current}\t{target}")
            return 0
        # --due omitted or empty: no due date, so p4.
        print(priority_for(today, parse_date(args.due or "")))
        return 0
    except ParseError as exc:
        sys.stderr.write(f"priority.py: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
