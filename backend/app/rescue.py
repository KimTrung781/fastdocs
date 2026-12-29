"""Copies of the database on this computer, to fall back on when the database itself is damaged.

SQLite survives a crash or a power cut, but not a disk that loses or garbles what was written to it. The app could then
not start any more, and whoever cannot open the app cannot restore a backup either. So the database is checked before
anything uses it. A damaged one is set aside, never deleted, and the newest good copy takes its place.

One copy is kept for each of the last days that something changed. They are on the same disk and hold no documents, so
they do not replace a backup.
"""
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from .db import DATA_DIR, DB_PATH, FILES_DIR, copy_database

log = logging.getLogger("fastdocs.rescue")

COPIES = DATA_DIR / "daily-copies"
KEEP = 7
EVERY = 600  # seconds; so little is lost, and copying takes a moment
NOTE = DATA_DIR / "rescued.json"  # what happened, until the person has read it


def healthy(path: Path) -> bool:
    """Can everything in it be read? (Takes about half a second for 3,000 documents.)"""
    if path.stat().st_size == 0:
        return False
    try:
        with closing(sqlite3.connect(path, timeout=15)) as db:
            db.text_factory = bytes  # what it says about a damaged file can hold pieces of that file, which are no text
            if db.execute("PRAGMA quick_check(1)").fetchone()[0] != b"ok":
                return False
            tables = [name.decode() for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            db.text_factory = bytes.decode  # garbled letters inside a text are only noticed when they are read
            for table in tables:
                for _ in db.execute(f'SELECT * FROM "{table}"'):
                    pass
            return True
    except sqlite3.OperationalError as e:
        # In use, or not readable right now: that says nothing about what is in it.
        return "unsupported file format" not in str(e)
    except (sqlite3.DatabaseError, UnicodeDecodeError):
        return False


def _copies() -> list[Path]:
    """Newest first."""
    return sorted(COPIES.glob("fastdocs-????-??-??.db"), reverse=True)


def set_aside() -> None:
    """Move the database out of the way, together with what SQLite keeps next to it."""
    name = f"fastdocs-damaged-{datetime.now():%Y%m%d-%H%M%S}.db"
    for ending in ("-journal", "-wal", "-shm", ""):
        file = DATA_DIR / f"{DB_PATH.name}{ending}"
        if file.exists():
            os.replace(file, DATA_DIR / f"{name}{ending}")


def check_at_start() -> None:
    if DB_PATH.exists() and healthy(DB_PATH):
        return
    copy = next((c for c in _copies() if healthy(c)), None)
    nothing_there = not DB_PATH.exists() or DB_PATH.stat().st_size == 0
    if nothing_there and copy is None and not any(f.is_file() for f in FILES_DIR.rglob("*")):
        return  # the very first start
    log.error("The database is damaged or gone. Going back to %s", copy or "an empty one")
    set_aside()
    copy_of = None
    if copy:
        copy_of = datetime.fromtimestamp(copy.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        copy_database(copy, DB_PATH)
    NOTE.write_text(json.dumps({"copy_of": copy_of}), encoding="utf-8")


def note() -> dict | None:
    """What the person still has to be told: {"copy_of": the time of the copy, or None when there was none}."""
    try:
        return {"copy_of": json.loads(NOTE.read_text(encoding="utf-8"))["copy_of"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def forget_note() -> None:
    NOTE.unlink(missing_ok=True)


def copy_if_changed() -> None:
    today = COPIES / f"fastdocs-{date.today().isoformat()}.db"
    newest = max((c.stat().st_mtime for c in _copies()), default=0)
    if DB_PATH.stat().st_mtime <= newest:
        return
    COPIES.mkdir(exist_ok=True)
    part = COPIES / "being-made"
    part.unlink(missing_ok=True)
    copy_database(DB_PATH, part)
    if not healthy(part):  # damaged since the start: the good copies must stay
        log.error("The database is damaged")
        part.unlink()
        return
    os.replace(part, today)
    for old in _copies()[KEEP:]:
        old.unlink(missing_ok=True)


def keep_copies() -> None:
    def run():
        while True:
            try:
                copy_if_changed()
            except (OSError, sqlite3.Error):  # a full disk, say
                log.warning("No copy of the database could be made", exc_info=True)
            time.sleep(EVERY)

    threading.Thread(target=run, name="daily-copy", daemon=True).start()
