"""Background scanning of uploaded documents (one at a time: the OCR models are heavy)."""
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import delete, select

from . import extract, models
from .db import FILES_DIR, SessionLocal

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
        return "This PDF is locked with a password. Save a copy without the password and upload that one."
    if name in UNREADABLE:
        return DAMAGED
    if name == "DecompressionBombError":
        return "This picture is too large to read. Save a smaller copy and upload that one."
    if name == "MemoryError":
        return "There was not enough memory to read this document. Close other programs, then press Scan again."
    if type(e).__name__ == "OCRDependencyError":
        return "The OCR packages are not installed, so scans and photos cannot be read yet. See the README, step 0."
    if isinstance(e, ModuleNotFoundError):
        return f"A required package is missing: {e.name}. Run: pip install -r requirements.txt"
    return f"{type(e).__name__}: {e}"[:500]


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
                doc.status, doc.error = "failed", INTERRUPTED
                continue
            if doc.status == "processing":
                doc.error = SECOND_TRY
            doc.status = "queued"
            ids.append(doc.id)
        db.commit()
    for doc_id in ids:
        enqueue(doc_id)


def process_document(doc_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(models.Document, doc_id)
        if doc is None:  # removed while it was waiting
            return
        doc.status = "processing"
        doc.error = SECOND_TRY if doc.error == SECOND_TRY else ""
        db.commit()

        try:
            result = extract.extract_document(FILES_DIR / doc.file_path)
        except Exception as e:  # noqa: BLE001 - report any failure on the document itself
            log.exception("Scanning document %s failed", doc_id)
            doc = db.get(models.Document, doc_id)
            if doc is None:
                return
            doc.status = "failed"
            doc.error = friendly_error(e)
            db.commit()
            return

        doc = db.get(models.Document, doc_id)
        if doc is None:  # removed during the scan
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
