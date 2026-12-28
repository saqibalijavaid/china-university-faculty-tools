from contextlib import redirect_stderr, redirect_stdout
import io
import json
import logging
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

import scrape_professor_details as scraper
from scrape_professor_details import (
    canonical_request_url,
    extract_list_records,
    pagination_info,
    pagination_url,
    parse_internal_article,
    parse_standard_home,
)
from bs4 import BeautifulSoup


class ScraperCliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name) / "fake run's files"
        self.paths = {
            "--manifest": root / "catalog.json",
            "--result-dir": root / "checkpoints",
            "--combined-output": root / "combined.json",
            "--summary-output": root / "summary.json",
            "--raw-dir": root / "archive",
            "--state": root / "progress.json",
            "--failures": root / "queue.json",
            "--log-dir": root / "logs",
        }
        self.paths["--result-dir"].mkdir(parents=True)
        self.arguments = [part for option, path in self.paths.items() for part in (option, str(path))]
        self.write_manifest(["shared", "unique", "shared"])

    def close_logs(self):
        logger = logging.getLogger("hzau_professor_scraper")
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()

    def write_manifest(self, slugs):
        departments = []
        for index, slug in enumerate(slugs, 1):
            url = f"https://example.invalid/{slug}.htm"
            departments.append({
                "department_index": index,
                "department_name": f"Fake department {index}",
                "professors": [{
                    "position_in_department": 1,
                    "name": f"Fake professor {index}",
                    "detail_url": url,
                    "detail_href": url,
                }],
            })
        scraper.atomic_write_json(self.paths["--manifest"], {"departments": departments})

    def read_output(self, option):
        return json.loads(self.paths[option].read_text(encoding="utf-8"))

    def run_scraper(self, *options, status="success"):
        def fake_scrape(profile, client, raw_dir, logger):
            if isinstance(status, BaseException):
                raise status
            return {
                "profile_key": profile["profile_key"],
                "manifest": profile,
                "source_url": profile["profile_url"],
                "status": status,
                "errors": [],
                "warnings": [],
                "validation": {"discovered_section_count": 0, "error_count": 0},
            }

        argv = ["scrape_professor_details.py", *self.arguments, *options]
        with (
            patch.object(sys, "argv", argv),
            patch.object(scraper, "scrape_one_profile", side_effect=fake_scrape),
            patch("requests.sessions.Session.request", side_effect=AssertionError("Offline test")),
            redirect_stdout(io.StringIO()),
        ):
            try:
                return scraper.main()
            finally:
                self.close_logs()

    def test_nonpositive_limit_is_rejected_before_setup(self):
        for limit in ("0", "-2"):
            with self.subTest(limit=limit), redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as raised:
                    self.run_scraper("--limit", limit)
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("--limit: must be at least 1", stderr.getvalue())
                self.assertFalse(self.paths["--log-dir"].exists())

    def test_retry_command_quotes_custom_paths_and_omits_filters(self):
        args = scraper.build_argument_parser().parse_args([])
        default = "python scrape_professor_details.py --retry-failed"
        self.assertEqual(scraper.build_retry_command(args), default)
        self.assertEqual(self.run_scraper("--limit", "1", status="partial"), 1)
        queue = self.read_output("--failures")
        self.assertEqual(shlex.split(queue["retry_command"]), [*default.split(), *self.arguments])
        self.assertEqual(queue["failed_or_partial_profile_count"], 1)

    def test_duplicate_urls_have_separate_checkpoints_and_unique_keys_stay_stable(self):
        _, profiles = scraper.load_manifest(self.paths["--manifest"])
        keys = [profile["profile_key"] for profile in profiles]
        self.assertEqual(len(set(keys)), 3)
        self.assertEqual(keys[1], scraper.profile_key(profiles[1]))
        self.assertEqual(self.run_scraper("--limit", "1"), 0)
        self.assertEqual(self.run_scraper(), 0)
        self.assertEqual(self.read_output("--summary-output")["skipped_success"], 1)
        self.assertEqual(set(self.read_output("--state")["profiles"]), set(keys))
        for profile in profiles:
            path = self.paths["--result-dir"] / f"{profile['profile_key']}.json"
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["manifest"], profile)
        combined = self.read_output("--combined-output")
        self.assertEqual([item["profile_key"] for item in combined["professors"]], sorted(keys))

    def test_repeated_memberships_keep_keys_when_departments_change_order(self):
        manifest, profiles = scraper.load_manifest(self.paths["--manifest"])
        departments = manifest["departments"]
        departments.reverse()
        departments[0]["professors"].append(departments[0]["professors"][0])
        scraper.atomic_write_json(self.paths["--manifest"], manifest)
        _, reordered = scraper.load_manifest(self.paths["--manifest"])
        self.assertEqual(reordered[0]["profile_key"], profiles[2]["profile_key"])
        self.assertEqual(reordered[-1]["profile_key"], profiles[0]["profile_key"])
        self.assertEqual(len({profile["profile_key"] for profile in reordered}), 4)

    def test_rebuild_uses_only_current_manifest_even_on_empty_selection(self):
        self.assertEqual(self.run_scraper(), 0)
        self.write_manifest(["unique"])
        stale = self.paths["--result-dir"] / "fake-stale.json"
        stale.write_text("invalid JSON", encoding="utf-8")
        self.assertEqual(self.run_scraper(), 0)
        combined = self.read_output("--combined-output")
        self.assertEqual(combined["stored_professor_count"], 1)
        self.assertEqual(combined["state_status_counts"], {"success": 1})
        self.assertEqual(combined["professors"][0]["source_url"], "https://example.invalid/unique.htm")
        self.assertEqual(combined["unreadable_result_files"], [])
        self.assertTrue(stale.exists())

    def test_failed_run_writes_outputs_and_empty_retry_selection_exits_zero(self):
        self.assertEqual(self.run_scraper("--limit", "1", status=RuntimeError("Fake failure")), 1)
        self.assertEqual(self.read_output("--summary-output")["run_status_counts"], {"failed": 1})
        self.assertEqual(self.read_output("--failures")["profiles"][0]["status"], "failed")
        self.assertEqual(self.read_output("--combined-output")["professors"], [])
        self.assertEqual(self.run_scraper("--retry-failed", "--names", "Fake professor 2"), 0)
        self.assertEqual(self.read_output("--summary-output")["started_profiles"], 0)

    def test_interruption_rebuilds_queue_and_combined_output(self):
        with self.assertRaises(KeyboardInterrupt):
            self.run_scraper(status=KeyboardInterrupt())
        queue = self.read_output("--failures")
        self.assertEqual(queue["profiles"][0]["status"], "interrupted")
        self.assertEqual(shlex.split(queue["retry_command"])[3:], self.arguments)
        self.assertEqual(self.read_output("--combined-output")["professors"], [])


class DetailParserTests(unittest.TestCase):
    def test_list_records_ignore_javascript_placeholder_links(self):
        soup = BeautifulSoup(
            """
            <div class="list topline"><ul>
              <li><a href="javascript:void(0)">UI-only award</a></li>
              <li><a href="/test/zh_CN/hjxx/1/content/2.htm">Real award</a></li>
              <li>Unlinked record</li>
            </ul></div>
            """,
            "html.parser",
        )
        records, _ = extract_list_records(
            soup, "https://faculty.hzau.edu.cn/test/zh_CN/hjxx/1/list/index.htm"
        )
        self.assertIsNone(records[0]["detail_url"])
        self.assertEqual(
            records[1]["detail_url"],
            "https://faculty.hzau.edu.cn/test/zh_CN/hjxx/1/content/2.htm",
        )
        self.assertIsNone(records[2]["detail_url"])

    def test_album_list_records_capture_detail_and_thumbnail(self):
        soup = BeautifulSoup(
            """
            <div class="list-pic topline"><ul><li>
              <a href="/test/zh_CN/img/1/content/2.htm#img">
                <img src="/media/photo.png" alt="Lab photo">
              </a>
              <a href="/test/zh_CN/img/1/content/2.htm#img">Social service</a>
            </li></ul></div>
            """,
            "html.parser",
        )
        records, _ = extract_list_records(
            soup, "https://faculty.hzau.edu.cn/test/zh_CN/img/1/list/index.htm"
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["title"], "Social service")
        self.assertEqual(
            records[0]["detail_url"],
            "https://faculty.hzau.edu.cn/test/zh_CN/img/1/content/2.htm#img",
        )
        self.assertEqual(
            records[0]["images"][0]["url"],
            "https://faculty.hzau.edu.cn/media/photo.png",
        )

    def test_faculty_http_links_are_requested_over_https(self):
        self.assertEqual(
            canonical_request_url("http://faculty.hzau.edu.cn/test/zh_CN/index.htm"),
            "https://faculty.hzau.edu.cn/test/zh_CN/index.htm",
        )
        self.assertEqual(
            canonical_request_url("https://my.hzau.edu.cn/info/1/2.htm"),
            "https://my.hzau.edu.cn/info/1/2.htm",
        )

    def test_standard_home_keeps_known_and_unknown_fields(self):
        html = b"""
        <html><head><title>Test Professor</title></head><body>
          <div class="gr-info"><div class="field">
            <div class="xx_p">\xe5\x8d\x9a\xe5\xa3\xab\xe7\x94\x9f\xe5\xaf\xbc\xe5\xb8\x88</div>
            <div class="xx_p">\xe6\x95\x99\xe5\xb8\x88\xe5\xa7\x93\xe5\x90\x8d\xef\xbc\x9a\xe6\xb5\x8b\xe8\xaf\x95</div>
            <div class="xx_p">\xe8\x87\xaa\xe5\xae\x9a\xe4\xb9\x89\xe5\xad\x97\xe6\xae\xb5\xef\xbc\x9a\xe4\xbf\x9d\xe7\x95\x99\xe6\x88\x91</div>
            <div class="xx_p">\xe7\x94\xb5\xe5\xad\x90\xe9\x82\xae\xe7\xae\xb1\xef\xbc\x9a<span _tsites_encrypt_field="_tsites_encrypt_field" id="mail">abc</span></div>
          </div></div>
          <div class="box-2-middle"><div class="index-title">\xe4\xb8\xaa\xe4\xba\xba\xe7\xae\x80\xe4\xbb\x8b</div><div class="text">Biography</div></div>
        </body></html>
        """
        data = parse_standard_home(html, "https://faculty.hzau.edu.cn/test/zh_CN/index.htm", {"mail": "test@hzau.edu.cn"})
        self.assertEqual(data["basic_info"]["chinese_name"], ["\u6d4b\u8bd5"])
        self.assertEqual(data["basic_info"]["email"], ["test@hzau.edu.cn"])
        self.assertEqual(data["additional_basic_info"]["\u81ea\u5b9a\u4e49\u5b57\u6bb5"], ["\u4fdd\u7559\u6211"])
        self.assertIn("\u535a\u58eb\u751f\u5bfc\u5e08", data["supervisor_roles"])

    def test_internal_article_sections_and_fields(self):
        html = """
        <html><head><title>Internal Professor</title></head><body>
          <div><img src="/photo.jpg"><ul class="jsxqul">
            <li><em>\u91d1\u6885\u6797</em></li>
            <li><p><strong>\u804c\u79f0</strong></p><span>\u6559\u6388</span></li>
            <li><p><strong>email</strong></p><span>test@hzau.edu.cn</span></li>
          </ul></div>
          <h1 class="jsxqh3">\u4e2a\u4eba\u7b80\u4ecb</h1><p>Biography</p>
          <h1 class="jsxqh3">\u6559\u80b2\u7ecf\u5386</h1><p>2000 - 2004\uff0cUniversity\uff0cDegree</p>
        </body></html>
        """.encode("utf-8")
        data = parse_internal_article(html, "https://my.hzau.edu.cn/info/1/2.htm")
        self.assertEqual(data["basic_info"]["chinese_name"], ["\u91d1\u6885\u6797"])
        self.assertEqual(data["basic_info"]["professional_title"], ["\u6559\u6388"])
        self.assertEqual(data["additional_basic_info"]["email"], ["test@hzau.edu.cn"])
        self.assertEqual(data["home_sections"]["biography"]["content_text"], "Biography")
        self.assertEqual(len(data["home_sections"]["education"]["entries"]), 1)

    def test_pagination_detection_and_url_generation(self):
        soup = BeautifulSoup("<div>\u517150\u6761 1/5</div>", "html.parser")
        self.assertEqual(pagination_info(soup), (50, 5, 1))
        self.assertEqual(
            pagination_url(
                "https://faculty.hzau.edu.cn/test/zh_CN/lwcg/1/list/index.htm", 3
            ),
            "https://faculty.hzau.edu.cn/test/zh_CN/lwcg/1/list/3.htm",
        )


if __name__ == "__main__":
    unittest.main()
