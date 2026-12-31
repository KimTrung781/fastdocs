"""Try the finished installer on a real Windows computer. The cloud build runs this after building.

    python build\\smoke_test_windows.py [path\\to\\WiWiPhotography-Setup-x.y.z.exe]

It installs the app for the current user (silently), starts it with an empty data folder and asks it to do a few things.
A copy of the installed app in a folder with a Vietnamese name, as for a person whose user name is "Phương", has to read a
test picture too: once with the network blocked, and once as the running app.

It is meant for the cloud build's throw-away computer: on your own PC it would install over your copy of the app.
(Your data would not be touched: the test uses its own data folder.)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEBUG_PORT = 9333
failed: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'} {what}" + (f"  [{detail}]" if detail and not ok else ""), flush=True)
    if not ok:
        failed.append(what)
    return ok


def find_installer(work: Path) -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    found = sorted((work / "out").glob("WiWiPhotography-Setup-*.exe"))
    if not found:
        raise SystemExit(f"No installer found in {work / 'out'}")
    return found[-1]


def find_installed(programs: Path) -> Path | None:
    return next(iter(sorted(programs.glob("*/WiWiPhotography.exe"))), None)


# ---------- talking to the running app ----------

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy: it is this computer


def call(url: str, data: bytes | None = None, content_type: str = "application/json", method: str | None = None) -> bytes:
    headers = {"Content-Type": content_type} if data is not None else {}
    with _opener.open(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=120) as r:
        return r.read()


def send(url: str, body: dict) -> dict:
    return json.loads(call(url, json.dumps(body).encode()))


def upload(url: str, fields: dict[str, str], name: str, content: bytes) -> dict:
    """A form with one file, as the app's own window sends it."""
    edge = uuid.uuid4().hex
    parts = [f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n".encode() + content + f"\r\n--{edge}--\r\n".encode())
    return json.loads(call(url, b"".join(parts), f"multipart/form-data; boundary={edge}"))


def app_url(seconds: int = 120) -> str | None:
    """The address of the app's window, asked through Chromium's debugging port."""
    for _ in range(seconds):
        try:
            for page in json.loads(call(f"http://127.0.0.1:{DEBUG_PORT}/json")):
                url = page.get("url", "")
                if page.get("type") == "page" and url.startswith("http://127.0.0.1:"):
                    return url.split("#")[0].rstrip("/") + "/"
        except (OSError, ValueError):
            pass
        time.sleep(1)
    return None


def is_gone(url: str, seconds: int = 15) -> bool:
    """The backend must stop with the app: left behind, it would keep the files a newer version has to replace."""
    for _ in range(seconds):
        try:
            call(url + "api/health")
        except OSError:
            return True
        time.sleep(1)
    return False


def try_step(what: str, step) -> None:
    try:
        check(bool(step()), what)
    except Exception as e:  # noqa: BLE001 - report and carry on with the other checks
        check(False, what, f"{type(e).__name__}: {e}")


def scan(api: str, picture: bytes) -> bool:
    """Add the picture to a new project and wait until it has been read."""
    pid = send(api + "projects", {"name": "Đám cưới (thử)"})["id"]
    upload(f"{api}projects/{pid}/documents", {"slot": "1"}, "Hợp đồng.png", picture)
    doc = {}
    for _ in range(300):
        doc = json.loads(call(f"{api}projects/{pid}"))["documents"][0]
        if doc["status"] in ("done", "failed"):
            break
        time.sleep(1)
    text = json.loads(call(f"{api}documents/{doc['id']}/text"))["text"]
    print(f"     scan: {doc['status']} {doc['error']} read {text!r}")
    return doc["status"] == "done" and "2026" in text


def use_the_app(url: str, picture: bytes) -> None:
    api = url + "api/"
    try_step("the backend answers", lambda: json.loads(call(api + "health"))["ok"])
    try_step("the database works", lambda: "counts" in json.loads(call(api + "dashboard")))

    def quote_exports():
        qid = send(api + "quotes", {"quote_date": "2026-01-01", "items": [{"description": "Ảnh", "qty": 2, "unit_price": 1000}]})["id"]
        return (call(f"{api}quotes/{qid}/export?format=pdf").startswith(b"%PDF")
                and call(f"{api}quotes/{qid}/export?format=xlsx").startswith(b"PK"))

    try_step("a quotation exports as PDF and as Excel", quote_exports)
    try_step("the statistics export to Excel",
             lambda: call(api + "stats/export?kind=month&year=2026&index=1").startswith(b"PK"))
    try_step("the installed app reads a picture (OCR)", lambda: scan(api, picture))

    def backup():
        name = json.loads(call(api + "backup", b"", method="POST"))["file"]
        copy = Path(tempfile.mkdtemp()) / name
        copy.write_bytes(call(f"{api}backup/download/{name}"))
        with zipfile.ZipFile(copy) as z:
            return z.testzip() is None

    try_step("a backup can be made and downloaded", backup)


def run_app(exe: Path, data: Path, what: str, use) -> None:
    """Start the app with this data folder, use it, and stop it."""
    app = subprocess.Popen([str(exe), f"--remote-debugging-port={DEBUG_PORT}", f"--user-data-dir={data}"],
                           env={**os.environ, "FASTDOCS_NO_DIALOGS": "1"})
    try:
        url = app_url()
        if check(url is not None, what):
            use(url)
            # as "End task" in Task Manager does: only the app itself, without giving it time to tidy up
            subprocess.run(["taskkill", "/F", "/PID", str(app.pid)], capture_output=True)
            check(is_gone(url), "nothing stays behind when the app is killed")
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(app.pid)], capture_output=True)


def main() -> int:
    if sys.platform != "win32":
        raise SystemExit("This check runs on Windows.")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    work = Path(os.environ.get("FASTDOCS_WORK", r"C:\fdbuild"))
    installer = find_installer(work)
    scratch = Path(tempfile.mkdtemp(prefix="wiwi-smoke-"))

    print(f"Installing {installer.name} silently", flush=True)
    code = subprocess.run([str(installer), "/S"], timeout=900).returncode
    check(code == 0, "the installer finishes", f"exit code {code}")
    exe = find_installed(Path(os.environ["LOCALAPPDATA"]) / "Programs")
    if not check(exe is not None, "WiWiPhotography is installed for this user"):
        return 1
    resources = exe.parent / "resources"
    python = resources / "python" / "python.exe"

    # The app lives in the person's own user folder, so a Vietnamese user name is part of every path inside it.
    # (Short names, because Windows still has programs that stop at paths of 260 letters.)
    phuong = scratch / "Chị Phương"
    shutil.copytree(exe.parent, phuong / "app")
    moved = phuong / "app" / "resources"
    (moved / "build").mkdir()
    shutil.copy2(HERE / "prefetch_models.py", moved / "build" / "prefetch_models.py")
    run = subprocess.run(
        [str(moved / "python" / "python.exe"), "-s", "-X", "utf8", str(moved / "build" / "prefetch_models.py"),
         str(moved / "models"), "--offline"],
        cwd=moved / "backend", capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    print((run.stdout + run.stderr)[-1500:])
    check(run.returncode == 0, "OCR works from a folder with a Vietnamese name, with the network blocked")

    picture = scratch / "scan.png"
    subprocess.run(
        [str(python), "-X", "utf8", "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); from prefetch_models import make_test_image; "
         "make_test_image().save(sys.argv[2])", str(moved / "build"), str(picture)],
        check=True, timeout=300,
    )

    run = subprocess.run(
        [str(moved / "python" / "python.exe"), "-s", "-c", "import pi_heif; print(pi_heif.libheif_version())"],
        capture_output=True, text=True, timeout=120,
    )
    check(run.returncode == 0, "iPhone photos (.heic) can be opened", run.stderr[-300:])

    run_app(exe, scratch / "Dữ liệu của Phương", "the app opens its window and starts its backend",
            lambda url: use_the_app(url, picture.read_bytes()))
    run_app(phuong / "app" / exe.name, phuong / "Dữ liệu", "the app opens for a person with a Vietnamese user name",
            lambda url: try_step("the app reads a picture for a person with a Vietnamese user name (OCR)",
                                 lambda: scan(url + "api/", picture.read_bytes())))

    if failed:
        for log in sorted({*scratch.rglob("backend.log"), *Path(os.environ["APPDATA"]).glob("*/logs/backend.log")}):
            print(f"\n---- the end of {log}:\n" + "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))
    print("\nALL CHECKS PASSED" if not failed else f"\nSOME CHECKS FAILED: {'; '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
