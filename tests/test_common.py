"""Tests for scripts/_common.py: the shared JSON reader, atomic writer, date parser and table cell."""

import datetime
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(TESTS_DIR)
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
import _common  # noqa: E402


class CommonTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="secretary-common-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def test_write_atomic_keeps_mode_and_leaves_no_temp_on_error(self):
        target = self.path("run.json")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("old\n")
        os.chmod(target, 0o600)

        _common.write_atomic(target, "new\n")
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "new\n")
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o600)

        fresh = self.path("fresh.json")
        _common.write_atomic(fresh, "{}\n")
        self.assertEqual(stat.S_IMODE(os.stat(fresh).st_mode), 0o644)

        with mock.patch("_common.os.replace", side_effect=OSError("disk gone")):
            with self.assertRaises(OSError):
                _common.write_atomic(target, "lost\n")
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "new\n")
        self.assertEqual(sorted(os.listdir(self.tmp)), ["fresh.json", "run.json"])

    def test_load_json_object_errors(self):
        missing = self.path("missing.json")
        with self.assertRaisesRegex(_common.ReadError, "cannot read"):
            _common.load_json_object(missing)

        binary = self.path("binary.json")
        with open(binary, "wb") as handle:
            handle.write(b"\xff\xfe\x00 not utf-8 \x81")
        with self.assertRaisesRegex(_common.ReadError, "not valid UTF-8"):
            _common.load_json_object(binary)

        broken = self.path("broken.json")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{")
        with self.assertRaisesRegex(_common.ReadError, "not valid JSON"):
            _common.load_json_object(broken)

        listing = self.path("list.json")
        with open(listing, "w", encoding="utf-8") as handle:
            json.dump([1, 2], handle)
        with self.assertRaisesRegex(_common.ReadError, "must contain a JSON object"):
            _common.load_json_object(listing)

        good = self.path("good.json")
        with open(good, "w", encoding="utf-8") as handle:
            json.dump({"a": 1}, handle)
        self.assertEqual(_common.load_json_object(good), {"a": 1})

    def test_md_cell_escapes_pipes_and_breaks(self):
        self.assertEqual(_common.md_cell(None), "")
        self.assertEqual(_common.md_cell(7), "7")
        self.assertEqual(_common.md_cell("a|b"), "a\\|b")
        self.assertEqual(_common.md_cell("x\r\ny\n\nz"), "x y z")
        self.assertEqual(_common.md_cell("  pad  "), "pad")

    def test_parse_day_messages(self):
        self.assertEqual(_common.parse_day("2026-11-07", "--date"), datetime.date(2026, 11, 7))
        with self.assertRaisesRegex(ValueError, r"^--date must be YYYY-MM-DD, got '7.11.2026'$"):
            _common.parse_day("7.11.2026", "--date")
        with self.assertRaisesRegex(ValueError, r"^--date is not a real calendar date: '2026-02-30'$"):
            _common.parse_day("2026-02-30", "--date")


if __name__ == "__main__":
    unittest.main()
