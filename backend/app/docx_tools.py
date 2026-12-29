"""Word-document helpers for templates: find fields, preview, and fill them in.

A template is an ordinary .docx that is never modified. Fields remember WHERE their text lives as
(paragraph index, start, end) "spots"; filling a template copies the document and replaces those spans.
Which paragraphs there are and what their text is comes from word.py, so previews, offsets and
replacements always agree. (Text boxes, headers and footers are not included.)
"""
from __future__ import annotations

import io
import unicodedata
from collections import defaultdict
from pathlib import Path

from docx import Document
from docx.text.paragraph import Paragraph

from . import word
from .extract import HAS_LETTER, label_values, split_label_value
from .textutil import nfc, xml_safe
from .word import text_of as para_text


def paragraphs(doc) -> list[Paragraph]:
    return [p for p, _ in word.walk(doc)]


# ---------- previews and suggestions ----------

def preview(path: Path) -> list[dict]:
    doc = Document(str(path))
    return [{"index": i, "text": para_text(p), "in_table": t} for i, (p, t) in enumerate(word.walk(doc))]


def suggest_fields(path: Path) -> list[dict]:
    """Fields we can find on our own: 'Label: value' lines and two-column 'Label | value' table rows."""
    doc = Document(str(path))
    items = paragraphs(doc)
    index_of = {p._p: i for i, p in enumerate(items)}
    found: list[tuple[int, int, int, str]] = []  # (paragraph, start, end, name)
    used: set[int] = set()

    for table in word.tables(doc):
        for cells in word.rows(table):
            if len(cells) != 2 or not cells[1].own:  # a merged value cell belongs to the row it started in
                continue
            name = nfc(word.cell_text(cells[0], doc)).rstrip(":：").strip()
            value_pars = [p for p in word.paragraphs_in(cells[1].tc, doc) if para_text(p).strip()]
            if not name or len(name) > 60 or not HAS_LETTER.search(name) or split_label_value(name) or len(value_pars) != 1:
                continue
            idx = index_of[value_pars[0]._p]
            text = para_text(value_pars[0])
            found.append((idx, len(text) - len(text.lstrip()), len(text.rstrip()), name))
            used.add(idx)

    for i, par in enumerate(items):
        if i in used:
            continue
        found += [(i, start, end, label) for label, start, end in label_values(para_text(par))]

    found.sort()
    taken: set[str] = set()
    out = []
    for p, s, e, name in found:
        unique, n = name, 2
        while unique.casefold() in taken:
            unique, n = f"{name} ({n})", n + 1
        taken.add(unique.casefold())
        out.append({"name": unique[:120], "sample_value": para_text(items[p])[s:e], "spots": [{"p": p, "s": s, "e": e}]})
    return out


def _belong_together(a: str, b: str) -> bool:
    """Two neighbouring characters of one word, or of one run of the same sign (a dotted line to write on)."""
    def in_word(ch: str) -> bool:
        return ch.isalnum() or unicodedata.combining(ch) != 0

    return (in_word(a) and in_word(b)) or (a == b and not a.isspace())


def find_all(path: Path, needle: str, chosen: dict) -> list[dict]:
    """The chosen place, and every other place where the same text stands on its own.

    "An" is not found inside "Anh", and one dotted blank is not found inside a longer one: replacing those
    would spoil the words around them.
    """
    spots = [chosen]
    for i, p in enumerate(paragraphs(Document(str(path)))):
        text, pos = para_text(p), 0
        while (start := text.find(needle, pos)) != -1:
            end = start + len(needle)
            alone = not (start > 0 and _belong_together(text[start - 1], text[start])) and not (
                end < len(text) and _belong_together(text[end - 1], text[end])
            )
            spot = {"p": i, "s": start, "e": end}
            if alone and not overlaps(spot, chosen):
                spots.append(spot)
            pos = end if alone else start + 1
    return sorted(spots, key=lambda sp: (sp["p"], sp["s"]))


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
    runs = word.runs(par)
    bounds, pos = [], 0
    for r in runs:
        n = len(r.text)
        bounds.append((pos, pos + n))
        pos += n
    first = next((i for i, (rs, re_) in enumerate(bounds) if rs <= start < re_), None)
    last = next((i for i, (rs, re_) in enumerate(bounds) if rs < end <= re_), None)
    if first is None or last is None or last < first:
        return False
    if para_text(par)[start:end] == new:
        return True  # nothing to change, so links and the like can stay too
    word.set_free(par, runs[first : last + 1])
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
        done_from = None
        for s, e, value in sorted(spans, reverse=True):  # right to left keeps earlier offsets valid
            if done_from is None or e <= done_from:  # never the same text twice
                replace_span(pars[p], s, e, value)
                done_from = s
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
