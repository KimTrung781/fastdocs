import os
import sqlite3
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Electron passes FASTDOCS_DATA_DIR (its userData folder); in dev we use ./data.
DATA_DIR = Path(
    os.environ.get("FASTDOCS_DATA_DIR", Path(__file__).resolve().parents[2] / "data")
)
DATA_DIR.mkdir(parents=True, exist_ok=True)
FILES_DIR = DATA_DIR / "files"
FILES_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "fastdocs.db"

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _wait_for_locks(dbapi_connection, _record):
    """The scan thread and web requests share the database: wait up to 15 s for a lock instead of failing."""
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA busy_timeout = 15000")
    cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy of a database, also safe while it is in use."""
    with closing(sqlite3.connect(source, timeout=15)) as a, closing(sqlite3.connect(target, timeout=15)) as b:
        a.backup(b)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate_project_data() -> None:
    """Data upgrades for projects made by older versions. Safe to run on every start.

    The old statuses (not started / in progress / done) become the new project stages, and
    every project gets a start date (and, if it was finished, an end date).
    """
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET status = 'started' WHERE status IN ('not_started', 'in_progress')"))
        conn.execute(text("UPDATE projects SET status = 'ended' WHERE status = 'done'"))
        conn.execute(text("UPDATE projects SET started_at = date(created_at) WHERE started_at IS NULL"))
        conn.execute(text("UPDATE projects SET ended_at = date(updated_at) WHERE status = 'ended' AND ended_at IS NULL"))


def ensure_columns() -> None:
    """Tiny additive migration: add columns newer code expects to tables made by older versions.

    New columns must have a server_default so existing rows stay valid.
    """
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(engine.dialect)}'
                if col.server_default is not None:
                    ddl += f" DEFAULT '{col.server_default.arg}'"
                    if not col.nullable:
                        ddl += " NOT NULL"
                conn.execute(text(ddl))


def prepare_database() -> None:
    """Make the tables, or bring an older database up to date. The models must have been imported."""
    from .template_upgrade import upgrade_templates

    Base.metadata.create_all(engine)
    ensure_columns()
    migrate_project_data()
    upgrade_templates()
