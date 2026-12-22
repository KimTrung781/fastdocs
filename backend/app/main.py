import shutil
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import documents, jobs, models, schemas, templates
from .security import LocalOnly
from .db import FILES_DIR, Base, ensure_columns, engine, get_db, migrate_project_data

Base.metadata.create_all(engine)
ensure_columns()
migrate_project_data()


@asynccontextmanager
async def lifespan(_: FastAPI):
    jobs.requeue_unfinished()  # resume scans interrupted by a restart
    yield


app = FastAPI(title="FastDocs", lifespan=lifespan)
app.add_middleware(LocalOnly)
app.include_router(documents.router)
app.include_router(templates.router)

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
        raise HTTPException(400, "The end date can't be before the start date.")
    return ended


def _get_or_404(db: Session, project_id: int) -> models.Project:
    p = db.get(models.Project, project_id, options=[selectinload(models.Project.documents)])
    if p is None:
        raise HTTPException(404, "Project not found")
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
    }


@app.get("/api/projects", response_model=list[schemas.ProjectOut])
def list_projects(
    q: str = "",
    status: schemas.Status | None = None,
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
        # casefold in Python: SQLite's LIKE is not case-insensitive for Vietnamese letters.
        needle = q.casefold()
        projects = [p for p in projects if needle in p.name.casefold()]
    return [_out(p) for p in projects]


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
    for key in ("name", "description"):
        if data.get(key) is not None:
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
