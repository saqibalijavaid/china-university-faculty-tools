from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import validate_results


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.results = self.root / "checkpoints"
        self.results.mkdir()
        self.archive = self.root / "archive"
        self.archive.mkdir()
        (self.archive / "home.html").write_bytes(b"Fake archive copy")
        self.home = self.root / "home.html"
        self.home.write_bytes(b"Fake profile")
        self.report = self.root / "report.json"
        self.argv = [
            "validate_results.py",
            "--manifest", str(self.root / "manifest.json"),
            "--combined", str(self.root / "combined.json"),
            "--state", str(self.root / "state.json"),
            "--failures", str(self.root / "queue.json"),
            "--result-dir", str(self.results),
            "--raw-dir", str(self.archive),
            "--output", str(self.report),
        ]
        root_patch = patch.object(validate_results, "PROJECT_ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def write_json(self, path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def write_inputs(self):
        # Use the validator's required membership count with entirely fictional data.
        roster = []
        professors = []
        state = {}
        url = "https://example.invalid/fake"
        for index in range(177):
            key = f"fake-{index}"
            name = f"Fake professor {index}"
            roster.append({"name": name, "detail_url": url})
            item = {
                "profile_key": key,
                "manifest": {"department_name": "Fake department", "name": name, "profile_url": url},
                "source_url": url,
                "status": "success",
                "raw_html_file": "home.html",
                "fetch": {"sha256": hashlib.sha256(self.home.read_bytes()).hexdigest()},
            }
            if index == 0:
                item["warnings"] = ["Fake warning one", "Fake warning two"]
            professors.append(item)
            state[key] = {"status": "success"}
            self.write_json(self.results / f"{key}.json", item)
        self.write_json(self.root / "manifest.json", {
            "departments": [{"department_name": "Fake department", "professors": roster}],
        })
        self.write_json(self.root / "combined.json", {"professors": professors})
        self.write_json(self.root / "state.json", {"profiles": state})
        self.write_json(self.root / "queue.json", {"failed_or_partial_profile_count": 0, "profiles": []})

    def validate(self, expected_status):
        with patch.object(sys, "argv", self.argv), redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(validate_results.main(), expected_status)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(stdout.getvalue()), report)
        return report

    def test_profile_warnings_are_reported_without_invalidating_repeated_memberships(self):
        self.write_inputs()
        report = self.validate(0)
        self.assertTrue(report["valid"])
        self.assertEqual(report["unique_source_url_count"], 1)
        self.assertEqual(report["warnings"], ["fake-0: Fake warning one", "fake-0: Fake warning two"])

    def test_raw_dir_is_for_totals_only(self):
        self.write_inputs()
        self.home.unlink()
        report = self.validate(1)
        self.assertEqual(report["raw_archive_file_count"], 1)
        self.assertEqual(report["raw_archive_bytes"], len(b"Fake archive copy"))
        self.assertEqual(report["missing_raw_reference_count"], 177)

    def test_raw_dir_help_explains_reference_resolution(self):
        with patch.object(sys, "argv", [self.argv[0], "--help"]), redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaises(SystemExit) as raised:
                validate_results.main()
        self.assertEqual(raised.exception.code, 0)
        help_text = " ".join(stdout.getvalue().split())
        self.assertIn("archive file and byte totals only", help_text)
        self.assertIn("recorded paths, relative to the tool folder", help_text)


if __name__ == "__main__":
    unittest.main()
