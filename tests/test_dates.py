"""Tests for scripts/dates.py: run ids, semester weeks, 90-day windows (with --until
defaulting to today), and past-due keys from a TSV file."""

import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "dates.py")


class DatesTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-dates-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_script(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

    def ok(self, *args):
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def usage(self, *args):
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")
        return result.stderr

    def write_tsv(self, text):
        path = os.path.join(self.tmp, "due.tsv")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    # --- run-id -----------------------------------------------------------

    def test_run_id_format_and_today(self):
        out = self.ok("run-id", "--unit", "IDSE", "--semester", "s1_w2026").strip()
        match = re.fullmatch(r"run_id=(\d{4}-\d{2}-\d{2})T(\d{4})_s1_w2026_IDSE today=(\d{4}-\d{2}-\d{2})", out)
        self.assertIsNotNone(match, out)
        self.assertEqual(match.group(1), match.group(3))
        self.assertEqual(match.group(3), datetime.datetime.now().date().isoformat())

    def test_run_id_with_global_scope(self):
        out = self.ok("run-id", "--unit", "global", "--semester", "global")
        self.assertRegex(out, r"^run_id=\d{4}-\d{2}-\d{2}T\d{4}_global_global today=")

    def test_run_id_rejects_spaces(self):
        self.assertIn("--unit", self.usage("run-id", "--unit", "IDSE X", "--semester", "s1_w2026"))

    # --- week ----------------------------------------------------------------

    def test_week_number_and_sunday(self):
        self.assertEqual(self.ok("week", "--start", "2026-10-19", "--date", "2026-11-02"),
                         "week=3 sunday=2026-11-08\n")
        self.assertEqual(self.ok("week", "--start", "2026-10-19", "--date", "2026-11-01"),
                         "week=2 sunday=2026-11-01\n")

    def test_week_on_the_start_day_is_week_one(self):
        self.assertEqual(self.ok("week", "--start", "2026-10-19", "--date", "2026-10-19"),
                         "week=1 sunday=2026-10-25\n")

    def test_week_on_a_sunday_is_that_sunday(self):
        self.assertTrue(self.ok("week", "--start", "2026-10-19", "--date", "2026-10-25").endswith("sunday=2026-10-25\n"))

    def test_week_before_the_start_uses_floor(self):
        self.assertEqual(self.ok("week", "--start", "2026-10-19", "--date", "2026-10-18"),
                         "week=0 sunday=2026-10-18\n")

    def test_week_rejects_a_bad_date(self):
        self.assertIn("--start", self.usage("week", "--start", "2026-02-30", "--date", "2026-11-01"))

    # --- windows -------------------------------------------------------------

    def test_windows_are_consecutive_and_at_most_90_days(self):
        out = self.ok("windows", "--since", "2026-01-01", "--until", "2026-12-31")
        self.assertEqual(out.splitlines(), [
            "since=2026-01-01 until=2026-03-31",
            "since=2026-04-01 until=2026-06-29",
            "since=2026-06-30 until=2026-09-27",
            "since=2026-09-28 until=2026-12-26",
            "since=2026-12-27 until=2026-12-31",
        ])

    def test_each_window_is_at_most_90_days_inclusive(self):
        out = self.ok("windows", "--since", "2026-01-01", "--until", "2027-06-30")
        previous_end = None
        for line in out.splitlines():
            since, until = (datetime.date.fromisoformat(part.split("=")[1]) for part in line.split())
            self.assertLessEqual((until - since).days + 1, 90)
            if previous_end is not None:
                self.assertEqual(since, previous_end + datetime.timedelta(days=1))
            previous_end = until
        self.assertEqual(previous_end, datetime.date(2027, 6, 30))

    def test_one_day_range(self):
        self.assertEqual(self.ok("windows", "--since", "2026-11-03", "--until", "2026-11-03"),
                         "since=2026-11-03 until=2026-11-03\n")

    def test_until_defaults_to_today_in_local_time(self):
        today = datetime.datetime.now().date()
        since = (today - datetime.timedelta(days=4)).isoformat()
        out = self.ok("windows", "--since", since)
        self.assertEqual(out.splitlines(), [f"since={since} until={today.isoformat()}"])

    def test_until_defaults_to_today_across_more_than_one_window(self):
        today = datetime.datetime.now().date()
        since = (today - datetime.timedelta(days=150)).isoformat()
        lines = self.ok("windows", "--since", since).splitlines()
        self.assertGreaterEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith(f"until={today.isoformat()}"), lines)

    def test_until_before_since_is_a_usage_error(self):
        self.assertIn("before --since", self.usage("windows", "--since", "2026-11-03", "--until", "2026-11-01"))

    def test_since_in_the_future_without_until_is_a_usage_error(self):
        future = (datetime.datetime.now().date() + datetime.timedelta(days=10)).isoformat()
        self.assertIn("before --since", self.usage("windows", "--since", future))

    # --- offset -----------------------------------------------------------

    def test_offset_adds_days(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-14", "--days", "-2"), "date=2026-11-12\n")
        self.assertEqual(self.ok("offset", "--date", "2026-11-14", "--days", "7"), "date=2026-11-21\n")

    def test_offset_is_raised_to_the_minimum(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-04", "--days", "-2", "--min", "2026-11-03"),
                         "date=2026-11-03\n")

    def test_offset_below_the_minimum_is_raised_to_it(self):
        self.assertEqual(self.ok("offset", "--date", "2026-10-30", "--days", "-2", "--min", "2026-11-03"),
                         "date=2026-11-03\n")

    def test_offset_on_the_minimum_is_unchanged(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-05", "--days", "-2", "--min", "2026-11-03"),
                         "date=2026-11-03\n")

    def test_offset_crosses_month_and_year(self):
        self.assertEqual(self.ok("offset", "--date", "2027-01-01", "--days", "-2"), "date=2026-12-30\n")

    def test_offset_with_today_is_raised_to_today_when_the_base_is_today_or_later(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-05", "--days", "-2", "--today", "2026-11-04"),
                         "date=2026-11-04\n")
        self.assertEqual(self.ok("offset", "--date", "2026-11-04", "--days", "-2", "--today", "2026-11-04"),
                         "date=2026-11-04\n")

    def test_offset_with_today_keeps_a_result_already_on_or_after_today(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-14", "--days", "-2", "--today", "2026-11-04"),
                         "date=2026-11-12\n")

    def test_offset_with_today_has_no_floor_when_the_base_is_before_today(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-03", "--days", "-2", "--today", "2026-11-04"),
                         "date=2026-11-01\n")

    def test_offset_with_min_and_today_applies_both_floors(self):
        self.assertEqual(self.ok("offset", "--date", "2026-11-05", "--days", "-2", "--min", "2026-11-06",
                                 "--today", "2026-11-04"), "date=2026-11-06\n")

    def test_offset_rejects_bad_dates_and_days(self):
        self.assertIn("--date", self.usage("offset", "--date", "2026-02-30", "--days", "1"))
        self.assertIn("--min", self.usage("offset", "--date", "2026-11-14", "--days", "1", "--min", "soon"))
        self.assertEqual(self.run_script("offset", "--date", "2026-11-14", "--days", "two").returncode, 2)
        self.assertIn("--today", self.usage("offset", "--date", "2026-11-14", "--days", "1", "--today", "soon"))

    # --- past-due ---------------------------------------------------------------

    def test_past_due_keys_in_file_order(self):
        path = self.write_tsv("key\tdue\nIDSE-HW-01\t2026-10-01\nIDSE-HW-02\t2026-11-20T23:59\nIDSE-HW-03\t\n"
                              "IDSE-LAB-04\t2026-11-03\nIDSE-LAB-05\t2026-11-02T08:00\n")
        self.assertEqual(self.ok("past-due", "--today", "2026-11-03", "--file", path),
                         "IDSE-HW-01\nIDSE-LAB-05\n")

    def test_past_due_none(self):
        path = self.write_tsv("IDSE-HW-02\t2026-11-20\nIDSE-HW-03\t\n")
        self.assertEqual(self.ok("past-due", "--today", "2026-11-03", "--file", path), "none\n")

    def test_past_due_empty_file_is_none(self):
        self.assertEqual(self.ok("past-due", "--today", "2026-11-03", "--file", self.write_tsv("")), "none\n")

    def test_past_due_bad_date_names_the_line(self):
        path = self.write_tsv("IDSE-HW-01\t2026-10-01\nIDSE-HW-02\tnext week\n")
        self.assertIn("line 2: the due date", self.usage("past-due", "--today", "2026-11-03", "--file", path))

    def test_past_due_missing_file_is_a_usage_error(self):
        self.assertIn("cannot read", self.usage("past-due", "--today", "2026-11-03",
                                                "--file", os.path.join(self.tmp, "nope.tsv")))

    def test_unknown_subcommand_is_a_usage_error(self):
        self.assertEqual(self.run_script("nonsense").returncode, 2)


if __name__ == "__main__":
    unittest.main()
