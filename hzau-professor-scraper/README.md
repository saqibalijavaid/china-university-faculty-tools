# HZAU Professor Scraper

This is a standalone project for the College of Animal Science and Technology / College of Veterinary Medicine at Huazhong Agricultural University (HZAU).

The catalog collector downloads the official department faculty page and stores every linked professor under the department shown on that page. The detail crawler then preserves and structures the complete content available from each linked professor profile.

Source page: <https://my.hzau.edu.cn/szdw/xxyjzx.htm>

## Outputs

- `raw_html/xxyjzx.html` — exact response body downloaded from the official page.
- `department_professors.json` — department-wise structured records, source metadata, and extraction audit.
- `department_professors.csv` — the same professor rows in a simple review-friendly table.

Both the original `href` and the fully resolved URL are retained. Names are kept in the source language; no browser translation is used.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python collect_department_professors.py
```

## Verify the saved snapshot

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The catalog command does not visit or scrape any professor detail page; use the detail scraper below for that stage.

## Professor detail scraper

The detail crawler is resumable and isolates failures at three levels: professor,
section, and individual section record. It saves progress after every professor,
keeps the raw response for each successful request, and maintains a retry queue.
Legacy HTTP links on `faculty.hzau.edu.cn` are requested through HTTPS to avoid
long redirect/read stalls. The default read timeout is bounded at 30 seconds.

Five-profile pilot:

```bash
.venv/bin/python scrape_professor_details.py \
  --names "赵书红,彭健,苗义良,李翔,金梅林"
```

Resume all unfinished profiles:

```bash
.venv/bin/python scrape_professor_details.py
```

Retry only failed, partially completed, or interrupted profiles:

```bash
.venv/bin/python scrape_professor_details.py --retry-failed
```

Already successful profiles are skipped unless `--force` is supplied. The main
operational files are:

- `state/scrape_state.json` — durable per-professor progress and attempts.
- `state/failed_profiles.json` — retry-ready failed/partial queue.
- `logs/scrape_<run-id>.log` — readable run log.
- `logs/events.jsonl` — append-only structured request/profile events.
- `results/professors/*.json` — one atomic checkpoint per professor.
- `results/all_professors.json` — combined successful and partial results.

## Validate the completed dataset

```bash
.venv/bin/python validate_results.py
```

This writes `results/validation_report.json` and exits nonzero if manifest
coverage, department membership, unique IDs/URLs, per-professor JSON files,
state statuses, section counts, detail statuses, raw-file references, or raw
home-page hashes fail validation.

The completed snapshot contains 177/177 successful professors across 10
departments. The current validation report has no errors or warnings, and the
failure queue is empty.

## Export to Excel

```bash
.venv/bin/python json_to_excel.py
```

This creates `hzau_professors.xlsx` with exactly two sheets:

- `Professors` — one row per professor with 22 useful identity, department,
  academic, contact, biography, education, research, publication, award,
  teaching, and profile columns.
- `Complete Data` — the entire `results/all_professors.json`, including dataset
  metadata and every complete professor object, stored in Excel-safe chunks.

The exporter reopens the saved workbook, reconstructs the entire source JSON,
and compares it with the original before replacing the output file. Oversized
readable cells on the first sheet are shortened with a visible marker; their
complete values remain uncut in `Complete Data`.
