"""File names, and stopping together with the app."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import lifeline
from app.templates import _safe_filename
from app.textutil import file_stem

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("typed,name", [
    ("Hợp đồng", "Hợp đồng.docx"),
    ("Hợp đồng.DOCX", "Hợp đồng.docx"),
    ("  a/b\\c:d*e?f\"g<h>i|j\x07k\tl  ", "a b c d e f g h i j k l.docx"),
    ("Con", "_Con.docx"),  # Windows cannot make a file called con.docx
    ("con.ảnh", "_con.ảnh.docx"),
    ("Con gái", "Con gái.docx"),
    ("...", "document.docx"),
    (" .docx", "document.docx"),
    ("", "document.docx"),
])
def test_generated_documents_get_a_name_every_computer_accepts(typed, name):
    assert _safe_filename(typed, "document") == name


def test_long_names_are_cut():
    assert len(file_stem("Hợp đồng chụp ảnh cưới " * 30, "x")) <= 120


@pytest.mark.parametrize("asked_to", [True, False])
def test_the_backend_stops_when_the_app_is_gone_but_only_if_the_app_started_it(tmp_path, asked_to):
    the_app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    env = {**os.environ, "FASTDOCS_DATA_DIR": str(tmp_path), "FASTDOCS_APP_PID": str(the_app.pid) if asked_to else "", "PYTHONDONTWRITEBYTECODE": "1"}
    code = "import time; from app import lifeline; lifeline.stop_with_the_app(); print('up', flush=True); time.sleep(60)"
    backend = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND, env=env, stdout=subprocess.PIPE)
    try:
        assert backend.stdout.readline().strip() == b"up"
        time.sleep(1)
        assert backend.poll() is None  # nothing happens while the app is there
        the_app.kill()  # it gets no chance to say goodbye
        the_app.wait()
        if asked_to:
            assert backend.wait(timeout=10) == 0
        else:
            time.sleep(1.5)
            assert backend.poll() is None
    finally:
        for process in (the_app, backend):
            process.kill()
            process.wait()
        backend.stdout.close()


def test_a_process_that_cannot_be_watched_does_not_stop_the_backend(monkeypatch):
    stopped = []
    monkeypatch.setattr(lifeline.os, "_exit", stopped.append)
    monkeypatch.setattr(lifeline, "_ended_on_windows", lambda pid: False)
    monkeypatch.setattr(lifeline, "_ended_elsewhere", lambda pid: False)
    lifeline._watch(1)
    assert stopped == []
