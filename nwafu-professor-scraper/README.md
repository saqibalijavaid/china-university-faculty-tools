# NWAFU Professor Scraper

Scraper for the English faculty pages of Northwest A&F University's College of
Animal Science and Technology.

The current first stage fetches the public
[faculty index](https://dkxy.nwafu.edu.cn/en/Faculty/index.htm), extracts every linked
professor detail-page URL, removes duplicates, and saves the URLs in their original page
order.

## Setup

```bash
cd nwafu-professor-scraper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Collect faculty URLs

```bash
python collect_faculty_urls.py
```

The default output is `faculty_urls.json`, containing a JSON array such as:

```json
[
  "https://dkxy.nwsuaf.edu.cn/en/Faculty/16534910b7274f5bbf141ee305149714.htm",
  "https://dkxy.nwsuaf.edu.cn/en/Faculty/0369528a096647f2ad56f6ca1b750cd0.htm"
]
```

To choose another output path:

```bash
python collect_faculty_urls.py data/faculty_urls.json
```

The index's HTML contains duplicate and empty anchors, and some visible names are linked
to the wrong page. For that reason, discovery trusts only official-host URLs matching
`/en/Faculty/<32-character-hex-id>.htm`; it does not use the anchor text. Faculty names
shown on the index without a detail-page link cannot be included in this URL-discovery
stage.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests use local HTML snippets and do not contact the university website.

## Scrape complete professor profiles

After generating `faculty_urls.json`, run:

```bash
python scrape_professors.py
```

This creates:

- `professors.json`: one ordered record for every input URL.
- `raw_html/<profile-id>.html`: the exact successful HTML response for each profile.
- `scrape_audit.json`: counts, integrity checks, warnings, and unavailable-page details.

The detail pages do not share one reliable schema. To avoid dropping information, every
successful record contains both normalized fields and a lossless fallback:

- Common fields: name, email addresses, phone numbers, addresses, academic titles, and
  institutions.
- Normalized section arrays for education, employment, research, projects, publications,
  achievements, teaching, teams, patents, professional service, and contact details.
- Every section in original order, including unknown headings, with paragraph, list, and
  table blocks.
- Every content link, image reference, downloadable attachment, and HTML metadata tag.
- Complete profile text, complete page text, response metadata, and a SHA-256 hash tied to
  the saved raw HTML.

Before making requests, the scraper seeds `professors.json` with all input URLs as
`pending`. It then saves atomically after each attempt. A network or parsing failure is
stored as an `error` or `parse_error` record and is retried on the next run; it is never
silently omitted. Successful profiles are skipped on later runs unless `--refresh` is
provided.

Useful development options:

```bash
python scrape_professors.py --limit 3  # fetch only three pending profiles
python scrape_professors.py --refresh  # re-fetch all profiles
```

## Export successful profiles to Excel

```bash
python json_to_excel.py
```

This exports only records whose status is `success` to `professors.xlsx`, using exactly
two sheets:

- `Professors`: one row per professor with the practical fields used most often—contact
  details, biography, education/work, research, projects, publications, awards,
  teaching, patents, professional service, team information, and profile URL.
- `Complete Data`: each professor's entire JSON record split into Excel-safe chunks.

After writing the workbook, the exporter reopens it, reconstructs every successful JSON
record from `Complete Data`, and compares it field-for-field with the source record. The
file is only accepted when every record matches exactly.
