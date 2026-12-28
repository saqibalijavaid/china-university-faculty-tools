import io
import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import requests
from bs4 import ParserRejectedMarkup


SCRIPT = Path(__file__).resolve().parents[1] / "extractor.py"


class ExtractorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.ids = Path(directory.name) / "ids.txt"
        self.results = Path(directory.name) / "results.json"
        self.ids.write_text("001\n", encoding="utf-8")
        self.saved = {"id": "001", "name": "Saved Professor", "research": ["Physics"]}
        self.results.write_text(json.dumps([self.saved]), encoding="utf-8")

        get = patch("requests.get")
        self.get = get.start()
        self.addCleanup(get.stop)

    def run_extractor(self, *args):
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()
        with (
            patch("sys.argv", [str(SCRIPT), *args]),
            redirect_stdout(self.stdout),
            redirect_stderr(self.stderr),
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def read_results(self):
        return json.loads(self.results.read_text(encoding="utf-8"))

    def test_invalid_usage(self):
        for args in ([], ["--help"], ["a", "b", "c"]):
            with self.subTest(args=args):
                with self.assertRaises(SystemExit) as exit_info:
                    self.run_extractor(*args)
                self.assertEqual(exit_info.exception.code, 2)
                self.assertEqual(self.stdout.getvalue(), "")
                self.assertIn(
                    "Usage: python extractor.py <ids_file> [output_file] [--refresh]",
                    self.stderr.getvalue().splitlines(),
                )
                self.get.assert_not_called()

    def test_failed_refresh_keeps_saved_profile(self):
        self.get.side_effect = requests.Timeout("timed out")
        self.run_extractor(str(self.ids), str(self.results), "--refresh")
        self.assertEqual(self.read_results(), [self.saved])
        self.assertIn("Failed to fetch: timed out", self.stdout.getvalue())
        self.assertIn("Keeping the saved profile.", self.stdout.getvalue())
        self.assertIn("1 failed this run", self.stdout.getvalue())
        self.assertIn("1 professor(s), 0 failed", self.stdout.getvalue())

    def test_missing_header_keeps_saved_profile(self):
        self.get.return_value.text = "<html>Missing profile</html>"
        self.run_extractor(str(self.ids), str(self.results), "--refresh")
        self.assertEqual(self.read_results(), [self.saved])
        self.assertIn("Profile header not found", self.stdout.getvalue())
        self.assertIn("1 failed this run", self.stdout.getvalue())

    def test_rejected_markup_keeps_saved_profile(self):
        with patch("bs4.BeautifulSoup", side_effect=ParserRejectedMarkup("bad markup")):
            self.run_extractor(str(self.ids), str(self.results), "--refresh")
        self.assertEqual(self.read_results(), [self.saved])
        self.assertIn("bad markup", self.stdout.getvalue())
        self.assertIn("1 failed this run", self.stdout.getvalue())

    def test_new_failure_is_saved_and_retried(self):
        self.ids.write_text("002\n", encoding="utf-8")
        self.get.return_value.raise_for_status.side_effect = requests.HTTPError("404")
        self.run_extractor(str(self.ids), str(self.results))
        self.assertEqual(self.read_results()[1]["error"], "404")

        self.get.return_value.raise_for_status.side_effect = None
        self.get.return_value.text = (
            '<div class="personal_top"><span class="personal_name">New Name</span></div>'
        )
        self.run_extractor(str(self.ids), str(self.results))
        self.assertEqual(self.read_results()[1]["name"], "New Name")
        self.assertNotIn("error", self.read_results()[1])

    def test_excluded_id_counted_separately(self):
        self.ids.write_text("001\n0091227\n", encoding="utf-8")
        self.run_extractor(str(self.ids), str(self.results))
        self.get.assert_not_called()
        self.assertIn("skipped 1 already saved, 1 excluded", self.stdout.getvalue())

        self.get.return_value.text = (
            '<div class="personal_top"><span class="personal_name">Updated Name</span></div>'
        )
        self.run_extractor(str(self.ids), str(self.results), "--refresh")
        self.get.assert_called_once_with("https://person.zju.edu.cn/en/001", timeout=30)
        self.assertEqual(self.read_results()[0]["name"], "Updated Name")
        self.assertIn("skipped 0 already saved, 1 excluded", self.stdout.getvalue())
