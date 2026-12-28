import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from scrape_professors import (
    PARSER_VERSION,
    build_audit_report,
    extract_page,
    main,
    profile_id_from_url,
    raw_path_for,
    seed_results,
    verify_results,
)


PROFILE_ID = "0" * 32
PROFILE_URL = f"https://dkxy.nwsuaf.edu.cn/en/Faculty/{PROFILE_ID}.htm"


class ExtractPageTests(unittest.TestCase):
    def test_extracts_normalized_and_generic_content(self):
        html = b"""
            <html>
              <head>
                <title>Professor profile</title>
                <meta name="description" content="Complete profile">
              </head>
              <body>
                <div class="sort_rightcont">
                  <h1>Test Professor</h1>
                  <div class="cont">
                    <p>Test Professor, Professor, doctoral supervisor</p>
                    <p>Email: professor@example.edu.cn</p>
                    <p>Phone: 202-555-0100</p>
                    <p>Address: Example University</p>
                    <h2>Research Interests</h2>
                    <ul><li>Animal genetics</li><li>Muscle biology</li></ul>
                    <p><strong>Publications</strong></p>
                    <p>1. A publication that must be retained.</p>
                    <h2>Awards</h2>
                    <table>
                      <tr><th>Year</th><th>Award</th></tr>
                      <tr><td>2024</td><td>Example award</td></tr>
                    </table>
                    <p>
                      <a href="/files/cv.pdf">Download CV</a>
                      <img src="/images/person.jpg" alt="Portrait">
                    </p>
                    <p><strong>Unusual Custom Section</strong></p>
                    <p>Content with no known schema.</p>
                  </div>
                </div>
              </body>
            </html>
        """

        result = extract_page(html, PROFILE_URL)

        self.assertEqual(result["name"], "Test Professor")
        self.assertEqual(result["emails"], ["professor@example.edu.cn"])
        self.assertEqual(result["phones"], ["202-555-0100"])
        self.assertEqual(result["addresses"], ["Example University"])
        self.assertIn("Professor", result["academic_titles"])
        self.assertIn("Doctoral Supervisor", result["academic_titles"])
        self.assertEqual(
            result["normalized_sections"]["research_interests"],
            ["Animal genetics", "Muscle biology"],
        )
        self.assertEqual(
            result["normalized_sections"]["publications"],
            ["1. A publication that must be retained."],
        )
        self.assertEqual(len(result["attachments"]), 1)
        self.assertEqual(len(result["images"]), 1)
        self.assertIn("Content with no known schema.", result["content_text"])
        self.assertTrue(
            any(
                section["heading"] == "Unusual Custom Section"
                and section["normalized_heading"] == "other"
                for section in result["sections"]
            )
        )

        table_blocks = [
            block
            for section in result["sections"]
            for block in section["blocks"]
            if block["type"] == "table"
        ]
        self.assertEqual(table_blocks[0]["rows"][1][1]["text"], "Example award")

    def test_plain_text_headings_and_spacing_artifacts_are_classified(self):
        html = b"""
            <html><body><h1>Test Professor</h1><div class="cont">
              <p>Basic I nformation</p><p>Profile text.</p>
              <p>Higher education</p><p>PhD, Example University</p>
              <p>Selected publications</p><p>[1] Complete citation.</p>
            </div></body></html>
        """

        result = extract_page(html, PROFILE_URL)

        self.assertEqual(
            result["normalized_sections"]["personal_information"],
            ["Profile text."],
        )
        self.assertEqual(
            result["normalized_sections"]["education"],
            ["PhD, Example University"],
        )
        self.assertEqual(
            result["normalized_sections"]["publications"],
            ["[1] Complete citation."],
        )


class AuditTests(unittest.TestCase):
    def test_seed_and_verify_account_for_every_url(self):
        second_id = "1" * 32
        second_url = f"https://dkxy.nwsuaf.edu.cn/en/Faculty/{second_id}.htm"
        urls = [PROFILE_URL, second_url]
        existing = [{"id": PROFILE_ID, "url": PROFILE_URL, "status": "success"}]

        results = seed_results(urls, existing)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["status"], "success")
        self.assertEqual(results[1]["status"], "pending")
        self.assertEqual(profile_id_from_url(second_url), second_id)

        with tempfile.TemporaryDirectory() as directory:
            raw_directory = Path(directory)
            raw_data = b"saved page"
            raw_path_for(PROFILE_ID, raw_directory).write_bytes(raw_data)
            results[0]["content_sha256"] = hashlib.sha256(raw_data).hexdigest()

            issues = verify_results(urls, results, raw_directory)
            self.assertEqual(issues, [])

            report = build_audit_report(urls, results, raw_directory, issues)
            self.assertTrue(report["all_input_urls_accounted_for"])
            self.assertTrue(report["integrity_passed"])
            self.assertEqual(report["status_counts"], {"pending": 1, "success": 1})


class ScrapeCliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.urls = root / "urls.json"
        self.results = root / "results.json"
        self.audit = root / "audit.json"
        self.raw_dir = root / "raw"
        self.raw_file = raw_path_for(PROFILE_ID, self.raw_dir)
        self.urls.write_text(json.dumps([PROFILE_URL]), encoding="utf-8")
        self.html = b"<h1>Test Professor</h1><main>Fictional profile</main>"
        response = Mock(
            content=self.html,
            url=PROFILE_URL,
            status_code=200,
            headers={},
            encoding="utf-8",
        )
        request = patch("requests.Session.get", return_value=response)
        self.get = request.start()
        self.addCleanup(request.stop)

    def run_scraper(self, *options):
        arguments = [
            str(self.urls),
            str(self.results),
            "--raw-dir", str(self.raw_dir),
            "--audit-file", str(self.audit),
            "--delay", "0",
            *options,
        ]
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = main(arguments)
        self.output = output.getvalue()
        return code

    def test_custom_urls_require_http_or_https_and_an_allowed_host(self):
        path = f"/en/Faculty/{PROFILE_ID}.htm"
        for url, reason in [
            (f"https://example.test{path}", "allowed host"),
            (f"https://dkxy.nwafu.edu.cn.example.test{path}", "allowed host"),
            (f"ftp://dkxy.nwafu.edu.cn{path}", "HTTP or HTTPS"),
            (path, "HTTP or HTTPS"),
        ]:
            with self.subTest(url=url):
                self.urls.write_text(json.dumps([PROFILE_URL, url]), encoding="utf-8")
                self.assertEqual(self.run_scraper(), 1)
                self.assertIn(reason, self.output)
                self.assertFalse(self.results.exists())
                self.get.assert_not_called()

        self.assertEqual(
            profile_id_from_url(f"http://DKXY.NWAFU.EDU.CN{path}"), PROFILE_ID
        )
        self.assertEqual(profile_id_from_url(PROFILE_URL), PROFILE_ID)

    def test_save_error_is_reported_and_retried(self):
        with (
            patch("scrape_professors.atomic_write_bytes", side_effect=PermissionError("denied")),
            patch("scrape_professors.extract_page") as parse,
        ):
            self.assertEqual(self.run_scraper(), 1)
            parse.assert_not_called()

        record = json.loads(self.results.read_text())[0]
        self.assertEqual(record["status"], "save_error")
        self.assertIn("denied", record["error"])
        self.assertNotIn("raw_html_file", record)
        self.assertFalse(self.raw_file.exists())
        self.assertIn("Could not save HTML", self.output)
        self.assertNotIn("HTML saved", self.output)
        self.assertEqual(
            json.loads(self.audit.read_text())["status_counts"], {"save_error": 1}
        )

        self.get.reset_mock()
        self.assertEqual(self.run_scraper(), 0)
        self.get.assert_called_once_with(PROFILE_URL, timeout=45.0)
        self.assertEqual(self.raw_file.read_bytes(), self.html)
        self.assertEqual(json.loads(self.results.read_text())[0]["status"], "success")

    def test_parse_error_keeps_saved_html(self):
        with patch("scrape_professors.extract_page", side_effect=ValueError("bad page")):
            self.assertEqual(self.run_scraper(), 1)
        record = json.loads(self.results.read_text())[0]
        self.assertEqual(record["status"], "parse_error")
        self.assertEqual(Path(record["raw_html_file"]), self.raw_file.resolve())
        self.assertEqual(self.raw_file.read_bytes(), self.html)
        self.assertIn("HTML saved, but parsing failed", self.output)

    def test_normal_rerun_skips_valid_html_and_repairs_missing_or_mismatched_html(self):
        self.assertEqual(self.run_scraper(), 0)
        self.get.reset_mock()
        self.assertEqual(self.run_scraper(), 0)
        self.get.assert_not_called()

        for issue in ("no raw HTML file", "Raw HTML hash mismatch"):
            with self.subTest(issue=issue):
                if issue == "no raw HTML file":
                    self.raw_file.unlink()
                else:
                    self.raw_file.write_bytes(b"Wrong fictional page")
                self.get.reset_mock()
                self.assertEqual(self.run_scraper(), 0)
                self.get.assert_called_once_with(PROFILE_URL, timeout=45.0)
                self.assertIn(issue, self.output)
                self.assertIn("Fetching again", self.output)
                self.assertEqual(self.raw_file.read_bytes(), self.html)
                self.assertTrue(json.loads(self.audit.read_text())["integrity_passed"])

    def test_reparse_only_reports_bad_html_without_fetching_or_reparsing(self):
        self.assertEqual(self.run_scraper(), 0)
        self.get.reset_mock()
        records = json.loads(self.results.read_text())
        records[0]["parser_version"] = PARSER_VERSION - 1
        self.results.write_text(json.dumps(records), encoding="utf-8")
        self.raw_file.write_bytes(b"Wrong fictional page")
        self.assertEqual(self.run_scraper("--reparse-only"), 1)
        self.get.assert_not_called()
        self.assertIn("Raw HTML hash mismatch", self.output)
        self.assertEqual(json.loads(self.results.read_text()), records)


if __name__ == "__main__":
    unittest.main()
