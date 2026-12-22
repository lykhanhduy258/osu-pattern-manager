"""Frozen-aware path helpers (PyInstaller onefile / onedir safe).

Two clearly separated locations:

* :func:`resource_dir` – read-only bundled assets inside the executable
  (``sys._MEIPASS`` when frozen).
* :func:`app_dir` – writable, persistent directory next to the executable
  (``Path(sys.executable).parent`` when frozen).

User data (``data/patterns.json``, ``data/settings.json``, ``data/images/`` and
``data/app.log``) must ALWAYS live under :func:`app_dir`, never under
``_MEIPASS`` (which is deleted on exit) and never relative to ``os.getcwd()``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Iterable

# Project root when running from source: <root>/app_backend/paths.py -> <root>
_SOURCE_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Read-only bundled resources directory."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return _SOURCE_ROOT


def app_dir() -> Path:
    """Writable directory that persists next to the .exe (or project root)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return _SOURCE_ROOT


def data_dir() -> Path:
    return app_dir() / "data"


def images_dir() -> Path:
    return data_dir() / "images"


def log_path() -> Path:
    return data_dir() / "app.log"


def _copy_missing_tree(source: Path, target: Path) -> list[str]:
    """Copy files from *source* to *target* only when the target file is missing."""
    copied: list[str] = []
    if not source.is_dir():
        return copied
    target.mkdir(parents=True, exist_ok=True)
    for src in source.rglob("*"):
        if src.is_dir():
            (target / src.relative_to(source)).mkdir(parents=True, exist_ok=True)
            continue
        dest = target / src.relative_to(source)
        if dest.exists():
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            copied.append(str(dest))
        except OSError:
            # Seeding must never prevent the app from starting.
            continue
    return copied


def ensure_user_data(seed_dir: Path | None = None) -> list[str]:
    """Create ``data/`` next to the app and seed missing files from resources.

    Existing user files are never overwritten. Returns the list of seeded files.
    """
    target = data_dir()
    target.mkdir(parents=True, exist_ok=True)
    (target / "images").mkdir(parents=True, exist_ok=True)
    seed = Path(seed_dir) if seed_dir is not None else (resource_dir() / "data")
    if seed.resolve() == target.resolve():
        return []
    return _copy_missing_tree(seed, target)


def seed_report_files() -> Iterable[str]:
    seed = resource_dir() / "data"
    if not seed.is_dir():
        return []
    return [str(p.relative_to(seed)) for p in seed.rglob("*") if p.is_file()]
