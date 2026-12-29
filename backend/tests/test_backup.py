"""Backup and restore of the whole data folder.

Restoring replaces everything, so every test here puts the data back the way it found it.
"""
import io
import json
import shutil
import sqlite3
import zipfile

import pytest
from docx import Document

from app import backup, models
from app.db import DATA_DIR, DB_PATH, FILES_DIR, SessionLocal, copy_database


def docx_bytes(text="Hợp đồng số: 01/2026"):
    doc, out = Document(), io.BytesIO()
    doc.add_paragraph(text)
    doc.save(out)
    return out.getvalue()


@pytest.fixture(autouse=True)
def clean():
    """No earlier "before-restore" folders, and none left behind."""

    def tidy():
        for folder in DATA_DIR.glob("before-restore-*"):
            shutil.rmtree(folder)
        shutil.rmtree(backup.WORK_DIR, ignore_errors=True)
        backup.JOURNAL.unlink(missing_ok=True)

    tidy()
    yield
    tidy()


@pytest.fixture
def library(client, wait_done):
    """A project with a document, and a quotation. Removed afterwards, if still there."""
    p = client.post("/api/projects", json={"name": "Đám cưới Lan", "contract_value": 9_000_000}).json()
    files = {"file": ("hợp đồng.docx", docx_bytes())}
    assert client.post(f"/api/projects/{p['id']}/documents", data={"slot": "1"}, files=files).status_code == 201
    wait_done(p["id"])
    q = client.post("/api/quotes", json={"quote_date": "2026-12-27", "customer_name": "Lan"}).json()
    yield {"project": client.get(f"/api/projects/{p['id']}").json(), "quote": q}
    client.delete(f"/api/projects/{p['id']}")
    client.delete(f"/api/quotes/{q['id']}")


def make_backup(client) -> bytes:
    made = client.post("/api/backup")
    assert made.status_code == 200, made.text
    r = client.get(f"/api/backup/download/{made.json()['file']}")
    assert r.status_code == 200 and len(r.content) == made.json()["size"]
    assert made.json()["file"].startswith("WiWiPhotography-backup-") and made.json()["file"] in r.headers["content-disposition"]
    return r.content


def check(client, data: bytes):
    return client.post("/api/restore/check", content=data, headers={"Content-Type": "application/zip"})


def restore(client, data: bytes):
    checked = check(client, data)
    assert checked.status_code == 200, checked.text
    r = client.post("/api/restore/apply", json={"token": checked.json()["token"]})
    assert r.status_code == 200, r.text
    return r.json()


def names(client):
    return sorted(p["name"] for p in client.get("/api/projects").json())


def test_a_backup_holds_the_database_and_the_files(client, library):
    with zipfile.ZipFile(io.BytesIO(make_backup(client))) as z:
        manifest = json.loads(z.read("manifest.json"))
        stored = [n for n in z.namelist() if n.startswith(f"files/{library['project']['id']}/")]
        assert z.testzip() is None
        assert len(stored) == 1 and z.read(stored[0]).startswith(b"PK")
        assert "fastdocs.db" in z.namelist()
    assert manifest["app"] == "WiWiPhotography"
    assert manifest["format"] == 2  # version 0.1 must refuse it: it would put the fields of a template in the wrong places
    assert manifest["projects"] >= 1 and manifest["documents"] >= 1 and manifest["quotes"] >= 1


def test_restore_brings_everything_back_and_can_be_undone(client, library):
    data = make_backup(client)
    project, doc = library["project"], library["project"]["documents"][0]
    before = names(client)

    # after the backup: the project is deleted, another one is added
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    newer = client.post("/api/projects", json={"name": "Added after the backup"}).json()

    checked = check(client, data).json()
    assert checked["projects"] == len(before) and checked["created_at"]
    assert "Added after the backup" in names(client)  # checking changes nothing
    result = restore(client, data)

    assert names(client) == before
    back = client.get(f"/api/projects/{project['id']}").json()
    assert back["name"] == "Đám cưới Lan" and back["contract_value"] == 9_000_000
    file = client.get(f"/api/documents/{doc['id']}/file")
    assert file.status_code == 200 and file.content.startswith(b"PK")
    assert result["previous"]["projects"] == len(before) and result["previous"]["saved_at"]

    # undo: exactly the data from just before the restore
    r = client.post("/api/restore/undo")
    assert r.status_code == 200, r.text
    assert "Added after the backup" in names(client) and "Đám cưới Lan" not in names(client)
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 404
    # ...which can be undone as well
    assert client.post("/api/restore/undo").status_code == 200
    assert names(client) == before and client.get(f"/api/documents/{doc['id']}/file").status_code == 200
    assert not backup.JOURNAL.exists()
    assert len(list(DATA_DIR.glob("before-restore-*"))) == backup.KEEP_SAFETY  # old copies don't pile up
    client.delete(f"/api/projects/{newer['id']}")


def test_uploads_keep_working_after_a_restore(client, library, wait_done):
    restore(client, make_backup(client))
    pid = library["project"]["id"]
    r = client.post(f"/api/projects/{pid}/documents", data={"slot": "2"}, files={"file": ("b.docx", docx_bytes())})
    assert r.status_code == 201, r.text
    assert all(d["status"] == "done" for d in wait_done(pid))
    t = client.post("/api/templates", data={"name": "After restore"}, files={"file": ("t.docx", docx_bytes())})
    assert t.status_code == 201, t.text
    client.delete(f"/api/templates/{t.json()['id']}")


def rezip(data: bytes, change) -> bytes:
    """The same backup with its entries altered by `change(dict)`."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    change(entries)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in entries.items():
            z.writestr(name, content)
    return out.getvalue()


def test_wrong_or_damaged_files_are_refused_and_nothing_changes(client, library):
    data = make_backup(client)
    before = names(client)
    newer = json.dumps({"app": "WiWiPhotography", "format": backup.FORMAT + 1})
    bad = {
        "not a zip": b"hello",
        "empty": b"",
        "cut off": data[: len(data) // 2],
        "some other zip": rezip(data, lambda e: e.pop("manifest.json")),
        "another app": rezip(data, lambda e: e.update({"manifest.json": b'{"app": "Other", "format": 1}'})),
        "manifest is not an object": rezip(data, lambda e: e.update({"manifest.json": b"[1]"})),
        "no database": rezip(data, lambda e: e.pop("fastdocs.db")),
        "database is garbage": rezip(data, lambda e: e.update({"fastdocs.db": b"x" * 4000})),
        "escapes the folder": rezip(data, lambda e: e.update({"files/../../evil.txt": b"x"})),
        "absolute path": rezip(data, lambda e: e.update({"/etc/evil.txt": b"x"})),
        "windows path": rezip(data, lambda e: e.update({"files\\..\\evil.txt": b"x"})),
        "unexpected file": rezip(data, lambda e: e.update({"run.exe": b"x"})),
    }
    for label, content in bad.items():
        r = check(client, content)
        assert r.status_code == 400, (label, r.status_code, r.text)
        assert "backup" in r.json()["detail"], label
    r = check(client, rezip(data, lambda e: e.update({"manifest.json": newer.encode()})))
    assert r.status_code == 400 and "newer version" in r.json()["detail"]
    assert names(client) == before and not list(DATA_DIR.glob("before-restore-*"))
    assert not (DATA_DIR.parent / "evil.txt").exists() and not (DATA_DIR / "evil.txt").exists()


def test_apply_needs_a_checked_backup_and_undo_needs_a_restore(client):
    for token in ("0" * 32, "../../files", ""):
        assert client.post("/api/restore/apply", json={"token": token}).status_code == 404
    assert client.post("/api/restore/undo").status_code == 404
    assert client.get("/api/backup").json()["previous"] is None
    assert client.get("/api/backup/download/..%2Ffastdocs.db").status_code == 404
    assert client.get("/api/backup/download/fastdocs.db").status_code == 404


def test_no_restore_while_a_document_is_being_read(client, library):
    data = make_backup(client)
    with SessionLocal() as db:
        doc = db.get(models.Document, library["project"]["documents"][0]["id"])
        doc.status = "processing"
        db.commit()
        try:
            token = check(client, data).json()["token"]
            r = client.post("/api/restore/apply", json={"token": token})
            assert r.status_code == 409 and "being read" in r.json()["detail"]
            assert not list(DATA_DIR.glob("before-restore-*"))
        finally:
            doc.status = "done"
            db.commit()


def test_a_failing_restore_leaves_the_data_as_it_was(client, library, monkeypatch):
    data = make_backup(client)
    newer = client.post("/api/projects", json={"name": "Keep me"}).json()
    token = check(client, data).json()["token"]

    def boom():
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(backup, "prepare_database", boom)
    r = client.post("/api/restore/apply", json={"token": token})
    assert r.status_code == 500 and "nothing was changed" in r.json()["detail"]
    monkeypatch.undo()
    assert "Keep me" in names(client)
    doc = library["project"]["documents"][0]
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 200
    assert not backup.JOURNAL.exists() and not list(DATA_DIR.glob("before-restore-*"))
    client.delete(f"/api/projects/{newer['id']}")


def test_a_restore_cut_short_is_rolled_back_at_the_next_start(client, library):
    doc = library["project"]["documents"][0]
    before = names(client)
    # the state a power cut leaves behind: data set aside, the new files in place, the database half done
    safety = DATA_DIR / "before-restore-20260101-000000-000000"
    safety.mkdir()
    copy_database(DB_PATH, safety / "fastdocs.db")
    FILES_DIR.rename(safety / "files")
    FILES_DIR.mkdir()
    (FILES_DIR / "from-the-backup.txt").write_text("x")
    with sqlite3.connect(DB_PATH) as db:
        db.execute("DELETE FROM projects")
    db.close()
    backup.JOURNAL.write_text(json.dumps({"safety": safety.name}))

    backup.recover()

    assert names(client) == before
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 200
    assert not (FILES_DIR / "from-the-backup.txt").exists()
    assert not backup.JOURNAL.exists() and not safety.exists()


def test_a_backup_made_by_an_earlier_version_is_upgraded(client, library):
    """Older databases lack the money columns; restoring one must add them."""

    def make_old(entries):
        entries["manifest.json"] = json.dumps({**json.loads(entries["manifest.json"]), "format": 1}).encode()
        path = DATA_DIR / "old.db"
        path.write_bytes(entries["fastdocs.db"])
        db = sqlite3.connect(path)
        for column in ("contract_value", "first_payment_amount", "second_payment_amount", "quote_id"):
            db.execute(f"ALTER TABLE projects DROP COLUMN {column}")
        db.execute("ALTER TABLE quotes DROP COLUMN service_type")
        db.commit()
        db.close()
        entries["fastdocs.db"] = path.read_bytes()
        path.unlink()

    data = make_backup(client)
    restore(client, rezip(data, make_old))
    p = client.get(f"/api/projects/{library['project']['id']}").json()
    assert p["contract_value"] == 0 and p["quote_id"] is None
    assert client.get(f"/api/quotes/{library['quote']['id']}").json()["service_type"] == ""
    restore(client, data)  # put the amounts back
    assert client.get(f"/api/projects/{p['id']}").json()["contract_value"] == 9_000_000


def test_another_website_cannot_back_up_or_restore(client):
    for url in ("/api/backup", "/api/restore/check", "/api/restore/undo"):
        assert client.post(url, headers={"origin": "https://evil.example"}).status_code == 403, url
    assert client.get("/api/backup", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("folder", ["", "WiWiPhotography-backup-2026-12-27/", "Sao lưu (1)/"], ids=["files", "folder", "renamed"])
def test_a_backup_that_was_unzipped_and_zipped_again_still_restores(client, library, folder):
    """Safari unzips downloads by itself, and Finder and Explorer then add their own files when zipping."""
    source = zipfile.ZipFile(io.BytesIO(make_backup(client)))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for info in source.infolist():
            z.writestr(folder + info.filename, source.read(info))
            z.writestr(f"__MACOSX/{folder}._{info.filename.split('/')[-1]}", b"mac")
        for junk in (".DS_Store", "files/.DS_Store", "files/Thumbs.db", "desktop.ini", "files/._x"):
            z.writestr(folder + junk, b"junk")
    client.delete(f"/api/projects/{library['project']['id']}")
    restore(client, out.getvalue())
    assert library["project"]["name"] in names(client)
    assert not [f for f in FILES_DIR.rglob("*") if f.name.lower() in (".ds_store", "thumbs.db", "desktop.ini", "._x")]


def test_a_zip_with_two_folders_is_not_taken_for_a_backup(client, library):
    source = zipfile.ZipFile(io.BytesIO(make_backup(client)))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for info in source.infolist():
            z.writestr("one/" + info.filename, source.read(info))
        z.writestr("two/holiday.jpg", b"x")
    assert check(client, out.getvalue()).status_code == 400


# ---------- the reminder ----------

def test_the_time_of_the_last_saved_backup_is_remembered(client):
    backup.LAST_BACKUP.unlink(missing_ok=True)
    assert client.get("/api/backup").json()["last_backup_at"] is None and client.get("/api/dashboard").json()["last_backup_at"] is None
    make_backup(client)
    assert client.get("/api/backup").json()["last_backup_at"] is None  # made, but the person may still have pressed Cancel
    saved_at = client.post("/api/backup/saved").json()["last_backup_at"]
    assert saved_at and client.get("/api/dashboard").json()["last_backup_at"] == saved_at
    backup.LAST_BACKUP.write_text("[]", encoding="utf-8")  # damaged: as if there were none
    assert client.get("/api/dashboard").json()["last_backup_at"] is None
    backup.LAST_BACKUP.unlink()
