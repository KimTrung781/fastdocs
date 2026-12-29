"""Turn an uploaded document into text lines and candidate parameters.

Word files are read directly, PDFs with a text layer are read directly, and scans/photos go through
OCR (PaddleOCR finds the lines, VietOCR reads them; see ocr_engine.py).
"""
from __future__ import annotations

import io
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .textutil import nfc, xml_safe

LABEL_VALUE = re.compile(r"^\s*(?P<label>[^:：]{2,60}?)\s*(?P<colon>[:：])\s*(?P<value>\S.*)$")
HAS_LETTER = re.compile(r"[^\W\d_]")
HEIC_EXT = {".heic", ".heif"}  # what an iPhone saves its photos as
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"} | HEIC_EXT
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


class NoLongerNeeded(Exception):
    """The document was removed or replaced while it was being read."""


# ---------- label: value detection ----------

def split_label_value(text: str) -> tuple[str, str] | None:
    m = LABEL_VALUE.match(text)
    if not m:
        return None
    label, value = nfc(m["label"]).strip(), nfc(m["value"]).strip()
    if not label or not value or value.startswith("//"):  # "https://..." is not a field
        return None
    if not HAS_LETTER.search(label):  # needs a letter: "1: ..." is a list number, not a field
        return None
    before, after = text[m.start("colon") - 1], text[m.end("colon") : m.end("colon") + 1]
    if before.isdigit() and after.isdigit():  # "from 17:30" is a time
        return None
    if len(label.split()) > 10:  # more like a sentence than a label
        return None
    return label, value


# One paragraph can hold several pairs: on lines of their own (Shift+Enter in Word), or next to each other
# with a tab in between ("Phone: 0905...<tab>Fax: 0236...").
_NEXT_PAIR = re.compile(r"\n|[ \t]*\t[ \t]*(?=[^:：\t\n]{2,60}(?:(?<!\d)[:：]|[:：](?!\d)))")


def label_values(text: str) -> list[tuple[str, int, int]]:
    """Every value in a paragraph that follows a label, as (label, start, end)."""
    found, start = [], 0
    cuts = [(m.start(), m.end()) for m in _NEXT_PAIR.finditer(text)]
    for end, following in [*cuts, (len(text), len(text))]:
        piece = text[start:end]
        if pair := split_label_value(piece):
            found.append((pair[0], start + LABEL_VALUE.match(piece).start("value"), start + len(piece.rstrip())))
        start = following
    return found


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
    from docx.text.paragraph import Paragraph

    from . import word

    doc = Document(io.BytesIO(path.read_bytes()))
    lines: list[str] = []
    params: list[dict] = []

    def look_for_pairs(par: Paragraph) -> str:
        text = nfc(word.text_of(par))
        for label, start, end in label_values(text):
            _add(params, label, text[start:end], 1, None)
        return text.strip()

    def read_table(table) -> None:
        for row in word.rows(table):
            cells: list[str] = []
            for cell in row:
                t = nfc(word.cell_text(cell, doc))
                if t and (not cells or cells[-1] != t):  # merged cells repeat their text
                    cells.append(t)
            if cells:
                lines.append(" | ".join(cells))
            # "Label | value", unless the first cell is a small text of its own ("Đại diện: Ông A | Đại diện: Bà B")
            if len(cells) == 2 and len(cells[0]) <= 60 and HAS_LETTER.search(cells[0]) and not split_label_value(cells[0]):
                _add(params, cells[0].rstrip(":：").strip(), cells[1], 1, None)
            else:
                for cell in row:
                    for par in word.paragraphs_in(cell.tc, doc) if cell.own else []:
                        look_for_pairs(par)
            for cell in row:
                for kind, inner in word.blocks(cell.tc) if cell.own else []:
                    if kind == "table":
                        read_table(inner)

    for kind, block in word.blocks(doc.element.body):
        if kind == "table":
            read_table(block)
        elif text := look_for_pairs(Paragraph(block, doc)):
            lines.append(text)
    return Extracted(lines, params, "docx", 1)


# ---------- PDF ----------

def _visible(text: str) -> str:
    """Without the invisible marks a PDF keeps where a word was split over two lines."""
    return xml_safe(nfc(text)).replace("\u00ad", "")


def _pdf_pages(path: Path):
    """Each page of a PDF, and whether somebody filled something in on it.

    What a customer typed into a form, or added with "Fill & Sign", is not part of the page itself: it lies on top, where
    neither the reading of the text nor the picture for the OCR would see it. It is made part of the page first.
    """
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_raw

    pdf = pdfium.PdfDocument(path.read_bytes())
    try:
        pdf.init_forms()  # before any page is opened
        for number in range(len(pdf)):
            page = pdf[number]
            filled_in = pdfium_raw.FPDFPage_Flatten(page, pdfium_raw.FLAT_NORMALDISPLAY) == pdfium_raw.FLATTEN_SUCCESS
            yield (pdf[number] if filled_in else page), filled_in  # opened again, or the change would not show
    finally:
        pdf.close()


def _lines_by_place(textpage) -> list[str]:
    """The lines as they look on the page: filled-in text stands at the end of the file, not behind its label."""
    pieces = []
    for i in range(textpage.count_rects()):
        left, bottom, right, top = textpage.get_rect(i)
        if text := " ".join(_visible(textpage.get_text_bounded(left, bottom, right, top)).split()):
            pieces.append({"text": text, "box": [left, -top, right, -bottom]})
    lines = []
    for row in group_rows(pieces):
        line = row[0]["text"]
        for before, piece in zip(row, row[1:]):
            gap, height = piece["box"][0] - before["box"][2], piece["box"][3] - piece["box"][1]
            line += (" " if gap > height * 0.1 else "") + piece["text"]
        lines.append(line)
    return lines


def read_pdf_text(path: Path) -> Extracted | None:
    """Read a PDF's embedded text; None when it has (almost) none, i.e. it is a scan."""
    pages = []
    for page, filled_in in _pdf_pages(path):
        textpage = page.get_textpage()
        if filled_in:
            pages.append(_lines_by_place(textpage))
        else:
            text = _visible(textpage.get_text_range()).replace("\r", "\n")
            pages.append([ln.strip() for ln in text.split("\n") if ln.strip()])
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


def as_rgb(picture):
    """Dark letters on light paper, whatever way the picture file stores its colours."""
    from PIL import Image

    if picture.mode.startswith("I") or picture.mode == "F":
        # 16 bits per dot, as some scanners save: a plain conversion would cut everything above 255 to white
        picture = picture.convert("F")
        lightest = max(picture.getextrema()[1], 255)
        picture = picture.point(lambda v: v * (255 / lightest) + 0).convert("L")
    elif picture.has_transparency_data:  # on white paper: see-through parts would otherwise turn black
        picture = picture.convert("RGBA")
        paper = Image.new("RGBA", picture.size, "white")
        paper.alpha_composite(picture)
        picture = paper
    return picture.convert("RGB")


def _frames(picture):
    """The pages of a picture file: a fax or a scanner can put many into one .tif."""
    if picture.format != "TIFF":
        yield picture
        return
    for number in range(getattr(picture, "n_frames", 1)):
        picture.seek(number)
        if number == 0 or not picture.tag_v2.get(254, 0) & 1:  # not the small preview some programs add
            yield picture


def _page_images(path: Path):
    """Yield PIL images for each page of a PDF (rendered by us) or of the image file."""
    from PIL import Image, ImageOps

    if path.suffix.lower() == ".pdf":
        for page, _ in _pdf_pages(path):
            yield page.render(scale=render_scale(*page.get_size())).to_pil().convert("RGB")
    else:
        if path.suffix.lower() in HEIC_EXT:
            import pi_heif

            pi_heif.register_heif_opener()
        with Image.open(io.BytesIO(path.read_bytes())) as picture:
            for page in _frames(picture):
                yield fit_pixels(as_rgb(ImageOps.exif_transpose(page)))


def read_with_ocr(path: Path, still_needed: Callable[[], bool] | None = None) -> Extracted:
    engine = get_engine()
    lines: list[str] = []
    params: list[dict] = []
    pages = 0
    for page_no, image in enumerate(_page_images(path), start=1):
        if still_needed and not still_needed():  # a long scan that was removed must not keep the next ones waiting
            raise NoLongerNeeded
        pages = page_no
        for row in group_rows(engine.read(image)):
            text = " ".join(l["text"] for l in row)
            lines.append(text)
            if pair := split_label_value(text):
                _add(params, *pair, page_no, round(min(l["score"] for l in row), 3))
    return Extracted(lines, params, "ocr", pages)


# ---------- entry point ----------

def extract_document(path: Path, still_needed: Callable[[], bool] | None = None) -> Extracted:
    ext = path.suffix.lower()
    if ext == ".docx":
        return read_docx(path)
    if ext == ".pdf":
        return read_pdf_text(path) or read_with_ocr(path, still_needed)
    if ext in IMAGE_EXT:
        return read_with_ocr(path, still_needed)
    raise ValueError(f"Unsupported file type: {ext or '(none)'}")
