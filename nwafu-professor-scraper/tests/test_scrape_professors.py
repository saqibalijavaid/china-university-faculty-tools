import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scrape_professors import (
    build_audit_report,
    extract_page,
    profile_id_from_url,
    raw_path_for,
    seed_results,
    verify_results,
)


PROFILE_ID = "16534910b7274f5bbf141ee305149714"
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
                  <h1>Gongshe Yang</h1>
                  <div class="cont">
                    <p>Gongshe Yang, Professor, doctoral supervisor</p>
                    <p>Email: professor@example.edu.cn</p>
                    <p>Phone: 029-87092430</p>
                    <p>Address: College of Animal Science, NWAFU</p>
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

        self.assertEqual(result["name"], "Gongshe Yang")
        self.assertEqual(result["emails"], ["professor@example.edu.cn"])
        self.assertEqual(result["phones"], ["029-87092430"])
        self.assertEqual(result["addresses"], ["College of Animal Science, NWAFU"])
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
        second_id = "0369528a096647f2ad56f6ca1b750cd0"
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


if __name__ == "__main__":
    unittest.main()
