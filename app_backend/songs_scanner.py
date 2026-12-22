"""Cross-platform osu!/Songs directory detection and beatmap scanning."""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app_backend.logger import get_logger

_log = get_logger("songs_scanner")


@dataclass
class BeatmapEntry:
    path: str
    title: str
    artist: str
    creator: str
    version: str
    mode: int = 0
    folder: str = ""

    @property
    def display_name(self) -> str:
        base = f"{self.artist} - {self.title}".strip(" -") or Path(self.path).stem
        ver = f" [{self.version}]" if self.version else ""
        creator = f" ({self.creator})" if self.creator else ""
        return f"{base}{ver}{creator}"

    @property
    def search_blob(self) -> str:
        return f"{self.artist} {self.title} {self.version} {self.creator} {self.folder}".lower()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["display_name"] = self.display_name
        data["search_blob"] = self.search_blob
        return data


def detect_osu_songs_dir() -> str:
    """Attempt to locate the user's osu!/Songs directory automatically."""
    candidates: list[Path] = []
    home = Path.home()

    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.append(Path(local_app) / "osu!" / "Songs")
        for drive in ("C:", "D:", "E:", "F:"):
            candidates.append(Path(drive) / "osu!" / "Songs")
            candidates.append(Path(drive) / "Games" / "osu!" / "Songs")
        candidates.append(home / "osu!" / "Songs")
    elif sys.platform == "darwin":
        candidates.append(home / "Applications" / "osu!.app" / "Contents" / "Resources" / "drive_c" / "osu!" / "Songs")
        candidates.append(home / "osu!" / "Songs")
    else:
        candidates.append(home / ".local" / "share" / "osu!" / "Songs")
        candidates.append(home / ".wine" / "drive_c" / "users" / home.name / "AppData" / "Local" / "osu!" / "Songs")
        candidates.append(home / "osu!" / "Songs")

    for cand in candidates:
        if cand.is_dir():
            return str(cand)
    return ""


def _read_osu_header(path: str) -> BeatmapEntry | None:
    """Read only [General] and [Metadata] headers for fast Songs scanning."""
    title = artist = creator = version = ""
    mode = 0
    section = ""
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for idx, raw in enumerate(f):
                if idx > 140:
                    break
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1]
                    if section in ("Difficulty", "Events", "TimingPoints", "HitObjects"):
                        break
                    continue
                if section == "General" and line.startswith("Mode:"):
                    try:
                        mode = int(line.split(":", 1)[1].strip())
                    except ValueError:
                        mode = 0
                elif section == "Metadata" and ":" in line:
                    k, v = line.split(":", 1)
                    key = k.strip()
                    val = v.strip()
                    if key == "Title":
                        title = val
                    elif key == "Artist":
                        artist = val
                    elif key == "Creator":
                        creator = val
                    elif key == "Version":
                        version = val
    except OSError as exc:
        _log.warning("Could not read .osu header %s: %s", path, exc)
        return None

    return BeatmapEntry(
        path=path,
        title=title or Path(path).stem,
        artist=artist,
        creator=creator,
        version=version,
        mode=mode,
        folder=Path(path).parent.name,
    )


def scan_songs(songs_dir: str, max_files: int = 8000) -> list[dict[str, Any]]:
    """Synchronously scan a Songs directory and return osu!standard beatmaps.

    The bridge runs this on a worker thread, so the WebView stays responsive.
    """
    cleaned = str(songs_dir or "").strip().strip('"').strip("'")
    if not cleaned:
        raise ValueError("No Songs directory provided.")
    root = Path(cleaned)
    if not root.is_dir():
        raise ValueError(f"Không tìm thấy thư mục Songs: {cleaned}")

    results: list[BeatmapEntry] = []
    count = 0
    failed = 0
    # os.walk handles spaces and Unicode (Japanese/Vietnamese) folder names.
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if not fn.lower().endswith(".osu"):
                continue
            entry = _read_osu_header(os.path.join(dirpath, fn))
            if entry is None:
                failed += 1
            elif entry.mode == 0:
                results.append(entry)
            count += 1
            if count >= max_files:
                break
        if count >= max_files:
            break

    results.sort(key=lambda e: (e.artist.lower(), e.title.lower(), e.version.lower()))
    _log.info("Scanned %s: files=%d beatmaps=%d failed=%d", cleaned, count, len(results), failed)
    return [entry.to_dict() for entry in results]
