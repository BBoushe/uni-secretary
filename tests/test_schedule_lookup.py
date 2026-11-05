"""Tests for scripts/schedule_lookup.py: unit ids, next session with its filters, and
the deck match. The synthetic fixture covers the basic cases; small inline schedules
cover periods, exam periods, suspended lectures, optional events, time bases, ties
and session numbers."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "schedule_lookup.py")
FIXTURE = os.path.join(TESTS_DIR, "fixtures", "schedule-synthetic.json")


def course(id_, code="MOD9-01"):
    return {"id": id_, "code": code, "name": f"Course {id_}"}


def event(id_, date, component="session", course_id="ALPHA", course_code="MOD9-01", **extra):
    """An event with the fields the schema requires, all set to the exact, high-confidence case."""
    item = {
        "id": id_,
        "date": date,
        "weekday": "Mon",
        "start": "10:00",
        "end": "11:30",
        "course_id": course_id,
        "course_code": course_code,
        "component": component,
        "mode": "in_person",
        "time_basis": "exact",
        "confidence": "high",
        "context": "regular_week",
    }
    item.update(extra)
    return item


def period(id_, start, end, kind="break", **extra):
    item = {"id": id_, "kind": kind, "name": id_, "start": start, "end": end, "lectures": True}
    item.update(extra)
    return item


class ScheduleLookupTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-schedule-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def schedule_file(self, events, periods=None, courses=None):
        data = {
            "schema_version": "1.0",
            "courses": courses if courses is not None else [course("ALPHA"), course("BETA", "MOD9-02")],
            "time_slots_EF": [],
            "periods": periods or [],
            "events": events,
        }
        path = os.path.join(self.tmp, "schedule.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return path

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

    def next_of(self, events, ids="ALPHA", after="2026-10-01", periods=None, extra=(), courses=None):
        path = self.schedule_file(events, periods, courses)
        return self.ok("next", "--schedule", path, "--ids", ids, "--after", after, *extra)

    # --- ids -------------------------------------------------------------

    def test_ids_from_the_course_folder_code_on_the_fixture(self):
        self.assertEqual(self.ok("ids", "--schedule", FIXTURE, "--course-folder", "MOD9-01_Alpha"), "ids=ALPHA\n")
        self.assertEqual(self.ok("ids", "--schedule", FIXTURE, "--course-folder", "MOD9-02_Beta"), "ids=BETA\n")

    def test_ids_none_when_no_course_matches(self):
        self.assertEqual(self.ok("ids", "--schedule", FIXTURE, "--course-folder", "MOD9-07_X"), "none\n")

    def test_schedule_ids_override_the_rule(self):
        out = self.ok("ids", "--schedule", FIXTURE, "--course-folder", "MOD9-01_Alpha", "--schedule-ids", "BETA")
        self.assertEqual(out, "ids=BETA\n")

    def test_module_adds_ids_equal_to_or_ending_in_the_module_code(self):
        courses = [
            course("SATS", "MOD1-05"),
            course("SATS_UML", "MOD1-05"),
            course("SATS_CPC", "MOD1-05"),
            course("SATS_EP", "MOD1-05"),
            course("cpc", "MOD1-06"),
            course("ALPHA_CPC", "MOD9-01"),
            course("CPCX", "MOD9-01"),
        ]
        path = self.schedule_file([], courses=courses)
        out = self.ok("ids", "--schedule", path, "--course-folder", "MOD1-05_SaTS1", "--module-code", "CPC")
        self.assertEqual(out, "ids=SATS,SATS_UML,SATS_CPC,SATS_EP,cpc,ALPHA_CPC\n")

    def test_module_match_is_case_insensitive(self):
        courses = [course("SATS", "MOD1-05"), course("sats_cpc", "MOD1-06")]
        path = self.schedule_file([], courses=courses)
        out = self.ok("ids", "--schedule", path, "--course-folder", "MOD1-05_SaTS1", "--module-code", "cpc")
        self.assertEqual(out, "ids=SATS,sats_cpc\n")

    def test_bad_course_folder_is_a_usage_error(self):
        message = self.usage("ids", "--schedule", FIXTURE, "--course-folder", "SaTS1")
        self.assertIn("must start with a MOD code", message)

    # --- next: the fixture -------------------------------------------------

    def test_next_on_the_fixture_is_a_lecture_with_a_date_only_due(self):
        out = self.ok("next", "--schedule", FIXTURE, "--ids", "ALPHA", "--after", "2026-10-18")
        self.assertEqual(out, "event=E001 date=2026-10-19 due=2026-10-19 needs_check=true session_code=L06\n")

    def test_start_only_event_gets_its_time_and_needs_a_check(self):
        out = self.ok("next", "--schedule", FIXTURE, "--ids", "ALPHA", "--after", "2026-10-19")
        self.assertEqual(out, "event=E003 date=2026-10-21 due=2026-10-21T09:00 needs_check=true session_code=2026-10-21\n")

    def test_strictly_after_the_date(self):
        self.assertEqual(self.ok("next", "--schedule", FIXTURE, "--ids", "ALPHA", "--after", "2026-10-21"), "none\n")

    def test_day_before_on_the_fixture(self):
        out = self.ok("next", "--schedule", FIXTURE, "--ids", "ALPHA,BETA", "--after", "2026-10-18", "--day-before")
        self.assertEqual(out, "event=E001 date=2026-10-19 due=2026-10-18 needs_check=false session_code=L06\n")

    def test_optional_exercise_is_never_the_next_session(self):
        self.assertEqual(self.ok("next", "--schedule", FIXTURE, "--ids", "BETA", "--after", "2026-10-18"), "none\n")

    def test_empty_ids_is_none(self):
        self.assertEqual(self.ok("next", "--schedule", FIXTURE, "--ids", "", "--after", "2026-10-18"), "none\n")

    # --- next: due and needs_check ----------------------------------------

    def test_exact_time_with_high_confidence_needs_no_check(self):
        out = self.next_of([event("E010", "2026-11-03", start="14:00", time_basis="exact")])
        self.assertEqual(out, "event=E010 date=2026-11-03 due=2026-11-03T14:00 needs_check=false session_code=2026-11-03\n")

    def test_medium_confidence_needs_a_check(self):
        out = self.next_of([event("E010", "2026-11-03", start="14:00", confidence="medium")])
        self.assertIn("due=2026-11-03T14:00 needs_check=true", out)

    def test_weekly_grid_slots_give_the_date_only(self):
        out = self.next_of([event("E010", "2026-11-03", start="14:00", time_basis="weekly_grid_slots")])
        self.assertIn("due=2026-11-03 needs_check=true", out)

    def test_half_day_and_full_day_give_the_date_only(self):
        for basis in ("half_day_morning", "half_day_afternoon", "full_day_unspecified"):
            with self.subTest(time_basis=basis):
                out = self.next_of([event("E010", "2026-11-03", start=None, time_basis=basis)])
                self.assertIn("due=2026-11-03 needs_check=true", out)

    def test_day_before_ignores_confidence_and_time_basis(self):
        events = [event("E010", "2026-11-03", start="14:00", confidence="medium", time_basis="start_only")]
        out = self.next_of(events, extra=["--day-before"])
        self.assertEqual(out, "event=E010 date=2026-11-03 due=2026-11-02 needs_check=false session_code=2026-11-03\n")

    # --- next: components ------------------------------------------------

    def test_default_components_and_their_session_codes(self):
        events = [
            event("E001", "2026-11-03", component="exercise", session_no=3),
            event("E002", "2026-11-04", component="lab", session_no=12),
            event("E003", "2026-11-05", component="free_lab", session_no=13),
            event("E004", "2026-11-06", component="session", session_no=7),
        ]
        self.assertTrue(self.next_of(events, after="2026-11-02").startswith(
            "event=E001 date=2026-11-03 due=2026-11-03T10:00 needs_check=false session_code=EX03\n"))
        self.assertIn("session_code=LAB12", self.next_of(events[1:], after="2026-11-02"))
        self.assertEqual(self.next_of(events[2:], after="2026-11-02", extra=["--components", "session"]),
                         "event=E004 date=2026-11-06 due=2026-11-06T10:00 needs_check=false session_code=L07\n")

    def test_components_filter_is_respected(self):
        events = [event("E001", "2026-11-03", component="exercise")]
        self.assertEqual(self.next_of(events, extra=["--components", "lecture"]), "none\n")
        self.assertIn("event=E001", self.next_of(events, extra=["--components", "exercise,lecture"]))

    def test_day_before_defaults_to_session_and_lecture(self):
        events = [event("E001", "2026-11-03", component="exercise"), event("E002", "2026-11-05", component="lecture")]
        out = self.next_of(events, extra=["--day-before"])
        self.assertIn("event=E002 date=2026-11-05 due=2026-11-04", out)

    def test_unknown_component_is_a_usage_error(self):
        path = self.schedule_file([])
        self.assertIn("unknown component", self.usage("next", "--schedule", path, "--ids", "ALPHA",
                                                      "--after", "2026-10-01", "--components", "tutorial"))

    # --- next: optional, periods, exams ----------------------------------

    def test_optional_event_is_dropped(self):
        events = [event("E001", "2026-11-03", optional=True), event("E002", "2026-11-10")]
        self.assertIn("event=E002", self.next_of(events))

    def test_lectures_false_period_drops_its_dates(self):
        periods = [period("P-BREAK", "2026-11-02", "2026-11-06", lectures=False)]
        events = [event("E001", "2026-11-03"), event("E002", "2026-11-09")]
        self.assertIn("event=E002 date=2026-11-09", self.next_of(events, periods=periods))

    def test_lectures_false_period_keeps_excepted_dates(self):
        periods = [period("P-BREAK", "2026-11-02", "2026-11-06", lectures=False,
                          exceptions=[{"date": "2026-11-04", "what": "lecture held anyway"}])]
        events = [event("E001", "2026-11-03"), event("E002", "2026-11-04"), event("E003", "2026-11-09")]
        self.assertIn("event=E002 date=2026-11-04", self.next_of(events, periods=periods))

    def test_suspended_weekly_lectures_drop_regular_week_events_only(self):
        periods = [period("P-SUSP", "2026-11-16", "2026-11-20", regular_weekly_lectures_suspended=True)]
        events = [
            event("E001", "2026-11-17", context="regular_week"),
            event("E002", "2026-11-18", context="block_week_1"),
        ]
        self.assertIn("event=E002 date=2026-11-18", self.next_of(events, periods=periods))

    def test_exam_period_drops_its_events(self):
        periods = [period("P-EXAM", "2027-01-20", "2027-02-05", kind="exam_period")]
        events = [event("E001", "2027-01-25"), event("E002", "2027-02-08")]
        self.assertIn("event=E002 date=2027-02-08", self.next_of(events, periods=periods))

    # --- next: sorting, groups, dates ------------------------------------

    def test_sorted_by_date_then_start(self):
        events = [
            event("E002", "2026-11-03", start="12:00"),
            event("E001", "2026-11-03", start="08:00"),
            event("E003", "2026-11-02", start="16:00"),
        ]
        self.assertIn("event=E003", self.next_of(events, after="2026-11-01"))
        events = events[:2]
        self.assertIn("event=E001", self.next_of(events, after="2026-11-01"))

    def test_group_options_are_counted(self):
        groups = [
            {"group": "A", "start": "10:00", "end": "10:45", "room": "R-1"},
            {"group": "B", "start": "10:50", "end": "11:35", "room": "R-2"},
        ]
        out = self.next_of([event("E001", "2026-11-03", component="exercise", group_options=groups)],
                           after="2026-11-01")
        self.assertTrue(out.endswith(" groups=2\n"), out)

    def test_bad_after_date_is_a_usage_error(self):
        path = self.schedule_file([])
        self.assertIn("--after", self.usage("next", "--schedule", path, "--ids", "ALPHA", "--after", "2026-02-30"))
        self.assertIn("--after", self.usage("next", "--schedule", path, "--ids", "ALPHA", "--after", "tomorrow"))

    # --- match ------------------------------------------------------------

    def test_match_on_the_fixture_with_lecture_number(self):
        out = self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-20", "--lecture-no", "6")
        self.assertEqual(out, "event=E001 date=2026-10-19 session_no=6\nsession_code=L06\n")

    def test_match_without_session_no_gives_the_date_code(self):
        out = self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-22")
        self.assertEqual(out, "event=E003 date=2026-10-21 session_no=-\nsession_code=2026-10-21\n")

    def test_match_window_is_six_days_inclusive(self):
        self.assertIn("event=E003", self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-27"))
        self.assertEqual(self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-28"), "none\n")

    def test_match_none_outside_the_window(self):
        self.assertEqual(self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-30"), "none\n")

    def test_match_ignores_exercises_and_other_units(self):
        self.assertEqual(self.ok("match", "--schedule", FIXTURE, "--ids", "BETA", "--date", "2026-10-20"), "none\n")
        self.assertEqual(self.ok("match", "--schedule", FIXTURE, "--ids", "ALPHA", "--date", "2026-10-18"),
                         "event=E001 date=2026-10-19 session_no=6\nsession_code=L06\n")

    def test_tie_goes_to_the_later_date(self):
        events = [event("E001", "2026-11-10", component="lecture"), event("E002", "2026-11-14", component="lecture")]
        out = self.ok("match", "--schedule", self.schedule_file(events), "--ids", "ALPHA", "--date", "2026-11-12")
        self.assertTrue(out.startswith("event=E002 date=2026-11-14"), out)

    def test_lecture_number_wins_over_a_nearer_event(self):
        events = [
            event("E001", "2026-11-10", component="lecture", session_no=3),
            event("E002", "2026-11-14", component="lecture", session_no=4),
        ]
        out = self.ok("match", "--schedule", self.schedule_file(events), "--ids", "ALPHA",
                      "--date", "2026-11-11", "--lecture-no", "4")
        self.assertEqual(out, "event=E002 date=2026-11-14 session_no=4\nsession_code=L04\n")

    def test_lecture_number_is_taken_even_outside_the_window(self):
        events = [event("E001", "2026-10-01", component="lecture", session_no=5)]
        out = self.ok("match", "--schedule", self.schedule_file(events), "--ids", "ALPHA",
                      "--date", "2026-11-11", "--lecture-no", "5")
        self.assertTrue(out.startswith("event=E001"), out)

    def test_lecture_number_not_found_falls_back_to_the_nearest(self):
        events = [event("E001", "2026-11-10", component="lecture", session_no=3)]
        out = self.ok("match", "--schedule", self.schedule_file(events), "--ids", "ALPHA",
                      "--date", "2026-11-11", "--lecture-no", "9")
        self.assertTrue(out.startswith("event=E001 date=2026-11-10 session_no=3"), out)

    def test_nearer_event_wins_when_no_session_numbers(self):
        events = [event("E001", "2026-11-10", component="lecture"), event("E002", "2026-11-13", component="session")]
        out = self.ok("match", "--schedule", self.schedule_file(events), "--ids", "ALPHA", "--date", "2026-11-12")
        self.assertTrue(out.startswith("event=E002"), out)

    # --- catchup ------------------------------------------------------------

    def catchup_of(self, events=(), periods=(), ids="ALPHA", today="2026-11-03"):
        path = self.schedule_file(list(events), list(periods))
        return self.ok("catchup", "--schedule", path, "--ids", ids, "--today", today).strip()

    def test_catchup_default_is_today_plus_14(self):
        self.assertEqual(self.catchup_of(), "due=2026-11-17 reason=default")

    def test_catchup_moves_to_the_day_before_an_exam_inside_the_window(self):
        exam = event("EX1", "2026-11-10", component="exam")
        self.assertEqual(self.catchup_of([exam]), "due=2026-11-09 reason=exam:EX1")

    def test_catchup_counts_exam_day_too(self):
        exam = event("EX1", "2026-11-12", component="exam_day")
        self.assertEqual(self.catchup_of([exam]), "due=2026-11-11 reason=exam:EX1")

    def test_catchup_ignores_an_exam_of_another_unit(self):
        exam = event("EX1", "2026-11-10", component="exam", course_id="BETA", course_code="MOD9-02")
        self.assertEqual(self.catchup_of([exam]), "due=2026-11-17 reason=default")

    def test_catchup_window_is_inclusive_at_today_plus_14_and_exclusive_at_today(self):
        on_horizon = event("EX1", "2026-11-17", component="exam")
        self.assertEqual(self.catchup_of([on_horizon]), "due=2026-11-16 reason=exam:EX1")
        today_exam = event("EX2", "2026-11-03", component="exam")
        self.assertEqual(self.catchup_of([today_exam]), "due=2026-11-17 reason=default")
        beyond = event("EX3", "2026-11-18", component="exam")
        self.assertEqual(self.catchup_of([beyond]), "due=2026-11-17 reason=default")

    def test_catchup_exam_period_starting_inside_the_window(self):
        periods = [period("P-EXAM", "2026-11-12", "2027-01-20", kind="exam_period")]
        self.assertEqual(self.catchup_of(periods=periods), "due=2026-11-11 reason=exam_period:P-EXAM")

    def test_catchup_earliest_start_wins_between_an_event_and_a_period(self):
        exam = event("EX1", "2026-11-12", component="exam")
        periods = [period("P-EXAM", "2026-11-08", "2027-01-20", kind="exam_period")]
        self.assertEqual(self.catchup_of([exam], periods), "due=2026-11-07 reason=exam_period:P-EXAM")

    def test_catchup_with_no_ids_still_uses_exam_periods(self):
        periods = [period("P-EXAM", "2026-11-10", "2027-01-20", kind="exam_period")]
        self.assertEqual(self.catchup_of(periods=periods, ids=""), "due=2026-11-09 reason=exam_period:P-EXAM")

    def test_catchup_bad_today_is_a_usage_error(self):
        path = self.schedule_file([])
        self.assertIn("--today", self.usage("catchup", "--schedule", path, "--ids", "ALPHA", "--today", "2026-02-30"))

    # --- review-due --------------------------------------------------------

    def review_due_of(self, events=(), periods=(), ids="ALPHA", after="2026-10-19", today="2026-10-20"):
        path = self.schedule_file(list(events), list(periods))
        return self.ok("review-due", "--schedule", path, "--ids", ids, "--after", after,
                       "--today", today).strip()

    def test_review_due_is_the_day_before_the_next_lecture_when_it_is_not_past(self):
        lecture = event("L1", "2026-10-26", component="lecture")
        self.assertEqual(self.review_due_of([lecture]), "due=2026-10-25 reason=next-lecture event=L1")

    def test_review_due_is_included_on_today(self):
        lecture = event("L1", "2026-10-21", component="lecture")
        self.assertEqual(self.review_due_of([lecture], today="2026-10-20"),
                         "due=2026-10-20 reason=next-lecture event=L1")

    def test_review_due_before_today_falls_back_to_catchup(self):
        lecture = event("L1", "2026-10-21", component="lecture")
        self.assertEqual(self.review_due_of([lecture], today="2026-10-21"), "due=2026-11-04 reason=catchup")

    def test_review_due_with_no_next_lecture_is_catchup(self):
        self.assertEqual(self.review_due_of(), "due=2026-11-03 reason=catchup")

    def test_review_due_catchup_uses_an_exam_in_the_window(self):
        exam = event("EX1", "2026-10-30", component="exam")
        self.assertEqual(self.review_due_of([exam]), "due=2026-10-29 reason=exam:EX1")

    def test_review_due_catchup_uses_an_exam_period_in_the_window(self):
        periods = [period("P-EXAM", "2026-10-28", "2027-01-20", kind="exam_period")]
        self.assertEqual(self.review_due_of(periods=periods), "due=2026-10-27 reason=exam_period:P-EXAM")

    def test_review_due_uses_the_earliest_lecture_after_the_deck(self):
        later = event("L2", "2026-11-02", component="lecture")
        sooner = event("L1", "2026-10-26", component="session")
        self.assertEqual(self.review_due_of([later, sooner]), "due=2026-10-25 reason=next-lecture event=L1")

    def test_review_due_skips_an_exercise_and_a_lecture_in_a_suspended_week(self):
        exercise = event("X1", "2026-10-22", component="exercise")
        suspended = [period("P-SUSP", "2026-10-23", "2026-10-28", regular_weekly_lectures_suspended=True)]
        lecture = event("L1", "2026-10-26", component="lecture")
        self.assertEqual(self.review_due_of([exercise, lecture], suspended), "due=2026-11-03 reason=catchup")
        after_suspension = event("L2", "2026-10-30", component="lecture")
        self.assertEqual(self.review_due_of([exercise, lecture, after_suspension], suspended),
                         "due=2026-10-29 reason=next-lecture event=L2")

    def test_review_due_bad_arguments_are_usage_errors(self):
        path = self.schedule_file([])
        self.assertIn("--after", self.usage("review-due", "--schedule", path, "--ids", "ALPHA",
                                            "--after", "2026-02-30", "--today", "2026-10-20"))

    # --- schedule errors ---------------------------------------------------

    def test_unreadable_schedule_is_a_usage_error(self):
        self.assertIn("cannot read schedule", self.usage("ids", "--schedule", os.path.join(self.tmp, "no.json"),
                                                         "--course-folder", "MOD9-01_A"))

    def test_schedule_that_is_not_json_is_a_usage_error(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{")
        self.assertIn("not valid JSON", self.usage("ids", "--schedule", path, "--course-folder", "MOD9-01_A"))

    def test_events_that_are_not_a_list_is_a_usage_error(self):
        path = os.path.join(self.tmp, "shape.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"courses": [], "periods": [], "events": "none"}, handle)
        self.assertIn("'events' must be a list", self.usage("ids", "--schedule", path, "--course-folder", "MOD9-01_A"))

    def test_event_with_a_bad_date_is_a_usage_error(self):
        path = self.schedule_file([event("E001", "2026-13-01")])
        self.assertIn("events[0].date", self.usage("match", "--schedule", path, "--ids", "ALPHA", "--date", "2026-11-01"))

    def test_missing_subcommand_is_a_usage_error(self):
        self.assertEqual(self.run_script().returncode, 2)


if __name__ == "__main__":
    unittest.main()
