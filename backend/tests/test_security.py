import pytest

from app.main import WEB_DIST

SELF = "http://127.0.0.1:8765"
EVIL = "https://evil.example"


def test_normal_requests_work(client):
    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "localhost", "[::1]:8765"])
def test_loopback_host_names_are_served(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "192.168.1.5:8765", "127.0.0.1.evil.example", ""])
def test_other_host_names_are_refused(client, host):
    r = client.get("/api/projects", headers={"Host": host})
    assert r.status_code == 400  # DNS rebinding: a hostile name pointing at 127.0.0.1


def test_data_changing_request_from_another_site_is_refused_and_does_nothing(client):
    before = len(client.get("/api/projects").json())
    r = client.post("/api/projects", json={"name": "planted"}, headers={"Origin": EVIL})
    assert r.status_code == 403
    assert len(client.get("/api/projects").json()) == before


def test_file_upload_from_another_site_is_refused(client, project):
    r = client.post(
        f"/api/projects/{project['id']}/documents",
        data={"slot": "1"}, files={"file": ("x.docx", b"x", "application/octet-stream")},
        headers={"Origin": EVIL},
    )
    assert r.status_code == 403  # a plain HTML form on another site can send exactly this


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_edits_and_deletes_from_another_site_are_refused(client, project, method):
    kwargs = {"json": {"name": "hacked"}} if method == "patch" else {}
    r = getattr(client, method)(f"/api/projects/{project['id']}", headers={"Origin": EVIL}, **kwargs)
    assert r.status_code == 403
    assert client.get(f"/api/projects/{project['id']}").json()["name"] == "Test project"


def test_another_local_app_on_a_different_port_is_refused_too(client):
    assert client.post("/api/projects", json={"name": "x"}, headers={"Origin": "http://localhost:3000"}).status_code == 403
    assert client.post("/api/projects", json={"name": "x"}, headers={"Origin": "null"}).status_code == 403


def test_the_apps_own_page_may_change_data(client):
    r = client.post("/api/projects", json={"name": "from the app"}, headers={"Origin": SELF})
    assert r.status_code == 201
    client.delete(f"/api/projects/{r.json()['id']}", headers={"Origin": SELF})


def test_tools_without_an_origin_header_still_work(client):
    r = client.post("/api/projects", json={"name": "from curl"})
    assert r.status_code == 201
    client.delete(f"/api/projects/{r.json()['id']}")


def test_reads_are_not_blocked_by_origin(client):
    assert client.get("/api/projects", headers={"Origin": EVIL}).status_code == 200  # the browser stops cross-site reads


def test_protective_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "content-security-policy" not in h  # not applied to API responses (uploaded PDFs etc.)


@pytest.mark.skipif(not WEB_DIST.exists(), reason="the frontend has not been built")
def test_the_apps_pages_carry_a_content_security_policy(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_answers_are_never_kept_by_the_browser(client, project):
    """The number of a deleted document can be given to a new one: "Open original" would show the old file."""
    d = client.post(f"/api/projects/{project['id']}/documents", data={"slot": "1"}, files={"file": ("a.png", b"x")}).json()
    for path in ("/api/projects", f"/api/documents/{d['id']}/file"):
        assert client.get(path).headers["cache-control"] == "no-store"
