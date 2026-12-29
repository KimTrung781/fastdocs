"""Turn an uploaded document into text lines and candidate parameters.

Word files are read directly, PDFs with a text layer are read directly, and scans/photos go through
OCR (PaddleOCR finds the lines, VietOCR reads them; see ocr_engine.py).
"""
from __future__ import annotations

import io
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

LABEL_VALUE = re.compile(r"^\s*(?P<label>[^:：]{2,60}?)\s*[:：]\s*(?P<value>\S.*)$")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
ALLOWED_EXT = IMAGE_EXT | {".pdf", ".docx"}
PDF_DPI = 300
MIN_TEXT_CHARS_PER_PAGE = 25  # fewer than this and a PDF is treated as a scan
MAX_PIXELS = 40_000_000  # more than an A3 page at 300 DPI; a poster at that DPI would run a PC out of memory

# Every reader below takes the whole file into memory first. Reading a scan can take minutes, and Windows
# refuses to delete or replace a file for as long as it is open.


@dataclass
class Extracted:
    lines: list[str]
    params: list[dict]  # {key, value, confidence | None, page}
    engine: str  # "docx" | "pdf-text" | "ocr"
    pages: int


# ---------- label: value detection ----------

def split_label_value(text: str) -> tuple[str, str] | None:
    m = LABEL_VALUE.match(text)
    if not m:
        return None
    label = unicodedata.normalize("NFC", m["label"]).strip().rstrip(":：").strip()
    value = unicodedata.normalize("NFC", m["value"]).strip()
    if not label or not value or value.startswith("//"):  # "https://..." is not a field
        return None
    if not re.search(r"[^\W\d_]", label):  # needs a letter: "17:30" is a time, not a field
        return None
    if len(label.split()) > 10:  # more like a sentence than a label
        return None
    return label, value


def _add(params: list[dict], label: str, value: str, page: int, confidence: float | None) -> None:
    sig = (label.casefold(), value)
    if any((p["key"].casefold(), p["value"]) == sig for p in params):
        return
    params.append({"key": label[:120], "value": value, "confidence": confidence, "page": page})


def _from_lines(lines_by_page: list[list[str]]) -> tuple[list[str], list[dict]]:
    lines, params = [], []
    for page_no, page_lines in enumerate(lines_by_page, start=1):
        for text in page_lines:
            lines.append(text)
            pair = split_label_value(text)
            if pair:
                _add(params, *pair, page_no, None)
    return lines, params


# ---------- Word ----------

def read_docx(path: Path) -> Extracted:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(path.read_bytes()))
    lines: list[str] = []
    params: list[dict] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text.strip()
            if text:
                lines.append(text)
                if pair := split_label_value(text):
                    _add(params, *pair, 1, None)
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                cells: list[str] = []
                for cell in row.cells:
                    t = " ".join(cell.text.split())
                    if t and (not cells or cells[-1] != t):  # merged cells repeat their text
                        cells.append(t)
                if not cells:
                    continue
                lines.append(" | ".join(cells))
                if len(cells) == 2 and len(cells[0]) <= 60:
                    _add(params, cells[0].rstrip(":：").strip(), cells[1], 1, None)
                else:
                    for t in cells:
                        if pair := split_label_value(t):
                            _add(params, *pair, 1, None)
    return Extracted(lines, params, "docx", 1)


# ---------- PDF ----------

def read_pdf_text(path: Path) -> Extracted | None:
    """Read a PDF's embedded text; None when it has (almost) none, i.e. it is a scan."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path.read_bytes())
    try:
        pages = []
        for page in pdf:
            text = page.get_textpage().get_text_range()
            pages.append([ln.strip() for ln in text.replace("\r", "\n").split("\n") if ln.strip()])
    finally:
        pdf.close()
    chars = sum(len(ln) for p in pages for ln in p)
    if chars < MIN_TEXT_CHARS_PER_PAGE * max(len(pages), 1):
        return None
    lines, params = _from_lines(pages)
    return Extracted(lines, params, "pdf-text", len(pages))


# ---------- OCR ----------

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        from .ocr_engine import DEFAULT_DET_MODEL, VietPaddleOCR

        _engine = VietPaddleOCR(det_model=os.environ.get("FASTDOCS_DET_MODEL", DEFAULT_DET_MODEL))
    return _engine


def group_rows(lines: list[dict]) -> list[list[dict]]:
    """Group OCR boxes that sit on the same visual row, left to right."""
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: (l["box"][1] + l["box"][3]) / 2):
        cy = (ln["box"][1] + ln["box"][3]) / 2
        height = max(ln["box"][3] - ln["box"][1], 1)
        for row in rows:
            ry = sum((l["box"][1] + l["box"][3]) / 2 for l in row) / len(row)
            if abs(cy - ry) < height * 0.6:
                row.append(ln)
                break
        else:
            rows.append([ln])
    return [sorted(r, key=lambda l: l["box"][0]) for r in rows]


def render_scale(width: float, height: float) -> float:
    """Pixels per PDF point: 300 DPI, less for pages so large that the picture would not fit in memory."""
    return min(PDF_DPI / 72, (MAX_PIXELS / max(width * height, 1)) ** 0.5)


def fit_pixels(image):
    """Shrink a very large picture to MAX_PIXELS."""
    pixels = image.width * image.height
    if pixels <= MAX_PIXELS:
        return image
    ratio = (MAX_PIXELS / pixels) ** 0.5
    return image.resize((max(int(image.width * ratio), 1), max(int(image.height * ratio), 1)))


def _page_images(path: Path):
    """Yield PIL images for each page of a PDF (rendered by us) or the single image file."""
    from PIL import Image, ImageOps

    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(path.read_bytes())
        try:
            for page in pdf:
                yield page.render(scale=render_scale(*page.get_size())).to_pil().convert("RGB")
        finally:
            pdf.close()
    else:
        with Image.open(io.BytesIO(path.read_bytes())) as picture:
            image = ImageOps.exif_transpose(picture).convert("RGB")
        yield fit_pixels(image)


def read_with_ocr(path: Path) -> Extracted:
    engine = get_engine()
    lines: list[str] = []
    params: list[dict] = []
    pages = 0
    for page_no, image in enumerate(_page_images(path), start=1):
        pages = page_no
        for row in group_rows(engine.read(image)):
            text = " ".join(l["text"] for l in row)
            lines.append(text)
            if pair := split_label_value(text):
                _add(params, *pair, page_no, round(min(l["score"] for l in row), 3))
    return Extracted(lines, params, "ocr", pages)


# ---------- entry point ----------

def extract_document(path: Path) -> Extracted:
    ext = path.suffix.lower()
    if ext == ".docx":
        return read_docx(path)
    if ext == ".pdf":
        return read_pdf_text(path) or read_with_ocr(path)
    if ext in IMAGE_EXT:
        return read_with_ocr(path)
    raise ValueError(f"Unsupported file type: {ext or '(none)'}")
