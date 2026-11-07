"""Tests for scripts/plan_summary.py: exact, deterministic output on fixed run files,
and clean exit 2 for run files with the wrong shape."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "plan_summary.py")
FIXTURES = os.path.join(TESTS_DIR, "fixtures")

EXAMPLE_OUTPUT = """Plan: create 1, update 1 (reprioritize 0), skip 1, file 2, unfiled 0, awaiting filing 0, questions 0, filtered 0

Inputs:

| File | Kind | Pages read | Summary |
|---|---|---|---|
| 2026-11-02_ilias_awe.md | message | 1/1 | - |
| IDSE_L05.pdf | document | 12/12 | - |

Todoist operations:

| Status | Op | Key | Title | Due | Priority | Source |
|---|---|---|---|---|---|---|
| done | create | IDSE-LAB-04 | Lab 4: ER modelling | 2026-11-09T23:59 | p1 | IDSE_L05.pdf p.31 |
| pending | update | AWE-HW-02 |  | 2026-11-21 | p3 | 2026-11-02_ilias_awe.md |
| skipped | skip | IDSE-HW-03 |  |  |  | IDSE_L05.pdf p.12 |

File operations:

| File | Action | Dest or reason | Status |
|---|---|---|---|
| 2026-11-02_ilias_awe.md | move | s1_w2026/misc/random_notes/ | pending |
| IDSE_L05.pdf | move | s1_w2026/MOD1-01_IDSE/lectures/ | pending |

Unfiled items: none

Awaiting filing: none

Questions: none

Filtered out at this detail level: none
"""

REPRIORITIZE_OUTPUT = """Plan: create 2, update 2 (reprioritize 2), skip 1, file 3, unfiled 1, awaiting filing 2, questions 1, filtered 2 (lecture-review 1, review 1)

Inputs:

| File | Kind | Pages read | Summary |
|---|---|---|---|
| 2026-11-02_ilias_awe.md | message | 1/1 | - |
| EP_L02.pdf | document | 4/4 | - |
| IDSE_HW03.pdf | document | 4/6 (skipped 2: pages 5-6 are a photo of a sample solution, no tasks) | - |
| IDSE_L05.pdf | document | 12/12 | - |

Todoist operations:

| Status | Op | Key | Title | Due | Priority | Source |
|---|---|---|---|---|---|---|
| pending | create | IDSE-ACC-00 | Lab 4 acceptance session | 2026-11-30 | p3 | IDSE_HW03.pdf p.6 |
| pending | create | IDSE-LAB-04 | Lab 4: ER modelling | 2026-11-09T23:59 | p1 | IDSE_L05.pdf p.31 |
| pending | update | AWE-HW-02 |  |  | p2 | reprioritize |
| pending | update | IDSE-HW-03 |  |  | p1 | reprioritize |
| skipped | skip | IDSE-HW-02 |  |  |  | IDSE_L05.pdf p.3 |

Priority changes:

| Key | Old | New |
|---|---|---|
| AWE-HW-02 | p3 | p2 |
| IDSE-HW-03 | p2 | p1 |

File operations:

| File | Action | Dest or reason | Status |
|---|---|---|---|
| 2026-11-02_ilias_awe.md | move | s1_w2026/misc/random_notes/ | pending |
| EP_L02.pdf | move | s1_w2026/MOD1-05_SaTS1/E&P/lectures/ | pending |
| IDSE_L05.pdf | move | s1_w2026/MOD1-01_IDSE/lectures/ | pending |
| IDSE_HW03.pdf | leave | two homework sheets match, ask which course | pending |

Unfiled items:

| File | Reason |
|---|---|
| IDSE_HW03.pdf | two homework sheets match, ask which course |

Awaiting filing:

| File | Size (bytes) | Reason |
|---|---|---|
| EP_L01.pdf | 88211 | closed run, filing mode off |
| IDSE_L04.pdf | 301982 |  |

Questions:

| ID | Question | Options | Answer |
|---|---|---|---|
| q1 | IDSE_HW03.pdf: is this the homework for IDSE or for AWE? | IDSE; AWE; neither | open |

Filtered out at this detail level:

| Type | Title | Source |
|---|---|---|
| lecture-review | Go over lecture 5 | IDSE_L05.pdf p.20 |
| review | Exam revision: chapters 3 to 5 | IDSE_HW03.pdf p.2 |
"""


def run_summary(path):
    """The full tables (--details)."""
    return subprocess.run([sys.executable, SCRIPT, path, "--details"], capture_output=True, text=True)


def run_brief(path):
    """The default one-line-per-item output."""
    return subprocess.run([sys.executable, SCRIPT, path], capture_output=True, text=True)


class PlanSummaryTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-summary-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write_run(self, run):
        path = os.path.join(self.tmp, "run.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(run, handle)
        return path

    def load_fixture(self, name):
        with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
            return json.load(handle)

    def test_example_run_matches_exact_output(self):
        result = run_summary(os.path.join(FIXTURES, "run-example.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, EXAMPLE_OUTPUT)

    def test_reprioritize_run_matches_exact_output(self):
        result = run_summary(os.path.join(FIXTURES, "run-plan-reprioritize.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, REPRIORITIZE_OUTPUT)

    def test_summary_line_comes_first(self):
        output = run_summary(os.path.join(FIXTURES, "run-plan-reprioritize.json")).stdout
        self.assertTrue(output.startswith("Plan: create 2, update 2 (reprioritize 2)"))

    def test_output_is_deterministic(self):
        path = os.path.join(FIXTURES, "run-plan-reprioritize.json")
        self.assertEqual(run_summary(path).stdout, run_summary(path).stdout)

    def test_row_order_in_the_file_does_not_change_the_output(self):
        run = self.load_fixture("run-plan-reprioritize.json")
        forward = run_summary(self.write_run(run)).stdout
        run["filtered"].reverse()
        run["todoist_ops"].reverse()
        run["file_ops"].reverse()
        run["questions"].reverse()
        run["awaiting_filing"].reverse()
        run["inputs"].reverse()
        self.assertEqual(forward, run_summary(self.write_run(run)).stdout)

    def test_empty_sections_say_none(self):
        run = {"run_id": "2026-11-02T1430_s1_IDSE", "todoist_ops": [], "file_ops": []}
        output = run_summary(self.write_run(run)).stdout
        self.assertIn("Inputs: none", output)
        self.assertIn("Todoist operations: none", output)
        self.assertIn("Unfiled items: none", output)
        self.assertIn("Awaiting filing: none", output)
        self.assertIn("Questions: none", output)
        self.assertIn("Filtered out at this detail level: none", output)
        self.assertNotIn("Priority changes", output)

    def test_reprioritize_counts_only_priority_only_updates(self):
        run = self.load_fixture("run-example.json")
        run["todoist_ops"].append({
            "op": "update", "key": "IDSE-HW-03", "uuid": "x", "semester": "s1_w2026",
            "changes": {"priority": ["p2", "p1"], "due": ["2026-11-01", "2026-11-03"]},
            "source": "IDSE_L05.pdf p.12", "status": "pending", "priority": "p1",
        })
        output = run_summary(self.write_run(run)).stdout
        self.assertIn("update 2 (reprioritize 0)", output)
        self.assertNotIn("Priority changes", output)

    def test_filtered_counts_by_type_are_sorted(self):
        run = self.load_fixture("run-example.json")
        run["filtered"] = [
            {"source": "b", "title": "B", "type": "review", "reason": "r"},
            {"source": "a", "title": "A", "type": "lecture-review", "reason": "r"},
            {"source": "c", "title": "C", "type": "lecture-review", "reason": "r"},
        ]
        output = run_summary(self.write_run(run)).stdout
        self.assertIn("filtered 3 (lecture-review 2, review 1)", output)
        self.assertLess(output.index("| lecture-review | A"), output.index("| lecture-review | C"))
        self.assertLess(output.index("| lecture-review | C"), output.index("| review | B"))

    def test_pipe_characters_are_escaped(self):
        run = self.load_fixture("run-example.json")
        run["filtered"] = [{"source": "x p.1", "title": "A | B", "type": "review", "reason": "r"}]
        self.assertIn("| review | A \\| B | x p.1 |", run_summary(self.write_run(run)).stdout)

    def test_awaiting_filing_is_listed(self):
        run = self.load_fixture("run-example.json")
        run["awaiting_filing"] = [{"file": "EP_L01.pdf", "size_bytes": 10}]
        output = run_summary(self.write_run(run)).stdout
        self.assertIn("awaiting filing 1", output)
        self.assertIn("| EP_L01.pdf | 10 |  |", output)

    def test_unfiled_items_show_their_reasons(self):
        run = self.load_fixture("run-plan-reprioritize.json")
        output = run_summary(self.write_run(run)).stdout
        self.assertIn("| IDSE_HW03.pdf | two homework sheets match, ask which course |", output)

    def test_open_question_and_answered_question(self):
        run = self.load_fixture("run-plan-reprioritize.json")
        run["questions"][0]["answer"] = "IDSE"
        self.assertIn("| q1 |", run_summary(self.write_run(run)).stdout)
        self.assertIn("| IDSE |", run_summary(self.write_run(run)).stdout)

    def test_inputs_table_shows_skipped_pages_and_reason(self):
        output = run_summary(os.path.join(FIXTURES, "run-plan-reprioritize.json")).stdout
        self.assertIn(
            "| IDSE_HW03.pdf | document | 4/6 (skipped 2: pages 5-6 are a photo of a sample solution, no tasks) | - |",
            output,
        )

    def test_inputs_table_comes_right_after_the_summary_line(self):
        output = run_summary(os.path.join(FIXTURES, "run-example.json")).stdout
        self.assertTrue(output.startswith("Plan: "))
        self.assertLess(output.index("\nInputs:\n"), output.index("\nTodoist operations:\n"))
        self.assertLess(output.index("Plan: "), output.index("\nInputs:\n"))

    def test_input_summary_is_shown_and_cut_to_80_characters(self):
        run = self.load_fixture("run-example.json")
        long_text = "Normalisation of relational schemas: functional dependencies, normal forms, BCNF and lossless decomposition"
        run["inputs"][0]["summary"] = long_text
        output = run_summary(self.write_run(run)).stdout
        cut = long_text[:79] + "\u2026"
        self.assertEqual(len(cut), 80)
        self.assertIn(f"| IDSE_L05.pdf | document | 12/12 | {cut} |", output)

    def test_input_summary_of_exactly_80_characters_is_not_cut(self):
        run = self.load_fixture("run-example.json")
        exact = "x" * 80
        run["inputs"][0]["summary"] = exact
        self.assertIn(f"| IDSE_L05.pdf | document | 12/12 | {exact} |", run_summary(self.write_run(run)).stdout)

    def test_input_summary_pipes_are_escaped_and_whitespace_collapsed(self):
        run = self.load_fixture("run-example.json")
        run["inputs"][0]["summary"] = "Keys | superkeys\n   and  closure"
        self.assertIn("| IDSE_L05.pdf | document | 12/12 | Keys \\| superkeys and closure |",
                      run_summary(self.write_run(run)).stdout)

    def test_input_without_pages_read_shows_a_dash(self):
        run = self.load_fixture("run-example.json")
        del run["inputs"][1]["pages_read"]
        self.assertIn("| 2026-11-02_ilias_awe.md | message | -/1 | - |", run_summary(self.write_run(run)).stdout)


    # --- brief output (default) -------------------------------------------

    def brief_run(self):
        """A small run for the brief output: two creates (one with effort and group
        labels), one update, one priority-only update, one skip, one past item, one
        filtered item, two files (one into misc/random_notes, one left), one question."""
        return {
            "run_id": "2026-11-03T0900_s1_IDSE",
            "phase": "awaiting_confirmation",
            "inputs": [
                {"file": "IDSE_L05.pdf", "kind": "document", "pages_total": 12, "pages_read": 12},
                {"file": "IDSE_HW03.pdf", "kind": "document", "pages_total": 6, "pages_read": 4,
                 "pages_skipped": 2, "skipped_reason": "images not sampled: 2 of 2"},
            ],
            "todoist_ops": [
                {"op": "create", "key": "IDSE-LAB-12", "content": "Do Lab 1.2: Docker containers",
                 "due": "2026-11-12", "priority": "p1", "source": "IDSE_L05.pdf p.4", "status": "pending",
                 "labels": ["lab-prep", "effort:hours", "individual"], "about": "x", "created_on": "2026-11-03"},
                {"op": "create", "key": "IDSE-SUB-LAB12-1", "content": "Submit Lab 1.2",
                 "due": "2026-11-14T23:59", "priority": "p1", "source": "IDSE_L05.pdf p.4", "status": "pending",
                 "labels": ["deliverable", "group"], "about": "x", "created_on": "2026-11-03"},
                {"op": "update", "key": "AWE-HW-02", "changes": {"due": ["2026-11-14", "2026-11-21"]},
                 "source": "2026-11-02_ilias_awe.md", "status": "pending", "semester": "s1_w2026",
                 "uuid": "u-awe", "priority": "p3"},
                {"op": "update", "key": "IDSE-HW-03", "changes": {"priority": ["p3", "p1"]},
                 "source": "reprioritize", "status": "pending", "semester": "s1_w2026", "uuid": "u-hw3",
                 "priority": "p1"},
                {"op": "skip", "key": "IDSE-HW-02", "status": "skipped", "source": "IDSE_L05.pdf p.3",
                 "reason": "already up to date"},
            ],
            "file_ops": [
                {"file": "IDSE_L05.pdf", "action": "move", "dest": "s1_w2026/MOD1-01_IDSE/lectures/", "status": "pending"},
                {"file": "note.md", "action": "move", "dest": "s1_w2026/misc/random_notes/", "status": "pending"},
                {"file": "IDSE_HW03.pdf", "action": "leave", "reason": "ask which course", "status": "pending"},
            ],
            "past": [{"source": "IDSE_L05.pdf p.2", "title": "Submit Lab 0", "type": "deliverable",
                      "due": "2026-10-20T23:59"}],
            "filtered": [{"source": "IDSE_L05.pdf p.9", "title": "Revise exam topics", "type": "review",
                          "reason": "detail level minimal excludes review"}],
            "awaiting_filing": [{"file": "EP_L01.pdf", "size_bytes": 10}],
            "questions": [{"id": "q1", "text": "IDSE_HW03.pdf: IDSE or AWE?", "options": ["IDSE", "AWE"], "answer": None}],
        }

    def run_brief_of(self, run):
        path = self.write_run(run)
        result = run_brief(path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def apply_run(self):
        """The audit's run after apply: one create done, one create failed."""
        return {
            "run_id": "2026-11-07T1000_s1_w2026_DS1",
            "phase": "applying",
            "todoist_ops": [
                {"op": "create", "key": "DS1-LAB-01", "content": "Do Lab 1: Docker", "due": "2026-11-12",
                 "status": "done", "priority": "p1"},
                {"op": "create", "key": "DS1-SUB-LAB01", "content": "Submit Lab 1", "due": "2026-11-14T23:59",
                 "status": "failed", "error": "section missing: run /secretary:setup", "priority": "p1"},
            ],
        }

    def test_header_names_phase(self):
        lines = self.run_brief_of(self.apply_run()).splitlines()
        self.assertTrue(lines[0].startswith("Plan 2026-11-07T1000_s1_w2026_DS1 · phase applying: 2 new, "), lines[0])

    def test_status_line_and_failed_error_after_apply(self):
        out = self.run_brief_of(self.apply_run())
        self.assertIn("Status: done 1 · failed 1 · sent 0 · pending 0\n", out)
        self.assertIn("+ Do Lab 1: Docker · 12.11 · p1 · done\n", out)
        self.assertIn("+ Submit Lab 1 · 14.11 23:59 · p1 · failed: section missing: run /secretary:setup\n", out)

    def test_pending_plan_has_no_status_line(self):
        self.assertNotIn("Status:", self.run_brief_of(self.brief_run()))

    def test_skipped_ops_do_not_start_a_status_line(self):
        run = self.brief_run()
        run["todoist_ops"][0]["status"] = "skipped"
        self.assertNotIn("Status:", self.run_brief_of(run))

    def test_sent_with_error_and_multiline_error_stay_on_one_line(self):
        run = self.apply_run()
        run["todoist_ops"][0].update(status="sent", error="result unclear: verify key on resume")
        run["todoist_ops"][1]["error"] = "line one\nline two"
        out = self.run_brief_of(run)
        self.assertIn("+ Do Lab 1: Docker · 12.11 · p1 · sent: result unclear: verify key on resume\n", out)
        self.assertIn("+ Submit Lab 1 · 14.11 23:59 · p1 · failed: line one line two\n", out)

    def test_brief_output_has_one_line_per_item(self):
        lines = self.run_brief_of(self.brief_run()).splitlines()
        self.assertEqual(lines[0], "Plan 2026-11-03T0900_s1_IDSE · phase awaiting_confirmation: 2 new, 1 updated, 1 priority changes, 1 past, 1 filtered, 3 files")
        self.assertEqual(lines[1], "Read: 2 files · pages 16/18 · images capped in 1")
        self.assertEqual(lines[2], "+ Do Lab 1.2: Docker containers · 12.11 · hours · individual · p1")
        self.assertEqual(lines[3], "+ Submit Lab 1.2 · 14.11 23:59 · group · p1")
        self.assertEqual(lines[4], "~ AWE-HW-02 · 14.11 → 21.11")

    def test_brief_priority_changes_is_one_line(self):
        self.assertIn("Priority changes (1): IDSE-HW-03 p3→p1\n", self.run_brief_of(self.brief_run()))

    def test_brief_past_filtered_files_unfiled_and_questions(self):
        result = self.run_brief_of(self.brief_run())
        self.assertIn("Unchanged: 1\n", result)
        self.assertIn("Past, not created (1): Submit Lab 0\n", result)
        self.assertIn("Filtered at minimal (1): Revise exam topics\n", result)
        self.assertIn("Files: 1 → course folders, 1 → misc/random_notes, 1 left in in/\n", result)
        self.assertIn("Unfiled (1): IDSE_HW03.pdf\n", result)
        self.assertIn("Awaiting filing (1): EP_L01.pdf\n", result)
        self.assertTrue(result.endswith("Questions (1):\n1. IDSE_HW03.pdf: IDSE or AWE? [IDSE / AWE]\n"), result)

    def test_brief_creates_show_no_date_when_there_is_none(self):
        run = self.brief_run()
        del run["todoist_ops"][0]["due"]
        self.assertIn("+ Do Lab 1.2: Docker containers · no date · hours · individual · p1", self.run_brief_of(run))

    def test_brief_leaves_out_an_empty_group(self):
        run = self.brief_run()
        run["past"], run["filtered"], run["awaiting_filing"], run["questions"] = [], [], [], []
        result = self.run_brief_of(run)
        self.assertNotIn("Past, not created", result)
        self.assertNotIn("Filtered at", result)
        self.assertNotIn("Awaiting filing", result)
        self.assertNotIn("Questions", result)

    def test_brief_past_line_is_clipped_to_about_100_characters(self):
        run = self.brief_run()
        run["past"] = [{"source": "x", "title": "Submit a very long title " + str(n), "type": "deliverable",
                        "due": "2026-10-20"} for n in range(10)]
        past_line = next(line for line in self.run_brief_of(run).splitlines() if line.startswith("Past, not created"))
        self.assertLessEqual(len(past_line), 101)
        self.assertTrue(past_line.endswith("…"))

    def test_brief_read_line_has_no_cap_note_without_a_not_sampled_reason(self):
        run = self.brief_run()
        run["inputs"][1].pop("skipped_reason")
        self.assertIn("\nRead: 2 files · pages 16/18\n", self.run_brief_of(run))

    def test_brief_is_the_default_and_details_is_the_old_tables(self):
        brief = run_brief(os.path.join(FIXTURES, "run-example.json")).stdout
        self.assertFalse(brief.startswith("Plan: "))
        self.assertIn("Plan 2026-11-02T1430_s1_IDSE · phase applying:", brief)
        self.assertTrue(run_summary(os.path.join(FIXTURES, "run-example.json")).stdout.startswith("Plan: create"))

    # --- log (--log) -------------------------------------------------------

    def run_log(self, path):
        result = subprocess.run([sys.executable, SCRIPT, path, "--log"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_log_headings_carry_the_row_counts(self):
        output = self.run_log(os.path.join(FIXTURES, "run-plan-reprioritize.json"))
        for heading in ("## Inputs (4)", "## Todoist changes (5)", "## Past (0)", "## Filtered (2)",
                        "## Files (4)", "## Questions (1)"):
            self.assertIn(heading, output)

    def test_log_empty_tables_say_none(self):
        run = self.load_fixture("run-example.json")
        run["filtered"], run["questions"] = [], []
        output = self.run_log(self.write_run(run))
        self.assertIn("## Past (0)\n\nnone\n", output)
        self.assertIn("## Filtered (0)\n\nnone\n", output)
        self.assertIn("## Questions (0)\n\nnone\n", output)

    def test_log_todoist_rows_show_action_key_change_priority_and_status(self):
        output = self.run_log(os.path.join(FIXTURES, "run-plan-reprioritize.json"))
        self.assertIn("| create | IDSE-LAB-04 | Lab 4: ER modelling | due 09.11 23:59 | p1 | IDSE_L05.pdf p.31 | pending |", output)
        self.assertIn("| update | IDSE-HW-03 |  | priority p2 → p1 | p1 | reprioritize | pending |", output)
        self.assertIn("| skip | IDSE-HW-02 |  | already up to date |  | IDSE_L05.pdf p.3 | skipped |", output)

    def test_log_files_show_the_destination_or_left_in_inbox(self):
        output = self.run_log(os.path.join(FIXTURES, "run-plan-reprioritize.json"))
        self.assertIn("| IDSE_HW03.pdf | (left in in/) | pending |", output)
        self.assertIn("| 2026-11-02_ilias_awe.md | s1_w2026/misc/random_notes/ | pending |", output)

    def test_log_escapes_pipes_in_cells(self):
        run = self.load_fixture("run-example.json")
        run["filtered"] = [{"source": "x p.1", "title": "A | B", "type": "review", "reason": "r"}]
        self.assertIn("| x p.1 | A \\| B | review | r |", self.run_log(self.write_run(run)))

    def test_log_and_details_are_mutually_exclusive(self):
        result = subprocess.run([sys.executable, SCRIPT, os.path.join(FIXTURES, "run-example.json"),
                                 "--log", "--details"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    # --- shape and read errors: exit 2, a message, no traceback ------------

    def assert_shape_error(self, run, fragment):
        result = run_summary(self.write_run(run))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(fragment, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_inputs_that_is_not_a_list_is_rejected(self):
        self.assert_shape_error({"inputs": "IDSE_L05.pdf"}, "'inputs' must be a list")

    def test_list_field_that_is_not_a_list_is_rejected(self):
        self.assert_shape_error({"todoist_ops": "create everything"}, "'todoist_ops' must be a list")

    def test_list_item_that_is_not_an_object_is_rejected(self):
        self.assert_shape_error({"file_ops": ["IDSE_L05.pdf"]}, "'file_ops[0]' must be an object")

    def test_changes_that_is_not_an_object_is_rejected(self):
        self.assert_shape_error(
            {"todoist_ops": [{"op": "update", "key": "A-HW-1", "changes": "priority p1"}]},
            "'todoist_ops[0].changes' must be an object",
        )

    def test_string_changes_priority_is_rejected_not_tabled(self):
        self.assert_shape_error(
            {"todoist_ops": [{"op": "update", "key": "A-HW-1", "changes": {"priority": "p1"}}]},
            "'todoist_ops[0].changes.priority' must be [old, new]",
        )

    def test_undecodable_file_is_a_clean_error(self):
        path = os.path.join(self.tmp, "binary.json")
        with open(path, "wb") as handle:
            handle.write(b"\xff\xfe\x00 not utf-8 \x81")
        result = run_summary(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not valid UTF-8", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_missing_file_is_a_clean_error(self):
        result = run_summary(os.path.join(self.tmp, "nope.json"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)

    def test_invalid_json_is_a_clean_error(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{")
        result = run_summary(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not valid JSON", result.stderr)


if __name__ == "__main__":
    unittest.main()
