"""A damaged database must not keep the app from starting (app/rescue.py).

What is tested happens when the app starts, so each test starts it, in a process and a data folder of its own.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import rescue

BACKEND = Path(__file__).resolve().parents[1]
FRONT = """
import json, logging, sys
logging.disable(logging.CRITICAL)
from fastapi.testclient import TestClient
from app import backup, rescue
from app.main import app
client = TestClient(app, base_url="http://127.0.0.1:8765")
names = lambda: sorted(p["name"] for p in client.get("/api/projects").json())
note = lambda: client.get("/api/dashboard").json()["rescued"]
add = lambda *all: [client.post("/api/projects", json={"name": n, "description": "x" * 300}) for n in all]
"""


def run(folder: Path, code: str):
    """Start the app on this data folder, run the code in it, and return what it reports with `say(...)`."""
    env = {**os.environ, "FASTDOCS_DATA_DIR": str(folder), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    say = "say = lambda what: print('SAID' + json.dumps(what))\n"
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", FRONT + say + code], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]
    return [json.loads(line[4:]) for line in done.stdout.splitlines() if line.startswith("SAID")]


def garble(db: Path, how: str):
    raw = bytearray(db.read_bytes())
    if how == "all zeros":
        raw = bytearray(len(raw))
    elif how == "nothing in it":
        raw = bytearray()
    elif how == "half of it":
        raw = raw[: len(raw) // 2]
    elif how == "garbage in the middle":
        start = len(raw) // 3
        raw[start:start + 12000] = b"\xa7" * 12000
    elif how == "garbage at the front":
        raw[:100] = b"\xa7" * 100
    elif how == "garbled letters in a name":  # SQLite itself finds nothing wrong with this
        raw = raw.replace("Dự án 07".encode(), b"\xbc" * len("Dự án 07".encode()))
    elif how == "garbled table":  # its own message about this is no readable text
        at = raw.index(b"CREATE TABLE quotes")
        raw[raw.index(b" NOT NULL", at) + 5] = 0xBC
    db.write_bytes(raw)
    if how == "gone":
        db.unlink()


HOW = [
    "all zeros", "nothing in it", "half of it", "garbage in the middle", "garbage at the front",
    "garbled letters in a name", "garbled table", "gone",
]


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    data = tmp_path_factory.mktemp("prepared")
    run(data, "add(*[f'Dự án {i:02}' for i in range(60)]); rescue.copy_if_changed(); add('Sau bản sao')")
    return data


@pytest.fixture
def folder(tmp_path, prepared):
    """A data folder with 60 projects, a copy of them, and one project that came after the copy."""
    data = tmp_path / "dữ liệu"
    shutil.copytree(prepared, data)
    copy = next((data / "daily-copies").glob("*.db"))
    os.utime(copy, (1_790_000_000, 1_790_000_000))  # 21 September 2026, 13:33 UTC
    return data


@pytest.mark.parametrize("how", HOW)
def test_the_app_starts_with_the_last_good_copy(folder, how):
    db = folder / "fastdocs.db"
    garble(db, how)
    before = db.read_bytes() if db.exists() else b""
    count, last, told = run(folder, "say(len(names())); say(names()[-1]); say(note())")
    assert (count, last) == (60, "Dự án 59")
    assert told["copy_of"].startswith("2026-09-2")  # says from when it is (the exact time depends on the time zone)
    kept = list(folder.glob("fastdocs-damaged-*.db"))
    assert [k.read_bytes() for k in kept] == ([before] if how != "gone" else [])  # it may still be repaired by someone


def test_afterwards_everything_works_and_the_message_stays_until_it_is_read(folder):
    garble(folder / "fastdocs.db", "all zeros")
    assert run(folder, "say(len(names()))") == [60]
    assert run(folder, "add('Mới'); say(len(names())); say(note() is not None); client.post('/api/rescued/seen'); say(note())") == [61, True, None]
    assert run(folder, "say(note()); say(len(names()))") == [None, 61]


@pytest.mark.parametrize("how", ["nothing in it", "garbage in the middle"])
def test_without_a_copy_the_app_starts_empty_and_a_backup_can_be_restored(folder, how, tmp_path):
    run(folder, f"open({str(tmp_path / 'b.zip')!r}, 'wb').write(client.get('/api/backup/download/' + client.post('/api/backup').json()['file']).content)")
    for copy in (folder / "daily-copies").glob("*"):
        copy.unlink()
    (folder / "files" / "1").mkdir(exist_ok=True)
    (folder / "files" / "1" / "slot1-a.docx").write_bytes(b"x")  # a document that was added: not the very first start
    garble(folder / "fastdocs.db", how)
    count, told, checked, restored = run(folder, f"""
say(len(names())); say(note())
r = client.post('/api/restore/check', content=open({str(tmp_path / 'b.zip')!r}, 'rb').read()); say(r.status_code)
client.post('/api/restore/apply', json={{'token': r.json()['token']}}); say(len(names()))""")
    assert (count, told, checked, restored) == (0, {"copy_of": None}, 200, 61)


def test_nothing_is_said_when_all_is_well(tmp_path):
    first = tmp_path / "first"
    first.mkdir()
    assert run(first, "say(note()); say(names())") == [None, []]
    assert run(first, "say(note())") == [None]
    # stopped in the middle of the very first start
    second = tmp_path / "second"
    (second / "files" / "templates").mkdir(parents=True)
    (second / "fastdocs.db").touch()
    assert run(second, "say(note()); say(names())") == [None, []]


def test_a_damaged_copy_is_passed_over(folder):
    good = next((folder / "daily-copies").glob("*.db"))
    newer = good.with_name(f"fastdocs-{date.today() + timedelta(days=1)}.db")
    newer.write_bytes(b"\xa7" * 5000)
    garble(folder / "fastdocs.db", "all zeros")
    assert run(folder, "say(len(names()))") == [60]


def test_a_restore_that_was_cut_short_and_damaged_the_database_is_undone(folder):
    """The power goes while a backup is being put in place, and both the database and the note about it are garbled."""
    safety = folder / "before-restore-20260101-000000-000000"
    safety.mkdir()
    (safety / "fastdocs.db").write_bytes((folder / "fastdocs.db").read_bytes())
    (folder / "restore-in-progress.json").write_bytes(b"\x00" * 60)
    garble(folder / "fastdocs.db", "garbage at the front")
    assert run(folder, "say(len(names())); say(note())") == [61, None]


def test_one_copy_a_day_for_the_last_seven_days(folder):
    copies = folder / "daily-copies"
    for i in range(1, 12):
        (copies / f"fastdocs-{date.today() - timedelta(days=i)}.db").write_bytes(b"old")
    run(folder, "add('x'); rescue.copy_if_changed()")
    left = sorted(p.name for p in copies.iterdir())
    assert left == sorted(f"fastdocs-{date.today() - timedelta(days=i)}.db" for i in range(7))


def test_copies_are_only_made_of_a_healthy_database_that_changed(folder):
    copy = next((folder / "daily-copies").glob("*.db"))
    code = f"""
import os
from pathlib import Path
copy = Path({str(copy)!r}); rescue.copy_if_changed(); first = copy.stat().st_mtime_ns; say(len(copy.read_bytes()) > 0)
rescue.copy_if_changed(); say(copy.stat().st_mtime_ns == first)  # nothing changed since
content = copy.read_bytes(); db = Path({str(folder / 'fastdocs.db')!r}); raw = bytearray(db.read_bytes()); raw[8000:20000] = bytes(12000); db.write_bytes(raw)
os.utime(db, (2_000_000_000, 2_000_000_000)); rescue.copy_if_changed(); say(copy.read_bytes() == content); say(sorted(p.name for p in copy.parent.iterdir()))"""
    made, same, kept, files = run(folder, code)
    assert made and same and kept and files == [copy.name]


def test_a_database_in_use_is_not_taken_for_a_damaged_one(tmp_path, monkeypatch):
    path = tmp_path / "a.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE t (x)")
        db.commit()
    assert rescue.healthy(path)

    def busy(*_, **__):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(rescue.sqlite3, "connect", busy)
    assert rescue.healthy(path)
