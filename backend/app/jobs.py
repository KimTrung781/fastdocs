"""Background scanning of uploaded documents (one at a time: the OCR models are heavy)."""
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from . import extract, models
from .db import FILES_DIR, SessionLocal
from .i18n import tr

log = logging.getLogger("fastdocs.jobs")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scan")


def enqueue(doc_id: int) -> None:
    _executor.submit(process_document, doc_id)


def run_scan(fn, *args):
    """Run OCR-heavy work on the scan thread (the models are not safe to share) and wait for it."""
    return _executor.submit(fn, *args).result()


DAMAGED = "This file could not be opened. It may be damaged, or not really a PDF, Word or picture file."
# the errors the file readers raise for a file they cannot make sense of
UNREADABLE = {"PdfiumError", "UnidentifiedImageError", "PackageNotFoundError", "BadZipFile", "XMLSyntaxError"}


def friendly_error(e: Exception) -> str:
    name = type(e).__name__
    if name == "PdfiumError" and "password" in str(e).lower():
        return tr("This PDF is locked with a password. Save a copy without the password and upload that one.")
    if name in UNREADABLE:
        return tr(DAMAGED)
    if "truncated" in str(e) or "broken data stream" in str(e):
        return tr("Part of this picture is missing: copying it was probably interrupted. Copy it to this computer again, then use Replace file.")
    if name == "DecompressionBombError":
        return tr("This picture is too large to read. Save a smaller copy and upload that one.")
    if name == "MemoryError":
        return tr("There was not enough memory to read this document. Close other programs, then press Scan again.")
    if name == "FileNotFoundError":
        return tr("The stored file is missing. Choose the file again with Replace file.")
    if name == "OCRDependencyError":
        return "The OCR packages are not installed, so scans and photos cannot be read yet. See the README, step 0."
    if isinstance(e, ModuleNotFoundError):
        return f"A required package is missing: {e.name}. Run: pip install -r requirements.txt"
    return tr("Reading this document did not work ({error}). Press Scan again, or add it once more as a PDF or a photo.", error=f"{name}: {e}"[:300])


# kept in "error" while a document is read for the second time, after the app went away during the first
SECOND_TRY = "second try"
INTERRUPTED = "Reading this document was interrupted twice (the app closed or stopped). Press Scan again to retry."


def requeue_unfinished() -> None:
    """After a restart, pick up documents that were waiting or mid-scan.

    A document that was being read when the app went away is tried once more. If it happens again it is
    marked as failed: a file that crashes the OCR engine would otherwise close the app at every start.
    """
    with SessionLocal() as db:
        docs = db.scalars(
            select(models.Document).where(models.Document.status.in_(("queued", "processing")))
        ).all()
        ids = []
        for doc in docs:
            if doc.status == "processing" and doc.error == SECOND_TRY:
                doc.status, doc.error = "failed", tr(INTERRUPTED)
                continue
            if doc.status == "processing":
                doc.error = SECOND_TRY
            doc.status = "queued"
            ids.append(doc.id)
        db.commit()
    for doc_id in ids:
        enqueue(doc_id)


def _still_there(db: Session, doc_id: int, file_path: str) -> models.Document | None:
    """The document, unless it was removed or replaced.

    The number alone does not tell: once the newest document is deleted, SQLite gives its number to the next one.
    The name of the stored file is never used twice.
    """
    doc = db.get(models.Document, doc_id)
    return doc if doc is not None and doc.file_path == file_path else None


def _forget_file(file_path: str) -> None:
    """The stored file of a document that was removed while it was being read (Windows could not delete it then)."""
    try:
        (FILES_DIR / file_path).unlink(missing_ok=True)
    except OSError:
        log.warning("Could not delete %s", file_path, exc_info=True)


def process_document(doc_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(models.Document, doc_id)
        if doc is None:  # removed while it was waiting
            return
        file_path = doc.file_path
        doc.status = "processing"
        doc.error = SECOND_TRY if doc.error == SECOND_TRY else ""
        try:
            db.commit()
        except StaleDataError:  # removed at this very moment
            return

    def still_needed() -> bool:
        with SessionLocal() as db:
            return _still_there(db, doc_id, file_path) is not None

    try:
        result = extract.extract_document(FILES_DIR / file_path, still_needed)
        _save_result(doc_id, file_path, result)
    except (extract.NoLongerNeeded, StaleDataError):
        pass
    except Exception as e:  # noqa: BLE001 - report any failure on the document itself
        with SessionLocal() as db:
            if doc := _still_there(db, doc_id, file_path):
                log.exception("Scanning document %s failed", doc_id)
                doc.status, doc.error = "failed", friendly_error(e)
                db.commit()
    if not still_needed():
        _forget_file(file_path)


def _save_result(doc_id: int, file_path: str, result: extract.Extracted) -> None:
    with SessionLocal() as db:
        doc = _still_there(db, doc_id, file_path)
        if doc is None:
            return
        # Re-scan replaces earlier automatic results but never touches edited or hand-added parameters.
        db.execute(
            delete(models.Param).where(
                models.Param.document_id == doc.id,
                models.Param.origin == "scan",
                models.Param.edited.is_(False),
            )
        )
        kept = set()  # fields the user already has, under their current or their original scanned form
        for p in db.scalars(select(models.Param).where(models.Param.document_id == doc.id)):
            kept.add((p.key.casefold(), p.value))
            if p.scan_value:
                kept.add((p.scan_key.casefold(), p.scan_value))
        for p in result.params:
            if (p["key"].casefold(), p["value"]) in kept:
                continue
            db.add(
                models.Param(
                    project_id=doc.project_id,
                    document_id=doc.id,
                    key=p["key"],
                    value=p["value"],
                    confidence=p["confidence"],
                    page=p["page"],
                    origin="scan",
                    scan_key=p["key"],
                    scan_value=p["value"],
                )
            )
        doc.ocr_text = "\n".join(result.lines)
        doc.engine, doc.page_count, doc.status, doc.error = result.engine, result.pages, "done", ""
        db.commit()
