#!/usr/bin/env python3
"""Date arithmetic for the pipeline, so the model never counts days or weeks.

Usage:
    python3 scripts/dates.py run-id --unit <CODE|global> --semester <id|global>
    python3 scripts/dates.py work --run-id <run_id>
    python3 scripts/dates.py week --start YYYY-MM-DD --date YYYY-MM-DD
    python3 scripts/dates.py windows --since YYYY-MM-DD [--until YYYY-MM-DD]
    python3 scripts/dates.py past-due --today YYYY-MM-DD --file <tsv: key<TAB>due>
    python3 scripts/dates.py offset --date YYYY-MM-DD --days N [--today YYYY-MM-DD]

Output (key=value on one line, except past-due):
    run-id     run_id=YYYY-MM-DDTHHMM_<semester>_<unit> today=YYYY-MM-DD work=<temp dir>/secretary/<run_id>   (local time; the folder is not created)
    work       work=<temp dir>/secretary/<run_id>, the same folder run-id printed for
               that run. For a resumed run, whose run id comes from the run file.
    week       week=<N> sunday=YYYY-MM-DD
               N = floor((date - start) / 7) + 1; sunday is the Sunday on or after date.
    windows    one "since=YYYY-MM-DD until=YYYY-MM-DD" line per window, consecutive,
               each at most 90 days inclusive. --until defaults to today (local time).
    offset     date=<D+N>. With --today T and D >= T, the result is raised to T; when
               D < T there is no floor from T. A Do ticket is offset -2 from its Submit
               date, not before today: offset --date <submit> --days -2 --today <today>.
    past-due   the keys whose due date (the date part of the due value) is before
               today, one per line in file order, or "none". A due value that is
               empty means no due date and is never past due. A header line whose
               first column is "key" is skipped.

Exit codes: 0 ok, 2 usage error (bad date, bad arguments, unreadable file).
"""

import argparse
import datetime
import os
import re
import sys
import tempfile

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from _common import parse_day as _parse_day  # noqa: E402

WINDOW_DAYS = 90


class UsageError(Exception):
    """Bad arguments or an unreadable file. Exit code 2."""


def parse_day(value, what):
    try:
        return _parse_day(value, what)
    except ValueError as exc:
        raise UsageError(str(exc))


RUN_ID_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{4}_[A-Za-z0-9_&-]+")


def today_local():
    return datetime.datetime.now().date()


def cmd_run_id(args):
    for name, value in (("--unit", args.unit), ("--semester", args.semester)):
        if not value or any(ch.isspace() for ch in value):
            raise UsageError(f"{name} must be a non-empty word without spaces")
    now = datetime.datetime.now()
    run_id = f"{now.strftime('%Y-%m-%dT%H%M')}_{args.semester}_{args.unit}"
    return f"run_id={run_id} today={now.date().isoformat()} work={work_dir(run_id)}"


def work_dir(run_id):
    # The model cannot expand $TMPDIR in a Write path or an agent prompt, so print the folder.
    return os.path.join(os.path.realpath(tempfile.gettempdir()), "secretary", run_id)


def cmd_work(args):
    # The run id becomes a folder name, so it must be one path component.
    if not RUN_ID_RE.fullmatch(args.run_id):
        raise UsageError("--run-id must look like YYYY-MM-DDTHHMM_<semester>_<unit>")
    return f"work={work_dir(args.run_id)}"


def cmd_week(args):
    start = parse_day(args.start, "--start")
    day = parse_day(args.date, "--date")
    number = (day - start).days // 7 + 1
    sunday = day + datetime.timedelta(days=(6 - day.weekday()) % 7)
    return f"week={number} sunday={sunday.isoformat()}"


def cmd_windows(args):
    since = parse_day(args.since, "--since")
    until = parse_day(args.until, "--until") if args.until is not None else today_local()
    if until < since:
        raise UsageError(f"--until {until.isoformat()} is before --since {since.isoformat()}")
    lines = []
    start = since
    while start <= until:
        end = min(start + datetime.timedelta(days=WINDOW_DAYS - 1), until)
        lines.append(f"since={start.isoformat()} until={end.isoformat()}")
        start = end + datetime.timedelta(days=1)
    return "\n".join(lines)


def cmd_offset(args):
    day = parse_day(args.date, "--date")
    result = day + datetime.timedelta(days=args.days)
    if args.today is not None:
        today = parse_day(args.today, "--today")
        if day >= today and result < today:
            result = today
    return f"date={result.isoformat()}"


def cmd_past_due(args):
    today = parse_day(args.today, "--today")
    try:
        with open(args.file, encoding="utf-8") as handle:
            rows = handle.read().splitlines()
    except OSError as exc:
        raise UsageError(f"cannot read {args.file}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        raise UsageError(f"{args.file} is not valid UTF-8: {exc.reason}")

    keys = []
    for number, row in enumerate(rows, start=1):
        if not row.strip():
            continue
        columns = row.split("\t")
        key = columns[0].strip()
        if key == "key" and number == 1:
            continue
        if not key:
            raise UsageError(f"{args.file} line {number}: the key is empty")
        due = columns[1].strip() if len(columns) > 1 else ""
        if not due:
            continue
        due_day = parse_day(due[:10], f"{args.file} line {number}: the due date")
        if due_day < today:
            keys.append(key)
    return "\n".join(keys) if keys else "none"


def build_parser():
    parser = argparse.ArgumentParser(description="Date arithmetic for the pipeline.")
    sub = parser.add_subparsers(dest="command", required=True)

    run_id = sub.add_parser("run-id", help="run id and today's date")
    run_id.add_argument("--unit", required=True, help="unit code, or global")
    run_id.add_argument("--semester", required=True, help="semester id, or global")

    work = sub.add_parser("work", help="temp folder of an existing run")
    work.add_argument("--run-id", required=True, help="the run id, as in the run file")

    week = sub.add_parser("week", help="semester week of a date")
    week.add_argument("--start", required=True, help="semester start, YYYY-MM-DD")
    week.add_argument("--date", required=True, help="the date, YYYY-MM-DD")

    windows = sub.add_parser("windows", help="90-day windows covering a date range")
    windows.add_argument("--since", required=True, help="first day, YYYY-MM-DD")
    windows.add_argument("--until", help="last day, YYYY-MM-DD; defaults to today")

    offset = sub.add_parser("offset", help="a date N days from another, not before --today")
    offset.add_argument("--date", required=True, help="the base date, YYYY-MM-DD")
    offset.add_argument("--days", required=True, type=int, help="days to add; negative to go back")
    offset.add_argument("--today", help="YYYY-MM-DD; when the base date is today or later, the result is raised to it")

    past = sub.add_parser("past-due", help="keys whose due date is before today")
    past.add_argument("--today", required=True, help="YYYY-MM-DD")
    past.add_argument("--file", required=True, help="TSV with key<TAB>due per line")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    handlers = {"run-id": cmd_run_id, "work": cmd_work, "week": cmd_week, "windows": cmd_windows,
                "offset": cmd_offset, "past-due": cmd_past_due}
    try:
        output = handlers[args.command](args)
    except UsageError as exc:
        sys.stderr.write(f"dates.py: {exc}\n")
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
