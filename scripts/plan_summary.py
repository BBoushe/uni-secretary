#!/usr/bin/env python3
"""Print the plan of a run file, short by default.

Usage:
    python3 scripts/plan_summary.py <run-file>            one line per item
    python3 scripts/plan_summary.py <run-file> --details  the full tables
    python3 scripts/plan_summary.py <run-file> --log      the log tables, as markdown

Default output (one line per item; an empty group is left out):

    Plan <run_id> · phase <phase>: <n> new, <n> updated, <n> priority changes, <n> past, <n> filtered, <n> files
    Status: done <a> · failed <b> · sent <c> · pending <d>   (only once a todoist op is not pending)
    Read: <n> files · pages <read>/<total>[ · images capped in <k>]
    + <content> · <due dd.mm[ HH:MM] or no date>[ · <effort>][ · group|individual][ · <priority>][ · done|sent|failed: <error>]
    ~ <content or key> · <field old → new, …>[ · done|sent|failed: <error>]
    Priority changes (<n>): <key> p3→p1, …            (one line, about 100 characters)
    Unchanged: <n>
    Past, not created (<n>): <titles…>                (about 100 characters)
    Filtered at <level> (<n>): <titles…>              (about 100 characters)
    Files: <n> → course folders, <n> → misc/random_notes, <n> left in in/
    Unfiled (<n>): <files…>
    Awaiting filing (<n>): <files…>
    Questions (<n>):
    1. <question>

--details prints the older tables: a summary line, Inputs, Todoist operations,
Priority changes, File operations, Unfiled items, Awaiting filing, Questions and
Filtered out at this detail level. A section with nothing in it prints "<title>: none".

--log prints the tables the log keeps, as markdown. Each heading has the row count:
Inputs, Todoist changes, Past, Filtered, Files and Questions. An empty table prints
"none" under its heading.

Every number and row is computed from the run file, so the model does not count.
Output is deterministic: groups come in a fixed order and rows are sorted.

Exit codes: 0 success, 2 usage, read, or run-file shape error (message on stderr).
"""

import argparse
import json
import re
import sys

LIST_FIELDS = ("inputs", "todoist_ops", "file_ops", "questions", "filtered", "awaiting_filing", "past")
OP_ORDER = {"create": 0, "update": 1, "skip": 2}
ACTION_ORDER = {"move": 0, "leave": 2}
SUMMARY_CUT = 80
LINE_CUT = 100
NOTES_SUFFIX = "misc/random_notes"
LEVEL_RE = re.compile(r"detail level (\S+)")


class ShapeError(Exception):
    """The run file has a field of the wrong type. Exit code 2."""


def load_run(path):
    """Read and shape-check the run file. Raises ShapeError with a readable message."""
    try:
        with open(path, encoding="utf-8") as handle:
            run = json.load(handle)
    except OSError as exc:
        raise ShapeError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError as exc:
        raise ShapeError(f"{path} is not valid UTF-8: {exc.reason}")
    except json.JSONDecodeError as exc:
        raise ShapeError(f"not valid JSON: {exc.msg} (line {exc.lineno})")
    if not isinstance(run, dict):
        raise ShapeError("run file must contain a JSON object")

    for field in LIST_FIELDS:
        value = run.get(field)
        if value is None:
            value = []
        if not isinstance(value, list):
            raise ShapeError(f"'{field}' must be a list")
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                raise ShapeError(f"'{field}[{index}]' must be an object")
        run[field] = value

    for index, op in enumerate(run["todoist_ops"]):
        changes = op.get("changes")
        if changes is None:
            continue
        if not isinstance(changes, dict):
            raise ShapeError(f"'todoist_ops[{index}].changes' must be an object")
        if "priority" in changes and not (isinstance(changes["priority"], list) and len(changes["priority"]) == 2):
            raise ShapeError(f"'todoist_ops[{index}].changes.priority' must be [old, new]")
    return run


# --- shared counting -----------------------------------------------------------

def is_reprioritize(op):
    changes = op.get("changes")
    return op.get("op") == "update" and isinstance(changes, dict) and set(changes) == {"priority"}


def count_summary(run):
    todoist = run["todoist_ops"]
    files = run["file_ops"]
    updates = [op for op in todoist if op.get("op") == "update"]
    filtered = run["filtered"]
    per_type = {}
    for item in filtered:
        kind = str(item.get("type", "unknown"))
        per_type[kind] = per_type.get(kind, 0) + 1
    return {
        "create": sum(1 for op in todoist if op.get("op") == "create"),
        "update": len(updates),
        "reprioritize": sum(1 for op in updates if is_reprioritize(op)),
        "skip": sum(1 for op in todoist if op.get("op") == "skip"),
        "file": sum(1 for op in files if op.get("action") == "move"),
        "unfiled": sum(1 for op in files if op.get("action") == "leave"),
        "awaiting": len(run["awaiting_filing"]),
        "questions": len(run["questions"]),
        "past": len(run["past"]),
        "filtered": len(filtered),
        "filtered_by_type": per_type,
    }


# --- brief output (default) --------------------------------------------------

def clip(text, limit=LINE_CUT):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def short_date(value):
    """'2026-11-09T23:59' becomes '09.11 23:59'; a date becomes '09.11'; nothing becomes 'no date'."""
    if not value:
        return "no date"
    text = str(value)
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}))?", text)
    if match is None:
        return text
    shown = f"{match.group(3)}.{match.group(2)}"
    if match.group(4):
        shown += f" {match.group(4)}"
    return shown


def labels_of(op):
    labels = op.get("labels") or []
    return [str(label) for label in labels] if isinstance(labels, list) else []


def label_value(labels, prefix):
    for label in labels:
        if label.startswith(prefix):
            return label[len(prefix):]
    return None


def status_text(op):
    """'done', 'sent' or 'failed: <error>' for the end of a line; '' while pending."""
    status = op.get("status")
    if status in (None, "pending"):
        return ""
    if status == "failed" and op.get("error"):
        return f"failed: {op['error']}"
    return str(status)


def status_line(run):
    """'Status: done a · failed b · sent c · pending d' once a todoist op has left pending.
    Skip ops are never applied, so they are not counted."""
    statuses = [str(op.get("status") or "pending") for op in run["todoist_ops"] if op.get("op") != "skip"]
    if all(status == "pending" for status in statuses):
        return None
    return "Status: " + " · ".join(f"{name} {statuses.count(name)}" for name in ("done", "failed", "sent", "pending"))


def create_line(op):
    labels = labels_of(op)
    parts = [str(op.get("content") or op.get("key", "")), short_date(op.get("due"))]
    effort = label_value(labels, "effort:")
    if effort:
        parts.append(effort)
    if "group" in labels:
        parts.append("group")
    elif "individual" in labels:
        parts.append("individual")
    if op.get("priority"):
        parts.append(str(op["priority"]))
    status = status_text(op)
    if status:
        parts.append(status)
    return "+ " + " · ".join(parts)


def update_line(op):
    name = str(op.get("content") or op.get("key", ""))
    changes = op.get("changes") if isinstance(op.get("changes"), dict) else {}
    pieces = []
    for field, pair in changes.items():
        if not (isinstance(pair, list) and len(pair) == 2):
            continue
        old, new = pair
        if field == "due":
            pieces.append(f"{short_date(old)} → {short_date(new)}")
        else:
            pieces.append(f"{field} {old} → {new}")
    parts = [f"~ {name}"] + ([", ".join(pieces)] if pieces else [])
    status = status_text(op)
    if status:
        parts.append(status)
    return " · ".join(parts)


def priority_line(run):
    changes = []
    for op in run["todoist_ops"]:
        if is_reprioritize(op):
            old, new = op["changes"]["priority"]
            changes.append((str(op.get("key", "")), old, new))
    changes.sort(key=lambda item: item[0])
    if not changes:
        return None
    pieces = ", ".join(f"{key} {old}→{new}" for key, old, new in changes)
    return clip(f"Priority changes ({len(changes)}): {pieces}")


def filtered_level(run):
    for item in run["filtered"]:
        match = LEVEL_RE.search(str(item.get("reason", "")))
        if match:
            return match.group(1)
    return "this detail level"


def read_line(run):
    inputs = run["inputs"]
    read = sum(item.get("pages_read") for item in inputs if isinstance(item.get("pages_read"), int))
    total = sum(item.get("pages_total") for item in inputs if isinstance(item.get("pages_total"), int))
    capped = sum(1 for item in inputs if "not sampled" in str(item.get("skipped_reason") or ""))
    line = f"Read: {len(inputs)} files · pages {read}/{total}"
    if capped:
        line += f" · images capped in {capped}"
    return line


def files_line(run):
    moves = [op for op in run["file_ops"] if op.get("action") == "move"]
    notes = [op for op in moves if str(op.get("dest", "")).rstrip("/").endswith(NOTES_SUFFIX)]
    left = sum(1 for op in run["file_ops"] if op.get("action") == "leave")
    return (
        f"Files: {len(moves) - len(notes)} → course folders, {len(notes)} → misc/random_notes, "
        f"{left} left in in/"
    )


def brief_lines(run):
    counts = count_summary(run)
    run_id = run.get("run_id", "?")
    files = len(run["file_ops"])
    lines = [
        f"Plan {run_id} · phase {run.get('phase', '?')}: {counts['create']} new, "
        f"{counts['update'] - counts['reprioritize']} updated, "
        f"{counts['reprioritize']} priority changes, {counts['past']} past, "
        f"{counts['filtered']} filtered, {files} files",
    ]
    status = status_line(run)
    if status:
        lines.append(status)
    lines.append(read_line(run))

    creates = sorted(
        (op for op in run["todoist_ops"] if op.get("op") == "create"),
        key=lambda op: (str(op.get("due") or "9999"), str(op.get("key", ""))),
    )
    lines += [create_line(op) for op in creates]
    lines += [update_line(op) for op in run["todoist_ops"]
              if op.get("op") == "update" and not is_reprioritize(op)]

    prio = priority_line(run)
    if prio:
        lines.append(prio)
    if counts["skip"]:
        lines.append(f"Unchanged: {counts['skip']}")
    if run["past"]:
        titles = ", ".join(str(item.get("title", "")) for item in run["past"])
        lines.append(clip(f"Past, not created ({len(run['past'])}): {titles}"))
    if run["filtered"]:
        titles = ", ".join(str(item.get("title", "")) for item in run["filtered"])
        lines.append(clip(f"Filtered at {filtered_level(run)} ({len(run['filtered'])}): {titles}"))
    if run["file_ops"]:
        lines.append(files_line(run))
    unfiled = [op for op in run["file_ops"] if op.get("action") == "leave"]
    if unfiled:
        names = ", ".join(str(op.get("file", "")) for op in unfiled)
        lines.append(clip(f"Unfiled ({len(unfiled)}): {names}"))
    if run["awaiting_filing"]:
        names = ", ".join(str(item.get("file", "")) for item in run["awaiting_filing"])
        lines.append(clip(f"Awaiting filing ({len(run['awaiting_filing'])}): {names}"))
    if run["questions"]:
        lines.append(f"Questions ({len(run['questions'])}):")
        for number, question in enumerate(run["questions"], start=1):
            answer = question.get("answer")
            options = question.get("options") or []
            text = str(question.get("text", ""))
            if answer not in (None, ""):
                lines.append(f"{number}. {text} → {answer}")
            elif options:
                lines.append(f"{number}. {text} [{' / '.join(str(option) for option in options)}]")
            else:
                lines.append(f"{number}. {text}")
    return lines


def format_brief(run):
    return "\n".join(brief_lines(run)) + "\n"


# --- details (--details) ----------------------------------------------------

def _cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def _table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(value) for value in row) + " |" for row in rows]
    return lines


def _section(title, headers, rows):
    if not rows:
        return f"{title}: none"
    return "\n".join([f"{title}:", "", *_table(headers, rows)])


def summary_line(counts):
    filtered_part = str(counts["filtered"])
    if counts["filtered_by_type"]:
        detail = ", ".join(f"{kind} {n}" for kind, n in sorted(counts["filtered_by_type"].items()))
        filtered_part += f" ({detail})"
    return (
        f"Plan: create {counts['create']}, update {counts['update']} "
        f"(reprioritize {counts['reprioritize']}), skip {counts['skip']}, "
        f"file {counts['file']}, unfiled {counts['unfiled']}, "
        f"awaiting filing {counts['awaiting']}, questions {counts['questions']}, "
        f"filtered {filtered_part}"
    )


def input_rows(run):
    rows = []
    for item in run["inputs"]:
        read, total = item.get("pages_read"), item.get("pages_total")
        pages = f"{'-' if read is None else read}/{'-' if total is None else total}"
        skipped = item.get("pages_skipped") or 0
        if skipped:
            pages += f" (skipped {skipped}: {item.get('skipped_reason') or 'no reason given'})"
        summary = " ".join(str(item.get("summary") or "").split())
        if len(summary) > SUMMARY_CUT:
            summary = summary[:SUMMARY_CUT - 1] + "\u2026"
        rows.append((item.get("file", ""), item.get("kind", ""), pages, summary or "-"))
    return sorted(rows, key=lambda row: str(row[0]))


def todoist_rows(run):
    rows = []
    for op in run["todoist_ops"]:
        changes = op.get("changes") if isinstance(op.get("changes"), dict) else {}
        due = op.get("due")
        if not due and isinstance(changes.get("due"), list) and len(changes["due"]) == 2:
            due = changes["due"][1]
        priority = op.get("priority")
        if not priority and "priority" in changes:
            priority = changes["priority"][1]
        title = op.get("content") if op.get("op") == "create" else ""
        rows.append((
            op.get("status", ""), op.get("op", ""), op.get("key", ""), title or "",
            due or "", priority or "", op.get("source", ""),
        ))
    rows.sort(key=lambda row: (OP_ORDER.get(row[1], 3), str(row[2]), str(row[6]), str(row[0]), str(row[4])))
    return rows


def reprioritize_rows(run):
    rows = []
    for op in run["todoist_ops"]:
        if is_reprioritize(op):
            old, new = op["changes"]["priority"]
            rows.append((op.get("key", ""), old, new))
    return sorted(rows, key=lambda row: str(row[0]))


def file_rows(run):
    rows = []
    for op in run["file_ops"]:
        detail = op.get("dest") or op.get("reason") or ""
        rows.append((op.get("file", ""), op.get("action", ""), detail, op.get("status", "")))
    return sorted(rows, key=lambda row: (ACTION_ORDER.get(row[1], 3), str(row[0])))


def unfiled_rows(run):
    return sorted(
        ((op.get("file", ""), op.get("reason") or "") for op in run["file_ops"] if op.get("action") == "leave"),
        key=lambda row: str(row[0]),
    )


def awaiting_rows(run):
    return sorted(
        ((item.get("file", ""), item.get("size_bytes", ""), item.get("reason") or "")
         for item in run["awaiting_filing"]),
        key=lambda row: str(row[0]),
    )


def question_rows(run):
    rows = []
    for question in run["questions"]:
        options = question.get("options") or []
        answer = question.get("answer")
        rows.append((
            question.get("id", ""),
            question.get("text", ""),
            "; ".join(str(option) for option in options),
            answer if answer not in (None, "") else "open",
        ))
    return sorted(rows, key=lambda row: str(row[0]))


def filtered_rows(run):
    return sorted(
        (str(item.get("type", "")), str(item.get("title", "")), str(item.get("source", "")))
        for item in run["filtered"]
    )


def format_details(run):
    counts = count_summary(run)
    sections = [
        summary_line(counts),
        _section("Inputs", ["File", "Kind", "Pages read", "Summary"], input_rows(run)),
        _section("Todoist operations",
                 ["Status", "Op", "Key", "Title", "Due", "Priority", "Source"],
                 todoist_rows(run)),
    ]
    reprio = reprioritize_rows(run)
    if reprio:
        sections.append(_section("Priority changes", ["Key", "Old", "New"], reprio))
    sections += [
        _section("File operations", ["File", "Action", "Dest or reason", "Status"], file_rows(run)),
        _section("Unfiled items", ["File", "Reason"], unfiled_rows(run)),
        _section("Awaiting filing", ["File", "Size (bytes)", "Reason"], awaiting_rows(run)),
        _section("Questions", ["ID", "Question", "Options", "Answer"], question_rows(run)),
        _section("Filtered out at this detail level", ["Type", "Title", "Source"], filtered_rows(run)),
    ]
    return "\n\n".join(sections) + "\n"


# --- log (--log) --------------------------------------------------------------

def _md_cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _md_table(headers, rows):
    """A markdown table, or the word none for no rows."""
    if not rows:
        return "none"
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_md_cell(value) for value in row) + " |" for row in rows]
    return "\n".join(lines)


def _log_section(title, headers, rows):
    return f"## {title} ({len(rows)})\n\n{_md_table(headers, rows)}"


def change_text(op):
    """The change column of the Todoist table: a due date for a create, the changes for an
    update, the reason for a skip."""
    if op.get("op") == "skip":
        return str(op.get("reason") or "")
    if op.get("op") == "create":
        return f"due {short_date(op.get('due'))}" if op.get("due") else ""
    changes = op.get("changes") if isinstance(op.get("changes"), dict) else {}
    pieces = []
    for field, pair in changes.items():
        if not (isinstance(pair, list) and len(pair) == 2):
            continue
        old, new = pair
        if field == "due":
            pieces.append(f"due {short_date(old)} → {short_date(new)}")
        else:
            pieces.append(f"{field} {old} → {new}")
    return "; ".join(pieces)


def format_log(run):
    inputs = [
        (item.get("file", ""), item.get("kind", ""), item.get("source_date") or "-",
         _pages_text(item), " ".join(str(item.get("summary") or "").split()) or "-")
        for item in sorted(run["inputs"], key=lambda item: str(item.get("file", "")))
    ]
    todoist = [
        (op.get("op", ""), op.get("key", ""), op.get("content") or "", change_text(op),
         op.get("priority") or "", op.get("source", ""), op.get("status", ""))
        for op in sorted(run["todoist_ops"], key=lambda op: (OP_ORDER.get(op.get("op"), 3), str(op.get("key", ""))))
    ]
    past = [(item.get("source", ""), item.get("title", ""), item.get("due", ""))
            for item in run["past"]]
    filtered = [(item.get("source", ""), item.get("title", ""), item.get("type", ""), item.get("reason", ""))
                for item in run["filtered"]]
    files = [
        (op.get("file", ""), op.get("dest") or "(left in in/)", op.get("status", ""), op.get("reason") or op.get("error") or "")
        for op in sorted(run["file_ops"], key=lambda op: (ACTION_ORDER.get(op.get("action"), 3), str(op.get("file", ""))))
    ]
    questions = [
        (question.get("text", ""),
         question.get("answer") if question.get("answer") not in (None, "") else "open")
        for question in run["questions"]
    ]
    sections = [
        _log_section("Inputs", ["File", "Kind", "Source date", "Pages read", "Summary"], inputs),
        _log_section("Todoist changes", ["Action", "Key", "Content", "Change", "Priority", "Source", "Status"], todoist),
        _log_section("Past", ["Source", "Title", "Due"], past),
        _log_section("Filtered", ["Source", "Title", "Type", "Reason"], filtered),
        _log_section("Files", ["File", "Dest", "Status", "Note"], files),
        _log_section("Questions", ["Question", "Answer"], questions),
    ]
    return "\n\n".join(sections) + "\n"


def _pages_text(item):
    read, total = item.get("pages_read"), item.get("pages_total")
    text = f"{'-' if read is None else read}/{'-' if total is None else total}"
    skipped = item.get("pages_skipped") or 0
    if skipped:
        text += f" (skipped {skipped}: {item.get('skipped_reason') or 'no reason given'})"
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description="Print the plan of a secretary run file.")
    parser.add_argument("run_file", help="path to the run file")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--details", action="store_true", help="print the full tables")
    mode.add_argument("--log", action="store_true", help="print the log tables as markdown")
    args = parser.parse_args(argv)
    try:
        run = load_run(args.run_file)
    except ShapeError as exc:
        sys.stderr.write(f"plan_summary.py: {exc}\n")
        return 2
    if args.log:
        sys.stdout.write(format_log(run))
    elif args.details:
        sys.stdout.write(format_details(run))
    else:
        sys.stdout.write(format_brief(run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
