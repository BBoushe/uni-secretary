"""Tests for scripts/batch_inputs.py (plan section 1; reading.md, section 2.7).

Inputs are scan.json files written by the test with only the fields batching reads:
pages[].text and vision_read.
"""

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
BATCH = os.path.join(PLUGIN_ROOT, "scripts", "batch_inputs.py")

sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
import batch_inputs  # noqa: E402


class BatchTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-batch-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def scan_file(self, name, chars, vision=0):
        """A scan.json with one page of `chars` characters and `vision` image pages to read."""
        path = os.path.join(self.tmp, name)
        data = {"pages": [{"page": 1, "text": "x" * chars}], "vision_read": list(range(1, vision + 1))}
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return path

    def run_batch(self, *paths):
        return subprocess.run([sys.executable, BATCH, *paths], capture_output=True, text=True)


class BatchingTests(BatchTestCase):

    def test_two_small_inputs_share_one_low_effort_batch(self):
        a = self.scan_file("a.json", 1000, vision=2)
        b = self.scan_file("b.json", 2000, vision=1)

        result = self.run_batch(a, b)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"batch 1 effort=low chars=3000 vision=3 inputs=2\n"
                                        f"  {a}\n  {b}\n")

    def test_combined_characters_at_the_limit_stay_in_one_batch(self):
        a = self.scan_file("a.json", 75000)
        b = self.scan_file("b.json", 75000)

        result = self.run_batch(a, b)

        self.assertEqual(result.stdout.splitlines()[0],
                         "batch 1 effort=medium chars=150000 vision=0 inputs=2")

    def test_one_character_over_the_limit_splits_the_batch(self):
        a = self.scan_file("a.json", 75000)
        b = self.scan_file("b.json", 75001)

        result = self.run_batch(a, b)

        self.assertEqual(result.stdout.splitlines()[0],
                         "batch 1 effort=medium chars=75000 vision=0 inputs=1")
        self.assertEqual(result.stdout.splitlines()[2],
                         "batch 2 effort=medium chars=75001 vision=0 inputs=1")

    def test_vision_limit_of_20_pages_is_inclusive(self):
        a = self.scan_file("a.json", 100, vision=20)
        b = self.scan_file("b.json", 100, vision=0)
        c = self.scan_file("c.json", 100, vision=1)

        result = self.run_batch(a, b, c)

        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], "batch 1 effort=medium chars=200 vision=20 inputs=2")
        self.assertEqual(lines[3], "batch 2 effort=low chars=100 vision=1 inputs=1")

    def test_over_limit_input_between_small_ones_forms_its_own_batch(self):
        small1 = self.scan_file("s1.json", 1000)
        big = self.scan_file("big.json", 160000)
        small2 = self.scan_file("s2.json", 1000)

        result = self.run_batch(small1, big, small2)

        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], "batch 1 effort=low chars=1000 vision=0 inputs=1")
        self.assertEqual(lines[2], "batch 2 effort=high chars=160000 vision=0 inputs=1")
        self.assertEqual(lines[4], "batch 3 effort=low chars=1000 vision=0 inputs=1")

    def test_single_over_limit_input_is_high_effort_and_never_split(self):
        big = self.scan_file("big.json", 200000)

        result = self.run_batch(big)

        self.assertEqual(result.stdout.splitlines()[0],
                         "batch 1 effort=high chars=200000 vision=0 inputs=1")

    def test_single_input_over_the_vision_limit_gets_its_own_batch(self):
        small = self.scan_file("small.json", 100, vision=1)
        many = self.scan_file("many.json", 100, vision=25)

        result = self.run_batch(small, many)

        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], "batch 1 effort=low chars=100 vision=1 inputs=1")
        self.assertEqual(lines[2], "batch 2 effort=medium chars=100 vision=25 inputs=1")


class EffortTests(BatchTestCase):

    def test_low_effort_boundary(self):
        at_limit = self.scan_file("at.json", 40000, vision=5)
        self.assertEqual(self.run_batch(at_limit).stdout.splitlines()[0],
                         "batch 1 effort=low chars=40000 vision=5 inputs=1")

    def test_over_low_characters_is_medium(self):
        over = self.scan_file("over.json", 40001)
        self.assertEqual(self.run_batch(over).stdout.splitlines()[0],
                         "batch 1 effort=medium chars=40001 vision=0 inputs=1")

    def test_six_image_pages_is_medium_even_with_little_text(self):
        many = self.scan_file("six.json", 100, vision=6)
        self.assertEqual(self.run_batch(many).stdout.splitlines()[0],
                         "batch 1 effort=medium chars=100 vision=6 inputs=1")

    def test_batch_effort_function_directly(self):
        item = {"path": "x", "chars": 150001, "vision": 0}
        self.assertEqual(batch_inputs.batch_effort([item], 150001, 0), "high")
        self.assertEqual(batch_inputs.batch_effort([item, item], 150001, 0), "medium")
        self.assertEqual(batch_inputs.batch_effort([item], 0, 0), "low")


class OutputAndUsageTests(BatchTestCase):

    def test_each_batch_header_matches_the_documented_format(self):
        paths = [self.scan_file(f"n{i}.json", 90000, vision=0) for i in range(3)]

        result = self.run_batch(*paths)

        header = re.compile(r"^batch \d+ effort=(low|medium|high) chars=\d+ vision=\d+ inputs=\d+$")
        headers = [line for line in result.stdout.splitlines() if not line.startswith("  ")]
        self.assertTrue(headers)
        for line in headers:
            self.assertRegex(line, header)

    def test_no_arguments_is_usage_error(self):
        result = self.run_batch()

        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    def test_missing_file_is_usage_error(self):
        result = self.run_batch(os.path.join(self.tmp, "gone.json"))

        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read scan", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_malformed_json_is_usage_error(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")

        self.assertEqual(self.run_batch(path).returncode, 2)

    def test_scan_without_vision_read_is_usage_error(self):
        path = os.path.join(self.tmp, "old.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"pages": [{"page": 1, "text": "abc"}]}, handle)

        self.assertEqual(self.run_batch(path).returncode, 2)


if __name__ == "__main__":
    unittest.main()
