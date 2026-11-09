"""Tests for scripts/validate_config.py.

Needs PyYAML and jsonschema in the interpreter running the tests. Without them
the schema tests are skipped; the usage-error tests still run.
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
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "validate_config.py")
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
from render_description import render  # noqa: E402
FIXTURES = os.path.join(TESTS_DIR, "fixtures")
INVALID = os.path.join(FIXTURES, "invalid")

try:
    import jsonschema  # noqa: F401
    import yaml  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False


def refresh_descriptions(run):
    """Re-render every create op after a test changed its fields, so only the test's own change is invalid."""
    from render_description import render

    for op in run.get("todoist_ops") or []:
        if isinstance(op, dict) and op.get("op") == "create":
            try:
                op["description"] = render(op)
            except (KeyError, ValueError):
                pass


def run_validator(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
    )


class UsageTests(unittest.TestCase):
    """Exit code 2 for bad invocations. These need no third-party packages."""

    def test_no_arguments_is_usage_error(self):
        result = run_validator()
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_unknown_kind_is_usage_error(self):
        result = run_validator("--kind", "bogus", os.path.join(FIXTURES, "run-example.json"))
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_missing_file_is_usage_error(self):
        result = run_validator("--kind", "run", os.path.join(FIXTURES, "does-not-exist.json"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("file not found", result.stderr)


@unittest.skipUnless(HAVE_DEPS, "needs PyYAML and jsonschema")
class ValidateConfigTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-validate-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def semester_file(self, source, folder="s1_w2026"):
        """Copy a semester fixture into a folder with the given name.

        The semester value must equal the parent folder name, so fixtures that
        sit in tests/fixtures/ cannot be validated where they are.
        """
        directory = os.path.join(self.tmp, folder)
        os.makedirs(directory, exist_ok=True)
        target = os.path.join(directory, "secretary.yaml")
        shutil.copy(source, target)
        return target

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def assert_valid(self, *args):
        result = run_validator(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, f"{args[-1]}: valid\n")
        return result

    def assert_invalid(self, expected_fragments, *args):
        result = run_validator(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for fragment in expected_fragments:
            self.assertIn(fragment, result.stdout)
        return result

    # --- valid documents -------------------------------------------------

    def test_valid_global_config(self):
        self.assert_valid("--kind", "global", os.path.join(FIXTURES, "global-valid.yaml"))

    def test_valid_semester_config(self):
        path = self.semester_file(os.path.join(FIXTURES, "semester-valid.yaml"))
        self.assert_valid("--kind", "semester", path)

    def test_valid_run_example(self):
        self.assert_valid("--kind", "run", os.path.join(FIXTURES, "run-example.json"))

    # --- config files ----------------------------------------------------

    def test_global_bad_date_is_reported_with_path(self):
        self.assert_invalid(
            ["semesters[0].start:"],
            "--kind", "global", os.path.join(INVALID, "global-bad-date.yaml"),
        )

    def test_global_end_before_start(self):
        self.assert_invalid(
            ["semesters[0].end:", "before the start"],
            "--kind", "global", os.path.join(INVALID, "global-end-before-start.yaml"),
        )

    def test_global_default_detail_level_rejects_inherit(self):
        self.assert_invalid(
            ["default_detail_level:"],
            "--kind", "global", os.path.join(INVALID, "global-bad-detail-level.yaml"),
        )

    def test_semester_bad_course_folder_pattern(self):
        path = self.semester_file(os.path.join(INVALID, "semester-bad-course-folder.yaml"))
        self.assert_invalid(
            ["courses[1].folder:", "MOD1-2_AWE"],
            "--kind", "semester", path,
        )

    def test_semester_wrong_detail_level(self):
        path = self.semester_file(os.path.join(INVALID, "semester-bad-detail-level.yaml"))
        self.assert_invalid(
            ["courses[2].detail_level:", "maximal"],
            "--kind", "semester", path,
        )

    def test_semester_typo_in_course_field(self):
        path = self.semester_file(os.path.join(INVALID, "semester-typo-field.yaml"))
        self.assert_invalid(
            ["courses[0]:", "detial_level", "detail_level"],
            "--kind", "semester", path,
        )

    def test_semester_value_must_match_folder(self):
        path = self.semester_file(os.path.join(INVALID, "semester-name-mismatch.yaml"))
        self.assert_invalid(
            ["semester:", "s2_s2027", "s1_w2026"],
            "--kind", "semester", path,
        )

    def test_yaml_syntax_error_is_reported(self):
        path = self.write("secretary.yaml", "version: 1\nsemesters: [unclosed\n")
        result = run_validator("--kind", "global", path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not valid YAML", result.stdout)

    # --- run files -------------------------------------------------------

    def test_run_typo_in_op_field(self):
        self.assert_invalid(
            ["todoist_ops[0]:", "statsu"],
            "--kind", "run", os.path.join(INVALID, "run-typo-op-field.json"),
        )

    def test_run_bad_phase(self):
        self.assert_invalid(
            ["phase:", "'done'"],
            "--kind", "run", os.path.join(INVALID, "run-bad-phase.json"),
        )

    def test_run_move_without_dest(self):
        self.assert_invalid(
            ["file_ops[0]:", "'dest' is a required property"],
            "--kind", "run", os.path.join(INVALID, "run-move-without-dest.json"),
        )

    def test_run_create_without_content(self):
        self.assert_invalid(
            ["todoist_ops[0]:", "'content' is a required property"],
            "--kind", "run", os.path.join(INVALID, "run-create-without-content.json"),
        )

    def test_run_bad_key_pattern(self):
        self.assert_invalid(
            ["todoist_ops[0].key:", "IDSE-HOMEWORK-03"],
            "--kind", "run", os.path.join(INVALID, "run-bad-key.json"),
        )

    def test_run_destination_inside_finished_is_rejected(self):
        self.assert_invalid(
            ["file_ops[0].dest:"],
            "--kind", "run", os.path.join(INVALID, "run-finished-dest.json"),
        )

    def test_run_invalid_json(self):
        path = self.write("run.json", '{"run_id": ')
        result = run_validator("--kind", "run", path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not valid JSON", result.stdout)

    def test_run_skip_op_needs_no_uuid(self):
        # The skip op in the plan's example has no uuid, and the example is valid.
        with open(os.path.join(FIXTURES, "run-example.json"), encoding="utf-8") as handle:
            run = json.load(handle)
        self.assertNotIn("uuid", run["todoist_ops"][2])
        path = self.write("run.json", json.dumps(run))
        self.assert_valid("--kind", "run", path)

    def test_run_update_without_changes(self):
        with open(os.path.join(FIXTURES, "run-example.json"), encoding="utf-8") as handle:
            run = json.load(handle)
        del run["todoist_ops"][1]["changes"]
        path = self.write("run.json", json.dumps(run))
        self.assert_invalid(["todoist_ops[1]:", "'changes' is a required property"],
                            "--kind", "run", path)

    # --- run-file contract: projects, lookup_since, size_bytes --------------

    def example_run(self):
        with open(os.path.join(FIXTURES, "run-example.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def write_mutated_run(self, mutate):
        run = self.example_run()
        mutate(run)
        refresh_descriptions(run)
        return self.write("run.json", json.dumps(run))

    def test_run_top_level_project_is_rejected(self):
        self.assert_invalid(
            ["(root):", "'project' was unexpected"],
            "--kind", "run", os.path.join(INVALID, "run-project-field.json"),
        )

    def test_run_projects_is_required(self):
        self.assert_invalid(
            ["'projects' is a required property"],
            "--kind", "run", os.path.join(INVALID, "run-missing-projects.json"),
        )

    def test_run_lookup_since_is_required(self):
        self.assert_invalid(
            ["'lookup_since' is a required property"],
            "--kind", "run", os.path.join(INVALID, "run-missing-lookup-since.json"),
        )

    def test_run_projects_must_not_be_empty(self):
        path = self.write_mutated_run(lambda run: run.update(projects={}))
        self.assert_invalid(["projects:"], "--kind", "run", path)

    def test_run_size_bytes_must_be_an_integer(self):
        def good(run):
            run["inputs"][0]["size_bytes"] = 1234
        self.assert_valid("--kind", "run", self.write_mutated_run(good))

        def bad(run):
            run["inputs"][0]["size_bytes"] = "big"
        self.assert_invalid(["inputs[0].size_bytes:"], "--kind", "run", self.write_mutated_run(bad))

    # --- run-file key, date and dest anchoring -----------------------------

    def test_valid_keys_are_accepted(self):
        keys = [
            "IDSE-HW-03", "IDSE-LAB-04", "AWE-HW-02", "RDPM-ADMIN-exam-registration",
            "IDSE-RES-W05", "IDSE-RES-W05-ch3-intro", "SaTS1-HW-01", "DS1-PREP-02",
        ]
        for key in keys:
            with self.subTest(key=key):
                def mutate(run, key=key):
                    run["todoist_ops"][0]["key"] = key
                self.assert_valid("--kind", "run", self.write_mutated_run(mutate))

    def test_keys_with_newline_or_bad_hyphens_are_rejected(self):
        cases = {
            "run-key-trailing-newline.json": "todoist_ops[0].key:",
            "run-key-double-hyphen.json": "todoist_ops[0].key:",
            "run-key-trailing-hyphen.json": "todoist_ops[0].key:",
        }
        for name, location in cases.items():
            with self.subTest(fixture=name):
                self.assert_invalid([location], "--kind", "run", os.path.join(INVALID, name))

    def test_date_and_dest_with_trailing_newline_are_rejected(self):
        self.assert_invalid(
            ["inputs[0].source_date:"],
            "--kind", "run", os.path.join(INVALID, "run-date-trailing-newline.json"),
        )
        self.assert_invalid(
            ["file_ops[0].dest:"],
            "--kind", "run", os.path.join(INVALID, "run-dest-trailing-newline.json"),
        )

    def test_create_op_requires_semester(self):
        self.assert_invalid(
            ["todoist_ops[0]:", "'semester' is a required property"],
            "--kind", "run", os.path.join(INVALID, "run-create-without-semester.json"),
        )

    def test_update_op_requires_semester(self):
        def mutate(run):
            del run["todoist_ops"][1]["semester"]
        self.assert_invalid(["todoist_ops[1]:", "'semester' is a required property"],
                            "--kind", "run", self.write_mutated_run(mutate))

    def test_skip_op_needs_no_semester(self):
        def mutate(run):
            run["todoist_ops"][2].pop("semester", None)
        self.assert_valid("--kind", "run", self.write_mutated_run(mutate))

    def test_complete_op_is_not_allowed(self):
        def mutate(run):
            run["todoist_ops"][2]["op"] = "complete"
        self.assert_invalid(["todoist_ops[2].op:"], "--kind", "run", self.write_mutated_run(mutate))

    # --- run-file cross-checks ---------------------------------------------

    def test_trash_is_rejected_by_the_schema(self):
        def mutate(run):
            run["file_ops"][0]["action"] = "trash"
        self.assert_invalid(["file_ops[0].action:"], "--kind", "run", self.write_mutated_run(mutate))

    def test_file_op_file_must_be_an_input(self):
        def mutate(run):
            run["inputs"] = [item for item in run["inputs"] if item["file"] != "IDSE_L05.pdf"]
        self.assert_invalid(
            ["file_ops[0].file:", "does not appear in inputs"],
            "--kind", "run", self.write_mutated_run(mutate),
        )

    def test_create_and_update_sources_must_name_an_input(self):
        def mutate(run):
            run["todoist_ops"][0]["source"] = "IDSE_L05 p.31"   # create: no extension
            run["todoist_ops"][1]["source"] = "ilias announcement"  # update: names nothing
        document = self.write_mutated_run(mutate)
        self.assert_invalid(
            ["todoist_ops[0].source:", "does not name an entry in inputs",
             "todoist_ops[1].source:"],
            "--kind", "run", document,
        )

    def test_skip_source_is_not_checked_against_inputs(self):
        def mutate(run):
            run["todoist_ops"][2]["source"] = "free text"
        self.assert_valid("--kind", "run", self.write_mutated_run(mutate))

    def test_duplicate_create_keys_are_rejected(self):
        def mutate(run):
            run["todoist_ops"].append(dict(run["todoist_ops"][0]))
        self.assert_invalid(
            ["todoist_ops[3].key:", "second create for 'IDSE-LAB-04'"],
            "--kind", "run", self.write_mutated_run(mutate),
        )

    # --- config files: duplicate keys, kind mismatch, unreadable -----------

    def test_duplicate_yaml_keys_are_rejected_once_with_the_path(self):
        path = self.write("secretary.yaml", "version: 1\nversion: 2\n")
        result = run_validator("--kind", "global", path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("duplicate key 'version'", result.stdout)
        self.assertEqual(result.stdout.count(path), 1, result.stdout)

    def test_global_kind_rejects_a_semester_file_and_the_reverse(self):
        semester = self.semester_file(os.path.join(FIXTURES, "semester-valid.yaml"))
        self.assert_invalid(["'semesters' is a required property"], "--kind", "global", semester)
        self.assert_invalid(["'semester' is a required property", "'semesters' were unexpected"],
                            "--kind", "semester",
                            os.path.join(FIXTURES, "global-valid.yaml"))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read any file")
    def test_unreadable_file_gives_one_line_and_exit_1(self):
        path = self.write("secretary.yaml", "version: 1\n")
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o600)
        result = run_validator("--kind", "global", path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertIn("cannot read file", result.stdout)

    # --- schedule files (--kind schedule) ----------------------------------

    SCHEDULE = os.path.join(FIXTURES, "schedule-synthetic.json")

    def write_mutated_schedule(self, mutate):
        with open(self.SCHEDULE, encoding="utf-8") as handle:
            schedule = json.load(handle)
        mutate(schedule)
        return self.write("schedule.json", json.dumps(schedule))

    def test_synthetic_schedule_is_valid(self):
        self.assert_valid("--kind", "schedule", self.SCHEDULE)

    def test_schedule_weekday_must_match_the_date(self):
        self.assert_invalid(
            ["events[0].weekday:", "'Tue' does not match 2026-10-19"],
            "--kind", "schedule", os.path.join(INVALID, "schedule-weekday-mismatch.json"),
        )

    def test_schedule_course_id_must_exist_in_courses(self):
        self.assert_invalid(
            ["events[0].course_id:", "'GAMMA' is not an id in courses"],
            "--kind", "schedule", os.path.join(INVALID, "schedule-unknown-course.json"),
        )

    def test_schedule_component_must_be_a_known_value(self):
        self.assert_invalid(
            ["events[0].component:", "'seminar'"],
            "--kind", "schedule", os.path.join(INVALID, "schedule-bad-component.json"),
        )

    def test_event_end_must_be_after_start(self):
        def mutate(schedule):
            schedule["events"][0]["end"] = "08:30"
        self.assert_invalid(
            ["events[0].end:", "is not after the start '08:30'"],
            "--kind", "schedule", self.write_mutated_schedule(mutate),
        )

    def test_group_option_times_must_be_ordered(self):
        def mutate(schedule):
            schedule["events"][1]["group_options"][0]["end"] = "10:00"
        self.assert_invalid(
            ["events[1].group_options[0].end:", "is not after the start '10:15'"],
            "--kind", "schedule", self.write_mutated_schedule(mutate),
        )

    def test_period_end_must_not_be_before_start(self):
        def mutate(schedule):
            schedule["periods"][0]["end"] = "2026-09-30"
        self.assert_invalid(
            ["periods[0].end:", "before the start '2026-10-01'"],
            "--kind", "schedule", self.write_mutated_schedule(mutate),
        )

    def test_session_no_must_be_at_least_one(self):
        def mutate(schedule):
            schedule["events"][0]["session_no"] = 0
        self.assert_invalid(
            ["events[0].session_no:"],
            "--kind", "schedule", self.write_mutated_schedule(mutate),
        )

    def test_null_start_and_end_are_allowed_but_bad_times_are_not(self):
        def nulls(schedule):
            schedule["events"][0]["start"] = None
            schedule["events"][0]["end"] = None
        self.assert_valid("--kind", "schedule", self.write_mutated_schedule(nulls))

        def bad_format(schedule):
            schedule["events"][0]["start"] = "8:30"
        self.assert_invalid(["events[0].start:"], "--kind", "schedule",
                            self.write_mutated_schedule(bad_format))

    def test_unknown_event_key_is_rejected(self):
        def mutate(schedule):
            schedule["events"][0]["colour"] = "red"
        self.assert_invalid(["events[0]:", "'colour' was unexpected"],
                            "--kind", "schedule", self.write_mutated_schedule(mutate))

    def test_schedule_patterns_reject_trailing_newlines(self):
        def mutate(schedule):
            schedule["events"][0]["id"] = "E001\n"
            schedule["events"][1]["date"] = "2026-10-20\n"
        self.assert_invalid(["events[0].id:", "events[1].date:"],
                            "--kind", "schedule", self.write_mutated_schedule(mutate))

    def test_schedule_schema_version_is_pinned(self):
        def mutate(schedule):
            schedule["schema_version"] = "2.0"
        self.assert_invalid(["schema_version:"], "--kind", "schedule",
                            self.write_mutated_schedule(mutate))

    # --- semester config: optional schedule path ---------------------------

    def test_semester_with_schedule_validates(self):
        path = self.semester_file(os.path.join(FIXTURES, "semester-valid.yaml"))
        self.assert_valid("--kind", "semester", path)

    def test_semester_without_schedule_validates(self):
        with open(os.path.join(FIXTURES, "semester-valid.yaml"), encoding="utf-8") as handle:
            text = "".join(line for line in handle if not line.startswith("schedule:"))
        path = self.semester_file_from_text(text)
        self.assert_valid("--kind", "semester", path)

    def test_semester_schedule_path_must_stay_in_misc_schedule(self):
        path = self.semester_file(os.path.join(INVALID, "semester-bad-schedule.yaml"))
        self.assert_invalid(["schedule:"], "--kind", "semester", path)

    def semester_file_from_text(self, text, folder="s1_w2026"):
        directory = os.path.join(self.tmp, folder)
        os.makedirs(directory, exist_ok=True)
        target = os.path.join(directory, "secretary.yaml")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        return target

    # --- run files: priority, pages, filtered, nested destinations, ACC ----

    PLAN = os.path.join(FIXTURES, "run-plan-reprioritize.json")

    def load_plan(self):
        with open(self.PLAN, encoding="utf-8") as handle:
            return json.load(handle)

    def write_mutated_plan(self, mutate):
        plan = self.load_plan()
        mutate(plan)
        refresh_descriptions(plan)
        return self.write("plan.json", json.dumps(plan))

    def test_create_op_without_priority_is_rejected(self):
        def mutate(run):
            del run["todoist_ops"][0]["priority"]
        self.assert_invalid(["todoist_ops[0].priority:", "missing"],
                            "--kind", "run", self.write_mutated_run(mutate))

    def test_create_priority_must_match_the_rule(self):
        def mutate(run):
            run["todoist_ops"][0]["priority"] = "p3"  # due 2026-11-09 is 7 days away: p1
        self.assert_invalid(["todoist_ops[0].priority:", "'p3' does not match the rule, which gives p1"],
                            "--kind", "run", self.write_mutated_run(mutate))

    def test_update_priority_must_match_the_new_due_date(self):
        def mutate(run):
            run["todoist_ops"][1]["priority"] = "p1"  # new due 2026-11-21 is 19 days away: p3
        self.assert_invalid(["todoist_ops[1].priority:", "gives p3"],
                            "--kind", "run", self.write_mutated_run(mutate))

    def test_reprioritize_updates_need_no_due_date_to_pass(self):
        self.assert_valid("--kind", "run", self.PLAN)

    def test_run_date_comes_from_the_run_id(self):
        def mutate(run):
            run["run_id"] = "2026-11-20T0900_s1_IDSE"  # the due date is now 2 days away
        self.assert_invalid(["todoist_ops[1].priority:", "gives p1"],
                            "--kind", "run", self.write_mutated_run(mutate))

    def test_incomplete_pages_with_a_reason_are_valid(self):
        def mutate(run):
            item = run["inputs"][1]                     # 4 of 6 read, reason given in the fixture
            self.assertEqual(item["pages_skipped"], 2)
        self.assert_valid("--kind", "run", self.PLAN)

    def test_pages_skipped_is_a_count_not_a_list(self):
        def mutate(run):
            run["inputs"][1]["pages_skipped"] = [{"page": 5, "reason": "photo"}]
        self.assert_invalid(["inputs[1].pages_skipped:"],
                            "--kind", "run", self.write_mutated_plan(mutate))

    def test_filtered_entries_need_all_four_fields(self):
        def mutate(run):
            del run["filtered"][0]["reason"]
        self.assert_invalid(["filtered[0]:", "'reason' is a required property"],
                            "--kind", "run", self.write_mutated_plan(mutate))

    def test_filtered_type_must_be_a_task_type(self):
        def mutate(run):
            run["filtered"][0]["type"] = "homework"
        self.assert_invalid(["filtered[0].type:"], "--kind", "run", self.write_mutated_plan(mutate))

    def test_filtered_is_optional(self):
        def mutate(run):
            del run["filtered"]
        self.assert_valid("--kind", "run", self.write_mutated_plan(mutate))

    def test_acc_key_is_accepted_and_priority_enum_is_checked(self):
        def acc(run):
            run["todoist_ops"][0]["key"] = "IDSE-ACC-00"
        self.assert_valid("--kind", "run", self.write_mutated_run(acc))

        def bad_priority(run):
            run["todoist_ops"][0]["priority"] = "p5"
        self.assert_invalid(["todoist_ops[0].priority:"], "--kind", "run",
                            self.write_mutated_run(bad_priority))

    def test_nested_module_destination_is_accepted(self):
        def mutate(run):
            run["file_ops"][0]["dest"] = "s1_w2026/MOD1-05_SaTS1/E&P/lectures/"
        self.assert_valid("--kind", "run", self.write_mutated_run(mutate))

    def test_reserved_or_hidden_module_destinations_are_rejected(self):
        for dest in ("s1_w2026/MOD1-05_SaTS1/lectures/lectures/",
                     "s1_w2026/MOD1-05_SaTS1/homework/finished/",
                     "s1_w2026/MOD1-05_SaTS1/.hidden/lectures/",
                     "s1_w2026/MOD1-05_SaTS1/E&P/../lectures/"):
            with self.subTest(dest=dest):
                def mutate(run, dest=dest):
                    run["file_ops"][0]["dest"] = dest
                self.assert_invalid(["file_ops[0].dest:"], "--kind", "run",
                                    self.write_mutated_run(mutate))

    # --- semester configs: modules, unit codes, schedule ids ---------------

    def semester_text(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_valid_modules_config_passes(self):
        path = self.semester_file(os.path.join(FIXTURES, "semester-modules-valid.yaml"))
        self.assert_valid("--kind", "semester", path)

    def test_container_with_its_own_section_is_valid(self):
        # The plan lets a container keep its own section and detail level; that is not a leaf error.
        path = self.semester_file(os.path.join(FIXTURES, "semester-modules-valid.yaml"))
        self.assert_valid("--kind", "semester", path)

    def test_duplicate_unit_code_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-modules-duplicate-code.yaml"))
        self.assert_invalid(["courses[2].modules[1].code:", "code 'IDSE' is already used at courses[0].code"],
                            "--kind", "semester", path)

    def test_module_folder_with_a_slash_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-module-folder-slash.yaml"))
        self.assert_invalid(["courses[2].modules[1].folder:", "'E/P'"],
                            "--kind", "semester", path)

    def test_module_folder_dotdot_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-module-folder-dotdot.yaml"))
        self.assert_invalid(["courses[2].modules[1].folder:", "'..'"],
                            "--kind", "semester", path)

    def test_module_folder_reserved_name_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-module-folder-reserved.yaml"))
        self.assert_invalid(["courses[2].modules[1].folder:", "'lectures'"],
                            "--kind", "semester", path)

    def test_module_code_with_an_ampersand_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-module-code-ampersand.yaml"))
        self.assert_invalid(["courses[2].modules[1].code:"], "--kind", "semester", path)

    def test_container_with_neither_section_nor_modules_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-container-neither.yaml"))
        self.assert_invalid(["courses[2]:", "'todoist_section' is a required property"], "--kind", "semester", path)

    def test_empty_module_list_is_rejected(self):
        path = self.semester_file(os.path.join(INVALID, "semester-empty-modules.yaml"))
        self.assert_invalid(["courses[2].modules:"], "--kind", "semester", path)

    def test_schedule_ids_are_checked_when_the_schedule_exists(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "schedule: misc/schedule/synthetic.json\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: CPC\n        code: CPC\n        todoist_section: MOD1-05_CPC\n"
            "        schedule_ids: [ALPHA]\n"
            "      - folder: E&P\n        code: EP\n        todoist_section: MOD1-05_EP\n"
            "        schedule_ids: [GAMMA]\n"
        )
        path = self.semester_file_from_text(text)
        schedule_dir = os.path.join(os.path.dirname(path), "misc", "schedule")
        os.makedirs(schedule_dir)
        shutil.copy(os.path.join(FIXTURES, "schedule-synthetic.json"),
                    os.path.join(schedule_dir, "synthetic.json"))
        self.assert_invalid(["courses[0].modules[1].schedule_ids[0]:", "'GAMMA' is not a course id"],
                            "--kind", "semester", path)

    def test_schedule_ids_check_is_skipped_when_the_schedule_is_missing(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "schedule: misc/schedule/not-there.json\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: CPC\n        code: CPC\n        todoist_section: MOD1-05_CPC\n"
            "        schedule_ids: [ANYTHING]\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_valid("--kind", "semester", path)

    # --- batch: reprioritize, pages, unit uniqueness, schedule ids ----------

    def test_empty_inbox_with_only_reprioritize_ops_validates(self):
        def mutate(run):
            run["inputs"] = []
            run["file_ops"] = []
            run["todoist_ops"] = [
                {"op": "update", "key": "AWE-HW-02", "uuid": "r1", "semester": "s1_w2026",
                 "changes": {"priority": ["p3", "p2"]}, "priority": "p2",
                 "source": "reprioritize", "status": "pending"},
                {"op": "update", "key": "IDSE-HW-03", "uuid": "r2", "semester": "s1_w2026",
                 "changes": {"priority": ["p2", "p1"]}, "priority": "p1",
                 "source": "reprioritize", "status": "pending"},
            ]
        self.assert_valid("--kind", "run", self.write_mutated_run(mutate))

    def test_reprioritize_source_is_only_for_priority_only_updates(self):
        def create_with_it(run):
            run["todoist_ops"][0]["source"] = "reprioritize"
        self.assert_invalid(["todoist_ops[0].source:", "does not name an entry in inputs"],
                            "--kind", "run", self.write_mutated_run(create_with_it))

        def update_with_it(run):
            run["todoist_ops"][1]["source"] = "reprioritize"   # changes.due is not priority-only
        self.assert_invalid(["todoist_ops[1].source:"], "--kind", "run",
                            self.write_mutated_run(update_with_it))

    def test_every_input_needs_pages_total_and_pages_read(self):
        def no_total(run):
            del run["inputs"][0]["pages_total"]
        self.assert_invalid(["inputs[0]:", "'pages_total' is a required property"],
                            "--kind", "run", self.write_mutated_run(no_total))

        def image_without_pages(run):
            run["inputs"].append({"file": "shot.png", "kind": "image", "source_date": None})
        self.assert_invalid(["inputs[2]:", "'pages_total' is a required property"],
                            "--kind", "run", self.write_mutated_run(image_without_pages))

    def test_pages_total_zero_is_an_error(self):
        def zero(run):
            run["inputs"][0]["pages_total"] = 0
            run["inputs"][0]["pages_read"] = 0
        self.assert_invalid(["inputs[0].pages_total:"], "--kind", "run", self.write_mutated_run(zero))

    def test_pages_must_add_up(self):
        def short(run):
            run["inputs"][0]["pages_read"] = 5         # total is 12 and nothing is skipped
        self.assert_invalid(["inputs[0].pages_read:", "must equal pages_total 12"],
                            "--kind", "run", self.write_mutated_run(short))

    def test_pages_read_above_total_is_rejected(self):
        def over(run):
            run["inputs"][0]["pages_read"] = 13
        self.assert_invalid(["inputs[0].pages_read:", "more than pages_total 12"],
                            "--kind", "run", self.write_mutated_run(over))

    def test_skipped_pages_need_a_reason(self):
        def no_reason(run):
            item = run["inputs"][1]                     # 4 + 2 = 6, reason removed
            del item["skipped_reason"]
        self.assert_invalid(["inputs[1]:", "'skipped_reason' is a required property"],
                            "--kind", "run", self.write_mutated_plan(no_reason))

    def test_blank_skipped_reason_is_rejected(self):
        def blank(run):
            run["inputs"][1]["skipped_reason"] = "   "
        self.assert_invalid(["inputs[1].skipped_reason:"], "--kind", "run",
                            self.write_mutated_plan(blank))

    def test_skipped_pages_default_to_zero(self):
        def no_skip(run):
            run["inputs"][0].pop("pages_skipped", None)
        self.assert_valid("--kind", "run", self.write_mutated_run(no_skip))

    def test_awaiting_filing_is_a_list_of_files(self):
        def as_integer(run):
            run["awaiting_filing"] = 2
        self.assert_invalid(["awaiting_filing:"], "--kind", "run", self.write_mutated_run(as_integer))

        def as_list(run):
            run["awaiting_filing"] = [{"file": "EP_L01.pdf", "size_bytes": 88211}]
        self.assert_valid("--kind", "run", self.write_mutated_run(as_list))

    def test_update_with_a_due_change_needs_a_priority(self):
        def missing(run):
            del run["todoist_ops"][1]["priority"]     # changes.due is [old, 2026-11-21]
        self.assert_invalid(["todoist_ops[1].priority:", "missing"],
                            "--kind", "run", self.write_mutated_run(missing))

    def test_priority_only_update_must_equal_changes_priority_new_value(self):
        def mismatch(run):
            run["todoist_ops"].append({
                "op": "update", "key": "IDSE-HW-03", "uuid": "r9", "semester": "s1_w2026",
                "changes": {"priority": ["p2", "p1"]}, "priority": "p3",
                "source": "reprioritize", "status": "pending"})
        self.assert_invalid(["todoist_ops[3].priority:", "must equal changes.priority[1] 'p1'"],
                            "--kind", "run", self.write_mutated_run(mismatch))

        def missing(run):
            run["todoist_ops"].append({
                "op": "update", "key": "IDSE-HW-03", "uuid": "r9", "semester": "s1_w2026",
                "changes": {"priority": ["p2", "p1"]},
                "source": "reprioritize", "status": "pending"})
        self.assert_invalid(["todoist_ops[3].priority:", "missing"],
                            "--kind", "run", self.write_mutated_run(missing))

    def test_dest_reserved_names_are_refused_case_insensitively(self):
        for dest in ("s1_w2026/MOD1-05_SaTS1/Lectures/lectures/",
                     "s1_w2026/MOD1-05_SaTS1/FINISHED/lectures/"):
            with self.subTest(dest=dest):
                def mutate(run, dest=dest):
                    run["file_ops"][0]["dest"] = dest
                self.assert_invalid(["file_ops[0].dest:"], "--kind", "run",
                                    self.write_mutated_run(mutate))

    def test_dest_with_control_characters_is_refused(self):
        def mutate(run):
            run["file_ops"][0]["dest"] = "s1_w2026/MOD1-05_SaTS1/E\x01P/lectures/"
        self.assert_invalid(["file_ops[0].dest:"], "--kind", "run", self.write_mutated_run(mutate))

    def test_course_folders_are_unique_case_insensitively(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-01_IDSE\n    code: IDSE\n    todoist_section: IDSE\n    detail_level: inherit\n"
            "  - folder: MOD1-01_idse\n    code: IDSE2\n    todoist_section: IDSE2\n    detail_level: inherit\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_invalid(["courses[1].folder:", "course folder 'MOD1-01_idse' is already used"],
                            "--kind", "semester", path)

    def test_unit_codes_and_sections_are_unique_case_insensitively(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-01_IDSE\n    code: IDSE\n    todoist_section: Shared\n    detail_level: inherit\n"
            "  - folder: MOD1-02_AWE\n    code: idse\n    todoist_section: shared\n    detail_level: inherit\n"
        )
        path = self.semester_file_from_text(text)
        result = run_validator("--kind", "semester", path)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("unit code 'idse' is already used at courses[0].code", result.stdout)
        self.assertIn("Todoist section 'shared' is already used at courses[0].todoist_section", result.stdout)

    def test_module_folders_are_unique_within_a_container_case_insensitively(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: CPC\n        code: CPC\n        todoist_section: MOD1-05_CPC\n"
            "      - folder: cpc\n        code: CPC2\n        todoist_section: MOD1-05_CPC2\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_invalid(["courses[0].modules[1].folder:", "module folder 'cpc' is already used"],
                            "--kind", "semester", path)

    def test_module_folder_with_control_characters_is_rejected(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: \"E\\x01P\"\n        code: EP\n        todoist_section: MOD1-05_EP\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_invalid(["courses[0].modules[0].folder:"], "--kind", "semester", path)

    def test_schedule_ids_without_a_schedule_field_are_reported(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: CPC\n        code: CPC\n        todoist_section: MOD1-05_CPC\n"
            "        schedule_ids: [ALPHA]\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_invalid(["courses[0].modules[0].schedule_ids:", "has no schedule field"],
                            "--kind", "semester", path)

    def test_schedule_id_claimed_by_two_modules_is_reported(self):
        text = (
            "version: 1\nsemester: s1_w2026\n"
            "schedule: misc/schedule/not-there.json\n"
            "todoist:\n  project: \"Masters S1 W2026\"\n"
            "filing:\n  mode: confirm\n"
            "courses:\n"
            "  - folder: MOD1-05_SaTS1\n    code: SaTS1\n    todoist_section: MOD1-05_SaTS1\n"
            "    modules:\n"
            "      - folder: CPC\n        code: CPC\n        todoist_section: MOD1-05_CPC\n"
            "        schedule_ids: [SATS_CPC]\n"
            "      - folder: EP\n        code: EP\n        todoist_section: MOD1-05_EP\n"
            "        schedule_ids: [sats_cpc]\n"
        )
        path = self.semester_file_from_text(text)
        self.assert_invalid(["courses[0].modules[1].schedule_ids[0]:",
                             "schedule_id 'sats_cpc' is already used at courses[0].modules[0].schedule_ids[0]"],
                            "--kind", "semester", path)


@unittest.skipUnless(HAVE_DEPS, "needs PyYAML and jsonschema")
class RunDigestRenderIntroTests(unittest.TestCase):
    """Run-file checks added with digests, rendered descriptions and intro mode."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-validate-run-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def example_run(self):
        with open(os.path.join(FIXTURES, "run-example.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def write_run(self, run):
        path = os.path.join(self.tmp, "run.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(run, handle, ensure_ascii=False)
        return path

    def write_digest(self, digest, name="digest.json"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(digest, handle, ensure_ascii=False)
        return path

    def run_validate(self, run):
        return run_validator("--kind", "run", self.write_run(run))

    def assert_valid_run(self, run):
        result = self.run_validate(run)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_run_error(self, run, fragments):
        result = self.run_validate(run)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for fragment in fragments:
            self.assertIn(fragment, result.stdout)
        return result.stdout

    def digest_for(self, **overrides):
        digest = {
            "version": 1,
            "source": "IDSE_L05.pdf",
            "kind": "document",
            "format": "pdf",
            "pages_total": 12,
            "pages_read": 12,
            "pages_skipped": 0,
            "summary": "Normalisation of relational schemas.",
            "topics": ["functional dependencies", "BCNF", "lossless decomposition"],
            "candidates": [],
            "ignored": [],
            "facts": [],
            "urls": [],
        }
        digest.update(overrides)
        return digest

    def with_digest(self, digest):
        run = self.example_run()
        run["inputs"][0]["digest"] = self.write_digest(digest)
        return run

    def rendered_create(self):
        """A create op with an about, with its description rendered the right way."""
        op = {
            "op": "create",
            "key": "IDSE-LAB-04",
            "uuid": "8f3a-0001",
            "content": "Lab 4: ER modelling",
            "about": "Solve tasks 1-3 and upload the PDF",
            "source": "IDSE_L05.pdf p.31",
            "due": "2026-11-09T23:59",
            "created_on": "2026-10-28",
            "section": "IDSE",
            "labels": ["deliverable"],
            "status": "pending",
            "semester": "s1_w2026",
            "priority": "p1",
        }
        op["description"] = render(op)
        return op

    # --- digests -------------------------------------------------------

    def test_digest_with_matching_counts_is_valid(self):
        self.assert_valid_run(self.with_digest(self.digest_for()))

    def test_digest_with_skipped_pages_needs_the_same_reason(self):
        run = self.with_digest(self.digest_for(pages_read=11, pages_skipped=1,
                                               skipped_reason="p.3 blank"))
        run["inputs"][0]["pages_read"] = 11
        run["inputs"][0]["pages_skipped"] = 1
        run["inputs"][0]["skipped_reason"] = "p.3 blank"
        self.assert_valid_run(run)

        run["inputs"][0]["skipped_reason"] = "p.4 blank"
        self.assert_run_error(run, ["inputs[0].skipped_reason:", "'IDSE_L05.pdf'", "p.4 blank"])

    def test_digest_page_count_mismatch_names_the_input(self):
        run = self.with_digest(self.digest_for(pages_read=11))
        stdout = self.assert_run_error(run, ["inputs[0].pages_read:"])
        self.assertIn("digest for input 'IDSE_L05.pdf' has pages_read 11, the input has 12", stdout)

    def test_digest_total_and_skipped_mismatch(self):
        run = self.with_digest(self.digest_for(pages_total=13, pages_skipped=1))
        self.assert_run_error(run, ["inputs[0].pages_total:", "inputs[0].pages_skipped:"])

    def test_digest_file_that_does_not_exist(self):
        run = self.example_run()
        run["phase"] = "awaiting_confirmation"
        run["inputs"][0]["digest"] = os.path.join(self.tmp, "missing-digest.json")
        self.assert_run_error(run, ["inputs[0].digest:", "digest for input 'IDSE_L05.pdf' does not exist"])

    def test_missing_digest_is_accepted_once_the_plan_is_approved(self):
        # Digests live in a temp folder, so a resumed or closed run may have lost them.
        for phase in ("applying", "logging", "filing", "closed"):
            run = self.example_run()
            run["phase"] = phase
            run["inputs"][0]["digest"] = os.path.join(self.tmp, "missing-digest.json")
            result = self.run_validate(run)
            self.assertNotIn("does not exist", result.stdout, phase)

    def test_digest_file_that_does_not_parse(self):
        path = os.path.join(self.tmp, "broken.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        run = self.example_run()
        run["inputs"][0]["digest"] = path
        self.assert_run_error(run, ["inputs[0].digest:", "digest for input 'IDSE_L05.pdf' cannot be read"])

    def test_digest_must_be_an_absolute_path(self):
        run = self.example_run()
        run["inputs"][0]["digest"] = "digest.json"
        result = self.run_validate(run)
        self.assertEqual(result.returncode, 1)
        self.assertIn("inputs[0].digest:", result.stdout)

    # --- rendered descriptions -----------------------------------------

    def test_rendered_description_is_valid(self):
        run = self.example_run()
        run["todoist_ops"][0] = self.rendered_create()
        self.assert_valid_run(run)

    def test_hand_edited_description_is_rejected(self):
        run = self.example_run()
        op = self.rendered_create()
        op["description"] = op["description"].replace("Solve tasks", "Do the tasks")
        run["todoist_ops"][0] = op
        self.assert_run_error(run, [
            "todoist_ops[0].description:",
            "description not rendered by render_description.py; run it",
        ])

    def test_about_without_a_description_is_rejected(self):
        run = self.example_run()
        op = self.rendered_create()
        del op["description"]
        run["todoist_ops"][0] = op
        self.assert_run_error(run, ["description not rendered by render_description.py; run it"])

    def test_about_without_created_on_cannot_be_rendered(self):
        run = self.example_run()
        op = self.rendered_create()
        del op["created_on"]
        run["todoist_ops"][0] = op
        self.assert_run_error(run, ["todoist_ops[0]: cannot render the description: created_on is required"])

    def test_description_must_contain_the_key_line(self):
        run = self.example_run()
        run["todoist_ops"][0]["description"] = "Some text without the key\n---"
        self.assert_run_error(run, ["todoist_ops[0].description:", "must contain a line 'key: IDSE-LAB-04'"])

    def test_key_line_must_match_exactly(self):
        run = self.example_run()
        run["todoist_ops"][0]["description"] = "Text\nkey: IDSE-LAB-04 extra"
        self.assert_run_error(run, ["must contain a line 'key: IDSE-LAB-04'"])

    def test_subtask_description_is_the_two_line_form(self):
        run = self.example_run()
        run["todoist_ops"].append({
            "op": "create", "key": "IDSE-RES-W05-video", "uuid": "u-sub", "content": "Normalisation video",
            "source": "IDSE_L05.pdf p.4", "parent_key": "IDSE-LAB-04", "semester": "s1_w2026",
            "created_on": "2026-10-28", "status": "pending", "priority": "p4",
            "description": "key: IDSE-RES-W05-video\nsource: IDSE_L05.pdf p.4",
        })
        self.assert_valid_run(run)

    def test_subtask_with_a_full_layout_description_is_rejected(self):
        run = self.example_run()
        run["todoist_ops"].append({
            "op": "create", "key": "IDSE-RES-W05-video", "uuid": "u-sub", "content": "Normalisation video",
            "source": "IDSE_L05.pdf p.4", "parent_key": "IDSE-LAB-04", "semester": "s1_w2026",
            "created_on": "2026-10-28", "status": "pending", "priority": "p4",
            "description": "Watch it.\nkey: IDSE-RES-W05-video\nsource: IDSE_L05.pdf p.4\n---",
        })
        self.assert_run_error(run, ["todoist_ops[3].description:", "description not rendered by render_description.py"])

    def test_create_without_created_on_is_a_schema_error(self):
        run = self.example_run()
        op = self.rendered_create()
        del op["created_on"]
        run["todoist_ops"][0] = op
        self.assert_run_error(run, ["todoist_ops[0]:", "'created_on' is a required property"])

    def test_create_without_about_or_parent_key_is_a_schema_error(self):
        run = self.example_run()
        op = self.rendered_create()
        del op["about"]
        run["todoist_ops"][0] = op
        self.assert_run_error(run, ["todoist_ops[0]:", "'about' is a required property"])

    def test_a_render_failure_is_reported_once(self):
        run = self.example_run()
        op = self.rendered_create()
        del op["created_on"]
        op["description"] = "not the layout"
        run["todoist_ops"][0] = op
        stdout = self.assert_run_error(run, ["todoist_ops[0]: cannot render the description"])
        self.assertNotIn("must contain a line 'key:", stdout)

    def test_description_rules_do_not_apply_to_updates(self):
        run = self.example_run()
        run["todoist_ops"][1]["description"] = "a description without any key line"
        self.assert_valid_run(run)

    # --- intro mode ----------------------------------------------------

    def test_intro_run_without_file_ops_is_valid(self):
        run = self.example_run()
        run["mode"] = "intro"
        run["file_ops"] = []
        self.assert_valid_run(run)

    def test_intro_run_with_file_ops_is_rejected(self):
        run = self.example_run()
        run["mode"] = "intro"
        self.assert_run_error(run, ["file_ops: mode intro must not have file_ops"])

    # --- schema additions ----------------------------------------------

    def test_input_with_lecture_deck_fields_is_valid(self):
        run = self.example_run()
        run["inputs"][0].update({
            "summary": "Normalisation: functional dependencies, 1NF-3NF and BCNF.",
            "topics": ["functional dependencies", "BCNF", "lossless decomposition"],
            "is_lecture_deck": True,
            "lecture_no": 5,
            "deck_date": "2026-10-28",
            "summary_index": "s1_w2026/MOD1-01_IDSE/lectures/summaries.md",
            "unit": "IDSE",
        })
        self.assert_valid_run(run)

    def test_summary_index_must_point_at_a_lectures_summaries_table(self):
        run = self.example_run()
        run["inputs"][0]["summary_index"] = "s1_w2026/MOD1-01_IDSE/summaries.md"
        self.assert_run_error(run, ["inputs[0].summary_index:"])

    def test_lecture_no_may_be_null(self):
        run = self.example_run()
        run["inputs"][0]["lecture_no"] = None
        self.assert_valid_run(run)

    def test_created_on_undated_and_channel_are_valid(self):
        run = self.example_run()
        op = self.rendered_create()
        op.update({"created_on": "undated", "channel": "ILIAS"})
        op["description"] = render(op)
        run["todoist_ops"][0] = op
        self.assert_valid_run(run)

    def test_created_as_and_complete_after_create_are_not_allowed(self):
        run = self.example_run()
        run["todoist_ops"][0]["created_as"] = "missed"
        self.assert_run_error(run, ["todoist_ops[0]:", "'created_as' was unexpected"])
        run = self.example_run()
        run["todoist_ops"][0]["complete_after_create"] = True
        self.assert_run_error(run, ["todoist_ops[0]:", "'complete_after_create' was unexpected"])

    def test_created_on_must_be_a_date_or_undated(self):
        run = self.example_run()
        run["todoist_ops"][0]["created_on"] = "28.10.2026"
        self.assert_run_error(run, ["todoist_ops[0].created_on:"])

        run = self.example_run()
        run["todoist_ops"][0]["created_on"] = "28.10.2026"
        self.assert_run_error(run, ["todoist_ops[0].created_on:"])

    def test_about_over_200_characters_is_rejected(self):
        run = self.example_run()
        run["todoist_ops"][0]["about"] = "x" * 201
        self.assert_run_error(run, ["todoist_ops[0].about:"])

    def test_summary_and_topics_are_not_allowed_on_ops(self):
        run = self.example_run()
        run["todoist_ops"][0]["summary"] = "Normalisation"
        self.assert_run_error(run, ["todoist_ops[0]:", "'summary' was unexpected"])

    def test_sub_key_type_is_accepted(self):
        run = self.example_run()
        run["todoist_ops"][0]["key"] = "DS1-SUB-LAB01-2"
        refresh_descriptions(run)
        self.assert_valid_run(run)

    def test_past_items_are_validated(self):
        run = self.example_run()
        run["past"] = [{"source": "IDSE_L05.pdf p.4", "title": "Submit Lab 0", "type": "deliverable",
                        "due": "2026-10-20T23:59", "key": "IDSE-LAB-00"}]
        self.assert_valid_run(run)
        run["past"][0]["due"] = "20.10.2026"
        self.assert_run_error(run, ["past[0].due:"])
        run["past"][0] = {"source": "IDSE_L05.pdf p.4", "title": "Submit Lab 0", "type": "deliverable"}
        self.assert_run_error(run, ["past[0]:", "'due' is a required property"])

    def test_about_is_required_for_a_create_without_parent_key(self):
        run = self.example_run()
        del run["todoist_ops"][0]["about"]
        self.assert_run_error(run, ["todoist_ops[0]:", "'about' is a required property"])


if __name__ == "__main__":
    unittest.main()
