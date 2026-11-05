#!/usr/bin/env python3
"""Execute the pending file_ops of a secretary run file.

Usage:
    python3 scripts/move_files.py --run-file <path> [--dry-run]

The run file lives at <scope>/in/.secretary-run.json while active, or at
<scope>/out/<run_id>.run.json after it closed. Sources are always taken from
the scope's in/ folder, so a closed run can be resumed from out/.

The script refuses to run unless the run's phase is logging, filing or closed.
Only file_ops with status "pending" are processed. Each one ends as:
  done     moved, or already done on an earlier run
  failed   refused or errored; the reason is written to "error"
  blocked  a Todoist op that names this input is not done or skipped yet.
           The op stays "pending" (it is not skipped), so the next run retries it.
           Only a permanently out-of-scope input should be given up by editing
           the run file by hand.
"leave" ops are not touched; they stay pending for /secretary:file.

Each op is written back to the run file as soon as it finishes, so a crash
keeps the moved_to of every completed move.

Nothing is trashed. Messages and screenshots with no clear unit go to a
misc/random_notes folder, which is created when its misc/ parent exists. The
only file operations are move and leave.

Exit codes: 0 no failed file_ops, 1 at least one failed file_op,
2 usage, run-file, phase or write error.
"""

import argparse
import errno
import json
import os
import re
import shutil
import sys
import tempfile

SEMESTER_RE = re.compile(r"s[1-4]_[ws]\d{4}")
COURSE_RE = re.compile(r"MOD\d+-\d{2}_[A-Za-z0-9]+")
COURSE_SUBDIRS = ("homework", "labs", "lectures", "books", "misc")
NOTES_FOLDER = "random_notes"
# Names that can never be a module folder: they are layout names or protected folders.
RESERVED_NAMES = {"homework", "labs", "lectures", "books", "misc", NOTES_FOLDER, "finished", "in", "out"}
CONFIG_MARKER = "secretary.yaml"
SEMESTERS_KEY_RE = re.compile(r"^semesters\s*:", re.MULTILINE)
ALLOWED_PHASES = ("logging", "filing", "closed")
MAX_TARGET_ATTEMPTS = 1000
# os.link errors that mean "hard links not possible here": fall back to a copy.
COPY_FALLBACK_ERRNOS = {errno.EXDEV, errno.EPERM, errno.ENOTSUP}


class RunFileError(Exception):
    """A problem with the run file, its location or its phase. Exit code 2."""


def is_global_config(path):
    """True when the secretary.yaml has a top-level 'semesters' key."""
    try:
        with open(path, encoding="utf-8") as handle:
            return SEMESTERS_KEY_RE.search(handle.read()) is not None
    except (OSError, UnicodeDecodeError):
        return False


def find_courses_root(start):
    """Courses root: the nearest folder, walking up from start, whose
    secretary.yaml has a top-level 'semesters' key. Semester configs have no
    such key, so they are skipped. Returns None at the filesystem root.
    """
    current = os.path.realpath(start)
    while True:
        config = os.path.join(current, CONFIG_MARKER)
        if os.path.isfile(config) and is_global_config(config):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def source_folder(run_dir):
    """Map <scope>/in or <scope>/out to the scope's in/ folder."""
    name = os.path.basename(run_dir)
    if name == "in":
        return run_dir
    if name == "out":
        return os.path.join(os.path.dirname(run_dir), "in")
    raise RunFileError(
        f"run file must be in <scope>/in or <scope>/out, not in {run_dir}"
    )


def load_run(path):
    try:
        with open(path, encoding="utf-8") as handle:
            run = json.load(handle)
    except OSError as exc:
        raise RunFileError(f"cannot read run file: {exc.strerror or exc}")
    except json.JSONDecodeError as exc:
        raise RunFileError(f"run file is not valid JSON: {exc.msg} (line {exc.lineno})")
    if not isinstance(run, dict):
        raise RunFileError("run file must contain a JSON object")
    for key in ("file_ops", "inputs", "todoist_ops"):
        if not isinstance(run.get(key, []), list):
            raise RunFileError(f"run file field '{key}' must be a list")
    return run


def check_phase(run):
    phase = run.get("phase")
    if phase not in ALLOWED_PHASES:
        raise RunFileError(
            f"run phase is {phase!r}; move_files.py runs only in phases "
            f"{', '.join(ALLOWED_PHASES)} (apply and log the run first)"
        )


def write_run(run, path):
    """Write the run file atomically: temp file in the same folder, then os.replace."""
    directory = os.path.dirname(path)
    mode = os.stat(path).st_mode & 0o777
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


def is_module_folder(name):
    """A module folder: relative, no leading dot, no slash or backslash, no control
    characters, not a reserved name (compared case-insensitively)."""
    return (
        bool(name)
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
        and not any(ord(char) < 32 for char in name)
        and name.casefold() not in {reserved.casefold() for reserved in RESERVED_NAMES}
    )


def module_problem(module):
    """Why a module folder name is refused, or None when it is valid."""
    if module.casefold() in {reserved.casefold() for reserved in RESERVED_NAMES}:
        return f"module folder {module!r} is a reserved layout name"
    if not is_module_folder(module):
        return f"module folder {module!r} is not a valid folder name (control characters, slashes and dots at the start are refused)"
    return None


def check_dest(dest):
    """Return (relative_dest, None) for a known layout, or (None, reason).

    Known layouts:
      <semester>/<course-folder>/{homework,labs,lectures,books,misc}/
      <semester>/<course-folder>/<module-folder>/{homework,labs,lectures,books,misc}/
      <semester>/<course-folder>/misc/random_notes/
      <semester>/<course-folder>/<module-folder>/misc/random_notes/
      <semester>/misc/misc/
      <semester>/misc/random_notes/
    A module folder may contain '&' (for example E&P). Reserved names are refused.
    """
    if not isinstance(dest, str) or not dest.strip():
        return None, "move has no destination"
    if dest.startswith("/"):
        return None, "destination must be relative to the courses root"
    parts = [part for part in dest.split("/") if part]
    if any(part in (".", "..") for part in parts):
        return None, "destination may not contain '.' or '..'"
    if any(part.casefold() == "finished" for part in parts):
        return None, "finished/ folders are never touched"
    if not parts or not SEMESTER_RE.fullmatch(parts[0]):
        pass  # the layouts below all start with a semester; anything else is unknown
    elif len(parts) == 3:
        if COURSE_RE.fullmatch(parts[1]) and parts[2] in COURSE_SUBDIRS:
            return os.path.join(*parts), None
        if parts[1] == "misc" and parts[2] in ("misc", NOTES_FOLDER):
            return os.path.join(*parts), None
    elif len(parts) == 4 and COURSE_RE.fullmatch(parts[1]):
        if parts[2] == "misc" and parts[3] == NOTES_FOLDER:
            return os.path.join(*parts), None
        problem = module_problem(parts[2])
        if problem:
            return None, problem
        if parts[3] in COURSE_SUBDIRS:
            return os.path.join(*parts), None
    elif len(parts) == 5 and COURSE_RE.fullmatch(parts[1]):
        problem = module_problem(parts[2])
        if problem:
            return None, problem
        if parts[3] == "misc" and parts[4] == NOTES_FOLDER:
            return os.path.join(*parts), None
    return None, (
        f"unknown destination layout {dest!r}; expected "
        f"<semester>/<course-folder>/{{{','.join(COURSE_SUBDIRS)}}}/, "
        f"<semester>/<course-folder>/misc/{NOTES_FOLDER}/, "
        "<semester>/<course-folder>/<module-folder>/{subdir}/ or <semester>/misc/{misc,random_notes}/"
    )


REPRIORITIZE_SOURCE = "reprioritize"


def is_priority_only_update(op):
    """A reprioritize update: an update whose only change is priority, sourced 'reprioritize'."""
    changes = op.get("changes")
    return (
        op.get("op") == "update"
        and op.get("source") == REPRIORITIZE_SOURCE
        and isinstance(changes, dict)
        and set(changes) == {"priority"}
    )


def names_file(text, name):
    """True if text names the file as a whole token.

    The name must not be part of a longer name: it must not be followed by a
    letter, digit, '_' or '-', nor by '.' and a letter or digit. It may be
    preceded by a space, a bracket, a comma or the start of the text.
    """
    pattern = re.compile(
        r"(?<![A-Za-z0-9_.\-])" + re.escape(name) + r"(?![A-Za-z0-9_\-]|\.[A-Za-z0-9])",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def unique_name_path(directory, name, counter):
    """Candidate path for the given clash counter: name, then 'name (2)', ..."""
    if counter == 1:
        return os.path.join(directory, name)
    stem, ext = os.path.splitext(name)
    return os.path.join(directory, f"{stem} ({counter}){ext}")


def preview_target(directory, name):
    """The path an exclusive move would use, without moving anything (dry run)."""
    for counter in range(1, MAX_TARGET_ATTEMPTS + 1):
        candidate = unique_name_path(directory, name, counter)
        if not os.path.lexists(candidate):
            return candidate
    raise OSError(f"no free name for {name} in {directory}")


def copy_exclusive(source, target):
    """Copy source to target, creating target with 'xb' so an existing file is never replaced.

    Raises FileExistsError if target already exists. On any other failure the
    partial target is removed.
    """
    destination = open(target, "xb")
    try:
        with destination, open(source, "rb") as handle:
            shutil.copyfileobj(handle, destination)
        shutil.copystat(source, target)
    except BaseException:
        if os.path.lexists(target):
            os.unlink(target)
        raise


def exclusive_move(source, directory, name):
    """Move source to directory/name, or to the first free ' (n)' name.

    os.link refuses to replace an existing file, so a target that appears
    between the check and the move is never overwritten. If the link is not
    possible (EXDEV, EPERM or ENOTSUP), the file is copied with an exclusive
    create instead. The source is removed only after the new name exists.
    """
    for counter in range(1, MAX_TARGET_ATTEMPTS + 1):
        target = unique_name_path(directory, name, counter)
        try:
            os.link(source, target)
        except FileExistsError:
            continue
        except OSError as exc:
            if exc.errno not in COPY_FALLBACK_ERRNOS:
                raise
            try:
                copy_exclusive(source, target)
            except FileExistsError:
                continue
        try:
            os.unlink(source)
        except OSError:
            os.unlink(target)
            raise
        return target
    raise OSError(f"no free name for {name} in {directory}")


class Executor:
    def __init__(self, run, root, source_dir, run_path, dry_run):
        self.run = run
        self.root = root
        self.source_dir = source_dir
        self.run_path = run_path
        self.dry_run = dry_run
        self.inputs = {
            item.get("file"): item
            for item in run.get("inputs", [])
            if isinstance(item, dict)
        }
        self.todoist_ops = [op for op in run.get("todoist_ops", []) if isinstance(op, dict)]
        self.tally = {"moved": 0, "random_notes": 0, "failed": 0, "blocked": 0}

    def blocking_ops(self, file_name):
        """Todoist ops that name this file as a whole token and are not done or skipped.

        Pending, sent and failed ops all block; done and skipped ops do not.
        """
        for op in self.todoist_ops:
            if op.get("status") in ("done", "skipped"):
                continue
            if names_file(str(op.get("source", "")), file_name):
                yield op

    def unnamed_open_ops(self):
        """Open Todoist ops (not done or skipped) whose source names no input.

        Such an op cannot be tied to a file, so the run fails closed: nothing is
        moved until it is resolved.
        """
        names = [name for name in self.inputs if isinstance(name, str) and name]
        for op in self.todoist_ops:
            if op.get("status") in ("done", "skipped"):
                continue
            if is_priority_only_update(op):
                continue
            source = str(op.get("source", ""))
            if not any(names_file(source, name) for name in names):
                yield op

    def process(self, op):
        """Return (status, detail). 'unchanged' and 'blocked' leave the op as it is."""
        file_name = op.get("file", "")
        action = op.get("action")

        if not isinstance(file_name, str) or file_name in ("", ".", "..") or os.path.basename(file_name) != file_name:
            return "failed", "file must be a plain file name in in/"
        if file_name == os.path.basename(self.run_path) or file_name.startswith(".secretary-"):
            return "failed", "run files and .secretary-* files are never moved"

        if action == "leave":
            return "unchanged", "unfiled, stays in in/ for /secretary:file"

        blocker = next(self.blocking_ops(file_name), None)
        if blocker is not None:
            key = blocker.get("key", "?")
            return "blocked", f"Todoist op {key} is {blocker.get('status')}; retry on the next run"

        if action == "move":
            return self.move(op, file_name)
        return "failed", f"unknown action {action!r}"

    def move(self, op, file_name):
        rel_dest, problem = check_dest(op.get("dest"))
        if problem:
            return "failed", problem

        lexical = os.path.join(self.root, rel_dest)
        real = os.path.realpath(lexical)
        if real != os.path.normpath(lexical):
            return "failed", "destination path contains a symlink; refused"
        if os.path.commonpath([self.root, real]) != self.root:
            return "failed", "destination resolves outside the courses root"
        if any(part.casefold() == "finished" for part in os.path.relpath(real, self.root).split(os.sep)):
            return "failed", "finished/ folders are never touched"
        if not os.path.isdir(real):
            # Only random_notes may be created, and only where its misc/ parent exists.
            if os.path.basename(real) == NOTES_FOLDER and os.path.isdir(os.path.dirname(real)):
                if not self.dry_run:
                    os.mkdir(real)
            else:
                return "failed", f"destination folder does not exist and is never created: {rel_dest}"

        source = os.path.join(self.source_dir, file_name)
        if os.path.islink(source):
            return "failed", "source is a symlink; refused"
        if not os.path.lexists(source):
            # Already moved on an earlier run: the copy is where we put it.
            previous = op.get("moved_to")
            if isinstance(previous, str) and os.path.isfile(os.path.join(self.root, previous)):
                return "done", f"already moved to {previous}"
            existing = os.path.join(real, file_name)
            if os.path.isfile(existing):
                expected = self.inputs.get(file_name, {}).get("size_bytes")
                if isinstance(expected, int) and not isinstance(expected, bool):
                    actual = os.path.getsize(existing)
                    if actual != expected:
                        return "failed", (
                            f"source is gone and {os.path.join(rel_dest, file_name)} is {actual} bytes, "
                            f"but inputs says {expected}; not marked done"
                        )
                return "done", f"already in {rel_dest}"
            return "failed", "source file not found in in/ and no copy at the destination"
        if not os.path.isfile(source):
            return "failed", "source is not a regular file"

        if self.dry_run:
            target = preview_target(real, file_name)
        else:
            try:
                target = exclusive_move(source, real, file_name)
            except OSError as exc:
                return "failed", f"move failed: {exc.strerror or exc}"
        target_rel = os.path.relpath(target, self.root)
        op["moved_to"] = target_rel
        return "done", f"-> {target_rel}"

    def count(self, status, op):
        """Tally one finished op: done moves (random_notes ones too), failed and blocked."""
        if status == "blocked":
            self.tally["blocked"] += 1
        elif status == "failed":
            self.tally["failed"] += 1
        elif status == "done" and op.get("action") == "move":
            self.tally["moved"] += 1
            if str(op.get("dest", "")).rstrip("/").endswith("misc/" + NOTES_FOLDER):
                self.tally["random_notes"] += 1

    def execute(self, report):
        """Process pending ops in order. Each result goes to report() and,
        unless this is a dry run, the run file is rewritten before the next op."""
        closed_reason = None
        unnamed = next(self.unnamed_open_ops(), None)
        if unnamed is not None:
            closed_reason = (
                f"Todoist op {unnamed.get('key', '?')} has source {unnamed.get('source', '')!r}, "
                "which names no input; nothing is moved until it does"
            )

        results = 0
        for op in self.run.get("file_ops", []):
            if not isinstance(op, dict) or op.get("status") != "pending":
                continue
            if closed_reason is not None and op.get("action") == "move":
                results += 1
                self.tally["blocked"] += 1
                report("blocked", op.get("action", "?"), op.get("file", "?"), closed_reason)
                continue
            try:
                status, detail = self.process(op)
            except OSError as exc:
                status, detail = "failed", f"OS error: {exc.strerror or exc}"
            results += 1
            self.count(status, op)
            if status not in ("unchanged", "blocked"):
                op["status"] = status
                if status == "done":
                    op.pop("error", None)
                else:
                    op["error"] = detail
                if not self.dry_run:
                    write_run(self.run, self.run_path)
            report(status, op.get("action", "?"), op.get("file", "?"), detail)
        return results


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Execute the pending file_ops of a secretary run file. "
            "Blocked ops stay pending (not skipped) and are retried on the next run."
        )
    )
    parser.add_argument("--run-file", required=True, help="path to the run file")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print the planned actions and change nothing",
    )
    args = parser.parse_args(argv)

    run_path = os.path.abspath(args.run_file)
    try:
        run = load_run(run_path)
        check_phase(run)
        run_dir = os.path.dirname(run_path)
        source_dir = os.path.realpath(source_folder(run_dir))
        root = find_courses_root(run_dir)
        if root is None:
            raise RunFileError(
                f"no {CONFIG_MARKER} with a top-level 'semesters' key found above {run_dir}"
            )
    except RunFileError as exc:
        sys.stderr.write(f"move_files.py: {exc}\n")
        return 2

    prefix = "[dry-run] " if args.dry_run else ""

    def report(status, action, file_name, detail):
        print(f"{prefix}{status:<9} {action:<5} {file_name}: {detail}", flush=True)

    executor = Executor(run, root, source_dir, run_path, args.dry_run)
    try:
        count = executor.execute(report)
    except OSError as exc:
        sys.stderr.write(
            f"move_files.py: could not write the run file ({exc.strerror or exc}). "
            "File operations done so far may not be recorded in it; check the "
            "run folder before rerunning.\n"
        )
        return 2

    if count == 0:
        print(f"{prefix}no pending file_ops")
    tally = executor.tally
    print(f"{prefix}moved={tally['moved']} random_notes={tally['random_notes']} "
          f"failed={tally['failed']} blocked={tally['blocked']}")

    any_failed = any(
        isinstance(op, dict) and op.get("status") == "failed"
        for op in run.get("file_ops", [])
    )
    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
