# GZU Professor CV Extractor

Turns scanned (image-only) professor profile PDFs into plain text with OCR. It reads every PDF in
`pdfs/` and writes a `.txt` file with the same name into `texts/`. Chinese and English text are both
recognized, and the professor's name is read from the 姓名 (Name) row on page 1.

Early stage: this extracts text only. Structured fields (positions, research, contacts) are not
parsed yet.

## Setup

Needs [Tesseract](https://github.com/tesseract-ocr/tesseract) with the Simplified Chinese language
pack, plus Python 3.11+.

```bash
brew install tesseract tesseract-lang        # macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Use

```bash
python extract_pdf.py                  # every PDF in pdfs/
python extract_pdf.py some-profile.pdf # one PDF from pdfs/
python extract_pdf.py /path/to/cv.pdf  # any PDF path
```

`pdfs/` and `texts/` are git-ignored: profile CVs contain personal details and are never committed.
