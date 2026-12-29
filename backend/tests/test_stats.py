"""Statistics for a month or quarter, and the Excel download.

These tests use the year 2031 so that projects made by other tests never fall inside the period.
"""
import io
from datetime import date

import pytest
from openpyxl import load_workbook

from app import stats as app_stats

YEAR = 2031


@pytest.fixture(autouse=True)
def years_later(monkeypatch):
    """Everything in these tests has already happened."""
    monkeypatch.setattr(app_stats, "_today", lambda: date(YEAR + 5, 12, 31))


@pytest.fixture
def make(client):
    made = []

    def _make(**body):
        r = client.post("/api/projects", json={"name": "P", **body})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()

    yield _make
    for pid in made:
        client.delete(f"/api/projects/{pid}")


def stats(client, kind="month", year=YEAR, index=3):
    r = client.get("/api/stats", params={"kind": kind, "year": year, "index": index})
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_period_is_all_zeros(client):
    s = stats(client, index=7)
    assert s["totals"] == {"started": 0, "first_payments": 0, "second_payments": 0, "ended": 0, "projects": 0}
    assert s["money"] == {"received_first": 0, "received_second": 0, "received": 0, "contracted": 0}
    assert s["projects"] == [] and s["by_service"] == []
    assert list(s["started_by_status"]) == ["started", "first_payment_done", "second_payment_done", "service_done", "ended"]


def test_period_names_and_bounds(client):
    m = stats(client, "month", 2032, 2)["period"]  # 2032 is a leap year
    assert (m["label"], m["start"], m["end"]) == ("February 2032", "2032-02-01", "2032-02-29")
    dec = stats(client, "month", YEAR, 12)["period"]
    assert (dec["start"], dec["end"]) == (f"{YEAR}-12-01", f"{YEAR}-12-31")
    q = stats(client, "quarter", YEAR, 4)["period"]
    assert (q["start"], q["end"]) == (f"{YEAR}-10-01", f"{YEAR}-12-31") and q["label"].startswith(f"Q4 {YEAR}")
    q1 = stats(client, "quarter", YEAR, 1)["period"]
    assert (q1["start"], q1["end"]) == (f"{YEAR}-01-01", f"{YEAR}-03-31")


def test_bad_periods_are_rejected(client):
    assert client.get("/api/stats", params={"kind": "quarter", "year": YEAR, "index": 5}).status_code == 400
    assert client.get("/api/stats", params={"kind": "month", "year": YEAR, "index": 13}).status_code == 422
    assert client.get("/api/stats", params={"kind": "month", "year": YEAR, "index": 0}).status_code == 422
    assert client.get("/api/stats", params={"kind": "week", "year": YEAR, "index": 1}).status_code == 422
    assert client.get("/api/stats", params={"kind": "month", "year": 1800, "index": 1}).status_code == 422
    assert client.get("/api/stats/export", params={"kind": "quarter", "year": YEAR, "index": 5}).status_code == 400


def test_counts_each_kind_of_event_by_its_own_day(client, make):
    # started in March, paid 1st in March, paid 2nd in April, ended in May
    make(name="A", service_type="Wedding", started_at=f"{YEAR}-03-05", first_payment_at=f"{YEAR}-03-20",
         second_payment_at=f"{YEAR}-04-10", status="ended", ended_at=f"{YEAR}-05-02")
    make(name="B", service_type="Wedding", started_at=f"{YEAR}-03-31", status="first_payment_done")
    make(name="C", service_type="Event", started_at=f"{YEAR}-02-28", first_payment_at=f"{YEAR}-03-01")  # started a day before March
    make(name="D", started_at=f"{YEAR}-04-01")  # starts the day after

    march = stats(client, "month", YEAR, 3)
    assert march["totals"] == {"started": 2, "first_payments": 2, "second_payments": 0, "ended": 0, "projects": 3}
    assert [p["name"] for p in march["projects"]] == ["C", "B", "A"]  # Event, then Wedding (newest start first)
    acts = {p["name"]: p["activity"] for p in march["projects"]}
    assert acts == {"A": ["Started", "1st payment"], "B": ["Started"], "C": ["1st payment"]}
    assert march["started_by_status"]["ended"] == 1 and march["started_by_status"]["first_payment_done"] == 1

    april = stats(client, "month", YEAR, 4)
    assert april["totals"] == {"started": 1, "first_payments": 0, "second_payments": 1, "ended": 0, "projects": 2}
    may = stats(client, "month", YEAR, 5)
    assert may["totals"]["ended"] == 1 and [p["name"] for p in may["projects"]] == ["A"]


def test_a_quarter_adds_up_its_months(client, make):
    make(started_at=f"{YEAR}-04-30", first_payment_at=f"{YEAR}-05-15")
    make(started_at=f"{YEAR}-06-01", status="ended", ended_at=f"{YEAR}-06-30")
    make(started_at=f"{YEAR}-07-01")  # next quarter
    q2 = stats(client, "quarter", YEAR, 2)["totals"]
    months = [stats(client, "month", YEAR, m)["totals"] for m in (4, 5, 6)]
    for key in ("started", "first_payments", "second_payments", "ended"):
        assert q2[key] == sum(m[key] for m in months), key
    assert q2["started"] == 2 and q2["ended"] == 1 and q2["first_payments"] == 1
    assert stats(client, "quarter", YEAR, 3)["totals"]["started"] == 1


def test_by_service_type_groups_spellings_and_labels_missing(client, make):
    make(service_type="Wedding", started_at=f"{YEAR}-08-01")
    make(service_type="wedding", started_at=f"{YEAR}-08-02", first_payment_at=f"{YEAR}-08-09")
    make(started_at=f"{YEAR}-08-03")
    rows = stats(client, "month", YEAR, 8)["by_service"]
    assert [(r["service_type"], r["started"], r["first_payments"]) for r in rows] == [("Wedding", 2, 1), ("", 1, 0)] or \
           [(r["service_type"], r["started"], r["first_payments"]) for r in rows] == [("wedding", 2, 1), ("", 1, 0)]


def test_excel_file_has_the_numbers_and_real_dates(client, make):
    from datetime import date

    make(name="Hợp đồng Alpha", service_type="Đám cưới", invoice_number="HĐ-01", started_at=f"{YEAR}-09-05",
         first_payment_at=f"{YEAR}-09-12", status="first_payment_done")
    make(name="Beta", started_at=f"{YEAR}-09-20")
    r = client.get("/api/stats/export", params={"kind": "month", "year": YEAR, "index": 9})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert f"WiWiPhotography-stats-{YEAR}-09.xlsx" in r.headers["content-disposition"]

    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Projects", "Still owed"]
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows(min_row=1, max_row=40, max_col=2) if row[0].value}
    assert summary["September 2031"] is None
    assert summary["Projects started"] == 2 and summary["1st payments received"] == 1
    assert summary["2nd payments received"] == 0 and summary["Projects ended"] == 0
    assert summary["1st payment"] == 1  # the by-status table uses the new label
    assert "First payment done" not in summary

    rows = list(wb["Projects"].iter_rows(values_only=True))
    assert rows[0][:8] == ("Project", "Service type", "Status", "Invoice no.", "Day started", "1st payment day", "2nd payment day", "Day ended")
    alpha = next(r for r in rows[1:] if r[0] == "Hợp đồng Alpha")
    assert alpha[1:4] == ("Đám cưới", "1st payment", "HĐ-01")
    assert alpha[4].date() == date(YEAR, 9, 5) and alpha[5].date() == date(YEAR, 9, 12)  # real dates, not text
    assert alpha[8] == "Started, 1st payment"
    beta = next(r for r in rows[1:] if r[0] == "Beta")
    assert beta[1] == "No service type" and beta[5] is None


def test_excel_for_an_empty_period_still_opens(client):
    r = client.get("/api/stats/export", params={"kind": "quarter", "year": YEAR, "index": 2})
    wb = load_workbook(io.BytesIO(r.content))
    assert f"WiWiPhotography-stats-{YEAR}-Q2.xlsx" in r.headers["content-disposition"]
    assert wb["Projects"].max_row == 1  # just the header
    texts = [c.value for row in wb["Summary"].iter_rows() for c in row if isinstance(c.value, str)]
    assert "Nothing happened in this period." in texts


def test_stats_are_readable_but_not_changeable_from_other_sites(client):
    # reads follow the same local-only rules as the rest of the API
    assert client.get("/api/stats", params={"kind": "month", "year": YEAR, "index": 1}, headers={"host": "evil.example"}).status_code == 400


def test_hidden_characters_pasted_from_a_pdf_do_not_break_any_export(client, make):
    nasty = "Lan\x02\x07\ufffe Anh"  # these cannot be stored in Word or Excel files
    make(name=nasty, service_type=nasty, invoice_number=nasty, started_at=f"{YEAR}-11-05")
    r = client.get("/api/stats/export", params={"kind": "month", "year": YEAR, "index": 11})
    assert r.status_code == 200
    row = list(load_workbook(io.BytesIO(r.content))["Projects"].iter_rows(values_only=True))[1]
    assert row[0] == row[1] == row[3] == "Lan Anh"

    q = client.post("/api/quotes", json={"quote_date": f"{YEAR}-11-05", "customer_name": nasty,
                                         "items": [{"description": nasty, "qty": 1, "unit_price": 1}]}).json()
    try:
        x = client.get(f"/api/quotes/{q['id']}/export?format=xlsx")
        assert load_workbook(io.BytesIO(x.content)).active is not None
        assert client.get(f"/api/quotes/{q['id']}/export?format=pdf").status_code == 200
    finally:
        client.delete(f"/api/quotes/{q['id']}")


def test_money_received_counts_by_payment_day(client, make):
    y = YEAR + 2  # a year no other test touches
    make(name="A", service_type="Wedding", started_at=f"{y}-03-01", contract_value=10_000_000,
         first_payment_at=f"{y}-03-10", first_payment_amount=5_000_000,
         second_payment_at=f"{y}-04-02", second_payment_amount=3_000_000)
    make(name="B", service_type="Event", started_at=f"{y}-02-20", contract_value=4_000_000,
         first_payment_at=f"{y}-03-31", first_payment_amount=1_000_000)
    make(name="C", service_type="Event", started_at=f"{y}-03-15", first_payment_at=f"{y}-03-16")  # amount forgotten

    march = stats(client, "month", y, 3)
    assert march["money"] == {"received_first": 6_000_000, "received_second": 0, "received": 6_000_000, "contracted": 10_000_000}
    assert march["payments_without_amount"] == 1
    assert {r["service_type"]: r["received"] for r in march["by_service"]} == {"Event": 1_000_000, "Wedding": 5_000_000}
    april = stats(client, "month", y, 4)
    assert april["money"]["received_second"] == april["money"]["received"] == 3_000_000
    assert stats(client, "quarter", y, 1)["money"]["received"] == 6_000_000  # April is in Q2
    assert stats(client, "quarter", y, 2)["money"]["received"] == 3_000_000


def test_still_owed_is_as_of_today_whatever_the_period(client, make):
    before = stats(client)["owed"]
    a = make(name="Owes a lot", contract_value=20_000_000, first_payment_at="2020-01-05", first_payment_amount=5_000_000)
    b = make(name="Owes a little", contract_value=2_000_000, first_payment_amount=1_000_000)  # no day: not received yet
    paid = make(name="Paid up", contract_value=3_000_000, first_payment_at="2020-01-05", first_payment_amount=3_500_000)
    no_value = make(name="No value", first_payment_at="2020-01-05", first_payment_amount=1_000_000)

    owed = stats(client, "month", 2045, 1)["owed"]
    assert owed["total"] - before["total"] == 15_000_000 + 2_000_000
    listed = {p["id"]: p for p in owed["projects"]}
    assert listed[a["id"]]["received"] == 5_000_000 and listed[a["id"]]["still_owed"] == 15_000_000
    assert listed[b["id"]]["received"] == 0 and listed[b["id"]]["still_owed"] == 2_000_000
    assert paid["id"] not in listed and no_value["id"] not in listed  # overpaid is not negative debt
    assert owed["without_value"] - before["without_value"] == 1
    assert owed["amount_without_date"] - before["amount_without_date"] == 1
    assert [p["still_owed"] for p in owed["projects"]] == sorted((p["still_owed"] for p in owed["projects"]), reverse=True)


def test_excel_shows_money_as_numbers(client, make):
    y = YEAR + 3
    make(name="=Gamma", service_type="Wedding", started_at=f"{y}-01-02", contract_value=10_000_000,
         first_payment_at=f"{y}-01-03", first_payment_amount=4_000_000)
    r = client.get("/api/stats/export", params={"kind": "month", "year": y, "index": 1})
    wb = load_workbook(io.BytesIO(r.content))
    summary = {row[0].value: row[1] for row in wb["Summary"].iter_rows(max_col=2) if row[0].value}
    assert summary["Total received"].value == 4_000_000 and summary["Total received"].number_format == "#,##0"
    assert summary["Contract value of projects started"].value == 10_000_000
    assert summary["Still owed by customers"].value >= 6_000_000

    head, line = list(wb["Projects"].iter_rows(values_only=True))[:2]
    row = dict(zip(head, line))
    assert row["Contract value"] == 10_000_000 and row["1st payment amount"] == 4_000_000
    assert row["2nd payment amount"] is None and row["Still owed today"] == 6_000_000
    assert wb["Projects"]["A2"].data_type == "s"  # not a formula

    owed = list(wb["Still owed"].iter_rows(values_only=True))
    gamma = next(r for r in owed if r[0] == "=Gamma")
    assert gamma[4:] == (10_000_000, 4_000_000, 6_000_000)
    assert owed[-1][0] == "Total" and owed[-1][6] == sum(r[6] for r in owed[1:-1])


def test_a_payment_dated_after_today_is_not_received_yet(client, make, monkeypatch):
    p = make(started_at=f"{YEAR}-03-01", contract_value=10_000_000, first_payment_at=f"{YEAR}-03-05", first_payment_amount=4_000_000,
             second_payment_at=f"{YEAR}-03-25", second_payment_amount=6_000_000)

    def owed(s):
        return next((o["still_owed"] for o in s["owed"]["projects"] if o["id"] == p["id"]), 0)

    monkeypatch.setattr(app_stats, "_today", lambda: date(YEAR, 3, 24))
    s = stats(client)
    assert s["money"]["received"] == 4_000_000 and s["totals"]["second_payments"] == 0
    assert owed(s) == 6_000_000 and s["owed"]["still_to_come"] >= 1
    assert next(r for r in s["projects"] if r["id"] == p["id"])["activity"] == ["Started", "1st payment"]

    monkeypatch.setattr(app_stats, "_today", lambda: date(YEAR, 3, 25))  # the day itself counts
    s = stats(client)
    assert s["money"]["received"] == 10_000_000 and s["totals"]["second_payments"] == 1 and owed(s) == 0
