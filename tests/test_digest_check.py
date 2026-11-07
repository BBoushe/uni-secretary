"""Tests for scripts/digest_check.py. The scan.json fixtures are written by hand here,
so these tests do not depend on scripts/scan.py. Each check runs the script as a
subprocess and reads its stdout, exit code and digest.json."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "digest_check.py")
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
from scan import normalise  # noqa: E402


def make_scan(**overrides):
    """A four-page lecture deck. Page 3 is a vision page that is read. Page 2 has an
    ambiguous date (not a usable hit, so no hit line is needed for it)."""
    scan = {
        "version": 1,
        "source": "IDSE_L05.pdf",
        "source_path": "/abs/in/IDSE_L05.pdf",
        "converted_path": "/abs/tmp/IDSE_L05/IDSE_L05.pdf.txt",
        "kind": "document",
        "format": "pdf",
        "pages_total": 4,
        "text_pages": [1, 2, 4],
        "vision_pages": [3],
        "vision_read": [3],
        "vision_skipped": [],
        "effort": "hours",
        "low_text_pages": [],
        "is_slide_deck": True,
        "is_lecture_deck": True,
        "lecture_no": 5,
        "title": "IDSE Lecture 5: Normalisation",
        "boilerplate": [],
        "pages": [
            {"page": 1, "chars": 80, "vision": False,
             "text": "IDSE Lecture 5: Normalisation\nFunctional dependencies determine keys.\nLecturer: Dr. Jane Doe"},
            {"page": 2, "chars": 90, "vision": False,
             "text": "Normal forms: 1NF, 2NF, 3NF and BCNF.\nExam on 14 Nov, room tbd."},
            {"page": 3, "chars": 0, "vision": True, "text": ""},
            {"page": 4, "chars": 150, "vision": False,
             "text": "Submit your solution by 14.11.2026 23:59 via ILIAS.\nSolve tasks 1-3 on p.4-5.\nLab 4 session: 16.11.2026."},
        ],
        "hits": [
            {"id": "p2-h1", "page": 2, "line": "Exam on 14 Nov, room tbd.", "needs_line": False,
             "dates": [{"text": "14 Nov", "date": None, "time": None,
                        "year_inferred": False, "ambiguous": True}],
             "triggers": [{"group": "exam", "text": "Exam"}], "headings": []},
            {"id": "p4-h1", "page": 4, "line": "Submit your solution by 14.11.2026 23:59 via ILIAS.",
             "needs_line": True,
             "dates": [{"text": "14.11.2026", "date": "2026-11-14", "time": "23:59",
                        "year_inferred": False, "ambiguous": False}],
             "triggers": [{"group": "deliverable", "text": "Submit"}], "headings": []},
            {"id": "p4-h2", "page": 4, "line": "Lab 4 session: 16.11.2026.", "needs_line": True,
             "dates": [{"text": "16.11.2026", "date": "2026-11-16", "time": None,
                        "year_inferred": False, "ambiguous": False}],
             "triggers": [], "headings": [{"word": "Lab", "number": "4"}]},
        ],
        "urls": [{"page": 4, "url": "https://example.org/normal-forms"}],
    }
    scan.update(overrides)
    return scan


BASE_DIGEST = [
    "# digest for IDSE_L05.pdf",
    "summary: Normalisation of relational schemas: functional dependencies and normal forms.",
    "topics: functional dependencies; normal forms; BCNF",
    "page 3 | figure: ER diagram of the library schema, no obligations",
    "hit p2-h1 -> ignore: exam date not fixed yet",
    "hit p4-h1 -> C1",
    "hit p4-h2 -> C2",
    "{c1}",
    "{c2}",
]
C1 = ('C1 | deliverable | p.4 | due p4-h1 | "Submit your solution by 14.11.2026 23:59 via ILIAS." '
      "| title: Submit Lab 1: solutions | about: Upload the solved tasks 1–3 as one PDF | work: individual")
C2 = ('C2 | lab-prep | p.4 | due p4-h2 | "Lab 4 session: 16.11.2026." '
      "| title: Prepare Lab 4: PostgreSQL | about: Install PostgreSQL 16 before the lab | work: unknown")


def base_lines():
    return [line.replace("{c1}", C1).replace("{c2}", C2) for line in BASE_DIGEST]


def set_page_text(scan, page, text):
    for item in scan["pages"]:
        if item["page"] == page:
            item["text"] = text
            return
    raise KeyError(page)


class DigestCheckTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-digest-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out = os.path.join(self.tmp, "digest.json")

    def run_check(self, scan, lines, mode="normal", scan_text=None, extra=()):
        scan_path = os.path.join(self.tmp, "scan.json")
        with open(scan_path, "w", encoding="utf-8") as handle:
            if scan_text is not None:
                handle.write(scan_text)
            else:
                json.dump(scan, handle, ensure_ascii=False)
        digest_path = os.path.join(self.tmp, "digest.txt")
        with open(digest_path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return subprocess.run(
            [sys.executable, SCRIPT, scan_path, digest_path, "--out", self.out, "--mode", mode, *extra],
            capture_output=True, text=True,
        )

    def assert_error(self, lines, fragment, scan=None, mode="normal"):
        """The check fails and one of the error lines contains fragment. Nothing is written."""
        result = self.run_check(scan or make_scan(), lines, mode)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(
            any(fragment in line for line in result.stdout.splitlines()),
            f"{fragment!r} not in:\n{result.stdout}",
        )
        for line in result.stdout.splitlines():
            self.assertTrue(line.startswith(("error: ", "warning: ")), line)
        self.assertFalse(os.path.exists(self.out))
        return result.stdout

    def read_digest(self):
        with open(self.out, encoding="utf-8") as handle:
            return json.load(handle)

    def replace_line(self, lines, prefix, new):
        found = [index for index, line in enumerate(lines) if line.startswith(prefix)]
        self.assertEqual(len(found), 1, f"{prefix!r} must match one line")
        lines[found[0]] = new
        return lines

    def with_c1(self, new_line):
        lines = base_lines()
        self.replace_line(lines, "C1 |", new_line)
        return lines

    # --- valid digests -------------------------------------------------

    def test_valid_digest_writes_digest_json(self):
        result = self.run_check(make_scan(), base_lines())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "ok pages_read=4/4 candidates=2\n")

        digest = self.read_digest()
        self.assertEqual(digest["version"], 1)
        self.assertEqual(digest["source"], "IDSE_L05.pdf")
        self.assertEqual(digest["kind"], "document")
        self.assertEqual(digest["format"], "pdf")
        self.assertEqual((digest["pages_total"], digest["pages_read"], digest["pages_skipped"]), (4, 4, 0))
        self.assertNotIn("skipped_reason", digest)
        self.assertEqual(digest["vision_read"], [3])
        self.assertEqual(digest["effort"], "hours")
        self.assertEqual(digest["topics"], ["functional dependencies", "normal forms", "BCNF"])
        self.assertTrue(digest["is_lecture_deck"])
        self.assertEqual(digest["lecture_no"], 5)
        self.assertEqual(digest["title"], "IDSE Lecture 5: Normalisation")
        self.assertEqual(digest["urls"], [{"page": 4, "url": "https://example.org/normal-forms"}])
        self.assertEqual(digest["vision_notes"], [{"page": 3, "text": "figure: ER diagram of the library schema, no obligations"}])
        self.assertEqual(digest["ignored"], [{"hit": "p2-h1", "reason": "exam date not fixed yet"}])
        self.assertEqual(digest["facts"], [])

    def test_candidates_get_iso_due_title_about_work_and_effort(self):
        self.run_check(make_scan(), base_lines())
        first, second = self.read_digest()["candidates"]
        self.assertEqual(first["id"], "C1")
        self.assertEqual(first["type"], "deliverable")
        self.assertEqual(first["pages"], [4, 4])
        self.assertEqual(first["source"], "IDSE_L05.pdf p.4")
        self.assertEqual(first["due"], {"date": "2026-11-14", "time": "23:59", "year_inferred": False, "seen": False})
        self.assertEqual(first["hits"], ["p4-h1"])
        self.assertEqual(first["quote"], "Submit your solution by 14.11.2026 23:59 via ILIAS.")
        self.assertEqual(first["title"], "Submit Lab 1: solutions")
        self.assertEqual(first["about"], "Upload the solved tasks 1–3 as one PDF")
        self.assertEqual(first["work"], "individual")
        self.assertIsNone(first["effort"], "a Submit ticket gets no effort")
        self.assertNotIn("action", first)
        self.assertEqual(second["due"], {"date": "2026-11-16", "time": None, "year_inferred": False, "seen": False})
        self.assertIsNone(second["effort"], "effort is only for Do tickets")

    def test_effort_is_set_only_on_a_do_deliverable(self):
        lines = self.with_c1(C1.replace("title: Submit Lab 1: solutions", "title: Do Lab 1: solutions"))
        self.assertEqual(self.run_check(make_scan(), lines).returncode, 0)
        # C1 cites p.4 alone, which has no task lines: its own effort, not the document's "hours".
        self.assertEqual(self.read_digest()["candidates"][0]["effort"], "<1h")
        self.assertIsNone(self.read_digest()["candidates"][1]["effort"], "lab-prep gets no effort")

    def long_scan(self, effort="hours"):
        """A 14-page document; page 3 is the vision page. Page 1 holds the quote used by the Do tests."""
        scan = make_scan(pages_total=14, effort=effort, text_pages=[1, 2, 4] + list(range(5, 15)))
        scan["pages"] += [{"page": number, "chars": 60, "vision": False, "text": f"Filler text on page {number}"}
                          for number in range(5, 15)]
        return scan

    def test_do_effort_uses_cited_pages(self):
        scan = self.long_scan(effort="days")
        set_page_text(scan, 2, "Normal forms: 1NF, 2NF, 3NF and BCNF.\nTask 1 solve a\nTask 2 solve bb")
        scan["pages"][-1]["text"] = "Project report overview"  # long work in the document, not on p.2
        lines = base_lines() + ['C3 | deliverable | p.2 | due none | "Normal forms: 1NF, 2NF, 3NF and BCNF." '
                                "| title: Do Homework 3: normal forms | about: Decompose the schemas | work: individual"]
        self.assertEqual(self.run_check(scan, lines).returncode, 0)
        digest = self.read_digest()
        self.assertEqual(digest["effort"], "days")
        self.assertEqual(digest["candidates"][2]["effort"], "<1h")

    def test_do_effort_skips_boilerplate_task_lines(self):
        scan = self.long_scan(effort="hours")
        scan["boilerplate"] = ["Aufgabe # - Docker"]
        set_page_text(scan, 2, "Aufgabe 3 - Docker\nNormal forms: 1NF, 2NF, 3NF and BCNF.\nTask 1 solve a\nTask 2 solve bb\nTask 3 solve ccc")
        lines = base_lines() + ['C3 | deliverable | p.2 | due none | "Normal forms: 1NF, 2NF, 3NF and BCNF." '
                                "| title: Do Homework 3: normal forms | about: Decompose the schemas | work: individual"]
        self.assertEqual(self.run_check(scan, lines).returncode, 0)
        self.assertEqual(self.read_digest()["candidates"][2]["effort"], "<1h")

    def test_do_effort_over_long_range_is_days(self):
        scan = self.long_scan()
        scan["pages"][0]["text"] += "\n" + "\n".join(f"Task {n} solve {'x' * (n + 1)}" for n in range(30))
        lines = base_lines() + ['C3 | deliverable | p.1-14 | due none | "Functional dependencies determine keys." '
                                "| title: Do Homework 3: normalisation | about: Work through the tasks | work: individual"]
        self.assertEqual(self.run_check(scan, lines).returncode, 0)
        self.assertEqual(self.read_digest()["candidates"][2]["effort"], "days")

    def test_no_document_effort_gives_no_candidate_effort(self):
        lines = self.with_c1(C1.replace("title: Submit Lab 1: solutions", "title: Do Lab 1: solutions"))
        self.assertEqual(self.run_check(make_scan(effort=None), lines).returncode, 0)
        self.assertIsNone(self.read_digest()["candidates"][0]["effort"])

    def test_a_do_title_on_a_non_deliverable_gets_no_effort(self):
        lines = base_lines() + ['C3 | review | p.4 | due none | "Lab 4 session: 16.11.2026." '
                                "| title: Do Lab 4 revision | about: Revise the lab | work: unknown"]
        self.assertEqual(self.run_check(make_scan(), lines).returncode, 0)
        self.assertIsNone(self.read_digest()["candidates"][2]["effort"])

    def test_due_with_second_date_index(self):
        scan = make_scan()
        scan["hits"][2]["dates"].append({"text": "18.11.2026", "date": "2026-11-18", "time": None,
                                         "year_inferred": False, "ambiguous": False})
        lines = base_lines()
        self.replace_line(lines, "C2 |", C2.replace("due p4-h2", "due p4-h2.2"))
        result = self.run_check(scan, lines)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.read_digest()["candidates"][1]["due"]["date"], "2026-11-18")

    def test_due_relative_and_due_none(self):
        lines = base_lines()
        lines.append('C3 | review | p.2 | due relative: before the lab session | "Normal forms: 1NF, 2NF, 3NF and BCNF." '
                     "| title: Revise normal forms | about: Go over 1NF to BCNF | work: unknown")
        lines.append('C4 | resource | p.1 | due none | "Functional dependencies determine keys." '
                     "| title: Read the key slides | about: Background on keys | work: unknown")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        candidates = {c["id"]: c for c in self.read_digest()["candidates"]}
        self.assertEqual(candidates["C3"]["due"], {"relative": "before the lab session"})
        self.assertIsNone(candidates["C4"]["due"])
        self.assertEqual(candidates["C4"]["hits"], [])

    def test_blank_vision_page_is_skipped_and_counted(self):
        lines = base_lines()
        self.replace_line(lines, "page 3 |", "page 3 | blank")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "ok pages_read=3/4 candidates=2\n")
        digest = self.read_digest()
        self.assertEqual((digest["pages_read"], digest["pages_skipped"]), (3, 1))
        self.assertEqual(digest["skipped_reason"], "p.3 blank")
        self.assertEqual(digest["vision_notes"], [])

    def test_unselected_image_pages_are_skipped_with_a_reason(self):
        scan = make_scan(pages_total=5, vision_pages=[3, 5], vision_read=[3], vision_skipped=[5])
        scan["pages"].append({"page": 5, "chars": 0, "vision": True, "text": ""})
        result = self.run_check(scan, base_lines())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "ok pages_read=4/5 candidates=2\n")
        digest = self.read_digest()
        self.assertEqual((digest["pages_read"], digest["pages_skipped"]), (4, 1))
        self.assertEqual(digest["skipped_reason"], "images not sampled: 1 of 2")
        self.assertEqual(digest["vision_read"], [3])

    def test_blank_pages_and_unselected_images_share_the_reason(self):
        scan = make_scan(pages_total=5, vision_pages=[3, 5], vision_read=[3], vision_skipped=[5])
        scan["pages"].append({"page": 5, "chars": 0, "vision": True, "text": ""})
        lines = base_lines()
        self.replace_line(lines, "page 3 |", "page 3 | blank")
        self.run_check(scan, lines)
        digest = self.read_digest()
        self.assertEqual((digest["pages_read"], digest["pages_skipped"]), (3, 2))
        self.assertEqual(digest["skipped_reason"], "p.3 blank; images not sampled: 1 of 2")

    def test_page_line_for_an_unselected_vision_page_is_a_warning(self):
        scan = make_scan(pages_total=5, vision_pages=[3, 5], vision_read=[3], vision_skipped=[5])
        scan["pages"].append({"page": 5, "chars": 0, "vision": True, "text": ""})
        lines = base_lines() + ["page 5 | a figure nobody asked for"]
        result = self.run_check(scan, lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: 10: page 5 was not selected for reading; its page line is ignored", result.stdout)

    def test_a_read_vision_page_still_needs_its_page_line(self):
        lines = [line for line in base_lines() if not line.startswith("page 3")]
        self.assert_error(lines, "vision page 3 has no page line")

    def test_hit_without_a_line_is_fine_when_it_needs_none(self):
        lines = [line for line in base_lines() if not line.startswith("hit p2-h1")]
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["ignored"], [])

    def test_optional_hit_lines_are_allowed(self):
        lines = base_lines() + ["hit p2-h1 -> ignore: nothing relevant here"]
        self.assert_error(lines, "hit p2-h1 given twice")

    def test_summary_of_60_words_is_allowed(self):
        lines = base_lines()
        self.replace_line(lines, "summary:", "summary: " + " ".join(["word"] * 60))
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("warning", result.stdout)

    def test_title_of_60_characters_is_allowed(self):
        title = "Do " + "a" * 57
        self.assertEqual(len(title), 60)
        result = self.run_check(make_scan(), self.with_c1(C1.replace("Submit Lab 1: solutions", title)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["candidates"][0]["title"], title)

    def test_about_of_160_characters_is_allowed(self):
        about = "x" * 160
        result = self.run_check(make_scan(), self.with_c1(C1.replace("Upload the solved tasks 1–3 as one PDF", about)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["candidates"][0]["about"], about)

    def test_quote_matches_despite_extra_whitespace_and_layout_spaces(self):
        scan = make_scan()
        set_page_text(scan, 4, "Submit   your solution by 14.11.2026\n   23:59 via    ILIAS.\nLab 4 session: 16.11.2026.")
        self.assertEqual(self.run_check(scan, base_lines()).returncode, 0)

    def test_quote_matches_across_soft_hyphenation(self):
        scan = make_scan()
        set_page_text(scan, 4, "Submit your solu-\ntion by 14.11.2026 23:59 via ILIAS.\nLab 4 session: 16.11.2026.")
        self.assertEqual(self.run_check(scan, base_lines()).returncode, 0)

    def test_quote_matches_with_all_whitespace_removed(self):
        scan = make_scan()
        set_page_text(scan, 4, "Submit your sol ution by 14.11.2026 23:59 via ILIAS.\nLab 4 session: 16.11.2026.")
        self.assertEqual(self.run_check(scan, base_lines()).returncode, 0)

    def test_quote_matches_curly_quotes_and_dashes(self):
        scan = make_scan()
        set_page_text(scan, 4, "The rule is “functional dependency” – see slides.\nLab 4 session: 16.11.2026.\nSubmit your solution by 14.11.2026 23:59 via ILIAS.")
        lines = base_lines()
        lines.append('C3 | resource | p.4 | due none | "The rule is "functional dependency" - see slides." '
                     "| title: Read the rule | about: Background on dependencies | work: unknown")
        result = self.run_check(scan, lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_quote_on_vision_page_is_not_checked(self):
        lines = base_lines()
        lines.append('C3 | admin | p.3 | due none | "This sentence is nowhere in the figure." '
                     "| title: Register for the exam | about: Look at the figure on p.3 | work: individual")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["candidates"][2]["pages"], [3, 3])

    def test_quote_may_contain_pipes_and_double_quotes(self):
        scan = make_scan()
        set_page_text(scan, 4, 'Submit "your" solution | by 14.11.2026 23:59 via ILIAS.\nLab 4 session: 16.11.2026.')
        lines = self.with_c1(
            'C1 | deliverable | p.4 | due p4-h1 | "Submit "your" solution | by 14.11.2026 23:59 via ILIAS." '
            "| title: Submit Lab 1: solutions | about: Upload the solved tasks 1–3 as one PDF | work: individual")
        result = self.run_check(scan, lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        first = self.read_digest()["candidates"][0]
        self.assertEqual(first["quote"], 'Submit "your" solution | by 14.11.2026 23:59 via ILIAS.')
        self.assertEqual((first["title"], first["work"]), ("Submit Lab 1: solutions", "individual"))

    def test_fact_value_may_contain_a_pipe(self):
        lines = base_lines() + ['fact assessment | written exam | lab portfolio | p.1 | "Lecturer: Dr. Jane Doe"']
        result = self.run_check(make_scan(), lines, mode="intro")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["facts"][0]["value"], "written exam | lab portfolio")

    # --- facts -----------------------------------------------------------

    def test_fact_line_in_normal_mode_is_rejected(self):
        lines = base_lines() + ['fact professor | Dr. Jane Doe | p.1 | "Lecturer: Dr. Jane Doe"']
        self.assert_error(lines, "fact lines are only allowed in intro mode")

    def test_valid_fact_in_intro_mode(self):
        lines = base_lines() + ['fact professor | Dr. Jane Doe | p.1 | "Lecturer: Dr. Jane Doe"']
        result = self.run_check(make_scan(), lines, mode="intro")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["facts"], [{
            "field": "professor",
            "value": "Dr. Jane Doe",
            "pages": [1, 1],
            "quote": "Lecturer: Dr. Jane Doe",
        }])

    def test_unknown_fact_field_in_intro_mode(self):
        lines = base_lines() + ['fact tutor | Max Mustermann | p.1 | "Lecturer: Dr. Jane Doe"']
        self.assert_error(lines, "unknown fact field 'tutor'", mode="intro")

    def test_fact_quote_is_checked(self):
        lines = base_lines() + ['fact professor | Dr. Jane Doe | p.1 | "Lecturer: Dr. John Roe"']
        self.assert_error(lines, "quote not found on p.1", mode="intro")

    def test_group_work_and_submission_are_fact_fields(self):
        lines = base_lines() + [
            'fact group_work | split: everyone does the lab, the group uploads one PDF | p.1 | "Lecturer: Dr. Jane Doe"',
            'fact submission | one PDF per group on ILIAS | p.1 | "Lecturer: Dr. Jane Doe"',
        ]
        result = self.run_check(make_scan(), lines, mode="intro")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([fact["field"] for fact in self.read_digest()["facts"]], ["group_work", "submission"])

    def test_exam_late_and_team_are_fact_fields(self):
        quote = '"Lecturer: Dr. Jane Doe"'
        lines = base_lines() + [
            f"fact exam_format | written, 90 min, one A4 sheet | p.1 | {quote}",
            f"fact exam_registration | campus portal by 2026-12-15 | p.1 | {quote}",
            f"fact late_policy | no late submissions | p.1 | {quote}",
            f"fact team | Anna, Ben, Chris | p.1 | {quote}",
        ]
        result = self.run_check(make_scan(), lines, mode="intro")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([fact["field"] for fact in self.read_digest()["facts"]],
                         ["exam_format", "exam_registration", "late_policy", "team"])

    # --- tolerant forms ------------------------------------------------

    def test_tolerant_arrows_and_ignore_without_a_space(self):
        lines = base_lines()
        self.replace_line(lines, "hit p4-h1 ->", "hit p4-h1 → C1")
        self.replace_line(lines, "hit p4-h2 ->", "hit p4-h2 –> C2")
        self.replace_line(lines, "hit p2-h1 ->", "HIT P2-H1 -> IGNORE:exam date not fixed yet")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["ignored"], [{"hit": "p2-h1", "reason": "exam date not fixed yet"}])
        self.assertEqual(self.read_digest()["candidates"][0]["hits"], ["p4-h1"])

    def test_whitespace_around_the_pipes_and_uppercase_type_and_work(self):
        lines = self.with_c1(
            '  C1|DELIVERABLE|p.4|due p4-h1|"Submit your solution by 14.11.2026 23:59 via ILIAS."'
            "|title:do Lab 1 tasks|about:Solve tasks 1–3|work:GROUP")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        first = self.read_digest()["candidates"][0]
        self.assertEqual((first["type"], first["pages"], first["work"]), ("deliverable", [4, 4], "group"))
        self.assertEqual(first["title"], "Do Lab 1 tasks")

    def test_dashes_in_page_ranges(self):
        for dash in ("–", "—", " - "):
            with self.subTest(dash=dash):
                lines = self.with_c1(C1.replace("| p.4 |", f"| p.3{dash}4 |"))
                result = self.run_check(make_scan(), lines)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.read_digest()["candidates"][0]["pages"], [3, 4])
                self.assertEqual(self.read_digest()["candidates"][0]["source"], "IDSE_L05.pdf p.3-4")

    def test_curly_quotes_around_the_quote_are_stripped(self):
        lines = self.with_c1(C1.replace('"Submit your solution by 14.11.2026 23:59 via ILIAS."',
                                        "“Submit your solution by 14.11.2026 23:59 via ILIAS.”"))
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["candidates"][0]["quote"], "Submit your solution by 14.11.2026 23:59 via ILIAS.")

    # --- candidate field errors -------------------------------------------

    def test_candidate_page_field_names_the_bad_field(self):
        stdout = self.assert_error(self.with_c1(C1.replace("| p.4 |", "| p4 |")),
                                   'C1: page field "p4" must look like p.4 or p.4-5')
        self.assertIn('error: 8: C1: page field "p4" must look like p.4 or p.4-5', stdout.splitlines())

    def test_candidate_due_field_must_start_with_due(self):
        self.assert_error(self.with_c1(C1.replace("| due p4-h1 |", "| p4-h1 |")),
                          'C1: due field "p4-h1" must start with "due"')

    def test_candidate_quote_must_be_in_quotes(self):
        self.assert_error(self.with_c1(C1.replace('"Submit your solution by 14.11.2026 23:59 via ILIAS."',
                                                  "Submit your solution by 14.11.2026 23:59 via ILIAS.")),
                          "C1: quote field must be in double quotes")

    def test_candidate_needs_title_about_and_work_after_the_quote(self):
        self.assert_error(self.with_c1(C1.split(" | title:")[0]),
                          "C1: title field must follow the quote as | title: <title>")

    def test_candidate_about_is_required(self):
        self.assert_error(self.with_c1(C1.replace("| about: Upload the solved tasks 1–3 as one PDF ", "")),
                          "C1: title, about and work must follow")

    def test_candidate_with_too_few_fields(self):
        self.assert_error(self.with_c1("C1 | deliverable | p.4"), "C1: has 3 of 8 fields")

    def test_old_action_form_names_the_new_form(self):
        self.assert_error(self.with_c1('C1 | deliverable | p.4 | due p4-h1 | "Submit your solution by 14.11.2026 23:59 via ILIAS." | action: Solve tasks'),
                          "C1: action: is replaced by title:, about: and work:")

    def test_title_must_start_with_a_verb(self):
        self.assert_error(self.with_c1(C1.replace("title: Submit Lab 1: solutions", "title: Lab 1 solutions")),
                          'C1: title must start with one of Do, Submit, Attend, Prepare, Revise, Register, Take, Read')

    def test_title_verb_needs_a_space_after_it(self):
        self.assert_error(self.with_c1(C1.replace("title: Submit Lab 1: solutions", "title: Submit")),
                          "C1: title must start with one of")

    def test_work_must_be_an_enum_value(self):
        self.assert_error(self.with_c1(C1.replace("work: individual", "work: team")),
                          'C1: work field "team" must be group, individual, split or unknown')

    def test_long_title_is_a_warning_and_is_cut(self):
        title = "Do " + "b" * 80
        result = self.run_check(make_scan(), self.with_c1(C1.replace("Submit Lab 1: solutions", title)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: 8: C1: title is 83 characters; kept the first 60 and added …", result.stdout)
        self.assertEqual(self.read_digest()["candidates"][0]["title"], title[:60] + "…")

    def test_long_about_is_a_warning_and_is_cut(self):
        about = "y" * 170
        result = self.run_check(make_scan(), self.with_c1(C1.replace("Upload the solved tasks 1–3 as one PDF", about)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: 8: C1: about is 170 characters; kept the first 160 and added …", result.stdout)
        self.assertEqual(self.read_digest()["candidates"][0]["about"], about[:160] + "…")

    def test_long_summary_is_a_warning_and_is_cut(self):
        lines = base_lines()
        self.replace_line(lines, "summary:", "summary: " + " ".join(f"w{n}" for n in range(1, 62)))
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: 2: summary has 61 words; kept the first 60 and added …", result.stdout)
        self.assertEqual(self.read_digest()["summary"], " ".join(f"w{n}" for n in range(1, 61)) + "…")

    def test_topics_count_for_a_lecture_deck_is_a_warning_and_is_kept(self):
        lines = base_lines()
        self.replace_line(lines, "topics:", "topics: functional dependencies; BCNF")
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: 3: topics has 2 items; a lecture deck should have 3 to 6", result.stdout)
        self.assertEqual(self.read_digest()["topics"], ["functional dependencies", "BCNF"])

    def test_topics_count_for_a_non_lecture_input_is_a_warning_and_is_kept(self):
        scan = make_scan(is_lecture_deck=False, is_slide_deck=False, lecture_no=None)
        lines = base_lines()
        self.replace_line(lines, "topics:", "topics: a; b; c; d; e; f; g")
        result = self.run_check(scan, lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("topics has 7 items; this input should have 1 to 6", result.stdout)
        self.assertEqual(self.read_digest()["topics"], list("abcdefg"))

    def test_unrecognised_line(self):
        self.assert_error(base_lines() + ["Here is my digest of the material:"],
                          "matches no form in reading.md section 3")

    # --- coverage errors -----------------------------------------------

    def test_missing_hit_line_is_reported(self):
        lines = [line for line in base_lines() if not line.startswith("hit p4-h2")]
        self.assert_error(lines, "hit p4-h2 has no hit line")

    def test_unknown_hit_id_is_reported_with_line_number(self):
        self.assert_error(base_lines() + ["hit p9-h9 -> ignore: example date"], "error: 10: unknown hit id p9-h9")

    def test_hit_given_twice(self):
        self.assert_error(base_lines() + ["hit p4-h1 -> C1"], "hit p4-h1 given twice")

    def test_hit_pointing_to_missing_candidate(self):
        lines = [line.replace("hit p4-h2 -> C2", "hit p4-h2 -> C7") for line in base_lines()]
        self.assert_error(lines, "hit p4-h2 points to C7, which is not a candidate")

    def test_hit_ignore_without_reason_is_rejected(self):
        lines = [line.replace("ignore: exam date not fixed yet", "ignore:") for line in base_lines()]
        self.assert_error(lines, "hit ignore needs a reason")

    def test_missing_vision_page_line(self):
        lines = [line for line in base_lines() if not line.startswith("page 3")]
        self.assert_error(lines, "vision page 3 has no page line")

    def test_page_line_for_a_text_page(self):
        self.assert_error(base_lines() + ["page 1 | figure: a title slide"], "page 1 is not a vision page")

    def test_page_given_twice(self):
        self.assert_error(base_lines() + ["page 3 | blank"], "page 3 given twice")

    def test_duplicate_candidate_id(self):
        self.assert_error(base_lines() + [C2], "duplicate candidate C2")

    def test_second_summary_and_topics_lines(self):
        lines = base_lines() + ["summary: Another summary.", "topics: one; two; three"]
        stdout = self.assert_error(lines, "second summary line")
        self.assertIn("second topics line", stdout)

    def test_missing_summary_and_topics(self):
        lines = [line for line in base_lines() if not line.startswith(("summary:", "topics:"))]
        stdout = self.assert_error(lines, "missing summary line")
        self.assertIn("error: missing topics line", stdout)

    # --- ranges ----------------------------------------------------------

    def scan_with_p2_second_hit(self):
        scan = make_scan()
        scan["hits"].insert(1, {"id": "p2-h2", "page": 2, "line": "Lab 3 is marked in the margin.",
                                "needs_line": False, "dates": [], "triggers": [],
                                "headings": [{"word": "Lab", "number": 3}]})
        return scan

    def test_range_ignore_covers_hits_across_pages(self):
        lines = [
            "summary: Normalisation of relational schemas.",
            "topics: functional dependencies; normal forms; BCNF",
            "page 3 | figure: ER diagram, no obligations",
            "hit p2-h1..p4-h1 -> ignore: example dates in exercise text",
            "hit p4-h2 -> C1",
            'C1 | lab-prep | p.4 | due p4-h2 | "Lab 4 session: 16.11.2026." '
            "| title: Prepare Lab 4 | about: Install PostgreSQL 16 | work: unknown",
        ]
        result = self.run_check(self.scan_with_p2_second_hit(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["ignored"], [
            {"hit": "p2-h1", "reason": "example dates in exercise text"},
            {"hit": "p2-h2", "reason": "example dates in exercise text"},
            {"hit": "p4-h1", "reason": "example dates in exercise text"},
        ])

    def test_range_overlapping_another_hit_line_is_a_duplicate(self):
        lines = [
            "summary: Normalisation of relational schemas.",
            "topics: functional dependencies; normal forms; BCNF",
            "page 3 | figure: ER diagram, no obligations",
            "hit p2-h1..p4-h1 -> ignore: example dates",
            "hit p2-h2 -> ignore: another example",
            "hit p4-h1 -> ignore: x",
            "hit p4-h2 -> ignore: y",
        ]
        self.assert_error(lines, "hit p2-h2 given twice (first at line 4)", scan=self.scan_with_p2_second_hit())

    def test_range_with_an_unknown_end_is_an_error(self):
        lines = base_lines() + ["hit p2-h1..p9-h9 -> ignore: nothing"]
        self.assert_error(lines, "unknown hit id p9-h9 in range p2-h1..p9-h9")

    def test_reversed_range_is_an_error(self):
        lines = base_lines() + ["hit p4-h2..p2-h1 -> ignore: nothing"]
        self.assert_error(lines, "range p4-h2..p2-h1 is reversed")

    def test_range_can_only_be_ignored(self):
        lines = base_lines() + ["hit p2-h1..p4-h1 -> C1"]
        self.assert_error(lines, "a range can only be ignored")

    # --- candidate dues and quotes ------------------------------------------

    def test_due_hit_not_on_a_cited_page(self):
        self.assert_error(self.with_c1(C1.replace("| p.4 |", "| p.2 |")),
                          "due p4-h1: hit p4-h1 is on p.4, which is not one of the cited pages p.2")

    def test_due_index_without_a_date(self):
        self.assert_error(self.with_c1(C1.replace("due p4-h1", "due p4-h1.2")),
                          "hit p4-h1 has 1 date(s), no date 2")

    def test_due_on_an_ambiguous_date(self):
        lines = base_lines()
        lines.append('C3 | exam | p.2 | due p2-h1 | "Normal forms: 1NF, 2NF, 3NF and BCNF." '
                     "| title: Revise for the exam | about: Prepare for the exam | work: individual")
        self.assert_error(lines, "the date '14 Nov' is ambiguous")

    def test_due_refers_to_unknown_hit(self):
        self.assert_error(self.with_c1(C1.replace("due p4-h1", "due p8-h1")), "due refers to unknown hit p8-h1")

    def test_unknown_due_spec(self):
        self.assert_error(self.with_c1(C1.replace("due p4-h1", "due next week")), 'due spec "next week" is not known')

    def test_quote_shorter_than_eight_characters(self):
        self.assert_error(self.with_c1(C1.replace('"Submit your solution by 14.11.2026 23:59 via ILIAS."', '"Submit."')),
                          "quote is shorter than 8 characters")

    def test_quote_not_found_on_cited_pages(self):
        self.assert_error(self.with_c1(C1.replace("via ILIAS.", "via email.")),
                          'quote not found on p.4: "Submit your solution by 14.11.2026 23:59 via email."')

    def test_quote_on_a_page_it_does_not_come_from(self):
        self.assert_error(self.with_c1(C1.replace("| p.4 |", "| p.1 |")), "quote not found on p.1")

    def test_page_outside_the_document(self):
        self.assert_error(self.with_c1(C1.replace("| p.4 |", "| p.9 |")), "page 9 is outside the document (1-4)")

    def test_empty_about(self):
        self.assert_error(self.with_c1(C1.replace("about: Upload the solved tasks 1–3 as one PDF", "about:")),
                          "C1: about is empty")

    def test_unknown_type_is_rejected(self):
        self.assert_error(self.with_c1(C1.replace("| deliverable |", "| homework |")),
                          'C1: type field "homework" must be one of')

    def test_lecture_review_type_is_rejected(self):
        lines = base_lines() + ['C3 | lecture-review | p.4 | due none | "Lab 4 session: 16.11.2026." '
                                "| title: Revise lecture 5 | about: Go over the lecture | work: unknown"]
        self.assert_error(lines, "lecture-review is planned by the rule")

    # --- due seen -------------------------------------------------------

    def vision_candidate(self, due_text, pages="p.3", quote="Exam date printed on the figure slide"):
        return (f'C3 | exam | {pages} | due seen: {due_text} | "{quote}" '
                "| title: Take the exam | about: Note the exam date on the figure | work: individual")

    def test_due_seen_on_a_vision_page_is_parsed(self):
        lines = base_lines() + [self.vision_candidate("14.11.2026 23:59")]
        result = self.run_check(make_scan(), lines)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        candidate = self.read_digest()["candidates"][2]
        self.assertEqual(candidate["due"], {"date": "2026-11-14", "time": "23:59", "year_inferred": False, "seen": True})
        self.assertEqual(candidate["hits"], [])

    def test_due_seen_needs_every_cited_page_to_be_a_vision_page(self):
        self.assert_error(base_lines() + [self.vision_candidate("14.11.2026", pages="p.2")],
                          "C3: due seen: needs every cited page to be a vision page")

    def test_due_seen_year_is_inferred_from_the_semester(self):
        result = self.run_check(make_scan(), base_lines() + [self.vision_candidate("14 Nov")], extra=(
            "--semester-start", "2026-10-01", "--semester-end", "2027-02-15"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_digest()["candidates"][2]["due"],
                         {"date": "2026-11-14", "time": None, "year_inferred": True, "seen": True})

    def test_due_seen_without_a_year_and_without_a_semester_is_ambiguous(self):
        self.assert_error(base_lines() + [self.vision_candidate("14 Nov")],
                          'C3: due seen: "14 Nov" is ambiguous; add the year')

    def test_due_seen_without_a_date_is_an_error(self):
        self.assert_error(base_lines() + [self.vision_candidate("sometime next term")],
                          'C3: due seen: no date in "sometime next term"')

    def test_due_seen_with_two_dates_is_an_error(self):
        self.assert_error(base_lines() + [self.vision_candidate("14.11.2026 and 16.11.2026")],
                          "C3: due seen: more than one date")

    def test_semester_flags_must_come_in_pairs_and_be_ordered(self):
        lines = base_lines()
        result = self.run_check(make_scan(), lines, extra=("--semester-start", "2026-10-01"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("give both", result.stderr)
        result = self.run_check(make_scan(), lines, extra=("--semester-start", "2027-02-15", "--semester-end", "2026-10-01"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("before --semester-start", result.stderr)
        result = self.run_check(make_scan(), lines, extra=("--semester-start", "2026-13-01", "--semester-end", "2027-02-15"))
        self.assertEqual(result.returncode, 2)

    # --- boilerplate pass ----------------------------------------------

    def footer_scan(self, boilerplate):
        scan = make_scan(pages_total=5, text_pages=[1, 2, 4, 5], boilerplate=boilerplate)
        set_page_text(scan, 4, "Submit your solution by 14.11.2026\nIDSE WS 26/27")
        scan["pages"].append({"page": 5, "chars": 40, "vision": False,
                              "text": "23:59 via ILIAS.\nIDSE WS 26/27\nSolve tasks 1-3."})
        return scan

    def footer_lines(self):
        return [
            "summary: Normalisation of relational schemas.",
            "topics: functional dependencies; normal forms; BCNF",
            "page 3 | figure: ER diagram, no obligations",
            "hit p2-h1 -> ignore: exam date not fixed yet",
            "hit p4-h1 -> C1",
            "hit p4-h2 -> ignore: other dates",
            'C1 | deliverable | p.4-5 | due p4-h1 | "Submit your solution by 14.11.2026 23:59 via ILIAS." '
            "| title: Submit Lab 1 | about: Solve tasks 1-3 | work: individual",
        ]

    def test_quote_split_by_a_footer_matches_when_boilerplate_is_dropped(self):
        self.assertEqual(self.run_check(self.footer_scan([normalise("IDSE WS 26/27")]),
                                        self.footer_lines()).returncode, 0)

    def test_quote_split_by_a_footer_fails_without_the_boilerplate_entry(self):
        self.assert_error(self.footer_lines(), "C1: quote not found on p.4-5", scan=self.footer_scan([]))

    # --- several errors at once, and read errors -----------------------

    def test_every_error_is_reported_together(self):
        lines = [line for line in base_lines() if not line.startswith("hit p4-h2")]
        self.replace_line(lines, "C1 |", C1.replace("via ILIAS.", "via email."))
        lines.append("page 1 | a title slide")
        stdout = self.assert_error(lines, "hit p4-h2 has no hit line")
        self.assertIn("quote not found on p.4", stdout)
        self.assertIn("page 1 is not a vision page", stdout)
        self.assertEqual(len(stdout.splitlines()), 3, stdout)

    def test_unreadable_scan_is_exit_2(self):
        result = self.run_check(None, base_lines(), scan_text="{not json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("not valid JSON", result.stderr)

    def test_scan_missing_a_required_key_is_exit_2(self):
        scan = make_scan()
        del scan["hits"]
        result = self.run_check(scan, base_lines())
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("missing hits", result.stderr)

    def test_missing_digest_file_is_exit_2(self):
        scan_path = os.path.join(self.tmp, "scan.json")
        with open(scan_path, "w", encoding="utf-8") as handle:
            json.dump(make_scan(), handle)
        result = subprocess.run(
            [sys.executable, SCRIPT, scan_path, os.path.join(self.tmp, "nope.txt"), "--out", self.out],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)


if __name__ == "__main__":
    unittest.main()
