"""Export successful professor records to a simple two-sheet Excel workbook.

Sheet 1 contains one practical row per professor. Sheet 2 stores each complete
JSON record in safe chunks, preserving every source field despite Excel's cell
size limit. The exporter reopens the workbook and reconstructs all records
before accepting the file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


DEFAULT_INPUT_FILE = "professors.json"
DEFAULT_OUTPUT_FILE = "professors.xlsx"
EXCEL_CELL_UTF16_LIMIT = 32_767
COMPLETE_JSON_CHUNK_UTF16_LIMIT = 30_000


IMPORTANT_HEADERS = [
    "Name",
    "Academic Titles",
    "Email",
    "Phone",
    "Address",
    "Institution / Department",
    "Profile / Biography",
    "Education & Work Experience",
    "Research Interests",
    "Projects & Grants",
    "Publications",
    "Awards & Achievements",
    "Teaching & Courses",
    "Patents & Standards",
    "Professional Service & Presentations",
    "Team / Platform",
    "Additional Contact Details",
    "Profile URL",
    "Professor ID",
]


# Pages use many different headings for the same concept. These expressions
# route otherwise-unclassified sections into the useful first-sheet columns.
HEADING_ALIASES = {
    "biography": re.compile(
        r"\b(?:bio|biograph|personal|resume|information|overview|profile|title|"
        r"date of birth|training|recruitment)\b",
        re.IGNORECASE,
    ),
    "education_work": re.compile(
        r"\b(?:education|academic experience|academic career|professional "
        r"experience|work experience|working experience|employment|training|"
        r"academic positions?)\b",
        re.IGNORECASE,
    ),
    "research": re.compile(
        r"\b(?:research interests?|research directions?|research overview|"
        r"scientific research|research field|discipline)\b",
        re.IGNORECASE,
    ),
    "projects": re.compile(
        r"\b(?:projects?|grants?|fundings?|funding support|research support)\b",
        re.IGNORECASE,
    ),
    "publications": re.compile(
        r"\b(?:publications?|papers?|published works?|main works?)\b",
        re.IGNORECASE,
    ),
    "awards": re.compile(
        r"\b(?:awards?|honou?rs?|rewards?|achievements?)\b",
        re.IGNORECASE,
    ),
    "teaching": re.compile(
        r"\b(?:teaching|courses?|student mentoring)\b",
        re.IGNORECASE,
    ),
    "patents": re.compile(
        r"\b(?:patents?|software copyrights?|standards?)\b",
        re.IGNORECASE,
    ),
    "service": re.compile(
        r"\b(?:professional service|academic service|social service|society|"
        r"engagements?|presentations?|conferences?)\b",
        re.IGNORECASE,
    ),
    "team": re.compile(r"\b(?:team|platform|laboratory)\b", re.IGNORECASE),
    "contact": re.compile(
        r"\b(?:contact|address|e-?mail|phone|cell phone|office|website)\b",
        re.IGNORECASE,
    ),
}


def utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def split_by_utf16_units(value: str, limit: int) -> list[str]:
    """Split text without breaking Unicode characters or Excel's cell limit."""

    if not value:
        return [""]

    chunks: list[str] = []
    current: list[str] = []
    current_units = 0

    for character in value:
        character_units = 2 if ord(character) > 0xFFFF else 1

        if current and current_units + character_units > limit:
            chunks.append("".join(current))
            current = []
            current_units = 0

        current.append(character)
        current_units += character_units

    if current:
        chunks.append("".join(current))

    return chunks


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def unique_text(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()

    for value in values:
        cleaned = re.sub(r"\s+", " ", str(value)).strip()
        key = cleaned.casefold()

        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)

    return result


def join_values(values: Iterable[str]) -> str:
    return "\n\n".join(unique_text(values))


def load_successful_records(path: Path) -> tuple[list[dict[str, Any]], int]:
    with path.open(encoding="utf-8") as handle:
        loaded = json.load(handle)

    if not isinstance(loaded, list):
        raise ValueError(f"{path} must contain a JSON array")

    successful = [
        record
        for record in loaded
        if isinstance(record, dict) and record.get("status") == "success"
    ]

    if not successful:
        raise ValueError(f"{path} contains no successful records")

    ids = [record.get("id") for record in successful]

    if any(not isinstance(profile_id, str) for profile_id in ids):
        raise ValueError("Every successful record must have a string ID")

    if len(ids) != len(set(ids)):
        raise ValueError("Successful records contain duplicate IDs")

    return successful, len(loaded) - len(successful)


def normalized_values(record: dict[str, Any], *categories: str) -> list[str]:
    normalized = record.get("normalized_sections", {})
    return [
        value
        for category in categories
        for value in normalized.get(category, [])
        if value
    ]


def aliased_section_values(record: dict[str, Any], alias: str) -> list[str]:
    pattern = HEADING_ALIASES[alias]
    values: list[str] = []

    for section in record.get("sections", []):
        # Recognized sections are already represented by normalized entries.
        if section.get("normalized_heading") != "other":
            continue

        heading = section.get("heading") or ""
        text = section.get("text") or ""

        if text and pattern.search(heading):
            values.append(text)

    return values


def important_row(record: dict[str, Any]) -> list[Any]:
    biography = [
        *normalized_values(record, "personal_information"),
        *aliased_section_values(record, "biography"),
    ]
    education_work = [
        *normalized_values(
            record,
            "education",
            "work_experience",
            "education_and_employment",
        ),
        *aliased_section_values(record, "education_work"),
    ]
    research = [
        *normalized_values(record, "research_interests"),
        *aliased_section_values(record, "research"),
    ]
    projects = [
        *normalized_values(record, "projects_and_grants"),
        *aliased_section_values(record, "projects"),
    ]
    publications = [
        *normalized_values(record, "publications"),
        *aliased_section_values(record, "publications"),
    ]
    awards = [
        *normalized_values(record, "awards_and_achievements"),
        *aliased_section_values(record, "awards"),
    ]
    teaching = [
        *normalized_values(record, "teaching_and_courses"),
        *aliased_section_values(record, "teaching"),
    ]
    patents = [
        *normalized_values(record, "patents"),
        *aliased_section_values(record, "patents"),
    ]
    service = [
        *normalized_values(record, "professional_service", "presentations"),
        *aliased_section_values(record, "service"),
    ]
    team = [
        *normalized_values(record, "team_and_platform"),
        *aliased_section_values(record, "team"),
    ]
    contact = [
        *normalized_values(record, "contact_information"),
        *aliased_section_values(record, "contact"),
    ]

    return [
        record.get("name"),
        "\n".join(unique_text(record.get("academic_titles", []))),
        "\n".join(unique_text(record.get("emails", []))),
        "\n".join(unique_text(record.get("phones", []))),
        "\n".join(unique_text(record.get("addresses", []))),
        "\n".join(unique_text(record.get("institutions", []))),
        join_values(biography),
        join_values(education_work),
        join_values(research),
        join_values(projects),
        join_values(publications),
        join_values(awards),
        join_values(teaching),
        join_values(patents),
        join_values(service),
        join_values(team),
        join_values(contact),
        record.get("url"),
        record.get("id"),
    ]


def safe_excel_text(value: str) -> tuple[str, bool]:
    sanitized = ILLEGAL_CHARACTERS_RE.sub("�", value)
    chunks = split_by_utf16_units(sanitized, EXCEL_CELL_UTF16_LIMIT)

    if len(chunks) == 1:
        return chunks[0], sanitized != value

    marker = "\n\n[Full value is preserved in the Complete Data sheet]"
    marker_units = utf16_length(marker)
    fitted = split_by_utf16_units(
        sanitized,
        EXCEL_CELL_UTF16_LIMIT - marker_units,
    )[0]
    return fitted + marker, True


def set_text_cell(cell, value: Any) -> bool:
    adjusted = False

    if isinstance(value, (dict, list, tuple)):
        value = json_text(value)

    if isinstance(value, str):
        value, adjusted = safe_excel_text(value)

    cell.value = value

    # Prevent literal source text beginning with '=' from becoming a formula.
    if isinstance(value, str):
        cell.data_type = "s"

    return adjusted


def style_header(sheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(vertical="top", wrap_text=True)


def configure_professors_sheet(sheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = [
        22,
        22,
        28,
        20,
        42,
        42,
        55,
        55,
        55,
        55,
        65,
        55,
        45,
        45,
        45,
        45,
        45,
        50,
        34,
    ]

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def configure_complete_sheet(sheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = [34, 22, 50, 10, 12, 100]

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def create_workbook(records: Sequence[dict[str, Any]]) -> tuple[Workbook, int]:
    workbook = Workbook()
    professors = workbook.active
    professors.title = "Professors"
    complete = workbook.create_sheet("Complete Data")

    professors.append(IMPORTANT_HEADERS)
    style_header(professors)

    readable_adjustments = 0

    for record in records:
        row_number = professors.max_row + 1

        for column_number, value in enumerate(important_row(record), start=1):
            if set_text_cell(professors.cell(row_number, column_number), value):
                readable_adjustments += 1

    complete_headers = [
        "Professor ID",
        "Name",
        "Profile URL",
        "Part",
        "Total Parts",
        "Complete JSON",
    ]
    complete.append(complete_headers)
    style_header(complete)

    for record in records:
        serialized = json_text(record)
        chunks = split_by_utf16_units(
            serialized,
            COMPLETE_JSON_CHUNK_UTF16_LIMIT,
        )

        for part, chunk in enumerate(chunks, start=1):
            row_number = complete.max_row + 1
            values = [
                record["id"],
                record.get("name"),
                record.get("url"),
                part,
                len(chunks),
                chunk,
            ]

            for column_number, value in enumerate(values, start=1):
                adjusted = set_text_cell(
                    complete.cell(row_number, column_number),
                    value,
                )

                if adjusted:
                    raise ValueError(
                        f"Complete JSON unexpectedly required adjustment for {record['id']}"
                    )

    configure_professors_sheet(professors)
    configure_complete_sheet(complete)

    workbook.properties.title = "NWAFU Successful Professor Profiles"
    workbook.properties.subject = "Important fields plus lossless complete JSON"
    workbook.properties.description = (
        "Two-sheet export. Complete Data reconstructs every successful source record exactly."
    )
    workbook.properties.created = datetime.now(timezone.utc).replace(tzinfo=None)
    return workbook, readable_adjustments


def reconstruct_complete_records(workbook_path: Path) -> list[dict[str, Any]]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=False)

    try:
        if workbook.sheetnames != ["Professors", "Complete Data"]:
            raise ValueError(
                f"Workbook must contain exactly Professors and Complete Data; found {workbook.sheetnames}"
            )

        chunks_by_id: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
        order: list[str] = []

        for profile_id, _name, _url, part, total_parts, chunk in workbook[
            "Complete Data"
        ].iter_rows(min_row=2, values_only=True):
            profile_id = str(profile_id)

            if profile_id not in chunks_by_id:
                order.append(profile_id)

            chunks_by_id[profile_id].append(
                (int(part), int(total_parts), str(chunk))
            )

        reconstructed: list[dict[str, Any]] = []

        for profile_id in order:
            parts = sorted(chunks_by_id[profile_id], key=lambda item: item[0])
            expected_total = parts[0][1]

            if len(parts) != expected_total:
                raise ValueError(
                    f"Complete Data has {len(parts)} of {expected_total} parts for {profile_id}"
                )

            if [part[0] for part in parts] != list(range(1, expected_total + 1)):
                raise ValueError(f"Complete Data parts are out of sequence for {profile_id}")

            record = json.loads("".join(part[2] for part in parts))

            if record.get("id") != profile_id:
                raise ValueError(f"Complete Data ID mismatch for {profile_id}")

            reconstructed.append(record)

        return reconstructed
    finally:
        workbook.close()


def verify_workbook(
    workbook_path: Path,
    source_records: Sequence[dict[str, Any]],
) -> None:
    reconstructed = reconstruct_complete_records(workbook_path)

    if reconstructed != list(source_records):
        raise ValueError(
            "Lossless verification failed: Complete Data differs from source JSON"
        )

    workbook = load_workbook(workbook_path, read_only=True, data_only=False)

    try:
        important_ids = [
            row[0]
            for row in workbook["Professors"].iter_rows(
                min_row=2,
                min_col=len(IMPORTANT_HEADERS),
                max_col=len(IMPORTANT_HEADERS),
                values_only=True,
            )
        ]
    finally:
        workbook.close()

    expected_ids = [record["id"] for record in source_records]

    if important_ids != expected_ids:
        raise ValueError("Professors sheet IDs/order differ from source records")


def export_workbook(
    records: Sequence[dict[str, Any]],
    output_path: Path,
) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook, readable_adjustments = create_workbook(records)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=output_path.parent,
        prefix=output_path.stem + ".",
        suffix=".xlsx",
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)

    try:
        workbook.save(temporary_path)
        workbook.close()
        verify_workbook(temporary_path, records)
        os.replace(temporary_path, output_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise

    return readable_adjustments


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Export successful professor records to a verified two-sheet Excel workbook."
        )
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        default=DEFAULT_INPUT_FILE,
        help=f"source JSON file (default: {DEFAULT_INPUT_FILE})",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=DEFAULT_OUTPUT_FILE,
        help=f"Excel file to write (default: {DEFAULT_OUTPUT_FILE})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)
    source_path = Path(arguments.input_file)
    output_path = Path(arguments.output_file)

    try:
        records, ignored_count = load_successful_records(source_path)
        readable_adjustments = export_workbook(records, output_path)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Excel export failed: {error}", file=sys.stderr)
        return 1

    print(f"Exported {len(records)} successful professor record(s)")
    print(f"Excluded {ignored_count} non-success record(s) as requested")
    print("Workbook sheets: Professors, Complete Data")
    print("Lossless Complete Data reconstruction verified for every record")
    print(f"Readable cells redirected to Complete Data due to size: {readable_adjustments}")
    print(f"Saved to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
