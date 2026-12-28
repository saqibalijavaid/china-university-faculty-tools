#!/usr/bin/env python3
"""Validate the completed HZAU professor scrape and write an audit report."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def relative_file(path_value: str) -> Path:
    return PROJECT_ROOT / path_value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "department_professors.json")
    parser.add_argument("--combined", type=Path, default=PROJECT_ROOT / "results/all_professors.json")
    parser.add_argument("--state", type=Path, default=PROJECT_ROOT / "state/scrape_state.json")
    parser.add_argument("--failures", type=Path, default=PROJECT_ROOT / "state/failed_profiles.json")
    parser.add_argument("--result-dir", type=Path, default=PROJECT_ROOT / "results/professors")
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=PROJECT_ROOT / "raw_html/professors",
        help="Directory for recursive archive file and byte totals only. "
        "Raw references are checked at their recorded paths, relative to the tool folder.",
    )
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "results/validation_report.json")
    args = parser.parse_args()

    manifest = load_json(args.manifest)
    combined = load_json(args.combined)
    state = load_json(args.state)
    failures = load_json(args.failures)
    professors = combined.get("professors", [])
    errors: list[str] = []
    warnings: list[str] = []

    manifest_rows = []
    expected_departments: Counter[str] = Counter()
    for department in manifest.get("departments", []):
        department_name = department["department_name"]
        for professor in department.get("professors", []):
            manifest_rows.append((department_name, professor["name"], professor["detail_url"]))
            expected_departments[department_name] += 1

    actual_rows = [
        (
            item.get("manifest", {}).get("department_name"),
            item.get("manifest", {}).get("name"),
            item.get("manifest", {}).get("profile_url"),
        )
        for item in professors
    ]
    actual_departments = Counter(row[0] for row in actual_rows)
    keys = [item.get("profile_key") for item in professors]
    source_urls = [item.get("source_url") for item in professors]

    if len(manifest_rows) != 177:
        errors.append(f"Manifest has {len(manifest_rows)} professor memberships, expected 177")
    if len(professors) != len(manifest_rows):
        errors.append(f"Combined output has {len(professors)} professors, expected {len(manifest_rows)}")
    if Counter(manifest_rows) != Counter(actual_rows):
        errors.append("Combined professor name/department/source URL memberships differ from manifest")
    if expected_departments != actual_departments:
        errors.append("Department membership counts differ from manifest")
    if len(set(keys)) != len(keys):
        errors.append("Duplicate profile_key values found")
    if source_urls != [row[2] for row in actual_rows]:
        errors.append("Profile source_url values differ from their manifest URLs")

    result_files = sorted(args.result_dir.glob("*.json"))
    if len(result_files) != len(manifest_rows):
        errors.append(f"Found {len(result_files)} per-professor JSON files, expected {len(manifest_rows)}")

    result_file_keys: list[str | None] = []
    for path in result_files:
        try:
            result_file_keys.append(load_json(path).get("profile_key"))
        except Exception as exc:  # validation should report every unreadable file
            errors.append(f"Unreadable result file {path.name}: {exc}")
    if Counter(result_file_keys) != Counter(keys):
        errors.append("Per-professor JSON profile keys differ from combined output")

    state_statuses = Counter(entry.get("status") for entry in state.get("profiles", {}).values())
    result_statuses = Counter(item.get("status") for item in professors)
    if state_statuses != Counter({"success": len(manifest_rows)}):
        errors.append(f"Non-success state entries found: {dict(state_statuses)}")
    if result_statuses != Counter({"success": len(manifest_rows)}):
        errors.append(f"Non-success combined results found: {dict(result_statuses)}")
    if failures.get("failed_or_partial_profile_count") != 0 or failures.get("profiles"):
        errors.append("Failure queue is not empty")

    page_types: Counter[str] = Counter()
    section_statuses: Counter[str] = Counter()
    detail_statuses: Counter[str] = Counter()
    department_counts = Counter()
    section_key_counts: Counter[str] = Counter()
    total_sections = 0
    total_records = 0
    raw_references = 0
    raw_missing = 0
    raw_home_hash_mismatches = 0
    embedded_error_count = 0
    unreconciled_sections = 0
    published_email_profiles = 0
    profiles_without_published_email: list[str] = []
    profile_image_profiles = 0

    for item in professors:
        profile_key = item.get("profile_key", "<missing>")
        warnings.extend(f"{profile_key}: {warning}" for warning in item.get("warnings", []))
        department_counts[item.get("manifest", {}).get("department_name")] += 1
        page = item.get("profile", {})
        page_types[page.get("page_type", "missing")] += 1
        if page.get("profile_image_url"):
            profile_image_profiles += 1
        emails = list(page.get("basic_info", {}).get("email", []))
        emails.extend(page.get("additional_basic_info", {}).get("email", []))
        if emails:
            published_email_profiles += 1
        else:
            profiles_without_published_email.append(item.get("manifest", {}).get("name", profile_key))
        embedded_error_count += len(item.get("errors", []))

        home_raw = item.get("raw_html_file")
        if not home_raw:
            errors.append(f"{profile_key}: missing raw_html_file reference")
        else:
            raw_references += 1
            home_path = relative_file(home_raw)
            if not home_path.is_file():
                raw_missing += 1
                errors.append(f"{profile_key}: missing raw home file {home_raw}")
            elif item.get("fetch", {}).get("sha256"):
                digest = hashlib.sha256(home_path.read_bytes()).hexdigest()
                if digest != item["fetch"]["sha256"]:
                    raw_home_hash_mismatches += 1
                    errors.append(f"{profile_key}: raw home SHA-256 mismatch")

        for section in page.get("sections", []):
            total_sections += 1
            section_key_counts[section.get("key", "missing")] += 1
            section_statuses[section.get("status", "missing")] += 1
            embedded_error_count += len(section.get("errors", []))
            if section.get("count_reconciled") is False:
                unreconciled_sections += 1
                errors.append(f"{profile_key}/{section.get('key')}: declared/list count did not reconcile")
            for list_page in section.get("list_pages", []):
                raw_value = list_page.get("raw_html_file")
                if raw_value:
                    raw_references += 1
                    if not relative_file(raw_value).is_file():
                        raw_missing += 1
                        errors.append(f"{profile_key}/{section.get('key')}: missing {raw_value}")
            for record in section.get("records", []):
                total_records += 1
                status = record.get("detail_status", "missing")
                detail_statuses[status] += 1
                if status == "failed":
                    errors.append(f"{profile_key}/{section.get('key')}: failed detail {record.get('detail_url')}")
                raw_value = record.get("raw_file")
                if raw_value:
                    raw_references += 1
                    if not relative_file(raw_value).is_file():
                        raw_missing += 1
                        errors.append(f"{profile_key}/{section.get('key')}: missing {raw_value}")

    if embedded_error_count:
        errors.append(f"Found {embedded_error_count} embedded result error records")
    if combined.get("unreadable_result_files"):
        errors.append("Combined output reports unreadable result files")

    raw_files = [path for path in args.raw_dir.rglob("*") if path.is_file()]
    raw_bytes = sum(path.stat().st_size for path in raw_files)
    report = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "manifest_professor_count": len(manifest_rows),
        "combined_professor_count": len(professors),
        "per_professor_json_count": len(result_files),
        "unique_profile_key_count": len(set(keys)),
        "unique_source_url_count": len(set(source_urls)),
        "state_status_counts": dict(state_statuses),
        "result_status_counts": dict(result_statuses),
        "failure_queue_count": failures.get("failed_or_partial_profile_count"),
        "department_counts": dict(department_counts),
        "page_type_counts": dict(page_types),
        "profile_image_count": profile_image_profiles,
        "published_email_profile_count": published_email_profiles,
        "profiles_without_published_email": profiles_without_published_email,
        "total_section_count": total_sections,
        "section_status_counts": dict(section_statuses),
        "section_key_counts": dict(section_key_counts),
        "unreconciled_section_count": unreconciled_sections,
        "total_section_record_count": total_records,
        "detail_status_counts": dict(detail_statuses),
        "embedded_error_count": embedded_error_count,
        "raw_reference_count_checked": raw_references,
        "missing_raw_reference_count": raw_missing,
        "raw_home_hash_mismatch_count": raw_home_hash_mismatches,
        "raw_archive_file_count": len(raw_files),
        "raw_archive_bytes": raw_bytes,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
