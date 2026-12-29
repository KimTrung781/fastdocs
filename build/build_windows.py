"""Build the WiWiPhotography installer: WiWiPhotography-Setup-<version>.exe (Windows 10/11, 64-bit only).

    build\\build-installer.bat                       everything (30 to 60 minutes the first time: mostly downloads)
    python build\\build_windows.py --stage models    just one stage

Each stage remembers when it is done, so a second build only redoes what changed. The result is one
file that installs on any Windows 10/11 PC with a double-click, with no Python, Node or internet needed.

Stages: frontend, python, packages, runtime, trim, compile, models, stage, installer

Everything is assembled in a SHORT folder (default C:\\fdbuild\\app) that electron-builder then packs:
Windows stops at 260 characters per path, and Paddle's own folders are deeply nested.
"""
from __future__ import annotations

import argparse
import datetime
import faulthandler
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY_VERSION = "3.11.9"  # the last 3.11 release with a Windows "embeddable" package
WORK = Path(os.environ.get("FASTDOCS_WORK", r"C:\fdbuild"))  # SHORT on purpose: Paddle's folders are deeply nested
APP = WORK / "app"  # the project folder electron-builder packs: app files + python + models
STAGES = ["frontend", "python", "packages", "runtime", "trim", "compile", "models", "stage", "installer"]
# Rough peak on the build drive (estimated from package sizes, not measured): Python + packages 1.5 GB,
# models 0.3 GB, electron-builder's unpacked copy of the app 2 GB, the installer being assembled up to 1.5 GB,
# download caches 0.5 GB. Everything but the finished installer (about 1 GB) can be deleted afterwards.
MIN_FREE_GB = 7
MAX_WORK_PATH = 20

# Microsoft's C++ runtime, which torch and paddle need. Shipping a copy next to python.exe means the
# installed app works on a PC that never installed the "Visual C++ Redistributable".
VC_DLLS = [
    "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
    "msvcp140_codecvt_ids.dll", "concrt140.dll", "vcomp140.dll",
]


def log(msg: str) -> None:
    print(f"\n=== {msg}", flush=True)


class Tee:
    """Send everything printed to the screen AND to the build log, so a window that closes cannot hide what happened."""

    def __init__(self, console, logfile):
        self.console, self.logfile = console, logfile
        self.encoding = getattr(console, "encoding", None) or "utf-8"

    def write(self, text: str) -> int:
        try:
            self.console.write(text)
        except UnicodeEncodeError:  # an old console that cannot show Vietnamese letters must not crash the build
            self.console.write(text.encode(self.encoding, "replace").decode(self.encoding, "replace"))
        self.logfile.write(text)
        return len(text)

    def flush(self) -> None:
        self.console.flush()
        self.logfile.flush()

    def isatty(self) -> bool:
        return bool(getattr(self.console, "isatty", lambda: False)())


def start_log(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a", encoding="utf-8", buffering=1)
    handle.write(f"\n\n===== build started {datetime.datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
    sys.stdout, sys.stderr = Tee(sys.stdout, handle), Tee(sys.stderr, handle)
    faulthandler.enable(file=handle)  # if Python itself ever crashes, the log says where
    return handle


def select_stages(only: list[str] | None = None, start: str | None = None, no_compile: bool = False) -> list[str]:
    """Which stages to run, always in the proper order."""
    if only:
        return [s for s in STAGES if s in only]
    stages = STAGES[STAGES.index(start):] if start else list(STAGES)
    return [s for s in stages if not (s == "compile" and no_compile)]


def stream(cmd, cwd: Path | None = None, env: dict | None = None) -> tuple[int, str]:
    """Run a command, passing on each line it prints. Returns its exit code and everything it printed.

    Letting it write to the screen by itself would leave its messages (pip's error, say) out of the build log.
    """
    args = [str(c) for c in cmd]
    if Path(args[0]).stem.lower().startswith("python"):
        # Through a pipe, Windows Python would write in an old code page and fail on Vietnamese letters. It has to be
        # told on the command line: the embeddable Python ignores the PYTHON... environment settings.
        args[1:1] = ["-u", "-X", "utf8"]
    print("  $", " ".join(str(c) for c in cmd), flush=True)
    proc = subprocess.Popen(
        args, cwd=cwd, env={**(env or os.environ), "PYTHONUNBUFFERED": "1"},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    seen: list[str] = []
    for line in proc.stdout:
        print(line, end="", flush=True)
        seen.append(line)
    return proc.wait(), "".join(seen)


def run(cmd, cwd: Path | None = None, env: dict | None = None) -> None:
    code, _ = stream(cmd, cwd, env)
    if code != 0:
        raise SystemExit(f"The command failed (exit code {code}).")


# Known ways the installer step fails on Windows, and what to do about each.
INSTALLER_HINTS = {
    "Cannot create symbolic link": (
        "Windows will not let electron-builder unpack one of its helper tools (the build tried to work around this and could not).\n"
        "Fix it once: turn on\n"
        "  Settings > System > For developers > Developer Mode   (Windows 11: Settings > System > Advanced)\n"
        "or run this build from a Command Prompt opened with 'Run as administrator'. Then run the build again."
    ),
    "ENOSPC": "The drive is full. Free some space (the build needs about 10 GB) and run the build again.",
    "no space left": "The drive is full. Free some space (the build needs about 10 GB) and run the build again.",
}


def run_with_hints(cmd, hints: dict[str, str], cwd: Path | None = None, env: dict | None = None) -> None:
    """Like run(), but when the command fails, explain the failures we know how to fix."""
    code, text = stream(cmd, cwd, env)
    if code != 0:
        for needle, advice in hints.items():
            if needle in text:
                print(f"\n>>> {advice}\n", flush=True)
        raise SystemExit(f"The command failed (exit code {code}).")


def download(url: str, dest: Path, tries: int = 3) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, tries + 1):
        try:
            print(f"  downloading {url}", flush=True)
            part = dest.with_suffix(dest.suffix + ".part")
            with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            part.replace(dest)
            return
        except Exception as e:  # noqa: BLE001
            if attempt == tries:
                raise SystemExit(f"Could not download {url}: {e}\nCheck your internet connection and run the build again.")
            print(f"  failed ({e}); retrying…")
            time.sleep(3 * attempt)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stage_done(marker: Path, value: str) -> bool:
    return marker.exists() and marker.read_text(encoding="utf-8").strip() == value


def mark_done(marker: Path, value: str) -> None:
    marker.write_text(value, encoding="utf-8")


# ---------- checks ----------

def check_work_path(work: Path) -> None:
    if len(str(work)) > MAX_WORK_PATH:
        raise SystemExit(
            f"The build folder {work} is too long. Windows stops at 260 characters per path and Paddle's own\n"
            f"folders are very deep. Use a short one, e.g. C:\\fdbuild (set FASTDOCS_WORK)."
        )


def preflight(args) -> None:
    if sys.platform != "win32" and not args.allow_non_windows:
        raise SystemExit("The installer can only be built on Windows 10/11 (64-bit): it bundles Windows programs.")
    check_work_path(WORK)
    for tool in ("node", "npm", "npx"):
        if not shutil.which(tool):
            raise SystemExit(f"'{tool}' was not found. Install Node.js 20 or newer from https://nodejs.org and try again.")
    WORK.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(WORK).free / 1024**3
    if free_gb < MIN_FREE_GB and not args.ignore_disk_check:
        raise SystemExit(
            f"Only {free_gb:.1f} GB free on the drive of {WORK}; the build needs roughly {MIN_FREE_GB} GB at its peak.\n"
            "Ways around it:\n"
            "  1. Build on a drive with more room (an external SSD works): set FASTDOCS_WORK to a SHORT folder there,\n"
            "     for example   set FASTDOCS_WORK=E:\\fdb\n"
            "  2. Add --no-compile (saves about 0.3 GB), and run with --clean-cache afterwards.\n"
            "  3. Build it on another computer or in the cloud: the finished installer is the same for everyone.\n"
            "     See build\\BUILDING.md. Or, if you think there is enough room, add --ignore-disk-check."
        )


# ---------- stages ----------

def stage_frontend() -> None:
    log("Building the web pages")
    npm = shutil.which("npm")
    run([npm, "install", "--no-audit", "--no-fund"], cwd=ROOT)
    run([npm, "--prefix", "frontend", "install", "--no-audit", "--no-fund"], cwd=ROOT)
    run([npm, "--prefix", "frontend", "run", "build"], cwd=ROOT)


def write_pth(py_dir: Path, version: str) -> Path:
    """Let the embeddable Python see Lib\\site-packages (it ignores everything not listed in this file)."""
    major, minor = version.split(".")[:2]
    pth = py_dir / f"python{major}{minor}._pth"
    pth.write_text(f"python{major}{minor}.zip\n.\nLib\\site-packages\nimport site\n", encoding="utf-8")
    (py_dir / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)
    return pth


def stage_python() -> Path:
    log(f"Setting up Python {PY_VERSION} (embeddable)")
    py = APP / "python"
    if stage_done(py / ".fastdocs-python", PY_VERSION):
        print("  already done")
        return py
    shutil.rmtree(py, ignore_errors=True)
    zip_path = WORK / "downloads" / f"python-{PY_VERSION}-embed-amd64.zip"
    if not zip_path.exists():
        download(f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip", zip_path)
    shutil.unpack_archive(zip_path, py)
    write_pth(py, PY_VERSION)
    get_pip = WORK / "downloads" / "get-pip.py"
    if not get_pip.exists():
        download("https://bootstrap.pypa.io/get-pip.py", get_pip)
    run([py / "python.exe", get_pip, "--no-warn-script-location"])
    mark_done(py / ".fastdocs-python", PY_VERSION)
    return py


def stage_packages(py: Path) -> None:
    log("Installing the app's Python packages (this is the big download)")
    req, pins = HERE / "requirements-bundle.txt", HERE / "constraints.txt"
    key = f"{PY_VERSION}:{sha256(req)}:{sha256(pins)}"
    marker = py / ".fastdocs-packages"
    if stage_done(marker, key):
        print("  already done")
        return
    # --no-cache-dir: pip would otherwise keep a second copy of every download (about 0.4 GB) in its cache
    pip = [py / "python.exe", "-m", "pip", "install", "--no-warn-script-location", "--prefer-binary", "--no-cache-dir", "-c", pins]
    run([*pip, "-r", req])
    run([*pip, "--no-deps", "vietocr"])  # vietocr pins old versions of other packages: take only itself
    frozen = subprocess.run([str(py / "python.exe"), "-m", "pip", "freeze"], capture_output=True, text=True, check=True).stdout
    (HERE / "requirements-bundle.lock.txt").write_text(frozen, encoding="utf-8")
    print("  exact versions saved to build\\requirements-bundle.lock.txt")
    mark_done(marker, key)


def copy_vc_runtime(py_dir: Path, system_dir: Path) -> tuple[list[str], list[str]]:
    """Copy Microsoft's C++ runtime DLLs next to python.exe. Returns (copied, missing)."""
    copied, missing = [], []
    for name in VC_DLLS:
        target = py_dir / name
        if target.exists():
            continue
        source = system_dir / name
        if source.exists():
            shutil.copy2(source, target)
            copied.append(name)
        else:
            missing.append(name)
    return copied, missing


def stage_runtime(py: Path) -> None:
    log("Adding Microsoft's C++ runtime so the app works on PCs that never installed it")
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    copied, missing = copy_vc_runtime(py, system32)
    print(f"  copied: {', '.join(copied) or 'nothing new'}")
    if "msvcp140.dll" in missing or "vcruntime140_1.dll" in missing:
        raise SystemExit(
            "msvcp140.dll or vcruntime140_1.dll was not found on this PC. Install the 'Microsoft Visual C++\n"
            "Redistributable 2015-2022 (x64)' from https://aka.ms/vs/17/release/vc_redist.x64.exe, then build again."
        )
    if missing:
        print(f"  not present here (optional): {', '.join(missing)}")


def stage_trim(py: Path) -> None:
    log("Removing files the app never uses")
    sys.path.insert(0, str(HERE))
    from trim_python import trim

    print(f"  freed {trim(py / 'Lib' / 'site-packages') / 1024 / 1024:.0f} MB")


def stage_compile(py: Path) -> None:
    log("Pre-compiling Python files so the first scan starts fast")
    # one process, no worker pool: slower (a few minutes) but nothing to go wrong on a busy or low-memory PC
    cmd = [py / "python.exe", "-m", "compileall", "-q", py / "Lib" / "site-packages"]
    print("  $", " ".join(str(c) for c in cmd), flush=True)
    # a few third-party test files are not valid Python 3; compileall then exits non-zero, which does not matter here
    code = subprocess.run([str(c) for c in cmd]).returncode
    if code:
        print("  (some files could not be pre-compiled; they will compile the first time they are used)")


def stage_models(py: Path, force: bool) -> None:
    log("Downloading the OCR models and testing them offline")
    models = APP / "models"
    marker = models / ".fastdocs-models"
    script = HERE / "prefetch_models.py"
    key = sha256(script)
    if not force and stage_done(marker, key):
        print("  already done")
        return
    env = {**os.environ, "PADDLE_PDX_CACHE_HOME": str(models / "paddlex")}
    run([py / "python.exe", "-X", "utf8", script, models], env=env)
    for junk in ("temp", "locks", "func_ret"):  # working files PaddleX leaves behind
        shutil.rmtree(models / "paddlex" / junk, ignore_errors=True)
    log("Proving the bundle works with the network blocked")
    run([py / "python.exe", "-X", "utf8", script, models, "--offline"], env=env)
    for junk in ("temp", "locks", "func_ret"):
        shutil.rmtree(models / "paddlex" / junk, ignore_errors=True)
    mark_done(marker, key)


def sync_app_files(root: Path, app: Path) -> None:
    """Copy the app's own files next to the bundled python/ and models/ folders, ready for electron-builder.

    (electron-builder reads every "from" path relative to its project folder, so everything that goes
    into the installer has to live under one folder.)
    """
    ignore = shutil.ignore_patterns("__pycache__", "tests", "tools", "data", ".pytest_cache", "*.pyc", "spike_out")
    for name in ("backend", "electron", "frontend", "build"):
        shutil.rmtree(app / name, ignore_errors=True)
    shutil.copytree(root / "backend", app / "backend", ignore=ignore)
    shutil.copytree(root / "electron", app / "electron")
    shutil.copytree(root / "frontend" / "dist", app / "frontend" / "dist")
    (app / "build").mkdir(parents=True)
    for icon in ("icon.png", "icon.ico"):
        shutil.copy2(root / "build" / icon, app / "build" / icon)
    # Only what electron-builder needs. The development package.json lists build tools (concurrently, wait-on, ...),
    # and electron-builder would try to npm-install those for nothing: the packed app has no npm dependencies.
    pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
    keep = ("name", "version", "productName", "description", "author", "main", "build")
    (app / "package.json").write_text(json.dumps({k: pkg[k] for k in keep if k in pkg}, indent=2, ensure_ascii=False), encoding="utf-8")


def stage_stage() -> None:
    log(f"Assembling the app folder {APP}")
    APP.mkdir(parents=True, exist_ok=True)
    sync_app_files(ROOT, APP)


WINCODESIGN_VERSION = "winCodeSign-2.6.0"
WINCODESIGN_URL = f"https://github.com/electron-userland/electron-builder-binaries/releases/download/{WINCODESIGN_VERSION}/{WINCODESIGN_VERSION}.7z"


def builder_cache_root() -> Path:
    """Where electron-builder keeps the helper tools it downloads."""
    custom = os.environ.get("ELECTRON_BUILDER_CACHE")
    return Path(custom) if custom else Path(os.environ.get("LOCALAPPDATA", "")) / "electron-builder" / "Cache"


def seed_wincodesign(sevenzip: Path, cache_root: Path, fetch=None) -> bool:
    """Unpack electron-builder's 'winCodeSign' helper ourselves, so a missing Windows privilege cannot stop the build.

    The archive holds two macOS symbolic links (libcrypto.dylib, libssl.dylib). Windows only lets a program create
    symbolic links with Developer Mode on or administrator rights, so 7-Zip reports an error for those two files and
    electron-builder then rejects the whole archive. Nothing on Windows ever uses them, so we unpack everything else
    and put it where electron-builder looks. Returns True when the tool is in place.
    """
    final = cache_root / "winCodeSign" / WINCODESIGN_VERSION
    if (final / "rcedit-x64.exe").exists():
        return True  # already there (from an earlier run, or electron-builder managed it)
    fetch = fetch or download
    archive = WORK / "downloads" / f"{WINCODESIGN_VERSION}.7z"
    if not archive.exists():
        fetch(WINCODESIGN_URL, archive)
    parent = cache_root / "winCodeSign"
    tmp = parent / f"fastdocs-unpack-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    # exit code 2 is what the two symbolic-link errors produce; what matters is that the tool we need came out
    subprocess.run([str(sevenzip), "x", "-snld", "-bd", "-y", str(archive), f"-o{tmp}"], capture_output=True)
    if not (tmp / "rcedit-x64.exe").exists():
        shutil.rmtree(tmp, ignore_errors=True)
        return False
    if final.exists():
        shutil.rmtree(final, ignore_errors=True)
    tmp.rename(final)
    return True


def tidy_output(out: Path) -> int:
    """Keep only the finished installer: drop electron-builder's unpacked copy of the app (about 2 GB). Returns bytes freed."""
    freed = 0
    for leftover in [p for p in out.iterdir() if not (p.suffix == ".exe" and p.name.startswith("WiWiPhotography-Setup-"))]:
        size = sum(f.stat().st_size for f in leftover.rglob("*") if f.is_file()) if leftover.is_dir() else leftover.stat().st_size
        shutil.rmtree(leftover, ignore_errors=True) if leftover.is_dir() else leftover.unlink(missing_ok=True)
        freed += size
    return freed


def cache_folders() -> list[Path]:
    """Download caches that are safe to delete (everything in them is downloaded again when needed)."""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [WORK / "downloads", local / "electron-builder" / "Cache", local / "electron" / "Cache", local / "pip" / "Cache"]
    return [c for c in candidates if c.is_dir()]


def clean_caches() -> None:
    log("Deleting download caches")
    total = 0
    for folder in cache_folders():
        size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
        print(f"  {folder}  ({size / 1024 / 1024:.0f} MB)")
        shutil.rmtree(folder, ignore_errors=True)
        total += size
    print(f"  freed {total / 1024 / 1024:.0f} MB. The next build will download what it needs again.")


def stage_installer() -> None:
    log("Building the installer")
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    electron_version = json.loads((ROOT / "node_modules" / "electron" / "package.json").read_text(encoding="utf-8"))["version"]
    out = WORK / "out"
    shutil.rmtree(out, ignore_errors=True)
    env = {**os.environ, "CSC_IDENTITY_AUTO_DISCOVERY": "false"}  # no code-signing certificate: do not go looking for one
    if sys.platform == "win32":
        sevenzip = ROOT / "node_modules" / "7zip-bin" / "win" / "x64" / "7za.exe"
        try:
            ok = sevenzip.exists() and seed_wincodesign(sevenzip, builder_cache_root())
        except Exception as e:  # noqa: BLE001 - best effort; electron-builder will try on its own and we explain if it fails
            print(f"  (could not prepare the signing helper in advance: {e})")
            ok = False
        print("  signing helper ready" if ok else "  (signing helper not prepared; electron-builder will try it itself)")
    run_with_hints(
        [shutil.which("npx"), "electron-builder", "--win", "nsis", "--x64", "--projectDir", APP,
         f"--config.directories.output={out}", f"--config.electronVersion={electron_version}"],
        INSTALLER_HINTS, cwd=ROOT, env=env,
    )
    exe = out / f"WiWiPhotography-Setup-{version}.exe"
    if not exe.exists():
        raise SystemExit(f"electron-builder finished but {exe} is missing.")
    print(f"  removed temporary files ({tidy_output(out) / 1024 / 1024:.0f} MB); only the installer is kept")
    log("DONE")
    print(f"  {exe}\n  {exe.stat().st_size / 1024 / 1024:.0f} MB, SHA-256 {sha256(exe)}")
    print("  Copy this one file to any Windows 10/11 PC and double-click it.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", action="append", choices=STAGES, help="run only this stage (repeatable)")
    ap.add_argument("--from", dest="start", choices=STAGES, help="run this stage and every stage after it")
    ap.add_argument("--no-compile", action="store_true", help="skip pre-compiling (smaller installer, slower first scan)")
    ap.add_argument("--force-models", action="store_true", help="download and test the models again")
    ap.add_argument("--clean-cache", action="store_true", help="delete download caches (frees about 1 GB) and exit")
    ap.add_argument("--ignore-disk-check", action="store_true", help="build even if the free-space check says it is too tight")
    ap.add_argument("--allow-non-windows", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.clean_cache:
        clean_caches()
        return 0
    stages = select_stages(args.stage, args.start, args.no_compile)
    preflight(args)
    start_log(WORK / "build.log")
    print(f"Log of this build: {WORK / 'build.log'}")
    print(f"Stages: {', '.join(stages)}")

    py = APP / "python"
    steps = {
        "frontend": stage_frontend,
        "python": stage_python,
        "packages": lambda: stage_packages(py),
        "runtime": lambda: stage_runtime(py),
        "trim": lambda: stage_trim(py),
        "compile": lambda: stage_compile(py),
        "models": lambda: stage_models(py, args.force_models),
        "stage": stage_stage,
        "installer": stage_installer,
    }
    started = time.time()
    current = "starting"
    try:
        for current in stages:
            steps[current]()
            print(f"  [stage '{current}' finished]", flush=True)
    except KeyboardInterrupt:
        print(f"\nSTOPPED: interrupted with Ctrl+C during the '{current}' stage.")
        raise SystemExit(130)
    except SystemExit as e:
        print(f"\nSTOPPED during the '{current}' stage." + (f"\n{e.code}" if isinstance(e.code, str) else ""))
        raise
    except Exception:
        traceback.print_exc()
        print(f"\nSTOPPED during the '{current}' stage because of the error above.")
        raise SystemExit(1)
    print(f"\nBuild finished OK in {(time.time() - started) / 60:.0f} minutes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
