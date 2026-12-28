import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

import json_to_excel


class ExcelTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "professors.xlsx"

    def convert(self, source):
        stdout = io.StringIO()
        args = ["json_to_excel.py", str(source), str(self.output)]
        with patch("sys.argv", args), redirect_stdout(stdout):
            self.assertEqual(json_to_excel.main(), 0)
        workbook = load_workbook(self.output)
        self.addCleanup(workbook.close)
        return stdout.getvalue(), workbook["Professors"]

    def test_sample(self):
        source = Path(__file__).resolve().parents[1] / "sample_results.json"
        report, sheet = self.convert(source)
        self.assertIn("3 row(s), 12 column(s)", report)
        self.assertIn("Verified 36 cell(s), 25 of them non-empty", report)
        self.assertIn("all match", report)
        self.assertEqual(sheet["A2"].value, "0018190")
        self.assertEqual(sheet["C2"].value, "王起山")
        self.assertEqual(sheet["E2"].value, "Professor\nDoctoral supervisor")
        self.assertIn("404", sheet["L4"].value)

    def test_truncation_report(self):
        source = self.output.with_suffix(".json")
        limit = "x" * 32767
        records = [{"name": limit, "research": [limit, "extra"]}]
        source.write_text(json.dumps(records), encoding="utf-8")
        report, sheet = self.convert(source)
        self.assertIn("1 cell(s) truncated to Excel's 32,767-character limit", report)
        self.assertIn("row 2, column research", report)
        self.assertNotIn("all match", report)
        self.assertEqual(sheet["A2"].value, limit)
        self.assertEqual(sheet["B2"].value, limit)

    def test_truncation_does_not_hide_mismatch(self):
        source = self.output.with_suffix(".json")
        source.write_text(json.dumps([{"name": "x" * 32768}]), encoding="utf-8")

        def read_with_mismatch(path):
            workbook = load_workbook(path)
            self.addCleanup(workbook.close)
            workbook.active["A2"] = "wrong value"
            return workbook

        args = ["json_to_excel.py", str(source), str(self.output)]
        stdout = io.StringIO()
        with (
            patch("sys.argv", args),
            patch("json_to_excel.load_workbook", side_effect=read_with_mismatch),
            redirect_stdout(stdout),
        ):
            self.assertEqual(json_to_excel.main(), 1)
        self.assertIn("VERIFICATION FAILED", stdout.getvalue())
        self.assertNotIn("all match", stdout.getvalue())
