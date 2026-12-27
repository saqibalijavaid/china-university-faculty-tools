"""Extract text from scanned (image-only) PDFs via OCR and save as .txt files.

Reads PDFs from the pdfs/ subfolder (next to this script) and writes the
OCR'd text into the texts/ subfolder, using the same base filename.
Existing .txt files with the same name are overwritten.

Usage:
    python3 extract_pdf.py                 # process every PDF in pdfs/
    python3 extract_pdf.py 程安春.pdf        # process just this one (looked up in pdfs/)
    python3 extract_pdf.py /full/path.pdf   # or pass an absolute/relative path directly
"""

import re
import subprocess
import sys
from pathlib import Path

import fitz  # PyMuPDF

OCR_LANG = "chi_sim+eng"
ZOOM = 3  # render at ~3x for better OCR accuracy
NAME_ZOOM = 4  # higher-res render used just for name detection on page 1

SCRIPT_DIR = Path(__file__).resolve().parent
PDFS_DIR = SCRIPT_DIR / "pdfs"
TEXTS_DIR = SCRIPT_DIR / "texts"

# Profile PDFs use a "个人信息" table whose first cell is labeled 姓名 (Name).
NAME_ROW_RE = re.compile(r"姓\s*名\s*[|:：]?\s*([^\s|:：]+)")


def ocr_page(pix: fitz.Pixmap, psm: str | None = None) -> str:
    cmd = ["tesseract", "stdin", "stdout", "-l", OCR_LANG]
    if psm is not None:
        cmd += ["--psm", psm]
    result = subprocess.run(
        cmd,
        input=pix.tobytes("png"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
    return result.stdout.decode("utf-8")


def detect_name(first_page: fitz.Page) -> str | None:
    """Best-effort extraction of the "姓名" (name) field from page 1.

    The normal full-page OCR pass (psm 3, automatic layout) often skips this
    row entirely because it sits in a photo+table header that gets
    misclassified as non-text. Sparse-text mode (psm 12) reliably picks it
    up instead.
    """
    pix = first_page.get_pixmap(matrix=fitz.Matrix(NAME_ZOOM, NAME_ZOOM))
    text = ocr_page(pix, psm="12")
    match = NAME_ROW_RE.search(text)
    return match.group(1) if match else None


def process_pdf(pdf_path: Path) -> None:
    output_path = TEXTS_DIR / (pdf_path.stem + ".txt")

    doc = fitz.open(pdf_path)
    matrix = fitz.Matrix(ZOOM, ZOOM)
    pages_text = []

    name = detect_name(doc[0])
    print(f"  Detected name: {name if name else '(not found)'}", file=sys.stderr)

    for i, page in enumerate(doc, start=1):
        print(f"  OCR'ing page {i}/{len(doc)}...", file=sys.stderr)
        pix = page.get_pixmap(matrix=matrix)
        text = ocr_page(pix)
        pages_text.append(f"--- Page {i} ---\n{text.strip()}")

    output_path.write_text("\n\n".join(pages_text), encoding="utf-8")
    print(f"  Saved OCR text to {output_path}")


def resolve_pdf_path(arg: str) -> Path:
    path = Path(arg)
    if path.exists():
        return path
    candidate = PDFS_DIR / arg
    if candidate.exists():
        return candidate
    raise FileNotFoundError(f"Could not find PDF: {arg} (looked in '.' and '{PDFS_DIR}')")


def main() -> None:
    TEXTS_DIR.mkdir(exist_ok=True)

    if len(sys.argv) > 2:
        print(f"Usage: python3 {Path(__file__).name} [path-to-pdf]", file=sys.stderr)
        sys.exit(1)

    if len(sys.argv) == 2:
        pdf_paths = [resolve_pdf_path(sys.argv[1])]
    else:
        pdf_paths = sorted(PDFS_DIR.glob("*.pdf"))
        if not pdf_paths:
            print(f"No PDFs found in {PDFS_DIR}", file=sys.stderr)
            sys.exit(1)

    for pdf_path in pdf_paths:
        print(f"Processing {pdf_path.name}...", file=sys.stderr)
        process_pdf(pdf_path)


if __name__ == "__main__":
    main()
