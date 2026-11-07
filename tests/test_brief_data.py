"""Tests for scripts/brief_data.py: the day groups and their boundaries, the item line,
sorting, stale priorities from priority.py's rule, and the exit codes."""

import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "brief_data.py")
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
from priority import priority_for  # noqa: E402

TODAY = "2026-11-04"
HEADER = "id\tcontent\tdue\tpriority\tlabels\tsection"


class BriefDataTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-brief-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write_tsv(self, rows, header=True):
        path = os.path.join(self.tmp, "tasks.tsv")
        lines = ([HEADER] if header else []) + ["\t".join(row) for row in rows]
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return path

    def brief(self, rows, today=TODAY, header=True):
        result = subprocess.run([sys.executable, SCRIPT, "--today", today, "--file", self.write_tsv(rows, header)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def usage(self, *args):
        result = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")
        return result.stderr

    def day(self, offset):
        return (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=offset)).isoformat()

    # --- groups and boundaries -----------------------------------------------

    def test_day_groups_and_their_boundaries(self):
        rows = [
            ("a", "Overdue one", self.day(-1), "p1", "", "IDSE"),
            ("b", "Due today", self.day(0), "p1", "", "IDSE"),
            ("c", "Due tomorrow", self.day(1), "p2", "", "IDSE"),
            ("d", "Due in 7", self.day(7), "p2", "", "IDSE"),
            ("e", "Due in 8", self.day(8), "p3", "", "IDSE"),
            ("f", "Due in 14", self.day(14), "p3", "", "IDSE"),
            ("g", "Due in 15", self.day(15), "p4", "", "IDSE"),
        ]
        out = self.brief(rows)
        self.assertIn("## Overdue (1)\n- Overdue one · 03.11 · IDSE · p1\n", out)
        self.assertIn("## Today (1)\n- Due today · 04.11 · IDSE · p1\n", out)
        self.assertIn("## Next 7 days (2)\n- Due tomorrow · 05.11 · IDSE · p2\n- Due in 7 · 11.11 · IDSE · p2\n", out)
        self.assertIn("## Next 14 days (2)\n- Due in 8 · 12.11 · IDSE · p3\n- Due in 14 · 18.11 · IDSE · p3\n", out)
        self.assertNotIn("Due in 15", out)

    def test_items_are_sorted_by_due_then_priority_then_id(self):
        rows = [
            ("z", "Same day, p3", self.day(2), "p3", "", "IDSE"),
            ("y", "Same day, p1", self.day(2), "p1", "", "IDSE"),
            ("x", "Earlier", self.day(1), "p4", "", "IDSE"),
        ]
        lines = self.brief(rows).splitlines()
        items = [line for line in lines if line.startswith("- ")]
        self.assertEqual(items, ["- Earlier · 05.11 · IDSE · p4", "- Same day, p1 · 06.11 · IDSE · p1",
                                 "- Same day, p3 · 06.11 · IDSE · p3"])

    def test_undated_tasks_are_not_in_a_group(self):
        out = self.brief([("u", "No date at all", "", "p4", "", "AWE")])
        self.assertNotIn("No date at all", out.split("## Stale")[0])

    def test_time_is_shown_after_the_date(self):
        out = self.brief([("t", "Revise lecture 3", self.day(3) + "T09:00", "p2", "", "IDSE")])
        self.assertIn("- Revise lecture 3 · 07.11 09:00 · IDSE · p2", out)

    def test_due_with_seconds_is_grouped_and_shows_time(self):
        out = self.brief([("s", "Seconds form", "2026-11-14T23:59:00", "p1", "", "IDSE")], today="2026-11-07")
        self.assertEqual(out, "## Next 7 days (1)\n- Seconds form · 14.11 23:59 · IDSE · p1\n")

    def test_due_with_space_and_z_forms(self):
        rows = [
            ("s", "Space form", "2026-11-14 23:59", "p1", "", "IDSE"),
            ("z", "Z form", "2026-11-14T23:59Z", "p1", "", "IDSE"),
        ]
        out = self.brief(rows, today="2026-11-07")
        self.assertIn("- Space form · 14.11 23:59 · IDSE · p1\n", out)
        self.assertIn("- Z form · 14.11 23:59 · IDSE · p1\n", out)

    def test_due_with_fraction_and_offset_forms(self):
        rows = [
            ("f", "Fraction form", "2026-11-14T23:59:00.000000Z", "p1", "", "IDSE"),
            ("o", "Offset form", "2026-11-14T23:59:00+01:00", "p1", "", "IDSE"),
        ]
        out = self.brief(rows, today="2026-11-07")
        self.assertIn("- Fraction form · 14.11 23:59 · IDSE · p1\n", out)
        self.assertIn("- Offset form · 14.11 23:59 · IDSE · p1\n", out)

    def test_bad_due_form_still_exits_2(self):
        path = self.write_tsv([("a", "x", "14.11.2026", "p1", "", "IDSE")])
        result = subprocess.run([sys.executable, SCRIPT, "--today", TODAY, "--file", path],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 2: due must be", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_missing_section_and_priority_are_left_out_of_the_line(self):
        out = self.brief([("t", "Bare task", self.day(1), "", "", "")])
        self.assertIn("- Bare task · 05.11\n", out)

    def test_header_line_and_blank_lines_are_skipped(self):
        out = self.brief([("a", "Only task", self.day(0), "p1", "", "IDSE")])
        self.assertNotIn("content", out)
        self.assertIn("## Today (1)", out)

    def test_empty_groups_are_omitted(self):
        out = self.brief([("a", "Only task", self.day(0), "p1", "", "IDSE")])
        self.assertNotIn("Overdue", out)
        self.assertNotIn("Next 7 days", out)

    def test_nothing_to_show_prints_none(self):
        self.assertEqual(self.brief([("u", "Undated", "", "p4", "", "AWE")]), "none\n")

    # --- stale priorities ----------------------------------------------------

    def test_stale_priorities_use_the_priority_rule(self):
        rows = [
            ("t1", "Right", self.day(-1), "p1", "", "IDSE"),        # overdue -> p1
            ("t2", "Wrong", self.day(16), "p1", "", "IDSE"),        # 16 days -> p3, is p1
            ("t3", "Undated right", "", "p4", "", "IDSE"),          # no date -> p4
            ("t4", "Undated wrong", "", "p2", "", "IDSE"),          # no date -> p4, is p2
        ]
        out = self.brief(rows)
        self.assertIn("## Stale priorities (2): t2, t4", out)
        self.assertEqual(priority_for(datetime.date.fromisoformat(TODAY), datetime.date.fromisoformat(self.day(16))), "p3")

    def test_only_the_first_five_stale_ids_are_listed(self):
        rows = [(f"s{n}", f"Task {n}", self.day(20), "p1", "", "IDSE") for n in range(7)]
        out = self.brief(rows)
        self.assertIn("## Stale priorities (7): s0, s1, s2, s3, s4\n", out + "\n")
        self.assertNotIn("s5", out)

    def test_no_stale_group_when_every_priority_is_right(self):
        out = self.brief([("t", "Right", self.day(1), "p1", "", "IDSE")])
        self.assertNotIn("Stale", out)

    # --- arguments and errors ---------------------------------------------------

    def test_bad_due_names_the_line(self):
        path = self.write_tsv([("a", "x", self.day(1), "p1", "", "IDSE"), ("b", "y", "next week", "p1", "", "IDSE")])
        result = subprocess.run([sys.executable, SCRIPT, "--today", TODAY, "--file", path],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 3: due must be", result.stderr)

    def test_impossible_due_date_is_a_usage_error(self):
        path = self.write_tsv([("a", "x", "2026-02-30", "p1", "", "IDSE")])
        result = subprocess.run([sys.executable, SCRIPT, "--today", TODAY, "--file", path],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a real calendar date", result.stderr)

    def test_bad_today_is_a_usage_error(self):
        path = self.write_tsv([])
        self.assertIn("--today", self.usage("--today", "soon", "--file", path))

    def test_missing_file_is_a_usage_error(self):
        self.assertIn("cannot read", self.usage("--today", TODAY, "--file", os.path.join(self.tmp, "nope.tsv")))

    def test_empty_id_is_a_usage_error(self):
        path = self.write_tsv([("", "no id", self.day(1), "p1", "", "IDSE")])
        self.assertIn("the task id is empty", self.usage("--today", TODAY, "--file", path))


if __name__ == "__main__":
    unittest.main()
