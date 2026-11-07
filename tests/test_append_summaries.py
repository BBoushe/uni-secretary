"""Tests for scripts/append_summaries.py: table creation, row layout and escaping,
idempotence on (Deck, Size), phase gating, and per-input errors."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "append_summaries.py")

INDEX = "s1_w2026/MOD1-01_IDSE/lectures/summaries.md"
RUN_ID = "2026-11-02T1430_s1_IDSE"

HEADER = """# IDSE lecture summaries

Written by secretary, one row per lecture deck. Do not edit the Deck or Size columns.

| Date | Lecture | Deck | Size | Summary | Topics | Run |
|------|---------|------|------|---------|--------|-----|
"""


def lecture_input(**overrides):
    item = {
        "file": "IDSE_L05.pdf",
        "kind": "document",
        "source_date": "2026-10-28",
        "size_bytes": 482211,
        "pages_total": 12,
        "pages_read": 12,
        "is_lecture_deck": True,
        "lecture_no": 5,
        "deck_date": "2026-10-28",
        "summary": "Normalisation: 1NF–3NF",
        "topics": ["functional dependencies", "BCNF"],
        "summary_index": INDEX,
        "unit": "IDSE",
    }
    item.update(overrides)
    return item


class AppendSummariesTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-summaries-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "Courses")
        os.makedirs(os.path.join(self.root, "s1_w2026", "MOD1-01_IDSE", "lectures"))
        self.table = os.path.join(self.root, INDEX)

    def write_run(self, inputs, phase="filing"):
        path = os.path.join(self.tmp, "run.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"run_id": RUN_ID, "phase": phase, "inputs": inputs, "todoist_ops": [], "file_ops": []}, handle)
        return path

    def run_script(self, run_path, root=None):
        return subprocess.run(
            [sys.executable, SCRIPT, run_path, "--root", root or self.root],
            capture_output=True, text=True,
        )

    def read_table(self):
        with open(self.table, encoding="utf-8") as handle:
            return handle.read()

    def test_creates_the_file_with_its_header_and_one_row(self):
        result = self.run_script(self.write_run([lecture_input()]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "appended 1, skipped 0\n")
        self.assertEqual(
            self.read_table(),
            HEADER + "| 2026-10-28 | 5 | IDSE_L05.pdf | 482211 | Normalisation: 1NF–3NF | "
                     "functional dependencies; BCNF | 2026-11-02T1430_s1_IDSE |\n",
        )

    def test_second_run_appends_nothing(self):
        run = self.write_run([lecture_input()])
        self.run_script(run)
        before = self.read_table()
        result = self.run_script(run)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "appended 0, skipped 1\n")
        self.assertEqual(self.read_table(), before)

    def test_same_deck_with_a_new_size_is_a_new_row(self):
        self.run_script(self.write_run([lecture_input()]))
        result = self.run_script(self.write_run([lecture_input(size_bytes=500000)]))
        self.assertEqual(result.stdout, "appended 1, skipped 0\n")
        self.assertEqual(self.read_table().count("| IDSE_L05.pdf |"), 2)

    def test_appends_after_existing_rows(self):
        self.run_script(self.write_run([lecture_input()]))
        self.run_script(self.write_run([lecture_input(file="IDSE_L06.pdf", size_bytes=10, lecture_no=6,
                                                      deck_date="2026-11-04", summary="Decomposition")]))
        lines = self.read_table().splitlines()
        self.assertTrue(lines[-2].startswith("| 2026-10-28 | 5 | IDSE_L05.pdf"))
        self.assertEqual(lines[-1], "| 2026-11-04 | 6 | IDSE_L06.pdf | 10 | Decomposition | "
                                    "functional dependencies; BCNF | 2026-11-02T1430_s1_IDSE |")

    def test_row_without_newline_at_the_end_of_the_file_gets_one(self):
        with open(self.table, "w", encoding="utf-8") as handle:
            handle.write(HEADER.rstrip("\n"))
        self.run_script(self.write_run([lecture_input()]))
        self.assertIn("\n| 2026-10-28 | 5 | IDSE_L05.pdf |", self.read_table())

    def test_undated_deck_and_missing_lecture_number(self):
        item = lecture_input(lecture_no=None)
        del item["deck_date"]
        self.run_script(self.write_run([item]))
        self.assertIn("| undated | - | IDSE_L05.pdf | 482211 |", self.read_table())

    def test_pipes_are_escaped_and_line_breaks_become_spaces(self):
        item = lecture_input(summary="Keys | candidate keys\nand superkeys", topics=["a | b"])
        self.run_script(self.write_run([item]))
        self.assertIn("| Keys \\| candidate keys and superkeys | a \\| b | 2026-11-02T1430_s1_IDSE |",
                      self.read_table())

    def test_non_lecture_inputs_are_ignored(self):
        other = lecture_input(file="notes.pdf", is_lecture_deck=False)
        result = self.run_script(self.write_run([other]))
        self.assertEqual(result.stdout, "appended 0, skipped 0\n")
        self.assertFalse(os.path.exists(self.table))

    def test_summary_index_into_a_missing_folder_is_an_error_and_others_still_write(self):
        bad = lecture_input(file="IDSE_L07.pdf", size_bytes=7, summary_index="s1_w2026/MOD1-09_NOPE/lectures/summaries.md")
        good = lecture_input()
        result = self.run_script(self.write_run([bad, good]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("error: IDSE_L07.pdf: folder missing", result.stdout)
        self.assertTrue(result.stdout.endswith("appended 1, skipped 0\n"))
        self.assertTrue(os.path.isfile(self.table))

    def test_latin1_summaries_file_is_an_error_for_that_input_only(self):
        other_folder = os.path.join(self.root, "s1_w2026", "MOD1-02_OTHER", "lectures")
        os.makedirs(other_folder)
        original = "# IDSE lecture summaries\n\nGrüße\n".encode("latin-1")
        with open(self.table, "wb") as handle:
            handle.write(original)
        other = lecture_input(file="IDSE_L06.pdf", size_bytes=10, lecture_no=6, deck_date="2026-11-04",
                              summary_index="s1_w2026/MOD1-02_OTHER/lectures/summaries.md", unit="OTHER")
        result = self.run_script(self.write_run([lecture_input(), other]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(f"error: IDSE_L05.pdf: {INDEX} is not UTF-8; not changed", result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], "appended 1, skipped 0")
        with open(self.table, "rb") as handle:
            self.assertEqual(handle.read(), original)
        with open(os.path.join(other_folder, "summaries.md"), encoding="utf-8") as handle:
            self.assertIn("| 2026-11-04 | 6 | IDSE_L06.pdf | 10 |", handle.read())

    def test_summary_index_with_dot_dot_is_refused(self):
        bad = lecture_input(summary_index="s1_w2026/../../outside/lectures/summaries.md")
        result = self.run_script(self.write_run([bad]))
        self.assertEqual(result.returncode, 1)
        self.assertIn("must stay inside --root", result.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "outside")))

    def test_symlink_that_leaves_the_root_is_refused(self):
        outside = os.path.join(self.tmp, "elsewhere")
        os.makedirs(os.path.join(outside, "lectures"))
        link = os.path.join(self.root, "s1_w2026", "MOD1-02_LINK")
        os.symlink(outside, link)
        bad = lecture_input(summary_index="s1_w2026/MOD1-02_LINK/lectures/summaries.md")
        result = self.run_script(self.write_run([bad]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("must stay inside --root", result.stdout)
        self.assertFalse(os.path.exists(os.path.join(outside, "lectures", "summaries.md")))

    def test_input_without_a_file_name_is_an_error_line_not_a_traceback(self):
        item = lecture_input()
        del item["file"]
        result = self.run_script(self.write_run([item]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("(input without a file name)", result.stdout)

    def test_missing_unit_when_the_file_must_be_created_is_an_error(self):
        item = lecture_input()
        del item["unit"]
        result = self.run_script(self.write_run([item]))
        self.assertEqual(result.returncode, 1)
        self.assertIn("error: IDSE_L05.pdf: unit missing", result.stdout)

    # --- phase gating and usage ----------------------------------------

    def test_phase_before_filing_is_refused(self):
        result = self.run_script(self.write_run([lecture_input()], phase="applying"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("run phase is 'applying'", result.stderr)
        self.assertFalse(os.path.exists(self.table))

    def test_closed_phase_is_allowed(self):
        result = self.run_script(self.write_run([lecture_input()], phase="closed"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_root_is_exit_2(self):
        result = self.run_script(self.write_run([lecture_input()]), root=os.path.join(self.tmp, "nope"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("--root is not a folder", result.stderr)

    def test_unreadable_run_file_is_exit_2(self):
        result = self.run_script(os.path.join(self.tmp, "missing.json"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)


if __name__ == "__main__":
    unittest.main()
