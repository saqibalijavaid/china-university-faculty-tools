import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from json_to_excel import (
    export_workbook,
    load_successful_records,
    reconstruct_complete_records,
)


class ExcelExportTests(unittest.TestCase):
    def test_successful_records_round_trip_without_loss(self):
        long_text = "Research 😀 " * 4_000
        successful = {
            "id": "16534910b7274f5bbf141ee305149714",
            "source_index": 1,
            "status": "success",
            "name": "=Literal Professor Name",
            "url": "https://example.test/profile",
            "emails": ["person@example.test"],
            "phones": [],
            "addresses": [],
            "academic_titles": ["Professor"],
            "institutions": ["Example University"],
            "normalized_sections": {"research_interests": [long_text]},
            "sections": [
                {
                    "heading": "Research Interests",
                    "normalized_heading": "research_interests",
                    "text": long_text,
                    "blocks": [
                        {
                            "type": "paragraph",
                            "text": long_text,
                            "lines": [long_text],
                            "links": [],
                            "images": [],
                        }
                    ],
                }
            ],
            "links": [],
            "images": [],
            "attachments": [],
            "metadata": [],
            "labeled_fields": [],
            "content_text": long_text,
            "full_page_text": long_text,
            "audit": {"content_characters": len(long_text), "warnings": []},
        }
        failed = {"id": "failed", "status": "error", "error": "404"}

        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            source_path = directory_path / "professors.json"
            output_path = directory_path / "professors.xlsx"
            source_path.write_text(
                json.dumps([successful, failed], ensure_ascii=False),
                encoding="utf-8",
            )

            records, ignored_count = load_successful_records(source_path)
            adjustments = export_workbook(records, output_path)

            self.assertEqual(reconstruct_complete_records(output_path), [successful])
            self.assertGreater(adjustments, 0)

            workbook = load_workbook(output_path, data_only=False)

            try:
                self.assertEqual(workbook["Professors"]["A2"].value, successful["name"])
                self.assertEqual(workbook["Professors"]["A2"].data_type, "s")
                self.assertEqual(workbook.sheetnames, ["Professors", "Complete Data"])
                self.assertGreater(workbook["Complete Data"].max_row, 2)
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
