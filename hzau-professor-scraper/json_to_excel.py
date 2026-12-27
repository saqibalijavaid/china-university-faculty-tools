#!/usr/bin/env python3
"""Export the complete HZAU JSON dataset to a verified two-sheet workbook.

"Professors" contains one readable row per professor with the fields most
useful for review. "Complete Data" stores the complete source JSON in safe
chunks and is reconstructed after saving to prove that nothing was lost.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT_FILE = PROJECT_ROOT / "results/all_professors.json"
DEFAULT_OUTPUT_FILE = PROJECT_ROOT / "hzau_professors.xlsx"
EXCEL_CELL_UTF16_LIMIT = 32_767
COMPLETE_JSON_CHUNK_UTF16_LIMIT = 30_000
EMPTY_CONTENT_PATTERNS = (
    re.compile(r"^暂无内容\s*$"),
    re.compile(r"^共\s*0\s*条"),
    re.compile(r"^其他联系方式\s*(?:暂无内容)?\s*$"),
)


IMPORTANT_HEADERS = [
    "Name",
    "English / Pinyin Name",
    "Department",
    "Academic Title / Roles",
    "Gender",
    "Employment Status",
    "Degree / Education Level",
    "Discipline",
    "Email",
    "Office / Contact",
    "Institution / Unit",
    "Profile / Biography",
    "Education & Work Experience",
    "Research Directions / Fields",
    "Research Projects",
    "Publications / Research Outputs",
    "Patents / Books",
    "Awards / Achievements",
    "Teaching / Courses",
    "Admissions / Students",
    "Profile URL",
    "Professor ID",
]


def utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def split_by_utf16_units(value: str, limit: int) -> list[str]:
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


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def simple_values(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (str, int, float, bool)):
        return [str(value)]
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            result.extend(simple_values(item))
        return result
    return [compact_json(value)]


def unique_blocks(values: Iterable[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        for candidate in simple_values(value):
            cleaned = candidate.replace("\r\n", "\n").replace("\r", "\n").strip()
            identity = re.sub(r"\s+", " ", cleaned).casefold()
            if cleaned and identity not in seen:
                seen.add(identity)
                result.append(cleaned)
    return result


def join_blocks(values: Iterable[Any]) -> str:
    return "\n\n".join(unique_blocks(values))


def published_text(value: Any) -> str:
    blocks = unique_blocks([value])
    if not blocks:
        return ""
    text = blocks[0]
    if any(pattern.search(text) for pattern in EMPTY_CONTENT_PATTERNS):
        return ""
    return text


def values_for(profile: dict[str, Any], *keys: str) -> list[str]:
    basic = profile.get("basic_info", {})
    additional = profile.get("additional_basic_info", {})
    values: list[str] = []
    for key in keys:
        values.extend(simple_values(basic.get(key)))
        values.extend(simple_values(additional.get(key)))
    return values


def home_section_blocks(profile: dict[str, Any], *keys: str) -> list[str]:
    blocks: list[str] = []
    home_sections = profile.get("home_sections", {})
    for key in keys:
        section = home_sections.get(key)
        if not isinstance(section, dict):
            continue
        text = published_text(section.get("content_text"))
        if text:
            title = published_text(section.get("title"))
            blocks.append(f"{title}\n{text}" if title and not text.startswith(title) else text)
    return blocks


def section_category(section: dict[str, Any]) -> str | None:
    key = str(section.get("key", ""))
    label = str(section.get("label", ""))
    if key.startswith("research_fields"):
        return "research"
    if key.startswith("research_projects"):
        return "projects"
    if key.startswith("publications"):
        return "publications"
    if key.startswith(("patents", "books")):
        return "patents_books"
    if key.startswith("awards"):
        return "awards"
    if key.startswith(("teaching_", "main_courses")):
        return "teaching"
    if key.startswith(("admissions", "students")):
        return "admissions_students"
    if key.startswith("extra_"):
        if re.search(r"科研成果|论文|著作", label):
            return "publications"
        if re.search(r"奖|荣誉", label):
            return "awards"
        if re.search(r"教研|教学|课程", label):
            return "teaching"
        if re.search(r"研究方向", label):
            return "research"
        if re.search(r"学生|就业|课题组|实验室", label):
            return "admissions_students"
        return "biography"
    return None


def section_record_text(record: dict[str, Any]) -> str:
    detail = record.get("detail")
    if isinstance(detail, dict):
        content = published_text(detail.get("content_text"))
        if content:
            return content
    return published_text(record.get("list_text")) or published_text(record.get("title"))


def categorized_section_blocks(profile: dict[str, Any], category: str) -> list[str]:
    blocks: list[str] = []
    for section in profile.get("sections", []):
        if section_category(section) != category:
            continue
        entries = [section_record_text(record) for record in section.get("records", [])]
        entries = [entry for entry in entries if entry]
        if not entries:
            section_text = published_text(section.get("content_text"))
            if section_text:
                entries = [section_text]
        if entries:
            label = published_text(section.get("label")) or str(section.get("key", ""))
            numbered = [f"[{index}] {entry}" for index, entry in enumerate(entries, start=1)]
            blocks.append(f"{label}\n" + "\n\n".join(numbered))
    return blocks


def biography_blocks(profile: dict[str, Any]) -> list[str]:
    home_sections = profile.get("home_sections", {})
    blocks = [
        *home_section_blocks(
            profile,
            "biography",
            "social-affiliations",
            "research-group",
            "extra_section",
        ),
        *categorized_section_blocks(profile, "biography"),
    ]
    routed_section_ids = {
        id(section)
        for section in profile.get("sections", [])
        if section_category(section) != "biography"
    }
    for section in profile.get("sections", []):
        if id(section) in routed_section_ids or section_category(section) is not None:
            continue
        text = published_text(section.get("content_text"))
        if text:
            blocks.append(f"{section.get('label', section.get('key', 'Additional information'))}\n{text}")
    # Preserve nonstandard internal home sections that were not routed elsewhere.
    routed_home = {
        "biography", "education", "employment", "research_directions", "research_fields",
        "research_outputs", "research_projects", "awards", "social-affiliations",
        "research-group", "extra_section",
    }
    for key, section in home_sections.items():
        if key in routed_home or not isinstance(section, dict):
            continue
        text = published_text(section.get("content_text"))
        if text:
            blocks.append(f"{section.get('title', key)}\n{text}")
    return blocks


def important_row(record: dict[str, Any]) -> list[str]:
    manifest = record.get("manifest", {})
    profile = record.get("profile", {})
    roles = [
        *values_for(profile, "professional_title", "administrative_position", "main_appointment", "other_appointment"),
        *simple_values(profile.get("supervisor_roles")),
    ]
    office_contact = [
        *values_for(profile, "office", "办公地点", "Business Address"),
    ]
    other_contact = published_text(profile.get("other_contact_text"))
    if other_contact:
        office_contact.append(other_contact)
    education_work = [
        *home_section_blocks(profile, "education"),
        *home_section_blocks(profile, "employment"),
    ]
    research = [
        *home_section_blocks(profile, "research_directions", "research_fields"),
        *categorized_section_blocks(profile, "research"),
    ]
    projects = [
        *home_section_blocks(profile, "research_projects"),
        *categorized_section_blocks(profile, "projects"),
    ]
    publications = [
        *home_section_blocks(profile, "research_outputs"),
        *categorized_section_blocks(profile, "publications"),
    ]
    patents_books = categorized_section_blocks(profile, "patents_books")
    awards = [
        *home_section_blocks(profile, "awards"),
        *categorized_section_blocks(profile, "awards"),
    ]
    teaching = [
        *values_for(profile, "courses_taught"),
        *categorized_section_blocks(profile, "teaching"),
    ]
    admissions_students = categorized_section_blocks(profile, "admissions_students")

    return [
        str(manifest.get("name", "")),
        join_blocks(values_for(profile, "english_name", "pinyin_name")),
        str(manifest.get("department_name", "")),
        join_blocks(roles),
        join_blocks(values_for(profile, "gender")),
        join_blocks(values_for(profile, "employment_status")),
        join_blocks(values_for(profile, "degree", "education_level", "alma_mater")),
        join_blocks(values_for(profile, "discipline", "所属学科")),
        join_blocks(values_for(profile, "email")),
        join_blocks(office_contact),
        join_blocks(values_for(profile, "college", "unit")),
        join_blocks(biography_blocks(profile)),
        join_blocks(education_work),
        join_blocks(research),
        join_blocks(projects),
        join_blocks(publications),
        join_blocks(patents_books),
        join_blocks(awards),
        join_blocks(teaching),
        join_blocks(admissions_students),
        str(record.get("final_url") or record.get("source_url") or ""),
        str(record.get("profile_key", "")),
    ]


def safe_readable_text(value: str) -> tuple[str, bool]:
    sanitized = ILLEGAL_CHARACTERS_RE.sub("�", value)
    marker = "\n\n[Full value is preserved in the Complete Data sheet]"
    if utf16_length(sanitized) <= EXCEL_CELL_UTF16_LIMIT:
        return sanitized, sanitized != value
    fitted = split_by_utf16_units(
        sanitized,
        EXCEL_CELL_UTF16_LIMIT - utf16_length(marker),
    )[0]
    return fitted + marker, True


def set_cell(cell, value: Any, *, readable: bool) -> bool:
    adjusted = False
    if isinstance(value, (dict, list, tuple)):
        value = compact_json(value)
    if isinstance(value, str) and readable:
        value, adjusted = safe_readable_text(value)
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
    return adjusted


def style_header(sheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F6B3B")
        cell.alignment = Alignment(vertical="top", wrap_text=True)


def configure_professors_sheet(sheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.zoomScale = 80
    widths = [
        18, 24, 32, 32, 10, 18, 30, 25, 30, 38, 38,
        55, 55, 55, 55, 65, 55, 55, 55, 55, 52, 28,
    ]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row_number, row in enumerate(sheet.iter_rows(min_row=2), start=2):
        sheet.row_dimensions[row_number].height = 80
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def configure_complete_sheet(sheet) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.zoomScale = 80
    widths = [18, 12, 30, 22, 32, 50, 10, 12, 100]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def load_dataset(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        dataset = json.load(handle)
    if not isinstance(dataset, dict) or not isinstance(dataset.get("professors"), list):
        raise ValueError(f"{path} must contain an object with a professors array")
    professors = dataset["professors"]
    if not professors:
        raise ValueError(f"{path} contains no professor records")
    if any(not isinstance(record, dict) for record in professors):
        raise ValueError("Every professor record must be an object")
    profile_ids = [record.get("profile_key") for record in professors]
    if any(not isinstance(profile_id, str) or not profile_id for profile_id in profile_ids):
        raise ValueError("Every professor must have a non-empty string profile_key")
    if len(profile_ids) != len(set(profile_ids)):
        raise ValueError("Professor records contain duplicate profile_key values")
    return dataset


def append_complete_record(
    sheet,
    *,
    record_type: str,
    record_order: int,
    profile_id: str,
    name: str,
    department: str,
    profile_url: str,
    value: Any,
) -> None:
    chunks = split_by_utf16_units(compact_json(value), COMPLETE_JSON_CHUNK_UTF16_LIMIT)
    for part, chunk in enumerate(chunks, start=1):
        values = [
            record_type,
            record_order,
            profile_id,
            name,
            department,
            profile_url,
            part,
            len(chunks),
            chunk,
        ]
        row_number = sheet.max_row + 1
        for column_number, cell_value in enumerate(values, start=1):
            if set_cell(sheet.cell(row_number, column_number), cell_value, readable=False):
                raise ValueError(f"Unexpected Complete Data adjustment for {profile_id}")


def create_workbook(dataset: dict[str, Any]) -> tuple[Workbook, int]:
    workbook = Workbook()
    professors_sheet = workbook.active
    professors_sheet.title = "Professors"
    complete_sheet = workbook.create_sheet("Complete Data")

    professors_sheet.append(IMPORTANT_HEADERS)
    style_header(professors_sheet)
    important_records = sorted(
        dataset["professors"],
        key=lambda record: record.get("manifest", {}).get("manifest_index", 10**9),
    )
    readable_adjustments = 0
    for record in important_records:
        row_number = professors_sheet.max_row + 1
        for column_number, value in enumerate(important_row(record), start=1):
            if set_cell(professors_sheet.cell(row_number, column_number), value, readable=True):
                readable_adjustments += 1

    complete_headers = [
        "Record Type",
        "Record Order",
        "Professor ID",
        "Name",
        "Department",
        "Profile URL",
        "Part",
        "Total Parts",
        "Complete JSON",
    ]
    complete_sheet.append(complete_headers)
    style_header(complete_sheet)
    metadata = {key: value for key, value in dataset.items() if key != "professors"}
    append_complete_record(
        complete_sheet,
        record_type="dataset_metadata",
        record_order=0,
        profile_id="__DATASET_METADATA__",
        name="Dataset metadata",
        department="",
        profile_url="",
        value=metadata,
    )
    for record_order, record in enumerate(dataset["professors"], start=1):
        manifest = record.get("manifest", {})
        append_complete_record(
            complete_sheet,
            record_type="professor",
            record_order=record_order,
            profile_id=record["profile_key"],
            name=str(manifest.get("name", "")),
            department=str(manifest.get("department_name", "")),
            profile_url=str(record.get("final_url") or record.get("source_url") or ""),
            value=record,
        )

    configure_professors_sheet(professors_sheet)
    configure_complete_sheet(complete_sheet)
    workbook.properties.title = "HZAU Professor Profiles"
    workbook.properties.subject = "Important fields plus lossless complete JSON"
    workbook.properties.description = (
        "Exactly two sheets. Complete Data reconstructs the complete source JSON exactly."
    )
    workbook.properties.creator = "HZAU Professor Scraper"
    workbook.properties.created = datetime.now(timezone.utc).replace(tzinfo=None)
    return workbook, readable_adjustments


def reconstruct_dataset(workbook_path: Path) -> dict[str, Any]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=False)
    try:
        if workbook.sheetnames != ["Professors", "Complete Data"]:
            raise ValueError(
                f"Workbook must contain exactly Professors and Complete Data; found {workbook.sheetnames}"
            )
        chunks_by_record: dict[tuple[str, int, str], list[tuple[int, int, str]]] = defaultdict(list)
        order: list[tuple[str, int, str]] = []
        for row in workbook["Complete Data"].iter_rows(min_row=2, values_only=True):
            record_type, record_order, profile_id, _name, _department, _url, part, total_parts, chunk = row
            identity = (str(record_type), int(record_order), str(profile_id))
            if identity not in chunks_by_record:
                order.append(identity)
            chunks_by_record[identity].append((int(part), int(total_parts), str(chunk)))

        decoded: list[tuple[tuple[str, int, str], Any]] = []
        for identity in order:
            parts = sorted(chunks_by_record[identity], key=lambda item: item[0])
            expected_total = parts[0][1]
            if len(parts) != expected_total:
                raise ValueError(f"Complete Data has {len(parts)} of {expected_total} parts for {identity}")
            if [part[0] for part in parts] != list(range(1, expected_total + 1)):
                raise ValueError(f"Complete Data parts are out of sequence for {identity}")
            decoded.append((identity, json.loads("".join(part[2] for part in parts))))

        metadata_records = [value for identity, value in decoded if identity[0] == "dataset_metadata"]
        if len(metadata_records) != 1:
            raise ValueError(f"Expected one dataset metadata record, found {len(metadata_records)}")
        professors = [
            (identity[1], value)
            for identity, value in decoded
            if identity[0] == "professor"
        ]
        professors.sort(key=lambda item: item[0])
        dataset = dict(metadata_records[0])
        dataset["professors"] = [value for _record_order, value in professors]
        return dataset
    finally:
        workbook.close()


def verify_workbook(
    workbook_path: Path,
    dataset: dict[str, Any],
) -> None:
    if reconstruct_dataset(workbook_path) != dataset:
        raise ValueError("Lossless verification failed: Complete Data differs from source JSON")

    workbook = load_workbook(workbook_path, read_only=True, data_only=False)
    try:
        sheet = workbook["Professors"]
        headers = [cell.value for cell in sheet[1]]
        if headers != IMPORTANT_HEADERS:
            raise ValueError("Professors sheet header mismatch")
        important_records = sorted(
            dataset["professors"],
            key=lambda record: record.get("manifest", {}).get("manifest_index", 10**9),
        )
        if sheet.max_row - 1 != len(important_records):
            raise ValueError("Professors sheet row count mismatch")
        for row_number, record in enumerate(important_records, start=2):
            expected_values = [safe_readable_text(value)[0] for value in important_row(record)]
            actual_values = [
                "" if cell.value is None else str(cell.value)
                for cell in sheet[row_number]
            ]
            if actual_values != expected_values:
                raise ValueError(
                    f"Professors sheet differs from expected values at row {row_number}"
                )
    finally:
        workbook.close()


def export_workbook(dataset: dict[str, Any], output_path: Path) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook, readable_adjustments = create_workbook(dataset)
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
        verify_workbook(temporary_path, dataset)
        os.replace(temporary_path, output_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    return readable_adjustments


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_file", nargs="?", type=Path, default=DEFAULT_INPUT_FILE)
    parser.add_argument("output_file", nargs="?", type=Path, default=DEFAULT_OUTPUT_FILE)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)
    try:
        dataset = load_dataset(arguments.input_file)
        readable_adjustments = export_workbook(dataset, arguments.output_file)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Excel export failed: {error}")
        return 1
    print(f"Exported {len(dataset['professors'])} professor record(s)")
    print("Workbook sheets: Professors, Complete Data")
    print("Lossless reconstruction of the entire source JSON verified")
    print(f"Readable cells shortened with Complete Data marker: {readable_adjustments}")
    print(f"Saved to {arguments.output_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
