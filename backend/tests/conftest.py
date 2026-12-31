import os
import sys
import tempfile
from pathlib import Path

# The app reads its data folder at import time, so point it at a throwaway folder first.
_tmp = tempfile.mkdtemp(prefix="fastdocs-test-")
os.environ["FASTDOCS_DATA_DIR"] = _tmp
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import time  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import extract, i18n  # noqa: E402
from app.main import app  # noqa: E402

i18n.use("en")  # the tests look for the English texts, as they stand in the code; test_language.py has the rest


@pytest.fixture(scope="session")
def client():
    return TestClient(app, base_url="http://127.0.0.1:8765")


@pytest.fixture
def project(client):
    r = client.post("/api/projects", json={"name": "Test project"})
    assert r.status_code == 201
    yield r.json()
    client.delete(f"/api/projects/{r.json()['id']}")


@pytest.fixture
def wait_done(client):
    def wait(project_id: int, timeout: float = 15):
        end = time.time() + timeout
        while time.time() < end:
            docs = client.get(f"/api/projects/{project_id}").json()["documents"]
            if all(d["status"] in ("done", "failed") for d in docs):
                return docs
            time.sleep(0.05)
        raise AssertionError("scan did not finish in time")

    return wait


class StubEngine:
    """Stands in for PaddleOCR + VietOCR: returns fixed lines with boxes."""

    def read(self, pil):
        def box(y, x1, x2):
            return [x1, y, x2, y + 30]

        return [
            {"text": "Số hợp đồng:", "score": 0.97, "box": box(100, 50, 300), "rotated": False},
            {"text": "01/2026/HĐDV", "score": 0.91, "box": box(102, 320, 600), "rotated": False},
            {"text": "Bên A: Công ty TNHH Alpha", "score": 0.72, "box": box(160, 50, 700), "rotated": False},
            {"text": "Just a sentence without a label", "score": 0.95, "box": box(220, 50, 700), "rotated": False},
        ]


@pytest.fixture
def no_ocr_packages(monkeypatch):
    """As on a computer where PaddleOCR was never installed (this one may well have it)."""
    monkeypatch.setitem(sys.modules, "paddleocr", None)  # makes "import paddleocr" fail
    monkeypatch.setattr(extract, "_engine", None)


@pytest.fixture
def stub_ocr(monkeypatch):
    monkeypatch.setattr(extract, "get_engine", lambda: StubEngine())
