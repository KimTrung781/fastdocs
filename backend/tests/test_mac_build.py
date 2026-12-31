"""The macOS build, tested on any OS (the real build runs on an Apple Silicon Mac)."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
FIXTURE = Path(__file__).parent / "fixtures" / "python_standalone_links.json"


def load(name):
    spec = importlib.util.spec_from_file_location(name, BUILD / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bm():
    return load("build_mac")


# ---------- finding the portable Python ----------

def test_picks_the_arm64_install_only_python_from_a_real_release_listing(bm):
    data = json.loads(FIXTURE.read_text())
    html = "".join(f'<li><a href="{l}">file</a></li>' for l in data["links"])  # the shape of GitHub's release page
    url = bm.pick_python_asset(bm.parse_asset_links(html))
    assert url == (f"https://github.com/astral-sh/python-build-standalone/releases/download/{data['tag']}/"
                   f"cpython-3.11.18%2B{data['tag']}-aarch64-apple-darwin-install_only.tar.gz".replace("%2B", "+"))
    assert "stripped" not in url and "debug" not in url and "x86_64" not in url and "cpython-3.12" not in url


def test_the_newest_patch_version_wins_numerically(bm):
    base = "/astral-sh/python-build-standalone/releases/download/1/"
    links = [f"{base}cpython-3.11.{n}+1-aarch64-apple-darwin-install_only.tar.gz" for n in (9, 18, 2)]
    assert bm.pick_python_asset(links).endswith("cpython-3.11.18+1-aarch64-apple-darwin-install_only.tar.gz")  # 18 > 9, not "9" > "18"


def test_no_matching_python_gives_a_way_out(bm):
    with pytest.raises(SystemExit, match="FASTDOCS_PYTHON_URL"):
        bm.pick_python_asset(["/x/cpython-3.12.1+1-aarch64-apple-darwin-install_only.tar.gz"])


def test_a_pinned_python_url_skips_the_lookup(bm, monkeypatch):
    monkeypatch.setenv("FASTDOCS_PYTHON_URL", "https://example.invalid/py.tar.gz")
    assert bm.find_python_url() == "https://example.invalid/py.tar.gz"


def test_the_known_python_is_used_and_the_newest_only_when_it_is_gone(bm, monkeypatch):
    monkeypatch.delenv("FASTDOCS_PYTHON_URL", raising=False)
    monkeypatch.setattr(bm, "is_there", lambda url: True)
    assert bm.find_python_url() == bm.KNOWN_PYTHON and bm.pick_python_asset([bm.KNOWN_PYTHON.removeprefix("https://github.com")])

    asked = []
    monkeypatch.setattr(bm, "is_there", lambda url: False)
    monkeypatch.setattr(bm.urllib.request, "urlopen", lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(OSError):
        bm.find_python_url()
    assert asked  # it went on to look the newest one up


# ---------- stages and checks ----------

def test_stage_selection(bm):
    assert bm.select_stages() == bm.STAGES and "runtime" not in bm.STAGES  # no Windows-only C++ runtime stage
    assert bm.select_stages(start="stage") == ["stage", "installer"]
    assert bm.select_stages(no_compile=True) == [s for s in bm.STAGES if s != "compile"]


def test_building_is_refused_off_apple_silicon_and_points_to_the_cloud(bm):
    import sys

    if sys.platform != "darwin":
        with pytest.raises(SystemExit) as e:
            bm.preflight(argparse.Namespace(allow_non_mac=False, ignore_disk_check=False))
        assert "Apple chip" in str(e.value) and "build-mac.yml" in str(e.value)


def test_only_the_dmg_is_kept(bm, tmp_path):
    out = tmp_path / "out"
    (out / "mac-arm64" / "WiWiPhotography.app").mkdir(parents=True)
    (out / "mac-arm64" / "WiWiPhotography.app" / "big").write_bytes(b"x" * 500)
    (out / "WiWiPhotography-0.1.0-arm64.dmg").write_bytes(b"d" * 10)
    (out / "builder-debug.yml").write_text("x")
    assert bm.tidy_output(out) > 500
    assert [p.name for p in out.iterdir()] == ["WiWiPhotography-0.1.0-arm64.dmg"]


def test_site_packages_location(bm, tmp_path):
    assert bm.site_packages(tmp_path / "python") == tmp_path / "python" / "lib" / "python3.11" / "site-packages"


def test_compiled_files_never_need_rewriting_inside_the_signed_app(bm, tmp_path, monkeypatch):
    commands = []
    monkeypatch.setattr(bm.subprocess, "run", lambda cmd, **_: commands.append(cmd) or argparse.Namespace(returncode=0))
    bm.stage_compile(tmp_path)
    assert all("-f" in c and "unchecked-hash" in c for c in commands) and len(commands) == 2
    assert commands[0][-1].endswith("site-packages") and "-x" not in commands[0]
    assert commands[1][commands[1].index("-x") + 1] == "site-packages"  # not compiled a second time


# ---------- the signing hook ----------

NODE = shutil.which("node")


def run_hook(tmp_path, platform, codesign_exit=0):
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    calls = tmp_path / "codesign.calls"
    calls.write_text("")
    script = fake / "codesign"
    script.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\nexit {codesign_exit}\n')
    script.chmod(0o755)
    code = ("require(process.argv[1]).default({electronPlatformName: process.argv[2], appOutDir: '/out', "
            "packager: {appInfo: {productFilename: 'WiWiPhotography'}}}).then(() => process.exit(0), () => process.exit(7))")
    r = subprocess.run([NODE, "-e", code, str(BUILD / "mac-adhoc-sign.js"), platform],
                       env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}, capture_output=True, text=True)
    return r.returncode, calls.read_text().splitlines()


@pytest.mark.skipif(not NODE or os.name == "nt", reason="needs node and a POSIX shell")
def test_the_hook_signs_ad_hoc_and_then_verifies(tmp_path):
    code, calls = run_hook(tmp_path, "darwin")
    assert code == 0
    assert calls == ["--force --deep --sign - /out/WiWiPhotography.app", "--verify --deep --strict /out/WiWiPhotography.app"]


@pytest.mark.skipif(not NODE or os.name == "nt", reason="needs node and a POSIX shell")
def test_the_hook_does_nothing_for_the_windows_build(tmp_path):
    code, calls = run_hook(tmp_path, "win32")
    assert code == 0 and calls == []


@pytest.mark.skipif(not NODE or os.name == "nt", reason="needs node and a POSIX shell")
def test_a_failed_signature_stops_the_build(tmp_path):
    code, calls = run_hook(tmp_path, "darwin", codesign_exit=1)
    assert code == 7 and len(calls) == 1  # failed on the first call, never pretended to verify


# ---------- configuration ----------

def test_mac_installer_configuration():
    cfg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["build"]
    mac, dmg = cfg["mac"], cfg["dmg"]
    assert mac["target"] == [{"target": "dmg", "arch": ["arm64"]}]  # Apple Silicon only: see BUILDING-MAC.md
    assert mac["identity"] is None and mac["hardenedRuntime"] is False  # signed ad hoc by the hook, not by electron-builder
    assert mac["minimumSystemVersion"] == "14.0"  # PyTorch's Apple Silicon build needs macOS 14
    assert mac["artifactName"] == "WiWiPhotography-${version}-${arch}.dmg"
    assert {"x": 390, "y": 190, "type": "link", "path": "/Applications"} in dmg["contents"]  # drag-to-Applications window
    assert (ROOT / "build" / "icon.png").stat().st_size > 0  # electron-builder turns the 1024 px png into the Mac icon


def test_mac_cloud_workflow():
    import yaml

    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "build-mac.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["dmg"]
    assert job["runs-on"] == "${{ inputs.runner }}"
    choice = wf[True]["workflow_dispatch"]["inputs"]["runner"]  # YAML 1.1 reads the key "on" as True
    assert choice["default"] == "macos-15" and choice["options"] == ["macos-15", "macos-26"]  # Apple Silicon; "-intel" labels are not
    assert any(s.get("run") == "python3 build/build_mac.py" for s in job["steps"])
    upload = next(s for s in job["steps"] if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["path"].endswith("WiWiPhotography-*-arm64.dmg") and upload["with"]["if-no-files-found"] == "error"
    log = next(s for s in job["steps"] if s.get("name", "").startswith("Keep the build log"))
    assert log["if"] == "always()" and log["with"]["path"].endswith("build.log")  # a failed build still leaves its log
    assert any("df -h" in s.get("run", "") for s in job["steps"])  # shows the runner's free disk space


def test_the_model_self_test_can_find_a_font_on_a_mac():
    assert "/System/Library/Fonts/Supplemental/Arial.ttf" in load("prefetch_models").FONTS


def test_requirements_resolve_on_apple_silicon_with_the_same_file_as_windows():
    text = (BUILD / "requirements-bundle.txt").read_text()
    assert "paddlepaddle==3.2.0" in text and "torch" in text  # both have Apple Silicon builds (checked against PyPI)


# ---------- the guide for Mac users ----------

def test_mac_install_guide_covers_the_gatekeeper_step_in_both_languages(tmp_path):
    from docx import Document

    mk = load("make_install_guide")
    sections = mk.mac_guide("0.1.0")
    md = mk.to_markdown(sections)
    assert "WiWiPhotography-0.1.0-arm64.dmg" in md and "Open Anyway" in md and "Apple M" in md
    assert "Intel" in md and "macOS 14" in md and "~/Library/Application Support/WiWiPhotography" in md
    assert "Cài đặt WiWiPhotography trên máy Mac" in md and "Vẫn mở" in md and "Control" in md
    assert [len(s["steps"]) for s in sections] == [5, 5]
    out = tmp_path / "g.docx"
    mk.to_docx(sections, out)
    assert "Open Anyway" in "\n".join(p.text for p in Document(str(out)).paragraphs)


def test_the_steps_start_at_one_in_both_languages(tmp_path):
    """The text below them says "continue with step 2"."""
    from docx import Document

    mk = load("make_install_guide")
    for sections in (mk.guide("1.2.3"), mk.mac_guide("1.2.3")):
        mk.to_docx(sections, tmp_path / "g.docx")
        steps = [p for p in Document(str(tmp_path / "g.docx")).paragraphs if p.text[:2] in {f"{n}." for n in range(1, 10)}]
        assert [p.text[:2] for p in steps] == ["1.", "2.", "3.", "4.", "5."] * 2
        assert not any(p.style.name == "List Number" for p in Document(str(tmp_path / "g.docx")).paragraphs)


# ---------- trying the finished app on a real Mac (cloud build) ----------

def test_the_window_address_is_found_only_once_the_app_has_loaded():
    import sys

    def pick(pages):
        r = subprocess.run([sys.executable, str(BUILD / "cdp_page_url.py")], input=json.dumps(pages), capture_output=True, text=True)
        return r.stdout.strip()

    splash = {"type": "page", "title": "WiWiPhotography", "url": "data:text/html;charset=utf-8,..."}
    ready = {"type": "page", "title": "WiWiPhotography", "url": "http://127.0.0.1:41963/#/projects?open=3"}
    assert pick([splash]) == ""  # still "Starting…"
    assert pick([splash, ready]) == "http://127.0.0.1:41963/"
    assert pick([{"type": "page", "title": "Other", "url": "http://127.0.0.1:5/"}, {"type": "service_worker", "title": "WiWiPhotography", "url": "http://127.0.0.1:5/"}]) == ""
    assert pick([]) == ""
    r = subprocess.run([sys.executable, str(BUILD / "cdp_page_url.py")], input="not json", capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""  # the app not answering yet is normal, not an error


@pytest.mark.skipif(os.name == "nt", reason="the bash that comes with Windows only says that no Linux is installed")
def test_the_smoke_test_script_has_no_syntax_errors():
    r = subprocess.run(["bash", "-n", str(BUILD / "smoke_test_mac.sh")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_the_smoke_test_script_checks_what_matters():
    text = (BUILD / "smoke_test_mac.sh").read_text(encoding="utf-8")
    for must in ("codesign --verify --deep --strict", "LSMinimumSystemVersion", "--offline", "api/health", "api/dashboard", "paddlex/.copied-", "export?format=pdf", "export?format=xlsx", "api/stats/export", "api/backup/download"):
        assert must in text, must
    assert text.count("signature_still_valid") >= 3  # checked again after each step that runs the app
    assert text.count("cp -R \"$RES/models\"") == 1  # it tests a copy: the app must stay as it was built


def test_the_mac_workflow_runs_the_smoke_test_after_the_installer_is_saved_and_cannot_fail_the_build():
    import yaml

    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "build-mac.yml").read_text(encoding="utf-8"))["jobs"]["dmg"]["steps"]
    names = [s.get("name", "") for s in steps]
    smoke = next(s for s in steps if s.get("run") == "bash build/smoke_test_mac.sh")
    assert smoke["continue-on-error"] is True
    assert names.index(smoke["name"]) > names.index("Keep the installer")  # the .dmg is already saved when it runs
