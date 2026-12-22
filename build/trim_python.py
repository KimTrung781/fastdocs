"""Remove files from the bundled Python that the app never uses at run time.

Mostly C++ headers and linker files (paddle/include alone has very deep folder names that can hit
Windows' 260-character path limit), plus test folders. Safe to run twice.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

# folders, relative to site-packages
REMOVE_DIRS = ["paddle/include", "torch/include", "torch/share", "torch/test", "pandas/tests"]
# patterns, relative to site-packages
REMOVE_GLOBS = ["**/*.lib", "**/*.pdb", "**/__pycache__", "numpy/**/tests"]


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def trim(site_packages: Path) -> int:
    """Delete the unused files; returns the number of bytes freed."""
    freed = 0
    targets: list[Path] = [site_packages / d for d in REMOVE_DIRS]
    for pattern in REMOVE_GLOBS:
        targets += list(site_packages.glob(pattern))
    for t in targets:
        if not t.exists():
            continue
        freed += _size(t)
        shutil.rmtree(t, ignore_errors=True) if t.is_dir() else t.unlink(missing_ok=True)
    return freed


if __name__ == "__main__":
    freed = trim(Path(sys.argv[1]))
    print(f"freed {freed / 1024 / 1024:.0f} MB")
