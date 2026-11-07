#!/usr/bin/env python3
"""Group the open Todoist tasks for the daily brief, so the model never sorts or counts.

Usage:
    python3 scripts/brief_data.py --today YYYY-MM-DD --file <tsv>

The TSV has one line per open task:
    id<TAB>content<TAB>due<TAB>priority<TAB>labels<TAB>section
due is empty, YYYY-MM-DD, YYYY-MM-DDTHH:MM[:SS[.fff]][Z|+HH:MM] or YYYY-MM-DD HH:MM (the time is
shown as HH:MM). labels is comma-separated. A header line whose first column is "id" is skipped.

Output: one "## <group> (n)" heading per non-empty group, then one line per item:
    ## Overdue (n)         due before today
    ## Today (n)           due today
    ## Next 7 days (n)     due 1 to 7 days from today
    ## Next 14 days (n)    due 8 to 14 days from today
    - <content> · <dd.mm[ HH:MM]> · <section> · <priority>
Items are sorted by due date, then priority, then id. Tasks due later than 14 days,
and undated tasks, are not listed in a group. Stale priorities are the tasks whose
priority differs from priority.py's rule (the same day arithmetic):
    ## Stale priorities (n): <first five ids>
Empty groups are left out. When nothing is left, the output is "none".

Exit codes: 0 ok, 2 usage error, unreadable file, or a bad date (message on stderr).
"""

import argparse
import datetime
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from priority import priority_for  # noqa: E402  (the rule lives in priority.py)

# shortcut: a Z or +HH:MM time is shown as given, not converted to local time; convert if Todoist returns UTC for floating dues
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?")
GROUPS = (
    ("Overdue", lambda days: days < 0),
    ("Today", lambda days: days == 0),
    ("Next 7 days", lambda days: 1 <= days <= 7),
    ("Next 14 days", lambda days: 8 <= days <= 14),
)
STALE_LIMIT = 5


class UsageError(Exception):
    """Bad arguments, an unreadable file, or a bad row. Exit code 2."""


def parse_due(text, number):
    """(date or None, 'HH:MM' or None) for a due cell; raises UsageError on a bad value."""
    text = text.strip()
    if not text:
        return None, None
    match = DATE_RE.fullmatch(text)
    if match is None:
        raise UsageError(f"line {number}: due must be YYYY-MM-DD or YYYY-MM-DDTHH:MM, got {text!r}")
    try:
        day = datetime.date.fromisoformat(match.group(1))
    except ValueError:
        raise UsageError(f"line {number}: not a real calendar date: {text!r}")
    return day, match.group(2)


def read_tasks(path):
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        raise UsageError(f"{path} is not valid UTF-8: {exc.reason}")

    tasks = []
    for number, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        columns = raw.split("\t") + [""] * 6
        if columns[0].strip() == "id" and number == 1:
            continue
        task_id = columns[0].strip()
        if not task_id:
            raise UsageError(f"line {number}: the task id is empty")
        due, time = parse_due(columns[2], number)
        tasks.append({
            "id": task_id,
            "content": columns[1].strip() or "(untitled)",
            "due": due,
            "time": time,
            "priority": columns[3].strip(),
            "section": columns[5].strip(),
        })
    return tasks


def short_due(task):
    shown = task["due"].strftime("%d.%m")
    if task["time"]:
        shown += f" {task['time']}"
    return shown


def item_line(task):
    parts = [task["content"], short_due(task), task["section"], task["priority"]]
    return "- " + " · ".join(part for part in parts if part)


def sort_key(task):
    return (task["due"], task["priority"] or "p9", task["id"])


def build(tasks, today):
    lines = []
    for title, in_group in GROUPS:
        members = [
            task for task in tasks
            if task["due"] is not None and in_group((task["due"] - today).days)
        ]
        if not members:
            continue
        members.sort(key=sort_key)
        if lines:
            lines.append("")
        lines.append(f"## {title} ({len(members)})")
        lines += [item_line(task) for task in members]

    stale = [task["id"] for task in tasks if task["priority"] != priority_for(today, task["due"])]
    if stale:
        if lines:
            lines.append("")
        lines.append(f"## Stale priorities ({len(stale)}): {', '.join(stale[:STALE_LIMIT])}")
    return "\n".join(lines) if lines else "none"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Group open Todoist tasks for the daily brief.")
    parser.add_argument("--today", required=True, help="YYYY-MM-DD")
    parser.add_argument("--file", required=True, help="TSV: id, content, due, priority, labels, section")
    args = parser.parse_args(argv)
    try:
        try:
            today = datetime.date.fromisoformat(args.today)
        except ValueError:
            raise UsageError(f"--today must be a real YYYY-MM-DD date, got {args.today!r}")
        output = build(read_tasks(args.file), today)
    except UsageError as exc:
        sys.stderr.write(f"brief_data.py: {exc}\n")
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
