# China University Faculty Tools

[![CI](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

Command-line Python tools for collecting public faculty information from Chinese universities and
turning it into clean JSON and Excel, plus an offline translator for the Chinese text in the results.
Useful for academic research, finding supervisors and collaborators, and building faculty
directories.

## Contents

- [Tools](#tools)
- [Typical workflow](#typical-workflow)
- [Getting started](#getting-started)
- [Repository layout](#repository-layout)
- [Requirements at a glance](#requirements-at-a-glance)
- [Data and privacy](#data-and-privacy)
- [Testing and CI](#testing-and-ci)
- [Contributing](#contributing)
- [License](#license)

## Tools

| Tool | University and scope | Output | Status |
|---|---|---|---|
| [`zju-professor-scraper`](zju-professor-scraper) | Zhejiang University (ZJU): any public profile on person.zju.edu.cn, by professor ID | JSON, Excel | Stable |
| [`hzau-professor-scraper`](hzau-professor-scraper) | Huazhong Agricultural University (HZAU), College of Animal Science and Technology: the full department faculty list, then every linked profile, with resumable progress and validation | JSON, CSV, Excel | Stable |
| [`nwafu-professor-scraper`](nwafu-professor-scraper) | Northwest A&F University (NWAFU), College of Animal Science and Technology: English faculty pages | JSON, Excel | Stable |
| [`gzu-professor-scraper`](gzu-professor-scraper) | Guizhou University (GZU), College of Animal Science: OCR for scanned professor CV PDFs (Chinese and English) | Plain text | Early stage |
| [`local-document-translator`](local-document-translator) | Any JSON file: translates Chinese string values to English offline with Meta's NLLB-200 model, keeping keys and structure intact | Translated JSON | Stable |

Each tool is self-contained, with its own README, `requirements.txt`, tests and virtual environment.
The tools share no code.

## Typical workflow

1. **Collect** profiles with the scraper for the university you need (or OCR CV PDFs with the GZU tool).
2. **Translate** Chinese fields in the resulting JSON to English with `local-document-translator`.
3. **Export** to Excel with the scraper's `json_to_excel.py` for review and sharing.

## Getting started

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/<tool-folder>

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Then follow that tool's README: each one documents its configuration, every command and option, the
files it writes, and troubleshooting.

## Repository layout

```text
china-university-faculty-tools/
├── zju-professor-scraper/        Zhejiang University scraper
├── hzau-professor-scraper/       Huazhong Agricultural University scraper
├── nwafu-professor-scraper/      Northwest A&F University scraper
├── gzu-professor-scraper/        Guizhou University CV PDF OCR
├── local-document-translator/    Offline Chinese-to-English JSON translator
├── .github/                      CI workflow, issue and pull request templates
├── CONTRIBUTING.md               How to set up, test and propose changes
├── LICENSE                       MIT
└── README.md                     This file
```

## Requirements at a glance

| Tool | Python | Other requirements | Network |
|---|---|---|---|
| ZJU scraper | 3.10+ | None | Needed to scrape |
| HZAU scraper | 3.10+ | None | Needed to scrape |
| NWAFU scraper | 3.10+ | None | Needed to scrape |
| GZU CV extractor | 3.10+ | Tesseract OCR with Simplified Chinese data | Not needed |
| JSON translator | 3.10+ | About 1.2 GB free disk for the model download, then about 600 MB | Only for the one-time model download |

## Data and privacy

The scrapers read public pages from live university servers, and their results contain people's
contact details. For that reason **no scraped data, OCR output, CV PDFs or downloaded models are
committed**: every tool's `.gitignore` excludes them, and the repository holds code, documentation,
tests and clearly fake sample data only. Run the tools to regenerate data when you need it.

Please keep request rates low (the scrapers have built-in delays), respect each site's terms, and do
not republish personal data.

## Testing and CI

Every tool has offline checks, and [GitHub Actions](.github/workflows/ci.yml) runs them on every push
and pull request with Python 3.10 to 3.13. CI never contacts a university server or downloads the
translation model. To run a tool's checks locally, see the Testing section of its README.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © Saqib Ali Javaid. The NLLB-200 translation model downloaded by
`local-document-translator` has its own license (CC BY-NC 4.0); see that tool's README.
