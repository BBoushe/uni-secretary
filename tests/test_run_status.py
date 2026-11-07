"""Tests for scripts/run_status.py.

Each test writes a run file to a temp folder and calls the script CLI.
Stdlib only.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "run_status.py")


def todoist_op(key, op="create", status="pending", **extra):
    return {"op": op, "key": key, "status": status, "source": "Lab 1.pdf p.1",
            "content": f"Task {key}", **extra}


def file_op(name, status="pending"):
    return {"file": name, "action": "move", "dest": "s1_w2026/MOD1-01_IDSE/labs/",
            "kind": "document", "status": status}


class RunStatusTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, ".secretary-run.json")

    def write_run(self, todoist_ops=(), file_ops=()):
        run = {
            "run_id": "2026-11-07T1200_test",
            "mode": "process",
            "scope": "s1_w2026",
            "semesters": ["s1_w2026"],
            "projects": {"s1_w2026": "Masters S1 W2026"},
            "lookup_since": "2026-10-19",
            "phase": "applying",
            "inputs": [],
            "todoist_ops": list(todoist_ops),
            "file_ops": list(file_ops),
            "questions": [],
        }
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(run, handle)
        return run

    def load(self):
        with open(self.path, encoding="utf-8") as handle:
            return json.load(handle)

    def read_text(self):
        with open(self.path, encoding="utf-8") as handle:
            return handle.read()

    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, SCRIPT, "--run-file", self.path, *args],
            capture_output=True, text=True,
        )

    def test_sets_sent_on_several_keys_and_keeps_other_fields(self):
        before = self.write_run([
            todoist_op("ABC-LAB-1", description="about\nkey: ABC-LAB-1", priority="p2"),
            todoist_op("ABC-LAB-2", due="2026-11-14T23:59"),
            todoist_op("ABC-LAB-3"),
        ])
        result = self.run_script("--key", "ABC-LAB-1", "--key", "ABC-LAB-2", "--status", "sent")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "updated 2: ABC-LAB-1, ABC-LAB-2 -> sent")
        after = self.load()
        for op in before["todoist_ops"][:2]:
            op["status"] = "sent"
        self.assertEqual(after, before)

    def test_done_with_todoist_id_clears_error(self):
        self.write_run([todoist_op("ABC-LAB-1", status="failed", error="call error: timeout")])
        result = self.run_script("--key", "ABC-LAB-1", "--status", "done", "--todoist-id", "8001")
        self.assertEqual(result.returncode, 0, result.stderr)
        op = self.load()["todoist_ops"][0]
        self.assertEqual(op["status"], "done")
        self.assertEqual(op["todoist_id"], "8001")
        self.assertNotIn("error", op)

    def test_failed_requires_error(self):
        self.write_run([todoist_op("ABC-LAB-1", status="sent")])
        before = self.read_text()
        result = self.run_script("--key", "ABC-LAB-1", "--status", "failed")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", result.stderr)
        self.assertEqual(self.read_text(), before)

    def test_ambiguous_key_is_refused(self):
        self.write_run([
            todoist_op("ABC-LAB-1", op="create"),
            todoist_op("ABC-LAB-1", op="update", todoist_id="8002"),
        ])
        before = self.read_text()
        result = self.run_script("--key", "ABC-LAB-1", "--status", "done", "--todoist-id", "8003")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ABC-LAB-1", result.stderr)
        self.assertEqual(self.read_text(), before)

    def test_skip_ops_are_ignored_when_matching(self):
        before = self.write_run([
            todoist_op("ABC-LAB-1", op="skip", status="skipped", reason="duplicate"),
            todoist_op("ABC-LAB-1", op="create"),
        ])
        result = self.run_script("--key", "ABC-LAB-1", "--status", "done", "--todoist-id", "8004")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = self.load()
        before["todoist_ops"][1].update(status="done", todoist_id="8004")
        self.assertEqual(after, before)

    def test_file_op_reset_to_pending(self):
        failed = dict(file_op("Lab 1.pdf", status="failed"), error="destination exists")
        self.write_run(file_ops=[failed, file_op("Notes.md")])
        result = self.run_script("--file", "Lab 1.pdf", "--status", "pending")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "updated 1: Lab 1.pdf -> pending")
        op = self.load()["file_ops"][0]
        self.assertEqual(op["status"], "pending")
        self.assertNotIn("error", op)
        self.assertEqual(self.load()["file_ops"][1]["status"], "pending")

    def test_unknown_key_writes_nothing(self):
        self.write_run([todoist_op("ABC-LAB-1")])
        before = self.read_text()
        result = self.run_script("--key", "ABC-LAB-9", "--status", "sent")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.read_text(), before)

    def test_bad_status_and_todoist_id_with_several_keys_are_refused(self):
        self.write_run([todoist_op("ABC-LAB-1"), todoist_op("ABC-LAB-2")], file_ops=[file_op("Lab 1.pdf")])
        before = self.read_text()
        cases = [
            ("--key", "ABC-LAB-1", "--status", "finished"),
            ("--file", "Lab 1.pdf", "--status", "sent"),
            ("--key", "ABC-LAB-1", "--key", "ABC-LAB-2", "--status", "done", "--todoist-id", "8005"),
            ("--file", "Lab 1.pdf", "--status", "done", "--todoist-id", "8005"),
        ]
        for args in cases:
            with self.subTest(args=args):
                result = self.run_script(*args)
                self.assertEqual(result.returncode, 2, args)
                self.assertEqual(self.read_text(), before)

    def test_unreadable_run_file_exits_2(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        result = self.run_script("--key", "ABC-LAB-1", "--status", "sent")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not valid JSON", result.stderr)


if __name__ == "__main__":
    unittest.main()
