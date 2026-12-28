# NWAFU Professor Scraper

This tool collects public English-language faculty profiles from Northwest A&F University's College of Animal Science and Technology. It reads the college's [faculty index](https://dkxy.nwafu.edu.cn/en/Faculty/index.htm), fetches linked detail pages, and saves structured JSON, raw HTML, and a scrape audit. An optional Excel export includes a summary sheet and the complete JSON of each successful profile.

Part of [China University Faculty Tools](../README.md).

## Contents

- [What it collects](#what-it-collects)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Output](#output)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Responsible use](#responsible-use)
- [License](#license)

## What it collects

The collector scans one index page for links to `/en/Faculty/<32-hex-digit-id>.htm` on `dkxy.nwafu.edu.cn` or `dkxy.nwsuaf.edu.cn`. It resolves relative links, accepts HTTP or HTTPS, and saves HTTPS URLs without query strings or fragments. The first link for each case-insensitive ID wins, even across hosts. The collector ignores anchor text, so a valid link with an empty or incorrect label still qualifies. Names without matching profile links fall outside the collection.

The scraper reads the selected profile content and uses the page's headings to organize it. The examples below are fictional. Missing names and page titles can be `null`, and lists can be empty.

| Field | Description | Example |
| --- | --- | --- |
| `name` | Name from an `h1` heading, skipping generic labels such as Faculty and English | `"Zhang San"` |
| `page_title` | HTML title | `"Faculty"` |
| `emails` | Addresses in the content text and `mailto:` links | `["zhangsan@example.edu.cn"]` |
| `phones` | Labeled numbers, including fax numbers, and `tel:` links | `["555-0100"]` |
| `addresses` | Address lines and values from labels containing `address` | `["Room 101, Example College"]` |
| `academic_titles` | Recognized titles in the first 4,000 content characters | `["Professor", "Doctoral Supervisor"]` |
| `institutions` | Up to 10 distinct text fragments mentioning an institution in the same 4,000 characters | `["PhD, Example University"]` |
| `labeled_fields` | Short labels and their distinct values | `[{"label":"Office","normalized_label":"office","values":["Room 101"]}]` |
| `normalized_sections` | Distinct entries grouped by recognized heading | `{"research_interests":["Animal nutrition"]}` (excerpt) |
| `sections` | Ordered headings, text, and paragraph, list, or table blocks | `{"heading":"Research Interests","normalized_heading":"research_interests"}` (excerpt) |
| `links` | Anchors in the content, with original references and resolved URLs | `{"text":"CV","href":"/cv.pdf","url":"https://example.edu.cn/cv.pdf"}` (excerpt) |
| `images` | Image references, alternative text, titles, and dimensions | `{"src":"photo.jpg","alt":"Portrait"}` (excerpt) |
| `attachments` | Content links with recognized file extensions | `{"href":"/cv.pdf"}` (excerpt) |
| `metadata` | Page-wide `meta` tag attributes | `{"name":"description","content":"Faculty profile"}` (excerpt) |
| `content_text` | Text from the selected content container | `"Professor\nAnimal nutrition"` |
| `full_page_text` | Text from the whole page, including surrounding content | `"Faculty\nZhang San\nProfessor\nAnimal nutrition"` |
| `audit` | Per-profile counts and extraction warnings | `{"section_count":2,"warnings":[]}` (excerpt) |

The scraper records references to images and attachments without downloading them. Both text fields retain repeated lines in order, normalize whitespace, and exclude scripts, styles, `noscript` elements, and templates. Use the saved HTML for the original response body.

## Requirements

- Python 3.10 or later with `venv` and `pip`. The pinned version of `requests` requires 3.10 or later. CI runs the tests on Python 3.10 to 3.13.
- Git for cloning and write access to the output directories. The commands below cover macOS, Linux, and Windows.
- Network access for package installation and live collection. The index and profile requests use the two university hosts listed above. Local reparsing, Excel export, and unit tests run offline.

| Dependency | Use |
| --- | --- |
| `beautifulsoup4==4.15.0` | Parses index and profile HTML with Python's `html.parser`. |
| `openpyxl==3.1.5` | Writes and reopens the Excel workbook. |
| `requests==2.34.2` | Fetches the index and profile pages over HTTP or HTTPS. |

## Installation

Clone the repository and enter the tool directory.

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/nwafu-professor-scraper
```

On macOS or Linux, create and activate the virtual environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows, use PowerShell.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

For Windows Command Prompt, use these commands instead.

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
```

With the environment active, check the Python version and install the dependencies.

```bash
python --version
pip install -r requirements.txt
```

Run the remaining commands from this directory. In a new terminal, activate the existing `.venv` again.

## Configuration

The tool has no configuration files or tool-specific environment variables. Relative paths use the current working directory. All positional arguments are optional and must appear in the order shown. To change only the second path, supply the first one too.

Each script accepts `-h` or `--help` to print usage and exit.

```bash
python collect_faculty_urls.py --help
python scrape_professors.py --help
python json_to_excel.py --help
```

### collect_faculty_urls.py

| Argument | Default | Effect |
| --- | --- | --- |
| `output_file` | `faculty_urls.json` | Write a UTF-8 JSON array of URL strings. |
| `--source-url` | `https://dkxy.nwafu.edu.cn/en/Faculty/index.htm` | Fetch this index and use it as the base for relative links. The same profile host and path filters apply. |
| `--timeout` | `30` | Request timeout in seconds. Use a positive number. |

### scrape_professors.py

| Argument | Default | Effect |
| --- | --- | --- |
| `urls_file` | `faculty_urls.json` | Read a nonempty UTF-8 JSON array of URL strings. |
| `output_file` | `professors.json` | Read existing results here, then write the updated JSON array. |
| `--raw-dir` | `raw_html` | Store and look up HTML by profile ID. |
| `--audit-file` | `scrape_audit.json` | Write the run's audit report. |
| `--delay` | `1.0` | Seconds to wait before each profile fetch after the first. Accepts zero or a positive number. |
| `--timeout` | `45.0` | Timeout in seconds per request. The parser accepts zero, but Requests requires a positive value. |
| `--retries` | `2` | Additional attempts on transient failures. Use a nonnegative integer. |
| `--limit` | Unlimited | Maximum number of profiles to fetch in this run. Use a positive integer. |
| `--refresh` | Off | Fetch existing successes again, subject to the limit. |
| `--reparse-only` | Off | Skip network requests and reparse eligible saved successes. |

For a custom URL list, use absolute HTTP or HTTPS URLs on `dkxy.nwafu.edu.cn` or `dkxy.nwsuaf.edu.cn` with the path `/en/Faculty/<32-hex-digit-id>.htm`. The scraper validates every entry before fetching. An invalid URL stops initialization. The scraper keeps the first URL for each case-insensitive ID.

### json_to_excel.py

| Argument | Default | Effect |
| --- | --- | --- |
| `input_file` | `professors.json` | Read a UTF-8 JSON array with at least one successful record. Each success needs a unique string `id`. |
| `output_file` | `professors.xlsx` | Write the verified workbook. |

### Source settings

The scripts define these constants. The path constants correspond to the CLI defaults above.

| File | Name | Default and effect |
| --- | --- | --- |
| `collect_faculty_urls.py` | `INDEX_URL`, `DEFAULT_OUTPUT_FILE` | Faculty index URL and `faculty_urls.json`. |
| `collect_faculty_urls.py` | `ALLOWED_PROFILE_HOSTS`, `PROFILE_PATH` | Both scripts use the two college hosts and case-insensitive path pattern `^/en/Faculty/([0-9a-f]{32})\.htm$`. |
| `collect_faculty_urls.py` | `USER_AGENT` | Both network stages send `Mozilla/5.0 (compatible; NWAFUFacultyResearch/1.0; +https://dkxy.nwafu.edu.cn/en/Faculty/index.htm)`. |
| `scrape_professors.py` | `DEFAULT_URLS_FILE`, `DEFAULT_OUTPUT_FILE`, `DEFAULT_RAW_DIRECTORY`, `DEFAULT_AUDIT_FILE` | `faculty_urls.json`, `professors.json`, `raw_html`, `scrape_audit.json` respectively. |
| `scrape_professors.py` | `PARSER_VERSION` | `4`. A different or missing version on a saved success triggers a local reparse when possible. |
| `scrape_professors.py` | `BLOCK_TAGS` | `h1` through `h6`, `p`, `ul`, `ol`, and `table` define structured blocks. |
| `scrape_professors.py` | `EMAIL_PATTERN`, `PHONE_LABEL_PATTERN`, `PHONE_VALUE_PATTERN`, `ADDRESS_LABEL_PATTERN` | Regular expressions for email addresses, phone and fax labels, number formats, and address labels. |
| `scrape_professors.py` | `ATTACHMENT_SUFFIXES` | `.csv`, `.doc`, `.docx`, `.pdf`, `.ppt`, `.pptx`, `.rar`, `.rtf`, `.txt`, `.xls`, `.xlsx`, `.zip` identify attachment links. |
| `scrape_professors.py` | `NORMALIZED_CATEGORIES`, `HEADING_RULES` | The 14 keys shown in the example record and the English heading patterns that populate them. |
| `scrape_professors.py` | `ACADEMIC_TITLE_RULES` | Associate Professor, Assistant Professor, Professor, Lecturer, Researcher, and Doctoral Supervisor. |
| `json_to_excel.py` | `DEFAULT_INPUT_FILE`, `DEFAULT_OUTPUT_FILE` | `professors.json` and `professors.xlsx`. |
| `json_to_excel.py` | `IMPORTANT_HEADERS`, `HEADING_ALIASES` | The 19 columns on Professors and the patterns used to include matching `other` sections. |
| `json_to_excel.py` | `EXCEL_CELL_UTF16_LIMIT`, `COMPLETE_JSON_CHUNK_UTF16_LIMIT` | 32,767 UTF-16 units per cell and 30,000 units per complete JSON chunk. |

## Usage

The sample console output uses two fictional profiles and one duplicate link. Actual counts depend on the index and your saved results.

### 1. Collect profile URLs

```bash
python collect_faculty_urls.py
```

The collector requests the index once. A request failure or an empty match set leaves any existing URL file intact.

```text
Found 2 unique faculty profile URL(s)
Ignored 1 duplicate profile link(s)
Saved to faculty_urls.json
```

### 2. Scrape profiles

Start with one fetch to check the output.

```bash
python scrape_professors.py --limit 1
```

```text
[1/2] Fetching https://dkxy.nwafu.edu.cn/en/Faculty/0123456789abcdef0123456789abcdef.htm
  Saved Zhang San; 76 content characters

Scrape summary
  Input URLs: 2
  Fetched this run: 1
  Reparsed from saved HTML: 0
  pending: 1
  success: 1
  Audit: every input URL has exactly one result record
  Results: professors.json
  Raw HTML: raw_html
  Audit report: scrape_audit.json
```

Continue with all eligible profiles, or use this command from the start for a full run.

```bash
python scrape_professors.py
```

The scraper writes one record per unique input ID before fetching. It preserves matching records, updates their URLs and positions, and creates `pending` records for new IDs. IDs removed from the input disappear from the results. The scraper saves the results after each completed profile fetch or successful reparse. After an interruption, rerun with the same paths. The audit is written at the end of a run and may be stale after an interruption.

Requests run sequentially. Request failures without an HTTP status, HTTP 429, and HTTP 5xx trigger retries. The waits are 1, 2, and 4 seconds, then 8 seconds for each further retry. The default allows three attempts including the initial request. Other 4xx responses end the retry loop. On a 404 from either college host, the scraper tries the same URL on the other host once, with no retries.

### Resume, refresh, or reparse

| Command | Behavior |
| --- | --- |
| `python scrape_professors.py` | Check the saved HTML for each success. Skip current successes with a matching SHA-256 hash and reparse older successes with a matching hash. Fetch again if the HTML is missing, unreadable, or fails the hash check, or if reparsing fails. Retry pending and failed records. |
| `python scrape_professors.py --limit 3` | Stop at the next eligible fetch after processing three profiles over the network. Retries and the alternate host count toward the same profile. Local reparses do not consume the limit. |
| `python scrape_professors.py --refresh` | Fetch all profiles again. A failed refresh replaces the prior success with an `error`, `save_error`, or `parse_error` record. |
| `python scrape_professors.py --reparse-only` | Reparse only successes with an older or missing parser version and verified HTML. Skip current successes, pending records, and failures. If reparsing fails, the saved record remains in place. The audit reports HTML integrity issues without fetching. |

To refresh just the first three profiles, run

```bash
python scrape_professors.py --refresh --limit 3
```

Repeating that command starts from the first profile again. Combining `--refresh` with `--reparse-only` skips both fetching and reparsing. The scraper still seeds the results and runs the audit.

### 3. Export to Excel

```bash
python json_to_excel.py
```

The exporter includes only successes. After the one-profile test run, the output would look like this.

```text
Exported 1 successful professor record(s)
Excluded 1 non-success record(s) as requested
Workbook sheets: Professors, Complete Data
Lossless Complete Data reconstruction verified for every record
Readable cells redirected to Complete Data due to size: 0
Saved to professors.xlsx
```

### Custom paths and request settings

This alternative pipeline uses a separate directory. The scripts create missing output directories. Reuse the same paths on subsequent runs.

```bash
python collect_faculty_urls.py data/faculty_urls.json --source-url https://dkxy.nwafu.edu.cn/en/Faculty/index.htm --timeout 30
python scrape_professors.py data/faculty_urls.json data/professors.json --raw-dir data/raw_html --audit-file data/scrape_audit.json --delay 2 --timeout 45 --retries 2 --limit 3
python json_to_excel.py data/professors.json data/professors.xlsx
```

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success or help. A scrape can exit successfully with pending records or extraction warnings. |
| `1` | Collection failed, scrape initialization failed, the audit found integrity issues, a record has status `error`, `save_error`, or `parse_error`, or Excel export failed. |
| `2` | Invalid command-line arguments reported by `argparse`. |

## Output

| Default path | Format | Contents |
| --- | --- | --- |
| `faculty_urls.json` | UTF-8 JSON array | Unique profile URLs in index order. |
| `professors.json` | UTF-8 JSON array | One record per unique input ID, including pending and failed profiles. |
| `raw_html/` | Directory | Saved response bodies. Files from earlier runs can remain here. |
| `raw_html/<profile-id>.html` | Bytes | Response content saved before parsing, including pages that later fail to parse. |
| `scrape_audit.json` | UTF-8 JSON object | Status counts, integrity checks, extraction totals, warnings, and non-success records. |
| `professors.xlsx` | Excel workbook | Two sheets containing successful records only. |

The scripts use temporary files alongside their destinations and replace each destination atomically. JSON and HTML writes use `<filename>.<random>.tmp`. The workbook uses `<stem>.<random>.xlsx` and replaces the destination after verification.

[.gitignore](.gitignore) excludes the default outputs to keep generated data and personal details out of the repository. It also excludes Excel lock files, virtual environments, Python caches, and `.DS_Store`. Custom filenames and leftover temporary files may need separate exclusions.

### Profile records

Every record has a lowercase `id`, a one-based `source_index` in the deduplicated list, the input `url`, and a `status`.

| Status | Additional fields |
| --- | --- |
| `pending` | None for a newly seeded record. |
| `error` | `fetched_at`, `attempts`, `http_status`, `error`, `alternate_url_attempted`, and `alternate_error`. The status code can be null for a connection failure. If the alternate host also fails, the status code describes the original request. |
| `save_error` | The scraper fetched the response but could not save the HTML. The record includes `fetched_at`, `attempts`, `http_status`, `final_url`, `content_type`, `response_encoding`, `response_bytes`, `content_sha256`, and `error`. |
| `parse_error` | The scraper saved the HTML but parsing failed. The record includes the same fields as `save_error` plus `raw_html_file` and `parser_version`. |
| `success` | The profile fields in [What it collects](#what-it-collects) plus the fetch and parser details shown below. |

Timestamps use UTC. `attempts` counts fetch attempts for the profile, including the alternate host. `final_url` records the response URL after redirects or fallback. `response_encoding` comes from Requests. The scraper parses the response bytes directly. `content_sha256` hashes those bytes. The saved path is relative to the working directory when possible.

Here is one complete fictional record from a synthetic page. The URL and contact details are examples.

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "source_index": 1,
  "url": "https://dkxy.nwafu.edu.cn/en/Faculty/0123456789abcdef0123456789abcdef.htm",
  "final_url": "https://dkxy.nwafu.edu.cn/en/Faculty/0123456789abcdef0123456789abcdef.htm",
  "fetched_at": "2026-12-27T19:03:29+00:00",
  "attempts": 1,
  "http_status": 200,
  "content_type": "text/html; charset=utf-8",
  "response_encoding": "utf-8",
  "response_bytes": 206,
  "raw_html_file": "raw_html/0123456789abcdef0123456789abcdef.html",
  "content_sha256": "6d8480939a0c060682c1e8b22d6cd5cefa3d9f7ea8d00c6ebb4d940bdb0d6aba",
  "status": "success",
  "parser_version": 4,
  "parsed_at": "2026-12-27T19:03:29+00:00",
  "name": "Zhang San",
  "page_title": "Faculty",
  "emails": ["zhangsan@example.edu.cn"],
  "phones": [],
  "addresses": [],
  "academic_titles": ["Professor"],
  "institutions": [],
  "labeled_fields": [
    {"label": "Email", "normalized_label": "email", "values": ["zhangsan@example.edu.cn"]}
  ],
  "normalized_sections": {
    "personal_information": [],
    "education": [],
    "work_experience": [],
    "education_and_employment": [],
    "research_interests": ["Animal nutrition"],
    "projects_and_grants": [],
    "publications": [],
    "awards_and_achievements": [],
    "teaching_and_courses": [],
    "team_and_platform": [],
    "patents": [],
    "professional_service": [],
    "presentations": [],
    "contact_information": []
  },
  "sections": [
    {
      "heading": null,
      "normalized_heading": "profile",
      "blocks": [
        {
          "type": "paragraph",
          "text": "Professor",
          "lines": ["Professor"],
          "emphasized_text": null,
          "links": [],
          "images": []
        },
        {
          "type": "paragraph",
          "text": "Email: zhangsan@example.edu.cn",
          "lines": ["Email: zhangsan@example.edu.cn"],
          "emphasized_text": null,
          "links": [],
          "images": []
        }
      ],
      "text": "Professor\nEmail: zhangsan@example.edu.cn"
    },
    {
      "heading": "Research Interests",
      "normalized_heading": "research_interests",
      "blocks": [
        {
          "type": "paragraph",
          "text": "Animal nutrition",
          "lines": ["Animal nutrition"],
          "emphasized_text": null,
          "links": [],
          "images": []
        }
      ],
      "text": "Animal nutrition"
    }
  ],
  "links": [],
  "images": [],
  "attachments": [],
  "metadata": [],
  "content_text": "Professor\nEmail: zhangsan@example.edu.cn\nResearch Interests\nAnimal nutrition",
  "full_page_text": "Faculty\nZhang San\nProfessor\nEmail: zhangsan@example.edu.cn\nResearch Interests\nAnimal nutrition",
  "audit": {
    "content_characters": 76,
    "full_page_characters": 94,
    "section_count": 2,
    "recognized_section_count": 1,
    "unclassified_section_count": 0,
    "block_count": 3,
    "table_count": 0,
    "link_count": 0,
    "image_count": 0,
    "attachment_count": 0,
    "labeled_field_count": 1,
    "warnings": []
  }
}
```

The first section always has a null heading and the category `profile`. It holds blocks before the first detected heading. Unrecognized HTML headings and short, fully emphasized headings can start an `other` section. Recognized sections contribute paragraph lines, list items, and table rows to the corresponding arrays in `normalized_sections`. Entries are deduplicated without regard to case.

Paragraph blocks include `lines` and `emphasized_text`. An inline heading can also produce `leading_heading`, `text_after_heading`, and `original_text`. List blocks include `ordered` and `items`. Table blocks include `caption` and `rows`, with `header`, `rowspan`, and `colspan` for each cell. Paragraphs, list items, and table cells can contain links and images.

Top-level links, images, and metadata use one-based `index` values. Links contain `text`, `href`, `url`, and `title`. Images contain `src`, `url`, `alt`, `title`, `width`, and `height`. Metadata contains `name`, `property`, `http_equiv`, `charset`, and `content`.

### Reading the audit

| Field | What to check |
| --- | --- |
| `generated_at` | UTC time of the report. |
| `input_url_count`, `result_record_count`, `status_counts` | Input count after deduplication, result count, and counts by status. |
| `all_input_urls_accounted_for` | The result IDs match the input IDs in order. |
| `no_pending_records` | No pending records remain. Failed records can still be present. |
| `integrity_passed`, `integrity_issues` | Checks record count, ID order, and duplicate IDs. For each success, checks that the HTML is readable and its SHA-256 hash matches the record. |
| `raw_html_file_count` | Number of `*.html` files directly in the raw directory, including files left from previous runs. |
| `successful_record_checks` | Checks `all_have_names`, `all_have_content_text`, `all_have_full_page_text`, `all_have_sections`, and `all_have_raw_html_hashes` across successes. All five return true when there are no successes. |
| `structured_totals` | Sums the numeric fields in each successful record's `audit`. |
| `profiles_with_extraction_warnings` | IDs, URLs, names, and warnings for successes with extraction issues. |
| `unavailable_or_failed_profiles` | Every non-success, including pending profiles, with its ID, URL, status, HTTP status, error, and alternate-host details. |

For a complete run, check that `integrity_passed` is true and the `success` count equals `input_url_count`. Review warnings for missing names, empty content, unrecognized headings, or fallback to the page body.

### Excel workbook

- **Professors** has one row per success in input order. Its 19 columns cover identity, contact details, institutions, biography, education and work, research, projects, publications, awards, teaching, patents, service, presentations, team information, URL, and ID. It also uses heading aliases to include some unclassified sections.
- **Complete Data** stores each successful JSON record in numbered chunks. The columns are Professor ID, Name, Profile URL, Part, Total Parts, and Complete JSON. Join the chunks in ascending Part order for each ID to recover the record.

The exporter writes strings as text, including strings beginning with `=`. It shortens oversized summary cells and adds a note pointing to Complete Data. The printed adjustment count also includes replacements of illegal control characters. The exporter reopens the workbook, reconstructs and compares all complete records, and checks the ID order on Professors.

## Project structure

| Tracked file | Purpose |
| --- | --- |
| [README.md](README.md) | Setup, operation, and output reference. |
| [.gitignore](.gitignore) | Local files and generated data excluded from Git. |
| [requirements.txt](requirements.txt) | Pinned Python dependencies. |
| [collect_faculty_urls.py](collect_faculty_urls.py) | Index retrieval, URL filtering, and deduplication. |
| [scrape_professors.py](scrape_professors.py) | Profile fetching, parsing, resume logic, and audit. |
| [json_to_excel.py](json_to_excel.py) | Workbook generation and verification. |
| [tests/test_collect_faculty_urls.py](tests/test_collect_faculty_urls.py) | URL extraction and JSON writing tests. |
| [tests/test_scrape_professors.py](tests/test_scrape_professors.py) | Profile parsing, result seeding, audit, and CLI tests. |
| [tests/test_json_to_excel.py](tests/test_json_to_excel.py) | Excel export and reconstruction test. |

## Testing

From the tool directory with the virtual environment active, run the test suite.

```bash
python -m unittest discover -s tests -v
```

The 12 tests use fictional HTML snippets, temporary files, and mocked HTTP requests. They cover link filtering and deduplication, custom URL validation, JSON output, profile parsing, result ordering, save and parse failures, retries, HTML integrity checks and repairs, and Excel reconstruction with long Unicode text and formula-like strings. They run offline and require no prior scrape.

See the [contribution guide](../CONTRIBUTING.md) before submitting changes. Keep tests and CI offline.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `ModuleNotFoundError` | Activate `.venv` and run `pip install -r requirements.txt` from the tool directory. |
| `Could not fetch` or repeated timeouts | Check connectivity to the college hosts. Use a positive `--timeout` such as `60`. For HTTP 429, pause before retrying and increase `--delay`. |
| `No faculty profile URLs were found` | Check the index URL and look for links matching the supported hosts and paths. The previous URL file is preserved. |
| `Could not initialize scrape` | Check the input and existing results paths. Both files must contain JSON arrays if present. Regenerate a missing or empty URL list. For custom URLs, check the scheme, host, and profile path. Back up malformed results before starting with a new output path. |
| `error`, `save_error`, or `parse_error` | Inspect `unavailable_or_failed_profiles` and the corresponding record. For `save_error`, check free space and write permissions in the raw directory. For `parse_error`, inspect the saved HTML. A normal rerun fetches failed profiles again. |
| Missing HTML, `Could not read raw HTML`, or `Raw HTML hash mismatch` | Check `--raw-dir` and read permissions. A normal rerun reports the issue and fetches the affected profile again. To reuse a saved copy, restore the matching HTML before rerunning. |
| Empty or unexpected profile fields | Review the warnings and compare the saved page with `content_text`. The parser tries `.sort_rightcont .cont`, `.sort_right .cont`, `.sort_rightcont`, `main`, `article`, and `.cont` in order. It takes the match with the most text for the first selector that matches, or falls back to the body. |
| `Excel export failed` | Check for at least one success and unique string IDs. Close the destination workbook if open, check write permissions, and retry. |
| A traceback while saving results or the audit | Check free space and directory permissions. Resume with the same paths after correcting the problem. |

## Responsible use

Respect the university's terms and keep request rates low. Retain the built-in delay, use small limits when checking changes, and reuse saved results where possible.

Profiles, raw pages, audit reports, and workbooks can contain personal information. Keep them private and out of version control. Use fictional data in examples and tests.

## License

[MIT](../LICENSE) © Saqib Ali Javaid
