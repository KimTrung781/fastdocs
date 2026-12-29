"""The installer's build helpers, tested on any OS (the real build runs on Windows)."""
import importlib.util
import json
import os
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"


def load(name):
    spec = importlib.util.spec_from_file_location(name, BUILD / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bw():
    return load("build_windows")


def touch(path: Path, size: int = 10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


# ---------- trimming ----------

def test_trim_removes_only_what_the_app_never_uses(tmp_path):
    trim = load("trim_python").trim
    sp = tmp_path / "site-packages"
    unused = ["paddle/include/paddle/very/deep/header.h", "torch/include/ATen/a.h", "torch/lib/torch.lib", "paddle/libs/paddle.pdb",
              "pkg/__pycache__/m.cpython-311.pyc", "numpy/_core/tests/test_a.py", "pandas/tests/test_b.py", "torch/test/t.py"]
    needed = ["paddle/libs/libpaddle.dll", "paddle/base/core.pyd", "torch/lib/torch_cpu.dll", "torch/__init__.py",
              "numpy/_core/multiarray.py", "numpy/testing/__init__.py", "pandas/core/frame.py", "vietocr/tool/predictor.py"]
    for f in unused + needed:
        touch(sp / f, 100)
    freed = trim(sp)
    assert freed >= 100 * len(unused)
    assert not any((sp / f).exists() for f in unused)
    assert all((sp / f).exists() for f in needed), "trim removed something the app needs"
    assert trim(sp) == 0  # safe to run twice


# ---------- embedded Python ----------

def test_pth_file_lets_embedded_python_see_site_packages(tmp_path, bw):
    pth = bw.write_pth(tmp_path, "3.11.9")
    assert pth.name == "python311._pth"
    lines = pth.read_text().splitlines()
    assert lines == ["python311.zip", ".", "Lib\\site-packages", "import site"]
    assert (tmp_path / "Lib" / "site-packages").is_dir()


def test_vc_runtime_is_copied_only_when_needed(tmp_path, bw):
    py, system = tmp_path / "py", tmp_path / "System32"
    py.mkdir()
    for name in ("msvcp140.dll", "vcruntime140_1.dll", "concrt140.dll"):
        touch(system / name)
    touch(py / "vcruntime140.dll", 5)  # Python's own copy must not be overwritten
    touch(system / "vcruntime140.dll", 99)
    copied, missing = bw.copy_vc_runtime(py, system)
    assert sorted(copied) == ["concrt140.dll", "msvcp140.dll", "vcruntime140_1.dll"]
    assert (py / "vcruntime140.dll").stat().st_size == 5
    assert "vcomp140.dll" in missing and "msvcp140.dll" not in missing


def test_a_long_build_folder_is_refused(bw):
    bw.check_work_path(Path(r"C:\fdbuild"))
    with pytest.raises(SystemExit, match="too long"):
        bw.check_work_path(Path(r"C:\Users\Someone\OneDrive - University\Documents\fastdocs-build"))


def test_building_is_refused_off_windows(bw):
    import argparse

    if os.name != "nt":
        with pytest.raises(SystemExit, match="Windows"):
            bw.preflight(argparse.Namespace(allow_non_windows=False))


def test_stage_markers_skip_finished_work(tmp_path, bw):
    marker = tmp_path / ".done"
    assert not bw.stage_done(marker, "v1")
    bw.mark_done(marker, "v1")
    assert bw.stage_done(marker, "v1") and not bw.stage_done(marker, "v2")


# ---------- the offline self-test ----------

def test_self_test_image_contains_the_text_to_read():
    pm = load("prefetch_models")
    if not any(os.path.exists(f) for f in pm.FONTS):
        pytest.skip("no font with Vietnamese letters on this machine")
    img = pm.make_test_image()
    assert img.size == (900, 130)
    assert img.convert("L").getextrema()[0] < 100  # something dark was drawn on the white page


def test_blocked_network_refuses_outside_connections_but_not_local_ones():
    pm = load("prefetch_models")
    real = (socket.socket.connect, socket.socket.connect_ex)
    try:
        pm.block_network()
        s = socket.socket()
        with pytest.raises(OSError, match="blocked"):
            s.connect(("93.184.216.34", 443))
        with pytest.raises(OSError, match="blocked"):
            s.connect_ex(("huggingface.co", 443))
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        s.connect(server.getsockname())  # local traffic still works
        s.close(), server.close()
    finally:
        socket.socket.connect, socket.socket.connect_ex = real


# ---------- the packaging configuration ----------

def test_dependency_lists_do_not_drift_apart():
    def names(path):
        out = set()
        for line in path.read_text().splitlines():
            line = line.split("#")[0].strip()
            if line:
                out.add(line.replace("[standard]", "").split("=")[0].split(">")[0].split("<")[0].strip().lower())
        return out

    bundle = names(BUILD / "requirements-bundle.txt")
    needed = names(ROOT / "backend" / "requirements.txt") | names(ROOT / "backend" / "requirements-ocr.txt")
    assert needed <= bundle, f"missing from the installer bundle: {needed - bundle}"
    assert {"torch", "paddlepaddle", "paddleocr", "einops", "gdown"} <= bundle


def test_installer_is_one_click_per_user_with_shortcuts_and_keeps_data():
    cfg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["build"]
    nsis = cfg["nsis"]
    assert cfg["npmRebuild"] is False  # no npm install inside the staging folder
    assert nsis["oneClick"] is True and nsis["perMachine"] is False  # no wizard, no administrator password
    assert nsis["createDesktopShortcut"] and nsis["createStartMenuShortcut"] and nsis["runAfterFinish"]
    assert nsis["deleteAppDataOnUninstall"] is False  # uninstalling must never delete documents
    assert cfg["win"]["target"][0]["arch"] == ["x64"]
    for icon in (cfg["win"]["icon"], nsis["installerIcon"], nsis["uninstallerIcon"]):
        assert (ROOT / icon).exists()
    for r in cfg["extraResources"]:  # electron-builder reads these relative to its project folder
        assert not Path(r["from"]).is_absolute() and "${" not in r["from"], r
    shipped = {r["to"] for r in cfg["extraResources"]}
    assert shipped == {"backend", "frontend/dist", "python", "models"}  # the layout main.js and security.py expect


# ---------- keeping the build small ----------

def test_the_disk_check_explains_the_ways_around_it(bw, tmp_path, monkeypatch):
    import argparse
    import shutil as sh

    short = Path("/tmp/fdw-test") if os.name != "nt" else Path(r"C:\fdw-test")  # the build refuses long folder names
    monkeypatch.setattr(bw, "WORK", short)
    monkeypatch.setattr(bw.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(bw.shutil, "disk_usage", lambda p: sh._ntuple_diskusage(100 * 1024**3, 95 * 1024**3, 3 * 1024**3))
    with pytest.raises(SystemExit) as e:
        bw.preflight(argparse.Namespace(allow_non_windows=True, ignore_disk_check=False))
    text = str(e.value)
    assert "3.0 GB free" in text and "FASTDOCS_WORK" in text and "--no-compile" in text and "another computer" in text
    bw.preflight(argparse.Namespace(allow_non_windows=True, ignore_disk_check=True))  # the person may override
    monkeypatch.setattr(bw.shutil, "disk_usage", lambda p: sh._ntuple_diskusage(100 * 1024**3, 50 * 1024**3, 50 * 1024**3))
    bw.preflight(argparse.Namespace(allow_non_windows=True, ignore_disk_check=False))  # plenty of room: passes


def test_only_the_finished_installer_is_kept(bw, tmp_path):
    out = tmp_path / "out"
    touch(out / "WiWiPhotography-Setup-0.1.0.exe", 50)
    touch(out / "win-unpacked" / "resources" / "python" / "python.exe", 1000)
    touch(out / "builder-effective-config.yaml", 20)
    freed = bw.tidy_output(out)
    assert freed == 1020
    assert [p.name for p in out.iterdir()] == ["WiWiPhotography-Setup-0.1.0.exe"]


def test_clean_cache_deletes_only_download_caches(bw, tmp_path, monkeypatch):
    work, local = tmp_path / "w", tmp_path / "local"
    monkeypatch.setattr(bw, "WORK", work)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    touch(work / "downloads" / "python.zip", 10)
    touch(local / "electron-builder" / "Cache" / "a.7z", 10)
    touch(work / "app" / "python" / "python.exe", 10)  # the bundled Python must survive
    touch(work / "app" / "models" / "m.bin", 10)
    bw.clean_caches()
    assert not (work / "downloads").exists() and not (local / "electron-builder" / "Cache").exists()
    assert (work / "app" / "python" / "python.exe").exists() and (work / "app" / "models" / "m.bin").exists()


def test_cloud_build_workflow_runs_the_same_script_and_keeps_the_installer():
    import yaml

    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "build-windows.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["installer"]
    assert job["runs-on"] == "windows-latest" and "workflow_dispatch" in (wf.get("on") or wf.get(True))
    steps = job["steps"]
    assert any(s.get("run") == "python build/build_windows.py" for s in steps)
    upload = next(s for s in steps if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["path"].endswith("WiWiPhotography-Setup-*.exe") and upload["with"]["if-no-files-found"] == "error"
    assert len(job["env"]["FASTDOCS_WORK"]) <= 20  # the short-path rule applies in the cloud too
    log = next(s for s in steps if s.get("name", "").startswith("Keep the build log"))
    assert log["if"] == "always()" and log["with"]["path"].endswith("build.log")


# ---------- explaining known installer failures ----------

def test_known_installer_failures_are_explained(bw, capsys):
    cmd = [__import__("sys").executable, "-c", "import sys; print('ERROR: Cannot create symbolic link : privilege not held'); sys.exit(3)"]
    with pytest.raises(SystemExit, match="exit code 3"):
        bw.run_with_hints(cmd, bw.INSTALLER_HINTS)
    out = capsys.readouterr().out
    assert "Cannot create symbolic link" in out and "Developer Mode" in out  # the raw error AND the fix


def test_an_unknown_failure_still_stops_the_build_and_a_success_passes(bw, capsys):
    exe = __import__("sys").executable
    with pytest.raises(SystemExit, match="exit code 1"):
        bw.run_with_hints([exe, "-c", "import sys; print('something odd'); sys.exit(1)"], bw.INSTALLER_HINTS)
    assert ">>>" not in capsys.readouterr().out  # no made-up advice
    bw.run_with_hints([exe, "-c", "print('fine')"], bw.INSTALLER_HINTS)


# ---------- assembling the folder electron-builder packs ----------

def test_staging_copies_the_app_and_leaves_python_and_models_alone(tmp_path, bw):
    root, app = tmp_path / "repo", tmp_path / "work" / "app"
    for f in ["backend/app/main.py", "backend/requirements.txt", "backend/tests/test_x.py", "backend/tools/ocr_spike.py",
              "backend/data/fastdocs.db", "backend/app/__pycache__/main.pyc", "electron/main.js", "frontend/dist/index.html",
              "frontend/src/App.tsx", "build/icon.png", "build/icon.ico", "build/make_icon.py"]:
        touch(root / f)
    (root / "package.json").write_text(json.dumps({
        "name": "fastdocs", "version": "1.2.3", "productName": "WiWiPhotography", "main": "electron/main.js", "author": "WiWiPhotography",
        "scripts": {"dev": "concurrently ..."}, "devDependencies": {"concurrently": "^9", "wait-on": "^8", "electron": "^33"},
        "build": {"appId": "x"}}), encoding="utf-8")
    touch(app / "python" / "python.exe", 7)
    touch(app / "models" / "vietocr" / "w.pth", 7)
    touch(app / "backend" / "app" / "stale_old_file.py")  # from an earlier build

    bw.sync_app_files(root, app)
    present = lambda *p: (app.joinpath(*p)).exists()
    assert present("backend", "app", "main.py") and present("electron", "main.js") and present("frontend", "dist", "index.html")
    assert present("build", "icon.png") and present("build", "icon.ico") and present("package.json")
    staged = json.loads((app / "package.json").read_text(encoding="utf-8"))
    assert staged["version"] == "1.2.3" and staged["build"] == {"appId": "x"} and staged["main"] == "electron/main.js"
    assert "devDependencies" not in staged and "scripts" not in staged  # electron-builder must have nothing to npm-install
    assert not present("backend", "tests") and not present("backend", "tools") and not present("backend", "data")
    assert not present("backend", "app", "__pycache__") and not present("backend", "app", "stale_old_file.py")
    assert not present("frontend", "src") and not present("build", "make_icon.py")  # only what runs, nothing else
    assert (app / "python" / "python.exe").read_bytes() == b"x" * 7 and present("models", "vietocr", "w.pth")
    bw.sync_app_files(root, app)  # running it again is harmless


# ---------- moving to another computer ----------

def test_copying_the_data_folder_to_another_computer_brings_everything(tmp_path):
    """Copying the data folder by hand (for a computer where the app can't be opened) brings everything along."""
    import io
    import shutil
    import subprocess
    import sys
    import textwrap

    from docx import Document

    buf = io.BytesIO()
    d = Document()
    d.add_paragraph("Số hợp đồng: 01/2026/HĐDV")
    d.save(buf)
    (tmp_path / "sample.docx").write_bytes(buf.getvalue())
    old, new = tmp_path / "old-pc", tmp_path / "new-pc"
    backend = ROOT / "backend"

    def run(data_dir, script):
        env = {**os.environ, "FASTDOCS_DATA_DIR": str(data_dir)}
        r = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=backend, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    run(old, f"""
        import time
        from fastapi.testclient import TestClient
        from app.main import app
        c = TestClient(app, base_url="http://127.0.0.1:8765")
        pid = c.post("/api/projects", json={{"name": "Hợp đồng Alpha", "started_at": "2026-03-15"}}).json()["id"]
        data = open(r"{tmp_path / 'sample.docx'}", "rb").read()
        c.post(f"/api/projects/{{pid}}/documents", data={{"slot": "1"}}, files={{"file": ("sample.docx", data)}})
        c.post("/api/templates", data={{"name": "Mẫu"}}, files={{"file": ("sample.docx", data)}})
        for _ in range(100):
            if all(d["status"] == "done" for d in c.get(f"/api/projects/{{pid}}").json()["documents"]): break
            time.sleep(0.1)
        """)
    shutil.copytree(old, new)  # what the person does: copy the folder to the other PC
    shutil.rmtree(old)  # ...which no longer exists there

    out = run(new, """
        from fastapi.testclient import TestClient
        from app.main import app
        c = TestClient(app, base_url="http://127.0.0.1:8765")
        p = c.get("/api/projects").json()[0]
        assert p["name"] == "Hợp đồng Alpha" and p["started_at"] == "2026-03-15" and len(p["documents"]) == 1
        doc = p["documents"][0]
        assert c.get(f"/api/documents/{doc['id']}/file").status_code == 200  # the uploaded file came along
        assert any(x["value"] == "01/2026/HĐDV" for x in c.get(f"/api/projects/{p['id']}/params").json())
        t = c.get("/api/templates").json()[0]
        gen = c.post(f"/api/templates/{t['id']}/generate", json={"values": {}})
        assert gen.status_code == 200 and gen.content[:2] == b"PK"  # a template still produces a Word file
        print("moved-ok")
        """)
    assert "moved-ok" in out


# ---------- the guide for the people who install ----------

def test_install_guide_names_the_current_installer_in_both_languages(tmp_path):
    from docx import Document

    mk = load("make_install_guide")
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    sections = mk.guide(version)
    md = mk.to_markdown(sections)
    assert f"WiWiPhotography-Setup-{version}.exe" in md and "Windows protected your PC" in md
    assert "Cài đặt WiWiPhotography" in md and "Nhấp đúp" in md
    out = tmp_path / "guide.docx"
    mk.to_docx(sections, out)
    text = "\n".join(p.text for p in Document(str(out)).paragraphs)
    assert f"WiWiPhotography-Setup-{version}.exe" in text and "Cài đặt WiWiPhotography" in text
    assert text.count("Double-click") >= 1 and "%APPDATA%\\WiWiPhotography" in text
    assert [len(s["steps"]) for s in sections] == [5, 5]  # "5 steps" in the headings must stay true
    assert "Back up now" in md and "Restore from a backup file" in md and "Sao lưu" in md
    assert "Google Drive" in md and "Download anyway" in md and "Keep anyway" in md and "Vẫn tải xuống" in md  # the warnings people will meet


# ---------- knowing where a build stopped ----------

def test_stage_selection_keeps_the_right_order(bw):
    every = bw.STAGES
    assert bw.select_stages() == every
    assert bw.select_stages(no_compile=True) == [s for s in every if s != "compile"]
    assert bw.select_stages(start="stage") == ["stage", "installer"]
    assert bw.select_stages(start="models", no_compile=True) == ["models", "stage", "installer"]
    assert bw.select_stages(only=["installer", "models"]) == ["models", "installer"]  # always in build order


def test_tee_writes_to_the_screen_and_the_log_and_survives_an_old_console(bw, tmp_path):
    import io

    log = io.StringIO()
    screen = io.TextIOWrapper(io.BytesIO(), encoding="ascii", errors="strict", newline="\n")  # cannot show Vietnamese letters
    tee = bw.Tee(screen, log)
    tee.write("Số hợp đồng ok\n")  # must not raise
    tee.flush()
    assert log.getvalue() == "Số hợp đồng ok\n"  # the log keeps the real text
    assert screen.buffer.getvalue().decode("ascii") == "S? h?p ??ng ok\n"  # the screen shows a readable fallback


def test_what_a_command_prints_is_kept_even_with_vietnamese_letters(bw, capsys):
    import sys

    # -I ignores the PYTHON... settings, as the embeddable Python does
    code, text = bw.stream([sys.executable, "-I", "-c", "import sys; print('Phương đã cài'); print('lỗi ở đây', file=sys.stderr)"],
                           env={"PATH": "", "LANG": "C", "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")})
    assert code == 0 and "Phương đã cài" in text and "lỗi ở đây" in text
    assert "Phương đã cài" in capsys.readouterr().out


def run_build(bw, monkeypatch, tmp_path, fail_in=None, capsys=None):
    """Run main() with every stage replaced by a recorder (optionally one that fails)."""
    import sys

    work = tmp_path / "work"  # its own: on Windows an earlier test's open log file could not be deleted
    monkeypatch.setattr(bw, "WORK", work)
    monkeypatch.setattr(bw, "APP", work / "app")
    monkeypatch.setattr(bw, "preflight", lambda args: work.mkdir(parents=True, exist_ok=True))
    ran = []

    def fake(name):
        def stage(*a, **k):
            ran.append(name)
            if name == fail_in:
                raise SystemExit(f"{name} went wrong: something specific")
        return stage

    for name in ("frontend", "python", "packages", "runtime", "trim", "compile", "models", "stage", "installer"):
        monkeypatch.setattr(bw, f"stage_{name}", fake(name))
    monkeypatch.setattr(sys, "argv", ["build_windows.py", "--from", "trim"])
    saved = sys.stdout, sys.stderr
    try:
        try:
            code = bw.main()
        except SystemExit as e:
            code = e.code
    finally:
        sys.stdout.flush()
        sys.stdout, sys.stderr = saved
    return ran, code, (work / "build.log").read_text(encoding="utf-8")


def test_a_finished_build_says_so_in_the_log(bw, monkeypatch, tmp_path):
    ran, code, log = run_build(bw, monkeypatch, tmp_path)
    assert ran == ["trim", "compile", "models", "stage", "installer"] and code == 0
    assert "Stages: trim, compile, models, stage, installer" in log and "Build finished OK" in log
    assert "[stage 'installer' finished]" in log


def test_a_failed_build_names_the_stage_and_the_reason_in_the_log(bw, monkeypatch, tmp_path):
    ran, code, log = run_build(bw, monkeypatch, tmp_path, fail_in="models")
    assert ran == ["trim", "compile", "models"]  # nothing after the failure ran
    assert "STOPPED during the 'models' stage" in log and "models went wrong: something specific" in log
    assert "Build finished OK" not in log
    assert code and "models went wrong" in str(code)  # and the exit code is not a success


def test_the_batch_file_checks_the_result_straight_after_python_and_pauses_once():
    bat = (BUILD / "build-installer.bat").read_text(encoding="utf-8").splitlines()
    run_line = next(i for i, l in enumerate(bat) if "build_windows.py" in l)
    assert bat[run_line + 1].strip().startswith("if errorlevel 1")  # nothing in between can reset the exit code
    assert sum(1 for l in bat if l.strip() == "pause") == 3  # missing Python, failure, success: each ends with one pause
    assert "build.log" in "\n".join(bat)


# ---------- electron-builder's signing helper (the "Cannot create symbolic link" failure) ----------

def _sevenzip():
    base = ROOT / "node_modules" / "7zip-bin"
    path = base / ("win" / Path("x64") / "7za.exe" if os.name == "nt" else Path("linux") / "x64" / "7za")
    if not path.exists():
        pytest.skip("7zip-bin is not installed (npm install)")
    return path


def _sevenzip_like_windows(tmp_path, exit_code):
    """On Windows the real 7-Zip is used as is. Elsewhere: this machine's older 7-Zip, minus the -snld option it
    does not know, exiting with `exit_code` the way 7-Zip does when it cannot create symbolic links."""
    real = _sevenzip()
    if os.name == "nt":
        return real
    wrapper = tmp_path / "7za-wrapper"
    count = tmp_path / "unpacked-count.txt"  # how many files 7-Zip really unpacked, to prove a test is not vacuous
    wrapper.write_text(
        '#!/bin/bash\nargs=()\nfor a in "$@"; do [ "$a" = "-snld" ] || args+=("$a"); case "$a" in -o*) out="${a#-o}";; esac; done\n'
        f'"{real}" "${{args[@]}}"\nfind "$out" -type f | wc -l > "{count}"\nexit {exit_code}\n'
    )
    wrapper.chmod(0o755)
    return wrapper


def _make_archive(tmp_path, with_rcedit=True):
    import subprocess

    src = tmp_path / "src"
    if with_rcedit:
        touch(src / "rcedit-x64.exe", 30)
    touch(src / "windows-10" / "x64" / "signtool.exe", 40)
    touch(src / "darwin" / "10.12" / "lib" / "libcrypto.1.0.0.dylib", 50)
    if os.name != "nt":
        (src / "darwin" / "10.12" / "lib" / "libcrypto.dylib").symlink_to("libcrypto.1.0.0.dylib")  # the kind Windows refuses
    archive = tmp_path / "winCodeSign-2.6.0.7z"
    subprocess.run([str(_sevenzip()), "a", "-snl", "-bd", str(archive), "."], cwd=src, check=True, capture_output=True)
    return archive


@pytest.fixture
def seed_env(tmp_path, bw, monkeypatch):
    short = Path("/tmp/fdw-seed") if os.name != "nt" else Path(r"C:\fdw-seed")
    import shutil as sh

    sh.rmtree(short, ignore_errors=True)
    monkeypatch.setattr(bw, "WORK", short)
    yield tmp_path / "cache"
    sh.rmtree(short, ignore_errors=True)


def test_helper_is_installed_even_when_7zip_reports_the_symlink_error(seed_env, tmp_path, bw):
    archive = _make_archive(tmp_path)
    sevenzip = _sevenzip_like_windows(tmp_path, exit_code=2)  # everything unpacks, but it exits with code 2
    fetched = []

    def fetch(url, dest):
        fetched.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(archive.read_bytes())

    assert bw.seed_wincodesign(sevenzip, seed_env, fetch=fetch) is True
    final = seed_env / "winCodeSign" / "winCodeSign-2.6.0"
    assert (final / "rcedit-x64.exe").exists() and (final / "windows-10" / "x64" / "signtool.exe").exists()
    assert fetched == [bw.WINCODESIGN_URL] and bw.WINCODESIGN_URL.endswith("winCodeSign-2.6.0/winCodeSign-2.6.0.7z")
    assert [p.name for p in (seed_env / "winCodeSign").iterdir()] == ["winCodeSign-2.6.0"]  # no half-unpacked folder left


def test_helper_already_in_place_is_left_alone(seed_env, bw):
    final = seed_env / "winCodeSign" / "winCodeSign-2.6.0"
    touch(final / "rcedit-x64.exe", 5)

    def must_not_run(*a, **k):
        raise AssertionError("downloaded or unpacked again")

    assert bw.seed_wincodesign(Path("does-not-exist"), seed_env, fetch=must_not_run) is True


def test_a_bad_archive_is_reported_not_installed(seed_env, tmp_path, bw):
    archive = _make_archive(tmp_path, with_rcedit=False)  # the tool electron-builder needs is missing

    def fetch(url, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(archive.read_bytes())

    assert bw.seed_wincodesign(_sevenzip_like_windows(tmp_path, exit_code=0), seed_env, fetch=fetch) is False
    assert not (seed_env / "winCodeSign" / "winCodeSign-2.6.0").exists()
    assert list((seed_env / "winCodeSign").iterdir()) == []  # and nothing half-done is left behind
    # the archive really was unpacked (not a vacuous pass): its files came out, only the one tool was missing
    if os.name != "nt":
        assert int((tmp_path / "unpacked-count.txt").read_text()) >= 2


def test_cache_location_honours_the_electron_builder_setting(bw, monkeypatch, tmp_path):
    monkeypatch.setenv("ELECTRON_BUILDER_CACHE", str(tmp_path / "elsewhere"))
    assert bw.builder_cache_root() == tmp_path / "elsewhere"
    monkeypatch.delenv("ELECTRON_BUILDER_CACHE")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert bw.builder_cache_root() == tmp_path / "local" / "electron-builder" / "Cache"
