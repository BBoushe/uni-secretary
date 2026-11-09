"""Tests for scripts/render_description.py: the exact layout of render(op) (about first,
no summary or topics lines), the sub-task form, and the script's rewrite, idempotence
and exit codes."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(PLUGIN_ROOT, "scripts")
SCRIPT = os.path.join(SCRIPTS_DIR, "render_description.py")
sys.path.insert(0, SCRIPTS_DIR)

from render_description import render  # noqa: E402

FULL_OP = {
    "op": "create",
    "key": "IDSE-LAB-04",
    "uuid": "8f3a-0001",
    "content": "Do Lab 4: ER modelling",
    "about": "Model the library schema as an ER diagram; needs the lab template",
    "source": "IDSE_L05.pdf p.31",
    "due": "2026-11-09T23:59",
    "channel": "ILIAS",
    "created_on": "2026-10-28",
    "status": "pending",
    "semester": "s1_w2026",
    "priority": "p1",
}

FULL_TEXT = """Model the library schema as an ER diagram; needs the lab template
📄 IDSE_L05.pdf p.31 · 🕐 2026-11-09 23:59 · ILIAS

key: IDSE-LAB-04
source: IDSE_L05.pdf p.31
---
2026-10-28: created (source: IDSE_L05.pdf p.31)"""

MINIMAL_OP = {
    "op": "create",
    "key": "IDSE-HW-03",
    "about": "Upload the PDF",
    "source": "x.pdf p.2",
    "created_on": "undated",
}

MINIMAL_TEXT = """Upload the PDF
📄 x.pdf p.2

key: IDSE-HW-03
source: x.pdf p.2
---
undated: created (source: x.pdf p.2)"""

SUBTASK_OP = {
    "op": "create", "key": "IDSE-RES-W05-normalization-video", "content": "Normalisation video",
    "source": "IDSE_L05.pdf p.12", "parent_key": "IDSE-RES-W05", "semester": "s1_w2026", "uuid": "u",
    "created_on": "2026-10-28",
}

SUBMIT_OP = {
    "op": "create", "key": "DS1-SUB-LAB01-1", "uuid": "u3", "content": "Submit Lab 1",
    "source": "DS1_L02.pdf p.4", "due": "2026-11-14T23:59", "section": "DS1", "semester": "s1_w2026",
    "status": "pending", "labels": ["deliverable", "group"], "priority": "p2", "created_on": "2026-11-02",
}

README_RULES = """# DS1

## Recurring rules

- **Submission:** one PDF per group on ILIAS
- **Late policy:** no late uploads
"""


class RenderTests(unittest.TestCase):

    def test_full_op_renders_exact_text(self):
        self.assertEqual(render(FULL_OP), FULL_TEXT)

    def test_minimal_op_renders_exact_text(self):
        self.assertEqual(render(MINIMAL_OP), MINIMAL_TEXT)

    def test_there_are_no_lecture_covered_or_topics_lines(self):
        text = render(dict(MINIMAL_OP, summary="Normalisation", topics=["BCNF"]))
        self.assertNotIn("Lecture covered", text)
        self.assertNotIn("Topics:", text)
        self.assertEqual(text, MINIMAL_TEXT)

    def test_due_date_without_time_is_shown_as_a_date(self):
        self.assertIn("📄 x.pdf p.2 · 🕐 2026-11-09\n", render(dict(MINIMAL_OP, due="2026-11-09")))

    def test_channel_without_due(self):
        self.assertIn("📄 x.pdf p.2 · ILIAS\n", render(dict(MINIMAL_OP, channel="ILIAS")))

    def test_the_created_line_has_no_done_or_missed_suffix(self):
        op = dict(MINIMAL_OP, created_on="2026-10-01")
        self.assertTrue(render(op).endswith("2026-10-01: created (source: x.pdf p.2)"))

    def test_line_breaks_in_about_cannot_forge_a_key_line(self):
        op = dict(MINIMAL_OP, about="Upload it\nkey: IDSE-HW-99")
        lines = render(op).splitlines()
        self.assertNotIn("key: IDSE-HW-99", lines)
        self.assertEqual(lines[0], "Upload it key: IDSE-HW-99")

    def test_missing_created_on_raises(self):
        op = dict(MINIMAL_OP)
        del op["created_on"]
        with self.assertRaises(ValueError):
            render(op)

    def test_create_without_about_or_parent_key_raises(self):
        op = dict(MINIMAL_OP)
        del op["about"]
        with self.assertRaises(ValueError):
            render(op)

    def test_subtask_renders_exactly_the_key_and_source_lines(self):
        self.assertEqual(render(SUBTASK_OP), "key: IDSE-RES-W05-normalization-video\nsource: IDSE_L05.pdf p.12")

    def test_subtask_needs_no_about_and_no_created_on(self):
        op = {"op": "create", "key": "IDSE-RES-W05-x", "source": "a.pdf p.1", "parent_key": "IDSE-RES-W05"}
        self.assertEqual(render(op), "key: IDSE-RES-W05-x\nsource: a.pdf p.1")


class RenderScriptTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-render-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write_run(self, ops, name="run.json"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"run_id": "2026-11-02T1430_s1_IDSE", "todoist_ops": ops}, handle)
        return path

    def run_script(self, path, *args):
        return subprocess.run([sys.executable, SCRIPT, path, *args], capture_output=True, text=True)

    def write_readme(self, text):
        path = os.path.join(self.tmp, "README.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def load(self, path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_fills_every_create_and_leaves_other_ops_alone(self):
        skip = {"op": "skip", "key": "IDSE-HW-02", "status": "skipped", "source": "IDSE_L05.pdf p.3", "reason": "old"}
        path = self.write_run([dict(FULL_OP), dict(MINIMAL_OP), skip, dict(SUBTASK_OP, uuid="u2")])
        result = self.run_script(path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "rendered 3\n")

        ops = self.load(path)["todoist_ops"]
        self.assertEqual(ops[0]["description"], FULL_TEXT)
        self.assertEqual(ops[1]["description"], MINIMAL_TEXT)
        self.assertEqual(ops[2], skip)
        self.assertEqual(ops[3]["description"], "key: IDSE-RES-W05-normalization-video\nsource: IDSE_L05.pdf p.12")

    def test_rerun_is_idempotent(self):
        path = self.write_run([dict(MINIMAL_OP)])
        self.assertEqual(self.run_script(path).returncode, 0)
        with open(path, "rb") as handle:
            first = handle.read()
        self.assertEqual(self.run_script(path).returncode, 0)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), first)

    def test_hand_edited_description_is_overwritten(self):
        path = self.write_run([dict(MINIMAL_OP, description="something else")])
        self.assertEqual(self.run_script(path).returncode, 0)
        self.assertEqual(self.load(path)["todoist_ops"][0]["description"], MINIMAL_TEXT)

    def test_create_without_about_exits_1(self):
        plain = {"op": "create", "key": "IDSE-HW-05", "uuid": "u", "content": "No about",
                 "source": "IDSE_L05.pdf p.4", "status": "pending", "semester": "s1_w2026",
                 "created_on": "2026-10-28"}
        path = self.write_run([plain])
        result = self.run_script(path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("todoist_ops[0]: cannot render (about is required", result.stdout)

    def test_create_without_created_on_exits_1_and_writes_nothing(self):
        op = dict(MINIMAL_OP)
        del op["created_on"]
        path = self.write_run([dict(MINIMAL_OP), op])
        with open(path, "rb") as handle:
            before = handle.read()
        result = self.run_script(path)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("todoist_ops[1]: cannot render (created_on is required for a create op)", result.stdout)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), before)

    def test_submit_about_without_readme(self):
        path = self.write_run([dict(SUBMIT_OP)])
        result = self.run_script(path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        op = self.load(path)["todoist_ops"][0]
        self.assertEqual(op["about"], "Upload Lab 1")
        self.assertTrue(op["description"].startswith("Upload Lab 1\n"))

    def test_submit_about_from_readme(self):
        path = self.write_run([dict(SUBMIT_OP)])
        result = self.run_script(path, "--readme", f"DS1={self.write_readme(README_RULES)}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        op = self.load(path)["todoist_ops"][0]
        self.assertEqual(op["about"], "Upload Lab 1: one PDF per group on ILIAS; late: no late uploads")
        self.assertTrue(op["description"].startswith(op["about"] + "\n"))

    def test_submit_with_own_about_is_untouched(self):
        path = self.write_run([dict(SUBMIT_OP, about="Hand-written about")])
        result = self.run_script(path, "--readme", f"DS1={self.write_readme(README_RULES)}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.load(path)["todoist_ops"][0]["about"], "Hand-written about")

    def test_derived_about_is_rebuilt_when_the_readme_gains_a_value(self):
        # intro: the Submission answer arrives after the first render
        path = self.write_run([dict(SUBMIT_OP)])
        self.assertEqual(self.run_script(path).returncode, 0)
        self.assertEqual(self.load(path)["todoist_ops"][0]["about"], "Upload Lab 1")
        result = self.run_script(path, "--readme", f"DS1={self.write_readme(README_RULES)}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        op = self.load(path)["todoist_ops"][0]
        self.assertEqual(op["about"], "Upload Lab 1: one PDF per group on ILIAS; late: no late uploads")
        self.assertTrue(op["description"].startswith(op["about"] + "\n"))

    def test_derived_about_is_kept_without_a_readme(self):
        about = "Upload Lab 1: one PDF per group on ILIAS; late: no late uploads"
        path = self.write_run([dict(SUBMIT_OP, about=about)])
        self.assertEqual(self.run_script(path).returncode, 0)
        self.assertEqual(self.load(path)["todoist_ops"][0]["about"], about)

    def test_reader_written_upload_about_is_untouched(self):
        about = "Upload the report as one PDF"
        path = self.write_run([dict(SUBMIT_OP, about=about)])
        result = self.run_script(path, "--readme", f"DS1={self.write_readme(README_RULES)}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.load(path)["todoist_ops"][0]["about"], about)

    def test_long_submit_about_is_cut_to_160(self):
        readme = self.write_readme("## Recurring rules\n\n- **Submission:** " + "x" * 200 + "\n")
        path = self.write_run([dict(SUBMIT_OP)])
        result = self.run_script(path, "--readme", f"DS1={readme}")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        about = self.load(path)["todoist_ops"][0]["about"]
        self.assertEqual(len(about), 160)
        self.assertTrue(about.startswith("Upload Lab 1: xxx"))
        self.assertTrue(about.endswith("…"))

    def test_unreadable_readme_exits_2_and_writes_nothing(self):
        path = self.write_run([dict(SUBMIT_OP)])
        with open(path, "rb") as handle:
            before = handle.read()
        result = self.run_script(path, "--readme", f"DS1={os.path.join(self.tmp, 'missing.md')}")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cannot read", result.stderr)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), before)

    def test_unreadable_file_exits_2(self):
        result = self.run_script(os.path.join(self.tmp, "missing.json"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)

    def test_invalid_json_exits_2(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{")
        result = self.run_script(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not valid JSON", result.stderr)


if __name__ == "__main__":
    unittest.main()
