# GZU Professor CV Extractor

Turns scanned professor profile PDFs from Guizhou University (GZU, 贵州大学), College of Animal
Science, into searchable plain text. The PDFs are image-only, so the script renders each page and
runs OCR on it with Tesseract, recognizing Simplified Chinese and English. You get one `.txt` file per
PDF, with the text split by page.

Part of [China University Faculty Tools](../README.md).

> **Status: early stage.** This tool extracts raw text only. It does not download PDFs or parse the
> text into structured fields (positions, research areas, contacts) yet. The professor's name is
> detected and printed, but not saved.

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

| Item | Description | Example |
|---|---|---|
| Page text | OCR text of every page, in order, under a `--- Page N ---` header | `--- Page 1 ---` followed by the page's text |
| Name (printed only) | The value of the 姓名 (Name) row in the profile table on page 1, shown in the terminal | `Detected name: 张三` |

**Scope:** profile PDFs that you place in the `pdfs/` folder yourself. The script works on any
scanned PDF, but the name detection expects the GZU profile layout: a 个人信息 (personal information)
table whose first cell is labeled 姓名.

## Requirements

- **Python 3.10 or newer** (the code uses `str | None` type hints). CI checks it on Python 3.10 to 3.13.
- **Tesseract OCR 4 or newer** on your `PATH`, with the **Simplified Chinese (`chi_sim`)** and
  **English (`eng`)** language data. The script calls the `tesseract` command directly.
- macOS, Linux or Windows. No network access is needed: everything runs locally.

| Python package | Used for |
|---|---|
| [PyMuPDF](https://pymupdf.readthedocs.io/) (`fitz`) | Opening PDFs and rendering each page to an image for OCR |

## Installation

1. Install Tesseract with the Chinese language data.

   ```bash
   # macOS (Homebrew)
   brew install tesseract tesseract-lang

   # Debian / Ubuntu
   sudo apt-get install tesseract-ocr tesseract-ocr-chi-sim

   # Windows: install from https://github.com/UB-Mannheim/tesseract/wiki,
   # tick "Chinese (Simplified)" under additional languages, and add it to PATH.
   ```

   Check that both languages are available:

   ```bash
   tesseract --list-langs   # the list must include chi_sim and eng
   ```

2. Get the code and install the Python dependency.

   ```bash
   git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
   cd china-university-faculty-tools/gzu-professor-scraper

   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

## Configuration

There are no environment variables or config files. Settings are constants at the top of
[`extract_pdf.py`](extract_pdf.py):

| Constant | Default | What it changes |
|---|---|---|
| `OCR_LANG` | `"chi_sim+eng"` | Tesseract languages. Add more with `+`, for example `"chi_sim+chi_tra+eng"` (each must be installed). |
| `ZOOM` | `3` | Render scale for the full-page OCR pass. Higher is more accurate on small text, but slower. |
| `NAME_ZOOM` | `4` | Render scale for the separate name-detection pass on page 1. |
| `PDFS_DIR` | `pdfs/` next to the script | Where PDFs are read from when you run the script without arguments. |
| `TEXTS_DIR` | `texts/` next to the script | Where `.txt` files are written. Created automatically. |
| `NAME_ROW_RE` | matches `姓名` followed by a value | Pattern used to find the name on page 1. Change it for profiles with a different layout. |

The full-page pass uses Tesseract's automatic page segmentation. Name detection uses sparse-text
mode (`--psm 12`), because the automatic mode often skips the photo-and-table header where the name
sits.

## Usage

Put the profile PDFs in `pdfs/`, then run one of these from the `gzu-professor-scraper` folder:

```bash
python extract_pdf.py                    # every PDF in pdfs/, in alphabetical order
python extract_pdf.py some-profile.pdf   # one PDF, looked up in the current folder, then in pdfs/
python extract_pdf.py /path/to/cv.pdf    # any PDF, by relative or absolute path
```

Example terminal output for a two-page PDF:

```text
Processing some-profile.pdf...
  Detected name: 张三
  OCR'ing page 1/2...
  OCR'ing page 2/2...
  Saved OCR text to .../gzu-professor-scraper/texts/some-profile.txt
```

Progress messages go to standard error, and the "Saved" line goes to standard output. Each run
overwrites any existing `.txt` file with the same name.

## Output

| Path | Format | Contents |
|---|---|---|
| `texts/<pdf name>.txt` | UTF-8 text | The OCR text of each page, separated by `--- Page N ---` headers |

Example (made-up content):

```text
--- Page 1 ---
个人信息
姓名 张三 性别 男
...

--- Page 2 ---
...
```

`pdfs/` and `texts/` are git-ignored, apart from an empty `.gitkeep` that keeps each folder in the
repository. Profile CVs contain personal details, so never commit them.

## Project structure

| Path | Purpose |
|---|---|
| [`extract_pdf.py`](extract_pdf.py) | The whole tool: renders pages, runs Tesseract, detects the name, writes the text |
| [`requirements.txt`](requirements.txt) | Python dependency (PyMuPDF) |
| `pdfs/` | Input folder for profile PDFs (git-ignored) |
| `texts/` | Output folder for OCR text (git-ignored) |
| [`.gitignore`](.gitignore) | Keeps PDFs and OCR output out of Git |

## Testing

There is no automated test suite yet, because the script needs real scanned PDFs and Tesseract. CI
only checks that the script compiles:

```bash
python -m compileall extract_pdf.py
```

To check a change by hand, run the script on one PDF and compare the text with the original.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `FileNotFoundError: ... 'tesseract'` | Tesseract is not installed or not on `PATH`. Install it (see [Installation](#installation)) and check with `tesseract --version`. |
| `RuntimeError: ... Failed loading language 'chi_sim'` | The Chinese language data is missing. Install `tesseract-lang` (macOS) or `tesseract-ocr-chi-sim` (Debian/Ubuntu). |
| `No PDFs found in .../pdfs` | The `pdfs/` folder is empty. Add PDFs, or pass a file path as the argument. |
| `Could not find PDF: ...` | The file is not in the current folder or in `pdfs/`. Check the name, or use a full path. |
| `Detected name: (not found)` | Page 1 has no 姓名 row, or OCR misread it. The text file is still written; adjust `NAME_ROW_RE` or `NAME_ZOOM` if it happens often. |
| Garbled or missing characters | The scan is low resolution. Raise `ZOOM` (for example to `4`) at the cost of speed. |
| `ModuleNotFoundError: No module named 'fitz'` | The virtual environment is not active, or dependencies are not installed. Run `pip install -r requirements.txt`. |

## Responsible use

The PDFs contain personal information about real people. Keep them and the extracted text private,
use them only for legitimate academic purposes, and do not republish them.

## License

[MIT](../LICENSE) © Saqib Ali Javaid. Contributions are welcome: see [CONTRIBUTING.md](../CONTRIBUTING.md).
