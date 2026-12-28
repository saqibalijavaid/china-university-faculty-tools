# HZAU Professor Scraper

This tool collects public faculty information from Huazhong Agricultural University (HZAU) for the College of Animal Science and Technology and the College of Veterinary Medicine. It reads the [department faculty page](https://my.hzau.edu.cn/szdw/xxyjzx.htm), groups linked professors by department, and follows their profile links in a separate, resumable step. You get a JSON catalog, a CSV roster, individual and combined JSON profiles, a raw response archive, a validation report, and an Excel workbook.

Part of [China University Faculty Tools](../README.md).

## Contents

- [What it collects](#what-it-collects)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
  - [Collect the catalog](#collect-the-catalog)
  - [Verify the snapshot](#verify-the-snapshot)
  - [Scrape profiles](#scrape-profiles)
  - [Resume or retry](#resume-or-retry)
  - [Validate the dataset](#validate-the-dataset)
  - [Export to Excel](#export-to-excel)
  - [Use custom paths](#use-custom-paths)
- [Output](#output)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Responsible use](#responsible-use)
- [License](#license)

## What it collects

The collector reads `div.szdw dl.szdwdl` blocks. Each `dt a` supplies a department heading and each `dd a[href]` supplies one professor membership. It preserves page order and source-language names, normalizes whitespace, and resolves links against the final page URL after redirects. Repeated names and URLs appear in the audit. The collector retains every membership.

The detail scraper supports two profile layouts and a fallback. Fields depend on what the page publishes. The examples below are fictitious. Profile paths are relative to a professor record in `results/all_professors.json`.

| Field | Description | Example |
|---|---|---|
| `manifest.department_name`, `manifest.name` | Department and name from the catalog | `Example Department`, `Zhang San` |
| `manifest.profile_href`, `manifest.profile_url` | Link as listed and resolved URL | `../info/1/2.htm`, `https://example.edu.cn/info/1/2.htm` |
| `profile.basic_info` | Recognized Chinese and English labels, with distinct nonempty values stored as lists | `"professional_title": ["Professor"]` |
| `profile.additional_basic_info` | Unmapped labels and their values | `"Lab": ["Example Lab"]` |
| `profile.supervisor_roles` | Unlabeled text in the faculty homepage field area | `["Doctoral supervisor"]` |
| `profile.basic_info.email`, `profile.other_contact_text` | Published email and other contact text when available | `["zhangsan@example.edu.cn"]`, `Room 12` |
| `profile.profile_image_url`, `profile.language_links` | Image URL and language links | `https://example.edu.cn/photo.jpg`, `{"english": "https://example.edu.cn/en/"}` |
| `profile.home_sections` | Biography, education, employment, research and other home page text, links and structured entries | `biography.content_text` |
| `profile.sections` | Linked sections with page metadata, records and optional detail content | `publications`, `awards` |
| `profile.english_profile` | Separately parsed English homepage when linked from a faculty homepage | `{"page_type": "faculty_homepage"}` |
| `profile.main_content_text`, `profile.main_content_links` | Fallback text and links for an unfamiliar layout | `Research overview` |

- **Faculty homepage** (`faculty_homepage`). The scraper reads `.gr-info` and home sections, requests marked fields from the site's decoding endpoint, and follows recognized same-host section links. These include research fields, projects, publications, patents, books, teaching, awards, admissions, students, albums and blogs. It also recognizes some additional Chinese list pages. It fetches the English homepage when available and parses its home fields.
- **College article** (`internal_college_article`). The scraper reads `ul.jsxqul` and sections headed by `h1.jsxqh3` into `home_sections`. It records an English link when present. The `sections` array is empty.
- **Fallback** (`generic_fallback`). The scraper saves the HTML and extracts text and links from the first available content area among `#vsb_content`, `.v_news_content`, `article`, `main` and the page body. It marks the profile `partial`.

The scraper stores image references. It requests the primary HTTP(S) detail link for each linked list record, preferring the first link with text. A detail link can lead to another host or a binary file.

## Requirements

- **Python 3.10 or later** is required by the pinned dependencies. CI runs this tool's tests on Ubuntu with Python 3.10 to 3.13.
- **macOS, Linux or Windows** with Git, Python, `venv`, pip and write access to the output locations. The scripts require no browser, browser driver, Microsoft Excel installation or separate system libraries. Use a terminal that displays Chinese text.
- **Network access** to GitHub and the package index for setup, then to `my.hzau.edu.cn`, `faculty.hzau.edu.cn` and any linked profile or detail hosts for collection. Tests, validation and export run offline.

| Package in [requirements.txt](requirements.txt) | Use |
|---|---|
| `beautifulsoup4==4.15.0` | Parse HTML with Python's built-in `html.parser` |
| `openpyxl==3.1.5` | Write, reopen and verify the Excel workbook |
| `requests==2.34.2` | Fetch catalog, profile, section, detail and field-decoding responses |

## Installation

Clone the repository and enter the tool folder.

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/hzau-professor-scraper
```

On macOS or Linux, create and activate the virtual environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, use the Python launcher.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On Windows Command Prompt, use these commands instead.

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
```

In the activated environment, check the interpreter and install the dependencies.

```bash
python --version
pip install -r requirements.txt
```

Run the remaining commands from this folder. Reactivate the environment when you open a new terminal.

## Configuration

There are no tool-specific environment variables or configuration files. Use command-line options to override defaults. Default paths are relative to the tool folder. Explicit relative paths are relative to your current working directory. Each script accepts `-h` or `--help` to print usage and exit 0. Argument parsing errors exit 2.

### Catalog collector

[collect_department_professors.py](collect_department_professors.py) takes these options.

| Option | Default | Effect |
|---|---|---|
| `--url` | `https://my.hzau.edu.cn/szdw/xxyjzx.htm` | Fetch this department page using the HZAU selectors |
| `--html-output` | `raw_html/xxyjzx.html` | Save the response body |
| `--json-output` | `department_professors.json` | Write the manifest used by the detail scraper and validator |
| `--csv-output` | `department_professors.csv` | Write one row per membership |
| `--timeout` | `90.0` | Read timeout in seconds, as a float |

### Detail scraper

[scrape_professor_details.py](scrape_professor_details.py) takes these options.

| Option | Default | Effect |
|---|---|---|
| `--manifest` | `department_professors.json` | Read the collector's JSON, including department and professor order |
| `--result-dir` | `results/professors` | Store individual JSON checkpoints and combine those matching current manifest keys |
| `--combined-output` | `results/all_professors.json` | Write the combined dataset |
| `--summary-output` | `results/scrape_summary.json` | Write the final run summary |
| `--raw-dir` | `raw_html/professors` | Store profile and section responses |
| `--state` | `state/scrape_state.json` | Read and update progress by profile key |
| `--failures` | `state/failed_profiles.json` | Write the retry queue derived from state |
| `--log-dir` | `logs` | Store the run log and shared event log |
| `--names` | All names | Match exact source names separated by ASCII commas after whitespace normalization |
| `--limit` | Unlimited | Stop after selecting this many eligible memberships in manifest order. Use a positive integer. |
| `--retry-failed` | Off | Select only keys with state `failed`, `partial`, `in_progress` or `interrupted` |
| `--force` | Off | Include previously successful profiles within the selection |
| `--delay` | `0.5` | Minimum seconds between completion of one request attempt and the start of the next. Negative values become zero. |
| `--timeout` | `30.0` | Read timeout per request in seconds, as a float |
| `--max-attempts` | `3` | Total attempts per GET, including the first. Values below one become one. |

Filters combine. For example, `--retry-failed --force` still restricts selection to retryable keys. A name can match several memberships. An empty or whitespace-only name list leaves the name filter off. The scraper rejects zero and negative limits with an argument error and exits 2 before selecting profiles.

### Validator

[validate_results.py](validate_results.py) reads the following files and directories. Use the same paths as the scraper.

| Option | Default | Effect |
|---|---|---|
| `--manifest` | `department_professors.json` | Expected memberships |
| `--combined` | `results/all_professors.json` | Combined results to check |
| `--state` | `state/scrape_state.json` | Saved status counts |
| `--failures` | `state/failed_profiles.json` | Queue count and entries |
| `--result-dir` | `results/professors` | Individual JSON files to count and compare by key |
| `--raw-dir` | `raw_html/professors` | Directory to scan recursively for archive file and byte totals |
| `--output` | `results/validation_report.json` | Report destination |

The validator resolves relative raw file references in the combined JSON against the tool folder. Changing `--raw-dir` changes the archive totals only.

### Excel exporter

[json_to_excel.py](json_to_excel.py) accepts two optional positional arguments in this order.

| Argument | Default | Effect |
|---|---|---|
| `input_file` | `results/all_professors.json` | Read a JSON object with a nonempty `professors` array and unique, nonempty string `profile_key` values |
| `output_file` | `hzau_professors.xlsx` | Write the verified workbook. Supply the input path first to change the output path. |

### Constants and request behavior

The option tables give the path defaults. The scripts anchor them to the directory containing the script, named `PROJECT_DIR` in the scrapers and `PROJECT_ROOT` in the validator and exporter.

| File | Path constants in option order |
|---|---|
| `collect_department_professors.py` | `DEFAULT_HTML_PATH`, `DEFAULT_JSON_PATH`, `DEFAULT_CSV_PATH` |
| `scrape_professor_details.py` | `DEFAULT_MANIFEST`, `DEFAULT_RESULT_DIR`, `DEFAULT_COMBINED_OUTPUT`, `DEFAULT_SUMMARY_OUTPUT`, `DEFAULT_RAW_DIR`, `DEFAULT_STATE_PATH`, `DEFAULT_FAILURES_PATH`, `DEFAULT_LOG_DIR` |
| `json_to_excel.py` | `DEFAULT_INPUT_FILE`, `DEFAULT_OUTPUT_FILE` |

The validator sets its defaults directly in the argument parser. Other source settings control requests, parsing and export.

| File | Name or location | Default and effect |
|---|---|---|
| `collect_department_professors.py` | `SOURCE_URL` | `https://my.hzau.edu.cn/szdw/xxyjzx.htm` is the default for `--url` |
| `collect_department_professors.py` | `FACULTY_CATALOG_URL` | `https://my.hzau.edu.cn/szdw/jsml.htm` appears in the JSON as a reference only |
| Both scrapers | `USER_AGENT` | `Mozilla/5.0 (compatible; HZAUFacultyResearchCollector/1.0; +https://my.hzau.edu.cn/)` |
| Both scrapers | `fetch_html`, `HttpClient.get` | 15-second connection timeout. The separate read timeout measures waiting for data. Both follow redirects. |
| `scrape_professor_details.py` | `RETRYABLE_STATUS_CODES` | HTTP 408, 425, 429, 500, 502, 503 and 504. Request exceptions without an HTTP status also qualify. Other HTTP errors stop that GET. |
| `scrape_professor_details.py` | `HttpClient.get` | Retry waits of 1, 2, 4 and then 8 seconds, capped at 8. The default three attempts allow two waits. |
| `scrape_professor_details.py` | `canonical_request_url` | Upgrade HTTP links on `faculty.hzau.edu.cn` to HTTPS for requests while retaining the original source URL |
| `scrape_professor_details.py` | `decode_encrypted_fields` | GET `/system/resource/tsites/tsitesencrypt.jsp` on the profile origin with `id`, `content` and `mode=8` for marked fields with an ID and token |
| `scrape_professor_details.py` | `PROFILE_FIELD_MAP`, `SECTION_LABEL_MAP`, `HOME_SECTION_KEY_MAP`, `INTERNAL_SECTION_KEY_MAP` | Map source labels to field and section keys for each layout |
| `validate_results.py` | Membership check in `main` | Exactly 177 memberships required, with no CLI override |
| `json_to_excel.py` | `EXCEL_CELL_UTF16_LIMIT` | 32,767 UTF-16 code units per readable cell, including the shortening marker |
| `json_to_excel.py` | `COMPLETE_JSON_CHUNK_UTF16_LIMIT` | 30,000 UTF-16 code units per JSON chunk |
| `json_to_excel.py` | `IMPORTANT_HEADERS`, `EMPTY_CONTENT_PATTERNS` | 22 readable columns and patterns for filtering empty-content messages such as `暂无内容` and `共0条` |

The collector makes one GET with no application-level retry loop. The detail scraper uses one sequential session for all profiles and requests. There is no worker count or concurrency option. The delay applies between GET attempts, including retries. Redirects within a GET are handled by Requests.

## Usage

The default pipeline uses the same paths throughout. Run the commands in order. The pilot, retry, force and custom-path examples are optional.

### Collect the catalog

```bash
python collect_department_professors.py
```

The collector parses the department page before writing the HTML, JSON and CSV. It exits 0 and prints a JSON summary with `source_url`, `department_count`, `professor_membership_count`, `unique_detail_url_count`, `validation_status` and absolute paths in `html_output`, `json_output` and `csv_output`. A successful parse reports `"validation_status": "passed"`. The collector stops with an exception on request, parsing or write errors.

If the membership count exceeds the unique URL count, inspect `extraction_audit.duplicate_detail_urls` before scraping. Each membership gets its own profile key, checkpoint and raw directory, even when several memberships share a URL.

### Verify the snapshot

Compare the saved HTML's size and SHA-256 digest with the manifest. This check works with any catalog size.

```bash
python -c "import hashlib, json, pathlib; data = json.loads(pathlib.Path('department_professors.json').read_text(encoding='utf-8')); body = pathlib.Path(data['raw_html_file']).read_bytes(); fetch = data['fetch']; ok = len(body) == fetch['raw_html_bytes'] and hashlib.sha256(body).hexdigest() == fetch['raw_html_sha256']; print('Snapshot matches' if ok else 'Snapshot mismatch'); raise SystemExit(0 if ok else 1)"
```

Run the offline tests against the saved default HTML.

```bash
python -m unittest discover -s tests -v
```

The snapshot tests expect a specific roster of 10 departments and 177 memberships, including the original order, counts and a known relative link. A changed roster can fail these tests even when the hash matches. See [Testing](#testing) for the behavior on a fresh clone.

### Scrape profiles

For a short pilot, fetch the first five eligible memberships. The limit counts profiles, so a pilot can make many requests for sections and details.

```bash
python scrape_professor_details.py --limit 5
```

To select by name, use the exact spelling in the catalog's `name` field. This example uses fictitious names. Replace them with entries from your manifest.

```bash
python scrape_professor_details.py --names "Zhang San,Li Si"
```

Run the full scrape or continue after a pilot.

```bash
python scrape_professor_details.py
```

The scraper prints timestamped log lines and a final JSON summary. These sample messages omit the timestamp and log level and shorten the manifest path. The run uses one fictional profile.

```text
RUN_START id=20260101T120000Z manifest=department_professors.json total=1 selected=1 skipped_success=0
PROFILE_START 1/1 key=index-3d1d858bcd name=Zhang San department=Example Department
PROFILE_DONE key=index-3d1d858bcd name=Zhang San status=success sections=0 errors=0
```

A normally completed run writes all outputs, logs `RUN_DONE` and prints the summary as indented JSON. It exits 1 if any selected profile ended `failed` or `partial`. It exits 0 if all selected profiles succeeded or the selection was empty.

Check `run_status_counts` for this run, `state_status_counts` for saved progress on current manifest keys, `failed_or_partial_profile_count` for outstanding work in state and `stored_professor_count` for readable checkpoints. The HTTP counters count attempts, including retries.

### Resume or retry

Keep the manifest, state, results and raw archive together. The scraper builds its selection once at startup and uses state to skip successful keys. It writes `in_progress` before starting a profile, increments `attempt_count` once per profile attempt and saves the final state, retry queue and combined output after each profile. It rebuilds the queue and combined output again at normal completion.

| Status | Behavior |
|---|---|
| `success` | A recognized layout produced a result without recorded errors. A name mismatch alone adds a warning. |
| `partial` | A result was saved with a fallback layout or errors in a field, section, detail or English homepage. |
| `failed` | A profile-level exception prevented normal completion. An earlier checkpoint for the same key can remain on disk. |
| `in_progress` | Processing started. An abrupt stop can leave this status in state. |
| `interrupted` | The scraper caught Ctrl+C during profile processing, saved state, refreshed the queue and combined output, then re-raised the interruption. |

To resume all unfinished work, including profiles never started, rerun the default command. A retry starts the whole profile again.

```bash
python scrape_professor_details.py
```

To retry only the four unfinished states in the table, use the following command. The scraper reads state directly, so editing the queue alone has no effect. The queue's `retry_command` uses `python` and includes every non-default path option from the run, quoted for a POSIX shell. Run it from the same working directory with the environment activated.

```bash
python scrape_professor_details.py --retry-failed
```

To refresh a previously successful profile, combine `--force` with a name filter. Replace the fictional name before running. Without a filter, `--force` selects the entire catalog.

```bash
python scrape_professor_details.py --force --names "Zhang San"
```

### Validate the dataset

```bash
python validate_results.py
```

The validator prints the report as JSON and writes `results/validation_report.json`. It exits 0 for `"valid": true` and 1 for `"valid": false`. Check `errors` for the reasons. Missing or malformed input files can raise an exception before the report is written.

The validator checks all of the following.

- Exactly 177 manifest memberships and matching department, name and URL tuples in the combined data.
- Unique profile keys, source URLs matching each membership, matching individual file counts and keys, and no unreadable files reported by the scraper.
- All-success status counts in state and results, an empty queue and no embedded profile or section errors.
- No explicit section count mismatches or failed record details.
- A raw home file for each profile, matching its saved SHA-256 when present, and existing files for recorded list-page and detail references.

The report counts page types, section and detail statuses, images and published emails. Missing emails and images are informational. The validator lists each profile warning in `warnings` with its profile key. Warnings alone leave the report valid. A pilot alone will fail the full coverage checks.

### Export to Excel

```bash
python json_to_excel.py
```

The exporter writes a temporary workbook, reopens it, compares the reconstructed JSON and verifies the readable headers and cells before replacing the destination. It accepts a nonempty dataset with valid unique keys even if validation failed. Check the validation report first if you need complete coverage.

A successful export exits 0 and prints these lines. This example uses one fictional record and an explicit relative destination.

```text
Exported 1 professor record(s)
Workbook sheets: Professors, Complete Data
Lossless reconstruction of the entire source JSON verified
Readable cells shortened with Complete Data marker: 0
Saved to hzau_professors.xlsx
```

The default destination prints as an absolute path. Handled file, JSON and value errors print `Excel export failed:` followed by the error and exit 1.

### Use custom paths

For a separate run, keep all outputs under a fresh directory. The commands below spell out every path option and the network defaults. Run this sequence instead of the default pipeline. The snapshot tests still look for `raw_html/xxyjzx.html` in the tool folder.

```bash
python collect_department_professors.py --url https://my.hzau.edu.cn/szdw/xxyjzx.htm --timeout 90 --html-output results/run1/catalog.html --json-output results/run1/catalog.json --csv-output results/run1/catalog.csv
python scrape_professor_details.py --manifest results/run1/catalog.json --result-dir results/run1/professors --combined-output results/run1/combined.json --summary-output results/run1/summary.json --raw-dir results/run1/raw --state results/run1/state.json --failures results/run1/queue.json --log-dir results/run1/logs --delay 0.5 --timeout 30 --max-attempts 3
python validate_results.py --manifest results/run1/catalog.json --combined results/run1/combined.json --state results/run1/state.json --failures results/run1/queue.json --result-dir results/run1/professors --raw-dir results/run1/raw --output results/run1/report.json
python json_to_excel.py results/run1/combined.json results/run1/professors.xlsx
```

For a custom resume or retry, reuse the same scraper paths. The scraper combines only checkpoints for current manifest keys. Keep the combined JSON and other reports outside the individual result directory because the validator counts every top-level `*.json` file there.

## Output

The scripts create parent directories as needed. JSON and logs use UTF-8. The CSV uses UTF-8 with a byte order mark. The following paths are relative to the tool folder.

| Path | Format | Contents |
|---|---|---|
| `raw_html/xxyjzx.html` | Response bytes | Department page body returned by Requests |
| `department_professors.json` | JSON | Catalog, fetch metadata, raw HTML path and extraction audit |
| `department_professors.csv` | CSV | One row per department membership |
| `raw_html/professors/<key>/home.html` | Response bytes | Profile home page |
| `raw_html/professors/<key>/english_home.html` | Response bytes | Linked English homepage when fetched |
| `raw_html/professors/<key>/decoded_field_<n>.json` | JSON response | Decoded field response, numbered by span position |
| `raw_html/professors/<key>/english/decoded_field_<n>.json` | JSON response | Corresponding English homepage fields |
| `raw_html/professors/<key>/sections/<section>/page_<n>.html` | Response bytes | Each section list page, starting at 1 |
| `raw_html/professors/<key>/sections/<section>/details/<position>_<digest>.html` | HTML | Linked detail page with a four-digit minimum position and the first 12 SHA-1 hex digits of its URL |
| `raw_html/professors/<key>/sections/<section>/details/<position>_<digest>.bin` | Binary | Non-HTML detail response using the same naming scheme |
| `state/scrape_state.json` | JSON | Version, manifest path, timestamps and per-key progress, attempts and errors |
| `state/failed_profiles.json` | JSON | Queue timestamp, count, retry command and outstanding profiles |
| `logs/scrape_<run-id>.log` | Text | Run and profile messages, warnings and exceptions. The UTC run ID uses `YYYYMMDDTHHMMSSZ`. |
| `logs/events.jsonl` | JSON Lines | Append-only run, profile and request events with UTC timestamps and run IDs |
| `results/professors/<key>.json` | JSON | One checkpoint per saved successful or partial profile |
| `results/all_professors.json` | JSON | Readable checkpoints for current manifest keys in filename order, counts and unreadable file entries |
| `results/scrape_summary.json` | JSON | Latest normally completed run's counts, file paths and completion time |
| `results/validation_report.json` | JSON | Validation result, errors, profile warnings, coverage, status and archive statistics |
| `hzau_professors.xlsx` | Excel | Readable profile rows and complete JSON in two sheets |

The collector and detail scraper use temporary files in the destination directory and replace each target individually. The exporter uses a temporary `<output-stem>.<random>.xlsx` in the output directory. The validator writes its report directly.

[.gitignore](.gitignore) excludes the default catalog files, everything in `raw_html/` except the committed catalog fixture `raw_html/xxyjzx.html`, `state/`, `logs/`, `results/`, `*.xlsx` and Excel lock files (`~$*.xlsx`). These files can contain personal data, grow large and be regenerated from the site. The virtual environment and Python caches are also ignored. Check custom output paths before committing.

### Run state and summary

- `scrape_state.json` stores `version`, `manifest_file`, `created_at_utc`, `updated_at_utc` and a `profiles` object keyed by profile ID. Each entry tracks the name, department, URL, status, attempt count and last attempt time. Completed attempts add a completion time and errors. Saved results also have a result path and warning count.
- `failed_profiles.json` contains `generated_at_utc`, `failed_or_partial_profile_count`, `retry_command` and a `profiles` list. Each entry includes the key, name, department, URL, status, attempt count, last attempt time and errors.
- `scrape_summary.json` records `run_id`, `started_profiles`, `run_status_counts`, `skipped_success`, `manifest_professor_count`, `stored_professor_count`, `state_status_counts`, `failed_or_partial_profile_count`, `http_request_count`, `http_request_failure_count`, `log_file`, `event_log_file`, `state_file`, `failure_queue_file`, `combined_output_file` and `completed_at_utc`.

### Catalog fields

The manifest contains `university`, `college`, `faculty_catalog_url`, `source_url`, `page_title`, `department_count`, `professor_membership_count`, `unique_detail_url_count`, `departments`, `extraction_audit`, `fetch` and `raw_html_file`.

- Each department has `department_index`, `department_name`, `department_href`, `department_url`, `professor_count` and `professors`. Each professor has `position_in_department`, `name`, `name_raw_text`, `title_attribute`, `detail_href` and `detail_url`. Indices and positions start at 1.
- The audit records the selector, blocks seen and skipped, count reconciliation, name and URL checks, duplicate groups and validation status. A duplicate group contains a `value` and `occurrences` with department and professor names.
- The catalog's `fetch` holds `requested_url`, `final_url`, `http_status`, `content_type`, `content_length_header`, `raw_html_bytes`, `raw_html_sha256` and `fetched_at_utc`.
- The CSV columns are `department_index`, `department_name`, `department_url`, `position_in_department`, `professor_name`, `professor_title_attribute`, `detail_href` and `detail_url`.

### Profile and section fields

The combined JSON contains `generated_at_utc`, `manifest_professor_count`, `stored_professor_count`, `state_status_counts`, `unreadable_result_files` and `professors`. Each entry in `professors` is the full checkpoint object.

The key combines a sanitized URL-based slug with the first 10 SHA-1 hex digits of the original profile URL. Unique URLs keep their existing keys. For repeated URLs, the scraper appends a 10-digit hexadecimal digest of the department and professor names. Further copies of the same membership get a numbered suffix starting at `-2`. The scraper fetches these memberships separately when upgrading from an older shared checkpoint.

| Record area | Fields and meaning |
|---|---|
| Identity | `profile_key`, `manifest`, `source_url`, `final_url` and `raw_html_file`. The manifest includes the one-based `manifest_index`, department index and name, position, name, profile href, URL and key. |
| Progress | `status`, `started_at_utc`, `completed_at_utc`, `warnings`, `errors` and `validation`. Validation records `manifest_name_found`, `discovered_section_count`, `section_status_counts`, `error_count` and `warning_count`. |
| Fetch | `requested_url`, `canonical_request_url`, `final_url`, `http_status`, `content_type`, `bytes`, `sha256`, `fetched_at_utc`, `attempt` and `elapsed_seconds` |
| Profile | `page_type`, `page_title` and layout-specific fields. Recognized layouts keep `basic_info_source_labels` as label/value pairs. Faculty homepages also keep `page_metadata` and `encrypted_fields` with ID, token and decoded value. |
| Home sections | `title`, `content_text`, `links` and, where supported, structured `entries` or `records` |
| Linked sections | `key`, `label`, `list_url`, `status`, `declared_total`, `total_pages`, `first_page_reported_current_page`, `records_extracted`, `count_reconciled`, `content_text`, `list_pages`, `records` and `errors`. A failed section uses `url` and an empty record list. |
| List pages | `page_number`, `url`, `raw_html_file`, `fetch` and `record_count` before deduplication |
| List records | `position`, `title`, `list_text`, `detail_url`, `links`, `images`, `detail_status` and, when applicable, `raw_file`, `fetch`, `detail` or `error` |
| HTML details | `title`, `published_at`, `fields`, `fields_by_label`, `content_text`, `links` and `images` |

Recognized `basic_info` keys include `chinese_name`, `english_name`, `pinyin_name`, `name`, `professional_title`, `academic_titles`, `administrative_position`, `main_appointment`, `other_appointment`, `employment_status`, `education_level`, `degree`, `alma_mater`, `college`, `unit`, `discipline`, `gender`, `email`, `office` and `courses_taught`.

The scraper reads pagination from the first page and defaults to one page when it finds no count. It deduplicates records by `(detail_url, title)` within each section. A section can be `success`, `empty` (explicit empty marker), `partial` or `failed`. Detail statuses are `success`, `not_linked`, `downloaded_non_html` and `failed`.

### Fictional profile example

This abbreviated checkpoint illustrates the field layout. The name, department, URL and email are fictional.

```json
{
  "profile_key": "index-3d1d858bcd",
  "status": "success",
  "manifest": {
    "manifest_index": 1,
    "department_index": 1,
    "department_name": "Example Department",
    "position_in_department": 1,
    "name": "Zhang San",
    "profile_href": "https://faculty.example.edu.cn/zhangsan/zh_CN/index.htm",
    "profile_url": "https://faculty.example.edu.cn/zhangsan/zh_CN/index.htm",
    "profile_key": "index-3d1d858bcd"
  },
  "raw_html_file": "raw_html/professors/index-3d1d858bcd/home.html",
  "profile": {
    "page_type": "faculty_homepage",
    "page_title": "Zhang San",
    "basic_info": {
      "english_name": ["Zhang San"],
      "professional_title": ["Professor"],
      "email": ["zhangsan@example.edu.cn"]
    },
    "additional_basic_info": {},
    "home_sections": {
      "biography": {
        "title": "Profile",
        "content_text": "Researcher in animal nutrition.",
        "links": []
      }
    },
    "sections": []
  },
  "warnings": [],
  "errors": []
}
```

### Workbook sheets

**Professors** has one row per record in manifest order. It draws from the main profile, including recognized home sections and categorized linked records. It prefers detail text over list text or titles. The sheet has 22 columns in the following order.

- Name, English / Pinyin Name, Department, Academic Title / Roles, Gender, Employment Status
- Degree / Education Level, Discipline, Email, Office / Contact, Institution / Unit
- Profile / Biography, Education & Work Experience, Research Directions / Fields, Research Projects
- Publications / Research Outputs, Patents / Books, Awards / Achievements, Teaching / Courses
- Admissions / Students, Profile URL, Professor ID

The exporter writes text as strings, replaces illegal control characters and shortens oversized readable cells with `[Full value is preserved in the Complete Data sheet]`. The adjustment count includes control-character replacements.

**Complete Data** holds the dataset metadata and each full professor object, including the English profile when present. The columns are Record Type, Record Order, Professor ID, Name, Department, Profile URL, Part, Total Parts and Complete JSON. Metadata has order 0. Professor records follow the source array order starting at 1. Join the JSON chunks in part order for each record to recover its original value.

## Project structure

| Tracked file | Purpose |
|---|---|
| [README.md](README.md) | Setup, usage and output reference |
| [.gitignore](.gitignore) | Local environment, cache and generated data exclusions |
| [requirements.txt](requirements.txt) | Pinned Python dependencies |
| [collect_department_professors.py](collect_department_professors.py) | Download and parse the department page, audit links and write the catalog |
| [scrape_professor_details.py](scrape_professor_details.py) | Fetch profiles and linked content, maintain state and combine checkpoints |
| [validate_results.py](validate_results.py) | Check coverage, statuses, files and hashes |
| [json_to_excel.py](json_to_excel.py) | Build and verify the two-sheet workbook |
| [tests/test_collect_department_professors.py](tests/test_collect_department_professors.py) | Check the local catalog snapshot |
| [tests/test_scrape_professor_details.py](tests/test_scrape_professor_details.py) | Exercise parsers with inline HTML and run the scraper with mocked profiles |
| [tests/test_validate_results.py](tests/test_validate_results.py) | Check validation reports and archive handling with fictional data |
| [tests/test_json_to_excel.py](tests/test_json_to_excel.py) | Test workbook export and JSON reconstruction with temporary data |

## Testing

```bash
python -m unittest discover -s tests -v
```

The suite runs offline, and all 22 tests run on a fresh clone. The department catalog page the snapshot tests need, `raw_html/xxyjzx.html`, is committed as a fixture (it is the public faculty listing). If you delete it, the snapshot test class is skipped with `Run collect_department_professors.py first`, and re-collecting it from the live site may change the expected counts.

- Six detail tests cover HTTP-to-HTTPS conversion, named and unlinked list records, JavaScript placeholders, album thumbnails, known and unknown profile fields, supplied decoded values, college articles and pagination.
- Seven scraper tests cover limits, retry commands, membership keys, checkpoint selection, exit codes and interruption.
- Three validator tests cover profile warnings, repeated URLs, archive totals, recorded file references and help text.
- One Excel test checks the two-sheet layout, literal formula-like text, long Unicode values, chunking and lossless reconstruction.
- Five snapshot tests reparse `raw_html/xxyjzx.html` using the original department URL. They check totals, department order and counts, names and URLs, a known relative link and audit flags.

The scraper and validator tests use fictional records in temporary directories. Use the validator separately for a completed scrape. See the [contribution guide](../CONTRIBUTING.md) for repository testing practices.

## Troubleshooting

| Symptom | What to check or do |
|---|---|
| Import error or missing package | Activate `.venv`, check `python --version` and run `pip install -r requirements.txt` in this folder. |
| Catalog timeout or HTTP error | Check connectivity and the response from the department URL. Retry later. For a slow response, try `python collect_department_professors.py --timeout 120`. |
| `No department records were found` or incomplete anchors | Check that the requested page still uses the department selectors. The collector parses before writing, so older files may still be present after a failed fetch. |
| `Invalid department manifest` | Run the collector first or pass its JSON path with `--manifest`. The scraper expects a `departments` array. |
| `--limit: must be at least 1` | Pass a positive integer or omit `--limit` to select every eligible membership. |
| `selected=0` | Check the exact names, ASCII comma separators and saved statuses. A retry selects only outstanding keys. A normal run skips successful keys. |
| Scraper exits 1 after `RUN_DONE` | Check `run_status_counts` and the queue for failed or partial profiles. Inspect `logs/events.jsonl` for the request stage, URL, status and exception. Use the queue's `retry_command` after the problem clears. For repeated 429 responses, pause and increase `--delay` before resuming. |
| Persistent `partial` status | Inspect `errors`, `warnings` and `home.html` for the affected key. A changed template can trigger the fallback. Compare `declared_total` with `records_extracted` for count errors. A retry repeats the same parsing rules. |
| Interrupted run or stale summary | Rerun with the same manifest, state and output paths. A hard stop can leave `in_progress` and an older queue, combined file or summary. A normal run rebuilds the queue and combined file from saved data. |
| Missing checkpoint or raw file for a successful profile | Restore the matching file from backup or refresh that profile with `--force --names` and its exact catalog name. State alone determines whether to skip it. |
| Validation fails after a pilot | Run the full scrape, resolve outstanding statuses and validate again. The validator requires the entire manifest. |
| `expected 177` or snapshot assertions fail | Compare the catalog counts and department order with the saved page. A genuine roster change requires updating the fixed expectations in the validator and snapshot tests. |
| Duplicate keys, extra files or membership mismatch | Check the catalog audit and the individual result directory. A changed manifest can leave old files and state entries that the validator counts. Use fresh paths for a new catalog. |
| Empty export, duplicate IDs or workbook write error | Check the input JSON and its `professors` array. Close the destination workbook in Excel and check directory permissions. Run the exporter again after correcting the input or path. |

## Responsible use

The collector and detail scraper contact live university servers. Respect the site's terms and access limits. Keep the default 0.5-second delay or increase it, run one scraper at a time and avoid unnecessary forced refreshes. A single profile can generate requests for multiple list pages, details and marked fields. Pause if the server signals rate limiting.

Treat the archive, JSON, CSV, workbook, state, logs and validation report as private. They can contain names, contact details and other personal information. Limit access, retain only what you need and keep real records out of commits, issue reports and public exports. Use fictional examples when sharing a problem.

## License

[MIT](../LICENSE) © Saqib Ali Javaid
