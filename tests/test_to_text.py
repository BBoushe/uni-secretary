"""Tests for scripts/to_text.sh.

Three kinds of test:
- Real-tool tests run poppler (pdfinfo, pdftotext) and markitdown on real files
  built in the test. They are skipped only when the tool is not installed.
- Missing-tool tests run the script with a PATH that contains only the shell
  utilities, so the tool under test is absent. They always run.
- Stub tests replace pdfinfo and pdftotext with shell scripts to exercise
  failure paths that real poppler cannot produce on demand. They always run.
"""

import io
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
import zipfile

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "to_text.sh")

SYSTEM_PATH = "/usr/bin:/bin"
# Shell utilities to_text.sh needs. The PDF and markitdown tools are added per test.
BASE_TOOLS = ("bash", "sh", "env", "dirname", "basename", "mkdir", "mktemp", "wc",
              "tr", "awk", "cp", "mv", "rm", "printf", "cat")
MARKITDOWN_HINT = "pipx install 'markitdown[docx,pptx,xlsx]'"


def write_executable(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_bin(directory, extra_tools=()):
    """Directory holding symlinks to the shell utilities and to extra_tools only.

    Used as PATH for missing-tool tests: any tool not listed here is absent.
    """
    os.makedirs(directory, exist_ok=True)
    for name in BASE_TOOLS + tuple(extra_tools):
        target = shutil.which(name)
        if target is None:
            raise RuntimeError(f"test setup needs '{name}' on the system PATH")
        link = os.path.join(directory, name)
        if not os.path.lexists(link):
            os.symlink(target, link)
    return directory


def make_pdf(page_texts):
    """Build a valid PDF with one page per entry. An empty entry is a blank page.

    Text must be plain ASCII without parentheses or backslashes.
    """
    count = len(page_texts)
    kids = " ".join(f"{4 + 2 * index} 0 R" for index in range(count))
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode("ascii"),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for index, text in enumerate(page_texts):
        page_no, content_no = 4 + 2 * index, 5 + 2 * index
        objects[page_no] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] "
            f"/Contents {content_no} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode("ascii")
        body = f"BT /F1 18 Tf 20 100 Td ({text}) Tj ET".encode("ascii") if text else b""
        objects[content_no] = b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream"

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
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % size
    out += b"startxref\n%d\n%%%%EOF\n" % xref_at
    return bytes(out)


# --- minimal Office Open XML files, built in code -------------------------

XML_HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
CONTENT_TYPES_HEAD = (
    XML_HEADER
    + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    + '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    + '<Default Extension="xml" ContentType="application/xml"/>'
)
RELS_HEAD = (
    XML_HEADER
    + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
)


def root_rels(target):
    return (RELS_HEAD
            + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            + f'Target="{target}"/></Relationships>')


def zip_bytes(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts:
            archive.writestr(name, data)
    return buffer.getvalue()


def make_docx(text):
    document = (
        XML_HEADER
        + '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'
    )
    content_types = (
        CONTENT_TYPES_HEAD
        + '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        + "</Types>"
    )
    return zip_bytes([
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels("word/document.xml")),
        ("word/document.xml", document),
    ])


def make_pptx(text):
    presentation = (
        XML_HEADER
        + '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        + 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        + 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        + '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
        + '<p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    )
    presentation_rels = (
        RELS_HEAD
        + '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
        + 'Target="slides/slide1.xml"/></Relationships>'
    )
    slide = (
        XML_HEADER
        + '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        + 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        + 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:spTree>'
        + '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        + '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        + '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></a:xfrm>'
        + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        + f'<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>'
        + "</p:spTree></p:cSld></p:sld>"
    )
    content_types = (
        CONTENT_TYPES_HEAD
        + '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        + '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        + "</Types>"
    )
    return zip_bytes([
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels("ppt/presentation.xml")),
        ("ppt/presentation.xml", presentation),
        ("ppt/_rels/presentation.xml.rels", presentation_rels),
        ("ppt/slides/slide1.xml", slide),
    ])


def make_xlsx(text):
    workbook = (
        XML_HEADER
        + '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        + 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        + '<sheets><sheet name="Deadlines" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    workbook_rels = (
        RELS_HEAD
        + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        + 'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    sheet = (
        XML_HEADER
        + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + f'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{text}</t></is></c></row></sheetData></worksheet>'
    )
    content_types = (
        CONTENT_TYPES_HEAD
        + '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        + "</Types>"
    )
    return zip_bytes([
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels("xl/workbook.xml")),
        ("xl/workbook.xml", workbook),
        ("xl/_rels/workbook.xml.rels", workbook_rels),
        ("xl/worksheets/sheet1.xml", sheet),
    ])


class ToTextTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-totext-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.inbox = os.path.join(self.tmp, "in")
        self.outdir = os.path.join(self.tmp, "out")
        os.makedirs(self.inbox)

    def run_script(self, *args, path=None, env=None):
        run_env = dict(os.environ if env is None else env)
        if path is not None:
            run_env["PATH"] = path
        return subprocess.run(
            [SCRIPT, *args], capture_output=True, text=True, env=run_env,
        )

    def write_input(self, name, data):
        path = os.path.join(self.inbox, name)
        mode = "w" if isinstance(data, str) else "wb"
        with open(path, mode, **({"encoding": "utf-8"} if mode == "w" else {})) as handle:
            handle.write(data)
        return path

    def read_output(self, name):
        with open(os.path.join(self.outdir, name), encoding="utf-8") as handle:
            return handle.read()


class TextCopyTests(ToTextTestCase):

    def test_txt_is_copied_and_char_count_reported(self):
        text = "Essay deadline moved to 21.11. Grüße!\n"
        source = self.write_input("2026-11-02_ilias_awe.txt", text)

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"chars={len(text)}", result.stdout)
        self.assertEqual(self.read_output("2026-11-02_ilias_awe.txt"), text)

    def test_md_and_eml_are_copied(self):
        for name in ("notes.md", "mail.eml"):
            with self.subTest(name=name):
                source = self.write_input(name, "hello\n")
                result = self.run_script(source, self.outdir)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(os.path.exists(os.path.join(self.outdir, name)))

    def test_char_count_does_not_depend_on_the_locale(self):
        text = "Grüße!\n"
        source = self.write_input("umlaut.txt", text)
        env = dict(os.environ, LANG="C", LC_ALL="C")

        result = self.run_script(source, self.outdir, env=env)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"chars={len(text)}", result.stdout)  # 7 characters, 9 bytes
        self.assertNotIn("chars=9", result.stdout)

    def test_empty_text_is_not_an_error(self):
        source = self.write_input("empty.txt", "")

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("chars=0", result.stdout)

    def test_output_dir_is_created(self):
        source = self.write_input("a.txt", "x")
        nested = os.path.join(self.outdir, "run-1", "text")

        self.assertEqual(self.run_script(source, nested).returncode, 0)
        self.assertTrue(os.path.isdir(nested))

    def test_never_writes_into_the_input_folder(self):
        source = self.write_input("a.txt", "x")

        result = self.run_script(source, self.inbox)

        self.assertEqual(result.returncode, 2)
        self.assertEqual(sorted(os.listdir(self.inbox)), ["a.txt"])

    def test_never_writes_into_a_subfolder_of_the_input_folder(self):
        source = self.write_input("a.txt", "x")
        nested = os.path.join(self.inbox, "text")

        result = self.run_script(source, nested)

        self.assertEqual(result.returncode, 2)
        self.assertFalse(os.path.exists(nested))


class ImageTests(ToTextTestCase):

    def test_image_gives_vision_marker_and_writes_nothing(self):
        source = self.write_input("screenshot.png", b"\x89PNG\r\n\x1a\n")

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "vision=required")
        self.assertEqual(os.listdir(self.outdir), [])
        self.assertEqual(os.listdir(self.inbox), ["screenshot.png"])

    def test_uppercase_extensions_are_recognised(self):
        source = self.write_input("IMG_0001.HEIC", b"")

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.stdout.strip(), "vision=required")

    def test_webp_gives_vision_marker_and_writes_nothing(self):
        source = self.write_input("diagram.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ")

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "vision=required")
        self.assertEqual(os.listdir(self.outdir), [])


class UsageTests(ToTextTestCase):

    def test_wrong_argument_count_is_usage_error(self):
        self.assertEqual(self.run_script().returncode, 2)

    def test_unsupported_extension_is_usage_error(self):
        source = self.write_input("data.csv", "a,b\n")

        self.assertEqual(self.run_script(source, self.outdir).returncode, 2)

    def test_missing_input_is_usage_error(self):
        self.assertEqual(self.run_script(os.path.join(self.inbox, "nope.pdf"), self.outdir).returncode, 2)


class MissingToolTests(ToTextTestCase):
    """The tool is absent from PATH for these runs. They always run."""

    def test_missing_markitdown_exits_3_with_hint(self):
        source = self.write_input("slides.pptx", b"")
        bin_dir = make_bin(os.path.join(self.tmp, "bin"))

        result = self.run_script(source, self.outdir, path=bin_dir)

        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("'markitdown' not found", result.stderr)
        self.assertIn(MARKITDOWN_HINT, result.stderr)

    def test_missing_pdfinfo_exits_3_with_hint(self):
        source = self.write_input("slides.pdf", b"")
        bin_dir = make_bin(os.path.join(self.tmp, "bin"))

        result = self.run_script(source, self.outdir, path=bin_dir)

        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("'pdfinfo' not found", result.stderr)
        self.assertIn("brew install poppler", result.stderr)

    def test_missing_pdftotext_exits_3_with_hint(self):
        source = self.write_input("slides.pdf", b"")
        bin_dir = make_bin(os.path.join(self.tmp, "bin"), extra_tools=("pdfinfo",))

        result = self.run_script(source, self.outdir, path=bin_dir)

        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("'pdftotext' not found", result.stderr)
        self.assertIn("brew install poppler", result.stderr)


class PdfStubTests(ToTextTestCase):
    """PDF failure paths against stub poppler tools (real poppler cannot be made to fail on demand)."""

    def setUp(self):
        super().setUp()
        self.stub_dir = os.path.join(self.tmp, "stubs")
        os.makedirs(self.stub_dir)
        write_executable(os.path.join(self.stub_dir, "pdfinfo"),
                         "#!/bin/sh\necho 'Title: stub'\necho 'Pages:          3'\n")
        write_executable(os.path.join(self.stub_dir, "pdftotext"),
                         "#!/bin/sh\n"
                         "page=1\n"
                         "while [ $# -gt 0 ]; do\n"
                         "  case \"$1\" in -f) page=\"$2\"; shift ;; esac\n"
                         "  shift\n"
                         "done\n"
                         "if [ \"$page\" = 2 ]; then echo ''; else echo \"text of page $page\"; fi\n")
        self.source = self.write_input("IDSE_L05.pdf", b"")
        self.path = f"{self.stub_dir}:{SYSTEM_PATH}"

    def use_pdftotext(self, script_body):
        write_executable(os.path.join(self.stub_dir, "pdftotext"), "#!/bin/sh\n" + script_body)

    def test_each_page_gets_a_marker_and_a_char_count(self):
        result = self.run_script(self.source, self.outdir, path=self.path)

        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [line for line in result.stdout.splitlines() if line.startswith("page=")]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("page=1 chars="))
        self.assertEqual(lines[1], "page=2 chars=0")  # blank page: no error
        content = self.read_output("IDSE_L05.pdf.txt")
        for number in (1, 2, 3):
            self.assertIn(f"=== page {number} ===", content)
        self.assertIn("text of page 1", content)

    def test_pdftotext_failure_mid_loop_leaves_no_output(self):
        self.use_pdftotext(
            "page=1\n"
            "while [ $# -gt 0 ]; do\n"
            "  case \"$1\" in -f) page=\"$2\"; shift ;; esac\n"
            "  shift\n"
            "done\n"
            "if [ \"$page\" = 2 ]; then echo 'Syntax Error' >&2; exit 1; fi\n"
            "echo \"text of page $page\"\n"
        )

        result = self.run_script(self.source, self.outdir, path=self.path)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("pdftotext failed on page 2", result.stderr)
        self.assertEqual(os.listdir(self.outdir), [])

    def test_broken_pdfinfo_is_reported(self):
        write_executable(os.path.join(self.stub_dir, "pdfinfo"),
                         "#!/bin/sh\necho 'Syntax Error: broken' >&2\nexit 1\n")

        result = self.run_script(self.source, self.outdir, path=self.path)

        self.assertEqual(result.returncode, 1)
        self.assertIn("pdfinfo failed", result.stderr)

    def test_pdf_and_txt_with_the_same_stem_do_not_collide(self):
        twin = self.write_input("IDSE_L05.txt", "plain text twin\n")

        self.assertEqual(self.run_script(self.source, self.outdir, path=self.path).returncode, 0)
        self.assertEqual(self.run_script(twin, self.outdir, path=self.path).returncode, 0)

        self.assertEqual(sorted(os.listdir(self.outdir)), ["IDSE_L05.pdf.txt", "IDSE_L05.txt"])


@unittest.skipUnless(shutil.which("pdfinfo") and shutil.which("pdftotext"),
                     "poppler (pdfinfo and pdftotext) is not installed")
class RealPdfTests(ToTextTestCase):
    """Real poppler on real PDFs built in the test."""

    LECTURE_PAGES = ["Slide one alpha", "Slide two beta", "Slide three gamma"]

    def page_sections(self, content):
        """Map page number -> text, from the '=== page N ===' markers."""
        parts = re.split(r"=== page (\d+) ===\n", content)
        return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}

    def test_three_pages_get_markers_counts_and_their_own_text(self):
        source = self.write_input("IDSE_L05.pdf", make_pdf(self.LECTURE_PAGES))

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        page_lines = re.findall(r"^page=(\d+) chars=(\d+)$", result.stdout, re.MULTILINE)
        self.assertEqual([number for number, _ in page_lines], ["1", "2", "3"])
        for _, chars in page_lines:
            self.assertGreater(int(chars), 0)

        sections = self.page_sections(self.read_output("IDSE_L05.pdf.txt"))
        self.assertEqual(sorted(sections), [1, 2, 3])
        self.assertIn("Slide one alpha", sections[1])
        self.assertIn("Slide two beta", sections[2])
        self.assertIn("Slide three gamma", sections[3])
        self.assertNotIn("beta", sections[1])

    def test_page_count_matches_pdfinfo(self):
        source = self.write_input("IDSE_L05.pdf", make_pdf(self.LECTURE_PAGES))

        info = subprocess.run([shutil.which("pdfinfo"), source],
                              capture_output=True, text=True, check=True).stdout
        pages = int(re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE).group(1))

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pages, 3)
        self.assertEqual(len(re.findall(r"^page=\d+ chars=\d+$", result.stdout, re.MULTILINE)), pages)
        self.assertEqual(len(re.findall(r"^=== page \d+ ===$", self.read_output("IDSE_L05.pdf.txt"),
                                        re.MULTILINE)), pages)

    def test_blank_page_reports_zero_chars_without_error(self):
        source = self.write_input("blank-middle.pdf",
                                  make_pdf(["Slide one alpha", "", "Slide three gamma"]))

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("page=2 chars=0", result.stdout)
        sections = self.page_sections(self.read_output("blank-middle.pdf.txt"))
        self.assertEqual(sections[2].strip(), "")
        self.assertIn("Slide three gamma", sections[3])

    def test_pdf_and_txt_with_the_same_stem_both_survive(self):
        pdf = self.write_input("IDSE_L05.pdf", make_pdf(["Slide one alpha"]))
        twin = self.write_input("IDSE_L05.txt", "plain text twin\n")

        self.assertEqual(self.run_script(pdf, self.outdir).returncode, 0)
        self.assertEqual(self.run_script(twin, self.outdir).returncode, 0)

        self.assertEqual(sorted(os.listdir(self.outdir)), ["IDSE_L05.pdf.txt", "IDSE_L05.txt"])
        self.assertIn("Slide one alpha", self.read_output("IDSE_L05.pdf.txt"))
        self.assertEqual(self.read_output("IDSE_L05.txt"), "plain text twin\n")


@unittest.skipUnless(shutil.which("markitdown"), "markitdown is not installed")
class RealMarkitdownTests(ToTextTestCase):
    """Real markitdown on minimal Office files built in the test."""

    PHRASE = "Assignment three due Friday"

    def assert_converted(self, name, data):
        source = self.write_input(name, data)

        result = self.run_script(source, self.outdir)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        chars = int(re.search(r"chars=(\d+)", result.stdout).group(1))
        self.assertGreater(chars, 0)
        output = self.read_output(f"{name}.md")
        self.assertIn(self.PHRASE, output)
        return output

    def test_docx_text_is_extracted(self):
        self.assert_converted("week3.docx", make_docx(self.PHRASE))

    def test_pptx_text_is_extracted(self):
        self.assert_converted("week3.pptx", make_pptx(self.PHRASE))

    def test_xlsx_text_is_extracted(self):
        self.assert_converted("week3.xlsx", make_xlsx(self.PHRASE))


if __name__ == "__main__":
    unittest.main()
