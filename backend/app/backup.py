"""Backup and restore of everything the person entered: the database and the uploaded files.

A backup is one .zip file: manifest.json, fastdocs.db and files/... (documents and templates).

Restoring never deletes the data it replaces: it is moved into a "before-restore-..." folder inside the
data folder, from where "Undo" brings it back. A small journal file is kept while the swap is under way,
so that a restore cut short (power failure, app killed) is rolled back at the next start.
"""
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import zipfile
import zlib
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import jobs, rescue
from .db import DATA_DIR, DB_PATH, FILES_DIR, copy_database, engine, prepare_database
from .i18n import tr

log = logging.getLogger("fastdocs.backup")
router = APIRouter(prefix="/api")

APP = "WiWiPhotography"
# Raise this when an older app would misread the file: it then says "update the app first". Earlier formats stay readable.
# 2 (version 0.2): the places of template fields are counted differently, see template_upgrade.py
FORMAT = 2
DB_NAME = "fastdocs.db"
MANIFEST = "manifest.json"
WORK_DIR = DATA_DIR / "backup-work"  # backups being downloaded and uploads being checked; emptied at start
SAFETY_PREFIX = "before-restore-"
KEEP_SAFETY = 2
JOURNAL = DATA_DIR / "restore-in-progress.json"
LAST_BACKUP = DATA_DIR / "last-backup.json"  # when a backup was last saved (for the reminder)
COUNTED = ("projects", "documents", "templates", "quotes")
# these are compressed already: storing them as they are is much faster and hardly any bigger
ALREADY_COMPRESSED = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp", ".zip"}
NOT_A_BACKUP = "That file is not a WiWiPhotography backup."

_busy = threading.Lock()


@contextmanager
def _one_at_a_time():
    if not _busy.acquire(blocking=False):
        raise HTTPException(409, tr("A backup or restore is already running."))
    try:
        yield
    finally:
        _busy.release()


def _counts(db_path: Path) -> dict:
    with closing(sqlite3.connect(db_path, timeout=15)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if t in tables else 0 for t in COUNTED}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _data_size() -> int:
    return DB_PATH.stat().st_size + sum(f.stat().st_size for f in FILES_DIR.rglob("*") if f.is_file())


def _need_space(bytes_needed: int) -> None:
    free = shutil.disk_usage(DATA_DIR).free
    if free < bytes_needed + 50 * 1024 * 1024:
        raise HTTPException(507, tr("Not enough free disk space: about {size} MB is needed.", size=bytes_needed // (1024 * 1024) + 50))


def last_backup_at() -> str | None:
    try:
        return str(json.loads(LAST_BACKUP.read_text(encoding="utf-8"))["saved_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _safety_folders() -> list[Path]:
    """Data set aside by earlier restores, newest first."""
    return sorted((p for p in DATA_DIR.glob(f"{SAFETY_PREFIX}*") if (p / DB_NAME).is_file()), reverse=True)


# ---------- making a backup ----------


def write_backup() -> Path:
    """Zip the data into the work folder and return the file."""
    folder = WORK_DIR / "backup"
    shutil.rmtree(folder, ignore_errors=True)  # an earlier one has been saved or given up on
    folder.mkdir(parents=True, exist_ok=True)
    _need_space(2 * _data_size())  # the zip here, and the copy the person saves
    snapshot = folder / "snapshot.db"
    copy_database(DB_PATH, snapshot)
    name = f"{APP}-backup-{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    part = folder / f"{name}.part"
    manifest = {"app": APP, "format": FORMAT, "created_at": _now(), **_counts(snapshot)}
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        z.writestr(MANIFEST, json.dumps(manifest))
        z.write(snapshot, DB_NAME)
        for f in sorted(FILES_DIR.rglob("*")):
            if not f.is_file():
                continue
            how = zipfile.ZIP_STORED if f.suffix.lower() in ALREADY_COMPRESSED else zipfile.ZIP_DEFLATED
            try:
                z.write(f, "files/" + f.relative_to(FILES_DIR).as_posix(), compress_type=how)
            except FileNotFoundError:
                log.warning("Removed while being backed up: %s", f)
    snapshot.unlink()
    os.replace(part, folder / name)
    return folder / name


@router.get("/backup")
def info():
    previous = None
    for folder in _safety_folders()[:1]:
        try:
            saved_at = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))["created_at"]
        except (OSError, ValueError, KeyError):
            saved_at = None
        previous = {"saved_at": saved_at, **_counts(folder / DB_NAME)}
    return {**_counts(DB_PATH), "size": _data_size(), "previous": previous, "last_backup_at": last_backup_at()}


@router.post("/backup")
def create_backup():
    with _one_at_a_time():
        path = write_backup()
    return {"file": path.name, "size": path.stat().st_size}


@router.get("/backup/download/{name}")
def download_backup(name: str):
    path = WORK_DIR / "backup" / name
    if not re.fullmatch(rf"{APP}-backup-[0-9_-]+\.zip", name) or not path.is_file():
        raise HTTPException(404, tr("That backup is no longer here. Make a new one."))
    return FileResponse(path, media_type="application/zip", filename=name)


@router.post("/backup/saved")
def backup_saved():
    """The page reports that the file has really been saved, so that the reminder can count from now."""
    LAST_BACKUP.write_text(json.dumps({"saved_at": _now()}), encoding="utf-8")
    return {"last_backup_at": last_backup_at()}


# ---------- restoring ----------


def _safe_entry(name: str) -> bool:
    """Only the two files at the top and ordinary paths under files/ (never outside the folder)."""
    if name in (MANIFEST, DB_NAME):
        return True
    parts = name.split("/")
    return parts[0] == "files" and len(parts) > 1 and all(p not in ("", ".", "..") for p in parts) and not re.search(r"[\\:\x00]", name)


# files that Windows and macOS add to folders on their own
CLUTTER = {".ds_store", "thumbs.db", "desktop.ini"}


def _contents(z: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    """The files of the zip by their path inside the backup.

    A backup that was unzipped and zipped up again (Safari on a Mac unzips downloads by itself) usually has
    everything inside one folder, plus some files of the system's own. Both are dealt with here.
    """
    entries = {}
    for info in z.infolist():
        parts = info.filename.split("/")
        if info.is_dir() or "__MACOSX" in parts or parts[-1].lower() in CLUTTER or parts[-1].startswith("._"):
            continue
        entries[info.filename] = info
    if MANIFEST not in entries:
        tops = {name.split("/", 1)[0] for name in entries}
        if len(tops) == 1 and (folder := f"{tops.pop()}/") + MANIFEST in entries:
            entries = {name.removeprefix(folder): info for name, info in entries.items()}
    return entries


def unpack(archive: Path, staging: Path) -> dict:
    """Check an uploaded backup completely and unpack it into `staging`. Returns its manifest."""
    try:
        with zipfile.ZipFile(archive) as z:
            entries = _contents(z)
            manifest = json.loads(z.read(entries[MANIFEST]))
            if not isinstance(manifest, dict) or manifest.get("app") != APP:
                raise HTTPException(400, tr(NOT_A_BACKUP))
            if manifest.get("format") not in range(1, FORMAT + 1):
                raise HTTPException(400, tr("This backup was made by a newer version of WiWiPhotography. Update the app first."))
            if not all(_safe_entry(name) for name in entries) or DB_NAME not in entries:
                raise HTTPException(400, tr(NOT_A_BACKUP))
            _need_space(sum(i.file_size for i in entries.values()))
            (staging / "files").mkdir(parents=True)
            for name, entry in entries.items():
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(entry) as src, open(target, "wb") as dst:  # reading checks each file's checksum
                    shutil.copyfileobj(src, dst)
        with closing(sqlite3.connect(staging / DB_NAME)) as db:
            healthy = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            if not healthy or not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'projects'").fetchone():
                raise HTTPException(400, tr("The data in this backup is damaged, so it can't be restored."))
        return {"created_at": str(manifest.get("created_at", "")), **_counts(staging / DB_NAME)}
    except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, ValueError, RuntimeError, NotImplementedError, sqlite3.DatabaseError):
        raise HTTPException(400, f"{tr(NOT_A_BACKUP)} {tr('It may be damaged or incomplete.')}") from None


def _move(source: Path, target: Path) -> None:
    for attempt in range(10):  # on Windows a virus scanner can hold a folder for a moment
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.3)


def _roll_back(safety: Path) -> None:
    """Put the data that was set aside back where it was."""
    engine.dispose()
    if (safety / "files").is_dir():
        shutil.rmtree(FILES_DIR, ignore_errors=True)  # at most a half-restored copy: the backup file still has it
        _move(safety / "files", FILES_DIR)
    if DB_PATH.exists() and not rescue.healthy(DB_PATH):
        rescue.set_aside()  # it cannot be written into
    copy_database(safety / DB_NAME, DB_PATH)
    shutil.rmtree(safety, ignore_errors=True)


def swap_in(staging: Path) -> None:
    """Replace the current data with what is in `staging`, keeping the current data aside."""
    if _unfinished_scans():
        raise HTTPException(409, tr("A document is still being read. Try again when it has finished."))
    engine.dispose()
    safety = DATA_DIR / f"{SAFETY_PREFIX}{datetime.now():%Y%m%d-%H%M%S-%f}"
    safety.mkdir()
    try:
        copy_database(DB_PATH, safety / DB_NAME)
        (safety / MANIFEST).write_text(json.dumps({"created_at": _now()}), encoding="utf-8")
        JOURNAL.write_text(json.dumps({"safety": safety.name}), encoding="utf-8")
    except Exception:
        shutil.rmtree(safety, ignore_errors=True)  # a half-made copy must not be offered as "undo"
        raise
    try:
        _move(FILES_DIR, safety / "files")
        _move(staging / "files", FILES_DIR)
        copy_database(staging / DB_NAME, DB_PATH)
        prepare_database()  # a backup from an earlier version gets the newer columns
    except Exception as e:
        log.exception("Restore failed, rolling back")
        _roll_back(safety)
        JOURNAL.unlink(missing_ok=True)
        raise HTTPException(500, tr("The restore did not work, so nothing was changed. ({error})", error=type(e).__name__)) from e
    JOURNAL.unlink()
    shutil.rmtree(staging, ignore_errors=True)
    for old in _safety_folders()[KEEP_SAFETY:]:
        shutil.rmtree(old, ignore_errors=True)
    jobs.requeue_unfinished()


def _unfinished_scans() -> int:
    with closing(sqlite3.connect(DB_PATH, timeout=15)) as db:
        return db.execute("SELECT COUNT(*) FROM documents WHERE status IN ('queued', 'processing')").fetchone()[0]


def recover() -> None:
    """At start-up: undo a restore that was cut short, and clear out temporary files."""
    if JOURNAL.exists():
        try:
            safety = DATA_DIR / Path(json.loads(JOURNAL.read_text(encoding="utf-8"))["safety"]).name
        except (ValueError, KeyError, TypeError):  # garbled by the power cut: it was about the newest one
            safety = next(iter(_safety_folders()), None)
        if safety and safety.name.startswith(SAFETY_PREFIX) and (safety / DB_NAME).is_file():
            log.warning("A restore was interrupted: putting the earlier data back")
            _roll_back(safety)
        JOURNAL.unlink()
    shutil.rmtree(WORK_DIR, ignore_errors=True)


def _staging_folder() -> tuple[str, Path]:
    shutil.rmtree(WORK_DIR / "restore", ignore_errors=True)
    token = uuid4().hex
    folder = WORK_DIR / "restore" / token
    folder.parent.mkdir(parents=True, exist_ok=True)
    return token, folder


@router.post("/restore/check")
async def check_backup(request: Request):
    """Step 1: the chosen file is sent as the request body, checked, and unpacked aside. Nothing changes yet."""
    with _one_at_a_time():
        token, staging = _staging_folder()
        upload = staging.parent / "upload.zip"
        try:
            with open(upload, "wb") as out:
                async for chunk in request.stream():
                    out.write(chunk)
            summary = await run_in_threadpool(unpack, upload, staging)
        except HTTPException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        except OSError as e:
            shutil.rmtree(staging, ignore_errors=True)
            raise HTTPException(500, tr("The file could not be read: {error}", error=e.strerror or e)) from e
        finally:
            upload.unlink(missing_ok=True)
    return {"token": token, **summary}


class Apply(BaseModel):
    token: str


@router.post("/restore/apply")
def apply_restore(body: Apply):
    """Step 2: the person has confirmed, so swap the unpacked backup in."""
    with _one_at_a_time():
        staging = WORK_DIR / "restore" / body.token
        if not re.fullmatch(r"[0-9a-f]{32}", body.token) or not (staging / DB_NAME).is_file():
            raise HTTPException(404, tr("Choose the backup file again."))
        swap_in(staging)
    return info()


@router.post("/restore/undo")
def undo_restore():
    """Bring back the data the last restore replaced (what is replaced now is kept, so this can be undone too)."""
    with _one_at_a_time():
        folders = _safety_folders()
        if not folders:
            raise HTTPException(404, tr("There is no earlier data to bring back."))
        previous = folders[0]
        _, staging = _staging_folder()
        size = sum(f.stat().st_size for f in previous.rglob("*") if f.is_file())
        _need_space(size)
        if (previous / "files").is_dir():
            shutil.copytree(previous / "files", staging / "files")
        else:
            (staging / "files").mkdir(parents=True)
        shutil.copy2(previous / DB_NAME, staging / DB_NAME)
        swap_in(staging)
    return info()
