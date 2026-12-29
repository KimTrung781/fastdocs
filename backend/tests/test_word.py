"""Word files as people really make them: merged cells, links, tracked changes, content controls, automatic dates."""
import io
import json

import pytest
from docx import Document as Docx
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from app import docx_tools, models, word
from app.db import FILES_DIR, SessionLocal
from app.extract import label_values, read_docx
from app.template_upgrade import upgrade_templates
from tests.test_templates import all_text, create, fields_by_name, generated

W = nsdecls("w", "r")


def save(doc) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def add_xml(doc, xml: str, at: int | None = None):
    element = parse_xml(xml)
    body = doc.element.body
    body.insert(len(body) - 1 if at is None else at, element)  # the last element is the page setup
    return element


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


@pytest.fixture
def make_template(client):
    made = []

    def make(doc):
        r = create(client, save(doc))
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()

    yield make
    for tid in made:
        client.delete(f"/api/templates/{tid}")


def add_field(client, tid, name, paragraph, needle, scope="all", nth=0):
    text = next(p["text"] for p in client.get(f"/api/templates/{tid}/preview").json() if p["index"] == paragraph)
    start = -1
    for _ in range(nth + 1):
        start = text.index(needle, start + 1)
    return client.post(
        f"/api/templates/{tid}/fields",
        json={"name": name, "p": paragraph, "start": start, "end": start + len(needle), "scope": scope},
    )


# ---------- merged cells ----------

def merged_table():
    d = Docx()
    t = d.add_table(rows=3, cols=2)
    t.cell(0, 0).merge(t.cell(2, 0)).text = "Khách hàng: ABC"
    for i in range(3):
        t.cell(i, 1).text = f"dòng {i}"
    d.add_paragraph("Ngày ký: 01/01/2026")
    return d


def test_a_cell_merged_over_several_rows_is_filled_in_once(client, make_template):
    t = make_template(merged_table())
    texts = [p["text"] for p in client.get(f"/api/templates/{t['id']}/preview").json()]
    assert texts.count("Khách hàng: ABC") == 1
    field = fields_by_name(t)["Khách hàng"]
    assert field["sample_value"] == "ABC" and len(field["spots"]) == 1
    _, doc = generated(client, t["id"], {str(field["id"]): "Nguyễn Thị Mai"})
    assert doc.tables[0].cell(0, 0).text == "Khách hàng: Nguyễn Thị Mai"  # was "…Nguyễn Thị Maiyễn Thị Maiyễn Thị Mai"


def test_a_label_merged_over_several_rows_names_each_of_its_values(make_template):
    d = Docx()
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).merge(t.cell(1, 0)).text = "Dịch vụ"
    t.cell(0, 1).text, t.cell(1, 1).text = "Chụp ảnh", "Quay phim"
    assert {f["name"]: f["sample_value"] for f in make_template(d)["fields"]} == {"Dịch vụ": "Chụp ảnh", "Dịch vụ (2)": "Quay phim"}


def test_two_columns_that_are_texts_of_their_own_are_not_a_label_and_its_value(make_template, tmp_path):
    d = Docx()
    t = d.add_table(rows=1, cols=2)
    for cell, who in zip(t.rows[0].cells, ("Ông An", "Bà Bình")):
        cell.text = f"Đại diện: {who}"
        cell.add_paragraph("Chức vụ: Giám đốc")
    names = [f["name"] for f in make_template(d)["fields"]]
    assert names == ["Đại diện", "Chức vụ", "Đại diện (2)", "Chức vụ (2)"]
    (tmp_path / "a.docx").write_bytes(save(d))
    params = [(p["key"], p["value"]) for p in read_docx(tmp_path / "a.docx").params]
    assert params == [("Đại diện", "Ông An"), ("Chức vụ", "Giám đốc"), ("Đại diện", "Bà Bình")]


def test_irregular_tables_can_still_be_read(client, make_template, tmp_path):
    """A merge that "continues" nothing, and rows with fewer cells than columns: Word opens these without a word."""
    d = Docx()
    add_xml(d, f'''<w:tbl {W}><w:tblPr/><w:tblGrid><w:gridCol w:w="100"/><w:gridCol w:w="100"/></w:tblGrid>
        <w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p>{run("Tên: X")}</w:p></w:tc></w:tr>
        <w:tr><w:trPr><w:gridBefore w:val="1"/></w:trPr><w:tc><w:p>{run("Lẻ: Y")}</w:p></w:tc></w:tr></w:tbl>''')
    (tmp_path / "a.docx").write_bytes(save(d))
    assert [(p["key"], p["value"]) for p in read_docx(tmp_path / "a.docx").params] == [("Tên", "X"), ("Lẻ", "Y")]
    assert set(fields_by_name(make_template(d))) == {"Tên", "Lẻ"}


# ---------- text that python-docx passes over ----------

def with_email_link():
    d = Docx()
    rid = d.part.relate_to("mailto:cu@example.com", RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    add_xml(d, f'<w:p {W}>{run("Email: ")}<w:hyperlink r:id="{rid}">{run("cu@example.com")}</w:hyperlink>{run(" (chính)")}</w:p>')
    return d


def test_an_email_address_that_is_a_link_can_be_filled_in(client, make_template):
    t = make_template(with_email_link())
    field = fields_by_name(t)["Email"]
    assert field["sample_value"] == "cu@example.com (chính)"
    _, doc = generated(client, t["id"], {str(field["id"]): "moi@example.com"})
    assert all_text(doc) == "Email: moi@example.com"
    assert not doc.element.body.findall(f".//{qn('w:hyperlink')}")  # or a click would still write to the old address


def test_a_link_stays_a_link_when_its_text_does_not_change(client, make_template):
    t = make_template(with_email_link())
    field = fields_by_name(t)["Email"]
    _, doc = generated(client, t["id"], {str(field["id"]): field["sample_value"]})
    assert doc.element.body.findall(f".//{qn('w:hyperlink')}")


def test_text_in_controls_smart_tags_and_tracked_changes_is_read(tmp_path):
    d = Docx()
    add_xml(d, f'<w:sdt {W}><w:sdtContent><w:p>{run("Trong khung: A")}</w:p></w:sdtContent></w:sdt>')
    add_xml(d, f'<w:p {W}>{run("Địa điểm: ")}<w:smartTag w:uri="u" w:element="place">{run("Đà Nẵng")}</w:smartTag></w:p>')
    add_xml(d, f'''<w:p {W}>{run("Giá: ")}<w:del w:id="1" w:author="a"><w:r><w:delText>5 triệu</w:delText></w:r></w:del>
        <w:ins w:id="2" w:author="a">{run("8 triệu")}</w:ins></w:p>''')
    outer = d.add_table(rows=1, cols=1)
    inner = outer.cell(0, 0).add_table(rows=1, cols=2)
    inner.cell(0, 0).text, inner.cell(0, 1).text = "Mã khách", "KH-01"
    (tmp_path / "a.docx").write_bytes(save(d))
    got = read_docx(tmp_path / "a.docx")
    assert [(p["key"], p["value"]) for p in got.params] == [
        ("Trong khung", "A"), ("Địa điểm", "Đà Nẵng"), ("Giá", "8 triệu"), ("Mã khách", "KH-01"),
    ]
    assert "Mã khách | KH-01" in got.lines


def test_a_filled_in_control_is_no_longer_a_hint_or_a_copy_of_something_else(client, make_template):
    d = Docx()
    add_xml(d, f'''<w:p {W}>{run("Tên: ")}<w:sdt><w:sdtPr><w:showingPlcHdr/><w:dataBinding w:xpath="/a" w:storeItemID="{{1}}"/></w:sdtPr>
        <w:sdtContent>{run("Bấm để nhập")}</w:sdtContent></w:sdt></w:p>''')
    t = make_template(d)
    _, doc = generated(client, t["id"], {str(fields_by_name(t)["Tên"]["id"]): "Lan"})
    body = doc.element.body
    assert "".join(e.text for e in body.iter(qn("w:t"))) == "Tên: Lan"
    assert not list(body.iter(qn("w:showingPlcHdr"))) and not list(body.iter(qn("w:dataBinding")))


def automatic_date(instruction=" DATE \\@ dd/MM/yyyy "):
    mark = lambda kind: f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'  # noqa: E731
    return f'{mark("begin")}<w:r><w:instrText xml:space="preserve">{instruction}</w:instrText></w:r>{mark("separate")}{run("29/12/2026")}{mark("end")}'


def test_a_date_that_word_keeps_up_to_date_stays_as_filled_in(client, make_template):
    d = Docx()
    add_xml(d, f'<w:p {W}>{run("Ngày ký: ")}{automatic_date()}</w:p>')
    add_xml(d, f'<w:p {W}>{run("In ngày ")}{automatic_date()}</w:p>')
    t = make_template(d)
    _, doc = generated(client, t["id"], {str(fields_by_name(t)["Ngày ký"]["id"]): "05/01/2027"})
    signed, printed = doc.element.body.findall(qn("w:p"))[-2:]
    assert "".join(e.text for e in signed.iter(qn("w:t"))) == "Ngày ký: 05/01/2027"
    assert not list(signed.iter(qn("w:fldChar"))) and not list(signed.iter(qn("w:instrText")))
    assert len(list(printed.iter(qn("w:fldChar")))) == 3  # one that is not a field of the template is left alone


# ---------- several labels in one paragraph ----------

@pytest.mark.parametrize("text,pairs", [
    ("Tên: A\nĐịa chỉ: B", [("Tên", "A"), ("Địa chỉ", "B")]),  # Shift+Enter
    ("HỢP ĐỒNG\nSố: 12", [("Số", "12")]),
    ("Điện thoại: 0905 123\t\tFax: 0236", [("Điện thoại", "0905 123"), ("Fax", "0236")]),
    ("Điện thoại:\t0905 123\tFax:\t0236", [("Điện thoại", "0905 123"), ("Fax", "0236")]),
    ("Thời gian: từ 8:00\tđến 17:00", [("Thời gian", "từ 8:00\tđến 17:00")]),
    ("từ 8:00 đến 17:00", []),
    ("Điều 1: Nội dung", [("Điều 1", "Nội dung")]),
    ("https://wiwiphuong.com", []),
    ("", []),
])
def test_values_after_labels(text, pairs):
    assert [(label, text[s:e]) for label, s, e in label_values(text)] == pairs


def test_lines_of_one_paragraph_become_fields_of_their_own(client, make_template):
    d = Docx()
    d.add_paragraph("Đại diện: Ông A\nChức vụ: Giám đốc\tMST: 0401")
    t = make_template(d)
    f = fields_by_name(t)
    assert set(f) == {"Đại diện", "Chức vụ", "MST"}
    _, doc = generated(client, t["id"], {str(f["Đại diện"]["id"]): "Bà B", str(f["Chức vụ"]["id"]): "Kế toán", str(f["MST"]["id"]): "99"})
    assert all_text(doc) == "Đại diện: Bà B\nChức vụ: Kế toán\tMST: 99"


# ---------- "everywhere this text appears" ----------

def test_a_short_name_is_not_replaced_inside_other_words(client, make_template):
    d = Docx()
    d.add_paragraph("Cô An chụp Anh Quân, giao cho An. Mã AN-An2, An")
    t = make_template(d)
    t = add_field(client, t["id"], "Tên", 0, "An").json()
    _, doc = generated(client, t["id"], {str(t["fields"][0]["id"]): "Lan"})
    assert all_text(doc) == "Cô Lan chụp Anh Quân, giao cho Lan. Mã AN-An2, Lan"


def test_the_chosen_place_counts_even_inside_a_word(client, make_template):
    d = Docx()
    d.add_paragraph("Số HĐ2026, năm 2026")
    t = make_template(d)
    t = add_field(client, t["id"], "Năm", 0, "2026").json()
    _, doc = generated(client, t["id"], {str(t["fields"][0]["id"]): "2027"})
    assert all_text(doc) == "Số HĐ2027, năm 2027"


def test_one_dotted_blank_is_not_mistaken_for_part_of_a_longer_one(client, make_template):
    d = Docx()
    d.add_paragraph("Ông/bà .......... sinh năm ..... CMND .......... tại .....")
    t = make_template(d)
    t = add_field(client, t["id"], "Năm sinh", 0, ".....", nth=6).json()  # the one after "sinh năm"
    _, doc = generated(client, t["id"], {str(t["fields"][0]["id"]): "1990"})
    assert all_text(doc) == "Ông/bà .......... sinh năm 1990 CMND .......... tại 1990"


def test_a_field_needs_a_name(client, make_template):
    d = Docx()
    d.add_paragraph("Một đoạn văn")
    t = make_template(d)
    r = add_field(client, t["id"], "   ", 0, "văn")
    assert r.status_code == 400 and "name" in r.json()["detail"]
    assert client.get(f"/api/templates/{t['id']}").json()["fields"] == []


def test_a_template_whose_file_is_gone_says_so_and_can_be_deleted(client):
    t = create(client, save(merged_table())).json()
    (FILES_DIR / f"templates/{t['id']}.docx").unlink()
    for r in (client.get(f"/api/templates/{t['id']}/preview"), client.post(f"/api/templates/{t['id']}/generate", json={})):
        assert r.status_code == 404 and "missing" in r.json()["detail"]
    assert client.delete(f"/api/templates/{t['id']}").status_code == 204


# ---------- templates made by version 0.1 ----------

def test_fields_saved_by_the_first_version_still_point_at_the_same_text(client, make_template):
    d = merged_table()
    rid = d.part.relate_to("mailto:cu@example.com", RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    add_xml(d, f'<w:p {W}>{run("Gửi ")}<w:hyperlink r:id="{rid}">{run("cu@example.com")}</w:hyperlink>{run(" trước 15/01/2026")}</w:p>')
    t = make_template(d)
    # As version 0.1 saved it: the merged cell is paragraph 0, 2 and 4; the link's text is not counted.
    old = [
        ("Khách hàng", [{"p": 0, "s": 12, "e": 15}]),
        ("Khách hàng (2)", [{"p": 2, "s": 12, "e": 15}]),
        ("Khách hàng (3)", [{"p": 4, "s": 12, "e": 15}]),
        ("Dòng cuối", [{"p": 5, "s": 0, "e": 6}]),
        ("Ngày ký", [{"p": 6, "s": 9, "e": 19}]),
        ("Hạn", [{"p": 7, "s": len("Gửi  trước "), "e": len("Gửi  trước 15/01/2026")}]),
    ]
    with SessionLocal() as db:
        row = db.get(models.Template, t["id"])
        row.fields.clear()
        for i, (name, spots) in enumerate(old):
            row.fields.append(models.TemplateField(name=name, sample_value="", spots=json.dumps(spots), position=i))
        row.counted_as = 1
        db.commit()
        db.refresh(row)
        changed = row.updated_at

    upgrade_templates()
    upgrade_templates()  # a second start changes nothing more

    t = client.get(f"/api/templates/{t['id']}").json()
    assert [f["name"] for f in t["fields"]] == ["Khách hàng", "Dòng cuối", "Ngày ký", "Hạn"]
    assert [f["position"] for f in t["fields"]] == [0, 1, 2, 3]
    values = {"Khách hàng": "Nguyễn Thị Mai", "Dòng cuối": "xong", "Ngày ký": "05/01/2027", "Hạn": "20/01/2027"}
    _, doc = generated(client, t["id"], {str(f["id"]): values[f["name"]] for f in t["fields"]})
    assert doc.tables[0].cell(0, 0).text == "Khách hàng: Nguyễn Thị Mai" and doc.tables[0].cell(2, 1).text == "xong"
    assert [p.text for p in doc.paragraphs] == ["Ngày ký: 05/01/2027", "Gửi cu@example.com trước 20/01/2027"]
    with SessionLocal() as db:
        row = db.get(models.Template, t["id"])
        assert row.counted_as == 2 and row.updated_at == changed


def test_an_unreadable_old_template_does_not_stop_the_app(client, make_template):
    t = make_template(merged_table())
    with SessionLocal() as db:
        db.get(models.Template, t["id"]).counted_as = 1
        db.commit()
    (FILES_DIR / f"templates/{t['id']}.docx").write_bytes(b"not a Word file")
    upgrade_templates()
    assert len(client.get(f"/api/templates/{t['id']}").json()["fields"]) == len(t["fields"])


# ---------- the reader itself ----------

def test_every_paragraph_comes_once_and_offsets_agree(tmp_path):
    d = merged_table()
    d.add_table(rows=2, cols=3).cell(0, 0).merge(d.tables[-1].cell(1, 1)).text = "gộp cả hai chiều"
    (tmp_path / "a.docx").write_bytes(save(d))
    doc = Docx(str(tmp_path / "a.docx"))
    elements = [p._p for p, _ in word.walk(doc)]
    assert len({id(e) for e in elements}) == len(elements)
    assert [p["text"] for p in docx_tools.preview(tmp_path / "a.docx")].count("gộp cả hai chiều") == 1
