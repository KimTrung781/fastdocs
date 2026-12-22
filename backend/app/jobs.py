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


def friendly_error(e: Exception) -> str:
    if type(e).__name__ == "OCRDependencyError":
        return "The OCR packages are not installed, so scans and photos cannot be read yet. See the README, step 0."
    if isinstance(e, ModuleNotFoundError):
        return f"A required package is missing: {e.name}. Run: pip install -r requirements.txt"
    return f"{type(e).__name__}: {e}"[:500]


def requeue_unfinished() -> None:
    """After a restart, pick up documents that were waiting or mid-scan."""
    with SessionLocal() as db:
        ids = db.scalars(
            select(models.Document.id).where(models.Document.status.in_(("queued", "processing")))
        ).all()
        for doc_id in ids:
            db.get(models.Document, doc_id).status = "queued"
        db.commit()
    for doc_id in ids:
        enqueue(doc_id)


def process_document(doc_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(models.Document, doc_id)
        if doc is None:  # removed while it was waiting
            return
        doc.status, doc.error = "processing", ""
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
        doc.engine, doc.page_count, doc.status = result.engine, result.pages, "done"
        db.commit()
