#!/usr/bin/env python3
"""Set the status of todoist_ops or file_ops in a run file, and nothing else.

Usage:
    python3 scripts/run_status.py --run-file <path> --key KEY [--key KEY ...]
        --status STATUS [--todoist-id ID] [--error TEXT]
    python3 scripts/run_status.py --run-file <path> --file NAME [--file NAME ...]
        --status STATUS

--key targets the todoist_ops with that key whose op is not "skip". Each key
must match exactly one such op. --file targets the file_ops with that file
name, exactly one per name. Only status, todoist_id and error change; the rest
of the run file is written back as it was read. --todoist-id is allowed with
one --key only. --error is required with status failed. With any other status,
error is dropped unless --error is given. The file is saved atomically.

Todoist statuses: pending, sent, done, failed, skipped.
File statuses: pending, done, failed, skipped.

Prints "updated <n>: <ids> -> <status>".
Exit codes: 0 updated; 2 usage, run-file, status or write error, with nothing
written and a message on stderr.
"""

import argparse
import os
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import move_files  # noqa: E402  (load_run, write_run, RunFileError)

TODOIST_STATUSES = ("pending", "sent", "done", "failed", "skipped")
FILE_STATUSES = ("pending", "done", "failed", "skipped")


class UsageError(Exception):
    """The arguments do not match the run file. Exit code 2, nothing written."""


def select_ops(run, args):
    if args.todoist_id and (args.file or len(args.key) != 1):
        raise UsageError("--todoist-id needs exactly one --key")
    if args.key:
        ops = [op for op in run.get("todoist_ops", [])
               if isinstance(op, dict) and op.get("op") != "skip"]
        field, names, statuses = "key", args.key, TODOIST_STATUSES
    else:
        ops = [op for op in run.get("file_ops", []) if isinstance(op, dict)]
        field, names, statuses = "file", args.file, FILE_STATUSES
    if args.status not in statuses:
        raise UsageError(f"status {args.status!r} is not allowed here; use one of {', '.join(statuses)}")
    if args.status == "failed" and not args.error:
        raise UsageError("status failed needs --error TEXT")
    chosen = []
    for name in names:
        matches = [op for op in ops if op.get(field) == name]
        if len(matches) != 1:
            raise UsageError(f"{field} {name!r} matches {len(matches)} ops; need exactly one")
        chosen.append(matches[0])
    return chosen


def main(argv=None):
    parser = argparse.ArgumentParser(description="Set the status of todoist_ops or file_ops in a run file.")
    parser.add_argument("--run-file", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--key", action="append")
    group.add_argument("--file", action="append")
    parser.add_argument("--status", required=True)
    parser.add_argument("--todoist-id")
    parser.add_argument("--error")
    args = parser.parse_args(argv)

    try:
        run = move_files.load_run(args.run_file)
        ops = select_ops(run, args)
    except (move_files.RunFileError, UsageError) as exc:
        sys.stderr.write(f"run_status.py: {exc}\n")
        return 2

    names = args.key or args.file
    for op in ops:
        op["status"] = args.status
        if args.todoist_id:
            op["todoist_id"] = args.todoist_id
        if args.error:
            op["error"] = args.error
        else:
            op.pop("error", None)
    try:
        move_files.write_run(run, args.run_file)
    except OSError as exc:
        sys.stderr.write(f"run_status.py: could not write the run file ({exc.strerror or exc}); nothing changed\n")
        return 2
    print(f"updated {len(ops)}: {', '.join(names)} -> {args.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
