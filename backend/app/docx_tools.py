"""Word-document helpers for templates: find fields, preview, and fill them in.

A template is an ordinary .docx that is never modified. Fields remember WHERE their text lives as
(paragraph index, start, end) "spots"; filling a template copies the document and replaces those spans.
Paragraph text means the text of the paragraph's own runs (hyperlinks and content controls are not
editable), so previews, offsets and replacements always agree.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .extract import LABEL_VALUE, split_label_value
from .textutil import xml_safe

_HAS_LETTER = re.compile(r"[^\W\d_]")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def para_text(p: Paragraph) -> str:
    return "".join(r.text for r in p.runs)


def _unique_cells(row):
    seen, cells = set(), []
    for c in row.cells:
        if c._tc in seen:  # a merged cell shows up once per column it spans
            continue
        seen.add(c._tc)
        cells.append(c)
    return cells


def walk(parent, in_table: bool = False):
    """Yield (paragraph, in_table) in document order, descending into tables (also nested ones)."""
    for item in parent.iter_inner_content():
        if isinstance(item, Paragraph):
            yield item, in_table
        else:
            for row in item.rows:
                for cell in _unique_cells(row):
                    yield from walk(cell, True)


def paragraphs(doc) -> list[Paragraph]:
    return [p for p, _ in walk(doc)]


def _iter_tables(parent):
    for table in parent.tables:
        yield table
        for row in table.rows:
            for cell in _unique_cells(row):
                yield from _iter_tables(cell)


# ---------- previews and suggestions ----------

def preview(path: Path) -> list[dict]:
    doc = Document(str(path))
    return [{"index": i, "text": para_text(p), "in_table": t} for i, (p, t) in enumerate(walk(doc))]


def suggest_fields(path: Path) -> list[dict]:
    """Fields we can find on our own: 'Label: value' lines and two-column 'Label | value' table rows."""
    doc = Document(str(path))
    items = list(walk(doc))
    index_of = {p._p: i for i, (p, _) in enumerate(items)}
    found: list[tuple[int, int, int, str]] = []  # (paragraph, start, end, name)
    used: set[int] = set()

    for table in _iter_tables(doc):
        for row in table.rows:
            cells = _unique_cells(row)
            if len(cells) != 2:
                continue
            name = nfc(" ".join(cells[0].text.split())).rstrip(":：").strip()
            value_pars = [p for p in cells[1].paragraphs if para_text(p).strip()]
            if not name or len(name) > 60 or not _HAS_LETTER.search(name) or len(value_pars) != 1:
                continue
            idx = index_of.get(value_pars[0]._p)
            if idx is None:
                continue
            text = para_text(value_pars[0])
            found.append((idx, len(text) - len(text.lstrip()), len(text.rstrip()), name))
            used.add(idx)

    for i, (par, _) in enumerate(items):
        if i in used:
            continue
        text = para_text(par)
        m, pair = LABEL_VALUE.match(text), split_label_value(text)
        if m and pair and len(text.rstrip()) > m.start("value"):
            found.append((i, m.start("value"), len(text.rstrip()), pair[0]))

    found.sort()
    taken: set[str] = set()
    out = []
    for p, s, e, name in found:
        unique, n = name, 2
        while unique.casefold() in taken:
            unique, n = f"{name} ({n})", n + 1
        taken.add(unique.casefold())
        out.append({"name": unique[:120], "sample_value": para_text(items[p][0])[s:e], "spots": [{"p": p, "s": s, "e": e}]})
    return out


def find_all(path: Path, needle: str) -> list[dict]:
    """Every non-overlapping place `needle` appears, as spots."""
    spots = []
    for i, p in enumerate(paragraphs(Document(str(path)))):
        text, pos = para_text(p), 0
        while (j := text.find(needle, pos)) != -1:
            spots.append({"p": i, "s": j, "e": j + len(needle)})
            pos = j + len(needle)
    return spots


def paragraph_text_at(path: Path, index: int) -> str | None:
    pars = paragraphs(Document(str(path)))
    return para_text(pars[index]) if 0 <= index < len(pars) else None


def overlaps(a: dict, b: dict) -> bool:
    return a["p"] == b["p"] and a["s"] < b["e"] and b["s"] < a["e"]


# ---------- building and filling ----------

def docx_from_lines(lines: list[str]) -> bytes:
    """A plain Word document from text read off a PDF or a scan (the layout is not preserved)."""
    doc = Document()
    for line in lines:
        doc.add_paragraph(xml_safe(line))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def replace_span(par: Paragraph, start: int, end: int, new: str) -> bool:
    """Replace text[start:end] of a paragraph, keeping the formatting of the run where the text starts."""
    new = xml_safe(new)
    runs = list(par.runs)
    bounds, pos = [], 0
    for r in runs:
        n = len(r.text)
        bounds.append((pos, pos + n))
        pos += n
    first = next((i for i, (rs, re_) in enumerate(bounds) if rs <= start < re_), None)
    last = next((i for i, (rs, re_) in enumerate(bounds) if rs < end <= re_), None)
    if first is None or last is None or last < first:
        return False
    head = runs[first].text[: start - bounds[first][0]]
    tail = runs[last].text[end - bounds[last][0]:]
    if first == last:
        runs[first].text = head + new + tail
    else:
        runs[first].text = head + new
        for i in range(first + 1, last):
            runs[i].text = ""
        runs[last].text = tail
    return True


def fill(path: Path, edits: list[tuple[int, int, int, str]]) -> bytes:
    """Copy the template and apply (paragraph, start, end, new_text) edits."""
    doc = Document(str(path))
    pars = paragraphs(doc)
    by_par: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for p, s, e, value in edits:
        if 0 <= p < len(pars):
            by_par[p].append((s, e, value))
    for p, spans in by_par.items():
        for s, e, value in sorted(spans, reverse=True):  # right to left keeps earlier offsets valid
            replace_span(pars[p], s, e, value)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
