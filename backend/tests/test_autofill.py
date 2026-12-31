"""Filling a template from a project (app/autofill.py)."""
import io
from collections import Counter
from datetime import date

import docx
import pytest

from app import autofill
from app.vi import VI

N = 25_000_000


# ---------- written the way the template writes it ----------

@pytest.mark.parametrize("sample,written", [
    ("5.000.000 đ", "25.000.000 đ"),
    ("5,000,000 VND", "25,000,000 VND"),
    ("VND 5,000,000", "VND 25,000,000"),
    ("5000000", "25000000"),
    ("5 000 000đ", "25 000 000đ"),
    ("5,000,000.00 VND", "25,000,000 VND"),
    ("5.000.000 VNĐ.", "25.000.000 VNĐ."),
    ("5 triệu đồng", "25.000.000 đồng"),
    ("0 đ", "25.000.000 đ"),
    ("", "25.000.000"),
    ("……………", "25.000.000"),
    ("............ đồng", "25.000.000 đồng"),
    ("Khoảng 5.000.000 đ", "Khoảng 25.000.000 đ"),
    ("5.000.000 đ (đã bao gồm VAT)", "25.000.000 đ (đã bao gồm VAT)"),
    ("5.000.000 đ (đã gồm 8% VAT)", "25.000.000 đ (đã gồm 8% VAT)"),
    # figures and words together: both have to change
    ("5.000.000 đ (Năm triệu đồng)", "25.000.000 đ (Hai mươi lăm triệu đồng)"),
    ("5.000.000 đ (Bằng chữ: Năm triệu đồng chẵn)", "25.000.000 đ (Bằng chữ: Hai mươi lăm triệu đồng chẵn)"),
    ("5.000.000 đ, bằng chữ: năm triệu đồng./.", "25.000.000 đ, bằng chữ: hai mươi lăm triệu đồng./."),
    ("5.000.000 đ (Bằng chữ: ............ đồng)", "25.000.000 đ (Bằng chữ: Hai mươi lăm triệu đồng)"),
    ("5.000.000đ (5 triệu đồng)", "25.000.000đ (25.000.000 đồng)"),
    # a clause, or an amount among other figures: that is for a person to decide
    ("50% giá trị hợp đồng ngay sau khi ký", None),
    ("50% giá trị hợp đồng, tương đương 5.000.000 đ", None),
    ("5.000.000 đ, thanh toán trước 12/12/2026", None),
    ("5.000.000 đ, chưa gồm VAT 400.000 đ", None),
    ("5.000.000 đ (giảm 10%)", None),
    ("Theo báo giá", None),
    ("2 đợt", None),
])
def test_an_amount(sample, written):
    assert autofill.write_like(sample, N, "money") == written


@pytest.mark.parametrize("sample,written", [
    ("Năm triệu đồng", "Hai mươi lăm triệu đồng"),
    ("năm triệu đồng chẵn", "hai mươi lăm triệu đồng chẵn"),
    ("Năm Triệu Đồng", "Hai Mươi Lăm Triệu Đồng"),
    ("NĂM TRIỆU ĐỒNG", "HAI MƯƠI LĂM TRIỆU ĐỒNG"),
    ("Năm triệu", "Hai mươi lăm triệu"),  # "đồng" stands behind the field, in the template itself
    ("Năm triệu Việt Nam đồng.", "Hai mươi lăm triệu Việt Nam đồng."),
    ("(Bằng chữ: Năm triệu đồng)", "(Bằng chữ: Hai mươi lăm triệu đồng)"),
    ("Một trăm hai mươi lăm triệu, năm trăm nghìn đồng", "Hai mươi lăm triệu đồng"),
    ("Năm triệu đồng (5.000.000 đ)", "Hai mươi lăm triệu đồng (25.000.000 đ)"),
    ("Năm triệu đồng, đã bao gồm VAT", "Hai mươi lăm triệu đồng, đã bao gồm VAT"),
    ("", "Hai mươi lăm triệu đồng"),
    ("................ đồng", "Hai mươi lăm triệu đồng"),
    ("Five million Vietnamese dong", "Twenty-five million Vietnamese dong"),
    ("FIVE MILLION VND ONLY", "TWENTY-FIVE MILLION VND ONLY"),
    ("Theo phụ lục", None),
    ("Hai bên", None),
    ("Năm triệu đồng (chưa gồm VAT 400.000 đ)", None),
])
def test_an_amount_in_words(sample, written):
    assert autofill.write_like(sample, N, "words") == written


def test_exactly_is_only_said_of_a_round_amount():
    assert autofill.write_like("Năm triệu đồng chẵn", 25_500_250, "words") == "Hai mươi lăm triệu năm trăm nghìn hai trăm năm mươi đồng"


@pytest.mark.parametrize("sample,december,january", [
    ("12/12/2026", "29/12/2026", "05/01/2027"),
    ("5/1/2026", "29/12/2026", "5/1/2027"),
    ("12-12-2026", "29-12-2026", "05-01-2027"),
    ("12.12.26", "29.12.26", "05.01.27"),
    ("…/…/……", "29/12/2026", "05/01/2027"),
    ("", "29/12/2026", "05/01/2027"),
    ("ngày 12 tháng 12 năm 2026", "ngày 29 tháng 12 năm 2026", "ngày 05 tháng 01 năm 2027"),
    ("ngày 5 tháng 1 năm 2026", "ngày 29 tháng 12 năm 2026", "ngày 5 tháng 1 năm 2027"),
    ("ngày .... tháng .... năm 20....", "ngày 29 tháng 12 năm 2026", "ngày 05 tháng 01 năm 2027"),
    ("Đà Nẵng, ngày 12 tháng 12 năm 2026.", "Đà Nẵng, ngày 29 tháng 12 năm 2026.", "Đà Nẵng, ngày 05 tháng 01 năm 2027."),
    ("December 12, 2026", "December 29, 2026", "January 5, 2027"),
    ("12 Dec 2026", "29 Dec 2026", "5 Jan 2027"),
    ("Dec 1st, 2026", "Dec 29th, 2026", "Jan 5th, 2027"),
    ("Thứ Bảy, 12/12/2026", "29/12/2026", "05/01/2027"),  # it is another day of the week now
    ("08:00 ngày 12/12/2026", "29/12/2026", "05/01/2027"),
    ("Sau khi ký hợp đồng", None, None),
])
def test_a_day(sample, december, january):
    assert autofill.write_like(sample, date(2026, 12, 29), "day") == december
    assert autofill.write_like(sample, date(2027, 1, 5), "day") == january


def test_a_name_in_capitals_stays_in_capitals():
    assert autofill.write_like("NGUYỄN VĂN A", "Trần Thị Mai", "name") == "TRẦN THỊ MAI"
    assert autofill.write_like("Nguyễn Văn A", "Trần Thị Mai", "name") == "Trần Thị Mai"
    assert autofill.write_like("HD-0001", "hd-12a", "text") == "hd-12a"  # but a number is not to be changed


# ---------- which field is for what ----------

def test_every_name_belongs_to_one_detail():
    names = [(autofill._key(name), d.label) for d in autofill.DETAILS for name in (d.label, VI[d.label], *d.also)]
    twice = [key for key, count in Counter(key for key, _ in set(names)).items() if count > 1]
    assert twice == []
    assert all(key.isascii() for key, _ in names)


@pytest.fixture
def make(client):
    """A template with these lines, and a project to fill it from."""
    made = []

    def make(lines: list[str], quote: dict | None = None, **details):
        d = docx.Document()
        for line in lines:
            d.add_paragraph(line)
        file = io.BytesIO()
        d.save(file)
        t = client.post("/api/templates", data={"name": "Hợp đồng"}, files={"file": ("a.docx", file.getvalue())}).json()
        if quote is not None:
            q = client.post("/api/quotes", json={"quote_date": "2026-12-01", **quote}).json()
            p = client.post(f"/api/quotes/{q['id']}/project").json()
            made.append(f"/api/quotes/{q['id']}")
            p = client.patch(f"/api/projects/{p['id']}", json=details).json()
        else:
            p = client.post("/api/projects", json={"name": "Đám cưới Mai", **details}).json()
        made.extend([f"/api/templates/{t['id']}", f"/api/projects/{p['id']}"])
        return t, p

    yield make
    for url in made:
        client.delete(url)


def filled(client, t, p) -> dict:
    names = {f["id"]: f["name"] for f in client.get(f"/api/templates/{t['id']}").json()["fields"]}
    r = client.get(f"/api/templates/{t['id']}/fill", params={"project_id": p["id"]})
    assert r.status_code == 200
    return {names[x["field_id"]]: (x["value"], x["detail"]) for x in r.json()}


def test_a_contract_is_filled_from_the_details_of_the_project(client, make):
    t, p = make(
        [
            "Số hóa đơn (nếu có): HD-0001",
            "2. TỔNG GIÁ TRỊ HỢP ĐỒNG (VNĐ): 5.000.000 đ",
            "Tiền đặt cọc: 2,000,000 VND",
            "Ngày đặt cọc: ngày .... tháng .... năm 20....",
            "Dự án: ĐÁM CƯỚI LAN",
            "Contract value in words: Five million dong only",
            "Ngày bắt đầu: 01/12/2026",
            "Ngày ký: 01/12/2026",
        ],
        invoice_number="HD-0012", contract_value=N, first_payment_amount=10_000_000, first_payment_at="2026-12-05", started_at="2026-12-02",
    )
    assert filled(client, t, p) == {
        "Số hóa đơn (nếu có)": ("HD-0012", "Invoice number"),
        "2. TỔNG GIÁ TRỊ HỢP ĐỒNG (VNĐ)": ("25.000.000 đ", "Contract value"),
        "Tiền đặt cọc": ("10,000,000 VND", "1st payment amount"),
        "Ngày đặt cọc": ("ngày 05 tháng 12 năm 2026", "1st payment date"),
        "Dự án": ("ĐÁM CƯỚI MAI", "Project name"),
        "Contract value in words": ("Twenty-five million dong only", "Contract value in words"),
        "Ngày bắt đầu": ("02/12/2026", "Day started"),
    }  # nobody knows the day of signing
    details = {f["name"]: f["detail"] for f in t["fields"]}
    assert details["Tiền đặt cọc"] == "1st payment amount" and details["Ngày ký"] == ""


def test_in_words_is_about_the_amount_just_before_it(client, make):
    t, p = make(
        [
            "Bằng chữ: Một đồng",  # of what?
            "Giá trị hợp đồng: 5.000.000 đ",
            "Bằng chữ: Năm triệu đồng",
            "Đặt cọc: 2.000.000 đ",
            "Bằng chữ: Hai triệu đồng",
            "Phụ phí: 100.000 đ",
            "Bằng chữ: Một trăm nghìn đồng",  # an amount that the project does not have
        ],
        contract_value=N, first_payment_amount=10_000_000,
    )
    assert [f["name"] for f in t["fields"] if f["name"].startswith("Bằng")] == ["Bằng chữ", "Bằng chữ (2)", "Bằng chữ (3)", "Bằng chữ (4)"]
    assert filled(client, t, p) == {
        "Giá trị hợp đồng": ("25.000.000 đ", "Contract value"),
        "Bằng chữ (2)": ("Hai mươi lăm triệu đồng", "Contract value in words"),
        "Đặt cọc": ("10.000.000 đ", "1st payment amount"),
        "Bằng chữ (3)": ("Mười triệu đồng", "1st payment amount in words"),
    }


def test_details_come_before_parameters_and_parameters_fill_the_rest(client, make):
    t, p = make(["Giá trị hợp đồng: 1 đ", "Số hóa đơn: 1", "Địa điểm: Huế", "Bên A: An", "Số tiền đợt 1: 50% khi ký"], contract_value=N, first_payment_amount=5_000_000)
    for key, value in (("Giá trị hợp đồng", "20.000.000"), ("số hóa đơn", "0099"), ("Địa điểm", "Đà Nẵng"), ("Địa điểm", "Hội An"), ("Bên A", "  "), ("Số tiền đợt 1", "12 triệu")):
        client.post(f"/api/projects/{p['id']}/params", json={"key": key, "value": value})
    assert filled(client, t, p) == {
        "Giá trị hợp đồng": ("25.000.000 đ", "Contract value"),  # what was typed in the project window counts, not an old scan
        "Số hóa đơn": ("0099", ""),  # not entered in the project
        "Địa điểm": ("Đà Nẵng", ""),
        "Số tiền đợt 1": ("12 triệu", ""),  # the template has a clause there, which an amount must not replace
    }


def test_what_is_left_to_pay(client, make):
    t, p = make(["Còn nợ: 1.000 đ", "Số tiền còn lại: 1.000 đ"], contract_value=N, first_payment_amount=10_000_000)
    assert filled(client, t, p) == {"Còn nợ": ("25.000.000 đ", "Still owed")}  # no payment has a day yet
    client.patch(f"/api/projects/{p['id']}", json={"first_payment_at": "2026-12-02", "second_payment_at": "2026-12-03", "second_payment_amount": 15_000_000})
    assert filled(client, t, p) == {"Còn nợ": ("0 đ", "Still owed")}
    client.patch(f"/api/projects/{p['id']}", json={"contract_value": 0})
    assert filled(client, t, p) == {}


def test_a_project_made_from_a_quotation_knows_the_customer(client, make):
    lines = ["Khách hàng: NGUYỄN VĂN A", "Liên hệ: 0900", "Số báo giá: 1", "Ngày báo giá: 1/12/2026", "Thời gian chụp: sáng", "Giá trị hợp đồng: 1.000 đ"]
    quote = {"customer_name": "Trần Thị Mai", "contact": "0905 123 456", "quote_number": "BG-7", "items": [{"description": "Chụp", "qty": 1, "unit_price": N}], "vat_rate": 8}
    t, p = make(lines, quote=quote)
    assert filled(client, t, p) == {
        "Khách hàng": ("TRẦN THỊ MAI", "Customer name"),
        "Liên hệ": ("0905 123 456", "Contact"),
        "Số báo giá": ("BG-7", "Quote number"),
        "Ngày báo giá": ("1/12/2026", "Quote date"),
        "Giá trị hợp đồng": ("27.000.000 đ", "Contract value"),
    }
    client.delete(f"/api/quotes/{p['quote_id']}")
    assert set(filled(client, t, p)) == {"Giá trị hợp đồng"}


def test_the_filled_values_end_up_in_the_word_file(client, make):
    t, p = make(["Giá trị hợp đồng: 5.000.000 đ (Bằng chữ: Năm triệu đồng)", "Số hóa đơn: ……………"], contract_value=N, invoice_number="HD-0012")
    values = {str(x["field_id"]): x["value"] for x in client.get(f"/api/templates/{t['id']}/fill", params={"project_id": p["id"]}).json()}
    made = client.post(f"/api/templates/{t['id']}/generate", json={"values": values})
    text = [par.text for par in docx.Document(io.BytesIO(made.content)).paragraphs]
    assert text == ["Giá trị hợp đồng: 25.000.000 đ (Bằng chữ: Hai mươi lăm triệu đồng)", "Số hóa đơn: HD-0012"]


def test_the_names_to_choose_from_are_all_recognised(client, make):
    names = client.get("/api/project-details").json()
    assert "Contract value" in names and len(names) == len(set(names)) == len(autofill.DETAILS)
    t, _ = make([f"{names[0]}: x"])
    for i, name in enumerate(names[1:], 1):
        r = client.patch(f"/api/template-fields/{t['fields'][0]['id']}", json={"name": name})
        assert r.json()["fields"][0]["detail"] == name, i


def test_unknown_project_or_template(client, make):
    t, p = make(["Tên: An"])
    assert client.get("/api/templates/99999/fill", params={"project_id": p["id"]}).status_code == 404
    assert client.get(f"/api/templates/{t['id']}/fill", params={"project_id": 99999}).status_code == 404
