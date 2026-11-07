"""Tests for scripts/scan.py (contract: reference/reading.md, section 2).

The scan tests run the real to_text.sh (poppler, markitdown) on files built in
the test, then scan.py on its output. Date, time, trigger and heading tests
call the module's functions directly.
"""

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCAN = os.path.join(PLUGIN_ROOT, "scripts", "scan.py")
TO_TEXT = os.path.join(PLUGIN_ROOT, "scripts", "to_text.sh")

sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
sys.path.insert(0, TESTS_DIR)
import scan  # noqa: E402
from test_to_text import (  # noqa: E402
    CONTENT_TYPES_HEAD, RELS_HEAD, XML_HEADER, make_docx, root_rels, zip_bytes,
)

SEMESTER = ["--semester-start", "2026-10-01", "--semester-end", "2027-03-31"]
SEM_DATES = (datetime.date(2026, 10, 1), datetime.date(2027, 3, 31))

TOP_KEYS = ["version", "source", "source_path", "converted_path", "kind", "format",
            "pages_total", "text_pages", "vision_pages", "vision_read", "vision_skipped",
            "low_text_pages", "is_slide_deck",
            "is_lecture_deck", "lecture_no", "title", "no_text", "source_date", "tasks", "effort",
            "boilerplate", "pages", "hits", "urls"]


# --- helpers for real files --------------------------------------------------

def _serialise_pdf(objects, info_no=None):
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    size = max(objects) + 1
    xref_at = len(out)
    out += b"xref\n0 %d\n" % size
    out += b"0000000000 65535 f \n"
    for number in range(1, size):
        out += b"%010d 00000 n \n" % offsets[number]
    info = b"/Info %d 0 R " % info_no if info_no else b""
    out += b"trailer\n<< /Size %d /Root 1 0 R %s>>\nstartxref\n%d\n%%%%EOF\n" % (size, info, xref_at)
    return bytes(out)


def make_pdf_lines(pages, landscape=False, title=None):
    """A PDF with one page per entry. Each entry is a list of ASCII text lines, top to bottom.

    Lines must not contain parentheses or backslashes. Landscape pages are 792 x 612.
    """
    width, height = (792, 612) if landscape else (612, 792)
    count = len(pages)
    kids = " ".join(f"{4 + 2 * index} 0 R" for index in range(count))
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode("ascii"),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for index, lines in enumerate(pages):
        page_no, content_no = 4 + 2 * index, 5 + 2 * index
        objects[page_no] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
            f"/Contents {content_no} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode("ascii")
        operators = []
        y = height - 72
        for line in lines:
            if not line.isascii() or "(" in line or ")" in line or "\\" in line:
                raise ValueError(f"unsupported PDF text: {line!r}")
            operators.append(f"BT /F1 12 Tf 40 {y} Td ({line}) Tj ET")
            y -= 24
        body = "\n".join(operators).encode("ascii")
        objects[content_no] = b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream"
    info_no = None
    if title is not None:
        info_no = 4 + 2 * count
        objects[info_no] = f"<< /Title ({title}) >>".encode("ascii")
    return _serialise_pdf(objects, info_no)


def make_pptx_slides(texts):
    """A PPTX with one text box per slide, one entry per slide."""
    slide_ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(len(texts)))
    presentation = (
        XML_HEADER
        + '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        + 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        + 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        + f"<p:sldIdLst>{slide_ids}</p:sldIdLst>"
        + '<p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    )
    relationships = "".join(
        f'<Relationship Id="rId{i + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
        f'Target="slides/slide{i + 1}.xml"/>' for i in range(len(texts)))
    presentation_rels = RELS_HEAD + relationships + "</Relationships>"
    overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for i in range(len(texts)))
    content_types = (
        CONTENT_TYPES_HEAD
        + '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        + overrides + "</Types>"
    )
    parts = [
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels("ppt/presentation.xml")),
        ("ppt/presentation.xml", presentation),
        ("ppt/_rels/presentation.xml.rels", presentation_rels),
    ]
    for i, text in enumerate(texts):
        slide = (
            XML_HEADER
            + '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            + 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            + 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:spTree>'
            + '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            + '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Text"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            + '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></a:xfrm>'
            + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            + f'<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>'
            + "</p:spTree></p:cSld></p:sld>"
        )
        parts.append((f"ppt/slides/slide{i + 1}.xml", slide))
    return zip_bytes(parts)


class ScanTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-scan-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.inbox = os.path.join(self.tmp, "in")
        self.work = os.path.join(self.tmp, "work")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.inbox)

    def write_input(self, name, data):
        path = os.path.join(self.inbox, name)
        mode = "w" if isinstance(data, str) else "wb"
        with open(path, mode, **({"encoding": "utf-8"} if mode == "w" else {})) as handle:
            handle.write(data)
        return path

    def convert(self, source):
        """Run the real to_text.sh and return the converted file path it reports."""
        result = subprocess.run([TO_TEXT, source, self.work], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return re.search(r"^file=(.+)$", result.stdout, re.MULTILINE).group(1)

    def run_scan(self, *args):
        return subprocess.run([sys.executable, SCAN, *args], capture_output=True, text=True)

    def scan_document(self, name, data, *extra, kind="document"):
        """Write the input, convert it, scan it. Returns (result, scan dict or None)."""
        source = self.write_input(name, data)
        converted = self.convert(source)
        out = os.path.join(self.out, name + ".json")
        result = self.run_scan(converted, "--source", source, "--kind", kind,
                               "--out", out, *extra)
        if result.returncode != 0:
            return result, None
        with open(out, encoding="utf-8") as handle:
            return result, json.load(handle)


# --- boilerplate, hits and the character count ---------------------------------

FOOTER = "IDSE WS 26/27 - 03.11.2026"


class BoilerplateAndHitTests(ScanTestCase):

    def four_page_lecture(self):
        return make_pdf_lines([
            ["Normalisation exercises overview", FOOTER],
            ["Submit your solution by 14.11.2026 23:59 via ILIAS.", FOOTER],
            ["Functional dependencies recap", FOOTER],
            ["Closing remarks for the week", FOOTER],
        ])

    def test_footer_is_boilerplate_and_only_the_real_submit_line_needs_a_line(self):
        _, data = self.scan_document("IDSE_L05.pdf", self.four_page_lecture(), *SEMESTER)

        self.assertTrue(any(s.startswith("IDSE WS") for s in data["boilerplate"]), data["boilerplate"])
        # The footer's first copy is a hit, but only a hint: its date is the whole line.
        self.assertEqual([(h["id"], h["needs_line"]) for h in data["hits"]],
                         [("p1-h1", False), ("p2-h1", True)], data["hits"])
        hit = data["hits"][1]
        self.assertEqual(hit["id"], "p2-h1")
        self.assertEqual(hit["page"], 2)
        self.assertEqual(hit["line"], "Submit your solution by 14.11.2026 23:59 via ILIAS.")
        self.assertEqual(hit["dates"], [{"text": "14.11.2026", "date": "2026-11-14", "time": "23:59",
                                         "year_inferred": False, "ambiguous": False}])
        self.assertIn({"group": "deliverable", "text": "Submit"}, hit["triggers"])
        self.assertEqual(hit["headings"], [])

    def test_boilerplate_lines_do_not_count_as_characters(self):
        _, data = self.scan_document("IDSE_L05.pdf", self.four_page_lecture(), *SEMESTER)

        submit = "Submit your solution by 14.11.2026 23:59 via ILIAS."
        self.assertEqual(data["pages"][1]["chars"], len(re.sub(r"\s", "", submit)))

    def test_footer_is_not_boilerplate_in_a_two_page_document(self):
        pages = [["Normalisation exercises overview", FOOTER],
                 ["Closing remarks for the week", FOOTER]]
        _, data = self.scan_document("short.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual(data["boilerplate"], [])
        self.assertEqual([hit["id"] for hit in data["hits"]], ["p1-h1", "p2-h1"])

    def test_bare_page_numbers_are_boilerplate(self):
        pages = [["Week one notes"], ["Week two notes", "2"], ["Week three notes"]]
        _, data = self.scan_document("notes.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertIn("#", data["boilerplate"])
        self.assertEqual(data["hits"], [])

    def test_repeated_deadline_header_gives_one_hit(self):
        pages = [["Lab 3 - Abgabe: 14.11.2026 23:59", "Normal forms, first body text"],
                 ["Lab 3 - Abgabe: 14.11.2026 23:59", "Dependency closure, second body"],
                 ["Lab 3 - Abgabe: 14.11.2026 23:59", "Decomposition, third body text"],
                 ["Lab 3 - Abgabe: 14.11.2026 23:59", "Closing remarks, fourth body"]]
        _, data = self.scan_document("lab3.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual([(hit["id"], hit["page"]) for hit in data["hits"]], [("p1-h1", 1)], data["hits"])
        self.assertTrue(data["hits"][0]["needs_line"])
        self.assertEqual(data["hits"][0]["dates"][0]["date"], "2026-11-14")

    def test_repeated_date_footer_is_one_hint(self):
        footer = "IDSE WS 26/27 - 03.11.2026"
        pages = [["Week one body", footer], ["Week two body", footer],
                 ["Week three body", footer], ["Week four body", footer]]
        _, data = self.scan_document("footer.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual([(hit["id"], hit["needs_line"]) for hit in data["hits"]], [("p1-h1", False)])


# --- vision and text pages --------------------------------------------------

class VisionPageTests(ScanTestCase):

    def test_blank_and_low_text_pages_need_vision_and_split_is_disjoint(self):
        pages = [
            ["Long enough text on the first page for the threshold to pass"],
            [],
            ["tiny"],
            ["a" * 40],
            ["b" * 39],
        ]
        _, data = self.scan_document("week.pdf", make_pdf_lines(pages))

        self.assertEqual(data["pages_total"], 5)
        self.assertEqual(data["vision_pages"], [2, 3, 5])
        self.assertEqual(data["text_pages"], [1, 4])
        self.assertEqual(set(data["text_pages"]) & set(data["vision_pages"]), set())
        self.assertEqual(sorted(data["text_pages"] + data["vision_pages"]), [1, 2, 3, 4, 5])
        self.assertEqual(data["low_text_pages"], [])
        self.assertTrue(data["pages"][1]["vision"])
        self.assertEqual(data["pages"][1]["chars"], 0)
        self.assertEqual(data["pages"][2]["chars"], 4)
        self.assertFalse(data["pages"][3]["vision"])
        self.assertEqual(data["pages"][3]["chars"], 40)
        self.assertTrue(data["pages"][4]["vision"])
        self.assertEqual(data["pages"][4]["chars"], 39)

    def test_docx_is_one_text_page_and_never_vision(self):
        _, data = self.scan_document("week3.docx", make_docx("Assignment three due Friday"))

        self.assertEqual(data["pages_total"], 1)
        self.assertEqual(data["text_pages"], [1])
        self.assertEqual(data["vision_pages"], [])
        self.assertFalse(data["is_slide_deck"])
        self.assertEqual(data["hits"][0]["triggers"], [{"group": "deliverable", "text": "due"}])


# --- PPTX and PDF deck facts -------------------------------------------------

class DeckTests(ScanTestCase):

    def test_two_slide_pptx_is_split_and_tiny_slide_is_low_text(self):
        data_bytes = make_pptx_slides(["Tiny", "Slide two has enough text to pass the threshold easily"])

        _, data = self.scan_document("week3.pptx", data_bytes)

        self.assertEqual(data["pages_total"], 2)
        self.assertEqual(data["pages"][0]["chars"], 4)
        self.assertEqual(data["low_text_pages"], [1])
        self.assertEqual(data["text_pages"], [1, 2])
        self.assertEqual(data["vision_pages"], [])
        self.assertTrue(data["is_slide_deck"])
        # A slide deck is a lecture unless its name or title says otherwise (plan section 2).
        self.assertTrue(data["is_lecture_deck"])
        self.assertIsNone(data["lecture_no"])
        self.assertIn("Slide two has enough text", data["pages"][1]["text"])
        self.assertNotIn("Slide two", data["pages"][0]["text"])
        self.assertEqual(data["title"], "Tiny")

    def test_split_pages_drops_text_before_first_slide_marker(self):
        text = "preamble\n<!-- Slide number: 1 -->\nAlpha\n<!-- Slide number: 2 -->\nBeta\n"

        self.assertEqual(scan.split_pages(text, "pptx"), [(1, "Alpha"), (2, "Beta")])

    def test_split_pages_without_markers_is_an_error(self):
        with self.assertRaises(scan.ScanError):
            scan.split_pages("no markers here", "pdf")

    def test_landscape_pdf_is_a_slide_deck_and_lecture_number_comes_from_the_name(self):
        pages = [["IDSE Lecture 5: Normalisation"], ["Second slide content for the deck"]]
        _, data = self.scan_document("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))

        self.assertTrue(data["is_slide_deck"])
        self.assertTrue(data["is_lecture_deck"])
        self.assertEqual(data["lecture_no"], 5)
        self.assertEqual(data["title"], "IDSE Lecture 5: Normalisation")

    def test_portrait_pdf_is_not_a_slide_deck(self):
        _, data = self.scan_document("handout.pdf", make_pdf_lines([["Plain handout text here"]]))

        self.assertFalse(data["is_slide_deck"])
        self.assertFalse(data["is_lecture_deck"])

    def test_pdf_info_title_wins_over_the_first_line(self):
        pages = [["First line of the page here"]]
        _, data = self.scan_document("paper.pdf", make_pdf_lines(pages, title="Metadata Title"))

        self.assertEqual(data["title"], "Metadata Title")

    def test_lecture_number_from_page_heading_when_name_has_none(self):
        pages = [["Lecture 7 Normalisation"], ["Body text on the second page"]]
        _, data = self.scan_document("notes.pdf", make_pdf_lines(pages, landscape=True))

        self.assertEqual(data["lecture_no"], 7)
        self.assertTrue(data["is_lecture_deck"])

    def test_lab_name_gives_no_lecture_number(self):
        _, data = self.scan_document("Lab01.pdf", make_pdf_lines([["Lab exercise sheet"]], landscape=True))

        self.assertIsNone(data["lecture_no"])
        self.assertFalse(data["is_lecture_deck"])
        self.assertTrue(data["is_slide_deck"])


# --- images ------------------------------------------------------------------

class ImageScanTests(ScanTestCase):

    def test_png_is_one_vision_page_with_no_converted_file(self):
        source = self.write_input("screenshot.png", b"\x89PNG\r\n\x1a\n")
        out = os.path.join(self.out, "shot.json")

        result = self.run_scan("--source", source, "--kind", "image", "--out", out)

        self.assertEqual(result.returncode, 0, result.stderr)
        with open(out, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["pages_total"], 1)
        self.assertEqual(data["vision_pages"], [1])
        self.assertEqual(data["text_pages"], [])
        self.assertEqual(data["pages"], [{"page": 1, "chars": 0, "vision": True, "text": ""}])
        self.assertIsNone(data["converted_path"])
        self.assertIsNone(data["title"])
        self.assertEqual(data["hits"], [])

    def test_image_with_a_converted_file_argument_is_usage_error(self):
        source = self.write_input("screenshot.png", b"\x89PNG\r\n\x1a\n")
        converted = self.write_input("other.txt", "text\n")

        result = self.run_scan(converted, "--source", source, "--kind", "image",
                               "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 2)


# --- dates, times, triggers and headings (module functions) --------------------

class DateParsingTests(unittest.TestCase):

    def dates(self, text, semester=SEM_DATES):
        return scan.find_dates(text, semester)

    def test_numeric_dates_with_year(self):
        self.assertEqual(self.dates("14.11.2026")[0]["date"], "2026-11-14")
        self.assertEqual(self.dates("14.11.26")[0]["date"], "2026-11-14")
        self.assertFalse(self.dates("14.11.2026")[0]["year_inferred"])

    def test_year_less_numeric_date_uses_the_semester_window(self):
        november = self.dates("bis 14.11.")[0]
        self.assertEqual(november, {"text": "14.11.", "date": "2026-11-14", "time": None,
                                    "year_inferred": True, "ambiguous": False})
        self.assertEqual(self.dates("bis 14.02.")[0]["date"], "2027-02-14")
        self.assertTrue(self.dates("bis 14.02.")[0]["year_inferred"])

    def test_year_less_date_outside_the_window_is_ambiguous(self):
        july = self.dates("bis 14.07.")[0]
        self.assertIsNone(july["date"])
        self.assertTrue(july["ambiguous"])

    def test_year_less_date_without_a_semester_is_ambiguous(self):
        found = self.dates("bis 14.11.", semester=None)[0]
        self.assertIsNone(found["date"])
        self.assertTrue(found["ambiguous"])

    def test_invalid_calendar_dates_are_no_match(self):
        self.assertEqual(self.dates("31.02.2026"), [])
        self.assertEqual(self.dates("bis 31.02."), [])

    def test_leap_day_without_year_is_a_real_date(self):
        self.assertTrue(self.dates("bis 29.02.")[0]["ambiguous"])

    def test_month_name_forms(self):
        self.assertEqual(self.dates("14. November 2026")[0]["date"], "2026-11-14")
        self.assertEqual(self.dates("14 Nov")[0]["date"], "2026-11-14")
        self.assertTrue(self.dates("14 Nov")[0]["year_inferred"])
        self.assertEqual(self.dates("14 Nov. 2026")[0]["date"], "2026-11-14")
        self.assertEqual(self.dates("November 14, 2026")[0]["date"], "2026-11-14")
        self.assertEqual(self.dates("Nov 14th")[0]["date"], "2026-11-14")
        self.assertEqual(self.dates("Am 3. Dezember")[0]["date"], "2026-12-03")

    def test_iso_date(self):
        self.assertEqual(self.dates("2026-11-14")[0]["date"], "2026-11-14")

    def test_version_number_without_trailing_dot_is_not_a_date(self):
        self.assertEqual(self.dates("3.11"), [])
        self.assertEqual(self.dates("Release version 3.11 is out"), [])

    def test_number_inside_a_longer_number_is_not_a_date(self):
        self.assertEqual(self.dates("114.11.2026"), [])
        self.assertEqual(self.dates("14.11.20261"), [])

    def test_times(self):
        self.assertEqual(scan.first_time("Abgabe 14 Uhr"), "14:00")
        self.assertEqual(scan.first_time("Abgabe 14:00 Uhr"), "14:00")
        self.assertEqual(scan.first_time("due at 2pm"), "14:00")
        self.assertEqual(scan.first_time("due at 2 pm"), "14:00")
        self.assertEqual(scan.first_time("at 9:00"), "09:00")
        self.assertEqual(scan.first_time("at 23:59"), "23:59")
        self.assertEqual(scan.first_time("at 12am"), "00:00")
        self.assertEqual(scan.first_time("at 12pm"), "12:00")
        self.assertIsNone(scan.first_time("no time here"))

    def test_first_time_on_the_line_is_attached_to_every_date(self):
        found = self.dates("Abgabe 14.11.2026 und 21.11.2026 bis 9:00")

        self.assertEqual([d["time"] for d in found], ["09:00", "09:00"])
        self.assertEqual([d["date"] for d in found], ["2026-11-14", "2026-11-21"])

    def test_deadline_gets_the_time_after_it(self):
        found = self.dates("Lab session Mon 10:00, submit by 14.11.2026 23:59")

        self.assertEqual([(d["date"], d["time"]) for d in found], [("2026-11-14", "23:59")])

    def test_window_dates_get_their_own_times(self):
        found = self.dates("14.11.2026 10:00 – 15.11.2026 23:59")

        self.assertEqual([d["time"] for d in found], ["10:00", "23:59"])

    def test_uhr_time_after_date(self):
        self.assertEqual(self.dates("Abgabe 14.11.2026 bis 23 Uhr")[0]["time"], "23:00")

    def test_time_before_date_still_used(self):
        self.assertEqual(self.dates("23:59 Abgabe 14.11.2026")[0]["time"], "23:59")

    def test_urls_are_masked_so_dates_in_them_are_not_found(self):
        masked, urls = scan.mask_urls("see https://example.org/2026-11-14/notes.")

        self.assertEqual(urls, ["https://example.org/2026-11-14/notes"])
        self.assertEqual(self.dates(masked), [])


class TriggerAndHeadingTests(unittest.TestCase):

    def triggers(self, text):
        return scan.find_triggers(text)

    def test_german_prep_trigger(self):
        self.assertIn({"group": "prep", "text": "installieren"},
                      self.triggers("Bitte vorher PostgreSQL installieren"))

    def test_acceptance_trigger_with_date(self):
        line = "Abnahme am 12.11."
        triggers = self.triggers(line)

        self.assertIn({"group": "acceptance", "text": "Abnahme"}, triggers)
        self.assertEqual(self.dates_of(line)[0]["date"], "2026-11-12")

    def dates_of(self, line):
        return scan.find_dates(line, SEM_DATES)

    def test_klausuranmeldung_is_an_exam_trigger(self):
        triggers = self.triggers("Klausuranmeldung")

        self.assertIn({"group": "exam", "text": "Klausuranmeldung"}, triggers)
        self.assertFalse(any(t["group"] == "admin" for t in triggers))

    def test_each_group_and_text_is_listed_once_per_line(self):
        self.assertEqual(self.triggers("due date: due today, deadline Friday"),
                         [{"group": "deliverable", "text": "due"},
                          {"group": "deliverable", "text": "deadline"}])

    def test_trigger_inside_a_url_is_ignored(self):
        masked, _ = scan.mask_urls("https://example.org/install-guide")

        self.assertEqual(self.triggers(masked), [])

    def test_headings(self):
        found = scan.find_headings("Lecture 7 and Übungsblatt 3, Lab 2")

        self.assertEqual(found, [{"word": "Lecture", "number": 7},
                                 {"word": "Übungsblatt", "number": 3},
                                 {"word": "Lab", "number": 2}])

    def test_heading_needs_a_word_start_and_a_number_that_ends(self):
        self.assertEqual(scan.find_headings("Subassignment 4"), [])
        self.assertEqual(scan.find_headings("Lecture 123"), [])

    def test_lecture_number_from_file_name(self):
        self.assertEqual(scan.lecture_no_from_name("IDSE_L05.pdf"), 5)
        self.assertEqual(scan.lecture_no_from_name("Vorlesung_3.pdf"), 3)
        self.assertEqual(scan.lecture_no_from_name("VL12.pdf"), 12)
        self.assertIsNone(scan.lecture_no_from_name("notes.pdf"))
        self.assertIsNone(scan.lecture_no_from_name("Lab01.pdf"))
        self.assertIsNone(scan.lecture_no_from_name("ALL05.pdf"))


# --- command line ------------------------------------------------------------

class CommandLineTests(ScanTestCase):

    def test_formats_lists_one_line_per_kind(self):
        result = self.run_scan("--formats")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "document: pdf pptx docx",
            "message: md txt eml",
            "image: png jpg jpeg webp",
        ])

    def test_unsupported_extension_is_usage_error(self):
        source = self.write_input("data.csv", "a,b\n")

        result = self.run_scan(source, "--source", source, "--kind", "document",
                               "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 2)
        self.assertFalse(os.path.exists(self.out))

    def test_kind_that_does_not_match_the_extension_is_usage_error(self):
        source = self.write_input("notes.md", "# Notes\n")

        result = self.run_scan(source, "--source", source, "--kind", "document",
                               "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 2)

    def test_missing_arguments_are_usage_error(self):
        source = self.write_input("notes.md", "# Notes\n")

        self.assertEqual(self.run_scan(source, "--kind", "message",
                                       "--out", os.path.join(self.out, "x.json")).returncode, 2)
        self.assertEqual(self.run_scan(source, "--source", source, "--kind", "message").returncode, 2)

    def test_non_image_without_converted_file_is_usage_error(self):
        source = self.write_input("notes.md", "# Notes\n")

        result = self.run_scan("--source", source, "--kind", "message",
                               "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 2)

    def test_semester_dates_must_come_in_pairs(self):
        source = self.write_input("notes.md", "# Notes\n")

        result = self.run_scan(source, "--source", source, "--kind", "message",
                               "--out", os.path.join(self.out, "x.json"),
                               "--semester-start", "2026-10-01")

        self.assertEqual(result.returncode, 2)

    def test_missing_source_is_unreadable_input(self):
        converted = self.write_input("notes.md.txt", "# Notes\n")

        result = self.run_scan(converted, "--source", os.path.join(self.inbox, "gone.md"),
                               "--kind", "message", "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 1)
        self.assertFalse(os.path.exists(self.out))

    def test_missing_converted_file_is_unreadable_input(self):
        source = self.write_input("notes.md", "# Notes\n")

        result = self.run_scan(os.path.join(self.inbox, "gone.txt"), "--source", source,
                               "--kind", "message", "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 1)

    def test_pdf_converted_file_without_page_markers_is_unreadable(self):
        source = self.write_input("IDSE_L05.pdf", b"%PDF-1.4\n")
        converted = self.write_input("IDSE_L05.pdf.txt", "just text, no markers\n")

        result = self.run_scan(converted, "--source", source, "--kind", "document",
                               "--out", os.path.join(self.out, "x.json"))

        self.assertEqual(result.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.out, "x.json")))

    def test_output_is_written_atomically_with_no_temp_files_left(self):
        source = self.write_input("notes.md", "Submit by 14.11.2026\n")
        converted = self.convert(source)
        out = os.path.join(self.out, "scan.json")

        result = self.run_scan(converted, "--source", source, "--kind", "message", "--out", out)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(os.listdir(self.out)), ["scan.json", "scan.txt"])


# --- output shape -------------------------------------------------------------

class OutputShapeTests(ScanTestCase):

    def test_scan_json_has_exactly_the_section_2_6_fields(self):
        pages = [["Normalisation exercises overview", FOOTER],
                 ["Submit your solution by 14.11.2026 23:59 via ILIAS.", FOOTER],
                 ["Closing remarks for the week", FOOTER]]
        _, data = self.scan_document("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True),
                                     *SEMESTER)

        self.assertEqual(list(data.keys()), TOP_KEYS)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["format"], "pdf")
        self.assertEqual(data["kind"], "document")
        self.assertEqual(list(data["pages"][0].keys()), ["page", "chars", "vision", "text"])
        hit = data["hits"][1]  # hits[0] is the footer's first copy, which has no trigger
        self.assertEqual(list(hit.keys()),
                         ["id", "page", "line", "dates", "triggers", "headings", "needs_line"])
        self.assertEqual(list(hit["dates"][0].keys()),
                         ["text", "date", "time", "year_inferred", "ambiguous"])
        self.assertEqual(list(hit["triggers"][0].keys()), ["group", "text"])
        self.assertEqual(data["urls"], [])


class SummaryLineTests(ScanTestCase):

    def test_success_prints_exactly_one_summary_line_that_matches_the_json(self):
        pages = [["Normalisation exercises overview", FOOTER],
                 ["Submit your solution by 14.11.2026 23:59 via ILIAS.", FOOTER],
                 ["Closing remarks for the week", FOOTER]]
        source = self.write_input("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))
        converted = self.convert(source)
        out = os.path.join(self.out, "scan.json")

        result = self.run_scan(converted, "--source", source, "--kind", "document",
                               "--out", out, *SEMESTER)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.splitlines(), [
            f"pages_total=3 vision_pages=2 vision_read=2 effort=null hits=1 hints=1 "
            f"no_text=false is_lecture_deck=true "
            f"source_date=null view={os.path.abspath(os.path.splitext(out)[0] + '.txt')} "
            f"file={os.path.abspath(out)}",
        ])
        self.assertEqual(result.stdout.count("\n"), 1)

    def test_errors_print_nothing_to_stdout(self):
        source = self.write_input("notes.md", "# Notes\n")

        usage = self.run_scan(source, "--source", source, "--kind", "document",
                              "--out", os.path.join(self.out, "x.json"))
        unreadable = self.run_scan(os.path.join(self.inbox, "gone.txt"), "--source", source,
                                   "--kind", "message", "--out", os.path.join(self.out, "x.json"))

        self.assertEqual((usage.returncode, usage.stdout), (2, ""))
        self.assertEqual((unreadable.returncode, unreadable.stdout), (1, ""))


class NoTextTests(ScanTestCase):

    def test_pptx_with_every_slide_low_text_has_no_text(self):
        _, data = self.scan_document("week3.pptx", make_pptx_slides(["Tiny", "Ok"]))

        self.assertEqual(data["low_text_pages"], [1, 2])
        self.assertTrue(data["no_text"])

    def test_pptx_with_one_readable_slide_has_text(self):
        _, data = self.scan_document(
            "week3.pptx", make_pptx_slides(["Tiny", "Slide two has enough text to pass the threshold easily"]))

        self.assertFalse(data["no_text"])

    def test_empty_docx_has_no_text(self):
        _, data = self.scan_document("empty.docx", make_docx(""))

        self.assertTrue(data["no_text"])

    def test_whitespace_only_message_has_no_text(self):
        _, data = self.scan_document("blank.md", "  \n\t\n\n", kind="message")

        self.assertTrue(data["no_text"])

    def test_message_with_text_has_text(self):
        _, data = self.scan_document("note.txt", "Bring a laptop.\n", kind="message")

        self.assertFalse(data["no_text"])

    def test_image_and_pdf_are_never_no_text(self):
        source = self.write_input("screenshot.png", b"\x89PNG\r\n\x1a\n")
        image_out = os.path.join(self.out, "shot.json")
        self.assertEqual(self.run_scan("--source", source, "--kind", "image",
                                       "--out", image_out).returncode, 0)
        with open(image_out, encoding="utf-8") as handle:
            self.assertFalse(json.load(handle)["no_text"])

        _, pdf = self.scan_document("blank.pdf", make_pdf_lines([[], []]))
        self.assertFalse(pdf["no_text"])


class SourceDateTests(ScanTestCase):

    def test_file_name_prefix_is_the_source_date(self):
        _, data = self.scan_document("2026-11-02_notes.md", "Some text\n", kind="message")

        self.assertEqual(data["source_date"], "2026-11-02")

    def test_file_name_prefix_applies_to_documents_too(self):
        _, data = self.scan_document("2026-11-02_slides.pdf", make_pdf_lines([["Slide text here"]]))

        self.assertEqual(data["source_date"], "2026-11-02")

    def test_invalid_prefix_date_is_not_used(self):
        _, data = self.scan_document("2026-13-45_notes.md", "Some text\n", kind="message")

        self.assertIsNone(data["source_date"])

    def test_rfc2822_date_header_in_a_mail(self):
        mail = "From: Prof <prof@example.org>\nDate: Mon, 2 Nov 2026 09:14:00 +0100\nSubject: Week 5\n\nBody\n"
        _, data = self.scan_document("week5.eml", mail, kind="message")

        self.assertEqual(data["source_date"], "2026-11-02")

    def test_unparseable_header_is_skipped_for_a_later_one(self):
        mail = "Sent: sometime soon\nDatum: 02.11.2026 09:14\n\nBody\n"
        _, data = self.scan_document("mail.eml", mail, kind="message")

        self.assertEqual(data["source_date"], "2026-11-02")

    def test_header_after_line_30_is_ignored(self):
        mail = "\n".join(["Subject: filler"] * 30 + ["Date: Mon, 2 Nov 2026 09:14:00 +0100"]) + "\n"
        _, data = self.scan_document("late.eml", mail, kind="message")

        self.assertIsNone(data["source_date"])

    def test_year_less_header_date_does_not_count(self):
        _, data = self.scan_document("mail.eml", "Datum: 02.11. 09:14\n", kind="message")

        self.assertIsNone(data["source_date"])

    def test_document_text_is_not_searched_for_a_date(self):
        _, data = self.scan_document("paper.pdf", make_pdf_lines([["Date: Mon, 2 Nov 2026"]]))

        self.assertIsNone(data["source_date"])

    def test_prefix_wins_over_a_header(self):
        mail = "Date: Mon, 5 Nov 2026 09:14:00 +0100\n"
        _, data = self.scan_document("2026-11-02_mail.eml", mail, kind="message")

        self.assertEqual(data["source_date"], "2026-11-02")

    def test_find_source_date_directly(self):
        self.assertEqual(scan.find_source_date("notes.md", "message", "Datum: 2. November 2026\n"),
                         "2026-11-02")
        self.assertEqual(scan.find_source_date("notes.md", "document", "Datum: 2. November 2026\n"),
                         None)
        self.assertIsNone(scan.header_date("not a date at all"))



class RegressionTests(ScanTestCase):
    """Fixes found on the real DS1 files: each has a test that fails without the fix."""

    def test_toc_dot_leaders_are_not_dates(self):
        self.assertEqual(scan.find_dates("TASK 1.1......", SEM_DATES), [])
        self.assertEqual(scan.find_dates("TASK 1.5....", SEM_DATES), [])
        self.assertEqual(scan.find_dates("TASK 1.5\u2026\u2026\u2026\u2026 4", SEM_DATES), [])

    def test_toc_line_with_dot_leaders_gives_no_date_hit(self):
        pages = [["Contents"], ["TASK 1.1...... 4"], ["TASK 1.5.... 9"]]
        _, data = self.scan_document("lab.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual(data["hits"], [])

    def test_year_less_date_followed_by_a_dot_or_digit_is_not_a_date(self):
        self.assertEqual(scan.find_dates("see 1.1..", SEM_DATES), [])
        self.assertEqual(scan.find_dates("Section 1.1.2", SEM_DATES), [])

    def test_dotted_date_followed_by_dot_digit_is_not_a_date(self):
        self.assertEqual(scan.find_dates("14.11.2026.5", SEM_DATES), [])
        self.assertEqual(scan.find_dates("14.11.26.3", SEM_DATES), [])

    def test_dotted_date_followed_by_a_sentence_dot_is_still_a_date(self):
        self.assertEqual(scan.find_dates("due 14.11.2026.", SEM_DATES)[0]["date"], "2026-11-14")

    def test_version_number_with_far_year_is_not_a_date_inside_the_semester(self):
        line = "The GNS3 version used in the Lab is 2.2.61."

        self.assertEqual(scan.find_dates(line, SEM_DATES), [])
        self.assertEqual(scan.find_dates(line, None)[0]["date"], "2061-02-02")

    def test_dotted_date_near_the_semester_is_kept(self):
        self.assertEqual(scan.find_dates("14.11.26", SEM_DATES)[0]["date"], "2026-11-14")

    def test_month_name_dates_are_not_range_checked(self):
        self.assertEqual(scan.find_dates("14. November 2061", SEM_DATES)[0]["date"], "2061-11-14")

    def test_install_prep_trigger_excludes_installation_headings(self):
        self.assertEqual(scan.find_triggers("GNS3 Installation Tutorial"), [])
        self.assertIn({"group": "prep", "text": "install"},
                      scan.find_triggers("install PostgreSQL 16"))
        self.assertIn({"group": "prep", "text": "installing"},
                      scan.find_triggers("installing the tools"))

    def test_due_to_is_not_a_deadline(self):
        self.assertEqual(scan.find_triggers("due to line being detected"), [])
        self.assertIn({"group": "deliverable", "text": "Submit"},
                      scan.find_triggers("Submit by due 14.11."))
        self.assertIn({"group": "deliverable", "text": "due"},
                      scan.find_triggers("due 14.11."))

    def test_pdf_title_loses_office_prefix_and_extension(self):
        self.assertEqual(scan.clean_pdf_title("Microsoft PowerPoint - Lecture 3.pptx"), "Lecture 3")
        self.assertEqual(scan.clean_pdf_title("PowerPoint Presentation - Intro"), "Intro")
        self.assertEqual(scan.clean_pdf_title("microsoft word - Notes.docx"), "Notes")
        self.assertEqual(scan.clean_pdf_title("Plain Title.pdf"), "Plain Title")
        self.assertIsNone(scan.clean_pdf_title("Microsoft Word - "))

    def test_pdf_title_from_metadata_is_cleaned_in_the_scan(self):
        _, data = self.scan_document(
            "slides.pdf", make_pdf_lines([["Body text"]], title="Microsoft PowerPoint - Intro Slides.pptx"))

        self.assertEqual(data["title"], "Intro Slides")

    def test_lecture_word_makes_a_lecture_deck_without_a_number(self):
        _, data = self.scan_document(
            "Lecture - Introduction.pdf", make_pdf_lines([["Introduction"], ["Body text"]], landscape=True))

        self.assertTrue(data["is_slide_deck"])
        self.assertIsNone(data["lecture_no"])
        self.assertTrue(data["is_lecture_deck"])

    def test_title_without_a_non_lecture_word_makes_a_lecture(self):
        _, data = self.scan_document(
            "Notes.pdf", make_pdf_lines([["Vorlesung overview"], ["Body text"]], landscape=True))

        self.assertIsNone(data["lecture_no"])
        self.assertTrue(data["is_lecture_deck"])

    def test_lecture_word_must_be_a_whole_word(self):
        _, data = self.scan_document(
            "Lectureship.pdf", make_pdf_lines([["Tutorial overview"], ["Body text"]], landscape=True))

        self.assertTrue(data["is_slide_deck"])
        self.assertFalse(data["is_lecture_deck"])

    def test_deck_without_lecture_word_or_number_is_not_a_lecture(self):
        _, data = self.scan_document(
            "tutorial.pdf", make_pdf_lines([["Tutorial overview"], ["Body text"]], landscape=True))

        self.assertFalse(data["is_lecture_deck"])

    def test_source_date_prefix_with_space_or_dash_applies_to_documents(self):
        self.assertEqual(scan.find_source_date("2026-10-08 Digital System 1 - Course Schedule.pdf",
                                               "document", None), "2026-10-08")
        self.assertEqual(scan.find_source_date("2026-10-08-slides.pdf", "document", None), "2026-10-08")
        self.assertEqual(scan.find_source_date("2026-10-08_slides.pdf", "document", None), "2026-10-08")
        self.assertIsNone(scan.find_source_date("2026-10-08x.pdf", "document", None))

    def test_source_date_prefix_is_read_from_a_real_document(self):
        _, data = self.scan_document("2026-10-08 Course Schedule.pdf",
                                     make_pdf_lines([["Schedule text here"]]))

        self.assertEqual(data["source_date"], "2026-10-08")



class ReviewRound3Tests(ScanTestCase):
    """Fixes from the third review: each has a test that fails without the fix."""

    def test_numbered_headings_are_not_dates(self):
        self.assertEqual(scan.find_dates("1.1. Download VirtualBox", SEM_DATES), [])
        self.assertEqual(scan.find_dates("2.3. Normalisierung", SEM_DATES), [])
        self.assertEqual(scan.find_dates("1.3. How do you check", SEM_DATES), [])

    def test_numbered_heading_is_not_a_date_even_with_a_context_word(self):
        self.assertEqual(scan.find_dates("14.11. Abgabe bis Freitag", SEM_DATES), [])

    def test_year_less_numeric_date_needs_context_on_its_line(self):
        self.assertEqual(scan.find_dates("Treffen 14.11.", SEM_DATES), [])
        self.assertEqual(scan.find_dates("Treffen am 14.11.", SEM_DATES)[0]["date"], "2026-11-14")
        self.assertEqual(scan.find_dates("Montag 14.11.", SEM_DATES)[0]["date"], "2026-11-14")
        self.assertEqual(scan.find_dates("Mo 14.11.", SEM_DATES)[0]["date"], "2026-11-14")
        self.assertEqual(scan.find_dates("14.11. 23:59", SEM_DATES)[0]["time"], "23:59")

    def test_dates_with_a_year_and_month_name_dates_are_unaffected(self):
        self.assertEqual(scan.find_dates("1.1.2027 Download", SEM_DATES)[0]["date"], "2027-01-01")
        self.assertEqual(scan.find_dates("14. November Download", SEM_DATES)[0]["date"], "2026-11-14")

    def test_numbered_headings_give_no_hit_in_a_document(self):
        pages = [["1.1. Download VirtualBox"], ["Abgabe bis 14.11."], ["2.3. Normalisierung"]]
        _, data = self.scan_document("lab.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual([hit["id"] for hit in data["hits"]], ["p2-h1"])
        self.assertEqual(data["hits"][0]["dates"][0]["date"], "2026-11-14")

    def test_deadlines_with_different_dates_on_different_pages_are_not_boilerplate(self):
        pages = [["Abgabe: 07.11.2026", "Filler text on every page"],
                 ["Abgabe: 14.11.2026", "Filler text on every page"],
                 ["Abgabe: 21.11.2026", "Filler text on every page"],
                 ["Abgabe: 28.11.2026", "Filler text on every page"]]
        _, data = self.scan_document("deadlines.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual(data["boilerplate"], ["Filler text on every page"])
        self.assertEqual([hit["dates"][0]["date"] for hit in data["hits"]],
                         ["2026-11-07", "2026-11-14", "2026-11-21", "2026-11-28"])

    def test_footer_with_the_same_date_on_every_page_stays_boilerplate(self):
        pages = [["Week one body", FOOTER], ["Week two body", FOOTER], ["Week three body", FOOTER]]
        _, data = self.scan_document("slides.pdf", make_pdf_lines(pages), *SEMESTER)

        # "26/27" is stripped like a page fraction, so the key is the footer without it.
        self.assertIn("IDSE WS - 03.11.2026", data["boilerplate"])
        self.assertEqual([(h["id"], h["needs_line"]) for h in data["hits"]], [("p1-h1", False)])

    def test_iso_date_is_not_a_page_number(self):
        self.assertFalse(scan.is_page_number("2026-11-20"))
        self.assertTrue(scan.is_page_number("3"))

    def test_iso_date_line_on_one_page_is_a_hit(self):
        pages = [["Week one body"], ["2026-11-20"], ["Week three body"]]
        _, data = self.scan_document("calendar.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual(data["boilerplate"], [])
        self.assertEqual(data["hits"][0]["id"], "p2-h1")
        self.assertEqual(data["hits"][0]["dates"][0]["date"], "2026-11-20")

    def test_date_ranges_give_both_dates_in_order(self):
        self.assertEqual([d["date"] for d in scan.find_dates("14.-16. November", SEM_DATES)],
                         ["2026-11-14", "2026-11-16"])
        self.assertEqual([d["date"] for d in scan.find_dates("14./15. November", SEM_DATES)],
                         ["2026-11-14", "2026-11-15"])
        self.assertEqual([d["date"] for d in scan.find_dates("Abgabe 26.-30.10.", SEM_DATES)],
                         ["2026-10-26", "2026-10-30"])
        self.assertEqual([d["date"] for d in scan.find_dates("14.-16. November 2026", SEM_DATES)],
                         ["2026-11-14", "2026-11-16"])

    def test_semester_label_before_a_date_is_not_a_range(self):
        self.assertEqual([d["date"] for d in scan.find_dates("IDSE WS 26/27 - 03.11.2026", SEM_DATES)],
                         ["2026-11-03"])

    def test_numbered_label_before_a_date_is_not_a_range(self):
        self.assertEqual([d["date"] for d in scan.find_dates("Lab 3 – 14.11.2026 23:59", SEM_DATES)],
                         ["2026-11-14"])
        self.assertEqual([d["date"] for d in scan.find_dates("Lab 1 - 14. November 2026", SEM_DATES)],
                         ["2026-11-14"])

    def test_backwards_day_range_is_not_a_range(self):
        self.assertEqual([d["date"] for d in scan.find_dates("Room 27 - 03.11.2026", SEM_DATES)],
                         ["2026-11-03"])

    def test_may_and_mai_need_a_capital_letter(self):
        self.assertEqual(scan.find_dates("you may 3 times", SEM_DATES), [])
        self.assertEqual(scan.find_dates("Abgabe 3. mai 2027", SEM_DATES), [])
        self.assertEqual(scan.find_dates("Due May 3, 2027", SEM_DATES)[0]["date"], "2027-05-03")
        self.assertEqual(scan.find_dates("Abgabe 3. Mai 2027", SEM_DATES)[0]["date"], "2027-05-03")

    def test_date_directly_after_a_letter_is_no_match(self):
        self.assertEqual(scan.find_dates("Version v1.12.", SEM_DATES), [])
        self.assertEqual(scan.find_dates("v1.12.2026", SEM_DATES), [])
        self.assertEqual(scan.find_dates("1.12.2026", SEM_DATES)[0]["date"], "2026-12-01")

    def test_ordinal_of_month_forms(self):
        self.assertEqual(scan.find_dates("14th of November 2026", SEM_DATES)[0]["date"], "2026-11-14")
        self.assertEqual(scan.find_dates("14 of Nov 2026", SEM_DATES)[0]["date"], "2026-11-14")

    def test_slash_dates_are_not_dates(self):
        self.assertEqual(scan.find_dates("14/11/2026", SEM_DATES), [])
        self.assertEqual(scan.find_dates("11/14/2026", SEM_DATES), [])

    def test_submitted_resubmission_and_registration_triggers(self):
        self.assertIn({"group": "deliverable", "text": "Submitted"},
                      scan.find_triggers("Submitted on time"))
        self.assertIn({"group": "deliverable", "text": "einreicht"},
                      scan.find_triggers("Die Datei einreicht"))
        self.assertIn({"group": "deliverable", "text": "Abgabetermin"},
                      scan.find_triggers("Abgabetermin ist Freitag"))
        self.assertIn({"group": "admin", "text": "Anmeldung"}, scan.find_triggers("Anmeldung offen"))

    def test_view_file_is_written_next_to_the_json_in_the_documented_format(self):
        pages = [["Normalisation exercises overview"],
                 ["Submit your solution by 14.11.2026 23:59 via ILIAS."],
                 ["Closing remarks for the week"]]
        source = self.write_input("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))
        converted = self.convert(source)
        out = os.path.join(self.out, "IDSE_L05.json")

        result = self.run_scan(converted, "--source", source, "--kind", "document", "--out", out,
                               *SEMESTER)

        self.assertEqual(result.returncode, 0, result.stderr)
        view_path = os.path.join(self.out, "IDSE_L05.txt")
        self.assertIn(f"view={view_path} file={out}", result.stdout)
        with open(view_path, encoding="utf-8") as handle:
            view = handle.read()
        lines = view.split("\n")
        self.assertEqual(lines[0], "source: IDSE_L05.pdf   pages: 3   image pages to read: 1, 3   "
                                   "lecture deck: yes (lecture 5)")
        self.assertEqual(lines[1], "hits needing a line: 1   hints: 0   "
                                   "(write one hit line per [hit …]; [hint …] lines are optional)")
        self.assertEqual(lines[2], "")
        page2 = lines.index("=== page 2 ===")
        self.assertEqual(lines[page2 + 1], "Submit your solution by 14.11.2026 23:59 via ILIAS.")
        self.assertEqual(lines[page2 + 2],
                         "[hit p2-h1] dates: 2026-11-14 23:59 | triggers: deliverable:Submit "
                         "| headings: - | Submit your solution by 14.11.2026 23:59 via ILIAS.")
        self.assertEqual(lines[page2 + 3], "")
        self.assertIn("=== page 3 (vision: read this page as an image) ===", lines)

    def test_view_marks_ambiguous_dates_and_lecture_without_number(self):
        scan_data = {
            "source": "Lecture - Introduction.pdf", "pages_total": 2, "vision_pages": [2],
            "vision_read": [2], "vision_skipped": [],
            "is_lecture_deck": True, "lecture_no": None,
            "pages": [{"page": 1, "chars": 50, "vision": False, "text": "Body text"},
                      {"page": 2, "chars": 0, "vision": True, "text": ""}],
            "hits": [{"id": "p1-h1", "page": 1, "line": "Abgabe bis 14.07.",
                      "dates": [{"text": "14.07.", "date": None, "time": None,
                                 "year_inferred": False, "ambiguous": True}],
                      "triggers": [{"group": "deliverable", "text": "Abgabe"}],
                      "headings": [], "needs_line": False}],
        }

        view = scan.render_view(scan_data)

        self.assertIn("lecture deck: yes (no number)", view.split("\n")[0])
        self.assertIn("[hint p1-h1] dates: ?(14.07.) | triggers: deliverable:Abgabe | headings: - "
                      "| Abgabe bis 14.07.", view)
        self.assertIn("hits needing a line: 0   hints: 1", view)
        self.assertIn("=== page 2 (vision: read this page as an image) ===", view)
        self.assertTrue(view.endswith("\n"))

    def test_out_path_ending_in_txt_is_usage_error(self):
        source = self.write_input("notes.md", "# Notes\n")

        result = self.run_scan(source, "--source", source, "--kind", "message",
                               "--out", os.path.join(self.out, "scan.txt"))

        self.assertEqual(result.returncode, 2)



class PageTokenBoilerplateTests(ScanTestCase):
    """Page-number tokens do not stop a date or trigger line from being boilerplate."""

    def test_footer_differing_only_by_page_number_is_boilerplate(self):
        pages = [["Week one body", "IDSE WS 26/27 - 03.11.2026 - 7"],
                 ["Week two body", "IDSE WS 26/27 - 03.11.2026 - 8"],
                 ["Week three body", "IDSE WS 26/27 - 03.11.2026 - 9"],
                 ["Week four body", "IDSE WS 26/27 - 03.11.2026 - 10"]]
        _, data = self.scan_document("slides.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertTrue(any(key.startswith("IDSE WS") for key in data["boilerplate"]), data["boilerplate"])
        self.assertEqual([(h["id"], h["needs_line"]) for h in data["hits"]], [("p1-h1", False)])

    def test_abgabe_lines_with_different_dates_stay_separate(self):
        pages = [["Abgabe: 07.11.2026", "Filler body"],
                 ["Abgabe: 14.11.2026", "Filler body"],
                 ["Other body", "Filler body"],
                 ["Other body two", "Filler body"]]
        _, data = self.scan_document("deadlines.pdf", make_pdf_lines(pages), *SEMESTER)

        self.assertEqual(data["boilerplate"], ["Filler body"])
        self.assertEqual([(hit["id"], hit["dates"][0]["date"]) for hit in data["hits"]],
                         [("p1-h1", "2026-11-07"), ("p2-h1", "2026-11-14")])

    def test_page_tokens_are_removed_but_date_digits_are_not(self):
        strip = scan._strip_page_tokens
        self.assertEqual(strip("IDSE WS 26/27 - 03.11.2026 - 7"), "IDSE WS - 03.11.2026 -")
        self.assertEqual(strip("Page 3 of 12 Abgabe 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("Seite 4 Abgabe 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("p. 5 Abgabe 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("S. 6 Abgabe 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("Abgabe 3 / 12 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("7 Abgabe 14.11.2026"), "Abgabe 14.11.2026")
        self.assertEqual(strip("14 Nov Abgabe"), "14 Nov Abgabe")
        self.assertEqual(strip("Abgabe 14/11/2026"), "Abgabe 14/11/2026")
        self.assertEqual(strip("Lab 2 Abgabe 14.11."), "Lab 2 Abgabe 14.11.")



class ImagePageSelectionTests(ScanTestCase):
    """Plan section 1: lecture decks read at most 10 image pages, other documents 20, spread out."""

    def test_selection_spreads_pages_and_keeps_first_and_last(self):
        self.assertEqual(scan.select_vision_read(list(range(1, 42)), True),
                         [1, 5, 10, 14, 19, 23, 28, 32, 37, 41])
        self.assertEqual(scan.select_vision_read([3, 7], True), [3, 7])

    def test_lecture_deck_with_41_image_pages_reads_10_spread_pages(self):
        pages = [[] for _ in range(41)]
        _, data = self.scan_document("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))

        self.assertTrue(data["is_lecture_deck"])
        self.assertEqual(data["vision_pages"], list(range(1, 42)))
        self.assertEqual(data["vision_read"], [1, 5, 10, 14, 19, 23, 28, 32, 37, 41])
        self.assertEqual(data["vision_skipped"], [n for n in range(1, 42)
                                                   if n not in data["vision_read"]])
        self.assertEqual(len(data["vision_skipped"]), 31)

    def test_view_marks_read_and_not_sampled_image_pages(self):
        pages = [[] for _ in range(41)]
        source = self.write_input("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))
        converted = self.convert(source)
        out = os.path.join(self.out, "IDSE_L05.json")

        result = self.run_scan(converted, "--source", source, "--kind", "document", "--out", out,
                               *SEMESTER)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("vision_read=10 ", result.stdout)
        with open(os.path.join(self.out, "IDSE_L05.txt"), encoding="utf-8") as handle:
            view = handle.read()
        self.assertIn("image pages to read: 1, 5, 10, 14, 19, 23, 28, 32, 37, 41   "
                      "(not sampled: 31)   lecture deck: yes (lecture 5)", view)
        self.assertIn("=== page 5 (vision: read this page as an image) ===", view)
        self.assertIn("=== page 2 (image, not sampled) ===", view)

    def test_other_document_with_25_image_pages_reads_20(self):
        pages = [[] for _ in range(25)]
        _, data = self.scan_document("Scan.pdf", make_pdf_lines(pages))

        self.assertFalse(data["is_lecture_deck"])
        self.assertEqual(len(data["vision_read"]), 20)
        self.assertEqual(data["vision_read"][0], 1)
        self.assertEqual(data["vision_read"][-1], 25)
        self.assertEqual(len(data["vision_skipped"]), 5)
        self.assertEqual(sorted(data["vision_read"] + data["vision_skipped"]), list(range(1, 26)))

    def test_text_is_extracted_for_every_page_even_when_not_sampled(self):
        # Each page gets different words, so the lines are not boilerplate once digits are normalised.
        pages = [[f"Body text number {'a' * n} with enough extra words to pass the threshold"]
                 for n in range(1, 42)]
        _, data = self.scan_document("IDSE_L05.pdf", make_pdf_lines(pages, landscape=True))

        self.assertEqual(data["vision_pages"], [])
        self.assertEqual(len(data["pages"]), 41)
        self.assertEqual(data["vision_read"], [])


class EffortTests(ScanTestCase):
    """Plan section 2: effort is <1h, hours or days for a document; None for a lecture deck."""

    def test_effort_rules(self):
        effort = scan.estimate_effort
        self.assertEqual(effort(True, 1, 2, "x"), "<1h")
        self.assertEqual(effort(True, 2, 3, "x"), "<1h")
        self.assertEqual(effort(True, 3, 3, "x"), "hours")
        self.assertEqual(effort(True, 5, 4, "x"), "hours")
        self.assertEqual(effort(True, 10, 42, "x"), "hours")       # Lab 1.2 Docker: 10 pages, 42 tasks
        self.assertEqual(effort(True, 5, 23, "project"), "hours")   # pages below 12
        self.assertEqual(effort(True, 12, 0, "x"), "hours")         # pure page count is not enough
        self.assertEqual(effort(True, 15, 0, "x"), "hours")
        self.assertEqual(effort(True, 12, 25, "x"), "days")
        self.assertEqual(effort(True, 12, 3, "Final project report"), "days")
        self.assertEqual(effort(True, 11, 30, "project"), "hours")
        self.assertEqual(effort(False, 1, 0, "x"), None)            # not applicable

    def test_five_page_sheet_with_numbered_tasks_is_hours(self):
        pages = [["Lab Assignment 01 overview", "1.1. Configure the first network segment"],
                 ["Body text on the second page here please", "1.2. Configure the second network segment"],
                 ["Body text on the third page for the sheet", "Task 3 explain the routing table"],
                 ["Body text on the fourth page for the sheet", "Aufgabe 4 Konfiguriere den Router"],
                 ["Last page body text here okay", "1. Summarise your results briefly"]]
        _, data = self.scan_document("Lab Assignment 01.pdf", make_pdf_lines(pages))

        self.assertEqual(data["pages_total"], 5)
        self.assertEqual(data["tasks"], 5)
        self.assertEqual(data["effort"], "hours")

    def test_one_page_sheet_is_under_an_hour(self):
        pages = [["Quick check", "1.1. Ping the gateway", "1.2 Trace the route"]]
        _, data = self.scan_document("Quick.pdf", make_pdf_lines(pages))

        self.assertEqual(data["tasks"], 2)
        self.assertEqual(data["effort"], "<1h")

    def test_table_of_contents_lines_are_not_tasks(self):
        pages = [["Contents", "1.1 Introduction ........ 3", "1.2 Setup ........ 4"]]
        _, data = self.scan_document("Toc.pdf", make_pdf_lines(pages))

        self.assertEqual(data["tasks"], 0)
        self.assertEqual(data["effort"], "<1h")

    def test_effort_is_null_for_images_and_messages_but_set_for_exercise_decks(self):
        _, slides = self.scan_document("Lab 2 slides.pdf", make_pdf_lines([["1.1. Slide task"]], landscape=True))
        _, message = self.scan_document("note.md", "1.1. Do this\n1.2. Do that\n", kind="message")
        source = self.write_input("screenshot.png", b"\x89PNG\r\n\x1a\n")
        out = os.path.join(self.out, "shot.json")
        self.assertEqual(self.run_scan("--source", source, "--kind", "image", "--out", out).returncode, 0)
        with open(out, encoding="utf-8") as handle:
            image = json.load(handle)

        self.assertEqual(slides["effort"], "<1h")  # a non-lecture slide deck (exercise sheet) gets an effort
        self.assertIsNone(message["effort"])
        self.assertIsNone(image["effort"])

    def test_docx_document_gets_an_effort(self):
        _, data = self.scan_document("week3.docx", make_docx("1.1. Do the first part. 1.2. Do the second part."))

        self.assertEqual(data["effort"], "<1h")

    def test_lecture_deck_has_no_effort(self):
        _, data = self.scan_document("IDSE_L05.pdf", make_pdf_lines([["1.1. Slide task"]], landscape=True))

        self.assertIsNone(data["effort"])

    def test_a_date_at_the_start_of_a_line_is_not_a_task(self):
        self.assertFalse(scan.is_task_line("14. November Abgabe ist am Freitag"))
        self.assertFalse(scan.is_task_line("14. November"))
        self.assertFalse(scan.is_task_line("1.1.2026 Vorlesung"))
        self.assertTrue(scan.is_task_line("1.1. Download the tool"))

    def test_identical_normalised_task_lines_count_once(self):
        pages = [["1.1. Download the tool", "1.2. Download the tool", "2.1. Build it now",
                  "14. November Abgabe ist am Freitag"]]
        _, data = self.scan_document("tasks.pdf", make_pdf_lines(pages))

        self.assertEqual(data["tasks"], 2)

    def test_task_line_patterns(self):
        for line in ["1.1. Configure", "2.3 Normalisierung", "Task 3 do it", "Aufgabe 2 x",
                     "Frage 4 wie?", "Question 5 why", "2) Foo", "3. Bar"]:
            self.assertTrue(scan.is_task_line(line), line)
        for line in ["Lab 2 overview", "1.1 Intro ........ 3", "Body text"]:
            self.assertFalse(scan.is_task_line(line), line)


class LectureDefaultTests(ScanTestCase):
    """Plan section 2: a slide deck is a lecture unless its name or title has a non-lecture word."""

    def test_lab_or_exercise_names_are_not_lectures(self):
        for name in ["Lab Assignment 01.pdf", "Exercise 3.pdf", "Tutorial.pdf", "Klausur 2025.pdf"]:
            _, data = self.scan_document(name, make_pdf_lines([["Slide body text"]], landscape=True))
            self.assertTrue(data["is_slide_deck"], name)
            self.assertFalse(data["is_lecture_deck"], name)
            self.assertIsNone(data["lecture_no"], name)

    def test_non_lecture_word_in_the_title_is_not_a_lecture(self):
        _, data = self.scan_document(
            "Notes.pdf", make_pdf_lines([["Tutorial overview"], ["Body text"]], landscape=True))

        self.assertFalse(data["is_lecture_deck"])

    def test_words_must_be_whole_words(self):
        _, data = self.scan_document("Labyrinth.pdf", make_pdf_lines([["Slide body text"]], landscape=True))

        self.assertTrue(data["is_lecture_deck"])

    def test_portrait_document_is_never_a_lecture(self):
        _, data = self.scan_document("ITESD_04_DesignUML.pdf", make_pdf_lines([["Body text"]]))

        self.assertFalse(data["is_slide_deck"])
        self.assertFalse(data["is_lecture_deck"])
        self.assertIsNone(data["lecture_no"])

    def test_numbered_file_name_gives_the_lecture_number(self):
        _, data = self.scan_document("ITESD_04_DesignUML.pdf",
                                     make_pdf_lines([["Slide body text"]], landscape=True))

        self.assertTrue(data["is_lecture_deck"])
        self.assertEqual(data["lecture_no"], 4)

    def test_lecture_number_from_name_pattern(self):
        self.assertEqual(scan.lecture_no_from_name("ITESD_04_DesignUML.pdf"), 4)
        self.assertEqual(scan.lecture_no_from_name("ITESD_00_DesignUML.pdf"), 0)
        self.assertEqual(scan.lecture_no_from_name("Notes_1.pdf"), 1)
        self.assertIsNone(scan.lecture_no_from_name("MESUML_Exercise_02_01.pdf"))
        self.assertIsNone(scan.lecture_no_from_name("Lab01.pdf"))


class NeedsLineTests(ScanTestCase):
    """Plan section 3: only hits with a usable date need a line; the others are hints."""

    def test_hits_without_a_usable_date_are_hints(self):
        pages = [["Install PostgreSQL 16 on your machine"],
                 ["Abgabe bis 14.07. ohne Jahr"],
                 ["Abgabe bis 14.11. please"]]
        _, data = self.scan_document("sheet.pdf", make_pdf_lines(pages), *SEMESTER)

        needs = {hit["id"]: hit["needs_line"] for hit in data["hits"]}
        self.assertEqual(needs, {"p1-h1": False, "p2-h1": False, "p3-h1": True})
        self.assertEqual(data["hits"][1]["dates"][0]["ambiguous"], True)

    def test_bare_date_lines_are_hints(self):
        pages = [["20.10.25"], ["Mon 12.10."], ["12.10.2026 Lecture 1 Introduction to networks"]]
        _, data = self.scan_document("schedule.pdf", make_pdf_lines(pages), *SEMESTER)

        needs = {hit["id"]: hit["needs_line"] for hit in data["hits"]}
        self.assertEqual(needs, {"p1-h1": False, "p2-h1": False, "p3-h1": True})

    def test_needs_line_rule_for_bare_dates_and_schedule_rows(self):
        date_only = scan.find_dates("20.10.25", SEM_DATES)
        self.assertFalse(scan.needs_line_for("20.10.25", date_only, [], []))
        weekday = scan.find_dates("Mon 12.10.", SEM_DATES)
        self.assertFalse(scan.needs_line_for("Mon 12.10.", weekday, [], []))
        row = scan.find_dates("12.10.2026 Introduction to computer networks today", SEM_DATES)
        self.assertTrue(scan.needs_line_for("12.10.2026 Introduction to computer networks today", row, [], []))

    def test_summary_counts_needs_line_hits_and_hints_separately(self):
        pages = [["Install PostgreSQL 16 on your machine"],
                 ["Abgabe bis 14.07. ohne Jahr"],
                 ["Abgabe bis 14.11. please"]]
        source = self.write_input("sheet.pdf", make_pdf_lines(pages))
        converted = self.convert(source)
        out = os.path.join(self.out, "sheet.json")

        result = self.run_scan(converted, "--source", source, "--kind", "document", "--out", out,
                               *SEMESTER)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("vision_pages=3 vision_read=3 effort=hours hits=1 hints=2 ", result.stdout)
        with open(os.path.join(self.out, "sheet.txt"), encoding="utf-8") as handle:
            view = handle.read()
        self.assertIn("hits needing a line: 1   hints: 2", view)
        self.assertIn("[hint p1-h1]", view)
        self.assertIn("[hint p2-h1]", view)
        self.assertIn("[hit p3-h1]", view)



class AngleBracketFooterTests(ScanTestCase):
    """A footer such as "Name 20.10.25 < 2 >" differs from page to page only by its page number."""

    def test_angle_bracket_page_number_is_removed_from_the_footer_key(self):
        self.assertEqual(scan._exact_key("Prof. Dr. Stefan Henkler     20.10.25 < 2 >"),
                         "Prof. Dr. Stefan Henkler 20.10.25")

    def test_footer_with_angle_bracket_page_numbers_is_boilerplate(self):
        pages = [["Body one"] + ["Prof. Dr. Stefan Henkler 20.10.25"],
                 ["Body two", "Prof. Dr. Stefan Henkler 20.10.25 < 2 >"],
                 ["Body three", "Prof. Dr. Stefan Henkler 20.10.25 < 3 >"],
                 ["Body four", "Prof. Dr. Stefan Henkler 20.10.25 < 4 >"]]
        _, data = self.scan_document("behaviour.pdf", make_pdf_lines(pages), *SEMESTER)

        # The footer's first copy is a hit: the name and the date make a line that needs a reader decision.
        self.assertEqual([(h["id"], h["needs_line"]) for h in data["hits"]], [("p1-h1", True)])
        self.assertTrue(any(key.startswith("Prof. Dr. Stefan Henkler") for key in data["boilerplate"]))


if __name__ == "__main__":
    unittest.main()
