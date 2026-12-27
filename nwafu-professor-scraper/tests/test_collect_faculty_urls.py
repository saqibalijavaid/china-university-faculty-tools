import json
import tempfile
import unittest
from pathlib import Path

from collect_faculty_urls import extract_faculty_urls, save_urls


class ExtractFacultyUrlsTests(unittest.TestCase):
    def test_extracts_profiles_in_page_order_and_deduplicates_by_id(self):
        first_id = "16534910b7274f5bbf141ee305149714"
        second_id = "0369528a096647f2ad56f6ca1b750cd0"
        html = f"""
            <a href="https://dkxy.nwsuaf.edu.cn/en/Faculty/{first_id}.htm">
                Yang Gongshe
            </a>
            <a href="https://dkxy.nwsuaf.edu.cn/en/Faculty/{first_id}.htm">
                An incorrect duplicate name
            </a>
            <a href="/en/Faculty/{second_id}.htm?from=index#profile">
                Xue Huping
            </a>
        """

        urls, duplicate_count = extract_faculty_urls(html)

        self.assertEqual(
            urls,
            [
                f"https://dkxy.nwsuaf.edu.cn/en/Faculty/{first_id}.htm",
                f"https://dkxy.nwafu.edu.cn/en/Faculty/{second_id}.htm",
            ],
        )
        self.assertEqual(duplicate_count, 1)

    def test_rejects_non_profile_and_untrusted_links(self):
        html = """
            <a href="https://dkxy.nwsuaf.edu.cn/en/Faculty/index.htm">Index</a>
            <a href="https://example.com/en/Faculty/16534910b7274f5bbf141ee305149714.htm">
                Wrong host
            </a>
            <a href="https://dkxy.nwsuaf.edu.cn/en/Faculty/not-an-id.htm">
                Wrong ID
            </a>
            <a href="javascript:void(0)">JavaScript</a>
        """

        urls, duplicate_count = extract_faculty_urls(html)

        self.assertEqual(urls, [])
        self.assertEqual(duplicate_count, 0)

    def test_save_urls_writes_valid_json(self):
        urls = [
            "https://dkxy.nwsuaf.edu.cn/en/Faculty/"
            "16534910b7274f5bbf141ee305149714.htm"
        ]

        with tempfile.TemporaryDirectory() as directory:
            output_file = Path(directory) / "nested" / "faculty_urls.json"
            save_urls(urls, output_file)

            with output_file.open(encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), urls)


if __name__ == "__main__":
    unittest.main()
