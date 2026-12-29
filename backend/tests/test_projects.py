from datetime import date

import sqlite3
import unicodedata

import pytest

TODAY = date.today().isoformat()
STAGES = ["started", "first_payment_done", "second_payment_done", "service_done", "ended"]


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


def test_new_project_starts_today_and_has_no_end_date(make):
    p = make()
    assert p["status"] == "started" and p["started_at"] == TODAY and p["ended_at"] is None


def test_start_date_can_be_chosen(make):
    assert make(started_at="2026-03-15")["started_at"] == "2026-03-15"


def test_every_stage_is_accepted_and_old_ones_are_not(client, make):
    p = make()
    for stage in STAGES:
        assert client.patch(f"/api/projects/{p['id']}", json={"status": stage}).json()["status"] == stage
    for old in ("not_started", "in_progress", "done", "nonsense"):
        assert client.patch(f"/api/projects/{p['id']}", json={"status": old}).status_code == 422


def test_ending_a_project_sets_the_end_date_and_leaving_ended_clears_it(client, make):
    p = make()
    ended = client.patch(f"/api/projects/{p['id']}", json={"status": "ended"}).json()
    assert ended["ended_at"] == TODAY  # filled in automatically
    back = client.patch(f"/api/projects/{p['id']}", json={"status": "service_done"}).json()
    assert back["status"] == "service_done" and back["ended_at"] is None  # blank again when not ended


def test_end_date_can_be_chosen_and_edited_while_ended(client, make):
    p = make(started_at="2026-01-10")
    r = client.patch(f"/api/projects/{p['id']}", json={"status": "ended", "ended_at": "2026-02-01"}).json()
    assert r["ended_at"] == "2026-02-01"
    r = client.patch(f"/api/projects/{p['id']}", json={"ended_at": "2026-02-20"}).json()  # status untouched
    assert r["status"] == "ended" and r["ended_at"] == "2026-02-20"


def test_end_date_is_ignored_unless_ended(client, make):
    p = make()
    r = client.patch(f"/api/projects/{p['id']}", json={"ended_at": "2026-05-05"}).json()
    assert r["status"] == "started" and r["ended_at"] is None
    assert make(status="service_done", ended_at="2026-05-05")["ended_at"] is None


def test_end_cannot_be_before_start_and_nothing_changes(client, make):
    p = make(started_at="2026-06-01", name="Keep me")
    r = client.patch(f"/api/projects/{p['id']}", json={"name": "Changed", "status": "ended", "ended_at": "2026-05-31"})
    assert r.status_code == 400 and "before" in r.json()["detail"]
    after = client.get(f"/api/projects/{p['id']}").json()
    assert after["name"] == "Keep me" and after["status"] == "started" and after["ended_at"] is None
    assert client.post("/api/projects", json={"name": "x", "status": "ended", "started_at": "2026-06-01", "ended_at": "2026-01-01"}).status_code == 400


def test_moving_the_start_date_past_an_existing_end_is_rejected(client, make):
    p = make(started_at="2026-01-01", status="ended", ended_at="2026-02-01")
    assert client.patch(f"/api/projects/{p['id']}", json={"started_at": "2026-03-01"}).status_code == 400
    assert client.patch(f"/api/projects/{p['id']}", json={"started_at": "2026-01-15"}).json()["started_at"] == "2026-01-15"


def test_dashboard_counts_every_stage(client, make):
    before = client.get("/api/dashboard").json()
    assert list(before["counts"]) == STAGES
    make(status="first_payment_done")
    make(status="ended")
    after = client.get("/api/dashboard").json()
    assert after["counts"]["first_payment_done"] == before["counts"]["first_payment_done"] + 1
    assert after["counts"]["ended"] == before["counts"]["ended"] + 1
    assert after["total"] == before["total"] + 2 == sum(after["counts"].values())


def test_filter_by_stage_and_search(client, make):
    a = make(name="Hợp đồng Alpha", status="service_done")
    make(name="Other", status="started")
    names = [p["name"] for p in client.get("/api/projects", params={"status": "service_done"}).json()]
    assert "Hợp đồng Alpha" in names and "Other" not in names
    assert any(p["id"] == a["id"] for p in client.get("/api/projects", params={"q": "HỢP"}).json())


def test_list_is_sorted_by_day_started_newest_first(client, make):  # sort=started, or any projects of one service type
    older = make(name="older", started_at="2026-01-10")
    newest = make(name="newest", started_at="2026-03-05")
    middle = make(name="middle", started_at="2026-02-01")
    same_a = make(name="same-day first created", started_at="2026-02-01")
    ids = [p["id"] for p in client.get("/api/projects").json()]
    order = [i for i in ids if i in {older["id"], newest["id"], middle["id"], same_a["id"]}]
    # same-day projects: the more recently created one comes first
    assert order == [newest["id"], same_a["id"], middle["id"], older["id"]]


def test_changing_a_project_does_not_move_it_in_the_list(client, make):
    a = make(name="a", started_at="2026-05-01")
    b = make(name="b", started_at="2026-04-01")
    before = [p["id"] for p in client.get("/api/projects").json() if p["id"] in (a["id"], b["id"])]
    client.patch(f"/api/projects/{b['id']}", json={"name": "b edited", "status": "first_payment_done"})
    after = [p["id"] for p in client.get("/api/projects").json() if p["id"] in (a["id"], b["id"])]
    assert before == after == [a["id"], b["id"]]  # editing used to push a project to the top


def test_search_and_filter_keep_the_start_day_order(client, make):
    x = make(name="Alpha one", started_at="2026-01-01")
    y = make(name="Alpha two", started_at="2026-06-01")
    names = [p["name"] for p in client.get("/api/projects", params={"q": "alpha"}).json() if p["id"] in (x["id"], y["id"])]
    assert names == ["Alpha two", "Alpha one"]


# ---------- WiWiPhotography: payments, invoice number, service type ----------

def test_new_fields_default_to_empty(make):
    p = make()
    assert p["service_type"] == "" and p["invoice_number"] == ""
    assert p["first_payment_at"] is None and p["second_payment_at"] is None


def test_payment_days_invoice_and_service_type_can_be_set_at_creation_and_edited(client, make):
    p = make(service_type="Wedding", invoice_number="HĐ-0012", first_payment_at="2026-03-02", second_payment_at="2026-04-10")
    assert (p["service_type"], p["invoice_number"]) == ("Wedding", "HĐ-0012")
    assert (p["first_payment_at"], p["second_payment_at"]) == ("2026-03-02", "2026-04-10")
    r = client.patch(f"/api/projects/{p['id']}", json={"invoice_number": "HĐ-0013", "second_payment_at": "2026-04-12"}).json()
    assert r["invoice_number"] == "HĐ-0013" and r["second_payment_at"] == "2026-04-12"
    assert r["service_type"] == "Wedding" and r["first_payment_at"] == "2026-03-02"  # untouched fields stay


def test_payment_day_can_be_cleared_and_text_fields_emptied(client, make):
    p = make(service_type="Portrait", invoice_number="7", first_payment_at="2026-03-02")
    r = client.patch(f"/api/projects/{p['id']}", json={"first_payment_at": None, "invoice_number": "", "service_type": ""}).json()
    assert r["first_payment_at"] is None and r["invoice_number"] == "" and r["service_type"] == ""


def test_payment_days_do_not_depend_on_the_status(client, make):
    p = make(started_at="2026-03-01")
    r = client.patch(f"/api/projects/{p['id']}", json={"first_payment_at": "2026-02-20"}).json()  # a deposit before the shoot is fine
    assert r["status"] == "started" and r["first_payment_at"] == "2026-02-20"
    assert client.patch(f"/api/projects/{p['id']}", json={"second_payment_at": "not a day"}).status_code == 422


def test_service_type_and_invoice_are_tidied_and_limited(client, make):
    p = make(service_type="  Wedding   photo  ", invoice_number="  A  1 ")
    assert p["service_type"] == "Wedding photo" and p["invoice_number"] == "A 1"
    assert client.post("/api/projects", json={"name": "x", "service_type": "w" * 81}).status_code == 422
    assert client.post("/api/projects", json={"name": "x", "invoice_number": "1" * 61}).status_code == 422


def _order(client, ids, **params):
    return [p["name"] for p in client.get("/api/projects", params=params).json() if p["id"] in ids]


def test_default_list_is_sorted_by_service_type_then_day_started(client, make):
    wed_old = make(name="wed old", service_type="Wedding", started_at="2026-01-01")
    wed_new = make(name="wed new", service_type="wedding", started_at="2026-05-01")  # same type, other case
    event = make(name="event", service_type="Event", started_at="2026-02-01")
    dam = make(name="dam", service_type="Đám cưới", started_at="2026-02-01")  # Đ sorts with D
    zoom = make(name="zoom", service_type="Zoom", started_at="2026-02-01")
    none_ = make(name="none", started_at="2026-12-01")  # no service type: last, even though it is the newest
    ids = {p["id"] for p in (wed_old, wed_new, event, dam, zoom, none_)}
    assert _order(client, ids) == ["dam", "event", "wed new", "wed old", "zoom", "none"]
    assert _order(client, ids, sort="service") == _order(client, ids)  # that is the default


def test_list_can_still_be_sorted_by_day_started(client, make):
    a = make(name="a", service_type="Zeta", started_at="2026-01-01")
    b = make(name="b", service_type="Alpha", started_at="2026-03-01")
    c = make(name="c", started_at="2026-02-01")
    ids = {a["id"], b["id"], c["id"]}
    assert _order(client, ids, sort="started") == ["b", "c", "a"]
    assert client.get("/api/projects", params={"sort": "name"}).status_code == 422


def test_search_and_filter_work_with_the_service_sort(client, make):
    x = make(name="Beta one", service_type="B-type", status="service_done")
    y = make(name="Beta two", service_type="A-type", status="service_done")
    make(name="Beta three", service_type="A-type", status="started")
    got = [p["name"] for p in client.get("/api/projects", params={"q": "beta", "status": "service_done"}).json() if p["id"] in (x["id"], y["id"])]
    assert got == ["Beta two", "Beta one"]


def test_service_type_suggestions_are_unique_sorted_and_skip_empty(client, make):
    make(service_type="Wedding")
    make(service_type="wedding")
    make(service_type="Đám cưới")
    make(service_type="Event")
    make()
    names = client.get("/api/service-types").json()
    assert names.count("Wedding") + names.count("wedding") == 1  # one suggestion for both spellings
    assert "" not in names
    mine = [n for n in names if n in ("Đám cưới", "Event", "Wedding", "wedding")]
    assert mine == ["Đám cưới", "Event", mine[2]]  # Đ with D, then E, then W


def test_status_names_in_the_api_did_not_change(client, make):
    """The labels became "1st payment" / "2nd payment" on screen; stored values stay the same so old data still works."""
    p = make(status="first_payment_done")
    assert client.get(f"/api/projects/{p['id']}").json()["status"] == "first_payment_done"


def test_contract_value_and_payment_amounts(client, make):
    p = make()
    assert (p["contract_value"], p["first_payment_amount"], p["second_payment_amount"], p["quote_id"]) == (0, 0, 0, None)
    url = f"/api/projects/{p['id']}"
    r = client.patch(url, json={"contract_value": 12_500_000, "first_payment_amount": 6_000_000}).json()
    assert (r["contract_value"], r["first_payment_amount"], r["second_payment_amount"]) == (12_500_000, 6_000_000, 0)
    assert client.patch(url, json={"name": "Renamed"}).json()["contract_value"] == 12_500_000  # untouched by other edits
    assert client.patch(url, json={"contract_value": 0}).json()["contract_value"] == 0  # 0 clears it
    for bad in (-1, 1.5, 10**13, "abc"):
        assert client.patch(url, json={"contract_value": bad}).status_code == 422, bad
    assert client.get(url).json()["first_payment_amount"] == 6_000_000


# ---------- things typed in unusual ways ----------

@pytest.mark.parametrize("day", ["0026-05-05", "0202-05-05", "1999-12-31", "2101-01-01"])
def test_a_year_typed_wrong_is_refused(client, project, day):
    assert client.post("/api/projects", json={"name": "A", "started_at": day}).status_code == 422
    for field in ("started_at", "first_payment_at", "second_payment_at"):
        r = client.patch(f"/api/projects/{project['id']}", json={field: day})
        assert r.status_code == 422 and "between 2000 and 2100" in r.json()["detail"][0]["msg"]
    assert client.post("/api/quotes", json={"quote_date": day}).status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "\n\t"])
def test_a_name_of_only_spaces_is_refused(client, project, name):
    assert client.post("/api/projects", json={"name": name}).status_code == 422
    assert client.patch(f"/api/projects/{project['id']}", json={"name": name}).status_code == 422


def test_vietnamese_typed_as_letters_plus_marks_is_still_found(client):
    name, service = "Đám cưới Hạnh Nguyên", "Cưới hỏi"
    split = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731
    a = client.post("/api/projects", json={"name": split(name), "service_type": split(service)}).json()
    b = client.post("/api/projects", json={"name": "Khác hẳn", "service_type": service}).json()
    try:
        assert a["name"] == name and a["service_type"] == service  # stored one way
        for typed in (name, split(name), "cưới hạnh", split("HẠNH")):
            assert [p["id"] for p in client.get("/api/projects", params={"q": typed}).json()] == [a["id"]], typed
        assert client.get("/api/service-types").json().count(service) == 1
    finally:
        client.delete(f"/api/projects/{a['id']}")
        client.delete(f"/api/projects/{b['id']}")


# ---------- searching ----------

def test_search_works_without_accents_and_in_every_detail(client):
    def new(**body):
        return client.post("/api/projects", json=body).json()["id"]

    wedding = new(name="Đám cưới Hạnh & Quân", service_type="Cưới hỏi", invoice_number="HĐ-0042")
    menu = new(name="Thực đơn mùa hè", service_type="F&B photo", description="From quotation 00012\nCustomer: Nhà hàng Đầm Sen\nContact: 0905 123 456")
    try:
        def found(q):
            return [i for i in (p["id"] for p in client.get("/api/projects", params={"q": q}).json()) if i in (wedding, menu)]

        for typed in ("dam cuoi", "DAM CUOI", "  hanh  &  quan ", "đám cưới", "cuoi hoi", "hd-0042", "HĐ-0042"):
            assert found(typed) == [wedding], typed
        for typed in ("dam sen", "Đầm Sen", "0905 123", "f&b", "00012"):
            assert found(typed) == [menu], typed
        assert sorted(found("dam")) == sorted([wedding, menu])  # without accents: both "Đám" and "Đầm"
        assert found("đám") == [wedding] and found("đầm") == [menu]  # with accents: only what was meant
        assert found("khong co") == []
    finally:
        client.delete(f"/api/projects/{wedding}")
        client.delete(f"/api/projects/{menu}")


# ---------- answers when something is wrong ----------

@pytest.mark.parametrize("body", [b'{"name": "x \\ud83d"}', b'{"name": "x", "contract_value": NaN}'], ids=["half an emoji", "not a number"])
def test_values_that_cannot_be_repeated_are_still_refused_properly(client, body):
    r = client.post("/api/projects", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"][0]["msg"] and "input" not in r.json()["detail"][0]


@pytest.mark.parametrize("error,status,words", [
    (RuntimeError("boom at line 12"), 500, "Try again"),
    (OSError(28, "No space left on device"), 507, "disk is full"),
    (sqlite3.OperationalError("database or disk is full"), 507, "disk is full"),
])
def test_an_unexpected_error_is_explained_in_plain_words(monkeypatch, error, status, words):
    from fastapi.testclient import TestClient

    from app import stats
    from app.main import app

    def fail(*_):
        raise error

    monkeypatch.setattr(stats, "compute", fail)
    r = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False).get("/api/stats?year=2026&index=1")
    assert r.status_code == status and words in r.json()["detail"] and "boom" not in r.text
