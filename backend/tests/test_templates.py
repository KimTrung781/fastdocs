import io
import unicodedata
from urllib.parse import unquote

import pytest
from docx import Document as Docx

from app.db import FILES_DIR
from tests.test_documents import make_png, make_text_pdf


def make_contract() -> bytes:
    d = Docx()
    # a label whose value is split across two formatting runs (first plain, second bold)
    p = d.add_paragraph()
    p.add_run("Số hợp đồng: ")
    p.add_run("01/2026/")
    p.add_run("HĐDV").bold = True
    d.add_paragraph("This is a sentence without any label in it.")
    p = d.add_paragraph()
    p.add_run("Bên A là ")
    p.add_run("Công ty Alpha").bold = True
    p.add_run(" và Công ty Alpha cam kết.")
    t = d.add_table(rows=3, cols=2)
    rows = [("Bên B (Party B):", "Công ty Cổ phần Beta"), ("Địa chỉ", "12 Phố Huế, Hà Nội"), ("Địa chỉ", "34 Láng Hạ, Hà Nội")]
    for r, (a, b) in zip(t.rows, rows):
        r.cells[0].text, r.cells[1].text = a, b
    d.add_paragraph("Từ 01/01/2026 đến 31/12/2026.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


PARA = "Bên A là Công ty Alpha và Công ty Alpha cam kết."
NEEDLE = "Công ty Alpha"
FIRST = PARA.index(NEEDLE)
SECOND = PARA.index(NEEDLE, FIRST + 1)


def create(client, data, name="Hợp đồng mẫu", filename="mau.docx"):
    return client.post(
        "/api/templates", data={"name": name}, files={"file": (filename, data, "application/octet-stream")}
    )


@pytest.fixture
def template(client):
    r = create(client, make_contract())
    assert r.status_code == 201, r.text
    yield r.json()
    client.delete(f"/api/templates/{r.json()['id']}")


def fields_by_name(tpl):
    return {f["name"]: f for f in tpl["fields"]}


def para_index(client, tid, startswith):
    return next(p for p in client.get(f"/api/templates/{tid}/preview").json() if p["text"].startswith(startswith))["index"]


def generated(client, tid, values, filename=""):
    r = client.post(f"/api/templates/{tid}/generate", json={"values": values, "filename": filename})
    assert r.status_code == 200, r.text
    return r, Docx(io.BytesIO(r.content))


def all_text(doc):
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        parts += [c.text for row in t.rows for c in row.cells]
    return "\n".join(parts)


# ---------- creating from a Word file ----------

def test_fields_are_suggested_from_labels_and_table_rows(client, template):
    f = fields_by_name(template)
    assert set(f) == {"Số hợp đồng", "Bên B (Party B)", "Địa chỉ", "Địa chỉ (2)"}  # duplicate label made unique
    assert f["Số hợp đồng"]["sample_value"] == "01/2026/HĐDV"
    assert f["Bên B (Party B)"]["sample_value"] == "Công ty Cổ phần Beta"
    assert f["Địa chỉ"]["sample_value"] == "12 Phố Huế, Hà Nội" and f["Địa chỉ (2)"]["sample_value"] == "34 Láng Hạ, Hà Nội"
    assert template["source_kind"] == "docx" and template["field_count"] == 4
    assert [x["position"] for x in template["fields"]] == [0, 1, 2, 3]


def test_preview_matches_spot_offsets(client, template):
    pv = client.get(f"/api/templates/{template['id']}/preview").json()
    for f in template["fields"]:
        for sp in f["spots"]:
            assert pv[sp["p"]]["text"][sp["s"]:sp["e"]] == f["sample_value"]
    assert any(p["in_table"] for p in pv) and not pv[0]["in_table"]


# ---------- filling ----------

def test_generate_replaces_value_split_across_runs(client, template):
    f = fields_by_name(template)
    r, doc = generated(client, template["id"], {str(f["Số hợp đồng"]["id"]): "09/2027/ABC"})
    para = next(p for p in doc.paragraphs if p.text.startswith("Số hợp đồng"))
    assert para.text == "Số hợp đồng: 09/2027/ABC"
    assert "01/2026/HĐDV" not in all_text(doc) and "HĐDV" not in all_text(doc)
    assert para.runs[0].text == "Số hợp đồng: "  # the label is untouched


def test_generate_keeps_formatting_of_the_replaced_run(client, template):
    pid = para_index(client, template["id"], "Bên A là")
    r = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Bên A", "p": pid, "start": FIRST, "end": FIRST + len(NEEDLE), "scope": "one"})
    assert r.status_code == 201
    f = fields_by_name(r.json())["Bên A"]
    assert f["sample_value"] == "Công ty Alpha"
    _, doc = generated(client, template["id"], {str(f["id"]): "Công ty Gamma"})
    para = next(p for p in doc.paragraphs if p.text.startswith("Bên A là"))
    assert para.text == "Bên A là Công ty Gamma và Công ty Alpha cam kết."  # scope "one": other place untouched
    bold_text = "".join(run.text for run in para.runs if run.bold)
    assert bold_text == "Công ty Gamma"


def test_unfilled_fields_are_blanked_not_kept(client, template):
    f = fields_by_name(template)
    _, doc = generated(client, template["id"], {str(f["Bên B (Party B)"]["id"]): "Công ty Delta"})
    text = all_text(doc)
    assert "Công ty Delta" in text
    assert "Phố Huế" not in text and "Láng Hạ" not in text and "01/2026/HĐDV" not in text  # nothing left from the sample


def test_filename_header_is_sanitized_and_unicode_safe(client, template):
    r, _ = generated(client, template["id"], {}, filename='Hợp đồng: Alpha/Beta?')
    disp = r.headers["content-disposition"]
    assert disp.startswith("attachment;") and "filename*=UTF-8''" in disp
    name = unquote(disp.split("filename*=UTF-8''")[1])
    assert name == "Hợp đồng Alpha Beta.docx"
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")


# ---------- making fields from selected text ----------

def test_same_text_everywhere_or_just_here(client, template):
    pid = para_index(client, template["id"], "Bên A là")
    one = client.post(f"/api/templates/{template['id']}/fields", json={"name": "X", "p": pid, "start": FIRST, "end": FIRST + len(NEEDLE), "scope": "one"}).json()
    assert len(fields_by_name(one)["X"]["spots"]) == 1
    client.delete(f"/api/template-fields/{fields_by_name(one)['X']['id']}")
    every = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Công ty", "p": pid, "start": FIRST, "end": FIRST + len(NEEDLE), "scope": "all"}).json()
    assert len(fields_by_name(every)["Công ty"]["spots"]) == 2  # both "Công ty Alpha" mentions
    _, doc = generated(client, template["id"], {str(fields_by_name(every)["Công ty"]["id"]): "Beta Co"})
    assert next(p for p in doc.paragraphs if p.text.startswith("Bên A là")).text == "Bên A là Beta Co và Beta Co cam kết."


def test_two_fields_in_one_paragraph_with_different_lengths(client, template):
    pid = para_index(client, template["id"], "Từ 01/01/2026")
    text = "Từ 01/01/2026 đến 31/12/2026."
    a = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Từ ngày", "p": pid, "start": text.index("01/01"), "end": text.index("01/01") + 10}).json()
    b = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Đến ngày", "p": pid, "start": text.index("31/12"), "end": text.index("31/12") + 10}).json()
    fa, fb = fields_by_name(a)["Từ ngày"], fields_by_name(b)["Đến ngày"]
    _, doc = generated(client, template["id"], {str(fa["id"]): "1/3/2027", str(fb["id"]): "30 tháng 11 năm 2027 (gia hạn)"})
    assert next(p for p in doc.paragraphs if p.text.startswith("Từ ")).text == "Từ 1/3/2027 đến 30 tháng 11 năm 2027 (gia hạn)."


def test_selection_is_trimmed_and_validated(client, template):
    pid = para_index(client, template["id"], "Bên A là")
    url = f"/api/templates/{template['id']}/fields"
    padded = client.post(url, json={"name": "Trimmed", "p": pid, "start": FIRST - 1, "end": FIRST + len(NEEDLE) + 1, "scope": "one"}).json()
    f = fields_by_name(padded)["Trimmed"]
    assert f["sample_value"] == NEEDLE  # the spaces around the selection are dropped
    assert (f["spots"][0]["s"], f["spots"][0]["e"]) == (FIRST, FIRST + len(NEEDLE))
    space = PARA.index(" và ")
    assert client.post(url, json={"name": "Blank", "p": pid, "start": space, "end": space + 1}).status_code == 400
    assert client.post(url, json={"name": "Nowhere", "p": 9999, "start": 0, "end": 3}).status_code == 400


def test_overlapping_selection_is_rejected(client, template):
    f = fields_by_name(template)["Số hợp đồng"]
    sp = f["spots"][0]
    r = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Overlap", "p": sp["p"], "start": sp["s"] + 2, "end": sp["e"] - 1})
    assert r.status_code == 409


def test_same_name_adds_a_place_to_the_existing_field(client, template):
    pid = para_index(client, template["id"], "Bên A là")
    first = client.post(f"/api/templates/{template['id']}/fields", json={"name": "Công ty", "p": pid, "start": FIRST, "end": FIRST + len(NEEDLE), "scope": "one"}).json()
    nfd = unicodedata.normalize("NFD", "công ty")  # same name typed in another Unicode form and case
    second = client.post(f"/api/templates/{template['id']}/fields", json={"name": nfd, "p": pid, "start": SECOND, "end": SECOND + len(NEEDLE), "scope": "one"}).json()
    assert second["field_count"] == first["field_count"]  # no new field
    assert len(fields_by_name(second)["Công ty"]["spots"]) == 2


def test_rename_and_delete_field(client, template):
    f = fields_by_name(template)
    a, b = f["Địa chỉ"], f["Địa chỉ (2)"]
    assert client.patch(f"/api/template-fields/{b['id']}", json={"name": "địa chỉ"}).status_code == 409  # taken, ignoring case
    renamed = client.patch(f"/api/template-fields/{b['id']}", json={"name": "Địa chỉ bên B"}).json()
    assert "Địa chỉ bên B" in fields_by_name(renamed)
    after = client.delete(f"/api/template-fields/{a['id']}").json()
    assert "Địa chỉ" not in fields_by_name(after) and [x["position"] for x in after["fields"]] == list(range(after["field_count"]))
    _, doc = generated(client, template["id"], {})
    assert "12 Phố Huế" in all_text(doc)  # a deleted field is just ordinary text again


# ---------- other sources ----------

def test_pdf_with_text_becomes_a_plain_word_template(client):
    r = create(client, make_text_pdf(), filename="c.pdf")
    assert r.status_code == 201
    tpl = r.json()
    assert tpl["source_kind"] == "pdf" and set(fields_by_name(tpl)) == {"Contract number", "Client name"}
    _, doc = generated(client, tpl["id"], {str(fields_by_name(tpl)["Client name"]["id"]): "Zeta Ltd"})
    assert "Client name: Zeta Ltd" in all_text(doc)
    client.delete(f"/api/templates/{tpl['id']}")


def test_scan_becomes_a_template_via_ocr(client, stub_ocr):
    r = create(client, make_png(), filename="scan.png")
    assert r.status_code == 201, r.text
    tpl = r.json()
    assert tpl["source_kind"] == "image" and "Số hợp đồng" in fields_by_name(tpl)
    client.delete(f"/api/templates/{tpl['id']}")


def test_scan_without_ocr_packages_gives_a_clear_error(client, no_ocr_packages):
    r = create(client, make_png(), filename="scan.png")
    assert r.status_code == 422 and "OCR packages" in r.json()["detail"]
    assert all(t["source_name"] != "scan.png" for t in client.get("/api/templates").json())  # nothing half-created


def test_rejects_bad_uploads(client):
    assert create(client, b"not a zip", filename="x.docx").status_code == 400
    assert create(client, b"x", filename="x.exe").status_code == 400
    assert client.post("/api/templates", data={"name": "  "}, files={"file": ("a.docx", make_contract(), "x")}).status_code == 400


def test_delete_template_removes_its_file(client):
    tpl = create(client, make_contract()).json()
    stored = FILES_DIR / "templates" / f"{tpl['id']}.docx"
    assert stored.exists()
    assert client.delete(f"/api/templates/{tpl['id']}").status_code == 204
    assert not stored.exists() and client.get(f"/api/templates/{tpl['id']}").status_code == 404


def test_template_name_and_description_can_be_edited(client, template):
    r = client.patch(f"/api/templates/{template['id']}", json={"name": " Mẫu mới ", "description": "dùng cho khách"}).json()
    assert r["name"] == "Mẫu mới" and r["description"] == "dùng cho khách"
    assert [t["name"] for t in client.get("/api/templates").json()][0] == "Mẫu mới"


def test_hidden_characters_in_a_value_do_not_break_the_word_file():
    import io as _io

    from docx import Document as _Document

    from app import docx_tools

    data = docx_tools.docx_from_lines(["Name: \x02Al\ufffepha\x0c"])
    assert _Document(_io.BytesIO(data)).paragraphs[0].text == "Name: Alpha"
