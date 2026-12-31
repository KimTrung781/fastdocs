import errno
import shutil
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import backup, documents, i18n, jobs, lifeline, models, quotes, rescue, schemas, stats, templates
from .i18n import tr
from .security import LocalOnly
from .textutil import collate_key, found_in, nfc
from .db import FILES_DIR, get_db, prepare_database

backup.recover()  # first: an interrupted restore must be undone before the data is used
rescue.check_at_start()
prepare_database()


@asynccontextmanager
async def lifespan(_: FastAPI):
    lifeline.stop_with_the_app()
    rescue.keep_copies()
    jobs.requeue_unfinished()  # resume scans interrupted by a restart
    yield


app = FastAPI(title="WiWiPhotography", lifespan=lifespan)
app.add_middleware(LocalOnly)
app.include_router(documents.router)
app.include_router(templates.router)
app.include_router(stats.router)
app.include_router(quotes.router)
app.include_router(backup.router)


# what the app calls the boxes that have a limit
BOXES = {
    "name": "Name", "key": "Name", "value": "Value", "title": "Title", "doc_type": "Type", "description": "Description", "notes": "Important notes",
    "service_type": "Service type", "invoice_number": "Invoice number", "contract_value": "Contract value", "started_at": "Day started",
    "ended_at": "Day ended", "first_payment_at": "1st payment date", "second_payment_at": "2nd payment date",
    "first_payment_amount": "1st payment amount", "second_payment_amount": "2nd payment amount", "customer_name": "Customer name",
    "contact": "Contact", "customer_id": "Customer ID", "quote_number": "Quote number", "quote_date": "Quote date", "valid_date": "Valid date",
    "project_name": "Project", "shooting_time": "Estimated shooting time", "prepared_by": "Prepared by", "unit": "Unit", "qty": "Quantity",
    "unit_price": "Unit price", "items": "Items", "vat_rate": "VAT",
}


def _what_is_wrong(error: dict) -> str:
    """One finding of the checks in schemas.py, in words for a person."""
    if error["type"] == "value_error":
        return str(error["ctx"]["error"])  # these words are our own
    place = next((x for x in reversed(error["loc"]) if isinstance(x, str)), "")
    box, limits = tr(BOXES[place]) if place in BOXES else place, error.get("ctx", {})
    if error["type"] in ("string_too_long", "too_long"):
        return tr("{box}: this is too long, the most is {limit}.", box=box, limit=limits["max_length"])
    if error["type"] == "less_than_equal":
        return tr("{box}: the most is {limit}.", box=box, limit=f"{limits['le']:,}")
    if error["type"] == "greater_than_equal":
        return tr("{box}: this must be at least {limit}.", box=box, limit=limits["ge"])
    return tr("{box}: this can't be used.", box=box)


@app.exception_handler(RequestValidationError)
async def not_accepted(_: Request, exc: RequestValidationError):
    """What was wrong with what was typed. (Without repeating it: it can hold what no answer can, like half an emoji.)"""
    return JSONResponse({"detail": _what_is_wrong(exc.errors()[0])}, 422)


@app.exception_handler(Exception)
async def unexpected(_: Request, exc: Exception):
    """A message a person can do something with. The error itself still goes to the log file."""
    if getattr(exc, "errno", None) == errno.ENOSPC or "disk is full" in str(exc):
        return JSONResponse({"detail": tr(documents.DISK_FULL)}, 507)
    return JSONResponse({"detail": tr("Something went wrong in WiWiPhotography. Try again. If it keeps happening, close the app and open it again.")}, 500)


@app.get("/api/language", response_model=schemas.LanguageChoice)
def get_language():
    return {"language": i18n.language()}


@app.put("/api/language", response_model=schemas.LanguageChoice)
def choose_language(body: schemas.LanguageChoice):
    i18n.use(body.language)
    return body


STATUSES = ("started", "first_payment_done", "second_payment_done", "service_done", "ended")


def _out(p: models.Project) -> schemas.ProjectOut:
    # Validate inside the request so lazy relationships load while the session is open.
    return schemas.ProjectOut.model_validate(p)


def _settle_dates(status: str, started: date, ended: date | None) -> date | None:
    """The end date exists only while a project is ended (today if none was given)."""
    if status != "ended":
        return None
    ended = ended or date.today()
    if ended < started:
        raise HTTPException(400, tr("The end date can't be before the start date."))
    return ended


def _get_or_404(db: Session, project_id: int) -> models.Project:
    p = db.get(models.Project, project_id, options=[selectinload(models.Project.documents)])
    if p is None:
        raise HTTPException(404, tr("Project not found"))
    return p


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    projects = db.scalars(
        select(models.Project)
        .options(selectinload(models.Project.documents))
        .order_by(models.Project.updated_at.desc())
    ).all()
    counts = {s: sum(1 for p in projects if p.status == s) for s in STATUSES}
    return {
        "counts": counts,
        "total": len(projects),
        "recent": [_out(p) for p in projects[:6]],
        "last_backup_at": backup.last_backup_at(),
        "rescued": rescue.note(),
    }


@app.post("/api/rescued/seen", status_code=204)
def rescued_seen():
    rescue.forget_note()


def _by_service_then_start(p: models.Project):
    """A–Z by service type (projects without one last), then newest start day, then newest created."""
    return (
        not p.service_type,
        collate_key(p.service_type),
        -p.started_at.toordinal(),
        -p.id,
    )


@app.get("/api/projects", response_model=list[schemas.ProjectOut])
def list_projects(
    q: str = "",
    status: schemas.Status | None = None,
    sort: Literal["service", "started"] = "service",
    db: Session = Depends(get_db),
):
    stmt = (
        select(models.Project)
        .options(selectinload(models.Project.documents))
        # newest start day first; projects started the same day keep the order they were created in
        .order_by(models.Project.started_at.desc(), models.Project.id.desc())
    )
    if status:
        stmt = stmt.where(models.Project.status == status)
    projects = db.scalars(stmt).all()
    if q:
        # in Python, because SQLite's LIKE does not know Vietnamese letters
        projects = [p for p in projects if found_in(q, p.name, p.service_type, p.invoice_number, p.description)]
    if sort == "service":
        # sorted in Python for the same reason: SQLite can't order Vietnamese letters properly
        projects = sorted(projects, key=_by_service_then_start)
    return [_out(p) for p in projects]


@app.get("/api/service-types", response_model=list[str])
def service_types(db: Session = Depends(get_db)):
    """Every service type used so far, for the suggestions in the project form."""
    used = db.scalars(select(models.Project.service_type).where(models.Project.service_type != "").distinct()).all()
    used += db.scalars(select(models.Quote.service_type).where(models.Quote.service_type != "").distinct()).all()
    seen: dict[str, str] = {}
    for name in sorted(nfc(u) for u in used):  # "Wedding" and "wedding" are one suggestion
        seen.setdefault(name.casefold(), name)
    return sorted(seen.values(), key=collate_key)


@app.post("/api/projects", response_model=schemas.ProjectOut, status_code=201)
def create_project(body: schemas.ProjectIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    started = data.pop("started_at") or date.today()
    ended = _settle_dates(data["status"], started, data.pop("ended_at"))
    p = models.Project(**data, started_at=started, ended_at=ended)
    db.add(p)
    db.commit()
    return _out(_get_or_404(db, p.id))


@app.get("/api/projects/{project_id}", response_model=schemas.ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)):
    return _out(_get_or_404(db, project_id))


@app.patch("/api/projects/{project_id}", response_model=schemas.ProjectOut)
def update_project(project_id: int, body: schemas.ProjectPatch, db: Session = Depends(get_db)):
    p = _get_or_404(db, project_id)
    data = body.model_dump(exclude_unset=True)
    status = data.get("status") or p.status
    started = data.get("started_at") or p.started_at or p.created_at.date()
    ended = data["ended_at"] if "ended_at" in data else p.ended_at
    ended = _settle_dates(status, started, ended)  # validates before anything is changed
    for key in ("name", "description", "service_type", "invoice_number", "contract_value", "first_payment_amount", "second_payment_amount"):
        if data.get(key) is not None:
            setattr(p, key, data[key])
    for key in ("first_payment_at", "second_payment_at"):
        if key in data:  # sent as null to clear the day
            setattr(p, key, data[key])
    p.status, p.started_at, p.ended_at = status, started, ended
    db.commit()
    return _out(_get_or_404(db, project_id))


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: int, db: Session = Depends(get_db)):
    db.delete(_get_or_404(db, project_id))
    db.commit()
    shutil.rmtree(FILES_DIR / str(project_id), ignore_errors=True)  # its uploaded files
    return Response(status_code=204)


# Serve the built React app (production / Electron). In dev, Vite serves it instead.
WEB_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
