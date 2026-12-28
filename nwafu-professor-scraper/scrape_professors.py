"""Scrape every discovered NWAFU faculty profile without discarding content.

The university's detail pages are free-form documents rather than a uniform
database. This scraper therefore stores two complementary representations:

* normalized fields and section categories for convenient analysis; and
* ordered generic blocks, complete text, metadata, links, images, and the raw
  HTML response so unfamiliar content is never silently dropped.

The output is seeded with one record per input URL before requests begin and is
saved atomically after every attempt. Interrupted and failed runs are therefore
auditable and resumable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup, Tag

from collect_faculty_urls import ALLOWED_PROFILE_HOSTS, PROFILE_PATH, USER_AGENT


DEFAULT_URLS_FILE = "faculty_urls.json"
DEFAULT_OUTPUT_FILE = "professors.json"
DEFAULT_RAW_DIRECTORY = "raw_html"
DEFAULT_AUDIT_FILE = "scrape_audit.json"
PARSER_VERSION = 4

BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "table"}

EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])",
    re.IGNORECASE,
)

PHONE_LABEL_PATTERN = re.compile(
    r"(?:phone|telephone|tel\.?|mobile|contact\s+(?:number|phone)|fax)"
    r"\s*[:：]?\s*((?:\+?\d[\d()\s,;/-]{4,}\d))",
    re.IGNORECASE,
)

PHONE_VALUE_PATTERN = re.compile(r"\+?\d[\d() -]{4,}\d")

ADDRESS_LABEL_PATTERN = re.compile(
    r"^(?:(?:postal|mailing|office)\s+)?address\s*[:：]?\s*",
    re.IGNORECASE,
)

ATTACHMENT_SUFFIXES = {
    ".csv",
    ".doc",
    ".docx",
    ".pdf",
    ".ppt",
    ".pptx",
    ".rar",
    ".rtf",
    ".txt",
    ".xls",
    ".xlsx",
    ".zip",
}

NORMALIZED_CATEGORIES = (
    "personal_information",
    "education",
    "work_experience",
    "education_and_employment",
    "research_interests",
    "projects_and_grants",
    "publications",
    "awards_and_achievements",
    "teaching_and_courses",
    "team_and_platform",
    "patents",
    "professional_service",
    "presentations",
    "contact_information",
)

HEADING_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "personal_information",
        re.compile(
            r"^(?:personal|basic) (?:information|details)$|^profile$|^biograph(?:y|ical "
            r"sketch)$|^(?:self )?introduction$",
            re.IGNORECASE,
        ),
    ),
    (
        "education_and_employment",
        re.compile(
            r"^education (?:and|&) (?:work|working|employment|work experience)$|"
            r"^education and work experience$|"
            r"^educational and professional experiences?$",
            re.IGNORECASE,
        ),
    ),
    (
        "education",
        re.compile(
            r"^(?:higher |academic )?education(?:al background)?$|"
            r"^academic background$|^qualifications?$|"
            r"^education experience$|^education and qualifications$",
            re.IGNORECASE,
        ),
    ),
    (
        "work_experience",
        re.compile(
            r"^(?:(?:research|professional|academic) )?(?:work(?:ing)?|"
            r"employment) experience$|^career history$|^appointments?$|"
            r"^employment$",
            re.IGNORECASE,
        ),
    ),
    (
        "research_interests",
        re.compile(
            r"^research (?:interests?|directions?|areas?|focus|fields?)$|"
            r"^research direction and courses offered$|^research$",
            re.IGNORECASE,
        ),
    ),
    (
        "projects_and_grants",
        re.compile(
            r"^(?:projects? in research|research projects?|projects?|grants?|"
            r"funded projects?|research funding|funding|"
            r"scientific work in recent years)$",
            re.IGNORECASE,
        ),
    ),
    (
        "publications",
        re.compile(
            r"^(?:(?:selected|representative|major|recent) )?publications?$|"
            r"^(?:(?:selected|representative|academic|major|recent) )?papers?$|"
            r"^(?:main )?contributed papers$|^representative works$|"
            r"^books and papers$|^works$|"
            r"^representative peer-reviewed publications$",
            re.IGNORECASE,
        ),
    ),
    (
        "awards_and_achievements",
        re.compile(
            r"^(?:major |academic )?achievements?$|^(?:honou?rs? and )?awards?$|"
            r"^major prize-winning achievements$|^honou?rs?$|"
            r"^awards? and grants?$",
            re.IGNORECASE,
        ),
    ),
    (
        "teaching_and_courses",
        re.compile(
            r"^(?:teaching|courses?|courses? offered|teaching and courses?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "team_and_platform",
        re.compile(
            r"^(?:team|platform|team and platform|research team|laboratory)$",
            re.IGNORECASE,
        ),
    ),
    (
        "patents",
        re.compile(r"^(?:selected |representative )?patents?$", re.IGNORECASE),
    ),
    (
        "professional_service",
        re.compile(
            r"^(?:professional|academic|social) (?:service|appointments?)$|"
            r"^memberships?$",
            re.IGNORECASE,
        ),
    ),
    (
        "presentations",
        re.compile(
            r"^(?:invited )?presentations?$|^(?:invited )?presentations? in "
            r"(?:international )?conferences$|^conference presentations?$",
            re.IGNORECASE,
        ),
    ),
    (
        "contact_information",
        re.compile(
            r"^contact(?: information| details)?$|^contact us$",
            re.IGNORECASE,
        ),
    ),
)

ACADEMIC_TITLE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Associate Professor",
        re.compile(r"\bassociate(?:d)? professor\b", re.IGNORECASE),
    ),
    ("Assistant Professor", re.compile(r"\bassistant professor\b", re.IGNORECASE)),
    (
        "Professor",
        re.compile(r"(?<!associate )(?<!associated )(?<!assistant )\bprofessor\b", re.IGNORECASE),
    ),
    ("Lecturer", re.compile(r"\blecturer\b", re.IGNORECASE)),
    ("Researcher", re.compile(r"\bresearcher\b", re.IGNORECASE)),
    (
        "Doctoral Supervisor",
        re.compile(r"\b(?:doctoral|ph\.?\s*d\.?) supervisor\b", re.IGNORECASE),
    ),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_space(value: str) -> str:
    value = value.replace("\xa0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", value).strip()


def unique_in_order(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()

    for value in values:
        cleaned = normalize_space(value)
        key = cleaned.casefold()

        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)

    return result


def profile_id_from_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Profile URL must use HTTP or HTTPS: {url}")

    if parsed.hostname not in ALLOWED_PROFILE_HOSTS:
        hosts = ", ".join(sorted(ALLOWED_PROFILE_HOSTS))
        raise ValueError(f"Profile URL must use an allowed host ({hosts}): {url}")

    match = PROFILE_PATH.fullmatch(parsed.path)

    if match is None:
        raise ValueError(f"Not a NWAFU professor detail URL: {url}")

    return match.group(1).lower()


def atomic_write_json(data: Any, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=destination.name + ".",
        suffix=".tmp",
    )
    temporary_file = Path(temporary_name)

    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_file, destination)
    except BaseException:
        temporary_file.unlink(missing_ok=True)
        raise


def atomic_write_bytes(data: bytes, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=destination.name + ".",
        suffix=".tmp",
    )
    temporary_file = Path(temporary_name)

    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_file, destination)
    except BaseException:
        temporary_file.unlink(missing_ok=True)
        raise


def load_urls(path: Path) -> list[str]:
    with path.open(encoding="utf-8") as handle:
        loaded = json.load(handle)

    if not isinstance(loaded, list):
        raise ValueError(f"{path} must contain a JSON array")

    urls: list[str] = []
    seen_ids: set[str] = set()

    for position, value in enumerate(loaded, start=1):
        if not isinstance(value, str):
            raise ValueError(f"URL {position} in {path} is not a string")

        profile_id = profile_id_from_url(value)

        if profile_id not in seen_ids:
            seen_ids.add(profile_id)
            urls.append(value)

    if not urls:
        raise ValueError(f"{path} contains no professor URLs")

    return urls


def load_existing_results(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []

    with path.open(encoding="utf-8") as handle:
        loaded = json.load(handle)

    if not isinstance(loaded, list):
        raise ValueError(f"{path} must contain a JSON array")

    return [item for item in loaded if isinstance(item, dict)]


def seed_results(
    urls: Sequence[str],
    existing: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return one ordered record for every URL, retaining prior scrape data."""

    existing_by_id = {
        str(item.get("id")): item
        for item in existing
        if isinstance(item.get("id"), str)
    }
    results: list[dict[str, Any]] = []

    for index, url in enumerate(urls, start=1):
        profile_id = profile_id_from_url(url)
        previous = existing_by_id.get(profile_id)

        if previous is not None:
            record = dict(previous)
            record["source_index"] = index
            record["url"] = url
        else:
            record = {
                "id": profile_id,
                "source_index": index,
                "url": url,
                "status": "pending",
            }

        results.append(record)

    return results


def find_content_root(soup: BeautifulSoup) -> tuple[Tag, list[str]]:
    warnings: list[str] = []

    for selector in (
        ".sort_rightcont .cont",
        ".sort_right .cont",
        ".sort_rightcont",
        "main",
        "article",
        ".cont",
    ):
        candidates = soup.select(selector)

        if candidates:
            # Prefer the first, most specific selector that exists. Within
            # that selector, use the largest match in case the page has
            # unrelated containers with the same generic class.
            root = max(
                candidates,
                key=lambda item: len(item.get_text(" ", strip=True)),
            )
            return root, warnings

    body = soup.body

    if body is None:
        raise ValueError("HTML has no body element")

    warnings.append("Dedicated profile content container not found; used <body>.")
    return body, warnings


def tag_text(tag: Tag) -> str:
    value = normalize_space(" ".join(tag.stripped_strings))

    # One profile contains malformed style markup that BeautifulSoup correctly
    # exposes as literal text (`2em">`). Preserve it in raw/full text, but do
    # not let that CMS artifact pollute structured block values or headings.
    return re.sub(r'^2em["\'>]+\s*', "", value)


def tag_lines(tag: Tag) -> list[str]:
    clone = BeautifulSoup(str(tag), "html.parser")

    for break_tag in clone.find_all("br"):
        break_tag.replace_with("\n")

    return [
        normalized
        for line in clone.get_text(" ", strip=False).splitlines()
        if (normalized := re.sub(r'^2em["\'>]+\s*', "", normalize_space(line)))
    ]


def link_record(anchor: Tag, page_url: str, index: int | None = None) -> dict[str, Any]:
    raw_href = anchor.get("href")
    href = raw_href.strip() if isinstance(raw_href, str) else None
    record: dict[str, Any] = {
        "text": tag_text(anchor),
        "href": href,
        "url": urljoin(page_url, href) if href else None,
        "title": normalize_space(str(anchor.get("title", ""))) or None,
    }

    if index is not None:
        record["index"] = index

    return record


def image_record(image: Tag, page_url: str, index: int | None = None) -> dict[str, Any]:
    raw_source = image.get("src")
    source = raw_source.strip() if isinstance(raw_source, str) else None
    record: dict[str, Any] = {
        "src": source,
        "url": urljoin(page_url, source) if source else None,
        "alt": normalize_space(str(image.get("alt", ""))),
        "title": normalize_space(str(image.get("title", ""))) or None,
        "width": image.get("width"),
        "height": image.get("height"),
    }

    if index is not None:
        record["index"] = index

    return record


def paragraph_block(element: Tag, page_url: str) -> dict[str, Any] | None:
    text = tag_text(element)
    links = [link_record(anchor, page_url) for anchor in element.find_all("a", href=True)]
    images = [image_record(image, page_url) for image in element.find_all("img")]

    if not text and not links and not images:
        return None

    emphasized_text = ""
    first_emphasis = element.find(["strong", "b"])

    if first_emphasis is not None:
        emphasized_text = tag_text(first_emphasis)

    block = {
        "type": "paragraph",
        "text": text,
        "lines": tag_lines(element),
        "emphasized_text": emphasized_text or None,
        "links": links,
        "images": images,
    }

    # Some pages put a section label and its first sentence in the same
    # paragraph: "Publications: (selected peer-reviewed papers...)".
    leading_label = re.match(r"^([^:：]{2,80})[:：]\s*(.+)$", text)

    if leading_label and classify_heading(leading_label.group(1)) is not None:
        block["leading_heading"] = leading_label.group(1).strip() + ":"
        block["text_after_heading"] = leading_label.group(2).strip()

    return block


def list_block(element: Tag, page_url: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []

    for item in element.find_all("li", recursive=False):
        items.append(
            {
                "text": tag_text(item),
                "links": [
                    link_record(anchor, page_url)
                    for anchor in item.find_all("a", href=True)
                ],
                "images": [
                    image_record(image, page_url) for image in item.find_all("img")
                ],
            }
        )

    return {
        "type": "list",
        "ordered": element.name == "ol",
        "items": items,
        "text": "\n".join(item["text"] for item in items if item["text"]),
    }


def table_block(element: Tag, page_url: str) -> dict[str, Any]:
    rows: list[list[dict[str, Any]]] = []

    for row in element.find_all("tr"):
        cells: list[dict[str, Any]] = []

        for cell in row.find_all(["th", "td"], recursive=False):
            cells.append(
                {
                    "text": tag_text(cell),
                    "header": cell.name == "th",
                    "rowspan": cell.get("rowspan"),
                    "colspan": cell.get("colspan"),
                    "links": [
                        link_record(anchor, page_url)
                        for anchor in cell.find_all("a", href=True)
                    ],
                    "images": [
                        image_record(image, page_url)
                        for image in cell.find_all("img")
                    ],
                }
            )

        if cells:
            rows.append(cells)

    return {
        "type": "table",
        "caption": tag_text(element.caption) if element.caption else None,
        "rows": rows,
        "text": "\n".join(
            " | ".join(cell["text"] for cell in row) for row in rows
        ),
    }


def extract_blocks(root: Tag, page_url: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []

    for element in root.find_all(BLOCK_TAGS):
        # A list/table is captured as one structured block; do not duplicate
        # paragraphs or nested lists inside it.
        nested_parent = element.find_parent(BLOCK_TAGS)

        if nested_parent is not None and nested_parent is not root:
            continue

        if element.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            text = tag_text(element)

            if text:
                blocks.append(
                    {
                        "type": "heading",
                        "level": int(element.name[1]),
                        "text": text,
                    }
                )
        elif element.name == "p":
            block = paragraph_block(element, page_url)

            if block is not None:
                blocks.append(block)
        elif element.name in {"ul", "ol"}:
            blocks.append(list_block(element, page_url))
        elif element.name == "table":
            blocks.append(table_block(element, page_url))

    return blocks


def normalize_heading_text(text: str) -> str:
    value = normalize_space(text)
    value = re.sub(r'^2em["\'>]+\s*', "", value)
    value = re.sub(r"^\(?[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+\)?[.、:\s-]*", "", value)
    value = re.sub(r"^\(?[IVXivx]+\)?[.、:\s-]+", "", value)
    value = re.sub(r"^\d+[.．、:)\s-]+", "", value)
    value = value.strip(" .:：;-\t")
    value = re.sub(r"\s*\(\d+\)\s*$", "", value)

    # Repair common CMS spacing artifacts such as "Basic I nformation".
    value = re.sub(r"\b([A-Za-z])\s+(?=[a-z]{3,}\b)", r"\1", value)
    return value.strip(" .:：;-\t")


def classify_heading(text: str) -> str | None:
    candidate = normalize_heading_text(text)

    if len(candidate) > 140 or len(candidate.split()) > 18:
        return None

    for category, pattern in HEADING_RULES:
        if pattern.fullmatch(candidate):
            return category

    return None


def section_text(section: dict[str, Any]) -> str:
    return "\n".join(
        block.get("text", "")
        for block in section["blocks"]
        if block.get("text")
    )


def build_sections(blocks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = [
        {
            "heading": None,
            "normalized_heading": "profile",
            "blocks": [],
        }
    ]

    for original_block in blocks:
        block = dict(original_block)
        heading = block.get("text", "")
        category: str | None = None

        if block.get("leading_heading"):
            heading = block["leading_heading"]
            category = classify_heading(heading)
            remainder = block.get("text_after_heading", "")
            sections.append(
                {
                    "heading": heading,
                    "normalized_heading": category,
                    "blocks": [],
                }
            )

            if remainder:
                block["original_text"] = block["text"]
                block["text"] = remainder
                block["lines"] = [remainder]
                sections[-1]["blocks"].append(block)

            continue

        if block["type"] == "heading":
            category = classify_heading(heading) or "other"
        elif block["type"] == "paragraph":
            category = classify_heading(heading)

            if category is None and block.get("emphasized_text") == heading:
                # Preserve unknown but visibly emphasized section headings.
                if len(heading) <= 100 and len(heading.split()) <= 14:
                    category = "other"

        if category is not None:
            sections.append(
                {
                    "heading": heading,
                    "normalized_heading": category,
                    "blocks": [],
                }
            )
            continue

        sections[-1]["blocks"].append(block)

    for section in sections:
        section["text"] = section_text(section)

    return sections


def entries_from_section(section: dict[str, Any]) -> list[str]:
    entries: list[str] = []

    for block in section["blocks"]:
        if block["type"] == "paragraph":
            lines = block.get("lines") or []
            entries.extend(lines if len(lines) > 1 else [block.get("text", "")])
        elif block["type"] == "list":
            entries.extend(item["text"] for item in block["items"])
        elif block["type"] == "table":
            entries.extend(
                " | ".join(cell["text"] for cell in row)
                for row in block["rows"]
            )

    return [entry for entry in entries if entry]


def build_normalized_sections(
    sections: Sequence[dict[str, Any]],
) -> dict[str, list[str]]:
    normalized = {category: [] for category in NORMALIZED_CATEGORIES}

    for section in sections:
        category = section["normalized_heading"]

        if category in normalized:
            normalized[category].extend(entries_from_section(section))

    return {
        category: unique_in_order(entries)
        for category, entries in normalized.items()
    }


def extract_name(soup: BeautifulSoup) -> str | None:
    for selector in (".sort_rightcont h1", ".sort_right h1", "main h1", "article h1", "h1"):
        element = soup.select_one(selector)

        if element is not None:
            value = tag_text(element)

            if value and value.casefold() not in {"english", "faculty"}:
                return value

    return None


def extract_emails(text: str, links: Sequence[dict[str, Any]]) -> list[str]:
    values = list(EMAIL_PATTERN.findall(text))

    for link in links:
        href = link.get("href") or ""

        if href.lower().startswith("mailto:"):
            values.extend(EMAIL_PATTERN.findall(href[7:]))

    return unique_in_order(value.rstrip(".,;:：") for value in values)


def extract_phones(text: str, links: Sequence[dict[str, Any]]) -> list[str]:
    values: list[str] = []

    for match in PHONE_LABEL_PATTERN.finditer(text):
        values.extend(PHONE_VALUE_PATTERN.findall(match.group(1)))

    for link in links:
        href = link.get("href") or ""

        if href.lower().startswith("tel:"):
            values.append(href[4:])

    return unique_in_order(value.strip(" ,;/") for value in values)


def extract_addresses(content_lines: Sequence[str]) -> list[str]:
    addresses: list[str] = []

    for line in content_lines:
        if ADDRESS_LABEL_PATTERN.match(line):
            value = ADDRESS_LABEL_PATTERN.sub("", line).strip()

            if value:
                addresses.append(value)

    return unique_in_order(addresses)


def extract_labeled_fields(
    content_lines: Sequence[str],
    sections: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Capture arbitrary label/value data without requiring a fixed schema."""

    fields: list[dict[str, Any]] = []
    position_by_label: dict[str, int] = {}

    def add_field(label: str, values: Iterable[str]) -> None:
        clean_label = normalize_space(label).strip(" :：")
        clean_values = unique_in_order(values)
        key = clean_label.casefold()

        # Colons inside numbered publication citations are content, not field
        # labels. Keep concise human-readable labels and reject citation-like
        # prefixes without dropping the citation from sections/full text.
        if (
            not clean_label
            or not clean_values
            or len(clean_label.split()) > 8
            or re.search(r"[\d\"“”]", clean_label)
        ):
            return

        if key in position_by_label:
            position = position_by_label[key]
            fields[position]["values"] = unique_in_order(
                [*fields[position]["values"], *clean_values]
            )
        else:
            position_by_label[key] = len(fields)
            fields.append(
                {
                    "label": clean_label,
                    "normalized_label": re.sub(
                        r"[^a-z0-9]+",
                        "_",
                        clean_label.lower(),
                    ).strip("_"),
                    "values": clean_values,
                }
            )

    for line in content_lines:
        match = re.match(r"^([^:：]{2,60})[:：]\s*(.+)$", line)

        if match:
            add_field(match.group(1), [match.group(2)])

    for section in sections:
        heading = section.get("heading") or ""

        if heading.rstrip().endswith((":", "：")):
            add_field(heading, entries_from_section(section))

    return fields


def extract_academic_titles(profile_text: str) -> list[str]:
    return [
        label
        for label, pattern in ACADEMIC_TITLE_RULES
        if pattern.search(profile_text)
    ]


def extract_institutions(profile_text: str) -> list[str]:
    candidates = re.split(r"[\n;]", profile_text)
    return unique_in_order(
        candidate
        for candidate in candidates
        if re.search(
            r"\b(?:university|college|institute|laboratory|research center)\b",
            candidate,
            re.IGNORECASE,
        )
    )[:10]


def extract_metadata(soup: BeautifulSoup) -> list[dict[str, Any]]:
    metadata: list[dict[str, Any]] = []

    for index, element in enumerate(soup.find_all("meta"), start=1):
        metadata.append(
            {
                "index": index,
                "name": element.get("name"),
                "property": element.get("property"),
                "http_equiv": element.get("http-equiv"),
                "charset": element.get("charset"),
                "content": element.get("content"),
            }
        )

    return metadata


def extract_page(
    html: bytes,
    requested_url: str,
    final_url: str | None = None,
) -> dict[str, Any]:
    """Turn one profile response into normalized and lossless structures."""

    page_url = final_url or requested_url
    soup = BeautifulSoup(html, "html.parser")

    for unwanted in soup.find_all(["script", "style", "noscript", "template"]):
        unwanted.decompose()

    root, warnings = find_content_root(soup)
    blocks = extract_blocks(root, page_url)
    sections = build_sections(blocks)

    # Do not deduplicate the complete text. Repeated lines may be meaningful
    # and the lossless representation must preserve their occurrence/order.
    content_lines = [
        normalized
        for line in root.get_text("\n", strip=True).splitlines()
        if (normalized := normalize_space(line))
    ]
    content_text = "\n".join(content_lines)
    full_page_lines = [
        normalized
        for line in soup.get_text("\n", strip=True).splitlines()
        if (normalized := normalize_space(line))
    ]
    full_page_text = "\n".join(full_page_lines)

    links = [
        link_record(anchor, page_url, index)
        for index, anchor in enumerate(root.find_all("a"), start=1)
    ]
    images = [
        image_record(image, page_url, index)
        for index, image in enumerate(root.find_all("img"), start=1)
    ]
    attachments = [
        link
        for link in links
        if Path(urlsplit(link.get("url") or "").path).suffix.lower()
        in ATTACHMENT_SUFFIXES
    ]

    name = extract_name(soup)
    normalized_sections = build_normalized_sections(sections)
    labeled_fields = extract_labeled_fields(content_lines, sections)
    addresses = unique_in_order(
        [
            *extract_addresses(content_lines),
            *(
                value
                for field in labeled_fields
                if "address" in field["normalized_label"]
                for value in field["values"]
            ),
        ]
    )

    # Profiles commonly put title/institution information immediately after a
    # "Personal information" heading rather than before the first heading.
    # Search the early document, stopping well before long publication lists.
    profile_text = content_text[:4000]

    if not name:
        warnings.append("Profile name was not found in an <h1> element.")

    if not content_text:
        warnings.append("Profile content container has no visible text.")

    if not any(
        section["normalized_heading"] in NORMALIZED_CATEGORIES
        for section in sections
    ):
        warnings.append("No known section headings were classified.")

    return {
        "name": name,
        "page_title": tag_text(soup.title) if soup.title else None,
        "emails": extract_emails(content_text, links),
        "phones": extract_phones(content_text, links),
        "addresses": addresses,
        "academic_titles": extract_academic_titles(profile_text),
        "institutions": extract_institutions(profile_text),
        "labeled_fields": labeled_fields,
        "normalized_sections": normalized_sections,
        "sections": sections,
        "links": links,
        "images": images,
        "attachments": attachments,
        "metadata": extract_metadata(soup),
        "content_text": content_text,
        "full_page_text": full_page_text,
        "audit": {
            "content_characters": len(content_text),
            "full_page_characters": len(full_page_text),
            "section_count": len(sections),
            "recognized_section_count": sum(
                section["normalized_heading"] in NORMALIZED_CATEGORIES
                for section in sections
            ),
            "unclassified_section_count": sum(
                section["normalized_heading"] == "other" for section in sections
            ),
            "block_count": sum(len(section["blocks"]) for section in sections),
            "table_count": sum(
                block["type"] == "table"
                for section in sections
                for block in section["blocks"]
            ),
            "link_count": len(links),
            "image_count": len(images),
            "attachment_count": len(attachments),
            "labeled_field_count": len(labeled_fields),
            "warnings": warnings,
        },
    }


def fetch_with_retries(
    session: requests.Session,
    url: str,
    timeout: float,
    retries: int,
) -> tuple[requests.Response, int]:
    last_error: requests.RequestException | None = None

    for attempt in range(1, retries + 2):
        try:
            response = session.get(url, timeout=timeout)

            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()

            # Client errors are permanent enough not to repeat immediately.
            response.raise_for_status()
            return response, attempt
        except requests.RequestException as error:
            last_error = error
            status = getattr(error.response, "status_code", None)
            transient = status is None or status == 429 or (status is not None and status >= 500)

            if attempt > retries or not transient:
                raise FetchError(str(error), attempt, status) from error

            time.sleep(min(2 ** (attempt - 1), 8))

    status = getattr(getattr(last_error, "response", None), "status_code", None)
    raise FetchError(str(last_error), retries + 1, status)


class FetchError(Exception):
    def __init__(self, message: str, attempts: int, status_code: int | None = None):
        super().__init__(message)
        self.attempts = attempts
        self.status_code = status_code


def alternate_official_url(url: str) -> str | None:
    parsed = urlsplit(url)
    hostnames = {
        "dkxy.nwsuaf.edu.cn": "dkxy.nwafu.edu.cn",
        "dkxy.nwafu.edu.cn": "dkxy.nwsuaf.edu.cn",
    }
    alternate_host = hostnames.get((parsed.hostname or "").lower())

    if alternate_host is None:
        return None

    return parsed._replace(netloc=alternate_host).geturl()


def raw_path_for(profile_id: str, raw_directory: Path) -> Path:
    return raw_directory / f"{profile_id}.html"


def read_verified_html(record: dict[str, Any], raw_directory: Path) -> bytes:
    profile_id = str(record.get("id"))
    raw_path = raw_path_for(profile_id, raw_directory)
    try:
        raw_html = raw_path.read_bytes()
    except FileNotFoundError as error:
        raise ValueError(
            f"Successful profile {profile_id} has no raw HTML file."
        ) from error
    except OSError as error:
        raise ValueError(f"Could not read raw HTML for {profile_id}: {error}") from error

    if hashlib.sha256(raw_html).hexdigest() != record.get("content_sha256"):
        raise ValueError(f"Raw HTML hash mismatch for {profile_id}.")

    return raw_html


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path.resolve())


def successful_record(
    base: dict[str, Any],
    parsed: dict[str, Any],
) -> dict[str, Any]:
    """Combine fetch metadata with the current parser's complete output."""

    fetch_keys = (
        "id",
        "source_index",
        "url",
        "final_url",
        "fetched_at",
        "attempts",
        "http_status",
        "content_type",
        "response_encoding",
        "response_bytes",
        "raw_html_file",
        "content_sha256",
    )
    record = {key: base.get(key) for key in fetch_keys}
    record.update(
        {
            "status": "success",
            "parser_version": PARSER_VERSION,
            "parsed_at": utc_now(),
            **parsed,
        }
    )
    return record


def verify_results(
    urls: Sequence[str],
    results: Sequence[dict[str, Any]],
    raw_directory: Path,
) -> list[str]:
    issues: list[str] = []
    expected_ids = [profile_id_from_url(url) for url in urls]
    actual_ids = [str(item.get("id")) for item in results]

    if len(results) != len(urls):
        issues.append(f"Expected {len(urls)} records but found {len(results)}.")

    if actual_ids != expected_ids:
        issues.append("Result IDs do not exactly match the input URL order.")

    duplicate_ids = [
        profile_id for profile_id, count in Counter(actual_ids).items() if count > 1
    ]

    if duplicate_ids:
        issues.append(f"Duplicate result IDs: {', '.join(duplicate_ids)}")

    for record in results:
        if record.get("status") == "success":
            try:
                read_verified_html(record, raw_directory)
            except ValueError as error:
                issues.append(str(error))

    return issues


def build_audit_report(
    urls: Sequence[str],
    results: Sequence[dict[str, Any]],
    raw_directory: Path,
    issues: Sequence[str],
) -> dict[str, Any]:
    successful = [record for record in results if record.get("status") == "success"]
    errors = [record for record in results if record.get("status") != "success"]
    statuses = Counter(str(record.get("status", "missing")) for record in results)
    audit_totals = (
        "content_characters",
        "full_page_characters",
        "section_count",
        "recognized_section_count",
        "unclassified_section_count",
        "block_count",
        "table_count",
        "link_count",
        "image_count",
        "attachment_count",
        "labeled_field_count",
    )

    return {
        "generated_at": utc_now(),
        "input_url_count": len(urls),
        "result_record_count": len(results),
        "status_counts": dict(sorted(statuses.items())),
        "all_input_urls_accounted_for": (
            len(results) == len(urls)
            and [str(record.get("id")) for record in results]
            == [profile_id_from_url(url) for url in urls]
        ),
        "no_pending_records": statuses.get("pending", 0) == 0,
        "integrity_passed": not issues,
        "integrity_issues": list(issues),
        "raw_html_file_count": len(list(raw_directory.glob("*.html"))),
        "successful_record_checks": {
            "all_have_names": all(record.get("name") for record in successful),
            "all_have_content_text": all(
                record.get("content_text") for record in successful
            ),
            "all_have_full_page_text": all(
                record.get("full_page_text") for record in successful
            ),
            "all_have_sections": all(record.get("sections") for record in successful),
            "all_have_raw_html_hashes": all(
                record.get("content_sha256") for record in successful
            ),
        },
        "structured_totals": {
            key: sum(record.get("audit", {}).get(key, 0) for record in successful)
            for key in audit_totals
        },
        "profiles_with_extraction_warnings": [
            {
                "id": record["id"],
                "url": record["url"],
                "name": record.get("name"),
                "warnings": record.get("audit", {}).get("warnings", []),
            }
            for record in successful
            if record.get("audit", {}).get("warnings")
        ],
        "unavailable_or_failed_profiles": [
            {
                "id": record.get("id"),
                "url": record.get("url"),
                "status": record.get("status"),
                "http_status": record.get("http_status"),
                "error": record.get("error"),
                "alternate_url_attempted": record.get("alternate_url_attempted"),
                "alternate_error": record.get("alternate_error"),
            }
            for record in errors
        ],
    }


def non_negative_float(value: str) -> float:
    parsed = float(value)

    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")

    return parsed


def non_negative_int(value: str) -> int:
    parsed = int(value)

    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")

    return parsed


def positive_int(value: str) -> int:
    parsed = int(value)

    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")

    return parsed


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape all NWAFU professor detail pages into normalized and "
            "lossless JSON records."
        )
    )
    parser.add_argument(
        "urls_file",
        nargs="?",
        default=DEFAULT_URLS_FILE,
        help=f"input URL list (default: {DEFAULT_URLS_FILE})",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=DEFAULT_OUTPUT_FILE,
        help=f"JSON results file (default: {DEFAULT_OUTPUT_FILE})",
    )
    parser.add_argument(
        "--raw-dir",
        default=DEFAULT_RAW_DIRECTORY,
        help=f"raw HTML directory (default: {DEFAULT_RAW_DIRECTORY})",
    )
    parser.add_argument(
        "--audit-file",
        default=DEFAULT_AUDIT_FILE,
        help=f"JSON audit report (default: {DEFAULT_AUDIT_FILE})",
    )
    parser.add_argument(
        "--delay",
        type=non_negative_float,
        default=1.0,
        help="delay between profiles in seconds (default: 1)",
    )
    parser.add_argument(
        "--timeout",
        type=non_negative_float,
        default=45.0,
        help="request timeout in seconds (default: 45)",
    )
    parser.add_argument(
        "--retries",
        type=non_negative_int,
        default=2,
        help="retries for transient failures (default: 2)",
    )
    parser.add_argument(
        "--limit",
        type=positive_int,
        help="fetch at most this many profiles in this run",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="re-fetch profiles already saved successfully",
    )
    parser.add_argument(
        "--reparse-only",
        action="store_true",
        help="update saved successful pages with the current parser without networking",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)
    urls_path = Path(arguments.urls_file)
    output_path = Path(arguments.output_file)
    raw_directory = Path(arguments.raw_dir)
    audit_path = Path(arguments.audit_file)

    try:
        urls = load_urls(urls_path)
        existing = load_existing_results(output_path)
        results = seed_results(urls, existing)
        atomic_write_json(results, output_path)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Could not initialize scrape: {error}", file=sys.stderr)
        return 1

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    fetched_this_run = 0
    reparsed_this_run = 0
    first_request = True

    for position, record in enumerate(results):
        repair_issue = None
        if record.get("status") == "success" and not arguments.refresh:
            try:
                raw_html = read_verified_html(record, raw_directory)
            except ValueError as error:
                repair_issue = str(error)
            else:
                if record.get("parser_version") == PARSER_VERSION:
                    continue

                try:
                    parsed = extract_page(
                        raw_html,
                        record["url"],
                        record.get("final_url"),
                    )
                    results[position] = successful_record(record, parsed)
                    atomic_write_json(results, output_path)
                    reparsed_this_run += 1
                    print(
                        f"[{position + 1}/{len(results)}] Reparsed saved HTML "
                        f"for {parsed['name'] or record['id']}",
                        flush=True,
                    )
                    continue
                except Exception as error:
                    repair_issue = f"Could not reparse saved HTML: {error}"

        if arguments.reparse_only:
            continue

        if arguments.limit is not None and fetched_this_run >= arguments.limit:
            break

        if not first_request and arguments.delay:
            time.sleep(arguments.delay)

        first_request = False
        fetched_this_run += 1
        url = record["url"]
        profile_id = record["id"]
        if repair_issue:
            print(f"  {repair_issue} Fetching again.", flush=True)
        print(f"[{position + 1}/{len(results)}] Fetching {url}", flush=True)

        try:
            response, attempts = fetch_with_retries(
                session,
                url,
                arguments.timeout,
                arguments.retries,
            )
        except FetchError as error:
            alternate_url = alternate_official_url(url) if error.status_code == 404 else None
            alternate_error: FetchError | None = None

            if alternate_url is not None:
                print(f"  Published URL returned 404; trying {alternate_url}", flush=True)

                try:
                    response, alternate_attempts = fetch_with_retries(
                        session,
                        alternate_url,
                        arguments.timeout,
                        0,
                    )
                    attempts = error.attempts + alternate_attempts
                except FetchError as fallback_error:
                    alternate_error = fallback_error

            if alternate_url is None or alternate_error is not None:
                results[position] = {
                    "id": profile_id,
                    "source_index": position + 1,
                    "url": url,
                    "status": "error",
                    "fetched_at": utc_now(),
                    "attempts": error.attempts
                    + (alternate_error.attempts if alternate_error else 0),
                    "http_status": error.status_code,
                    "error": str(error),
                    "alternate_url_attempted": alternate_url,
                    "alternate_error": (
                        str(alternate_error) if alternate_error is not None else None
                    ),
                }
                atomic_write_json(results, output_path)
                print(
                    f"  Failed after {results[position]['attempts']} attempt(s): "
                    f"{alternate_error or error}",
                    flush=True,
                )
                continue

        raw_path = raw_path_for(profile_id, raw_directory)
        fetch_record = {
            "id": profile_id,
            "source_index": position + 1,
            "url": url,
            "final_url": response.url,
            "fetched_at": utc_now(),
            "attempts": attempts,
            "http_status": response.status_code,
            "content_type": response.headers.get("Content-Type"),
            "response_encoding": response.encoding,
            "response_bytes": len(response.content),
            "content_sha256": hashlib.sha256(response.content).hexdigest(),
        }

        try:
            atomic_write_bytes(response.content, raw_path)
        except Exception as error:
            results[position] = {
                **fetch_record,
                "status": "save_error",
                "error": f"{type(error).__name__}: {error}",
            }
            atomic_write_json(results, output_path)
            print(f"  Could not save HTML to {raw_path}: {error}", flush=True)
            continue

        fetch_record["raw_html_file"] = display_path(raw_path)
        try:
            parsed = extract_page(response.content, url, response.url)
        except Exception as error:
            results[position] = {
                **fetch_record,
                "status": "parse_error",
                "parser_version": PARSER_VERSION,
                "error": f"{type(error).__name__}: {error}",
            }
            atomic_write_json(results, output_path)
            print(f"  HTML saved, but parsing failed: {error}", flush=True)
            continue

        results[position] = successful_record(fetch_record, parsed)
        atomic_write_json(results, output_path)
        print(
            f"  Saved {parsed['name'] or '(name unavailable)'}; "
            f"{parsed['audit']['content_characters']} content characters",
            flush=True,
        )

    issues = verify_results(urls, results, raw_directory)
    statuses = Counter(str(record.get("status", "missing")) for record in results)
    audit_report = build_audit_report(urls, results, raw_directory, issues)
    atomic_write_json(audit_report, audit_path)

    print("\nScrape summary")
    print(f"  Input URLs: {len(urls)}")
    print(f"  Fetched this run: {fetched_this_run}")
    print(f"  Reparsed from saved HTML: {reparsed_this_run}")

    for status, count in sorted(statuses.items()):
        print(f"  {status}: {count}")

    if issues:
        print("  Audit issues:", file=sys.stderr)

        for issue in issues:
            print(f"    - {issue}", file=sys.stderr)

        return 1

    print("  Audit: every input URL has exactly one result record")
    print(f"  Results: {output_path}")
    print(f"  Raw HTML: {raw_directory}")
    print(f"  Audit report: {audit_path}")

    if any(statuses[status] for status in ("error", "save_error", "parse_error")):
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
