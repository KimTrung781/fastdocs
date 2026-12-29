import io
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest
from docx import Document as Docx
from PIL import Image
from reportlab.pdfgen import canvas

from app import extract, jobs, models
from app.db import FILES_DIR, SessionLocal

BACKEND = Path(__file__).resolve().parents[1]


# ---------- sample files ----------

def make_docx() -> bytes:
    d = Docx()
    d.add_paragraph("Số hợp đồng: 01/2026/HĐDV")
    d.add_paragraph("A plain sentence, no label.")
    t = d.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Bên A (Party A):", "Công ty TNHH Alpha"
    t.rows[1].cells[0].text, t.rows[1].cells[1].text = "Địa chỉ", "12 Phố Huế, Hà Nội"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_text_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 750, "Contract number: 0042/2026")
    c.drawString(72, 730, "Client name: Alpha Company Limited")
    c.save()
    return buf.getvalue()


def make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(buf, "PNG")
    return buf.getvalue()


def make_scanned_pdf(pages: int = 2) -> bytes:
    """Pages without any text, so they go through OCR."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for _ in range(pages):
        c.rect(100, 100, 200, 200, fill=1)
        c.showPage()
    c.save()
    return buf.getvalue()


def upload(client, project_id, slot, name, data, doc_type=""):
    return client.post(
        f"/api/projects/{project_id}/documents",
        data={"slot": str(slot), "doc_type": doc_type},
        files={"file": (name, data, "application/octet-stream")},
    )


def params_of(client, project_id):
    return client.get(f"/api/projects/{project_id}/params").json()


# ---------- uploads and extraction ----------

def test_docx_is_read_directly(client, project, wait_done):
    r = upload(client, project["id"], 1, "Hợp đồng.docx", make_docx(), "Contract")
    assert r.status_code == 201 and r.json()["status"] == "queued" and r.json()["doc_type"] == "Contract"
    doc = wait_done(project["id"])[0]
    assert doc["status"] == "done" and doc["engine"] == "docx" and doc["file_name"] == "Hợp đồng.docx"
    by_key = {p["key"]: p["value"] for p in params_of(client, project["id"])}
    assert by_key["Số hợp đồng"] == "01/2026/HĐDV"
    assert by_key["Bên A (Party A)"] == "Công ty TNHH Alpha"
    assert by_key["Địa chỉ"] == "12 Phố Huế, Hà Nội"
    assert all(p["origin"] == "scan" and p["edited"] is False for p in params_of(client, project["id"]))


def test_pdf_with_text_layer_skips_ocr(client, project, wait_done):
    upload(client, project["id"], 2, "c.pdf", make_text_pdf())
    doc = wait_done(project["id"])[0]
    assert doc["engine"] == "pdf-text" and doc["page_count"] == 1
    assert {p["key"] for p in params_of(client, project["id"])} == {"Contract number", "Client name"}


def test_image_goes_through_ocr_with_confidence(client, project, wait_done, stub_ocr):
    upload(client, project["id"], 3, "scan.png", make_png())
    assert wait_done(project["id"])[0]["engine"] == "ocr"
    params = {p["key"]: p for p in params_of(client, project["id"])}
    assert params["Số hợp đồng"]["value"] == "01/2026/HĐDV"  # two boxes on one row are joined
    assert params["Số hợp đồng"]["confidence"] == pytest.approx(0.91)  # weakest box in the row
    assert params["Bên A"]["confidence"] == pytest.approx(0.72)
    assert "Just a sentence without a label" not in {p["key"] for p in params.values()}


def test_scanned_pdf_falls_back_to_ocr(client, project, wait_done, stub_ocr):
    blank = io.BytesIO()
    c = canvas.Canvas(blank)
    c.rect(50, 50, 100, 100)  # drawing only, no text layer
    c.save()
    upload(client, project["id"], 1, "scan.pdf", blank.getvalue())
    assert wait_done(project["id"])[0]["engine"] == "ocr"


def test_missing_ocr_packages_fail_with_a_friendly_message(client, project, wait_done, no_ocr_packages):
    upload(client, project["id"], 1, "scan.png", make_png())
    doc = wait_done(project["id"])[0]
    assert doc["status"] == "failed" and "OCR packages" in doc["error"]


def test_rejects_bad_uploads(client, project):
    assert upload(client, project["id"], 1, "notes.exe", b"x").status_code == 400
    assert upload(client, project["id"], 11, "a.docx", make_docx()).status_code == 400  # one past the last slot
    assert upload(client, project["id"], 0, "a.docx", make_docx()).status_code == 400
    assert upload(client, 99999, 1, "a.docx", make_docx()).status_code == 404


def test_a_project_holds_up_to_ten_documents(client, project, wait_done):
    for slot in range(1, 11):
        assert upload(client, project["id"], slot, f"doc{slot}.docx", make_docx()).status_code == 201, slot
    docs = wait_done(project["id"])
    assert [d["slot"] for d in docs] == list(range(1, 11))
    assert upload(client, project["id"], 11, "extra.docx", make_docx()).status_code == 400


# ---------- slots, files, re-scan ----------

def test_replacing_a_slot_removes_old_file_and_params(client, project, wait_done):
    upload(client, project["id"], 1, "a.docx", make_docx())
    first = wait_done(project["id"])[0]
    folder = FILES_DIR / str(project["id"])
    (old_file,) = list(folder.iterdir())
    assert params_of(client, project["id"])

    upload(client, project["id"], 1, "b.pdf", make_text_pdf())
    docs = wait_done(project["id"])
    assert len(docs) == 1 and docs[0]["id"] != first["id"] and docs[0]["file_name"] == "b.pdf"
    assert {p["key"] for p in params_of(client, project["id"])} == {"Contract number", "Client name"}
    assert not old_file.exists() and len(list(folder.iterdir())) == 1


def test_rescan_keeps_edits_and_does_not_duplicate_them(client, project, wait_done):
    pid = project["id"]
    upload(client, pid, 1, "a.docx", make_docx())
    doc = wait_done(pid)[0]
    params = params_of(client, pid)
    edited = next(p for p in params if p["key"] == "Số hợp đồng")
    renamed = next(p for p in params if p["key"] == "Bên A (Party A)")
    untouched = next(p for p in params if p["key"] == "Địa chỉ")
    client.patch(f"/api/params/{edited['id']}", json={"value": "FIXED BY USER"})
    client.patch(f"/api/params/{renamed['id']}", json={"key": "Customer"})
    manual = client.post(f"/api/projects/{pid}/params", json={"key": "Note", "value": "mine"}).json()

    assert client.post(f"/api/documents/{doc['id']}/rescan").json()["status"] == "queued"
    wait_done(pid)
    after = params_of(client, pid)
    by_id = {p["id"]: p for p in after}

    assert by_id[edited["id"]]["value"] == "FIXED BY USER" and by_id[edited["id"]]["edited"] is True
    assert by_id[renamed["id"]]["key"] == "Customer"
    assert manual["id"] in by_id
    assert untouched["id"] not in by_id  # the untouched automatic result was replaced by a fresh one
    keys = sorted(p["key"] for p in after)
    # exactly one of each: the edited/renamed fields were NOT re-added under their original scanned form
    assert keys == sorted(["Số hợp đồng", "Customer", "Địa chỉ", "Note"]), keys


def test_document_fields_file_and_text(client, project, wait_done):
    data = make_docx()
    upload(client, project["id"], 1, "a.docx", data)
    doc = wait_done(project["id"])[0]
    patched = client.patch(f"/api/documents/{doc['id']}", json={"title": " Main contract ", "doc_type": "Contract"}).json()
    assert patched["title"] == "Main contract" and patched["doc_type"] == "Contract"
    f = client.get(f"/api/documents/{doc['id']}/file")
    assert f.status_code == 200 and f.content == data
    assert "inline" in f.headers["content-disposition"]
    assert "Số hợp đồng: 01/2026/HĐDV" in client.get(f"/api/documents/{doc['id']}/text").json()["text"]


def test_delete_document_and_project_clean_up_files(client, wait_done):
    pid = client.post("/api/projects", json={"name": "Temp"}).json()["id"]
    upload(client, pid, 1, "a.docx", make_docx())
    doc = wait_done(pid)[0]
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get(f"/api/projects/{pid}").json()["documents"] == [] and params_of(client, pid) == []
    upload(client, pid, 2, "b.docx", make_docx())
    wait_done(pid)
    assert (FILES_DIR / str(pid)).exists()
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert not (FILES_DIR / str(pid)).exists()


# ---------- parameters ----------

def test_param_crud(client, project):
    pid = project["id"]
    p = client.post(f"/api/projects/{pid}/params", json={"key": " Tax code ", "value": "0101"}).json()
    assert p["key"] == "Tax code" and p["origin"] == "manual" and p["document_id"] is None
    assert client.post(f"/api/projects/{pid}/params", json={"key": "", "value": "x"}).status_code == 422
    u = client.patch(f"/api/params/{p['id']}", json={"value": "0102"}).json()
    assert u["value"] == "0102" and u["edited"] is True
    assert client.delete(f"/api/params/{p['id']}").status_code == 204
    assert client.patch(f"/api/params/{p['id']}", json={"value": "x"}).status_code == 404


def test_param_cannot_point_at_another_projects_document(client, project, wait_done):
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    upload(client, other, 1, "a.docx", make_docx())
    doc = wait_done(other)[0]
    r = client.post(f"/api/projects/{project['id']}/params", json={"key": "k", "document_id": doc["id"]})
    assert r.status_code == 400
    client.delete(f"/api/projects/{other}")


# ---------- upgrading a database made by the previous version ----------

def test_old_database_is_upgraded_in_place(tmp_path):
    import sqlite3

    con = sqlite3.connect(tmp_path / "fastdocs.db")
    con.executescript(
        """
        CREATE TABLE projects (id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, description TEXT NOT NULL,
            status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL);
        CREATE TABLE documents (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, slot INTEGER NOT NULL,
            title VARCHAR(200) NOT NULL, doc_type VARCHAR(80) NOT NULL, file_path VARCHAR(500) NOT NULL,
            ocr_text TEXT NOT NULL, created_at DATETIME NOT NULL);
        CREATE TABLE params (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, document_id INTEGER,
            key VARCHAR(120) NOT NULL, value TEXT NOT NULL, confidence FLOAT, source_box TEXT NOT NULL);
        INSERT INTO projects VALUES (1, 'Old project', 'kept', 'in_progress', '2026-11-01 10:00:00', '2026-11-02 10:00:00');
        INSERT INTO projects VALUES (2, 'Finished project', '', 'done', '2026-10-01 09:00:00', '2026-10-20 09:00:00');
        INSERT INTO projects VALUES (3, 'Never begun', '', 'not_started', '2026-11-05 09:00:00', '2026-11-05 09:00:00');
        INSERT INTO params VALUES (1, 1, NULL, 'Old key', 'old value', NULL, '');
        """
    )
    con.commit()
    con.close()
    script = textwrap.dedent(
        """
        from fastapi.testclient import TestClient
        from app.main import app
        c = TestClient(app, base_url="http://127.0.0.1:8765")
        p = c.get("/api/projects/1").json()
        assert p["name"] == "Old project" and p["status"] == "started", p              # in progress -> started
        assert p["started_at"] == "2026-11-01" and p["ended_at"] is None, p            # start date from when it was created
        done = c.get("/api/projects/2").json()
        assert done["status"] == "ended" and done["started_at"] == "2026-10-01" and done["ended_at"] == "2026-10-20", done
        assert c.get("/api/projects/3").json()["status"] == "started"                  # not started -> started
        prm = c.get("/api/projects/1/params").json()[0]
        assert prm["key"] == "Old key" and prm["edited"] is False and prm["origin"] == "manual" and prm["page"] == 1, prm
        assert c.post("/api/projects/1/params", json={"key": "New", "value": "v"}).status_code == 201
        # the columns added for WiWiPhotography exist on old projects, empty
        assert p["service_type"] == "" and p["invoice_number"] == "", p
        assert p["first_payment_at"] is None and p["second_payment_at"] is None, p
        patched = c.patch("/api/projects/1", json={"service_type": "Wedding", "invoice_number": "HD-07",
                                                   "first_payment_at": "2026-11-03"}).json()
        assert patched["service_type"] == "Wedding" and patched["first_payment_at"] == "2026-11-03", patched
        print("upgraded-ok")
        """
    )
    r = subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND, capture_output=True, text=True,
        env={**__import__("os").environ, "FASTDOCS_DATA_DIR": str(tmp_path)},
    )
    assert "upgraded-ok" in r.stdout, r.stdout + r.stderr


# ---------- changing a document while it is being read ----------

@pytest.fixture
def paused_ocr(monkeypatch):
    """An OCR engine that stops in the middle of a scan until the test lets it go on."""
    from .conftest import StubEngine

    reading, release = threading.Event(), threading.Event()

    class Paused(StubEngine):
        def read(self, pil):
            reading.set()
            release.wait(10)
            return super().read(pil)

    monkeypatch.setattr(extract, "get_engine", lambda: Paused())
    yield reading, release
    release.set()


@pytest.mark.parametrize("name,data", [("scan.pdf", make_scanned_pdf()), ("scan.png", make_png())], ids=["pdf", "picture"])
@pytest.mark.parametrize("action", ["delete", "replace", "delete project"])
def test_a_document_can_be_changed_while_it_is_being_read(client, wait_done, paused_ocr, name, data, action):
    """Windows refuses to delete a file that is still open, so reading must not keep it open."""
    reading, release = paused_ocr
    pid = client.post("/api/projects", json={"name": "Busy"}).json()["id"]
    doc = upload(client, pid, 1, name, data).json()
    assert reading.wait(10)
    stored = list((FILES_DIR / str(pid)).iterdir())

    if action == "delete":
        assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    elif action == "replace":
        assert upload(client, pid, 1, name, data).status_code == 201
    else:
        assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert not any(f.exists() for f in stored)  # really gone from the disk, not just forgotten

    release.set()
    if action == "replace":
        assert [d["status"] for d in wait_done(pid)] == ["done"]
    if action != "delete project":
        assert client.delete(f"/api/projects/{pid}").status_code == 204


# ---------- files that cannot be read, or that are unusual ----------

@pytest.mark.parametrize(
    "name,data",
    [("empty.pdf", b""), ("broken.pdf", b"%PDF-1.4 nonsense"), ("broken.png", b"not a picture"), ("old.docx", b"\xd0\xcf\x11\xe0")],
    ids=["empty", "pdf", "picture", "old-word"],
)
def test_a_file_that_cannot_be_opened_says_so_in_plain_words(client, project, wait_done, name, data):
    assert upload(client, project["id"], 1, name, data).status_code == 201
    doc = wait_done(project["id"])[0]
    assert doc["status"] == "failed" and doc["error"] == jobs.DAMAGED


def test_a_password_protected_pdf_is_named_as_such():
    class PdfiumError(Exception):
        pass

    message = jobs.friendly_error(PdfiumError("Failed to load document (PDFium: Incorrect password error)."))
    assert "password" in message and "PDFium" not in message


def test_a_very_long_file_name_keeps_its_ending(client, project, wait_done):
    name = "Hợp đồng chụp ảnh cưới " * 14 + ".docx"
    assert upload(client, project["id"], 1, name, make_docx()).status_code == 201
    doc = wait_done(project["id"])[0]
    assert doc["status"] == "done" and doc["file_name"].endswith(".docx") and len(doc["file_name"]) <= 150


def test_huge_pages_and_pictures_are_read_at_a_smaller_size():
    a4, a0 = (595, 842), (2384, 3370)  # points
    assert extract.render_scale(*a4) == extract.PDF_DPI / 72
    scale = extract.render_scale(*a0)
    assert scale < extract.PDF_DPI / 72 and a0[0] * a0[1] * scale**2 <= extract.MAX_PIXELS * 1.001

    small = Image.new("L", (400, 300))
    assert extract.fit_pixels(small) is small
    wide = extract.fit_pixels(Image.new("1", (12_000, 6_000)))
    assert wide.width * wide.height <= extract.MAX_PIXELS and abs(wide.width / wide.height - 2) < 0.01


def test_a_document_that_keeps_stopping_the_app_is_given_up_after_two_tries(client, project, wait_done, monkeypatch):
    upload(client, project["id"], 1, "a.docx", make_docx())
    doc_id = wait_done(project["id"])[0]["id"]
    started = []
    monkeypatch.setattr(jobs, "enqueue", started.append)  # the app "closes" before the scan runs

    def left_behind(status, error):
        with SessionLocal() as db:
            d = db.get(models.Document, doc_id)
            d.status, d.error = status, error
            db.commit()

    def state():
        d = client.get(f"/api/projects/{project['id']}").json()["documents"][0]
        return d["status"], d["error"]

    left_behind("queued", "")  # never begun: just waits its turn again
    jobs.requeue_unfinished()
    assert started == [doc_id] and state() == ("queued", "")

    left_behind("processing", "")  # the app went away while reading it: one more try
    jobs.requeue_unfinished()
    assert started == [doc_id] * 2 and state() == ("queued", jobs.SECOND_TRY)

    left_behind("processing", jobs.SECOND_TRY)  # and again
    jobs.requeue_unfinished()
    assert started == [doc_id] * 2 and state() == ("failed", jobs.INTERRUPTED)


def test_the_second_try_note_is_gone_once_the_scan_works(client, project, wait_done):
    upload(client, project["id"], 1, "a.docx", make_docx())
    doc_id = wait_done(project["id"])[0]["id"]
    with SessionLocal() as db:
        db.get(models.Document, doc_id).error = jobs.SECOND_TRY
        db.commit()
    jobs.process_document(doc_id)
    doc = client.get(f"/api/projects/{project['id']}").json()["documents"][0]
    assert (doc["status"], doc["error"]) == ("done", "")
