"""Quotations: unit price x quantity = total, VAT, words, and the Excel / PDF files."""
import io
import threading
from pathlib import Path

import pypdfium2
import pytest
from openpyxl import load_workbook

from app.money import in_words, line_total

BASE = {"quote_date": "2026-12-27", "valid_date": "2027-01-06"}
ITEMS = [
    {"description": "F&B photo", "unit": "Photo", "qty": 20, "unit_price": 350000},
    {"description": "Ảnh lifestyle <ngoài trời>", "unit": "Photo", "qty": 12.5, "unit_price": 500001},
    {"description": "", "unit": "Photo", "qty": 0, "unit_price": 0},
]


@pytest.fixture
def make(client):
    made = []

    def _make(**body):
        r = client.post("/api/quotes", json={**BASE, **body})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()

    yield _make
    for i in made:
        client.delete(f"/api/quotes/{i}")


def pdf_text(content):
    pdf = pypdfium2.PdfDocument(content)
    return len(pdf), "\n".join(p.get_textpage().get_text_range() for p in pdf)


def test_totals_and_vat(make):
    q = make(items=ITEMS)
    assert len(q["items"]) == 2  # the empty row is dropped
    amount = 7_000_000 + 6_250_013  # 12.5 x 500,001 = 6,250,012.5, rounded up
    assert (q["amount"], q["vat"], q["grand"]) == (amount, 1_060_001, amount + 1_060_001)
    assert make(items=ITEMS, vat_rate=0)["grand"] == amount


def test_rounding_uses_exact_decimals():
    assert line_total(0.1, 5) == 1 and line_total(1.15, 100) == 115 and line_total(3, 0) == 0


@pytest.mark.parametrize("n,vi", [
    (0, "Không đồng"),
    (15, "Mười lăm đồng"),
    (21, "Hai mươi mốt đồng"),
    (24, "Hai mươi tư đồng"),
    (105, "Một trăm lẻ năm đồng"),
    (10_800_000, "Mười triệu tám trăm nghìn đồng"),
    (1_000_005, "Một triệu không trăm lẻ năm đồng"),
    (2_050_000, "Hai triệu không trăm năm mươi nghìn đồng"),
    (1_000_000_000, "Một tỷ đồng"),
    (1_005_000_000, "Một tỷ không trăm lẻ năm triệu đồng"),
    (3_200_000_000_000, "Ba nghìn hai trăm tỷ đồng"),
])
def test_vietnamese_words(n, vi):
    assert in_words(n, "vi") == vi


def test_english_words():
    assert in_words(10_821_005, "en") == "Ten million eight hundred twenty-one thousand five Vietnamese dong"


def test_edit_list_delete_and_bad_values(client, make):
    q = make(items=ITEMS, customer_name="Alpha")
    r = client.put(f"/api/quotes/{q['id']}", json={**BASE, "customer_name": "Beta", "items": ITEMS[:1]}).json()
    assert r["customer_name"] == "Beta" and r["amount"] == 7_000_000
    assert next(x for x in client.get("/api/quotes").json() if x["id"] == q["id"])["grand"] == 7_560_000
    bad = [{"items": [{"qty": -1}]}, {"items": [{"unit_price": -5}]}, {"vat_rate": 101}]
    assert all(client.post("/api/quotes", json={**BASE, **b}).status_code == 422 for b in bad)
    assert client.post("/api/quotes", json={"quote_date": "2026-12-27", "valid_date": "2026-12-01"}).status_code == 400
    assert client.get("/api/quotes/99999").status_code == 404


def test_quote_number_continues_from_the_last_one(client, make):
    assert client.get("/api/quotes/defaults").json()["quote_number"] == "00001"
    make(quote_number="00221")
    make(quote_number="draft")
    assert client.get("/api/quotes/defaults").json()["quote_number"] == "00222"


def test_excel_has_live_formulas_with_saved_results(client, make):
    q = make(items=ITEMS, quote_number="00221", customer_name="=1+1")
    r = client.get(f"/api/quotes/{q['id']}/export?format=xlsx")
    assert "00221_Quotation.xlsx" in r.headers["content-disposition"]
    formulas = load_workbook(io.BytesIO(r.content)).active
    values = load_workbook(io.BytesIO(r.content), data_only=True).active
    rows = {formulas.cell(i, 1).value: i for i in range(1, formulas.max_row + 1)}
    first = rows["1/"]
    assert formulas.cell(first, 6).value == f"=ROUND(D{first}*E{first},0)" and values.cell(first, 6).value == 7_000_000
    assert values.cell(rows["GRAND TOTAL"], 2).value == q["grand"]
    assert values.cell(rows["IN WORDS"], 2).value == q["words"]
    assert formulas.cell(rows["CUSTOMER NAME"], 2).data_type == "s"  # typed text never becomes a formula


def test_pdf_shows_the_same_numbers(client, make):
    q = make(items=ITEMS, customer_name="Công ty Đại Dương", project_name="Thực đơn & mùa hè")
    r = client.get(f"/api/quotes/{q['id']}/export?format=pdf")
    pages, text = pdf_text(r.content)
    assert r.headers["content-type"] == "application/pdf" and pages == 1
    for want in ("PRICE QUOTATION", "Công ty Đại Dương", "Thực đơn & mùa hè", "Ảnh lifestyle <ngoài trời>", "12.5",
                 "VND 7,000,000", f"VND {q['grand']:,}", "27 December 2026", "6 January 2027", "WIWI PHUONG"):
        assert want in text, want


def test_long_quotations_run_over_several_pages(client, make):
    many = [{"description": f"Hạng mục {i} " + "x" * 150, "unit": "Set", "qty": 1, "unit_price": 1000} for i in range(100)]
    q = make(items=many)
    pages, text = pdf_text(client.get(f"/api/quotes/{q['id']}/export?format=pdf").content)
    assert pages > 2 and "100/" in text and "VND 108,000" in text
    assert client.get(f"/api/quotes/{q['id']}/export?format=xlsx").status_code == 200


def test_a_project_can_be_made_from_a_quotation(client, make):
    q = make(customer_name="Quán Lá", contact="0900 000 000", project_name="Menu mùa hè", service_type="  F&B   photo ",
             shooting_time="2 ngày", quote_number="Q-77", vat_rate=8,
             items=[{"description": "Ảnh món", "unit": "Photo", "qty": 10, "unit_price": 200_000},
                    {"description": "Reel", "unit": "Video", "qty": 1.5, "unit_price": 1_000_000}])
    assert q["service_type"] == "F&B photo" and q["project_id"] is None
    assert "F&B photo" in client.get("/api/service-types").json()
    r = client.post(f"/api/quotes/{q['id']}/project")
    assert r.status_code == 200, r.text
    p = r.json()
    try:
        assert (p["name"], p["service_type"], p["status"]) == ("Menu mùa hè", "F&B photo", "started")
        assert p["contract_value"] == q["grand"] == 3_780_000 and p["quote_id"] == q["id"]
        assert p["first_payment_amount"] == 0 and p["first_payment_at"] is None  # nothing is assumed to be paid
        for text in ("From quotation Q-77", "Customer name: Quán Lá", "Contact: 0900 000 000", "Estimated shooting time: 2 ngày",
                     "- Ảnh món: 10 Photo x 200,000 = 2,000,000 VND", "- Reel: 1.5 Video x 1,000,000 = 1,500,000 VND",
                     "Total with 8% VAT: 3,780,000 VND"):
            assert text in p["description"], text
        # asking again gives the same project, not a copy
        assert client.post(f"/api/quotes/{q['id']}/project").json()["id"] == p["id"]
        linked = client.get(f"/api/quotes/{q['id']}").json()
        assert (linked["project_id"], linked["project_contract_value"]) == (p["id"], 3_780_000)
        # changing the quotation later does not silently change the project
        body = {k: v for k, v in q.items() if k not in ("id", "amount", "vat", "grand", "words", "project_id", "project_contract_value")}
        updated = client.put(f"/api/quotes/{q['id']}", json={**body, "vat_rate": 0}).json()
        assert (updated["grand"], updated["project_id"], updated["project_contract_value"]) == (3_500_000, p["id"], 3_780_000)
    finally:
        client.delete(f"/api/projects/{p['id']}")
    assert client.get(f"/api/quotes/{q['id']}").json()["project_id"] is None  # deleted project: can be made again


def test_deleting_a_quotation_keeps_its_project_and_forgets_the_link(client, make):
    q = make(customer_name="Only a customer")
    p = client.post(f"/api/quotes/{q['id']}/project").json()
    try:
        assert p["name"] == "Only a customer"
        assert client.delete(f"/api/quotes/{q['id']}").status_code == 204
        kept = client.get(f"/api/projects/{p['id']}").json()
        assert kept["quote_id"] is None and kept["updated_at"] == p["updated_at"]
        again = make(customer_name="Next one")  # may get the same id as the deleted quotation
        assert again["project_id"] is None
    finally:
        client.delete(f"/api/projects/{p['id']}")
    assert client.post("/api/quotes/999999/project").status_code == 404


def test_an_absurdly_large_quotation_still_makes_an_editable_project(client, make):
    q = make(items=[{"description": "x", "qty": 10_000, "unit_price": 1_000_000_000}])
    p = client.post(f"/api/quotes/{q['id']}/project").json()
    try:
        assert p["contract_value"] == 999_999_999_999
        assert client.patch(f"/api/projects/{p['id']}", json={"contract_value": p["contract_value"]}).status_code == 200
    finally:
        client.delete(f"/api/projects/{p['id']}")


# ---------- customers from other countries ----------

def some_font_with(letters: str) -> Path | None:
    """A font on this computer that has these letters, as any Windows PC and Mac has."""
    from app import quote_files

    folders = ("/usr/share/fonts", "/System/Library/Fonts", "C:/Windows/Fonts")
    for path in (p for folder in folders for p in Path(folder).rglob("*.tt[fc]")):
        name = quote_files._other_font(path)
        if name and all(ord(ch) in quote_files.pdfmetrics.getFont(name).face.charToGlyph for ch in letters):
            return path
    return None


@pytest.mark.parametrize("name", ["山田太郎", "김민수", "王小明"], ids=["Japanese", "Korean", "Chinese"])
def test_a_foreign_customers_name_is_printed(client, make, monkeypatch, name):
    from app import quote_files

    font = some_font_with(name)
    if font is None:
        pytest.skip("no font for this language here")
    monkeypatch.setattr(quote_files, "OTHER_FONTS", [font])
    q = make(customer_name=f"{name} (Đà Nẵng) <A&B>")
    _, text = pdf_text(client.get(f"/api/quotes/{q['id']}/export?format=pdf").content)
    assert f"{name} (Đà Nẵng) <A&B>" in text.replace("\r", "").replace("\n", " ")


def test_letters_no_font_has_leave_a_trace_and_pictures_do_not(client, make, monkeypatch):
    from app import quote_files

    monkeypatch.setattr(quote_files, "OTHER_FONTS", [])
    q = make(customer_name="김민수 Kim", project_name="Cưới 📸 Hội An")
    _, text = pdf_text(client.get(f"/api/quotes/{q['id']}/export?format=pdf").content)
    assert "??? Kim" in text and "Hội An" in text and "?" not in text.split("PROJECT")[1].split("ESTIMATED")[0]


def test_a_damaged_font_file_does_not_stop_the_quotation(client, make, monkeypatch, tmp_path):
    from app import quote_files

    (tmp_path / "bad.ttf").write_bytes(b"not a font")
    monkeypatch.setattr(quote_files, "OTHER_FONTS", [tmp_path / "bad.ttf", tmp_path / "missing.ttf"])
    q = make(customer_name="김민수")
    assert client.get(f"/api/quotes/{q['id']}/export?format=pdf").content.startswith(b"%PDF")


def test_many_quick_clicks_make_one_project(client, make):
    q, ids = make(customer_name="Lan"), []
    clicks = [threading.Thread(target=lambda: ids.append(client.post(f"/api/quotes/{q['id']}/project").json()["id"])) for _ in range(8)]
    [c.start() for c in clicks]
    [c.join() for c in clicks]
    try:
        assert len(ids) == 8 and len(set(ids)) == 1
    finally:
        for i in set(ids):
            client.delete(f"/api/projects/{i}")
