from datetime import date, timedelta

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


def test_list_is_sorted_by_day_started_newest_first(client, make):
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
