"""Reading the text of a Word document the way a person sees it.

python-docx on its own only looks at the plainest parts. Real contracts also keep text inside links (Word turns
every e-mail address into one), content controls ("click to enter a date"), tracked insertions and tables inside
tables, and their tables often have merged cells. Everything in this app that reads a .docx goes through here, so
that scans, previews and filled-in documents always agree.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

_P, _R, _TBL, _TR, _TC = (qn(f"w:{name}") for name in ("p", "r", "tbl", "tr", "tc"))
# Wrappers whose content is shown as ordinary text. Deleted text (w:del) is left out on purpose.
_WRAPPERS = {
    qn(f"w:{name}")
    for name in ("sdt", "sdtContent", "customXml", "smartTag", "ins", "moveTo", "hyperlink", "fldSimple", "dir", "bdo")
}


def _inside(element, *wanted: str) -> Iterator:
    """The wanted elements directly in `element`, looking through wrappers."""
    for child in element:
        if child.tag in wanted:
            yield child
        elif child.tag in _WRAPPERS:
            yield from _inside(child, *wanted)


# ---------- paragraphs ----------

def runs(par: Paragraph) -> list[Run]:
    return [Run(r, par) for r in _inside(par._p, _R)]


def text_of(par: Paragraph) -> str:
    return "".join(run.text for run in runs(par))


def paragraphs_in(element, doc) -> list[Paragraph]:
    """The paragraphs directly in the document body or in a cell (not those of tables inside it)."""
    return [Paragraph(p, doc) for p in _inside(element, _P)]


# ---------- tables ----------

class Cell(NamedTuple):
    tc: object  # the cell that holds the text
    own: bool  # False: this place belongs to a merged cell that started in a row above (tc is that one)


def rows(table) -> Iterator[list[Cell]]:
    """The cells of each row, left to right, each one once however many columns it spans."""
    above: dict[int, object] = {}  # column -> the cell a vertical merge started in
    for tr in _inside(table, _TR):
        skipped = tr.xpath("./w:trPr/w:gridBefore/@w:val")
        column, cells = int(skipped[0]) if skipped else 0, []
        for tc in _inside(tr, _TC):
            if tc.vMerge == "continue" and column in above:
                cells.append(Cell(above[column], False))
            else:
                cells.append(Cell(tc, True))
                if tc.vMerge == "restart":
                    above[column] = tc
                else:
                    above.pop(column, None)
            column += tc.grid_span
        yield cells


def cell_text(cell: Cell, doc) -> str:
    return " ".join(" ".join(text_of(p) for p in paragraphs_in(cell.tc, doc)).split())


# ---------- the whole document ----------

def blocks(element) -> Iterator[tuple[str, object]]:
    """("p", paragraph element) and ("table", table element) in reading order."""
    for child in _inside(element, _P, _TBL):
        yield ("p" if child.tag == _P else "table"), child


def walk(doc) -> Iterator[tuple[Paragraph, bool]]:
    """Every paragraph exactly once, in reading order, and whether it is in a table."""

    def visit(element, in_table: bool):
        for kind, child in blocks(element):
            if kind == "p":
                yield Paragraph(child, doc), in_table
                continue
            for row in rows(child):
                for cell in row:
                    if cell.own:
                        yield from visit(cell.tc, True)

    return visit(doc.element.body, False)


def tables(doc) -> Iterator:
    """Every table, also the ones inside other tables."""

    def visit(element):
        for kind, child in blocks(element):
            if kind == "table":
                yield child
                for row in rows(child):
                    for cell in row:
                        if cell.own:
                            yield from visit(cell.tc)

    return visit(doc.element.body)


# ---------- changing text ----------

def _unwrap(holder) -> None:
    parent, at = holder.getparent(), holder.getparent().index(holder)
    for child in list(holder):
        parent.insert(at, child)
        at += 1
    parent.remove(holder)


def _freeze_fields(par: Paragraph, touched: list[Run]) -> None:
    """Word works out some texts by itself (a date that is always today's, say) and would put its own text back.

    Such a field is a row of marks around the text shown: begin, the instruction, separate, the text, end. Without
    those marks the text that was filled in stays.
    """
    touched_runs = [run._r for run in touched]
    open_fields: list[dict] = []
    for run in _inside(par._p, _R):
        for child in list(run):
            if child.tag == qn("w:fldChar"):
                kind = child.get(qn("w:fldCharType"))
                if kind == "begin":
                    open_fields.append({"marks": [child], "touched": False})
                elif open_fields:
                    open_fields[-1]["marks"].append(child)
                    if kind == "end":
                        field = open_fields.pop()
                        for mark in field["marks"] if field["touched"] else []:
                            mark.getparent().remove(mark)
            elif child.tag == qn("w:instrText"):
                if open_fields:
                    open_fields[-1]["marks"].append(child)
            elif run in touched_runs:
                for field in open_fields:
                    field["touched"] = True


def set_free(par: Paragraph, touched: list[Run]) -> None:
    """Make filled-in text ordinary text: no link to the old address, no automatic text that would replace it."""
    _freeze_fields(par, touched)
    holders = {id(h): h for run in touched for h in run._r.iterancestors() if h.tag in _WRAPPERS}
    for holder in holders.values():
        if holder.tag in (qn("w:hyperlink"), qn("w:fldSimple")):
            _unwrap(holder)
        elif holder.tag == qn("w:sdt"):
            for name in ("showingPlcHdr", "dataBinding"):  # "this is only a hint" / "copy the text from elsewhere"
                for mark in holder.findall(f"{qn('w:sdtPr')}/{qn(f'w:{name}')}"):
                    mark.getparent().remove(mark)
