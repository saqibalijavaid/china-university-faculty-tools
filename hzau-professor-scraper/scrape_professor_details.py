#!/usr/bin/env python3
"""Resumable, failure-isolated scraper for HZAU professor detail pages."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shlex
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup, Tag


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = PROJECT_DIR / "department_professors.json"
DEFAULT_RESULT_DIR = PROJECT_DIR / "results" / "professors"
DEFAULT_COMBINED_OUTPUT = PROJECT_DIR / "results" / "all_professors.json"
DEFAULT_SUMMARY_OUTPUT = PROJECT_DIR / "results" / "scrape_summary.json"
DEFAULT_RAW_DIR = PROJECT_DIR / "raw_html" / "professors"
DEFAULT_STATE_PATH = PROJECT_DIR / "state" / "scrape_state.json"
DEFAULT_FAILURES_PATH = PROJECT_DIR / "state" / "failed_profiles.json"
DEFAULT_LOG_DIR = PROJECT_DIR / "logs"

PATH_OPTIONS = {
    "--manifest": DEFAULT_MANIFEST,
    "--result-dir": DEFAULT_RESULT_DIR,
    "--combined-output": DEFAULT_COMBINED_OUTPUT,
    "--summary-output": DEFAULT_SUMMARY_OUTPUT,
    "--raw-dir": DEFAULT_RAW_DIR,
    "--state": DEFAULT_STATE_PATH,
    "--failures": DEFAULT_FAILURES_PATH,
    "--log-dir": DEFAULT_LOG_DIR,
}

USER_AGENT = (
    "Mozilla/5.0 (compatible; HZAUFacultyResearchCollector/1.0; "
    "+https://my.hzau.edu.cn/)"
)
RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}

PROFILE_FIELD_MAP = {
    "教师姓名": "chinese_name",
    "教师英文名称": "english_name",
    "教师拼音名称": "pinyin_name",
    "姓名": "name",
    "职务": "administrative_position",
    "主要任职": "main_appointment",
    "其他任职": "other_appointment",
    "职称": "professional_title",
    "在职信息": "employment_status",
    "学历": "education_level",
    "学位": "degree",
    "电子邮箱": "email",
    "邮箱": "email",
    "毕业院校": "alma_mater",
    "所属院系": "college",
    "所在单位": "unit",
    "学科": "discipline",
    "性别": "gender",
    "办公房间": "office",
    "讲授课程": "courses_taught",
    "Name (Simplified Chinese)": "chinese_name",
    "Name (English)": "english_name",
    "Name (Pinyin)": "pinyin_name",
    "Administrative Position": "administrative_position",
    "Academic Titles": "academic_titles",
    "Professional Title": "professional_title",
    "Status": "employment_status",
    "Education Level": "education_level",
    "Degree": "degree",
    "E-Mail": "email",
    "Email": "email",
    "Alma Mater": "alma_mater",
    "Teacher College": "college",
    "School/Department": "unit",
    "Discipline": "discipline",
}

SECTION_LABEL_MAP = {
    "研究领域": "research_fields",
    "Research Field": "research_fields",
    "论文成果": "publications",
    "Paper Publications": "publications",
    "专利": "patents",
    "Patents": "patents",
    "著作成果": "books",
    "Published Books": "books",
    "科研项目": "research_projects",
    "Research Projects": "research_projects",
    "教学特色": "teaching_features",
    "Teaching Features": "teaching_features",
    "主讲课程": "main_courses",
    "Courses Taught": "main_courses",
    "教学资源": "teaching_resources",
    "Teaching Resources": "teaching_resources",
    "授课信息": "teaching_records",
    "Teaching Information": "teaching_records",
    "教学成果": "teaching_achievements",
    "Teaching Achievement": "teaching_achievements",
    "获奖信息": "awards",
    "Awards and Honours": "awards",
    "招生信息": "admissions",
    "Enrollment Information": "admissions",
    "学生信息": "students",
    "Student Information": "students",
    "我的相册": "album",
    "My Album": "album",
    "教师博客": "blog",
    "Blog": "blog",
}

HOME_SECTION_KEY_MAP = {
    "个人简介": "biography",
    "Profile": "biography",
    "教育经历": "education",
    "Educational Experience": "education",
    "工作经历": "employment",
    "Work Experience": "employment",
    "研究方向": "research_directions",
    "Research Focus": "research_directions",
}

INTERNAL_SECTION_KEY_MAP = {
    "个人简介": "biography",
    "教育经历": "education",
    "工作经历": "employment",
    "研究领域": "research_fields",
    "科研成果": "research_outputs",
    "科研项目": "research_projects",
    "主要奖励": "awards",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def multiline_text(element: Tag | None) -> str:
    if not element:
        return ""
    lines = [normalized_text(line) for line in element.get_text("\n").splitlines()]
    return "\n".join(line for line in lines if line)


def safe_component(value: str, fallback: str = "item") -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_value).strip("-._").lower()
    return safe[:80] or fallback


def canonical_request_url(url: str) -> str:
    """Use HTTPS for the HZAU faculty host, whose legacy HTTP links can stall."""
    parsed = urlsplit(url)
    if parsed.hostname and parsed.hostname.lower() == "faculty.hzau.edu.cn" and parsed.scheme == "http":
        return urlunsplit(("https", parsed.netloc, parsed.path, parsed.query, parsed.fragment))
    return url


def atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_bytes(
        path,
        (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def relative_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_DIR.resolve()))
    except ValueError:
        return str(path.resolve())


def profile_key(profile: dict[str, Any]) -> str:
    url = profile["profile_url"]
    parsed = urlsplit(url)
    path_parts = [part for part in parsed.path.split("/") if part]
    if parsed.hostname == "faculty.hzau.edu.cn" and path_parts:
        slug = path_parts[0]
    elif "info" in path_parts:
        slug = "-".join(path_parts[-3:]).removesuffix(".htm")
    else:
        slug = path_parts[-1].removesuffix(".htm") if path_parts else profile["name"]
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    return f"{safe_component(slug, 'profile')}-{digest}"


class JsonlEventLog:
    def __init__(self, path: Path, run_id: str):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id

    def write(self, event: str, **values: Any) -> None:
        record = {
            "timestamp_utc": utc_now(),
            "run_id": self.run_id,
            "event": event,
            **values,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()


class HttpClient:
    def __init__(
        self,
        delay_seconds: float,
        timeout_seconds: float,
        max_attempts: int,
        event_log: JsonlEventLog,
    ):
        self.delay_seconds = max(0.0, delay_seconds)
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.event_log = event_log
        self.last_request_at = 0.0
        self.request_count = 0
        self.request_failure_count = 0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            }
        )

    def _throttle(self) -> None:
        remaining = self.delay_seconds - (time.monotonic() - self.last_request_at)
        if remaining > 0:
            time.sleep(remaining)

    def get(
        self,
        url: str,
        *,
        stage: str,
        profile_key_value: str,
        params: dict[str, str] | None = None,
        referer: str | None = None,
    ) -> tuple[bytes, dict[str, Any]]:
        source_url = url
        url = canonical_request_url(url)
        referer = canonical_request_url(referer) if referer else None
        last_error: Exception | None = None
        attempts_used = 0
        for attempt in range(1, self.max_attempts + 1):
            attempts_used = attempt
            self._throttle()
            started = time.monotonic()
            try:
                headers = {"Referer": referer} if referer else None
                response = self.session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=(15.0, self.timeout_seconds),
                    allow_redirects=True,
                )
                self.last_request_at = time.monotonic()
                self.request_count += 1
                elapsed = round(time.monotonic() - started, 3)
                if response.status_code in RETRYABLE_STATUS_CODES:
                    raise requests.HTTPError(
                        f"retryable HTTP {response.status_code}", response=response
                    )
                response.raise_for_status()
                content = response.content
                metadata = {
                    "requested_url": source_url,
                    "canonical_request_url": url,
                    "final_url": response.url,
                    "http_status": response.status_code,
                    "content_type": response.headers.get("Content-Type", ""),
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "fetched_at_utc": utc_now(),
                    "attempt": attempt,
                    "elapsed_seconds": elapsed,
                }
                self.event_log.write(
                    "request_success",
                    profile_key=profile_key_value,
                    stage=stage,
                    url=url,
                    status=response.status_code,
                    bytes=len(content),
                    elapsed_seconds=elapsed,
                    attempt=attempt,
                )
                return content, metadata
            except requests.RequestException as exc:
                self.last_request_at = time.monotonic()
                self.request_count += 1
                self.request_failure_count += 1
                last_error = exc
                status = getattr(getattr(exc, "response", None), "status_code", None)
                self.event_log.write(
                    "request_failure",
                    profile_key=profile_key_value,
                    stage=stage,
                    url=url,
                    status=status,
                    attempt=attempt,
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
                if status not in RETRYABLE_STATUS_CODES and status is not None:
                    break
                if attempt < self.max_attempts:
                    time.sleep(min(2 ** (attempt - 1), 8))
        raise RuntimeError(
            f"GET failed after {attempts_used} attempt(s): {url}: {last_error}"
        ) from last_error


def configure_logging(log_dir: Path, run_id: str) -> tuple[logging.Logger, Path]:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"scrape_{run_id}.log"
    logger = logging.getLogger("hzau_professor_scraper")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s", datefmt="%Y-%m-%dT%H:%M:%S%z"
    )
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger, log_path


def error_record(stage: str, url: str, exc: Exception, **extra: Any) -> dict[str, Any]:
    return {
        "timestamp_utc": utc_now(),
        "stage": stage,
        "url": url,
        "error_type": type(exc).__name__,
        "message": str(exc),
        **extra,
    }


def load_manifest(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = read_json(path, None)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("departments"), list):
        raise ValueError(f"Invalid department manifest: {path}")
    profiles: list[dict[str, Any]] = []
    for department in manifest["departments"]:
        for professor in department.get("professors", []):
            profile = {
                "manifest_index": len(profiles) + 1,
                "department_index": department["department_index"],
                "department_name": department["department_name"],
                "position_in_department": professor["position_in_department"],
                "name": professor["name"],
                "profile_url": professor["detail_url"],
                "profile_href": professor["detail_href"],
            }
            profiles.append(profile)

    # Keep legacy keys for unique entries. A shared legacy checkpoint cannot
    # reliably identify which membership produced it.
    keys = [profile_key(profile) for profile in profiles]
    totals = Counter(keys)
    occurrences: Counter[str] = Counter()
    for profile, key in zip(profiles, keys):
        if totals[key] > 1:
            # A membership keeps its key when other departments change order.
            identity = json.dumps([profile["department_name"], profile["name"]])
            digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:10]
            key = f"{key}-{digest}"
        occurrences[key] += 1
        profile["profile_key"] = f"{key}-{occurrences[key]}" if occurrences[key] > 1 else key
    return manifest, profiles


def add_multi(mapping: dict[str, list[str]], key: str, value: str) -> None:
    if value and value not in mapping[key]:
        mapping[key].append(value)


def split_label_value(text: str) -> tuple[str, str] | None:
    match = re.match(r"^\s*([^：:]{1,80})\s*[：:]\s*(.*)$", text, flags=re.S)
    if not match:
        return None
    return normalized_text(match.group(1)), normalized_text(match.group(2))


def parse_numbered_entries(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in [line for line in text.splitlines() if normalized_text(line)]:
        clean = normalized_text(line)
        match = re.match(r"^\[(\d+)\]\s*(.*)$", clean)
        if match:
            if current:
                current["details"] = "\n".join(current.pop("detail_lines"))
                current["parts"] = [
                    normalized_text(part)
                    for part in re.split(r"\s*>\s*", current["details"])
                    if normalized_text(part)
                ]
                entries.append(current)
            current = {
                "index": int(match.group(1)),
                "period": normalized_text(match.group(2)),
                "detail_lines": [],
            }
        elif current:
            current["detail_lines"].append(clean)
    if current:
        current["details"] = "\n".join(current.pop("detail_lines"))
        current["parts"] = [
            normalized_text(part)
            for part in re.split(r"\s*>\s*", current["details"])
            if normalized_text(part)
        ]
        entries.append(current)
    return entries


def parse_line_entries(text: str) -> list[dict[str, Any]]:
    records = []
    for index, line in enumerate(text.splitlines(), start=1):
        clean = normalized_text(line)
        if not clean:
            continue
        parts = [normalized_text(part) for part in re.split(r"\t+|，\s*", line)]
        records.append(
            {
                "index": index,
                "text": clean,
                "parts": [part for part in parts if part],
            }
        )
    return records


def find_standard_home_sections(soup: BeautifulSoup) -> dict[str, dict[str, Any]]:
    sections: dict[str, dict[str, Any]] = {}
    for title_element in soup.select(".index-title"):
        title = normalized_text(title_element.get_text(" ", strip=True))
        if not title:
            continue
        container = title_element.find_parent(class_="box-2-middle")
        content = container.select_one(".text") if isinstance(container, Tag) else None
        if not isinstance(content, Tag):
            continue
        links = [
            {
                "text": normalized_text(anchor.get_text(" ", strip=True)),
                "url": urljoin("https://faculty.hzau.edu.cn/", str(anchor.get("href"))),
            }
            for anchor in content.select("a[href]")
        ]
        sections[title] = {
            "title": title,
            "content_text": multiline_text(content),
            "links": links,
        }
    return sections


def replace_encrypted_text(element: Tag, decoded_fields: dict[str, str]) -> str:
    text = element.get_text(" ", strip=True)
    for span in element.select("span[_tsites_encrypt_field]"):
        identifier = str(span.get("id", ""))
        token = normalized_text(span.get_text(" ", strip=True))
        if decoded_fields.get(identifier):
            text = text.replace(token, decoded_fields[identifier])
    return normalized_text(text)


def parse_standard_home(
    raw_html: bytes,
    profile_url: str,
    decoded_fields: dict[str, str],
) -> dict[str, Any]:
    soup = BeautifulSoup(raw_html, "html.parser")
    raw_fields: list[dict[str, str]] = []
    mapped_fields: dict[str, list[str]] = defaultdict(list)
    unmapped_fields: dict[str, list[str]] = defaultdict(list)
    supervisor_roles: list[str] = []

    for field in soup.select(".gr-info .field .xx_p"):
        text = replace_encrypted_text(field, decoded_fields)
        pair = split_label_value(text)
        if pair:
            label, value = pair
            raw_fields.append({"label": label, "value": value})
            mapped_key = PROFILE_FIELD_MAP.get(label)
            add_multi(mapped_fields if mapped_key else unmapped_fields, mapped_key or label, value)
        elif text:
            supervisor_roles.append(text)

    raw_text = raw_html.decode("utf-8", errors="replace")
    image_match = re.search(r"\.addimg\(\s*[\"']([^\"']+)", raw_text)
    image_url = urljoin(profile_url, image_match.group(1)) if image_match else None

    language_links: dict[str, str] = {}
    for anchor in soup.select("a[href]"):
        label = normalized_text(anchor.get_text(" ", strip=True))
        href = str(anchor.get("href", ""))
        if label in {"English", "英文"} or "/en/" in href:
            language_links["english"] = urljoin(profile_url, href)
        elif label in {"中文", "中文版"} or "/zh_CN/" in href and label == "中文":
            language_links["chinese"] = urljoin(profile_url, href)

    home_sections = find_standard_home_sections(soup)
    normalized_home_sections: dict[str, Any] = {}
    for title, section in home_sections.items():
        key = HOME_SECTION_KEY_MAP.get(title, safe_component(title, "extra_section"))
        if key in {"education", "employment"}:
            section["entries"] = parse_numbered_entries(section["content_text"])
        elif key == "research_directions":
            section["records"] = section["links"] or [
                {"text": line, "url": None}
                for line in section["content_text"].splitlines()
                if line
            ]
        normalized_home_sections[key] = section

    contact_text = ""
    for block in soup.select(".box-1-middle"):
        if "其他联系方式" in block.get_text(" ") or "Other Contact Information" in block.get_text(" "):
            contact_text = replace_encrypted_text(block, decoded_fields)
            break

    title = normalized_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    meta = {}
    for name in ("keywords", "description"):
        element = soup.find("meta", attrs={"name": re.compile(f"^{name}$", re.I)})
        if isinstance(element, Tag):
            meta[name] = normalized_text(str(element.get("content", "")))

    return {
        "page_type": "faculty_homepage",
        "page_title": title,
        "profile_image_url": image_url,
        "supervisor_roles": supervisor_roles,
        "basic_info": dict(mapped_fields),
        "basic_info_source_labels": raw_fields,
        "additional_basic_info": dict(unmapped_fields),
        "other_contact_text": contact_text,
        "language_links": language_links,
        "home_sections": normalized_home_sections,
        "page_metadata": meta,
        "encrypted_fields": [
            {
                "id": str(span.get("id", "")),
                "encrypted_value": normalized_text(span.get_text(" ", strip=True)),
                "decoded_value": decoded_fields.get(str(span.get("id", ""))),
            }
            for span in soup.select("span[_tsites_encrypt_field]")
        ],
    }


def parse_internal_article(raw_html: bytes, profile_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(raw_html, "html.parser")
    info_list = soup.select_one("ul.jsxqul")
    name_element = info_list.select_one("em") if isinstance(info_list, Tag) else None
    name = normalized_text(name_element.get_text(" ", strip=True)) if name_element else ""
    raw_fields: list[dict[str, str]] = []
    mapped_fields: dict[str, list[str]] = defaultdict(list)
    unmapped_fields: dict[str, list[str]] = defaultdict(list)

    if isinstance(info_list, Tag):
        for item in info_list.select("li"):
            label_element = item.select_one("strong")
            value_element = item.select_one("span")
            if not label_element or not value_element:
                continue
            label = normalized_text(label_element.get_text(" ", strip=True))
            value = normalized_text(value_element.get_text(" ", strip=True))
            raw_fields.append({"label": label, "value": value})
            mapped_key = PROFILE_FIELD_MAP.get(label)
            add_multi(mapped_fields if mapped_key else unmapped_fields, mapped_key or label, value)
    if name:
        add_multi(mapped_fields, "chinese_name", name)

    image_url = None
    if isinstance(info_list, Tag):
        image_element = info_list.find_previous("img", src=True)
        if isinstance(image_element, Tag):
            image_url = urljoin(profile_url, str(image_element.get("src")))

    sections: dict[str, Any] = {}
    for heading in soup.select("h1.jsxqh3"):
        title = normalized_text(heading.get_text(" ", strip=True))
        fragments: list[str] = []
        links: list[dict[str, str]] = []
        sibling = heading.find_next_sibling()
        while isinstance(sibling, Tag) and not (
            sibling.name == "h1" and "jsxqh3" in (sibling.get("class") or [])
        ):
            text = multiline_text(sibling)
            if text:
                fragments.append(text)
            for anchor in sibling.select("a[href]"):
                links.append(
                    {
                        "text": normalized_text(anchor.get_text(" ", strip=True)),
                        "url": urljoin(profile_url, str(anchor.get("href"))),
                    }
                )
            sibling = sibling.find_next_sibling()
        content_text = "\n".join(fragments)
        key = INTERNAL_SECTION_KEY_MAP.get(title, safe_component(title, "extra_section"))
        section: dict[str, Any] = {
            "title": title,
            "content_text": content_text,
            "links": links,
        }
        if key in {"education", "employment", "research_outputs", "research_projects", "awards"}:
            section["entries"] = parse_line_entries(content_text)
        elif key == "research_fields":
            section["records"] = [
                {"text": line} for line in content_text.splitlines() if normalized_text(line)
            ]
        sections[key] = section

    title = normalized_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    return {
        "page_type": "internal_college_article",
        "page_title": title,
        "profile_image_url": image_url,
        "supervisor_roles": [],
        "basic_info": dict(mapped_fields),
        "basic_info_source_labels": raw_fields,
        "additional_basic_info": dict(unmapped_fields),
        "home_sections": sections,
        "language_links": {
            "english": urljoin(profile_url, str(anchor.get("href")))
            for anchor in soup.select("a[href]")
            if normalized_text(anchor.get_text(" ", strip=True)) == "English"
        },
    }


def parse_generic_page(raw_html: bytes, profile_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(raw_html, "html.parser")
    title = normalized_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    scope = (
        soup.select_one("#vsb_content")
        or soup.select_one(".v_news_content")
        or soup.select_one("article")
        or soup.select_one("main")
        or soup.body
    )
    links = []
    if isinstance(scope, Tag):
        links = [
            {
                "text": normalized_text(anchor.get_text(" ", strip=True)),
                "url": urljoin(profile_url, str(anchor.get("href"))),
            }
            for anchor in scope.select("a[href]")
        ]
    return {
        "page_type": "generic_fallback",
        "page_title": title,
        "main_content_text": multiline_text(scope) if isinstance(scope, Tag) else "",
        "main_content_links": links,
    }


def page_type(raw_html: bytes, final_url: str) -> str:
    soup = BeautifulSoup(raw_html, "html.parser")
    if soup.select_one(".gr-info .field .xx_p") or (
        urlsplit(final_url).hostname == "faculty.hzau.edu.cn" and soup.select_one(".gr-info")
    ):
        return "faculty_homepage"
    if soup.select_one("ul.jsxqul") or soup.select_one("h1.jsxqh3"):
        return "internal_college_article"
    return "generic_fallback"


def decode_encrypted_fields(
    raw_html: bytes,
    profile_url: str,
    client: HttpClient,
    key: str,
    raw_profile_dir: Path,
    errors: list[dict[str, Any]],
) -> dict[str, str]:
    soup = BeautifulSoup(raw_html, "html.parser")
    decoded: dict[str, str] = {}
    endpoint = urljoin(profile_url, "/system/resource/tsites/tsitesencrypt.jsp")
    for index, span in enumerate(soup.select("span[_tsites_encrypt_field]"), start=1):
        identifier = str(span.get("id", ""))
        token = normalized_text(span.get_text(" ", strip=True))
        if not identifier or not token or identifier in decoded:
            continue
        try:
            body, _ = client.get(
                endpoint,
                stage="email_decryption",
                profile_key_value=key,
                params={"id": identifier, "content": token, "mode": "8"},
                referer=profile_url,
            )
            payload = json.loads(body.decode("utf-8"))
            value = normalized_text(str(payload.get("content", "")))
            if value:
                decoded[identifier] = value
            atomic_write_bytes(raw_profile_dir / f"decoded_field_{index}.json", body)
        except Exception as exc:  # failure must remain local to this field
            errors.append(error_record("email_decryption", endpoint, exc, field_id=identifier))
    return decoded


def section_key_for(label: str, url: str) -> str | None:
    if label in SECTION_LABEL_MAP:
        return SECTION_LABEL_MAP[label]
    lowered = label.lower()
    if any(term in label for term in ("同专业", "推荐")) or "recommended" in lowered:
        return None
    path_parts = [part for part in urlsplit(url).path.split("/") if part]
    if "list" not in path_parts or "zh_CN" not in path_parts:
        return None
    try:
        locale_index = path_parts.index("zh_CN")
        segment = path_parts[locale_index + 1]
    except (ValueError, IndexError):
        return None
    if segment in {"zhym", "index", "yjfx"}:
        return None
    return f"extra_{safe_component(segment)}"


def discover_section_links(raw_html: bytes, profile_url: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(raw_html, "html.parser")
    discovered: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    used_keys: Counter[str] = Counter()
    profile_host = urlsplit(profile_url).hostname
    for anchor in soup.select("a[href]"):
        label = normalized_text(anchor.get_text(" ", strip=True))
        url = urljoin(profile_url, str(anchor.get("href", "")))
        if not label or url in seen_urls or urlsplit(url).hostname != profile_host:
            continue
        key = section_key_for(label, url)
        if not key:
            continue
        used_keys[key] += 1
        unique_key = key if used_keys[key] == 1 else f"{key}_{used_keys[key]}"
        discovered.append({"key": unique_key, "label": label, "url": url})
        seen_urls.add(url)
    return discovered


def pagination_info(soup: BeautifulSoup) -> tuple[int | None, int, int | None]:
    page_text = normalized_text(soup.get_text(" ", strip=True))
    match = re.search(r"共\s*(\d+)\s*条\s*(\d+)\s*/\s*(\d+)", page_text)
    if not match:
        return None, 1, None
    return int(match.group(1)), max(1, int(match.group(3))), int(match.group(2))


def pagination_url(first_url: str, page_number: int) -> str:
    if page_number <= 1:
        return first_url
    parsed = urlsplit(first_url)
    path = re.sub(r"/list/(?:index|\d+)\.htm$", f"/list/{page_number}.htm", parsed.path)
    if path == parsed.path:
        path = str(Path(parsed.path).with_name(f"{page_number}.htm"))
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def fetchable_http_url(base_url: str, href: str | None) -> str | None:
    """Resolve a real HTTP(S) link while ignoring UI-only pseudo-links."""
    if not href:
        return None
    href = href.strip()
    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
        return None
    resolved = urljoin(base_url, href)
    if urlsplit(resolved).scheme.lower() not in {"http", "https"}:
        return None
    return resolved


def extract_list_records(soup: BeautifulSoup, base_url: str) -> tuple[list[dict[str, Any]], str]:
    list_scope = soup.select_one("div.list.topline, div.list-pic.topline")
    content_scope = soup.select_one("div.content.topline")
    scope = list_scope or content_scope
    if not isinstance(scope, Tag):
        return [], ""
    records: list[dict[str, Any]] = []
    if isinstance(list_scope, Tag):
        for item in list_scope.select("ul li"):
            text = normalized_text(item.get_text(" ", strip=True))
            links = []
            for anchor in item.select("a[href]"):
                resolved = fetchable_http_url(base_url, str(anchor.get("href")))
                links.append(
                    {
                        "text": normalized_text(anchor.get_text(" ", strip=True)),
                        "raw_href": str(anchor.get("href")),
                        "url": resolved,
                    }
                )
            fetchable_links = [link for link in links if link["url"]]
            named_links = [link for link in fetchable_links if link["text"]]
            primary_link = named_links[0] if named_links else (fetchable_links[0] if fetchable_links else None)
            detail_url = primary_link["url"] if primary_link else None
            title = (primary_link["text"] if primary_link else "") or text
            images = []
            for image in item.select("img"):
                src = fetchable_http_url(base_url, str(image.get("src", "")))
                images.append(
                    {
                        "url": src,
                        "raw_src": str(image.get("src", "")),
                        "alt": normalized_text(str(image.get("alt", ""))),
                        "title": normalized_text(str(image.get("title", ""))),
                    }
                )
            if title:
                records.append(
                    {
                        "title": title,
                        "list_text": text,
                        "detail_url": detail_url,
                        "links": links,
                        "images": images,
                    }
                )
    return records, multiline_text(scope)


def parse_detail_page(raw_html: bytes, detail_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(raw_html, "html.parser")
    content_scope = soup.select_one("div.content.topline") or soup.select_one("article")
    title_element = soup.select_one(".content-title") or soup.select_one("h1")
    title = normalized_text(title_element.get_text(" ", strip=True)) if title_element else ""
    click_text = normalized_text(soup.select_one(".click").get_text(" ", strip=True)) if soup.select_one(".click") else ""
    published_match = re.search(r"发布时间\s*[：:]\s*([^\s]+)", click_text)
    field_records: list[dict[str, str]] = []
    fields_by_label: dict[str, list[str]] = defaultdict(list)
    if isinstance(content_scope, Tag):
        for paragraph in content_scope.select("p.indent0"):
            label_element = paragraph.find("b")
            if not isinstance(label_element, Tag):
                continue
            label_with_colon = normalized_text(label_element.get_text(" ", strip=True))
            label = label_with_colon.rstrip("：:").strip()
            full_text = normalized_text(paragraph.get_text(" ", strip=True))
            value = full_text[len(label_with_colon) :].strip() if full_text.startswith(label_with_colon) else full_text
            value = value.lstrip("：:").strip()
            field_records.append({"label": label, "value": value})
            add_multi(fields_by_label, label, value)

    links = []
    images = []
    if isinstance(content_scope, Tag):
        for anchor in content_scope.select("a[href]"):
            links.append(
                {
                    "text": normalized_text(anchor.get_text(" ", strip=True)),
                    "url": urljoin(detail_url, str(anchor.get("href"))),
                }
            )
        for image in content_scope.select("img"):
            images.append(
                {
                    "url": urljoin(detail_url, str(image.get("src", ""))),
                    "raw_src": str(image.get("src", "")),
                    "alt": normalized_text(str(image.get("alt", ""))),
                    "title": normalized_text(str(image.get("title", ""))),
                }
            )
    return {
        "title": title,
        "published_at": published_match.group(1) if published_match else None,
        "fields": field_records,
        "fields_by_label": dict(fields_by_label),
        "content_text": multiline_text(content_scope) if isinstance(content_scope, Tag) else "",
        "links": links,
        "images": images,
    }


def scrape_section(
    section: dict[str, str],
    profile_key_value: str,
    raw_profile_dir: Path,
    client: HttpClient,
    logger: logging.Logger,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    section_dir = raw_profile_dir / "sections" / safe_component(section["key"])
    first_body, first_fetch = client.get(
        section["url"],
        stage=f"section:{section['key']}:page:1",
        profile_key_value=profile_key_value,
    )
    atomic_write_bytes(section_dir / "page_1.html", first_body)
    first_soup = BeautifulSoup(first_body, "html.parser")
    declared_total, total_pages, current_page = pagination_info(first_soup)
    all_records: list[dict[str, Any]] = []
    page_records: list[dict[str, Any]] = []
    content_texts: list[str] = []
    seen: set[tuple[str | None, str]] = set()

    for page_number in range(1, total_pages + 1):
        page_url = pagination_url(section["url"], page_number)
        if page_number == 1:
            body, fetch_metadata = first_body, first_fetch
            soup = first_soup
        else:
            body, fetch_metadata = client.get(
                page_url,
                stage=f"section:{section['key']}:page:{page_number}",
                profile_key_value=profile_key_value,
            )
            atomic_write_bytes(section_dir / f"page_{page_number}.html", body)
            soup = BeautifulSoup(body, "html.parser")
        records, content_text = extract_list_records(soup, page_url)
        content_texts.append(content_text)
        page_records.append(
            {
                "page_number": page_number,
                "url": page_url,
                "raw_html_file": relative_path(section_dir / f"page_{page_number}.html"),
                "fetch": fetch_metadata,
                "record_count": len(records),
            }
        )
        for record in records:
            identity = (record["detail_url"], record["title"])
            if identity in seen:
                continue
            seen.add(identity)
            record["position"] = len(all_records) + 1
            all_records.append(record)

    list_count_reconciled = declared_total is None or declared_total == len(all_records)
    if not list_count_reconciled:
        exc = ValueError(
            f"Section {section['key']} reports {declared_total} records but "
            f"{len(all_records)} unique list records were extracted"
        )
        errors.append(error_record("section_count_reconciliation", section["url"], exc, section_key=section["key"]))

    for record in all_records:
        detail_url = record.get("detail_url")
        if not detail_url:
            record["detail_status"] = "not_linked"
            continue
        digest = hashlib.sha1(detail_url.encode("utf-8")).hexdigest()[:12]
        try:
            body, metadata = client.get(
                detail_url,
                stage=f"section:{section['key']}:detail",
                profile_key_value=profile_key_value,
                referer=section["url"],
            )
            content_type = metadata["content_type"].lower()
            is_html = "html" in content_type or body.lstrip().startswith((b"<!DOCTYPE", b"<html", b"<HTML"))
            extension = ".html" if is_html else ".bin"
            raw_path = section_dir / "details" / f"{record['position']:04d}_{digest}{extension}"
            atomic_write_bytes(raw_path, body)
            record["raw_file"] = relative_path(raw_path)
            record["fetch"] = metadata
            if is_html:
                record["detail"] = parse_detail_page(body, metadata["final_url"])
                record["detail_status"] = "success"
            else:
                record["detail_status"] = "downloaded_non_html"
        except Exception as exc:  # one detail must not stop its section
            record["detail_status"] = "failed"
            record["error"] = error_record(
                "section_detail", detail_url, exc, section_key=section["key"]
            )
            errors.append(record["error"])
            logger.warning(
                "DETAIL_FAILED profile=%s section=%s url=%s error=%s",
                profile_key_value,
                section["key"],
                detail_url,
                exc,
            )

    first_content = content_texts[0] if content_texts else ""
    empty_marker = "暂无内容" in first_content
    status = "partial" if errors else ("empty" if not all_records and empty_marker else "success")
    return (
        {
            "key": section["key"],
            "label": section["label"],
            "list_url": section["url"],
            "status": status,
            "declared_total": declared_total,
            "total_pages": total_pages,
            "first_page_reported_current_page": current_page,
            "records_extracted": len(all_records),
            "count_reconciled": list_count_reconciled,
            "content_text": first_content if not all_records else None,
            "list_pages": page_records,
            "records": all_records,
            "errors": errors,
        },
        errors,
    )


def scrape_english_home(
    english_url: str,
    profile_key_value: str,
    raw_profile_dir: Path,
    client: HttpClient,
    errors: list[dict[str, Any]],
) -> dict[str, Any] | None:
    try:
        body, fetch_metadata = client.get(
            english_url,
            stage="english_home",
            profile_key_value=profile_key_value,
        )
        raw_path = raw_profile_dir / "english_home.html"
        atomic_write_bytes(raw_path, body)
        decoded = decode_encrypted_fields(
            body, english_url, client, profile_key_value, raw_profile_dir / "english", errors
        )
        parsed = parse_standard_home(body, fetch_metadata["final_url"], decoded)
        parsed["url"] = fetch_metadata["final_url"]
        parsed["raw_html_file"] = relative_path(raw_path)
        parsed["fetch"] = fetch_metadata
        return parsed
    except Exception as exc:
        errors.append(error_record("english_home", english_url, exc))
        return None


def scrape_one_profile(
    profile: dict[str, Any],
    client: HttpClient,
    raw_root: Path,
    logger: logging.Logger,
) -> dict[str, Any]:
    key = profile["profile_key"]
    raw_profile_dir = raw_root / key
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    started_at = utc_now()
    body, fetch_metadata = client.get(
        profile["profile_url"],
        stage="profile_home",
        profile_key_value=key,
    )
    home_path = raw_profile_dir / "home.html"
    atomic_write_bytes(home_path, body)
    final_url = fetch_metadata["final_url"]
    detected_type = page_type(body, final_url)

    if detected_type == "faculty_homepage":
        decoded = decode_encrypted_fields(
            body, final_url, client, key, raw_profile_dir, errors
        )
        profile_data = parse_standard_home(body, final_url, decoded)
        discovered_sections = discover_section_links(body, final_url)
        section_results = []
        for section in discovered_sections:
            try:
                section_result, section_errors = scrape_section(
                    section, key, raw_profile_dir, client, logger
                )
                section_results.append(section_result)
                errors.extend(section_errors)
            except Exception as exc:  # one failed section must not stop later sections
                section_error = error_record(
                    "section", section["url"], exc, section_key=section["key"]
                )
                errors.append(section_error)
                section_results.append(
                    {
                        **section,
                        "status": "failed",
                        "records": [],
                        "errors": [section_error],
                    }
                )
                logger.warning(
                    "SECTION_FAILED profile=%s section=%s error=%s",
                    key,
                    section["key"],
                    exc,
                )
        profile_data["sections"] = section_results
        english_url = profile_data.get("language_links", {}).get("english")
        if english_url:
            profile_data["english_profile"] = scrape_english_home(
                english_url, key, raw_profile_dir, client, errors
            )
    elif detected_type == "internal_college_article":
        profile_data = parse_internal_article(body, final_url)
        profile_data["sections"] = []
    else:
        profile_data = parse_generic_page(body, final_url)
        profile_data["sections"] = []
        warnings.append(
            "Unknown profile template: raw HTML and generic main-content text were preserved"
        )

    extracted_names: set[str] = set()
    for values in profile_data.get("basic_info", {}).values():
        if isinstance(values, list):
            extracted_names.update(normalized_text(value) for value in values)
    name_matches = profile["name"] in extracted_names or profile["name"] in profile_data.get("page_title", "")
    if not name_matches:
        warnings.append(
            f"Manifest name {profile['name']!r} was not found in parsed identity fields"
        )

    status = "partial" if errors or detected_type == "generic_fallback" else "success"
    return {
        "profile_key": key,
        "manifest": profile,
        "status": status,
        "started_at_utc": started_at,
        "completed_at_utc": utc_now(),
        "source_url": profile["profile_url"],
        "final_url": final_url,
        "raw_html_file": relative_path(home_path),
        "fetch": fetch_metadata,
        "profile": profile_data,
        "validation": {
            "manifest_name_found": name_matches,
            "discovered_section_count": len(profile_data.get("sections", [])),
            "section_status_counts": dict(
                Counter(section.get("status", "unknown") for section in profile_data.get("sections", []))
            ),
            "error_count": len(errors),
            "warning_count": len(warnings),
        },
        "warnings": warnings,
        "errors": errors,
    }


def initial_state(manifest_path: Path) -> dict[str, Any]:
    return {
        "version": 1,
        "manifest_file": relative_path(manifest_path),
        "created_at_utc": utc_now(),
        "updated_at_utc": utc_now(),
        "profiles": {},
    }


def build_retry_command(args: argparse.Namespace) -> str:
    command = ["python", Path(__file__).name, "--retry-failed"]
    for option, default in PATH_OPTIONS.items():
        value = getattr(args, option[2:].replace("-", "_"))
        if value != default:
            command.extend([option, str(value)])
    return shlex.join(command)


def update_failure_queue(
    state: dict[str, Any],
    failures_path: Path,
    retry_command: str,
) -> dict[str, Any]:
    failed = []
    for key, record in state.get("profiles", {}).items():
        if record.get("status") not in {"failed", "partial", "in_progress", "interrupted"}:
            continue
        failed.append(
            {
                "profile_key": key,
                "name": record.get("name"),
                "department_name": record.get("department_name"),
                "profile_url": record.get("profile_url"),
                "status": record.get("status"),
                "attempt_count": record.get("attempt_count", 0),
                "last_attempt_at_utc": record.get("last_attempt_at_utc"),
                "errors": record.get("errors", []),
            }
        )
    payload = {
        "generated_at_utc": utc_now(),
        "failed_or_partial_profile_count": len(failed),
        "retry_command": retry_command,
        "profiles": failed,
    }
    atomic_write_json(failures_path, payload)
    return payload


def rebuild_combined_output(
    result_dir: Path,
    combined_path: Path,
    state: dict[str, Any],
    manifest_keys: list[str],
) -> dict[str, Any]:
    professors = []
    unreadable = []
    state_profiles = state.get("profiles", {})
    for key in manifest_keys:
        path = result_dir / f"{key}.json"
        try:
            checkpoint = read_json(path, None)
            if checkpoint is None:
                continue
            if checkpoint.get("profile_key") != key:
                raise ValueError("Checkpoint profile_key differs from filename")
            professors.append(checkpoint)
        except Exception as exc:
            unreadable.append({"file": relative_path(path), "error": str(exc)})
    payload = {
        "generated_at_utc": utc_now(),
        "manifest_professor_count": len(manifest_keys),
        "stored_professor_count": len(professors),
        "state_status_counts": dict(
            Counter(state_profiles[key].get("status", "unknown") for key in manifest_keys if key in state_profiles)
        ),
        "unreadable_result_files": unreadable,
        "professors": professors,
    }
    atomic_write_json(combined_path, payload)
    return payload


def select_profiles(
    profiles: list[dict[str, Any]],
    state: dict[str, Any],
    names: set[str],
    retry_failed: bool,
    force: bool,
    limit: int | None,
) -> tuple[list[dict[str, Any]], int]:
    failed_keys = {
        key
        for key, record in state.get("profiles", {}).items()
        if record.get("status") in {"failed", "partial", "in_progress", "interrupted"}
    }
    selected = []
    skipped_success = 0
    for profile in profiles:
        key = profile["profile_key"]
        if names and profile["name"] not in names:
            continue
        if retry_failed and key not in failed_keys:
            continue
        prior_status = state.get("profiles", {}).get(key, {}).get("status")
        if prior_status == "success" and not force:
            skipped_success += 1
            continue
        selected.append(profile)
        if limit is not None and len(selected) >= limit:
            break
    return selected, skipped_success


def positive_limit(value: str) -> int:
    limit = int(value)
    if limit < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return limit


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    for option, default in PATH_OPTIONS.items():
        parser.add_argument(option, type=Path, default=default)
    parser.add_argument("--limit", type=positive_limit, help="Maximum profiles to select (at least 1)")
    parser.add_argument(
        "--names",
        help="Comma-separated source names to scrape (useful for a pilot)",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Only retry profiles marked failed, partial, in_progress or interrupted",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-scrape profiles already marked successful",
    )
    parser.add_argument("--delay", type=float, default=0.5, help="Minimum delay between requests")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    return parser


def main() -> int:
    args = build_argument_parser().parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logger, log_path = configure_logging(args.log_dir, run_id)
    event_log = JsonlEventLog(args.log_dir / "events.jsonl", run_id)
    client = HttpClient(args.delay, args.timeout, args.max_attempts, event_log)
    manifest, all_profiles = load_manifest(args.manifest)
    manifest_keys = sorted(profile["profile_key"] for profile in all_profiles)
    retry_command = build_retry_command(args)
    state = read_json(args.state, initial_state(args.manifest))
    names = {
        normalized_text(name)
        for name in (args.names.split(",") if args.names else [])
        if normalized_text(name)
    }
    selected, skipped_success = select_profiles(
        all_profiles,
        state,
        names,
        args.retry_failed,
        args.force,
        args.limit,
    )
    if names:
        manifest_names = {profile["name"] for profile in all_profiles}
        missing_names = sorted(names - manifest_names)
        if missing_names:
            logger.warning("Requested names absent from manifest: %s", ", ".join(missing_names))

    args.result_dir.mkdir(parents=True, exist_ok=True)
    logger.info(
        "RUN_START id=%s manifest=%s total=%d selected=%d skipped_success=%d",
        run_id,
        args.manifest,
        len(all_profiles),
        len(selected),
        skipped_success,
    )
    event_log.write(
        "run_start",
        manifest=relative_path(args.manifest),
        manifest_total=len(all_profiles),
        selected=len(selected),
        skipped_success=skipped_success,
    )

    run_status_counts: Counter[str] = Counter()
    for position, profile in enumerate(selected, start=1):
        key = profile["profile_key"]
        previous = state.get("profiles", {}).get(key, {})
        state.setdefault("profiles", {})[key] = {
            **previous,
            "name": profile["name"],
            "department_name": profile["department_name"],
            "profile_url": profile["profile_url"],
            "status": "in_progress",
            "attempt_count": int(previous.get("attempt_count", 0)) + 1,
            "last_attempt_at_utc": utc_now(),
        }
        state["updated_at_utc"] = utc_now()
        atomic_write_json(args.state, state)
        logger.info(
            "PROFILE_START %d/%d key=%s name=%s department=%s",
            position,
            len(selected),
            key,
            profile["name"],
            profile["department_name"],
        )
        event_log.write(
            "profile_start",
            profile_key=key,
            name=profile["name"],
            department=profile["department_name"],
            url=profile["profile_url"],
        )
        try:
            result = scrape_one_profile(profile, client, args.raw_dir, logger)
            output_path = args.result_dir / f"{key}.json"
            atomic_write_json(output_path, result)
            status = result["status"]
            state["profiles"][key].update(
                {
                    "status": status,
                    "completed_at_utc": utc_now(),
                    "result_file": relative_path(output_path),
                    "errors": result["errors"],
                    "warning_count": len(result["warnings"]),
                }
            )
            logger.info(
                "PROFILE_DONE key=%s name=%s status=%s sections=%d errors=%d",
                key,
                profile["name"],
                status,
                result["validation"]["discovered_section_count"],
                result["validation"]["error_count"],
            )
            event_log.write(
                "profile_done",
                profile_key=key,
                name=profile["name"],
                status=status,
                result_file=relative_path(output_path),
                error_count=len(result["errors"]),
            )
        except KeyboardInterrupt:
            failure = {
                "timestamp_utc": utc_now(),
                "stage": "profile",
                "url": profile["profile_url"],
                "error_type": "KeyboardInterrupt",
                "message": "Run interrupted; this profile is safe to retry",
            }
            state["profiles"][key].update(
                {
                    "status": "interrupted",
                    "completed_at_utc": utc_now(),
                    "errors": [failure],
                }
            )
            state["updated_at_utc"] = utc_now()
            atomic_write_json(args.state, state)
            update_failure_queue(state, args.failures, retry_command)
            rebuild_combined_output(args.result_dir, args.combined_output, state, manifest_keys)
            logger.warning("RUN_INTERRUPTED profile=%s name=%s", key, profile["name"])
            event_log.write(
                "run_interrupted",
                profile_key=key,
                name=profile["name"],
                url=profile["profile_url"],
            )
            raise
        except Exception as exc:  # a failed profile must not stop the workflow
            status = "failed"
            failure = error_record("profile", profile["profile_url"], exc)
            state["profiles"][key].update(
                {
                    "status": "failed",
                    "completed_at_utc": utc_now(),
                    "errors": [failure],
                }
            )
            logger.exception(
                "PROFILE_FAILED key=%s name=%s url=%s",
                key,
                profile["name"],
                profile["profile_url"],
            )
            event_log.write(
                "profile_failed",
                profile_key=key,
                name=profile["name"],
                url=profile["profile_url"],
                error_type=type(exc).__name__,
                message=str(exc),
            )
        run_status_counts[status] += 1
        state["updated_at_utc"] = utc_now()
        atomic_write_json(args.state, state)
        update_failure_queue(state, args.failures, retry_command)
        rebuild_combined_output(args.result_dir, args.combined_output, state, manifest_keys)

    failure_queue = update_failure_queue(state, args.failures, retry_command)
    combined = rebuild_combined_output(args.result_dir, args.combined_output, state, manifest_keys)
    summary = {
        "run_id": run_id,
        "started_profiles": len(selected),
        "run_status_counts": dict(run_status_counts),
        "skipped_success": skipped_success,
        "manifest_professor_count": len(all_profiles),
        "stored_professor_count": combined["stored_professor_count"],
        "state_status_counts": combined["state_status_counts"],
        "failed_or_partial_profile_count": failure_queue["failed_or_partial_profile_count"],
        "http_request_count": client.request_count,
        "http_request_failure_count": client.request_failure_count,
        "log_file": relative_path(log_path),
        "event_log_file": relative_path(event_log.path),
        "state_file": relative_path(args.state),
        "failure_queue_file": relative_path(args.failures),
        "combined_output_file": relative_path(args.combined_output),
        "completed_at_utc": utc_now(),
    }
    atomic_write_json(args.summary_output, summary)
    logger.info("RUN_DONE %s", json.dumps(summary, ensure_ascii=False))
    event_log.write("run_done", **summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if run_status_counts["failed"] or run_status_counts["partial"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
