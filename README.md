# China University Faculty Tools

[![CI](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/saqibalijavaid/china-university-faculty-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

Command-line Python tools for collecting public faculty information from Chinese universities and
turning it into clean JSON and Excel, plus a local translator for Chinese text in the results.
Useful for academic research, finding supervisors and collaborators, and building faculty
directories.

| Tool | What it does |
|---|---|
| [`zju-professor-scraper`](zju-professor-scraper) | Zhejiang University (ZJU): scrapes public profiles at person.zju.edu.cn into JSON and Excel |
| [`hzau-professor-scraper`](hzau-professor-scraper) | Huazhong Agricultural University (HZAU), College of Animal Science and Technology: collects the department faculty list, then every linked profile, with resumable progress and validation |
| [`nwafu-professor-scraper`](nwafu-professor-scraper) | Northwest A&F University (NWAFU), College of Animal Science and Technology: collects faculty URLs and scrapes the English profiles into JSON and Excel |
| [`gzu-professor-scraper`](gzu-professor-scraper) | Guizhou University (GZU): OCR for scanned professor CV PDFs (Chinese and English) into plain text. Early stage |
| [`local-document-translator`](local-document-translator) | Translates Chinese text inside any JSON file to English, offline, with Meta's NLLB-200 model, keeping the JSON structure intact |

Each tool is self-contained: open its folder and follow its README. They share no code, so each has
its own `requirements.txt` and virtual environment.

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/<tool-folder>
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Responsible use

These tools read public pages from live university servers. Keep request rates low, use the
built-in delays, and respect each site's terms. Scraped results contain people's contact details:
they are git-ignored in every tool and should not be republished.

## License

[MIT](LICENSE) © Saqib Ali Javaid
