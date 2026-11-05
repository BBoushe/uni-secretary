"""Tests for scripts/keydates.py: the markdown key-date table from a run file."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "keydates.py")

HEADER = "| Date | What | Key | Source |"
RULE = "|------|------|-----|--------|"


def create(key, due, status="done", content=None, source="IDSE_L05.pdf p.4"):
    op = {"op": "create", "key": key, "uuid": "u-" + key, "content": content or key.title(),
          "source": source, "status": status, "semester": "s1_w2026", "priority": "p3",
          "created_on": "2026-10-28", "action": "Do it."}
    if due is not None:
        op["due"] = due
    return op


class KeyDatesTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-keydates-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_script(self, run, *extra):
        path = os.path.join(self.tmp, "run.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"run_id": "2026-11-03T0900_s1_IDSE", "todoist_ops": run}, handle)
        return subprocess.run([sys.executable, SCRIPT, path, *extra], capture_output=True, text=True)

    def table(self, run, *extra):
        result = self.run_script(run, *extra)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout.splitlines()

    def test_done_creates_are_listed_with_header_and_rule(self):
        lines = self.table([create("IDSE-HW-01", "2026-11-14T23:59", content="Homework 1: normalisation")])
        self.assertEqual(lines, [HEADER, RULE,
                                 "| 2026-11-14 23:59 | Homework 1: normalisation | IDSE-HW-01 | IDSE_L05.pdf p.4 |"])

    def test_date_only_due_has_no_time(self):
        lines = self.table([create("IDSE-HW-01", "2026-11-14", content="IDSE-HW-01")])
        self.assertEqual(lines[2], "| 2026-11-14 | IDSE-HW-01 | IDSE-HW-01 | IDSE_L05.pdf p.4 |")

    def test_pending_rows_need_the_flag(self):
        run = [create("IDSE-HW-01", "2026-11-14", status="pending")]
        self.assertEqual(self.table(run), [HEADER, RULE])
        self.assertEqual(len(self.table(run, "--include-pending")), 3)

    def test_rows_sorted_by_date_then_time_then_key(self):
        run = [
            create("IDSE-B", "2026-11-14T10:00"),
            create("IDSE-A", "2026-11-14T10:00"),
            create("IDSE-C", "2026-11-02"),
            create("IDSE-D", "2026-11-14"),
        ]
        keys = [line.split("|")[3].strip() for line in self.table(run)[2:]]
        self.assertEqual(keys, ["IDSE-C", "IDSE-D", "IDSE-A", "IDSE-B"])

    def test_updates_use_the_new_due_date(self):
        update = {"op": "update", "key": "AWE-HW-02", "uuid": "u", "changes": {"due": ["2026-11-14", "2026-11-21"]},
                  "source": "2026-11-02_ilias_awe.md", "status": "done", "semester": "s1_w2026"}
        self.assertEqual(self.table([update])[2],
                         "| 2026-11-21 | AWE-HW-02 | AWE-HW-02 | 2026-11-02_ilias_awe.md |")

    def test_ops_without_a_due_or_of_other_kinds_are_left_out(self):
        skip = {"op": "skip", "key": "IDSE-HW-02", "status": "skipped", "source": "x", "reason": "old"}
        run = [create("IDSE-NODUE", None), skip, create("IDSE-FAILED", "2026-11-14", status="failed")]
        self.assertEqual(self.table(run), [HEADER, RULE])

    def test_pipes_and_line_breaks_are_escaped(self):
        run = [create("IDSE-HW-01", "2026-11-14", content="Quiz | tricky\nnext")]
        self.assertEqual(self.table(run)[2], "| 2026-11-14 | Quiz \\| tricky next | IDSE-HW-01 | IDSE_L05.pdf p.4 |")

    def test_empty_run_prints_only_the_header(self):
        self.assertEqual(self.table([]), [HEADER, RULE])

    def test_unreadable_file_is_exit_2(self):
        result = subprocess.run([sys.executable, SCRIPT, os.path.join(self.tmp, "nope.json")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)


if __name__ == "__main__":
    unittest.main()
