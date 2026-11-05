"""Tests for scripts/priority.py: the priority rule at every boundary, and the CLI."""

import datetime
import importlib.util
import os
import subprocess
import sys
import tempfile
import shutil
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "priority.py")

_spec = importlib.util.spec_from_file_location("priority", SCRIPT)
priority = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(priority)

TODAY = datetime.date(2026, 11, 2)


def days_later(days):
    return (TODAY + datetime.timedelta(days=days)).isoformat()


class RuleTests(unittest.TestCase):
    """priority_for on dates, boundary by boundary."""

    def test_overdue_is_p1(self):
        self.assertEqual(priority.priority_for(TODAY, TODAY - datetime.timedelta(days=3)), "p1")

    def test_due_today_is_p1(self):
        self.assertEqual(priority.priority_for(TODAY, TODAY), "p1")

    def test_ten_days_is_p1_and_eleven_is_p2(self):
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=10)), "p1")
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=11)), "p2")

    def test_fourteen_is_p2_and_fifteen_is_p3(self):
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=14)), "p2")
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=15)), "p3")

    def test_thirty_is_p3_and_thirty_one_is_p4(self):
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=30)), "p3")
        self.assertEqual(priority.priority_for(TODAY, TODAY + datetime.timedelta(days=31)), "p4")

    def test_no_due_date_is_p4(self):
        self.assertEqual(priority.priority_for(TODAY, None), "p4")

    def test_time_of_day_is_ignored(self):
        # Only the date part counts: 10 days away is p1 at any time of day.
        self.assertEqual(priority.parse_date("2026-11-12T00:01"), datetime.date(2026, 11, 12))
        self.assertEqual(priority.priority_for(TODAY, priority.parse_date("2026-11-12T23:59")), "p1")

    def test_parse_date_accepts_space_and_t_separators(self):
        self.assertEqual(priority.parse_date("2026-11-12 23:59"), datetime.date(2026, 11, 12))
        self.assertEqual(priority.parse_date("2026-11-12T23:59"), datetime.date(2026, 11, 12))

    def test_parse_date_empty_is_none(self):
        self.assertIsNone(priority.parse_date(""))
        self.assertIsNone(priority.parse_date("   "))

    def test_parse_date_rejects_garbage(self):
        for bad in ("2026-13-01", "2026-02-30", "next week", "2026-11-12x", "2026-1-5"):
            with self.subTest(value=bad):
                with self.assertRaises(priority.ParseError):
                    priority.parse_date(bad)


class CliTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-priority-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

    def write_tasks(self, text):
        path = os.path.join(self.tmp, "tasks.tsv")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_due_prints_the_priority(self):
        for days, expected in ((3, "p1"), (10, "p1"), (11, "p2"), (14, "p2"), (15, "p3"), (30, "p3"), (31, "p4")):
            with self.subTest(days=days):
                result = self.run_cli("--today", "2026-11-02", "--due", days_later(days))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected + "\n")

    def test_overdue_prints_p1(self):
        result = self.run_cli("--today", "2026-11-02", "--due", "2026-10-30")
        self.assertEqual(result.stdout, "p1\n")

    def test_time_suffix_uses_the_date_part(self):
        result = self.run_cli("--today", "2026-11-02", "--due", "2026-11-12T23:59")
        self.assertEqual(result.stdout, "p1\n")

    def test_today_alone_prints_p4(self):
        result = self.run_cli("--today", "2026-11-02")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "p4\n")

    def test_empty_due_prints_p4(self):
        result = self.run_cli("--today", "2026-11-02", "--due", "")
        self.assertEqual(result.stdout, "p4\n")

    def test_file_prints_only_rows_that_change(self):
        path = self.write_tasks(
            "id\tdue\tcurrent\n"
            "101\t2026-11-09T23:59\tp1\n"   # 7 days, already p1: no output
            "102\t2026-11-21\tp1\n"        # 19 days: target p3
            "103\t\tp4\n"                   # no due: already p4, no output
            "104\t2026-11-02\t\n"          # due today, no current priority: p1
            "\n"                           # blank line
        )
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "102\tp1\tp3\n104\t\tp1\n")

    def test_file_header_and_blank_lines_are_skipped(self):
        path = self.write_tasks("\nid\tdue\tcurrent\n\n201\t2026-11-12\tp4\n")
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.stdout, "201\tp4\tp1\n")

    def test_file_rows_with_bad_dates_are_a_parse_error(self):
        path = self.write_tasks("301\t2026-13-40\tp1\n")
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 1", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_file_rows_with_wrong_column_count_are_a_parse_error(self):
        path = self.write_tasks("401\tp1\n")
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("3 tab-separated columns", result.stderr)

    def test_file_with_unknown_current_priority_is_a_parse_error(self):
        path = self.write_tasks("501\t2026-11-12\thigh\n")
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not p1..p4", result.stderr)

    def test_missing_file_is_a_usage_error(self):
        result = self.run_cli("--today", "2026-11-02", "--file", os.path.join(self.tmp, "nope.tsv"))
        self.assertEqual(result.returncode, 2)

    def test_missing_today_is_a_usage_error(self):
        result = self.run_cli("--due", "2026-11-12")
        self.assertEqual(result.returncode, 2)

    def test_bad_today_is_a_parse_error(self):
        result = self.run_cli("--today", "2026-02-30")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a real calendar date", result.stderr)

    def test_bad_due_is_a_parse_error(self):
        result = self.run_cli("--today", "2026-11-02", "--due", "soon")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a date", result.stderr)

    def test_empty_time_after_the_separator_is_rejected(self):
        for bad in ("2026-11-12T", "2026-11-12T   ", "2026-11-12 T"):
            with self.subTest(due=bad):
                result = self.run_cli("--today", "2026-11-02", "--due", bad)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("not a date", result.stderr)

    def test_undecodable_tasks_file_is_a_parse_error(self):
        path = os.path.join(self.tmp, "tasks.tsv")
        with open(path, "wb") as handle:
            handle.write(b"701\t2026-11-12\t\xff\xfe\n")
        result = self.run_cli("--today", "2026-11-02", "--file", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_due_and_file_together_is_a_usage_error(self):
        path = self.write_tasks("601\t2026-11-12\tp4\n")
        result = self.run_cli("--today", "2026-11-02", "--due", "2026-11-12", "--file", path)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
