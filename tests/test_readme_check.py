"""Tests for scripts/readme_check.py: the template, a filled README, the old template,
the placeholder rule, continuation lines, '-' and 'none', the state line, --json and
exit codes."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "readme_check.py")
TEMPLATE = os.path.join(PLUGIN_ROOT, "reference", "templates", "course-README.md")
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))

import readme_check  # noqa: E402

FILLED = """<!-- Course context. -->

# IDSE: Information Design and Systems Engineering

## Facts

- **Full name:** Information Design and Systems Engineering
- **Code / Todoist section:** IDSE / MOD1-01_IDSE
- **Folder:** MOD1-01_IDSE
- **Professor(s):** Dr. Jane Doe, Max Mustermann
- **Contact / office hours:** jane@uni.example, room 2.14, Thu 14:00
- **Platform:** ILIAS course link https://ilias.example/idse
- **Assessment:** written exam 60% + lab portfolio 40%
- **Admission requirements:** none
- **Attendance:** labs mandatory

## Key dates

| Date | What | Key | Source |
|------|------|-----|--------|

## Recurring rules

- **Deliverables:** labs due Sunday 23:59 after the lab session
- **Acceptance:** each lab is accepted orally in the next lab session
- **Tools to install:** PostgreSQL 16
- **Group work:** two students per team; both submit; each graded alone
- **Submission:** one PDF per team on ILIAS

## Terminology

- "Übung" = homework

## What I know so far

none

## Open questions

- none
"""

OLD_TEMPLATE = """# <CODE>: <full course name>

- **Course code / Todoist section:** <CODE>
- **Folder:** <MOD1-0n_CODE or <MOD1-0n_CODE>/<MODULE_FOLDER> for a module>
- **Professor(s):** <names>
- **Exam / grading form:** <e.g. written exam 60% + lab portfolio 40%>
- **Recurring rules:** <e.g. labs are due Sunday 23:59 after the lab session>
- **Notes:** <anything else the agent should know>
"""

REQUIRED_LABELS = ["Full name", "Professor(s)", "Platform", "Assessment", "Deliverables", "Group work", "Submission"]


class ReadmeCheckTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-readme-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, text, name="README.md"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_check(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

    def state_and_body(self, result):
        """The state value and the lines after the state and work lines."""
        lines = result.stdout.splitlines()
        self.assertTrue(lines and lines[0].startswith("state: "), result.stdout)
        self.assertTrue(lines[1].startswith("work: "), result.stdout)
        return lines[0][len("state: "):], lines[2:]

    def work_of(self, result):
        return result.stdout.splitlines()[1][len("work: "):]

    def edit(self, old, new):
        assert FILLED.count(old) == 1, old
        return self.write(FILLED.replace(old, new))

    # --- field_value (the value of one field, for other scripts) -----------

    def test_field_value_reads_optional_fields(self):
        text = FILLED.replace("- **Submission:** one PDF per team on ILIAS",
                              "- **Submission:** one PDF per team on ILIAS\n- **Late policy:** no late uploads")
        self.assertEqual(readme_check.field_value(text, "Recurring rules", "Submission"),
                         "one PDF per team on ILIAS")
        self.assertEqual(readme_check.field_value(text, "Recurring rules", "Late policy"), "no late uploads")
        self.assertEqual(readme_check.field_value(text, "Facts", "Platform"),
                         "ILIAS course link https://ilias.example/idse")
        self.assertIsNone(readme_check.field_value(text, "Recurring rules", "Team"))

    def test_field_value_unknown_is_none(self):
        for value in ("unknown", "Unknown", "none", "NONE", "-", "", "<e.g. no late uploads>"):
            with self.subTest(value=value):
                text = FILLED.replace("- **Submission:** one PDF per team on ILIAS",
                                      f"- **Submission:** {value}")
                self.assertIsNone(readme_check.field_value(text, "Recurring rules", "Submission"))

    # --- whole files ---------------------------------------------------

    def test_template_is_template_state_with_five_missing(self):
        result = self.run_check(TEMPLATE)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        state, body = self.state_and_body(result)
        self.assertEqual(state, "template")
        self.assertEqual(body, [f"missing: {label}" for label in REQUIRED_LABELS])

    def test_filled_readme_is_complete_and_ok(self):
        result = self.run_check(self.write(FILLED))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state, body = self.state_and_body(result)
        self.assertEqual((state, body), ("complete", ["ok"]))

    def test_old_template_is_partial_with_all_fields_reported(self):
        # It holds content, so intro asks before replacing it.
        result = self.run_check(self.write(OLD_TEMPLATE))
        self.assertEqual(result.returncode, 1)
        state, body = self.state_and_body(result)
        self.assertEqual(state, "partial")
        self.assertEqual(body, [f"missing: {label}" for label in REQUIRED_LABELS])

    def test_old_template_with_a_deliverables_line_still_reports_it_missing(self):
        text = OLD_TEMPLATE + "- **Deliverables:** labs on Sunday\n"
        _, body = self.state_and_body(self.run_check(self.write(text)))
        self.assertEqual(len(body), 7)

    def test_partial_when_some_fields_are_filled(self):
        text = FILLED.replace("- **Platform:** ILIAS course link https://ilias.example/idse", "- **Platform:**")
        text = text.replace("- **Assessment:** written exam 60% + lab portfolio 40%", "- **Assessment:** <e.g. exam>")
        result = self.run_check(self.write(text))
        state, body = self.state_and_body(result)
        self.assertEqual(state, "partial")
        self.assertEqual(body, ["missing: Platform", "missing: Assessment"])

    def test_empty_file_is_missing(self):
        state, _ = self.state_and_body(self.run_check(self.write("")))
        self.assertEqual(state, "missing")

    def test_whitespace_only_file_is_missing(self):
        state, _ = self.state_and_body(self.run_check(self.write("\n  \n")))
        self.assertEqual(state, "missing")

    def test_hand_written_notes_without_fields_are_partial(self):
        result = self.run_check(self.write("# DS1\n\nLabs are graded pass/fail. Ask Prof. M about the exam.\n"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state_and_body(result)[0], "partial")

    def test_optional_fields_are_not_required(self):
        # FILLED has no Exam format, Exam registration, Team or Late policy lines.
        self.assertEqual(self.state_and_body(self.run_check(self.write(FILLED)))[0], "complete")
        text = FILLED + "\n- **Late policy:** <e.g. no late submissions>\n- **Team:**\n"
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[0], "complete")

    # --- field values -----------------------------------------------------

    def test_none_is_an_accepted_value(self):
        path = self.edit("- **Platform:** ILIAS course link https://ilias.example/idse", "- **Platform:** none")
        self.assertEqual(self.state_and_body(self.run_check(path))[0], "complete")

    def test_empty_and_dash_values_are_missing(self):
        path = self.edit("- **Assessment:** written exam 60% + lab portfolio 40%", "- **Assessment:**")
        self.assertEqual(self.state_and_body(self.run_check(path))[1], ["missing: Assessment"])
        path = self.edit("- **Assessment:** written exam 60% + lab portfolio 40%", "- **Assessment:** -")
        self.assertEqual(self.state_and_body(self.run_check(path))[1], ["missing: Assessment"])

    def test_whole_placeholder_is_missing(self):
        path = self.edit("- **Professor(s):** Dr. Jane Doe, Max Mustermann", "- **Professor(s):** <names>")
        self.assertEqual(self.state_and_body(self.run_check(path))[1], ["missing: Professor(s)"])

    def test_eg_placeholder_is_missing(self):
        path = self.edit("- **Assessment:** written exam 60% + lab portfolio 40%",
                         "- **Assessment:** <e.g. written exam 60% + lab portfolio 40%>")
        self.assertEqual(self.state_and_body(self.run_check(path))[1], ["missing: Assessment"])

    def test_angle_brackets_inside_a_real_value_are_not_a_placeholder(self):
        path = self.edit("- **Assessment:** written exam 60% + lab portfolio 40%",
                         "- **Assessment:** exam (<= 90 min) and <5 students>")
        self.assertEqual(self.state_and_body(self.run_check(path))[0], "complete")

    def test_partial_placeholder_in_a_list_is_a_real_value(self):
        path = self.edit("- **Professor(s):** Dr. Jane Doe, Max Mustermann", "- **Professor(s):** Dr. Jane Doe, <second name>")
        self.assertEqual(self.state_and_body(self.run_check(path))[0], "complete")

    def test_email_in_angle_brackets_is_not_a_placeholder(self):
        path = self.edit("- **Professor(s):** Dr. Jane Doe, Max Mustermann",
                         "- **Professor(s):** Dr. Jane Doe <jane@uni.example>")
        self.assertEqual(self.state_and_body(self.run_check(path))[0], "complete")

    def test_continuation_lines_are_the_value(self):
        text = FILLED.replace(
            "- **Assessment:** written exam 60% + lab portfolio 40%",
            "- **Assessment:**\n  written exam 60%\n  + lab portfolio 40%",
        )
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[0], "complete")

    def test_bullet_continuation_lines_are_the_value(self):
        text = FILLED.replace(
            "- **Professor(s):** Dr. Jane Doe, Max Mustermann",
            "- **Professor(s):**\n  - Dr. Jane Doe\n  - Max Mustermann",
        )
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[0], "complete")

    def test_continuation_stops_at_the_next_field(self):
        text = FILLED.replace(
            "- **Platform:** ILIAS course link https://ilias.example/idse",
            "- **Platform:**\n- **Assessment:** written exam",
        )
        result = self.run_check(self.write(text))
        self.assertEqual(self.state_and_body(result)[1], ["missing: Platform"])

    def test_deliverables_is_read_from_recurring_rules_only(self):
        text = FILLED.replace("- **Deliverables:** labs due Sunday 23:59 after the lab session\n", "")
        text = text.replace("- **Platform:**", "- **Deliverables:** labs due Sunday\n- **Platform:**")
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[1], ["missing: Deliverables"])

    def test_missing_recurring_rules_section_reports_deliverables(self):
        text = FILLED.split("## Recurring rules")[0] + "## Terminology\n\n- none\n"
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[1],
                         ["missing: Deliverables", "missing: Group work", "missing: Submission"])

    def test_missing_field_line_is_reported(self):
        text = FILLED.replace("- **Platform:** ILIAS course link https://ilias.example/idse\n", "")
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[1], ["missing: Platform"])

    def test_html_comments_do_not_count_as_values(self):
        text = FILLED.replace("- **Platform:** ILIAS course link https://ilias.example/idse",
                              "- **Platform:** <!-- fill in later --> ")
        self.assertEqual(self.state_and_body(self.run_check(self.write(text)))[1], ["missing: Platform"])

    def test_unknown_is_filled_but_reported_on_its_own_line(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                              "- **Group work:** unknown")
        result = self.run_check(self.write(text))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state, body = self.state_and_body(result)
        self.assertEqual(state, "complete")
        self.assertEqual(body, ["unknown: Group work", "ok"])

    def test_unknown_in_json_is_listed(self):
        text = FILLED.replace("- **Submission:** one PDF per team on ILIAS", "- **Submission:** Unknown")
        result = self.run_check(self.write(text), "--json")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"complete": True, "missing": [], "unknown": ["Submission"],
                                                     "work": "unknown", "state": "complete"})

    def test_group_work_and_submission_are_required(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone\n", "")
        text = text.replace("- **Submission:** one PDF per team on ILIAS\n", "")
        result = self.run_check(self.write(text))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state_and_body(result)[1], ["missing: Group work", "missing: Submission"])

    def test_work_keyword_is_printed_from_the_group_work_value(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                              "- **Group work:** split — everyone does the lab, the group uploads one PDF")
        result = self.run_check(self.write(text))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.work_of(result), "split")

    def test_work_keyword_is_case_insensitive_and_needs_a_word_boundary(self):
        for value, expected in (("GROUP — both submit", "group"), ("Individual", "individual"),
                                ("groups of two", "unknown"), ("none", "unknown")):
            with self.subTest(value=value):
                text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                                      f"- **Group work:** {value}")
                result = self.run_check(self.write(text))
                self.assertEqual(self.work_of(result), expected)

    def test_work_line_does_not_change_completeness(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                              "- **Group work:** a team of two, no keyword here")
        result = self.run_check(self.write(text))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.work_of(result), "unknown")

    def test_work_is_unknown_when_the_field_is_missing(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone\n", "")
        result = self.run_check(self.write(text))
        self.assertEqual(self.work_of(result), "unknown")
        self.assertEqual(self.state_and_body(result)[1], ["missing: Group work"])

    def test_work_in_json_is_the_keyword(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                              "- **Group work:** individual — each student submits alone")
        result = self.run_check(self.write(text), "--json")
        self.assertEqual(json.loads(result.stdout)["work"], "individual")

    def test_the_work_hint_placeholder_is_missing_not_a_value(self):
        text = FILLED.replace("- **Group work:** two students per team; both submit; each graded alone",
                              "- **Group work:** <group | individual | split | unknown> — <who does the work>")
        result = self.run_check(self.write(text))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing: Group work", result.stdout)

    def test_template_lists_the_two_new_guiding_placeholders(self):
        with open(TEMPLATE, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("- **Group work:** <group | individual | split | unknown> — <who does the work, who submits, how members are graded>", text)
        self.assertIn("- **Submission:** <where and how, e.g. one PDF per group on ILIAS>", text)

    # --- --json and exit codes -----------------------------------------------

    def test_json_output_when_complete(self):
        result = self.run_check(self.write(FILLED), "--json")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout),
                         {"complete": True, "missing": [], "unknown": [], "work": "unknown", "state": "complete"})

    def test_json_output_when_template(self):
        result = self.run_check(TEMPLATE, "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout),
                         {"complete": False, "missing": REQUIRED_LABELS, "unknown": [], "work": "unknown",
                          "state": "template"})

    def test_missing_file_is_exit_2_with_state_missing(self):
        result = self.run_check(os.path.join(self.tmp, "nope.md"))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "state: missing\n")
        self.assertIn("cannot read", result.stderr)

    def test_missing_file_with_json_still_exits_2(self):
        result = self.run_check(os.path.join(self.tmp, "nope.md"), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout),
                         {"complete": False, "missing": REQUIRED_LABELS, "unknown": [], "work": "unknown",
                          "state": "missing"})


if __name__ == "__main__":
    unittest.main()
