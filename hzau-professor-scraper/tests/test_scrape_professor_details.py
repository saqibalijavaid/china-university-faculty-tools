import unittest

from scrape_professor_details import (
    canonical_request_url,
    extract_list_records,
    pagination_info,
    pagination_url,
    parse_internal_article,
    parse_standard_home,
)
from bs4 import BeautifulSoup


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
