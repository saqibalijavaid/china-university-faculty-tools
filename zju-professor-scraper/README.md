# Zhejiang University Faculty Scraper

This Python tool collects public faculty profiles from Zhejiang University (ZJU) using the English pages at [person.zju.edu.cn](https://person.zju.edu.cn). You supply the profile IDs, and the scraper prints each result and saves it to a JSON file. A separate script converts the JSON to an Excel workbook and verifies the saved cells.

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
- [FAQ](#faq)
- [Responsible use](#responsible-use)
- [License](#license)

## What it collects

The scraper requests `https://person.zju.edu.cn/en/<id>` for each eligible ID. It can read profiles from any ZJU department that uses the expected page layout. The sample profiles come from the College of Animal Sciences.

| Field | Description | Example |
|---|---|---|
| `id` | Profile ID as a string, including leading zeros | `"0018190"` |
| `url` | Requested English profile URL | `https://person.zju.edu.cn/en/0018190` |
| `name` | First direct text node in the profile name element | `Wang Qishan` |
| `chinese_name` | First part of the page title when it contains a Chinese character | `王起山` |
| `degree` | Degree shown under the name | `Ph. D` |
| `positions` | Academic positions and supervision roles | `["Professor", "Doctoral supervisor"]` |
| `department` | Linked college or department name | `College of Animal Sciences` |
| `email` | Email text with the `E-mail` label removed | `w****@zju.edu.cn` (masked in the sample) |
| `address` | Office address with the first `Address` label removed | `Animal Science Bld E215, Zhejiang University Zijingang Campus` |
| `research` | Research topics as a list of text fragments | `["Statistic Genomics and Bioinformatics", "Functional Genomics and Molecular Breeding"]` |
| `tabs` | Profile navigation labels | `["Biography", "Courses", "Publications", "Research Supports"]` |
| `error` | Request or parsing error in a failed record | `Profile header not found` |

Successful records use `null` for missing scalar fields and `[]` for missing lists. A present but empty text element can yield an empty string. Failed records contain only `id`, `url`, and `error`.

## Requirements

- **Python 3.10 or later** with `pip` and the standard `venv` module. The pinned versions of Requests, Soup Sieve, and urllib3 require at least 3.10. CI tests Python 3.10 to 3.13 on Ubuntu.
- **macOS, Linux, or Windows** with Git and write access to the output directories. On Linux, install your distribution's Python `venv` package if it is missing. The scripts need no separate HTML parser, browser driver, or Excel installation.
- **Network access** to GitHub and the Python package index for setup, and HTTPS access to `person.zju.edu.cn` for scraping. Excel conversion and the checks below run offline after installation.

[requirements.txt](requirements.txt) pins the following packages.

| Package | Version | Use |
|---|---|---|
| `beautifulsoup4` | 4.15.0 | Parses profile HTML with Python's `html.parser` |
| `certifi` | 2026.7.22 | Supplies trusted certificates for HTTPS |
| `charset-normalizer` | 3.4.9 | Helps Requests detect response text encoding |
| `et_xmlfile` | 2.0.0 | Writes workbook XML for openpyxl |
| `idna` | 3.18 | Encodes internationalized domain names for Requests |
| `openpyxl` | 3.1.5 | Writes and reads Excel workbooks |
| `requests` | 2.34.2 | Fetches profiles and checks HTTP status |
| `soupsieve` | 2.9.2 | Evaluates Beautiful Soup's CSS selectors |
| `typing_extensions` | 4.16.0 | Provides typing features used by Beautiful Soup |
| `urllib3` | 2.7.0 | Handles HTTP connections for Requests |

## Installation

Clone the repository and enter the scraper directory.

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/zju-professor-scraper
```

Create and activate `.venv` using the commands for your shell.

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Windows Command Prompt**

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
```

Check the active Python version and install the dependencies.

```bash
python --version
pip install -r requirements.txt
```

Run the remaining commands from this directory with `.venv` active. In a new terminal, reactivate the existing environment.

## Configuration

The scripts have no tool-specific environment variables or configuration files. They resolve relative paths from the current working directory. Create any parent directories before running the scripts and use separate paths for input and output.

### Command-line arguments

```text
Usage: python extractor.py <ids_file> [output_file] [--refresh]
Usage: python json_to_excel.py [input_json] [output_xlsx]
```

| Script | Argument | Default | Meaning |
|---|---|---|---|
| `extractor.py` | `ids_file` | Required | UTF-8 text file with one profile ID per line |
| `extractor.py` | `output_file` | `results.json` | UTF-8 JSON list to load, update, and save |
| `extractor.py` | `--refresh` | Off | Fetch listed IDs again, including saved successes, subject to `DISALLOWED_IDS` |
| `json_to_excel.py` | `input_json` | `results.json` | UTF-8 JSON list containing at least one object |
| `json_to_excel.py` | `output_xlsx` | `professors.xlsx` | Workbook to create or overwrite |

The extractor accepts `--refresh` anywhere among the arguments. The converter accepts up to two positional paths and rejects options beginning with `--`. To change only the workbook path, pass the JSON path first. Neither script supports `--help`.

### Settings in the source

These values are fixed in the scripts. Only the arguments above are available from the command line.

| File | Name or expression | Default | Effect |
|---|---|---|---|
| `extractor.py` | `DISALLOWED_IDS` | `{"0091227"}` | Skips this ID even with `--refresh`. The script uses a fixed set and never downloads `robots.txt`. |
| `extractor.py` | `url` | `https://person.zju.edu.cn/en/{professor_id}` | Builds the request URL and the saved `url` field. |
| `extractor.py` | `time.sleep(1)` | 1 second | Waits before each fetch after the first, including after a failed fetch. Skips add no delay. |
| `extractor.py` | `requests.get` timeout | 30 seconds | Sets the connect and read inactivity timeouts, with no overall download deadline. |
| `extractor.py` | `CHINESE_CHARACTERS` | `[一-鿿]` | Tests for a CJK unified ideograph in the title text before the first hyphen. |
| `json_to_excel.py` | `ILLEGAL_CHARACTERS` | `[\000-\010\013\014\016-\037]` | Removes these control characters from cell values. |
| `json_to_excel.py` | `MAX_CELL_LENGTH` | 32,767 characters | Truncates longer values and reports the affected cells. |
| `json_to_excel.py` | `PREFERRED_ORDER` | `id`, `name`, `chinese_name`, `degree`, `positions`, `department`, `email`, `address`, `research`, `tabs`, `url`, `error` | Orders the fields present in the input. Extra fields follow alphabetically. |
| `json_to_excel.py` | `WIDE_COLUMNS` | `positions`, `research`, `tabs`, `address`, `department` | Caps these widths at 60 and other widths at 40. The script adds 2 to the longest header or value line and uses a minimum width of 10. |
| `json_to_excel.py` | `problems[:20]` | 20 | Prints up to 20 verification problems and counts any remaining ones. |

## Usage

### 1. Prepare the ID list

Copy [ids.example.txt](ids.example.txt) to `ids.txt` for a first run. The example contains three IDs. If you already have an `ids.txt` file, edit it directly to keep your list.

**macOS or Linux**

```bash
cp ids.example.txt ids.txt
```

**Windows PowerShell or Command Prompt**

```bat
copy ids.example.txt ids.txt
```

Save one ID per line in UTF-8 without a byte order mark. The scraper trims surrounding whitespace and skips blank lines. It treats every other line as an ID, including comments and full URLs.

#### Finding a professor ID

Open the professor's English profile on [person.zju.edu.cn](https://person.zju.edu.cn). Copy the last path segment after `/en/` from the address bar. For `https://person.zju.edu.cn/en/0008751`, use `0008751`. Keep all leading zeros. The script also accepts names such as `jxliu`.

### 2. Collect profiles

This command contacts ZJU and writes `results.json`. The terminal displays the extracted fields, including contact details, or a failure message for each attempted ID.

```bash
python extractor.py ids.txt
```

To resume after an interruption or add IDs, edit `ids.txt` and run the same command. The scraper loads the existing list, keeps the last record for each duplicate ID, and skips saved records without an `error` key. Records for IDs removed from the input list stay in the output.

The scraper saves each new or updated record and writes the full list again at the end. It makes one fetch attempt per eligible input line. An ID with a saved error is eligible again on its next occurrence, including on a later run. There is no automatic retry loop.

For example, a run with two saved successes and the excluded ID prints this summary.

```text
Fetched 0, 0 failed this run, skipped 2 already saved, 1 excluded
results.json now holds 2 professor(s), 0 failed
```

`Fetched` counts attempts, including failures. The summary counts saved profiles and excluded IDs separately when it reports skips. The last line counts successful profiles and error records across the entire saved file.

### 3. Export to Excel

```bash
python json_to_excel.py
```

This reads `results.json` and writes `professors.xlsx`. To convert the redacted sample offline, use the command in [Testing](#testing).

### Custom paths and refresh

To keep a separate dataset, pass its JSON path to both scripts and choose a new workbook name.

```bash
python extractor.py ids.txt animals.json
python json_to_excel.py animals.json animals.xlsx
```

To use the default workbook name instead, pass only the JSON path. This overwrites any existing `professors.xlsx`.

```bash
python json_to_excel.py animals.json
```

To update saved profiles, run one of these commands for the dataset you want to refresh.

```bash
python extractor.py ids.txt --refresh
python extractor.py ids.txt animals.json --refresh
```

**A failed refresh keeps the last successful profile.** The scraper prints the fetch or parsing error and counts the attempt under `failed this run`. A successful refresh replaces the saved profile. Run the converter again to update the workbook.

## Output

| Path | Format | Contents |
|---|---|---|
| `results.json` or the chosen `output_file` | UTF-8 JSON | A list of success and failure records, indented by two spaces |
| `results.json.bak` or `<output_file>.bak` | Copy of the original file | Backup of a nonempty output that the extractor cannot load as a JSON list |
| `results.json.<random>.tmp` or the equivalent beside a custom output | Temporary JSON | The extractor writes and flushes this file before atomically replacing the output. A forced termination can leave it behind. |
| `professors.xlsx` or the chosen `output_xlsx` | Excel workbook | One `Professors` worksheet with a header and a row per JSON object |

[.gitignore](.gitignore) excludes `ids.txt`, `results.json`, `*.bak`, and `*.xlsx`. The scraped files can contain personal contact details. Custom JSON names such as `animals.json`, leftover `.tmp` files, and the test log `usage.txt` are outside those rules. Keep them out of commits.

### Example record

The first object in [sample_results.json](sample_results.json) has a masked email. Live runs print and save the email text as extracted.

```json
{
  "id": "0018190",
  "url": "https://person.zju.edu.cn/en/0018190",
  "name": "Wang Qishan",
  "chinese_name": "王起山",
  "degree": "Ph. D",
  "positions": ["Professor", "Doctoral supervisor"],
  "department": "College of Animal Sciences",
  "email": "w****@zju.edu.cn",
  "address": "Animal Science Bld E215, Zhejiang University Zijingang Campus",
  "research": [
    "Statistic Genomics and Bioinformatics",
    "Functional Genomics and Molecular Breeding"
  ],
  "tabs": ["Biography", "Courses", "Publications", "Research Supports"]
}
```

### Excel conversion and verification

The converter uses every key found across the input objects, including `error` on failed profiles. It skips non-object entries and reports their count. The worksheet has a bold, frozen header row, filters, and wrapped data cells.

- Missing values and `null` become blank cells. Lists use one item per line in a single cell. Booleans become `TRUE` or `FALSE`, numbers become text, and nested objects become JSON text.
- The converter stores nonempty data cells as strings to preserve leading zeros and keep values such as `=SUM(...)` from becoming formulas.
- The converter reopens the workbook and checks the header, row count, and every data cell against the converted text after removing unsupported control characters. It prints `all match` only if verification succeeds and no cells were truncated.
- For values longer than 32,767 characters, the converter checks the portion that fits in Excel and reports the number of truncated cells and each affected row and column. Successful verification returns status 0, including when cells were truncated. A mismatch returns status 1.

## Project structure

| Tracked file | Purpose |
|---|---|
| [README.md](README.md) | Setup, usage, and reference |
| [extractor.py](extractor.py) | Fetches profiles, parses HTML, and saves JSON |
| [json_to_excel.py](json_to_excel.py) | Converts JSON and verifies the workbook |
| [tests/](tests/) | Offline `unittest` checks for the scraper and Excel converter |
| [requirements.txt](requirements.txt) | Pinned Python dependencies |
| [ids.example.txt](ids.example.txt) | Three example profile IDs |
| [sample_results.json](sample_results.json) | Two redacted profiles and one 404 record for offline conversion |
| [.gitignore](.gitignore) | Excludes local environments, caches, and generated data |

## Testing

Never test against the live university server. The unit tests mock HTTP requests and use temporary files. After installation, run the tests and the ZJU checks from [CI](../.github/workflows/ci.yml) in Bash. On Windows, use Git Bash with the environment active. These commands create or update `__pycache__/`, `sample.xlsx`, and `usage.txt`.

```bash
python -m unittest discover -s tests -v
python -m compileall extractor.py json_to_excel.py
python json_to_excel.py sample_results.json sample.xlsx
python extractor.py 2>&1 | tee usage.txt
grep -q "Usage: python extractor.py" usage.txt
```

The converter should report `3 row(s), 12 column(s)` and verify 36 cells, 25 of them nonempty, with `all match`. Calling the extractor without arguments prints usage to standard error and exits with status 2 before any request. With Bash's default pipeline settings, `tee` supplies the pipeline's exit status. The final `grep` succeeds silently when it finds the usage line.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `Usage: python extractor.py` or `Unknown option: --help` | Supply one ID file and optionally one output path. The only supported flag is `--refresh`. The extractor prints usage to standard error and exits with status 2 on invalid arguments. |
| `Usage: python json_to_excel.py` | Use zero, one, or two positional paths. The converter returns status 1 for invalid arguments. |
| `FileNotFoundError` or `PermissionError` | Check the ID file path and permissions. Make sure the output directory exists and is writable. The extractor lets these file errors propagate. |
| `UnicodeDecodeError` or a garbled first ID | Save the input as UTF-8 without a byte order mark. For garbled profile text, compare the page with the saved data. The scraper uses `response.text` and offers no encoding override. |
| `Failed to fetch:` with a 404 | Check the exact English profile URL in a browser. Preserve leading zeros and use the ID from ZJU's English page. |
| `Failed to fetch:` with a timeout or connection error | Check HTTPS connectivity to `person.zju.edu.cn`. Rerun the same command to retry saved errors. Use `--refresh` to retry an ID with a retained profile. |
| HTTP 429 or repeated server errors | Stop the run with Ctrl+C and wait before trying a smaller list. The scraper reports HTTP errors and continues with the fixed delay. |
| `Profile header not found` or `Failed to parse:` | Check whether the URL opens a profile or a different page, or whether the site layout changed. The parser expects a `.personal_top` element. |
| `Could not read` or `does not contain a JSON list` | Check the JSON path, permissions, and syntax. The converter stops on these errors. The extractor starts a new list for an empty output and backs up a nonempty file with invalid JSON or a non-list value. If a nonempty `.bak` already exists, move it aside before retrying. |
| `has no records to convert` | Use a JSON list with at least one object. An empty ID file can produce `[]` on a first run. |
| `Could not write` | Close the workbook in Excel and check the destination permissions. Use a filename ending in `.xlsx` so openpyxl can reopen it. |
| `cell(s) truncated` | Check the reported rows and columns against the JSON for the full text. Excel stores up to 32,767 characters per cell. |
| `VERIFICATION FAILED` | Check the reported differences against the JSON. A mismatch returns status 1 and leaves the written workbook in place. |

## FAQ

### Can I collect every ZJU profile at once?

The scraper has no directory search or bulk endpoint. Supply the IDs you need in a text file.

### Can I use it for another university?

The parser depends on ZJU's `.personal_top`, `.personal_name`, `.collegeName`, and `#tab_nav` markup. Other sites need their own parsing logic. See the [contributing guide](../CONTRIBUTING.md) for adding a university.

### Why is a name in all caps or one word?

The scraper trims the name text and preserves its capitalization and spacing. The sample includes both `SUNHUIZENG` and `Wang Qishan`.

### Why is `chinese_name` null?

The scraper takes the title text before the first hyphen and checks for a character in the range `一` through `鿿`. A missing title or a prefix containing only English text yields `null`.

### Where are the tab contents?

The scraper reads labels from `#tab_nav li`. Open the saved profile URL to read the biography, publications, and other tab contents.

### Does the scraper check whether crawling is allowed?

It skips `0091227` using the fixed exclusion list and counts it under `excluded` even with `--refresh`. Check the current [robots.txt](https://person.zju.edu.cn/robots.txt) and site terms before collecting profiles.

## Responsible use

- Request only the profiles you need. Keep the one-second delay and respect the site's crawling rules.
- Protect the JSON, backups, workbooks, and terminal logs. They may contain personal contact details.
- Avoid publishing contact lists or using collected addresses for unsolicited bulk email. Follow the privacy rules that apply to your use of the data.

For bug reports and pull requests, see [CONTRIBUTING.md](../CONTRIBUTING.md). Use the committed sample for tests and keep real email addresses out of the repository.

## License

[MIT](../LICENSE) © Saqib Ali Javaid

This independent project has no affiliation with or endorsement from Zhejiang University.
