import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from json_to_excel import export_workbook, load_dataset, reconstruct_dataset


class ExcelExportTests(unittest.TestCase):
    def test_two_sheet_export_round_trips_complete_dataset(self):
        long_text = "Research 😀 研究 " * 4_000
        professor = {
            "profile_key": "sample-id",
            "status": "success",
            "source_url": "http://faculty.example.test/sample",
            "final_url": "https://faculty.example.test/sample",
            "manifest": {
                "manifest_index": 1,
                "department_name": "Test Department",
                "name": "=Literal Professor",
                "profile_url": "http://faculty.example.test/sample",
            },
            "profile": {
                "page_type": "faculty_homepage",
                "supervisor_roles": ["博士生导师"],
                "basic_info": {
                    "chinese_name": ["=Literal Professor"],
                    "pinyin_name": ["Literal Professor"],
                    "professional_title": ["教授"],
                    "email": ["person@example.test"],
                },
                "additional_basic_info": {"办公地点": ["Room 1"]},
                "other_contact_text": "",
                "home_sections": {
                    "biography": {"title": "个人简介", "content_text": long_text},
                    "education": {"title": "教育经历", "content_text": "Education"},
                },
                "sections": [
                    {
                        "key": "publications",
                        "label": "论文成果",
                        "records": [
                            {
                                "title": "Paper",
                                "list_text": "Paper",
                                "detail_status": "success",
                                "detail": {"content_text": "Paper details"},
                            }
                        ],
                    }
                ],
            },
            "errors": [],
        }
        dataset = {
            "generated_at_utc": "2026-01-01T00:00:00+00:00",
            "manifest_professor_count": 1,
            "professors": [professor],
        }

        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            source = directory_path / "source.json"
            output = directory_path / "professors.xlsx"
            source.write_text(json.dumps(dataset, ensure_ascii=False), encoding="utf-8")
            loaded = load_dataset(source)
            adjustments = export_workbook(loaded, output)

            self.assertEqual(reconstruct_dataset(output), dataset)
            self.assertGreater(adjustments, 0)
            workbook = load_workbook(output, read_only=True, data_only=False)
            try:
                self.assertEqual(workbook.sheetnames, ["Professors", "Complete Data"])
                self.assertEqual(workbook["Professors"]["A2"].value, "=Literal Professor")
                self.assertEqual(workbook["Professors"]["A2"].data_type, "s")
                self.assertEqual(workbook["Professors"].max_row, 2)
                self.assertGreater(workbook["Complete Data"].max_row, 2)
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
