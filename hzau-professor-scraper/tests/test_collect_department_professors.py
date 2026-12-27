from pathlib import Path
import sys
import unittest


PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from collect_department_professors import parse_departments  # noqa: E402


class SavedSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot_path = PROJECT_DIR / "raw_html" / "xxyjzx.html"
        if not cls.snapshot_path.exists():
            raise unittest.SkipTest("Run collect_department_professors.py first")
        cls.data = parse_departments(
            cls.snapshot_path.read_bytes(),
            "https://my.hzau.edu.cn/szdw/xxyjzx.htm",
        )

    def test_snapshot_totals(self):
        self.assertEqual(self.data["department_count"], 10)
        self.assertEqual(self.data["professor_membership_count"], 177)

    def test_department_order_and_counts(self):
        expected = [
            ("动物遗传育种学系", 24),
            ("动物营养与饲料科学系", 16),
            ("动物繁殖与发育科学系", 9),
            ("智能养殖与环境科学系", 11),
            ("伴侣动物与特种经济动物学系", 3),
            ("基础兽医学系", 19),
            ("预防兽医学系", 51),
            ("临床兽医学系", 19),
            ("兽药科学系", 12),
            ("公共卫生学系", 13),
        ]
        actual = [
            (department["department_name"], department["professor_count"])
            for department in self.data["departments"]
        ]
        self.assertEqual(actual, expected)

    def test_every_professor_has_name_and_url(self):
        for department in self.data["departments"]:
            for professor in department["professors"]:
                self.assertTrue(professor["name"])
                self.assertTrue(professor["detail_href"])
                self.assertTrue(professor["detail_url"].startswith(("http://", "https://")))

    def test_relative_detail_url_is_resolved(self):
        preventive = next(
            department
            for department in self.data["departments"]
            if department["department_name"] == "预防兽医学系"
        )
        jin_meilin = next(
            professor
            for professor in preventive["professors"]
            if professor["name"] == "金梅林"
        )
        self.assertEqual(jin_meilin["detail_href"], "../info/1164/12997.htm")
        self.assertEqual(
            jin_meilin["detail_url"],
            "https://my.hzau.edu.cn/info/1164/12997.htm",
        )

    def test_source_boundary_audit_passes(self):
        audit = self.data["extraction_audit"]
        self.assertEqual(audit["validation_status"], "passed")
        self.assertTrue(audit["department_counts_reconciled"])
        self.assertTrue(audit["all_professors_have_names"])
        self.assertTrue(audit["all_professors_have_resolved_detail_urls"])


if __name__ == "__main__":
    unittest.main()
