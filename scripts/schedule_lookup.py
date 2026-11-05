#!/usr/bin/env python3
"""Schedule date reasoning for the pipeline: which courses a unit owns, the next
session, and the lecture event a deck belongs to. The model copies the values
printed here and never applies these rules by hand.

Usage:
    python3 scripts/schedule_lookup.py ids   --schedule F --course-folder MOD1-05_SaTS1 [--module-code CPC] [--schedule-ids A,B]
    python3 scripts/schedule_lookup.py next  --schedule F --ids A,B --after YYYY-MM-DD [--components session,lecture,exercise,lab] [--day-before]
    python3 scripts/schedule_lookup.py match --schedule F --ids A,B --date YYYY-MM-DD [--lecture-no N]
    python3 scripts/schedule_lookup.py catchup --schedule F --ids A,B --today YYYY-MM-DD
    python3 scripts/schedule_lookup.py review-due --schedule F --ids A,B --after YYYY-MM-DD --today YYYY-MM-DD

Rules (reference/pipeline.md phase 2 step 9; reference/task-policy.md sections 2 and 3):

ids     --schedule-ids wins when given. Otherwise the courses whose code equals the
        MOD code of the folder (MOD1-05_SaTS1 gives MOD1-05). For a module, also the
        course ids equal to or ending in _<module code>, case-insensitive.

next    Candidates are events of the ids, with date strictly after --after, a
        component in --components (default session,lecture,exercise,lab; with
        --day-before the default is session,lecture), and optional not true.
        Dropped: a date in a period with lectures false unless that period lists
        the date in its exceptions; an event in a period with
        regular_weekly_lectures_suspended true when its context is regular_week;
        an event in a period of kind exam_period. Sorted by date, then start.
        due is the date, with the start time only when time_basis is exact or
        start_only. needs_check is true when confidence is not high or time_basis
        is not exact. With --day-before, due is the day before the event, without
        a time, and needs_check is always false (the lecture-review rule).

match   Candidates are events of the ids with component session or lecture. With
        --lecture-no N, an event whose session_no is N wins. Otherwise the event
        nearest to --date within 6 days. Ties go to the later date.

session_code (task-policy section 3): L for session and lecture, EX for exercise,
LAB for lab and free_lab, each with a two-digit session_no. Without session_no,
the event date.

catchup Due date for the catch-up revisions of past lectures (one date per run). The
        default is today + 14 days. If an exam or exam_day event of the ids, or a
        period of kind exam_period, starts after today and on or before today + 14,
        the due date is the day before the earliest such start. Output:
        due=<date> reason=default | exam:<event id> | exam_period:<period id>.

Output: key=value on one line per result, or the word none. Exit codes: 0 ok
(including none), 2 usage error or unreadable schedule (message on stderr).
"""

import argparse
import datetime
import json
import re
import sys

COMPONENTS = (
    "session", "lecture", "exercise", "lab", "free_lab",
    "exam", "exam_day", "presentation_day",
)
NEXT_DEFAULT = ("session", "lecture", "exercise", "lab")
DAY_BEFORE_DEFAULT = ("session", "lecture")
MATCH_COMPONENTS = ("session", "lecture")
MATCH_WINDOW_DAYS = 6
EXACT_TIME_BASES = ("exact", "start_only")
CODE_PREFIX = {"session": "L", "lecture": "L", "exercise": "EX", "lab": "LAB", "free_lab": "LAB"}
MOD_RE = re.compile(r"^(MOD\d+-\d{2})(?:_|$)")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class UsageError(Exception):
    """Bad arguments or an unreadable schedule. Exit code 2."""


def parse_day(value, where):
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise UsageError(f"{where} must be a YYYY-MM-DD date, got {value!r}")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise UsageError(f"{where} is not a real calendar date: {value!r}")


def split_list(text):
    return [item.strip() for item in (text or "").split(",") if item.strip()]


def load_schedule(path):
    """Read the schedule JSON. Dates are parsed once and kept as _day, _start, _end."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise UsageError(f"cannot read schedule {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise UsageError(f"schedule {path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise UsageError(f"schedule {path} must contain a JSON object")

    lists = {}
    for key in ("courses", "periods", "events"):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
            raise UsageError(f"unreadable schedule: '{key}' must be a list of objects")
        lists[key] = value

    for index, period in enumerate(lists["periods"]):
        where = f"periods[{index}]"
        period["_start"] = parse_day(period.get("start"), f"{where}.start")
        period["_end"] = parse_day(period.get("end"), f"{where}.end")
        period["_exceptions"] = {
            parse_day(item.get("date"), f"{where}.exceptions[{n}].date")
            for n, item in enumerate(period.get("exceptions") or [])
        }
    for index, event in enumerate(lists["events"]):
        event["_day"] = parse_day(event.get("date"), f"events[{index}].date")
    return lists


def mod_code(course_folder):
    match = MOD_RE.match(course_folder or "")
    if match is None:
        raise UsageError(f"--course-folder must start with a MOD code such as MOD1-05, got {course_folder!r}")
    return match.group(1)


def unit_ids(schedule, course_folder, module_code, explicit):
    """Schedule course ids of a unit (pipeline phase 2, step 9)."""
    if explicit:
        return explicit
    code = mod_code(course_folder)
    ids = []
    for course in schedule["courses"]:
        if course.get("code") == code:
            ids.append(course.get("id"))
    if module_code:
        suffix = "_" + module_code.lower()
        for course in schedule["courses"]:
            course_id = str(course.get("id", ""))
            if course_id.lower() == module_code.lower() or course_id.lower().endswith(suffix):
                ids.append(course_id)
    unique = []
    for course_id in ids:
        if course_id and course_id not in unique:
            unique.append(course_id)
    return unique


def session_code(event):
    """task-policy section 3: prefix by component and two-digit session_no, else the date."""
    number = event.get("session_no")
    prefix = CODE_PREFIX.get(event.get("component"))
    if prefix and isinstance(number, int) and not isinstance(number, bool):
        return f"{prefix}{number:02d}"
    return event["_day"].isoformat()


def in_period(day, period):
    return period["_start"] <= day <= period["_end"]


def dropped_by_period(event, periods):
    """True when the period rules of step 9 remove this event."""
    day = event["_day"]
    for period in periods:
        if not in_period(day, period):
            continue
        if period.get("lectures") is False and day not in period["_exceptions"]:
            return True
        if period.get("regular_weekly_lectures_suspended") is True and event.get("context") == "regular_week":
            return True
        if period.get("kind") == "exam_period":
            return True
    return False


def find_next(schedule, ids, after, components):
    candidates = []
    for event in schedule["events"]:
        if event.get("course_id") not in ids:
            continue
        if event["_day"] <= after:
            continue
        if event.get("component") not in components:
            continue
        if event.get("optional") is True:
            continue
        if dropped_by_period(event, schedule["periods"]):
            continue
        candidates.append(event)
    candidates.sort(key=lambda event: (event["_day"], event.get("start") or ""))
    return candidates[0] if candidates else None


def nearest(events, day):
    """Smallest distance to day; ties go to the later date, then the later start."""
    return max(
        events,
        key=lambda event: (-abs((event["_day"] - day).days), event["_day"].toordinal(), event.get("start") or ""),
    )


def format_line(pairs):
    return " ".join(f"{key}={value}" for key, value in pairs)


def cmd_ids(args):
    schedule = load_schedule(args.schedule)
    explicit = split_list(args.schedule_ids)
    ids = unit_ids(schedule, args.course_folder, args.module_code, explicit)
    return f"ids={','.join(ids)}" if ids else "none"


def cmd_next(args):
    schedule = load_schedule(args.schedule)
    ids = split_list(args.ids)
    after = parse_day(args.after, "--after")
    if args.components is not None:
        components = split_list(args.components)
        unknown = [name for name in components if name not in COMPONENTS]
        if unknown:
            raise UsageError(f"unknown component(s): {', '.join(unknown)}")
    else:
        components = DAY_BEFORE_DEFAULT if args.day_before else NEXT_DEFAULT
    if not ids:
        return "none"

    event = find_next(schedule, ids, after, components)
    if event is None:
        return "none"

    if args.day_before:
        due = (event["_day"] - datetime.timedelta(days=1)).isoformat()
        needs_check = False
    else:
        due = event["_day"].isoformat()
        if event.get("time_basis") in EXACT_TIME_BASES and event.get("start"):
            due += "T" + event["start"]
        needs_check = event.get("confidence") != "high" or event.get("time_basis") != "exact"

    pairs = [
        ("event", event["id"]),
        ("date", event["_day"].isoformat()),
        ("due", due),
        ("needs_check", "true" if needs_check else "false"),
        ("session_code", session_code(event)),
    ]
    if event.get("group_options"):
        pairs.append(("groups", len(event["group_options"])))
    return format_line(pairs)


def cmd_match(args):
    schedule = load_schedule(args.schedule)
    ids = split_list(args.ids)
    day = parse_day(args.date, "--date")
    if not ids:
        return "none"

    candidates = [
        event for event in schedule["events"]
        if event.get("course_id") in ids and event.get("component") in MATCH_COMPONENTS
    ]
    chosen = None
    if args.lecture_no is not None:
        numbered = [event for event in candidates if event.get("session_no") == args.lecture_no]
        if numbered:
            chosen = nearest(numbered, day)
    if chosen is None:
        inside = [event for event in candidates if abs((event["_day"] - day).days) <= MATCH_WINDOW_DAYS]
        if inside:
            chosen = nearest(inside, day)
    if chosen is None:
        return "none"

    number = chosen.get("session_no")
    shown = "-" if number is None else str(number)
    return "\n".join([
        format_line([("event", chosen["id"]), ("date", chosen["_day"].isoformat()), ("session_no", shown)]),
        format_line([("session_code", session_code(chosen))]),
    ])


CATCHUP_DAYS = 14


def catchup_due(schedule, ids, today):
    """(due date, reason) for catch-up revisions: today + 14, or the day before the earliest
    exam start in the window. The reason is 'default', 'exam:<id>' or 'exam_period:<id>'."""
    horizon = today + datetime.timedelta(days=CATCHUP_DAYS)

    found = []
    for event in schedule["events"]:
        if event.get("course_id") in ids and event.get("component") in ("exam", "exam_day"):
            if today < event["_day"] <= horizon:
                found.append((event["_day"], 0, f"exam:{event['id']}"))
    for period in schedule["periods"]:
        if period.get("kind") == "exam_period" and today < period["_start"] <= horizon:
            found.append((period["_start"], 1, f"exam_period:{period.get('id', '?')}"))

    if not found:
        return today + datetime.timedelta(days=CATCHUP_DAYS), "default"
    start, _, reason = min(found)
    return start - datetime.timedelta(days=1), reason


def cmd_catchup(args):
    schedule = load_schedule(args.schedule)
    ids = split_list(args.ids)
    today = parse_day(args.today, "--today")
    due, reason = catchup_due(schedule, ids, today)
    return format_line([("due", due.isoformat()), ("reason", reason)])


def cmd_review_due(args):
    """Due date of a lecture review: the day before the next lecture after the deck,
    when that is today or later. Otherwise the catch-up date, labelled 'catchup'."""
    schedule = load_schedule(args.schedule)
    ids = split_list(args.ids)
    after = parse_day(args.after, "--after")
    today = parse_day(args.today, "--today")

    event = find_next(schedule, ids, after, MATCH_COMPONENTS) if ids else None
    if event is not None:
        due = event["_day"] - datetime.timedelta(days=1)
        if due >= today:
            return format_line([("due", due.isoformat()), ("reason", "next-lecture"), ("event", event["id"])])

    due, reason = catchup_due(schedule, ids, today)
    if reason == "default":
        reason = "catchup"
    return format_line([("due", due.isoformat()), ("reason", reason)])


def build_parser():
    parser = argparse.ArgumentParser(
        description="Schedule lookups for the pipeline: unit ids, next session, deck match.",
        epilog="Exit codes: 0 ok (including none), 2 usage error or unreadable schedule.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ids = sub.add_parser("ids", help="schedule course ids of a unit")
    ids.add_argument("--schedule", required=True)
    ids.add_argument("--course-folder", required=True, help="container or leaf folder, e.g. MOD1-05_SaTS1")
    ids.add_argument("--module-code", help="module code, e.g. CPC, for a module")
    ids.add_argument("--schedule-ids", help="explicit comma-separated ids; overrides the rule")

    nxt = sub.add_parser("next", help="next session after a date")
    nxt.add_argument("--schedule", required=True)
    nxt.add_argument("--ids", required=True, help="comma-separated schedule course ids")
    nxt.add_argument("--after", required=True, help="YYYY-MM-DD; the match is strictly after it")
    nxt.add_argument("--components", help="comma-separated; default session,lecture,exercise,lab")
    nxt.add_argument("--day-before", action="store_true",
                     help="lecture-review due: the day before, no time, needs_check false")

    catchup = sub.add_parser("catchup", help="due date for catch-up revisions of past lectures")
    catchup.add_argument("--schedule", required=True)
    catchup.add_argument("--ids", required=True, help="comma-separated schedule course ids")
    catchup.add_argument("--today", required=True, help="YYYY-MM-DD")

    review = sub.add_parser("review-due", help="due date of a lecture review")
    review.add_argument("--schedule", required=True)
    review.add_argument("--ids", required=True, help="comma-separated schedule course ids")
    review.add_argument("--after", required=True, help="the deck date, YYYY-MM-DD")
    review.add_argument("--today", required=True, help="YYYY-MM-DD")

    match = sub.add_parser("match", help="matched lecture event of a deck")
    match.add_argument("--schedule", required=True)
    match.add_argument("--ids", required=True, help="comma-separated schedule course ids")
    match.add_argument("--date", required=True, help="deck date, YYYY-MM-DD")
    match.add_argument("--lecture-no", type=int, help="session number from the deck, if known")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    handlers = {"ids": cmd_ids, "next": cmd_next, "match": cmd_match, "catchup": cmd_catchup,
                "review-due": cmd_review_due}
    try:
        output = handlers[args.command](args)
    except UsageError as exc:
        sys.stderr.write(f"schedule_lookup.py: {exc}\n")
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
