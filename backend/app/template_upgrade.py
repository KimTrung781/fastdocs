"""Bring fields of templates made by version 0.1 up to date.

That version counted paragraphs and letters differently: a cell merged over three rows was counted three times (and
filled in three times, which spoiled the text), and text inside links and content controls was not counted at all.
Positions saved by it are translated once, at the first start of a newer version.
"""
import json
import logging

from docx import Document
from docx.text.paragraph import Paragraph
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from . import docx_tools, models, word
from .db import FILES_DIR, engine

log = logging.getLogger("fastdocs.templates")
CURRENT = 2


def _as_counted_before(parent):
    """The paragraphs in version 0.1's order, repeats included."""
    for item in parent.iter_inner_content():
        if isinstance(item, Paragraph):
            yield item
            continue
        for row in item.rows:
            seen = []
            for cell in row.cells:
                if not any(cell._tc is other for other in seen):
                    seen.append(cell._tc)
                    yield from _as_counted_before(cell)


def _translate(old: Paragraph, spot: dict, index: int) -> dict | None:
    """The same text's position in today's count; None when it cannot be found."""
    now, pos = {}, 0
    for run in word.runs(old):
        now[run._r] = pos
        pos += len(run.text)
    start = end = None
    pos = 0
    for run in old.runs:  # only these were counted
        length = len(run.text)
        if start is None and pos <= spot["s"] < pos + length:
            start = now[run._r] + spot["s"] - pos
        if pos < spot["e"] <= pos + length:
            end = now[run._r] + spot["e"] - pos
        pos += length
    return {"p": index, "s": start, "e": end} if start is not None and end is not None and start < end else None


def upgrade_template(t: models.Template) -> None:
    doc = Document(str(FILES_DIR / t.file_path))
    before = list(_as_counted_before(doc))
    index_of = {p._p: i for i, p in enumerate(docx_tools.paragraphs(doc))}
    taken: list[dict] = []
    for field in list(t.fields):
        spots = []
        for spot in json.loads(field.spots or "[]"):
            old = before[spot["p"]] if 0 <= spot["p"] < len(before) else None
            new = _translate(old, spot, index_of[old._p]) if old is not None and old._p in index_of else None
            if new and not any(docx_tools.overlaps(new, other) for other in taken):
                spots.append(new)
                taken.append(new)
        if spots:
            field.spots = json.dumps(spots)
        else:  # it only repeated a field that is already there
            t.fields.remove(field)
    for position, field in enumerate(t.fields):
        field.position = position


def upgrade_templates() -> None:
    with sessionmaker(bind=engine, autoflush=False)() as db:
        for t in db.scalars(select(models.Template).where(models.Template.counted_as < CURRENT)).all():
            try:
                upgrade_template(t)
            except Exception:  # noqa: BLE001 - one unreadable file must not keep the app from starting
                log.warning("The fields of template %s could not be brought up to date", t.id, exc_info=True)
                db.rollback()
                t = db.get(models.Template, t.id)
            t.counted_as = CURRENT
            t.updated_at = models.Template.updated_at  # this is not a change the person made
            db.commit()
