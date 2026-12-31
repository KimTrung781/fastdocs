import errno
import logging
import mimetypes
import os
import threading
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import jobs, models, schemas
from .db import FILES_DIR, get_db
from .extract import ALLOWED_EXT
from .i18n import tr
from .textutil import nfc

router = APIRouter(prefix="/api")
log = logging.getLogger("fastdocs.documents")

DOC_SLOTS = 10
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_NAME = 150  # characters of an uploaded file's name that are kept
DISK_FULL = "This computer's disk is full. Free some space and try again."
_filling_a_place = threading.Lock()  # two files sent to the same place at once must not both end up in it


def _project(db: Session, project_id: int) -> models.Project:
    p = db.get(models.Project, project_id)
    if p is None:
        raise HTTPException(404, tr("Project not found"))
    return p


def _document(db: Session, doc_id: int) -> models.Document:
    d = db.get(models.Document, doc_id)
    if d is None:
        raise HTTPException(404, tr("Document not found"))
    return d


def remove_document(db: Session, doc: models.Document) -> None:
    db.execute(delete(models.Param).where(models.Param.document_id == doc.id))
    if doc.file_path:
        try:
            (FILES_DIR / doc.file_path).unlink(missing_ok=True)
        except OSError:  # held open by a virus scanner, say: a left-over file must not stop the deletion
            log.warning("Could not delete %s", doc.file_path, exc_info=True)
    db.delete(doc)


def too_large() -> str:
    return tr("This file is larger than {size} MB, the most that can be added. Save a smaller copy and add that one.", size=MAX_UPLOAD_BYTES // (1024 * 1024))


def unsupported(name: str) -> str:
    """Why this kind of file is refused, and what to do instead."""
    ext = Path(name).suffix.lower()
    if ext in (".doc", ".rtf", ".odt"):
        return tr("{ext} files can't be read. Open the file in Word, choose Save As, pick Word document (.docx), and use that one.", ext=ext)
    why = tr("{ext} files can't be read.", ext=ext) if ext else tr("This file's name has no ending such as .pdf, so its kind is unknown.")
    return f"{why} {tr('Use a PDF, a Word file (.docx) or a picture (JPG, PNG, HEIC, TIFF, WebP, BMP).')}"


def short_name(name: str) -> str:
    """Cut a very long file name but keep its ending: without ".pdf" no program knows how to open it."""
    if len(name) <= MAX_NAME:
        return name
    suffix = Path(name).suffix[:12]
    return name[: MAX_NAME - len(suffix)].rstrip() + suffix


def _touch(db: Session, project_id: int) -> None:
    """Bump the project's 'last changed' time."""
    p = db.get(models.Project, project_id)
    if p:
        p.updated_at = models.utcnow()


# ---------- documents ----------

@router.post("/projects/{project_id}/documents", response_model=schemas.DocumentOut, status_code=201)
def upload_document(
    project_id: int,
    slot: int = Form(...),
    doc_type: str = Form(""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    _project(db, project_id)
    if not 1 <= slot <= DOC_SLOTS:
        raise HTTPException(400, tr("A project has places for {max} documents.", max=DOC_SLOTS))
    original = short_name(nfc(os.path.basename((file.filename or "").replace("\\", "/")) or "document"))
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, unsupported(original))

    folder = FILES_DIR / str(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"slot{slot}-{uuid4().hex[:8]}{ext}"
    size = 0
    try:
        with open(folder / stored, "wb") as out:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, too_large())
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, tr("This file is empty (0 KB). If it is kept in Google Drive or OneDrive, open it once so that it is downloaded, then add it again."))
    except Exception as e:
        (folder / stored).unlink(missing_ok=True)  # not half a file
        if isinstance(e, OSError) and e.errno == errno.ENOSPC:
            raise HTTPException(507, tr(DISK_FULL)) from e
        raise

    with _filling_a_place:
        existing = db.scalars(
            select(models.Document).where(models.Document.project_id == project_id, models.Document.slot == slot)
        ).all()
        for old in existing:  # replacing: the old file and its parameters go
            remove_document(db, old)
        doc = models.Document(
            project_id=project_id,
            slot=slot,
            title=original,
            doc_type=nfc(doc_type).strip()[:80],
            file_name=original,
            file_path=f"{project_id}/{stored}",
            status="queued",
        )
        db.add(doc)
        _touch(db, project_id)
        db.commit()
    jobs.enqueue(doc.id)
    return schemas.DocumentOut.model_validate(doc)


@router.patch("/documents/{doc_id}", response_model=schemas.DocumentOut)
def update_document(doc_id: int, body: schemas.DocumentPatch, db: Session = Depends(get_db)):
    doc = _document(db, doc_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(doc, key, nfc(value).strip())
    _touch(db, doc.project_id)
    db.commit()
    return schemas.DocumentOut.model_validate(doc)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = _document(db, doc_id)
    project_id = doc.project_id
    remove_document(db, doc)
    _touch(db, project_id)
    db.commit()
    return Response(status_code=204)


@router.post("/documents/{doc_id}/rescan", response_model=schemas.DocumentOut)
def rescan_document(doc_id: int, db: Session = Depends(get_db)):
    doc = _document(db, doc_id)
    if doc.status in ("queued", "processing"):
        return schemas.DocumentOut.model_validate(doc)
    doc.status, doc.error = "queued", ""
    db.commit()
    jobs.enqueue(doc.id)
    return schemas.DocumentOut.model_validate(doc)


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: int, db: Session = Depends(get_db)):
    doc = _document(db, doc_id)
    path = FILES_DIR / doc.file_path
    if not doc.file_path or not path.exists():
        raise HTTPException(404, tr("The stored file is missing"))
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(doc.file_name)[0] or "application/octet-stream",
        filename=doc.file_name,
        content_disposition_type="inline",
    )


@router.get("/documents/{doc_id}/text")
def document_text(doc_id: int, db: Session = Depends(get_db)):
    return {"text": _document(db, doc_id).ocr_text}


# ---------- parameters ----------

@router.get("/projects/{project_id}/params", response_model=list[schemas.ParamOut])
def list_params(project_id: int, db: Session = Depends(get_db)):
    _project(db, project_id)
    return db.scalars(
        select(models.Param).where(models.Param.project_id == project_id).order_by(models.Param.id)
    ).all()


@router.post("/projects/{project_id}/params", response_model=schemas.ParamOut, status_code=201)
def create_param(project_id: int, body: schemas.ParamIn, db: Session = Depends(get_db)):
    _project(db, project_id)
    if body.document_id is not None:
        doc = _document(db, body.document_id)
        if doc.project_id != project_id:
            raise HTTPException(400, tr("That document belongs to another project"))
    p = models.Param(
        project_id=project_id,
        document_id=body.document_id,
        key=body.key,
        value=body.value,
        origin="manual",
        edited=True,
    )
    db.add(p)
    _touch(db, project_id)
    db.commit()
    return p


@router.patch("/params/{param_id}", response_model=schemas.ParamOut)
def update_param(param_id: int, body: schemas.ParamPatch, db: Session = Depends(get_db)):
    p = db.get(models.Param, param_id)
    if p is None:
        raise HTTPException(404, tr("Parameter not found"))
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    for k, v in changes.items():
        setattr(p, k, v)
    if changes:
        p.edited = True
        _touch(db, p.project_id)
    db.commit()
    return p


@router.delete("/params/{param_id}", status_code=204)
def delete_param(param_id: int, db: Session = Depends(get_db)):
    p = db.get(models.Param, param_id)
    if p is None:
        raise HTTPException(404, tr("Parameter not found"))
    _touch(db, p.project_id)
    db.delete(p)
    db.commit()
    return Response(status_code=204)
