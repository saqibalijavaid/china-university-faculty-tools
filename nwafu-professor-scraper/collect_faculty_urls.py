"""Discover faculty profile URLs from the NWAFU English faculty index.

This script is stage one of the scraper. It makes a single request to the
faculty index, extracts detail-page URLs, removes duplicates while preserving
their page order, and saves them as a JSON array.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup


INDEX_URL = "https://dkxy.nwafu.edu.cn/en/Faculty/index.htm"
DEFAULT_OUTPUT_FILE = "faculty_urls.json"

# The index is served from nwafu.edu.cn but currently links to detail pages on
# the university's nwsuaf.edu.cn hostname. Accept both official hostnames so
# relative links and future hostname changes continue to work.
ALLOWED_PROFILE_HOSTS = {
    "dkxy.nwafu.edu.cn",
    "dkxy.nwsuaf.edu.cn",
}

PROFILE_PATH = re.compile(
    r"^/en/Faculty/([0-9a-f]{32})\.htm$",
    re.IGNORECASE,
)

USER_AGENT = (
    "Mozilla/5.0 (compatible; NWAFUFacultyResearch/1.0; "
    "+https://dkxy.nwafu.edu.cn/en/Faculty/index.htm)"
)


def extract_faculty_urls(
    html: str | bytes,
    source_url: str = INDEX_URL,
) -> tuple[list[str], int]:
    """Extract unique profile URLs and return their duplicate-link count.

    The source page contains empty anchors, repeated links, and some incorrect
    visible link text. The detail URL's 32-character ID is therefore used as
    the reliable identity; anchor text is deliberately ignored.
    """

    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    seen_profile_ids: set[str] = set()
    duplicate_count = 0

    for anchor in soup.select("a[href]"):
        href = anchor.get("href")

        if not isinstance(href, str) or not href.strip():
            continue

        resolved = urlsplit(urljoin(source_url, href.strip()))
        hostname = (resolved.hostname or "").lower()
        profile_match = PROFILE_PATH.fullmatch(resolved.path)

        if resolved.scheme not in {"http", "https"}:
            continue

        if hostname not in ALLOWED_PROFILE_HOSTS:
            continue

        if profile_match is None:
            continue

        profile_id = profile_match.group(1).lower()

        if profile_id in seen_profile_ids:
            duplicate_count += 1
            continue

        seen_profile_ids.add(profile_id)

        # Normalize to HTTPS and remove query strings/fragments so every saved
        # value is a stable detail-page URL.
        urls.append(
            urlunsplit(
                (
                    "https",
                    hostname,
                    resolved.path,
                    "",
                    "",
                )
            )
        )

    return urls, duplicate_count


def fetch_faculty_index(
    source_url: str = INDEX_URL,
    timeout: float = 30,
) -> bytes:
    """Fetch the faculty index and return its raw HTML."""

    response = requests.get(
        source_url,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    response.raise_for_status()
    return response.content


def save_urls(urls: Sequence[str], output_file: str | os.PathLike[str]) -> None:
    """Atomically save the URL sequence as a UTF-8 JSON array."""

    destination = Path(output_file)
    destination.parent.mkdir(parents=True, exist_ok=True)

    file_descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=destination.name + ".",
        suffix=".tmp",
    )
    temporary_file = Path(temporary_name)

    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
            json.dump(list(urls), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_file, destination)
    except BaseException:
        temporary_file.unlink(missing_ok=True)
        raise


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Fetch the NWAFU faculty index and save every unique linked "
            "professor detail-page URL."
        )
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=DEFAULT_OUTPUT_FILE,
        help=f"JSON file to write (default: {DEFAULT_OUTPUT_FILE})",
    )
    parser.add_argument(
        "--source-url",
        default=INDEX_URL,
        help=f"faculty index URL (default: {INDEX_URL})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30,
        help="request timeout in seconds (default: 30)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)

    try:
        html = fetch_faculty_index(arguments.source_url, arguments.timeout)
        urls, duplicate_count = extract_faculty_urls(html, arguments.source_url)
    except requests.RequestException as error:
        print(f"Could not fetch {arguments.source_url}: {error}", file=sys.stderr)
        return 1

    # A layout/domain change should never silently replace a good URL file with
    # an empty list.
    if not urls:
        print(
            "No faculty profile URLs were found; the output file was left "
            "unchanged.",
            file=sys.stderr,
        )
        return 1

    try:
        save_urls(urls, arguments.output_file)
    except OSError as error:
        print(f"Could not save {arguments.output_file}: {error}", file=sys.stderr)
        return 1

    print(f"Found {len(urls)} unique faculty profile URL(s)")
    print(f"Ignored {duplicate_count} duplicate profile link(s)")
    print(f"Saved to {arguments.output_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
