"""Tests for scripts/move_files.py.

Each test builds a temporary Courses tree:
    Courses/secretary.yaml                      (top-level 'semesters' key)
    Courses/s1_w2026/{secretary.yaml,in,out}
    Courses/s1_w2026/MOD1-01_IDSE/{books,homework/finished,labs/finished,lectures,misc}
    Courses/s1_w2026/misc/misc

Nothing is trashed: messages go to misc/random_notes folders, which move_files.py
creates when their misc/ parent exists. Stdlib only.
"""

import errno
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "move_files.py")

_spec = importlib.util.spec_from_file_location("move_files", SCRIPT)
move_files = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(move_files)

COURSE = "MOD1-01_IDSE"
RUN_NAME = ".secretary-run.json"
GLOBAL_CONFIG = (
    "version: 1\n"
    "output_language: en\n"
    "default_detail_level: balanced\n"
    "semesters:\n"
    "  - id: s1_w2026\n"
    "    folder: s1_w2026\n"
    "    start: 2026-10-19\n"
    "    end: 2027-02-13\n"
)
SEMESTER_CONFIG = "version: 1\nsemester: s1_w2026\n"


def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def read_file(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def move_op(file_name, dest, status="pending"):
    return {"file": file_name, "action": "move", "dest": dest,
            "reason": "test", "status": status}


def notes_op(file_name, status="pending"):
    """A message filed to the semester's misc/random_notes folder."""
    return move_op(file_name, "s1_w2026/misc/random_notes/", status=status)


def input_entry(file_name, kind):
    return {"file": file_name, "kind": kind, "source_date": None}


def todoist_op(key, source, status="done"):
    return {"op": "create", "key": key, "uuid": "u-" + key, "content": "task",
            "source": source, "status": status}


class MoveFilesTestCase(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="secretary-move-")
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

        self.courses = os.path.join(self.base, "Courses")
        self.sem = os.path.join(self.courses, "s1_w2026")
        self.inbox = os.path.join(self.sem, "in")
        self.outbox = os.path.join(self.sem, "out")
        self.course_dir = os.path.join(self.sem, COURSE)
        self.notes_dir = os.path.join(self.sem, "misc", "random_notes")

        write_file(os.path.join(self.courses, "secretary.yaml"), GLOBAL_CONFIG)
        write_file(os.path.join(self.sem, "secretary.yaml"), SEMESTER_CONFIG)
        os.makedirs(self.outbox, exist_ok=True)
        os.makedirs(self.inbox, exist_ok=True)
        for sub in ("books", "homework/finished", "labs/finished", "lectures", "misc"):
            os.makedirs(os.path.join(self.course_dir, sub), exist_ok=True)
        os.makedirs(os.path.join(self.sem, "misc", "misc"), exist_ok=True)

    # helpers ------------------------------------------------------------

    def make_run(self, file_ops, todoist_ops=(), inputs=(), folder=None,
                 name=RUN_NAME, phase="filing"):
        folder = folder or self.inbox
        run = {
            "run_id": "2026-11-02T1430_s1_IDSE",
            "mode": "process",
            "scope": "Courses/s1_w2026/in",
            "semesters": ["s1_w2026"],
            "projects": {"s1_w2026": "Masters S1 W2026"},
            "lookup_since": "2026-10-19",
            "phase": phase,
            "inputs": list(inputs),
            "todoist_ops": list(todoist_ops),
            "file_ops": list(file_ops),
            "questions": [],
        }
        path = os.path.join(folder, name)
        self.write_run(path, run)
        return path

    def write_run(self, path, run):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(run, handle, indent=2)

    def load_run(self, path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def run_script(self, run_path, *extra):
        return subprocess.run(
            [sys.executable, SCRIPT, "--run-file", run_path, *extra],
            capture_output=True, text=True,
        )

    def in_file(self, name):
        return os.path.join(self.inbox, name)

    def lecture_dir(self):
        return os.path.join(self.course_dir, "lectures")


class MoveTests(MoveFilesTestCase):

    def test_move_with_clash_suffix_never_overwrites(self):
        write_file(self.in_file("IDSE_L05.pdf"), "new slides")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "old slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "done")
        expected = os.path.join("s1_w2026", COURSE, "lectures", "IDSE_L05 (2).pdf")
        self.assertEqual(op["moved_to"], expected)
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")), "old slides")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05 (2).pdf")), "new slides")
        self.assertFalse(os.path.exists(self.in_file("IDSE_L05.pdf")))

    def test_clash_suffix_counts_up(self):
        write_file(self.in_file("IDSE_L05.pdf"), "third")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "first")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05 (2).pdf"), "second")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05 (3).pdf")), "third")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05 (2).pdf")), "second")

    def test_finished_folder_is_refused(self):
        write_file(self.in_file("IDSE_HW03.pdf"), "homework")
        finished = os.path.join(self.course_dir, "homework", "finished")
        run = self.make_run([move_op("IDSE_HW03.pdf", "s1_w2026/MOD1-01_IDSE/homework/finished/")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("finished", op["error"])
        self.assertTrue(os.path.exists(self.in_file("IDSE_HW03.pdf")))
        self.assertEqual(os.listdir(finished), [])

    def test_symlink_destination_into_finished_is_refused(self):
        # lectures/ is a symlink that points into homework/finished/.
        shutil.rmtree(self.lecture_dir())
        os.symlink(os.path.join(self.course_dir, "homework", "finished"), self.lecture_dir())
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("symlink", op["error"])
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
        self.assertEqual(os.listdir(os.path.join(self.course_dir, "homework", "finished")), [])

    def test_symlink_source_is_refused(self):
        real = os.path.join(self.base, "elsewhere.pdf")
        write_file(real, "slides")
        os.symlink(real, self.in_file("IDSE_L05.pdf"))
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)

        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("symlink", op["error"])
        self.assertTrue(os.path.islink(self.in_file("IDSE_L05.pdf")))
        self.assertEqual(os.listdir(self.lecture_dir()), [])

    def test_unknown_layout_is_refused_and_no_directory_is_created(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/notes/")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertFalse(os.path.exists(os.path.join(self.course_dir, "notes")))
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))

    def test_destination_escape_is_refused(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/homework/../../../../")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))

    def test_missing_destination_folder_is_not_created(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        # AWE has no course folder in this tree, so the destination does not exist.
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-02_AWE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertFalse(os.path.exists(os.path.join(self.sem, "MOD1-02_AWE")))

    def test_semester_misc_destination_is_accepted(self):
        write_file(self.in_file("syllabus-overview.pdf"), "overview")
        run = self.make_run([move_op("syllabus-overview.pdf", "s1_w2026/misc/misc/")])

        self.assertEqual(self.run_script(run).returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(self.sem, "misc", "misc", "syllabus-overview.pdf")))

    def test_rerun_is_idempotent(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 0)
        first = read_file(run)

        second = self.run_script(run)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("no pending file_ops", second.stdout)
        self.assertEqual(read_file(run), first)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")
        self.assertTrue(os.path.exists(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")))

    def test_interrupted_move_is_marked_done_on_rerun(self):
        # Crash after the move, before the status was written: the source is gone
        # and the copy is at the destination. The op is still pending.
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")), "slides")

    def test_missing_source_and_no_copy_fails(self):
        run = self.make_run([move_op("ghost.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")

    def test_each_op_is_saved_before_the_next_one(self):
        # With two moves, a failure in the second must not lose the first moved_to.
        write_file(self.in_file("a.pdf"), "a")
        write_file(self.in_file("b.pdf"), "b")
        run = self.make_run([
            move_op("a.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
            move_op("b.pdf", "s1_w2026/MOD1-01_IDSE/notes/"),  # refused: unknown layout
        ])

        self.assertEqual(self.run_script(run).returncode, 1)

        ops = self.load_run(run)["file_ops"]
        self.assertEqual(ops[0]["status"], "done")
        self.assertEqual(ops[0]["moved_to"], os.path.join("s1_w2026", COURSE, "lectures", "a.pdf"))
        self.assertEqual(ops[1]["status"], "failed")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores file permissions")
    def test_run_file_write_failure_exits_2_with_message(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])
        os.chmod(self.inbox, stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(os.chmod, self.inbox, stat.S_IRWXU)

        result = self.run_script(run)

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("could not write the run file", result.stderr)


class ClashTests(MoveFilesTestCase):

    def test_exclusive_move_never_replaces_a_file_that_appears_late(self):
        # Simulate a file that appears at the target name after the lookup:
        # os.link must fail and the move must move on to the next free name.
        write_file(self.in_file("IDSE_L05.pdf"), "new")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "late arrival")
        source = self.in_file("IDSE_L05.pdf")

        target = move_files.exclusive_move(source, self.lecture_dir(), "IDSE_L05.pdf")

        self.assertEqual(os.path.basename(target), "IDSE_L05 (2).pdf")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")), "late arrival")
        self.assertEqual(read_file(target), "new")
        self.assertFalse(os.path.exists(source))


class TodoistBlockTests(MoveFilesTestCase):

    def test_failed_todoist_op_blocks_and_leaves_op_pending(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        failed = todoist_op("IDSE-LAB-04", "IDSE_L05.pdf p.31", status="failed")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            todoist_ops=[failed],
                            inputs=[input_entry("IDSE_L05.pdf", "document")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("blocked", result.stdout)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "pending")
        self.assertNotIn("error", op)
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
        self.assertEqual(os.listdir(self.lecture_dir()), [])

    def test_pending_and_sent_todoist_ops_block(self):
        for status in ("pending", "sent"):
            with self.subTest(status=status):
                write_file(self.in_file("IDSE_L05.pdf"), "slides")
                op_entry = todoist_op("IDSE-LAB-04", "IDSE_L05.pdf p.31", status=status)
                run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                                    todoist_ops=[op_entry],
                                    inputs=[input_entry("IDSE_L05.pdf", "document")])

                self.assertEqual(self.run_script(run).returncode, 0)

                self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "pending")
                self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
                os.remove(self.in_file("IDSE_L05.pdf"))

    def test_failed_todoist_op_blocks_notes_moves_too(self):
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        failed = todoist_op("AWE-HW-02", "2026-11-02_ilias_awe.md", status="failed")
        run = self.make_run([notes_op("2026-11-02_ilias_awe.md")],
                            todoist_ops=[failed],
                            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "pending")
        self.assertTrue(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))
        self.assertFalse(os.path.exists(self.notes_dir))

    def test_priority_only_reprioritize_update_does_not_block_moves(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        reprioritize = {"op": "update", "key": "AWE-HW-02", "uuid": "r1", "semester": "s1_w2026",
                        "changes": {"priority": ["p3", "p2"]}, "priority": "p2",
                        "source": "reprioritize", "status": "pending"}
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            todoist_ops=[reprioritize])

        self.assertEqual(self.run_script(run).returncode, 0)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")

    def test_done_and_skipped_todoist_ops_do_not_block(self):
        for status in ("done", "skipped"):
            with self.subTest(status=status):
                write_file(self.in_file("IDSE_L05.pdf"), "slides")
                op_entry = todoist_op("IDSE-LAB-04", "IDSE_L05.pdf p.31", status)
                run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                                    todoist_ops=[op_entry],
                                    inputs=[input_entry("IDSE_L05.pdf", "document")])

                self.assertEqual(self.run_script(run).returncode, 0)

                self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")
                os.remove(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"))

    def test_file_name_must_match_as_a_whole_token(self):
        # "IDSE_L05.pdf.bak" names a different file, so it must not block IDSE_L05.pdf.
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        other = todoist_op("IDSE-LAB-04", "IDSE_L05.pdf.bak notes", status="failed")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            todoist_ops=[other],
                            inputs=[input_entry("IDSE_L05.pdf", "document"),
                                    input_entry("IDSE_L05.pdf.bak", "document")])

        self.assertEqual(self.run_script(run).returncode, 0)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")

    def test_file_name_inside_parentheses_still_blocks(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        named = todoist_op("IDSE-LAB-04", "slides (IDSE_L05.pdf), p.31", status="pending")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            todoist_ops=[named],
                            inputs=[input_entry("IDSE_L05.pdf", "document")])

        self.assertEqual(self.run_script(run).returncode, 0)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "pending")


class FailClosedTests(MoveFilesTestCase):

    def test_open_op_whose_source_names_no_input_blocks_all_moves(self):
        # "IDSE_L05 p.3" names no input (no extension), so nothing may be moved.
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        unnamed = todoist_op("IDSE-LAB-04", "IDSE_L05 p.3", status="pending")
        run = self.make_run(
            [move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
             notes_op("2026-11-02_ilias_awe.md")],
            todoist_ops=[unnamed],
            inputs=[input_entry("IDSE_L05.pdf", "document"),
                    input_entry("2026-11-02_ilias_awe.md", "message")],
        )

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("blocked", result.stdout)
        self.assertIn("IDSE-LAB-04", result.stdout)
        ops = self.load_run(run)["file_ops"]
        self.assertEqual([op["status"] for op in ops], ["pending", "pending"])
        self.assertTrue(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))
        self.assertFalse(os.path.exists(self.notes_dir))
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
        self.assertEqual(os.listdir(self.lecture_dir()), [])


class ExclusiveFallbackTests(MoveFilesTestCase):

    def test_copy_fallback_when_hard_links_fail_with_exdev(self):
        write_file(self.in_file("IDSE_L05.pdf"), "new slides")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "old slides")
        source = self.in_file("IDSE_L05.pdf")

        with mock.patch.object(move_files.os, "link",
                               side_effect=OSError(errno.EXDEV, "cross-device link")):
            target = move_files.exclusive_move(source, self.lecture_dir(), "IDSE_L05.pdf")

        self.assertEqual(os.path.basename(target), "IDSE_L05 (2).pdf")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")), "old slides")
        self.assertEqual(read_file(target), "new slides")
        self.assertFalse(os.path.exists(source))

    def test_copy_fallback_never_replaces_a_late_arrival(self):
        write_file(self.in_file("IDSE_L05.pdf"), "new")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "late arrival")
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05 (2).pdf"), "also late")

        with mock.patch.object(move_files.os, "link",
                               side_effect=OSError(errno.EPERM, "not permitted")):
            target = move_files.exclusive_move(self.in_file("IDSE_L05.pdf"),
                                               self.lecture_dir(), "IDSE_L05.pdf")

        self.assertEqual(os.path.basename(target), "IDSE_L05 (3).pdf")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")), "late arrival")
        self.assertEqual(read_file(os.path.join(self.lecture_dir(), "IDSE_L05 (2).pdf")), "also late")

    def test_other_link_errors_are_not_masked(self):
        write_file(self.in_file("IDSE_L05.pdf"), "new")
        with mock.patch.object(move_files.os, "link",
                               side_effect=OSError(errno.EIO, "io error")):
            with self.assertRaises(OSError):
                move_files.exclusive_move(self.in_file("IDSE_L05.pdf"),
                                          self.lecture_dir(), "IDSE_L05.pdf")
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))


class OsErrorTests(MoveFilesTestCase):

    def test_os_error_marks_the_op_failed_without_a_traceback(self):
        # A regular file sits where random_notes should be, so creating the folder fails.
        write_file(self.notes_dir, "x")
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        run = self.make_run([notes_op("2026-11-02_ilias_awe.md")],
                            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("OS error", op["error"])
        self.assertTrue(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))


class SizeCheckTests(MoveFilesTestCase):

    def test_existing_destination_must_match_expected_size(self):
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "abc")  # 3 bytes
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            inputs=[{"file": "IDSE_L05.pdf", "kind": "document",
                                     "source_date": None, "size_bytes": 5}])

        self.assertEqual(self.run_script(run).returncode, 1)

        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("not marked done", op["error"])

    def test_existing_destination_with_matching_size_is_done(self):
        write_file(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"), "abcde")  # 5 bytes
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            inputs=[{"file": "IDSE_L05.pdf", "kind": "document",
                                     "source_date": None, "size_bytes": 5}])

        self.assertEqual(self.run_script(run).returncode, 0)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")


class NestedDestTests(MoveFilesTestCase):
    """Destinations inside a course module: <semester>/<course>/<module>/<subdir>/."""

    def make_container(self):
        base = os.path.join(self.sem, "MOD1-05_SaTS1")
        for module in ("CPC", "E&P"):
            for sub in ("lectures", "homework", "labs", "books", "misc"):
                os.makedirs(os.path.join(base, module, sub), exist_ok=True)
        return base

    def test_module_destination_with_ampersand_is_moved(self):
        self.make_container()
        write_file(self.in_file("EP_L02.pdf"), "slides")
        run = self.make_run([move_op("EP_L02.pdf", "s1_w2026/MOD1-05_SaTS1/E&P/lectures/")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "done")
        self.assertEqual(op["moved_to"], os.path.join("s1_w2026", "MOD1-05_SaTS1", "E&P", "lectures", "EP_L02.pdf"))
        self.assertTrue(os.path.exists(os.path.join(self.sem, "MOD1-05_SaTS1", "E&P", "lectures", "EP_L02.pdf")))

    def test_reserved_module_name_is_refused(self):
        # lectures/lectures/ would look like a module called "lectures": refused even though it exists.
        os.makedirs(os.path.join(self.course_dir, "lectures", "lectures"))
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)

        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("reserved", op["error"])
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))

    def test_every_reserved_name_is_refused_as_a_module_folder(self):
        for name in ("homework", "labs", "books", "misc", "finished", "in", "out"):
            with self.subTest(name=name):
                dest, reason = move_files.check_dest(f"s1_w2026/MOD1-01_IDSE/{name}/lectures/")
                self.assertIsNone(dest)
                # 'finished' has its own refusal message; the others say "reserved".
                self.assertTrue("reserved" in reason or "finished" in reason, reason)

    def test_module_destination_must_exist_and_is_never_created(self):
        self.make_container()
        write_file(self.in_file("EP_L03.pdf"), "slides")
        run = self.make_run([move_op("EP_L03.pdf", "s1_w2026/MOD1-05_SaTS1/UML/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)

        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertFalse(os.path.exists(os.path.join(self.sem, "MOD1-05_SaTS1", "UML")))

    def test_traversal_through_a_module_is_refused(self):
        self.make_container()
        write_file(self.in_file("EP_L04.pdf"), "slides")
        run = self.make_run([move_op("EP_L04.pdf", "s1_w2026/MOD1-05_SaTS1/E&P/../../MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertTrue(os.path.exists(self.in_file("EP_L04.pdf")))

    def test_finished_inside_a_module_is_refused(self):
        self.make_container()
        finished = os.path.join(self.sem, "MOD1-05_SaTS1", "E&P", "homework", "finished")
        os.makedirs(finished)
        write_file(self.in_file("EP_HW1.pdf"), "homework")
        run = self.make_run([move_op("EP_HW1.pdf", "s1_w2026/MOD1-05_SaTS1/E&P/homework/finished/")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertIn("finished", self.load_run(run)["file_ops"][0]["error"])
        self.assertEqual(os.listdir(finished), [])


class ModuleNameTests(MoveFilesTestCase):

    def test_control_characters_in_a_module_folder_are_refused(self):
        dest, reason = move_files.check_dest("s1_w2026/MOD1-05_SaTS1/E\x01P/lectures/")
        self.assertIsNone(dest)
        self.assertIn("not a valid folder name", reason)

    def test_reserved_names_are_refused_case_insensitively(self):
        for name in ("Lectures", "FINISHED", "Homework"):
            with self.subTest(name=name):
                dest, reason = move_files.check_dest(f"s1_w2026/MOD1-01_IDSE/{name}/lectures/")
                self.assertIsNone(dest)
                self.assertTrue("reserved" in reason or "finished" in reason, reason)

    def test_module_folder_with_ampersand_and_spaces_is_accepted(self):
        dest, reason = move_files.check_dest("s1_w2026/MOD1-05_SaTS1/E&P 2026/lectures/")
        self.assertEqual(dest, os.path.join("s1_w2026", "MOD1-05_SaTS1", "E&P 2026", "lectures"))
        self.assertIsNone(reason)


class PhaseTests(MoveFilesTestCase):

    def test_refused_in_active_phases_and_nothing_changes(self):
        for phase in ("planning", "awaiting_confirmation", "applying"):
            with self.subTest(phase=phase):
                write_file(self.in_file("IDSE_L05.pdf"), "slides")
                run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                                    phase=phase)
                before = read_file(run)

                result = self.run_script(run)

                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("phase", result.stderr)
                self.assertEqual(read_file(run), before)
                self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
                os.remove(self.in_file("IDSE_L05.pdf"))

    def test_allowed_phases_run(self):
        for phase in ("logging", "filing", "closed"):
            with self.subTest(phase=phase):
                write_file(self.in_file("IDSE_L05.pdf"), "slides")
                run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                                    phase=phase)

                self.assertEqual(self.run_script(run).returncode, 0)
                os.remove(os.path.join(self.lecture_dir(), "IDSE_L05.pdf"))


class RandomNotesTests(MoveFilesTestCase):

    def test_semester_random_notes_folder_is_created_when_misc_exists(self):
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        run = self.make_run([notes_op("2026-11-02_ilias_awe.md")],
                            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")])

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(os.path.isdir(self.notes_dir))
        self.assertEqual(read_file(os.path.join(self.notes_dir, "2026-11-02_ilias_awe.md")), "announcement")
        self.assertFalse(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")

    def test_course_level_random_notes_folder_is_created(self):
        write_file(self.in_file("note.txt"), "a note")
        run = self.make_run([move_op("note.txt", "s1_w2026/MOD1-01_IDSE/misc/random_notes/")],
                            inputs=[input_entry("note.txt", "message")])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertTrue(os.path.isfile(os.path.join(self.course_dir, "misc", "random_notes", "note.txt")))

    def test_random_notes_is_not_created_when_its_misc_parent_is_missing(self):
        shutil.rmtree(os.path.join(self.course_dir, "misc"))
        write_file(self.in_file("note.txt"), "a note")
        run = self.make_run([move_op("note.txt", "s1_w2026/MOD1-01_IDSE/misc/random_notes/")],
                            inputs=[input_entry("note.txt", "message")])

        self.assertEqual(self.run_script(run).returncode, 1)

        self.assertFalse(os.path.exists(os.path.join(self.course_dir, "misc")))
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "failed")
        self.assertTrue(os.path.exists(self.in_file("note.txt")))

    def test_module_random_notes_destination_is_accepted(self):
        module_misc = os.path.join(self.course_dir, "CPC", "misc")
        os.makedirs(module_misc)
        write_file(self.in_file("note.txt"), "a note")
        run = self.make_run([move_op("note.txt", "s1_w2026/MOD1-01_IDSE/CPC/misc/random_notes/")],
                            inputs=[input_entry("note.txt", "message")])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertTrue(os.path.isfile(os.path.join(module_misc, "random_notes", "note.txt")))

    def test_random_notes_under_a_non_misc_subfolder_is_refused(self):
        write_file(self.in_file("note.txt"), "a note")
        run = self.make_run([move_op("note.txt", "s1_w2026/MOD1-01_IDSE/labs/random_notes/")],
                            inputs=[input_entry("note.txt", "message")])

        self.assertEqual(self.run_script(run).returncode, 1)
        self.assertIn("reserved layout name", self.load_run(run)["file_ops"][0]["error"])
        self.assertFalse(os.path.exists(os.path.join(self.course_dir, "labs", "random_notes")))

    def test_dry_run_does_not_create_the_folder(self):
        write_file(self.in_file("note.txt"), "a note")
        run = self.make_run([notes_op("note.txt")], inputs=[input_entry("note.txt", "message")])

        result = self.run_script(run, "--dry-run")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(os.path.exists(self.notes_dir))

    def test_trash_is_no_longer_an_action(self):
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        run = self.make_run([{"file": "2026-11-02_ilias_awe.md", "action": "trash", "status": "pending"}],
                            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")])

        self.assertEqual(self.run_script(run).returncode, 1)

        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["status"], "failed")
        self.assertIn("unknown action 'trash'", op["error"])
        self.assertTrue(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))

    def test_no_finder_or_osascript_code_remains(self):
        self.assertFalse(hasattr(move_files, "finder_delete"))
        self.assertFalse(hasattr(move_files, "TRASH_ENV"))
        self.assertFalse(hasattr(move_files, "FinderTimeout"))


class TallyTests(MoveFilesTestCase):

    def last_line(self, result):
        return result.stdout.strip().splitlines()[-1]

    def test_final_line_counts_moves_notes_failures_and_blocks(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        write_file(self.in_file("note.md"), "a message")
        write_file(self.in_file("IDSE_HW03.pdf"), "homework")
        failed_op = todoist_op("IDSE-BLK-01", "IDSE_HW03.pdf p.1", status="failed")
        run = self.make_run(
            [move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
             notes_op("note.md"),
             move_op("missing-note.md", "s1_w2026/MOD1-01_IDSE/lectures/"),
             move_op("IDSE_HW03.pdf", "s1_w2026/MOD1-01_IDSE/homework/")],
            todoist_ops=[failed_op],
            inputs=[input_entry("IDSE_L05.pdf", "document"), input_entry("note.md", "message"),
                    input_entry("missing-note.md", "document"), input_entry("IDSE_HW03.pdf", "document")],
        )

        result = self.run_script(run)

        self.assertEqual(self.last_line(result), "moved=2 random_notes=1 failed=1 blocked=1")

    def test_failed_moves_are_counted(self):
        run = self.make_run([move_op("nope.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            inputs=[input_entry("nope.pdf", "document")])
        result = self.run_script(run)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.last_line(result), "moved=0 random_notes=0 failed=1 blocked=0")

    def test_dry_run_prints_the_same_tally_prefix_and_changes_nothing(self):
        write_file(self.in_file("note.md"), "a message")
        run = self.make_run([notes_op("note.md")], inputs=[input_entry("note.md", "message")])
        result = self.run_script(run, "--dry-run")
        self.assertEqual(self.last_line(result), "[dry-run] moved=1 random_notes=1 failed=0 blocked=0")
        self.assertTrue(os.path.exists(self.in_file("note.md")))

    def test_no_pending_ops_still_prints_a_zero_tally(self):
        run = self.make_run([])
        result = self.run_script(run)
        self.assertEqual(result.stdout.strip().splitlines(), ["no pending file_ops",
                                                             "moved=0 random_notes=0 failed=0 blocked=0"])


class RootRuleTests(MoveFilesTestCase):

    def test_nearest_global_config_is_the_root(self):
        # An outer secretary.yaml with a 'semesters' key must not win over the nearer one.
        write_file(os.path.join(self.base, "secretary.yaml"), GLOBAL_CONFIG)
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")])

        self.assertEqual(self.run_script(run).returncode, 0)

        op = self.load_run(run)["file_ops"][0]
        self.assertEqual(op["moved_to"], os.path.join("s1_w2026", COURSE, "lectures", "IDSE_L05.pdf"))

    def test_config_without_semesters_key_is_not_a_root(self):
        write_file(os.path.join(self.courses, "secretary.yaml"), "version: 1\n")
        run = self.make_run([], folder=self.outbox, name="2026-11-02T1430_s1_IDSE.run.json")

        self.assertEqual(self.run_script(run).returncode, 2)

    def test_resume_from_out_uses_sibling_in_folder(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        run = self.make_run([move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/")],
                            folder=self.outbox, name="2026-11-02T1430_s1_IDSE.run.json")

        result = self.run_script(run)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")
        self.assertTrue(os.path.exists(os.path.join(self.lecture_dir(), "IDSE_L05.pdf")))


class BehaviourTests(MoveFilesTestCase):

    def test_dry_run_changes_nothing(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        run = self.make_run(
            [move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
             notes_op("2026-11-02_ilias_awe.md")],
            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")],
        )
        before = read_file(run)

        result = self.run_script(run, "--dry-run")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[dry-run]", result.stdout)
        self.assertEqual(read_file(run), before)
        self.assertTrue(os.path.exists(self.in_file("IDSE_L05.pdf")))
        self.assertTrue(os.path.exists(self.in_file("2026-11-02_ilias_awe.md")))
        self.assertEqual(os.listdir(self.lecture_dir()), [])
        self.assertFalse(os.path.exists(self.notes_dir))

    def test_pending_leave_is_left_alone(self):
        write_file(self.in_file("unclear.pdf"), "?")
        run = self.make_run([{"file": "unclear.pdf", "action": "leave", "status": "pending"}])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "pending")
        self.assertTrue(os.path.exists(self.in_file("unclear.pdf")))

    def test_only_pending_ops_are_processed(self):
        write_file(self.in_file("old.pdf"), "already filed")
        write_file(self.in_file("new.pdf"), "slides")
        run = self.make_run([
            move_op("old.pdf", "s1_w2026/MOD1-01_IDSE/lectures/", status="done"),
            move_op("new.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
        ])

        self.assertEqual(self.run_script(run).returncode, 0)

        self.assertTrue(os.path.exists(self.in_file("old.pdf")))
        self.assertEqual(self.load_run(run)["file_ops"][0]["status"], "done")
        self.assertEqual(self.load_run(run)["file_ops"][1]["status"], "done")

    def test_run_file_and_secretary_files_are_refused(self):
        write_file(self.in_file(".secretary-scratch.txt"), "x")
        run = self.make_run([
            move_op(RUN_NAME, "s1_w2026/MOD1-01_IDSE/lectures/"),
            move_op(".secretary-scratch.txt", "s1_w2026/MOD1-01_IDSE/lectures/"),
        ])

        self.assertEqual(self.run_script(run).returncode, 1)

        ops = self.load_run(run)["file_ops"]
        self.assertEqual(ops[0]["status"], "failed")
        self.assertEqual(ops[1]["status"], "failed")
        self.assertTrue(os.path.exists(self.in_file(".secretary-scratch.txt")))

    def test_mixed_run_leaves_valid_json_and_no_temp_files(self):
        write_file(self.in_file("IDSE_L05.pdf"), "slides")
        write_file(self.in_file("2026-11-02_ilias_awe.md"), "announcement")
        write_file(self.in_file("HW03.pdf"), "homework")
        write_file(self.in_file("unclear.pdf"), "?")
        run = self.make_run(
            [move_op("IDSE_L05.pdf", "s1_w2026/MOD1-01_IDSE/lectures/"),
             notes_op("2026-11-02_ilias_awe.md"),
             move_op("HW03.pdf", "s1_w2026/MOD1-01_IDSE/homework/finished/"),
             {"file": "unclear.pdf", "action": "leave", "status": "pending"}],
            inputs=[input_entry("2026-11-02_ilias_awe.md", "message")],
        )

        self.assertEqual(self.run_script(run).returncode, 1)

        statuses = [op["status"] for op in self.load_run(run)["file_ops"]]
        self.assertEqual(statuses, ["done", "done", "failed", "pending"])
        leftovers = sorted(name for name in os.listdir(self.inbox) if name.startswith("."))
        self.assertEqual(leftovers, [RUN_NAME])

    def test_run_file_outside_courses_tree_is_a_usage_error(self):
        stray = os.path.join(self.base, "elsewhere")
        os.makedirs(stray)
        run = os.path.join(stray, RUN_NAME)
        self.write_run(run, {"file_ops": []})

        self.assertEqual(self.run_script(run).returncode, 2)

    def test_run_file_in_wrong_subfolder_is_a_usage_error(self):
        run = self.make_run([], folder=self.course_dir)

        self.assertEqual(self.run_script(run).returncode, 2)

    def test_invalid_json_is_a_usage_error(self):
        path = os.path.join(self.inbox, RUN_NAME)
        write_file(path, '{"file_ops": [')

        self.assertEqual(self.run_script(path).returncode, 2)


if __name__ == "__main__":
    unittest.main()
