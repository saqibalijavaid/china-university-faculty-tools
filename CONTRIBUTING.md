# Contributing

Thanks for taking an interest in the project.

## Setup

Each tool is a separate folder with its own dependencies. Work inside that folder:

```bash
cd <tool-folder>
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Do not scrape in tests

Every scraper here talks to a live university server. Please do not add tests, CI steps, or
examples that fetch from it — CI runs on every push, and pointing that at someone else's
server is abusive and makes builds flaky besides.

Test against committed samples and fixtures instead. For the ZJU scraper:

```bash
python json_to_excel.py sample_results.json /tmp/out.xlsx
```

That exercises the full conversion path, including its cell-by-cell verification, with no
network access at all.

If you need to check scraping changes by hand, use a short `ids.txt` and keep the one
second delay between requests.

## Before opening a pull request

- `python -m compileall extractor.py json_to_excel.py` passes
- The Excel conversion above reports `all match`
- No real email addresses in anything you commit — `sample_results.json` keeps them
  masked (`w****@zju.edu.cn`), and `results.json` is gitignored for the same reason

## Adding another university

This comes up often, so to save you the investigation: the parser targets ZJU's markup
specifically (`.personal_top`, `.personal_name`, `.collegeName`, `#tab_nav`). Other
Chinese university faculty sites — XJTU, DLUT, SDU among them — were checked and share
none of those selectors, so they need their own parsing logic rather than a domain swap.

If you want to add one, the useful shape is a per-site parser that returns the same
record dictionary the ZJU one builds, with the site chosen by domain. Open an issue
first so we can agree on the structure.

The HZAU, NWAFU and translator tools have offline unit tests:

```bash
python -m unittest discover -s tests -v
```

The translator's tests do not need the downloaded model.
