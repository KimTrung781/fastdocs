import io
import json
import logging
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from docx import Document
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import autofill, docx_tools, extract, jobs, models, schemas
from .db import FILES_DIR, get_db
from .documents import MAX_UPLOAD_BYTES, too_large, unsupported
from .i18n import tr
from .textutil import file_stem

router = APIRouter(prefix="/api")
log = logging.getLogger("fastdocs.templates")

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEMPLATES_DIR = FILES_DIR / "templates"


def _path(t: models.Template) -> Path:
    """The template's Word file."""
    path = FILES_DIR / t.file_path
    if not path.is_file():
        raise HTTPException(404, tr("This template's Word file is missing. Delete the template and create it again."))
    return path


def _template(db: Session, template_id: int) -> models.Template:
    t = db.get(models.Template, template_id)
    if t is None:
        raise HTTPException(404, tr("Template not found"))
    return t


def _field(db: Session, field_id: int) -> models.TemplateField:
    f = db.get(models.TemplateField, field_id)
    if f is None:
        raise HTTPException(404, tr("Field not found"))
    return f


def _out(t: models.Template) -> schemas.TemplateOut:
    return schemas.TemplateOut(
        id=t.id, name=t.name, description=t.description, source_name=t.source_name, source_kind=t.source_kind,
        field_count=len(t.fields), created_at=t.created_at, updated_at=t.updated_at,
    )


def _detail(t: models.Template) -> schemas.TemplateDetail:
    details = autofill.details_of(t)
    fields = [
        schemas.TemplateFieldOut(
            id=f.id, name=f.name, sample_value=f.sample_value, spots=json.loads(f.spots or "[]"), position=f.position,
            detail=tr(details[f.id].label) if f.id in details else "",
        )
        for f in t.fields
    ]
    return schemas.TemplateDetail(**_out(t).model_dump(), fields=fields)


def _name_taken(t: models.Template, name: str, except_id: int | None = None) -> models.TemplateField | None:
    key = docx_tools.nfc(name).strip().casefold()
    return next((f for f in t.fields if f.id != except_id and f.name.casefold() == key), None)


# ---------- templates ----------

@router.get("/templates", response_model=list[schemas.TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    ts = db.scalars(select(models.Template).order_by(models.Template.updated_at.desc())).all()
    return [_out(t) for t in ts]


def _docx_from_scan(data: bytes, ext: str) -> bytes:
    """Runs on the scan thread: read a PDF/photo, return a plain Word document of its text."""
    fd, tmp = tempfile.mkstemp(suffix=ext)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        lines = extract.extract_document(Path(tmp)).lines
    finally:
        Path(tmp).unlink(missing_ok=True)
    if not lines:
        raise HTTPException(422, tr("Nothing could be read from this document."))
    return docx_tools.docx_from_lines(lines)


@router.post("/templates", response_model=schemas.TemplateDetail, status_code=201)
def create_template(
    name: str = Form(...),
    description: str = Form(""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    name = docx_tools.nfc(name).strip()
    if not name:
        raise HTTPException(400, tr("Give the template a name to continue."))
    original = os.path.basename((file.filename or "").replace("\\", "/")) or "template"
    ext = Path(original).suffix.lower()
    if ext not in extract.ALLOWED_EXT:
        raise HTTPException(400, unsupported(original))
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, too_large())

    kind = "docx" if ext == ".docx" else "pdf" if ext == ".pdf" else "image"
    if kind == "docx":
        try:
            Document(io.BytesIO(data))
        except Exception:  # noqa: BLE001
            raise HTTPException(400, tr("That does not look like a valid Word (.docx) file.")) from None
        docx_bytes = data
    else:
        try:
            docx_bytes = jobs.run_scan(_docx_from_scan, data, ext)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, jobs.friendly_error(e)) from e

    t = models.Template(name=name[:200], description=description.strip(), source_name=original[:300], source_kind=kind)
    db.add(t)
    db.flush()  # we need the id for the file name
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    t.file_path = f"templates/{t.id}.docx"
    stored = FILES_DIR / t.file_path
    try:
        stored.write_bytes(docx_bytes)
        for i, s in enumerate(docx_tools.suggest_fields(stored)):
            t.fields.append(
                models.TemplateField(name=s["name"], sample_value=s["sample_value"], spots=json.dumps(s["spots"]), position=i)
            )
        db.commit()
    except Exception:
        stored.unlink(missing_ok=True)  # nothing would point to it
        raise
    return _detail(t)


@router.get("/templates/{template_id}", response_model=schemas.TemplateDetail)
def get_template(template_id: int, db: Session = Depends(get_db)):
    return _detail(_template(db, template_id))


@router.patch("/templates/{template_id}", response_model=schemas.TemplateDetail)
def update_template(template_id: int, body: schemas.TemplatePatch, db: Session = Depends(get_db)):
    t = _template(db, template_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(t, key, docx_tools.nfc(value).strip())
    db.commit()
    return _detail(t)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: int, db: Session = Depends(get_db)):
    t = _template(db, template_id)
    file = FILES_DIR / t.file_path
    db.delete(t)
    db.commit()
    try:
        file.unlink(missing_ok=True)
    except OSError:  # held open by a virus scanner, say: a left-over file must not stop the deletion
        log.warning("Could not delete %s", file, exc_info=True)
    return Response(status_code=204)


@router.get("/templates/{template_id}/preview", response_model=list[schemas.PreviewParagraph])
def template_preview(template_id: int, db: Session = Depends(get_db)):
    return docx_tools.preview(_path(_template(db, template_id)))


# ---------- fields ----------

@router.post("/templates/{template_id}/fields", response_model=schemas.TemplateDetail, status_code=201)
def add_field(template_id: int, body: schemas.FieldIn, db: Session = Depends(get_db)):
    t = _template(db, template_id)
    name = docx_tools.nfc(body.name).strip()
    if not name:
        raise HTTPException(400, tr("Give the field a name."))
    text = docx_tools.paragraph_text_at(_path(t), body.p)
    if text is None:
        raise HTTPException(400, tr("That paragraph does not exist."))
    start, end = body.start, min(body.end, len(text))
    selected = text[start:end]
    start, end = start + len(selected) - len(selected.lstrip()), end - (len(selected) - len(selected.rstrip()))
    if end <= start:
        raise HTTPException(400, tr("Select some text first."))
    needle = text[start:end]

    chosen = {"p": body.p, "s": start, "e": end}
    spots = docx_tools.find_all(_path(t), needle, chosen) if body.scope == "all" else [chosen]
    existing = [(f, sp) for f in t.fields for sp in json.loads(f.spots)]
    if any(docx_tools.overlaps(chosen, sp) for _, sp in existing):
        raise HTTPException(409, tr("That text is already part of a field."))
    spots = [sp for sp in spots if not any(docx_tools.overlaps(sp, other) for _, other in existing)]

    field = _name_taken(t, name)
    if field:  # same name: this is one more place for the same field
        field.spots = json.dumps(json.loads(field.spots) + spots)
    else:
        t.fields.append(
            models.TemplateField(name=name, sample_value=needle, spots=json.dumps(spots), position=len(t.fields))
        )
    db.commit()
    return _detail(t)


@router.patch("/template-fields/{field_id}", response_model=schemas.TemplateDetail)
def rename_field(field_id: int, body: schemas.FieldPatch, db: Session = Depends(get_db)):
    f = _field(db, field_id)
    name = docx_tools.nfc(body.name).strip()
    if not name:
        raise HTTPException(400, tr("Give the field a name."))
    if _name_taken(f.template, name, except_id=f.id):
        raise HTTPException(409, tr('Another field is already called "{name}".', name=name))
    f.name = name
    db.commit()
    return _detail(f.template)


@router.delete("/template-fields/{field_id}", response_model=schemas.TemplateDetail)
def delete_field(field_id: int, db: Session = Depends(get_db)):
    f = _field(db, field_id)
    t = f.template
    db.delete(f)
    db.flush()
    db.refresh(t)
    for i, remaining in enumerate(t.fields):
        remaining.position = i
    db.commit()
    return _detail(t)


# ---------- fill in and generate ----------

@router.get("/project-details", response_model=list[str])
def project_details():
    """The names that a field can have to be filled with one of a project's details."""
    return [tr(d.label) for d in autofill.DETAILS]


@router.get("/templates/{template_id}/fill", response_model=list[schemas.FilledField])
def fill_from_project(template_id: int, project_id: int, db: Session = Depends(get_db)):
    t = _template(db, template_id)
    p = db.get(models.Project, project_id)
    if p is None:
        raise HTTPException(404, tr("Project not found"))
    return autofill.fill(t, p, db.get(models.Quote, p.quote_id) if p.quote_id else None)


def _safe_filename(name: str, fallback: str) -> str:
    name = name.strip()
    return file_stem(name[:-5] if name.lower().endswith(".docx") else name, fallback) + ".docx"


@router.post("/templates/{template_id}/generate")
def generate(template_id: int, body: schemas.GenerateIn, db: Session = Depends(get_db)):
    t = _template(db, template_id)
    edits = []
    for f in t.fields:
        value = body.values.get(str(f.id), "")  # a field left out is blanked, never silently kept
        edits += [(sp["p"], sp["s"], sp["e"], value) for sp in json.loads(f.spots)]
    content = docx_tools.fill(_path(t), edits)
    filename = _safe_filename(body.filename or t.name, "document")
    return Response(
        content=content,
        media_type=DOCX_MIME,
        headers={"Content-Disposition": f"attachment; filename=\"document.docx\"; filename*=UTF-8''{quote(filename)}"},
    )
