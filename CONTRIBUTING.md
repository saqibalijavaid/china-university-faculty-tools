# Contributing

Thanks for taking an interest in China University Faculty Tools. Bug reports, fixes and new
university scrapers are all welcome.

## Repository layout

Each top-level folder is an independent tool with its own `README.md`, `requirements.txt`, tests and
`.gitignore`. Tools share no code, so a change to one tool should stay inside its folder.

## Setup

Work inside the tool's folder, with its own virtual environment (always named `.venv`):

```bash
cd <tool-folder>
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

All tools support Python 3.10 to 3.13.

## Running the checks

These are the same offline checks CI runs (see [ci.yml](.github/workflows/ci.yml)):

| Tool | Command (run inside the tool folder) |
|---|---|
| `zju-professor-scraper` | `python -m compileall extractor.py json_to_excel.py` and `python json_to_excel.py sample_results.json sample.xlsx` |
| `hzau-professor-scraper` | `python -m unittest discover -s tests -v` |
| `nwafu-professor-scraper` | `python -m unittest discover -s tests -v` |
| `local-document-translator` | `python -m unittest discover -s tests -v` (no model download needed) |
| `gzu-professor-scraper` | `python -m compileall extract_pdf.py` |

## Rules

### Never scrape in tests or CI

Every scraper here talks to a live university server. Do not add tests, CI steps or examples that
fetch from it: CI runs on every push, and pointing that at someone else's server is abusive and makes
builds flaky. Use committed fixtures, samples and mocked responses instead. When you check a scraping
change by hand, use a small selection (most scrapers have a `--limit` or ID-list option) and keep the
built-in delays.

### Never commit personal data

Scraped results, raw HTML of profile pages, OCR text, CV PDFs and logs contain people's personal
details. Each tool's `.gitignore` excludes them; keep it that way, and make any sample data clearly
fake (for example `Zhang San`, `zhangsan@example.edu.cn`). Do not commit downloaded models either.

### Keep documentation in step

If you change a command-line option, default, output file or dependency, update that tool's README in
the same pull request. READMEs follow one structure (What it collects, Requirements, Installation,
Configuration, Usage, Output, Project structure, Testing, Troubleshooting); new tools should too.

## Adding a new university

1. Create a folder named `<university-abbreviation>-professor-scraper`.
2. Include `README.md` (same structure as the others), `requirements.txt` with pinned versions,
   `.gitignore` that excludes all scraped output, and offline tests with fake fixtures.
3. Add the tool to the table in the root [README.md](README.md) and a job to
   [ci.yml](.github/workflows/ci.yml).

## Pull requests

- Keep each pull request focused on one tool and one change.
- Make sure the checks above pass.
- Describe what changed and how you tested it; the pull request template lists what to include.
