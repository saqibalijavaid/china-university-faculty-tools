#!/usr/bin/env python3
"""Collect HZAU professor names and links, grouped by department."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag


SOURCE_URL = "https://my.hzau.edu.cn/szdw/xxyjzx.htm"
FACULTY_CATALOG_URL = "https://my.hzau.edu.cn/szdw/jsml.htm"
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_HTML_PATH = PROJECT_DIR / "raw_html" / "xxyjzx.html"
DEFAULT_JSON_PATH = PROJECT_DIR / "department_professors.json"
DEFAULT_CSV_PATH = PROJECT_DIR / "department_professors.csv"
USER_AGENT = (
    "Mozilla/5.0 (compatible; HZAUFacultyResearchCollector/1.0; "
    "+https://my.hzau.edu.cn/)"
)


def normalized_text(value: str) -> str:
    """Match browser-visible whitespace without translating or altering characters."""
    return re.sub(r"\s+", " ", value).strip()


def fetch_html(url: str, timeout_seconds: float = 90.0) -> tuple[bytes, dict[str, Any]]:
    response = requests.get(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
        },
        timeout=(15.0, timeout_seconds),
    )
    response.raise_for_status()
    body = response.content
    metadata = {
        "requested_url": url,
        "final_url": response.url,
        "http_status": response.status_code,
        "content_type": response.headers.get("Content-Type", ""),
        "content_length_header": response.headers.get("Content-Length"),
        "raw_html_bytes": len(body),
        "raw_html_sha256": hashlib.sha256(body).hexdigest(),
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return body, metadata


def _duplicate_groups(values: list[tuple[str, str, str]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for key, department, professor in values:
        if key:
            grouped[key].append({"department": department, "professor": professor})
    return [
        {"value": key, "occurrences": occurrences}
        for key, occurrences in grouped.items()
        if len(occurrences) > 1
    ]


def parse_departments(raw_html: bytes, source_url: str) -> dict[str, Any]:
    """Parse every non-empty department block and every linked professor in it."""
    soup = BeautifulSoup(raw_html, "html.parser")
    page_title = normalized_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    department_blocks = soup.select("div.szdw dl.szdwdl")
    departments: list[dict[str, Any]] = []
    blank_blocks_skipped = 0

    for block in department_blocks:
        if not isinstance(block, Tag):
            continue
        heading_anchor = block.select_one("dt a")
        department_name = (
            normalized_text(heading_anchor.get_text(" ", strip=True))
            if isinstance(heading_anchor, Tag)
            else ""
        )
        department_href = (
            str(heading_anchor.get("href", "")).strip()
            if isinstance(heading_anchor, Tag)
            else ""
        )
        professor_anchors = block.select("dd a[href]")

        if not department_name and not professor_anchors:
            blank_blocks_skipped += 1
            continue
        if not department_name:
            raise ValueError("Found a professor list without a department name")

        professors: list[dict[str, Any]] = []
        for anchor in professor_anchors:
            raw_name = anchor.get_text()
            name = normalized_text(raw_name)
            detail_href = str(anchor.get("href", "")).strip()
            if not name or not detail_href:
                raise ValueError(
                    f"Incomplete professor anchor in department {department_name!r}: "
                    f"name={name!r}, href={detail_href!r}"
                )
            professors.append(
                {
                    "position_in_department": len(professors) + 1,
                    "name": name,
                    "name_raw_text": raw_name,
                    "title_attribute": str(anchor.get("title", "")),
                    "detail_href": detail_href,
                    "detail_url": urljoin(source_url, detail_href),
                }
            )

        if not professors:
            raise ValueError(f"Department {department_name!r} has no linked professors")

        departments.append(
            {
                "department_index": len(departments) + 1,
                "department_name": department_name,
                "department_href": department_href,
                "department_url": urljoin(source_url, department_href),
                "professor_count": len(professors),
                "professors": professors,
            }
        )

    if not departments:
        raise ValueError("No department records were found in the HZAU page")

    all_professors = [
        (department["department_name"], professor)
        for department in departments
        for professor in department["professors"]
    ]
    professor_total = len(all_professors)
    parsed_anchor_total = sum(department["professor_count"] for department in departments)
    if parsed_anchor_total != professor_total:
        raise AssertionError("Professor totals do not reconcile")

    url_values = [
        (professor["detail_url"], department_name, professor["name"])
        for department_name, professor in all_professors
    ]
    name_values = [
        (professor["name"], department_name, professor["name"])
        for department_name, professor in all_professors
    ]
    detail_url_counts = Counter(item[0] for item in url_values)

    return {
        "university": "Huazhong Agricultural University",
        "college": (
            "College of Animal Science and Technology / "
            "College of Veterinary Medicine"
        ),
        "faculty_catalog_url": FACULTY_CATALOG_URL,
        "source_url": source_url,
        "page_title": page_title,
        "department_count": len(departments),
        "professor_membership_count": professor_total,
        "unique_detail_url_count": len(detail_url_counts),
        "departments": departments,
        "extraction_audit": {
            "selector": "div.szdw dl.szdwdl; dt a for departments; dd a[href] for professors",
            "department_blocks_seen": len(department_blocks),
            "blank_department_blocks_skipped": blank_blocks_skipped,
            "department_counts_reconciled": parsed_anchor_total == professor_total,
            "all_professors_have_names": all(
                bool(professor["name"]) for _, professor in all_professors
            ),
            "all_professors_have_resolved_detail_urls": all(
                bool(professor["detail_url"]) for _, professor in all_professors
            ),
            "duplicate_detail_urls": _duplicate_groups(url_values),
            "duplicate_names": _duplicate_groups(name_values),
            "validation_status": "passed",
        },
    }


def atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def atomic_write_text(path: Path, content: str) -> None:
    atomic_write_bytes(path, content.encode("utf-8"))


def write_csv(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8-sig",
        newline="",
        dir=path.parent,
        delete=False,
    ) as temporary:
        writer = csv.DictWriter(
            temporary,
            fieldnames=[
                "department_index",
                "department_name",
                "department_url",
                "position_in_department",
                "professor_name",
                "professor_title_attribute",
                "detail_href",
                "detail_url",
            ],
        )
        writer.writeheader()
        for department in data["departments"]:
            for professor in department["professors"]:
                writer.writerow(
                    {
                        "department_index": department["department_index"],
                        "department_name": department["department_name"],
                        "department_url": department["department_url"],
                        "position_in_department": professor["position_in_department"],
                        "professor_name": professor["name"],
                        "professor_title_attribute": professor["title_attribute"],
                        "detail_href": professor["detail_href"],
                        "detail_url": professor["detail_url"],
                    }
                )
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=SOURCE_URL, help="Department faculty page URL")
    parser.add_argument("--html-output", type=Path, default=DEFAULT_HTML_PATH)
    parser.add_argument("--json-output", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv-output", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--timeout", type=float, default=90.0)
    return parser


def main() -> int:
    args = build_argument_parser().parse_args()
    raw_html, response_metadata = fetch_html(args.url, args.timeout)
    data = parse_departments(raw_html, response_metadata["final_url"])
    data["fetch"] = response_metadata
    data["raw_html_file"] = str(args.html_output.resolve())

    atomic_write_bytes(args.html_output, raw_html)
    atomic_write_text(
        args.json_output,
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
    )
    write_csv(args.csv_output, data)

    print(
        json.dumps(
            {
                "source_url": data["source_url"],
                "department_count": data["department_count"],
                "professor_membership_count": data["professor_membership_count"],
                "unique_detail_url_count": data["unique_detail_url_count"],
                "validation_status": data["extraction_audit"]["validation_status"],
                "html_output": str(args.html_output.resolve()),
                "json_output": str(args.json_output.resolve()),
                "csv_output": str(args.csv_output.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
