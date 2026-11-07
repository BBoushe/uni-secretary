#!/usr/bin/env python3
"""Append one row per lecture deck to the unit's lecture summaries table.

Usage:
    python3 scripts/append_summaries.py <run-file> --root <Courses root>

For every input with is_lecture_deck, summary and summary_index, one row goes
to <root>/<summary_index>. When the file is missing it is created with a
header. A row whose (Deck, Size) pair is already in the table is skipped, so a
rerun appends nothing. Escaping: "|" becomes "\\|", line breaks become spaces.

The run must be in phase filing or closed. A missing parent folder is an error
for that input; the other inputs are still written.

Exit codes: 0 ok, 1 at least one input could not be written (one "error: ..."
line each on stdout), 2 usage error, unreadable run file, wrong phase, or
missing --root.
"""

import argparse
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from _common import ReadError, load_json_object, md_cell, write_atomic  # noqa: E402

ALLOWED_PHASES = ("filing", "closed")
TABLE_HEADER = "| Date | Lecture | Deck | Size | Summary | Topics | Run |"
TABLE_RULE = "|------|---------|------|------|---------|--------|-----|"
DECK_COLUMN, SIZE_COLUMN = 2, 3
UNSPLIT_PIPE = re.compile(r"(?<!\\)\|")


class UsageError(Exception):
    """Bad arguments, unreadable run file, or wrong phase. Exit code 2."""


def split_row(line):
    """Cells of one table row, without the empty ends. Escaped pipes stay inside a cell."""
    return [part.strip() for part in UNSPLIT_PIPE.split(line.strip())[1:-1]]


def existing_keys(text):
    """(Deck, Size) pairs already in the table text."""
    keys = set()
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = split_row(line)
        if len(cells) <= SIZE_COLUMN or cells[0] == "Date" or cells[0].startswith("---"):
            continue
        keys.add((cells[DECK_COLUMN], cells[SIZE_COLUMN]))
    return keys


def make_row(run_id, item):
    """The table cells for one input, already escaped."""
    lecture = item.get("lecture_no")
    size = item.get("size_bytes")
    values = [
        item.get("deck_date") or "undated",
        "-" if lecture is None else lecture,
        item["file"],
        "-" if size is None else size,
        item["summary"],
        "; ".join(item.get("topics") or []),
        run_id,
    ]
    return [md_cell(value) for value in values]


def header_text(unit):
    return (
        f"# {unit} lecture summaries\n\n"
        "Written by secretary, one row per lecture deck. Do not edit the Deck or Size columns.\n\n"
        f"{TABLE_HEADER}\n{TABLE_RULE}\n"
    )


def target_path(root, summary_index):
    """Real path of the table under root, or None when the index has an empty, '.' or '..'
    part, or when the real path (symlinks resolved) is not strictly inside root's real path."""
    parts = summary_index.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    root_real = os.path.realpath(root)
    path_real = os.path.realpath(os.path.join(root_real, *parts))
    if path_real == root_real or os.path.commonpath([root_real, path_real]) != root_real:
        return None
    return path_real


def load_run(path):
    try:
        return load_json_object(path)
    except ReadError as exc:
        raise UsageError(str(exc))


def append_input(root, run_id, item):
    """Append one input's row. Returns (appended, skipped, error message or None)."""
    name = item["file"]
    path = target_path(root, item["summary_index"])
    if path is None:
        return False, False, (
            f"{name}: summary_index '{item['summary_index']}' must stay inside --root "
            "(no empty, '.' or '..' parts, and no link out of the courses root)"
        )

    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        return False, False, f"{name}: folder missing"

    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except UnicodeDecodeError:
            return False, False, f"{name}: {item['summary_index']} is not UTF-8; not changed"
    else:
        if not item.get("unit"):
            return False, False, f"{name}: unit missing, cannot create {item['summary_index']}"
        text = header_text(item["unit"])

    row = make_row(run_id, item)
    if (row[DECK_COLUMN], row[SIZE_COLUMN]) in existing_keys(text):
        return False, True, None

    if text and not text.endswith("\n"):
        text += "\n"
    text += "| " + " | ".join(row) + " |\n"
    try:
        write_atomic(path, text)
    except OSError as exc:
        return False, False, f"{name}: cannot write {item['summary_index']}: {exc.strerror or exc}"
    return True, False, None


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Append lecture deck rows to the unit's lecture summaries table.",
        epilog="Exit codes: 0 ok, 1 an input could not be written, 2 usage, read or phase error.",
    )
    parser.add_argument("run_file", help="path to the run file")
    parser.add_argument("--root", required=True, help="the Courses root folder")
    args = parser.parse_args(argv)

    try:
        run = load_run(args.run_file)
        phase = run.get("phase")
        if phase not in ALLOWED_PHASES:
            raise UsageError(
                f"run phase is {phase!r}; append_summaries.py runs only in phases "
                f"{' or '.join(ALLOWED_PHASES)}"
            )
        if not os.path.isdir(args.root):
            raise UsageError(f"--root is not a folder: {args.root}")
    except UsageError as exc:
        sys.stderr.write(f"append_summaries.py: {exc}\n")
        return 2

    run_id = run.get("run_id", "")
    appended = skipped = 0
    errors = []
    inputs = run.get("inputs") if isinstance(run.get("inputs"), list) else []
    for item in inputs:
        if not isinstance(item, dict):
            continue
        if not (item.get("is_lecture_deck") is True and item.get("summary") and item.get("summary_index")):
            continue
        if not isinstance(item.get("file"), str) or not item["file"]:
            errors.append("(input without a file name): cannot append its row")
            continue
        try:
            wrote, dup, error = append_input(args.root, run_id, item)
        except OSError as exc:
            wrote, dup, error = False, False, f"{item['file']}: {exc.strerror or exc}"
        if error:
            errors.append(error)
        elif dup:
            skipped += 1
        elif wrote:
            appended += 1

    for error in errors:
        print(f"error: {error}")
    print(f"appended {appended}, skipped {skipped}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
