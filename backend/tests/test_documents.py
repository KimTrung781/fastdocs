import io
import subprocess
import sys
import textwrap
import threading
from array import array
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
    [("broken.pdf", b"%PDF-1.4 nonsense"), ("broken.png", b"not a picture"), ("broken.heic", b"not a picture"), ("old.docx", b"\xd0\xcf\x11\xe0")],
    ids=["pdf", "picture", "iphone-photo", "old-word"],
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


def test_an_empty_file_is_refused_with_the_likely_reason(client, project):
    r = upload(client, project["id"], 1, "Hợp đồng.pdf", b"")
    assert r.status_code == 400 and "empty" in r.json()["detail"] and "Google Drive" in r.json()["detail"]
    assert client.get(f"/api/projects/{project['id']}").json()["documents"] == []
    assert list((FILES_DIR / str(project["id"])).glob("*")) == []


def test_a_file_that_is_too_large_is_refused_and_not_kept(client, project, monkeypatch):
    from app import documents

    monkeypatch.setattr(documents, "MAX_UPLOAD_BYTES", 2 * 1024 * 1024)
    r = upload(client, project["id"], 1, "to.pdf", b"x" * (2 * 1024 * 1024 + 1))
    assert r.status_code == 413 and "larger than 2 MB" in r.json()["detail"]
    assert list((FILES_DIR / str(project["id"])).glob("*")) == []


@pytest.mark.parametrize("name,hint", [("cu.doc", "Save As"), ("bang.xlsx", ".xlsx"), ("khong duoi", "no ending")])
def test_other_kinds_of_files_are_refused_with_advice(client, project, name, hint):
    r = upload(client, project["id"], 1, name, b"x")
    assert r.status_code == 400 and hint in r.json()["detail"]


# ---------- pictures as scanners and phones save them ----------

class Watching:
    """Stands in for the OCR and keeps the pictures it is given."""

    def __init__(self):
        self.pictures = []

    def read(self, picture):
        self.pictures.append(picture.copy())
        return []


@pytest.fixture
def watching(monkeypatch):
    engine = Watching()
    monkeypatch.setattr(extract, "get_engine", lambda: engine)
    return engine


def saved(picture, kind, **options) -> bytes:
    buf = io.BytesIO()
    picture.save(buf, kind, **options)
    return buf.getvalue()


def read_back(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    return extract.extract_document(tmp_path / name)


def test_every_page_of_a_scanned_tif_is_read(tmp_path, watching):
    pages = [Image.new("RGB", (40, 30), color) for color in ("white", "#eeeeee", "#dddddd")]
    got = read_back(tmp_path, "3 trang.tif", saved(pages[0], "TIFF", save_all=True, append_images=pages[1:]))
    assert got.pages == 3 and [p.getpixel((5, 5))[0] for p in watching.pictures] == [255, 0xEE, 0xDD]


def test_the_small_preview_inside_a_tif_is_not_a_page(tmp_path, watching):
    from PIL import TiffImagePlugin

    preview = Image.new("RGB", (8, 6), "white")
    tags = TiffImagePlugin.ImageFileDirectory_v2()
    tags[254] = 1  # "a smaller copy of another picture in this file"
    preview.encoderinfo = {"tiffinfo": tags}
    data = saved(Image.new("RGB", (40, 30), "white"), "TIFF", save_all=True, append_images=[preview])
    assert read_back(tmp_path, "photo.tif", data).pages == 1 and watching.pictures[0].size == (40, 30)


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
def test_black_text_on_a_see_through_background_stays_readable(tmp_path, watching, mode):
    picture = Image.new("RGBA", (40, 30), (0, 0, 0, 0))
    picture.paste((0, 0, 0, 255), (10, 10, 20, 20))
    read_back(tmp_path, "logo.png", saved(picture.convert(mode), "PNG"))
    seen = watching.pictures[0]
    assert seen.mode == "RGB" and seen.getpixel((1, 1)) == (255, 255, 255) and seen.getpixel((15, 15)) == (0, 0, 0)


@pytest.mark.parametrize("white,dark", [(65535, 3000), (4095, 200)], ids=["16 bits", "12 bits"])
def test_scans_with_more_than_8_bits_per_dot_are_not_washed_out(tmp_path, watching, white, dark):
    dots = array("H", [dark if 10 <= x < 20 and 10 <= y < 20 else white for y in range(30) for x in range(40)])
    if sys.byteorder == "big":
        dots.byteswap()
    picture = Image.frombytes("I;16", (40, 30), dots.tobytes())
    for name, kind in (("scan.tif", "TIFF"), ("scan.png", "PNG")):
        watching.pictures.clear()
        read_back(tmp_path, name, saved(picture, kind))
        assert watching.pictures[0].getpixel((1, 1))[0] > 250 and watching.pictures[0].getpixel((15, 15))[0] < 30


def test_a_photo_taken_sideways_is_turned_upright(tmp_path, watching):
    exif = Image.Exif()
    exif[0x0112] = 6  # the phone was held upright, the sensor lies on its side
    read_back(tmp_path, "photo.jpg", saved(Image.new("RGB", (40, 30), "white"), "JPEG", exif=exif))
    assert watching.pictures[0].size == (30, 40)


def test_iphone_photos_are_read(tmp_path, watching):
    heif = pytest.importorskip("pillow_heif", reason="only this package can make such a photo for the test")
    photo = heif.from_pillow(Image.new("RGB", (64, 48), "#336699"))
    photo.save(tmp_path / "IMG_0001.HEIC", quality=90)
    got = extract.extract_document(tmp_path / "IMG_0001.HEIC")
    assert got.pages == 1 and watching.pictures[0].size == (64, 48)
    assert abs(watching.pictures[0].getpixel((30, 20))[2] - 0x99) < 12


def test_a_picture_that_was_copied_only_halfway_says_so(client, project, wait_done, watching):
    noise = Image.effect_noise((200, 200), 80).convert("RGB")
    data = saved(noise, "JPEG")
    assert upload(client, project["id"], 1, "nua chung.jpg", data[: len(data) // 2]).status_code == 201
    doc = wait_done(project["id"])[0]
    assert doc["status"] == "failed" and "missing" in doc["error"] and "Error" not in doc["error"]


def test_invisible_marks_and_split_letters_in_a_pdf_are_tidied(monkeypatch):
    assert extract._visible("nghe\u0323\u0302 thu\u00ad\u0002\ufffe") == "nghệ thu"


# ---------- PDFs that somebody filled in ----------

def make_filled_in_form() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 750, "Customer name:")
    c.drawString(72, 700, "Phone:")
    c.drawString(72, 650, "Please fill in both boxes and send this form back to us.")
    c.acroForm.textfield(name="n", value="Nguyen Van A", x=180, y=742, width=200, height=20)
    c.acroForm.textfield(name="p", value="0905 123 456", x=180, y=692, width=200, height=20)
    c.save()
    return buf.getvalue()


def make_pdf_with_a_text_note() -> bytes:
    """Text put on top of a page, as "Fill & Sign" or the Mac's Preview does. Written out by hand: no library here can."""
    def stream(head: str, content: str) -> str:
        return f"<< {head} /Length {len(content)} >>\nstream\n{content}\nendstream"

    fonts = "/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >>"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] {fonts} /Contents 4 0 R /Annots [5 0 R] >>",
        stream("", "BT /F1 12 Tf 72 700 Td (Customer name:) Tj 0 -40 Td (Thank you for choosing our studio.) Tj ET"),
        "<< /Type /Annot /Subtype /FreeText /Rect [180 695 380 715] /Contents (Tran Thi B) /DA (/F1 12 Tf) /F 4 /AP << /N 6 0 R >> >>",
        stream(f"/Type /XObject /Subtype /Form /BBox [0 0 200 20] {fonts}", "BT /F1 12 Tf 2 5 Td (Tran Thi B) Tj ET"),
    ]
    data, places = "%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{at:010} 00000 n \n" for at in places)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF\n"
    return data.encode("latin-1")


@pytest.mark.parametrize("make,pairs", [
    (make_filled_in_form, [("Customer name", "Nguyen Van A"), ("Phone", "0905 123 456")]),
    (make_pdf_with_a_text_note, [("Customer name", "Tran Thi B")]),
], ids=["form", "text on top"])
def test_what_a_customer_filled_in_is_read_with_its_label(tmp_path, make, pairs):
    got = read_back(tmp_path, "form.pdf", make())
    assert got.engine == "pdf-text" and [(p["key"], p["value"]) for p in got.params] == pairs


def test_what_was_filled_in_on_a_scanned_page_is_in_the_picture_for_the_ocr(tmp_path):
    (tmp_path / "form.pdf").write_bytes(make_filled_in_form())
    page = next(extract._page_images(tmp_path / "form.pdf"))
    dot = page.width / 595.27  # one point
    box = page.crop([int(v * dot) for v in (182, 842 - 760, 378, 842 - 744)])
    assert box.convert("L").getextrema()[0] < 100


# ---------- when several things happen at once ----------

def test_a_new_document_never_shows_what_was_read_from_a_removed_one(client, wait_done, monkeypatch):
    """SQLite gives a new document the number of the one that was just deleted."""
    first_is_read, go_on = threading.Event(), threading.Event()
    seen = []

    class Engine:
        def read(self, _picture):
            if not first_is_read.is_set():
                first_is_read.set()
                assert go_on.wait(10)
                return [{"text": "Khách cũ: Nguyễn Một", "score": 0.9, "box": [0, 0, 100, 30], "rotated": False}]
            seen.append([p["key"] for p in params_of(client, pid)] + [client.get(f"/api/documents/{new['id']}/text").json()["text"]])
            return [{"text": "Khách mới: Trần Hai", "score": 0.9, "box": [0, 0, 100, 30], "rotated": False}]

    monkeypatch.setattr(extract, "get_engine", lambda: Engine())
    pid = client.post("/api/projects", json={"name": "A"}).json()["id"]
    try:
        old = upload(client, pid, 1, "cu.png", make_png()).json()
        assert first_is_read.wait(10)
        client.delete(f"/api/documents/{old['id']}")
        new = upload(client, pid, 1, "moi.png", make_png()).json()
        assert new["id"] == old["id"]
        go_on.set()
        doc = wait_done(pid)[0]
        assert doc["status"] == "done" and seen == [[""]]  # nothing of the old one while the new one was waiting
        assert [(p["key"], p["value"]) for p in params_of(client, pid)] == [("Khách mới", "Trần Hai")]
    finally:
        go_on.set()
        client.delete(f"/api/projects/{pid}")


def test_a_long_scan_that_was_removed_does_not_keep_the_next_one_waiting(client, wait_done, monkeypatch):
    on_page_one, go_on, pages = threading.Event(), threading.Event(), []

    class Engine:
        def read(self, picture):
            pages.append(picture.size)
            on_page_one.set()
            assert go_on.wait(10)
            return []

    monkeypatch.setattr(extract, "get_engine", lambda: Engine())
    pid = client.post("/api/projects", json={"name": "A"}).json()["id"]
    try:
        doc = upload(client, pid, 1, "200 trang.pdf", make_scanned_pdf(5)).json()
        assert on_page_one.wait(10)
        client.delete(f"/api/documents/{doc['id']}")
        upload(client, pid, 1, "ngan.png", make_png())
        go_on.set()
        assert wait_done(pid)[0]["status"] == "done"
        assert len(pages) == 2 and pages[1] == (300, 200)  # page 1 of the long one, then the next document
    finally:
        go_on.set()
        client.delete(f"/api/projects/{pid}")


def test_a_result_that_cannot_be_saved_ends_as_failed_not_as_reading_forever(client, project, wait_done, monkeypatch):
    half = extract.Extracted(["nửa ký tự \ud83d"], [], "ocr", 1)
    monkeypatch.setattr(extract, "extract_document", lambda *_: half)
    upload(client, project["id"], 1, "a.png", make_png())
    assert wait_done(project["id"])[0]["status"] == "failed"


def test_two_files_sent_to_one_place_at_once_leave_one_document(client, project, wait_done):
    senders = [threading.Thread(target=upload, args=(client, project["id"], 1, f"{i}.docx", make_docx())) for i in range(6)]
    [t.start() for t in senders]
    [t.join() for t in senders]
    assert len(wait_done(project["id"])) == 1
    assert len(list((FILES_DIR / str(project["id"])).glob("*"))) == 1


def test_a_full_disk_is_named_and_leaves_no_half_file(client, project, monkeypatch):
    import errno

    from app import documents

    real_open = open

    def full(path, mode="r", *args, **kwargs):
        handle = real_open(path, mode, *args, **kwargs)
        if "w" in mode:
            class Full:
                def __enter__(self):
                    return self

                def __exit__(self, *_):
                    handle.close()

                def write(self, _data):
                    raise OSError(errno.ENOSPC, "No space left on device")

            return Full()
        return handle

    monkeypatch.setattr(documents, "open", full, raising=False)
    r = upload(client, project["id"], 1, "a.png", make_png())
    assert r.status_code == 507 and "disk is full" in r.json()["detail"]
    assert list((FILES_DIR / str(project["id"])).glob("*")) == []


@pytest.mark.parametrize("name", ["", "   "])
def test_a_parameter_needs_a_name(client, project, name):
    assert client.post(f"/api/projects/{project['id']}/params", json={"key": name, "value": "x"}).status_code == 422
    p = client.post(f"/api/projects/{project['id']}/params", json={"key": " Tên ", "value": "x"}).json()
    assert p["key"] == "Tên"
    assert client.patch(f"/api/params/{p['id']}", json={"key": name}).status_code == 422
