"""Build the WiWiPhotography installer for macOS: WiWiPhotography-<version>-arm64.dmg (Apple Silicon Macs with macOS 14 or newer).

    python3 build/build_mac.py                     everything (30 to 60 minutes the first time: mostly downloading)
    python3 build/build_mac.py --from stage        just the last stages; finished stages are remembered

Run it on an Apple Silicon Mac (or in the cloud: .github/workflows/build-mac.yml). It cannot be built on Windows:
a .dmg and the Mac signature can only be made by macOS itself.

Stages: frontend, python, packages, trim, compile, models, stage, installer

Why Apple Silicon only: PaddlePaddle 3 and current PyTorch are not published for Intel Macs, and PyTorch's Apple
build needs macOS 14. Everything else works like the Windows build (see build_windows.py).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_windows as common  # noqa: E402  shared helpers: download, run, logging, staging of the app files

ROOT = common.ROOT
PY_MINOR = "3.11"
PBS = "https://github.com/astral-sh/python-build-standalone/releases"
# The same Python every time (the one the first working Mac build used). If this file ever disappears, the newest is
# looked up instead.
KNOWN_PYTHON = f"{PBS}/download/20261215/cpython-3.11.18+20261215-aarch64-apple-darwin-install_only.tar.gz"
WORK = Path(os.environ.get("FASTDOCS_WORK") or Path.home() / "fdbuild")
APP = WORK / "app"
STAGES = ["frontend", "python", "packages", "trim", "compile", "models", "stage", "installer"]

MAC_HINTS = {
    "xcode-select": "Install Apple's command line tools once:  xcode-select --install   then run the build again.",
    "No space left": "The disk is full. Free some space (the build needs about 7 GB) and run the build again.",
    "ENOSPC": "The disk is full. Free some space (the build needs about 7 GB) and run the build again.",
}


# ---------- the portable Python ----------

def parse_asset_links(html: str) -> list[str]:
    return re.findall(r'href="(/astral-sh/python-build-standalone/releases/download/[^"]+)"', html)


def pick_python_asset(links: list[str], minor: str = PY_MINOR, arch: str = "aarch64") -> str:
    """The newest 3.<minor>.x portable Python for Macs, as a full download URL."""
    pattern = re.compile(rf"/cpython-{re.escape(minor)}\.(\d+)\+\d+-{arch}-apple-darwin-install_only\.tar\.gz$")
    found = [(int(m.group(1)), link) for link in links if (m := pattern.search(link))]
    if not found:
        raise SystemExit(f"No portable Python {minor} for {arch} Macs was found on {PBS}.\n"
                         "Set FASTDOCS_PYTHON_URL to the link of a cpython-3.11.x-aarch64-apple-darwin-install_only.tar.gz file.")
    return "https://github.com" + max(found)[1]


def is_there(url: str) -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"User-Agent": "fastdocs-build"}), timeout=60):
            return True
    except OSError:
        return False


def find_python_url() -> str:
    """The known portable Python; failing that, the newest one (from GitHub's release pages, not its rate-limited API)."""
    if os.environ.get("FASTDOCS_PYTHON_URL"):
        return os.environ["FASTDOCS_PYTHON_URL"]
    if is_there(KNOWN_PYTHON):
        return KNOWN_PYTHON
    headers = {"User-Agent": "fastdocs-build"}
    with urllib.request.urlopen(urllib.request.Request(f"{PBS}/latest", headers=headers), timeout=60) as r:
        tag = r.geturl().rsplit("/", 1)[-1]
    with urllib.request.urlopen(urllib.request.Request(f"{PBS}/expanded_assets/{tag}", headers=headers), timeout=60) as r:
        return pick_python_asset(parse_asset_links(r.read().decode("utf-8", "replace")))


# ---------- checks ----------

def preflight(args) -> None:
    if not args.allow_non_mac and (sys.platform != "darwin" or platform.machine() != "arm64"):
        raise SystemExit("The Mac installer has to be built on a Mac with an Apple chip (M1 or newer): the .dmg and the "
                         "signature can only be made by macOS. No Mac? Use the cloud build: .github/workflows/build-mac.yml")
    for tool in ("node", "npm", "npx") + (() if args.allow_non_mac else ("codesign", "hdiutil")):
        if not shutil.which(tool):
            hint = "Install Node.js 20 or newer from https://nodejs.org" if tool.startswith(("n",)) else "Run: xcode-select --install"
            raise SystemExit(f"'{tool}' was not found. {hint}")
    WORK.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(WORK).free / 1024**3
    if free_gb < common.MIN_FREE_GB and not args.ignore_disk_check:
        raise SystemExit(f"Only {free_gb:.1f} GB free; the build needs roughly {common.MIN_FREE_GB} GB at its peak. "
                         "Free some space, set FASTDOCS_WORK to a folder on another drive, or add --ignore-disk-check.")


def select_stages(only=None, start=None, no_compile=False) -> list[str]:
    if only:
        return [s for s in STAGES if s in only]
    stages = STAGES[STAGES.index(start):] if start else list(STAGES)
    return [s for s in stages if not (s == "compile" and no_compile)]


def site_packages(py: Path) -> Path:
    return py / "lib" / f"python{PY_MINOR}" / "site-packages"


# ---------- stages ----------

def stage_python() -> Path:
    common.log(f"Setting up a portable Python {PY_MINOR} for Apple Silicon")
    py = APP / "python"
    url = find_python_url()
    key = url.rsplit("/", 1)[-1]
    if common.stage_done(py / ".fastdocs-python", key):
        print("  already done")
        return py
    shutil.rmtree(py, ignore_errors=True)
    archive = WORK / "downloads" / key
    if not archive.exists():
        common.download(url, archive)
    unpack = WORK / "unpack"
    shutil.rmtree(unpack, ignore_errors=True)
    with tarfile.open(archive) as tar:
        try:
            tar.extractall(unpack, filter="data")
        except TypeError:  # Python older than 3.12 has no extraction filters
            tar.extractall(unpack)
    APP.mkdir(parents=True, exist_ok=True)
    shutil.move(str(unpack / "python"), str(py))
    shutil.rmtree(unpack, ignore_errors=True)
    common.mark_done(py / ".fastdocs-python", key)
    return py


def stage_packages(py: Path) -> None:
    common.log("Installing the app's Python packages (this is the big download)")
    req, pins = HERE / "requirements-bundle.txt", HERE / "constraints.txt"
    key = f"{(py / '.fastdocs-python').read_text(encoding='utf-8').strip()}:{common.sha256(req)}:{common.sha256(pins)}"
    marker = py / ".fastdocs-packages"
    if common.stage_done(marker, key):
        print("  already done")
        return
    pip = [py / "bin" / "python3", "-m", "pip", "install", "--no-cache-dir", "--prefer-binary", "--break-system-packages", "-c", pins]
    common.run([*pip, "-r", req])
    common.run([*pip, "--no-deps", "vietocr"])  # vietocr pins old versions of other packages: take only itself
    frozen = subprocess.run([str(py / "bin" / "python3"), "-m", "pip", "freeze"], capture_output=True, text=True, check=True).stdout
    (HERE / "requirements-bundle-mac.lock.txt").write_text(frozen, encoding="utf-8")
    common.mark_done(marker, key)


def stage_trim(py: Path) -> None:
    common.log("Removing files the app never uses")
    from trim_python import trim

    print(f"  freed {trim(site_packages(py)) / 1024 / 1024:.0f} MB")


def compile_command(py: Path, folder: Path, exclude: str | None = None) -> list[str]:
    """Pre-compile a folder so that Python never has to write into the signed app.

    -f: also redo the .pyc files pip already made (those record each file's timestamp).
    unchecked-hash: the .pyc is trusted whatever the source file's timestamp is. Packing the app can change timestamps,
    and with the usual timestamp check Python would then see every cache as stale, recompile in memory on every start
    and (where it may write) rewrite the file, which breaks the app's signature.
    """
    cmd = [str(py / "bin" / "python3"), "-m", "compileall", "-q", "-f", "--invalidation-mode", "unchecked-hash"]
    if exclude:
        cmd += ["-x", exclude]
    return [*cmd, str(folder)]


def stage_compile(py: Path) -> None:
    common.log("Pre-compiling Python files (a signed app must not be written into, so this cannot wait until first use)")
    # the standard library folder contains site-packages: leave that out the second time
    for folder, exclude in ((site_packages(py), None), (py / "lib" / f"python{PY_MINOR}", "site-packages")):
        if subprocess.run(compile_command(py, folder, exclude)).returncode:
            print("  (a few third-party files could not be compiled; that does not matter)")


def stage_models(py: Path, force: bool) -> None:
    common.log("Downloading the OCR models and testing them offline")
    models = APP / "models"
    marker = models / ".fastdocs-models"
    script = HERE / "prefetch_models.py"
    key = common.sha256(script)
    if not force and common.stage_done(marker, key):
        print("  already done")
        return
    env = {**os.environ, "PADDLE_PDX_CACHE_HOME": str(models / "paddlex")}
    exe = py / "bin" / "python3"
    common.run([exe, "-X", "utf8", script, models], env=env)
    for junk in ("temp", "locks", "func_ret"):
        shutil.rmtree(models / "paddlex" / junk, ignore_errors=True)
    common.log("Proving the bundle works with the network blocked")
    common.run([exe, "-X", "utf8", script, models, "--offline"], env=env)
    for junk in ("temp", "locks", "func_ret"):
        shutil.rmtree(models / "paddlex" / junk, ignore_errors=True)
    common.mark_done(marker, key)


def stage_stage(py: Path) -> None:
    common.log(f"Assembling the app folder {APP}")
    APP.mkdir(parents=True, exist_ok=True)
    common.sync_app_files(ROOT, APP)
    shutil.copy2(HERE / "mac-adhoc-sign.js", APP / "build" / "mac-adhoc-sign.js")
    subprocess.run(compile_command(py, APP / "backend"))  # see compile_command


def tidy_output(out: Path) -> int:
    """Keep only the finished .dmg. Returns bytes freed."""
    freed = 0
    for leftover in [p for p in out.iterdir() if p.suffix != ".dmg"]:
        size = sum(f.stat().st_size for f in leftover.rglob("*") if f.is_file()) if leftover.is_dir() else leftover.stat().st_size
        shutil.rmtree(leftover, ignore_errors=True) if leftover.is_dir() else leftover.unlink(missing_ok=True)
        freed += size
    return freed


def stage_installer() -> None:
    common.log("Building the .dmg")
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    electron_version = json.loads((ROOT / "node_modules" / "electron" / "package.json").read_text(encoding="utf-8"))["version"]
    out = WORK / "out"
    shutil.rmtree(out, ignore_errors=True)
    env = {**os.environ, "CSC_IDENTITY_AUTO_DISCOVERY": "false"}  # no Apple certificate: the hook signs it ad hoc
    common.run_with_hints(
        [shutil.which("npx"), "electron-builder", "--mac", "dmg", "--arm64", "--projectDir", APP,
         f"--config.directories.output={out}", f"--config.electronVersion={electron_version}",
         "--config.afterPack=build/mac-adhoc-sign.js"],
        MAC_HINTS, cwd=ROOT, env=env,
    )
    dmg = out / f"WiWiPhotography-{version}-arm64.dmg"
    if not dmg.exists():
        raise SystemExit(f"electron-builder finished but {dmg} is missing.")
    print(f"  removed temporary files ({tidy_output(out) / 1024 / 1024:.0f} MB); only the .dmg is kept")
    common.log("DONE")
    print(f"  {dmg}\n  {dmg.stat().st_size / 1024 / 1024:.0f} MB, SHA-256 {common.sha256(dmg)}")
    print("  Copy this one file to any Apple Silicon Mac (macOS 14 or newer) and open it.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", action="append", choices=STAGES, help="run only this stage (repeatable)")
    ap.add_argument("--from", dest="start", choices=STAGES, help="run this stage and every stage after it")
    ap.add_argument("--no-compile", action="store_true", help="skip pre-compiling (not recommended on a Mac)")
    ap.add_argument("--force-models", action="store_true", help="download and test the models again")
    ap.add_argument("--ignore-disk-check", action="store_true", help="build even if the free-space check says it is too tight")
    ap.add_argument("--allow-non-mac", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    stages = select_stages(args.stage, args.start, args.no_compile)
    preflight(args)
    common.start_log(WORK / "build.log")
    print(f"Log of this build: {WORK / 'build.log'}\nStages: {', '.join(stages)}")

    py = APP / "python"
    steps = {
        "frontend": common.stage_frontend,
        "python": stage_python,
        "packages": lambda: stage_packages(py),
        "trim": lambda: stage_trim(py),
        "compile": lambda: stage_compile(py),
        "models": lambda: stage_models(py, args.force_models),
        "stage": lambda: stage_stage(py),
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
