# Zhejiang University Faculty Scraper

[![CI](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](../LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

Collect Chinese university faculty data from the command line. This Python scraper reads
public professor profiles from Zhejiang University (ZJU) at
[person.zju.edu.cn](https://person.zju.edu.cn) and turns them into clean JSON and Excel —
useful for academic research, literature reviews, collaboration outreach, and building
faculty directories.

For each professor it extracts **name, Chinese name, degree, academic positions,
department, email, office address, research areas**, and the tabs published on their page.

```bash
python extractor.py ids.txt        # scrape profiles into results.json
python json_to_excel.py            # convert results.json into professors.xlsx
```

## Contents

- [Quick start](#quick-start)
- [Example output](#example-output)
- [Export to Excel](#export-to-excel)
- [Features](#features)
- [Finding a professor ID](#finding-a-professor-id)
- [FAQ](#faq)
- [Responsible use](#responsible-use)

## Quick start

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/zju-professor-scraper

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp ids.example.txt ids.txt
python extractor.py ids.txt
```

`ids.example.txt` contains three real ZJU professor IDs, so the first run works
immediately. Put one ID per line and add your own — blank lines and stray spaces are
ignored, so the file is easy to maintain by hand:

```
0008751
0015001
0016231
```

Results are printed to the terminal and saved to `results.json`. To write elsewhere:

```bash
python extractor.py ids.txt animals.json
```

### Adding more professors later

`results.json` is added to, never replaced. Each run loads the existing file first, so
you can keep appending IDs over time without losing anything already collected.

Professors already saved are skipped rather than re-fetched, so adding five new IDs to a
list of two hundred makes five requests, not two hundred and five. IDs that previously
failed are always retried. To re-fetch everyone and update saved data:

```bash
python extractor.py ids.txt --refresh
```

## Example output

`results.json` holds one entry per ID. See [`sample_results.json`](sample_results.json)
for a complete example (emails redacted).

```json
[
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
]
```

Fields the page does not provide come back as `null` — including `chinese_name`, which
many profiles do not publish. IDs that fail get an `error` field instead of the data
fields, so every ID you put in is accounted for in the output.

## Export to Excel

```bash
python json_to_excel.py                        # results.json -> professors.xlsx
python json_to_excel.py results.json out.xlsx  # explicit paths
```

The converter is built not to lose anything:

- Columns are the **union of every field across every record**, so fields only some
  professors have still get a column, and fields added to the scraper later appear
  automatically.
- List fields (`positions`, `research`, `tabs`) are written **one item per line** in a
  single cell, so no separator can collide with content — research areas frequently
  contain commas.
- Failed records are included as rows rather than dropped.
- Values Excel would mangle are handled: text like `=SUM(...)` is stored as text instead
  of a formula, control characters Excel rejects are stripped, and cells over Excel's
  32,767 character limit are truncated **and reported**.
- After writing, the workbook is **read back and compared cell by cell** against the
  JSON. The run only reports success if every value matches.

## Features

- **Resumable.** Already-scraped professors are skipped, so interrupted runs pick up
  where they left off.
- **Crash-safe saving.** `results.json` is written atomically — built alongside the old
  file and swapped in — so the file on disk is never half-written, even if the run is
  killed mid-save.
- **No duplicates.** Re-scraping an ID updates its existing record instead of adding a
  second copy.
- **Failures recorded, not dropped.** A 404 or missing profile becomes an `error` entry,
  and previously failed IDs are retried on the next run.
- **Polite.** One second between requests, and profiles disallowed by the site's
  `robots.txt` are skipped automatically.
- **Verified Excel export.** Every cell is checked against the source JSON after writing.

## Finding a professor ID

The ID is the last part of the profile URL:

```
https://person.zju.edu.cn/en/0008751
                             ^^^^^^^
```

Open any professor's page on [person.zju.edu.cn](https://person.zju.edu.cn) and copy it
from the address bar. IDs are usually seven digits, but some are names (`jxliu`) — both
work.

## FAQ

### Does this work with other Chinese universities?

No. The parser targets ZJU's specific page structure (`.personal_top`, `.personal_name`,
`.collegeName`, `#tab_nav`). Other Chinese university faculty sites — XJTU, DLUT and SDU
were checked — share none of those selectors, so each would need its own parsing logic
rather than just a different domain.

Adding one is welcome; see [CONTRIBUTING.md](../CONTRIBUTING.md) for the suggested shape.

### How do I scrape all ZJU professors at once?

You cannot, by design. There is no bulk endpoint here — you supply the IDs you want. That
keeps the load on the university's server proportional to what you actually need.

### Is scraping person.zju.edu.cn allowed?

The profile pages are public and are not disallowed by the site's
[robots.txt](https://person.zju.edu.cn/robots.txt), which this scraper follows — including
skipping the one profile the site asks crawlers to leave alone. See
[Responsible use](#responsible-use) before collecting at scale.

### Why does a professor's name come back as one capitalised word?

Because that is how the page publishes it. Some ZJU profiles romanise names as a single
token (`DULIUYANG`) and others as separate words (`Mingliang Jin`). Nothing is being
truncated.

### Why is chinese_name null for so many professors?

The Chinese name is read from the page title, and only a minority of ZJU profiles put it
there — the rest use the English name, a lab name, or something like
`"Prof. X's homepage"`. Rather than fill the field with whatever the title happened to
contain, the scraper only accepts it when it actually contains Chinese characters, and
leaves it `null` otherwise. Expect roughly a quarter of profiles to have one.

### Why does my ID return 404?

The profile does not exist at `person.zju.edu.cn/en/<id>`. Check the ID by opening that
URL in a browser. IDs copied from a different university's site, or from the Chinese
version of a page, will not resolve here.

### Where did the tab contents go?

Only tab *names* are collected. The pages load that content separately, so it is not in
the HTML the scraper receives. Open the profile URL to read it.

## Responsible use

This tool collects personal contact details of real people. A few things worth keeping in
mind:

- Keep the delay between requests. Do not remove it to go faster.
- Scrape the profiles you actually need, not the whole directory.
- Do not use the collected emails for bulk unsolicited mail. Aggregated academic contact
  lists are a common spam source, which is exactly why this repository ships redacted
  sample data and gitignores real output.
- Depending on where you are, collected personal data may fall under privacy law such as
  the GDPR or China's PIPL. Publishing a scraped dataset is a different matter from
  reading a public page.

## Contributing

Bug reports and pull requests are welcome — see [CONTRIBUTING.md](../CONTRIBUTING.md).
Please note that tests must not hit the live university server.

## License

[MIT](../LICENSE) © Saqib Ali Javaid

Not affiliated with or endorsed by Zhejiang University.
