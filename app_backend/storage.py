"""Safe local persistence for patterns.json, settings.json, folders, and screenshots."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app_backend.logger import get_logger
from app_backend.osu_parser import compute_pattern_hash

_log = get_logger("storage")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "vi",
    "appearance_mode": "Dark",
    "accent": "pink",
    "accent_custom_hex": "",
    "performance_mode": "auto",
    "smooth_transitions": True,
    "scale_mode": "auto",
    "window_geometry": "1440x860+80+60",
    "pane_sashes": [300, 960],
    "songs_dir": "",
    "active_folder": "__all__",
    "folders": [
        "Formations",
        "Jumps",
        "Streams & Rhythm",
        "Sliders",
        "Reference",
    ],
    "auto_watch_clipboard": False,
    "sound_enabled": True,
    "sound_volume": 0.65,
    "show_grid": True,
    "show_flow": True,
    "show_numbers": True,
    "show_spacing": False,
    "snap_grid": 16,
    "default_cs": 4.0,
    # Timestamp export / inject (added in v3.1, merge-safe for older settings.json)
    "last_export_timestamp_ms": None,
    "last_export_osu_path": "",
    "export_force_new_combo": True,
    # Custom skin from osu!/Skins (merge-safe for older settings.json)
    "skins_dir": "",
    "selected_skin": "",
    "use_skin_combo_colors": True,
}


def _atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically via temp file + os.replace to avoid corruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
        raise


class Storage:
    """Manages data/patterns.json, data/settings.json, and data/images/."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.data_dir = self.base_dir / "data"
        self.images_dir = self.data_dir / "images"
        self.patterns_path = self.data_dir / "patterns.json"
        self.settings_path = self.data_dir / "settings.json"
        self.images_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def load_settings(self) -> dict[str, Any]:
        settings = dict(DEFAULT_SETTINGS)
        if self.settings_path.is_file():
            try:
                loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    settings.update(loaded)
            except Exception:
                _log.exception("Could not read %s; using defaults for invalid fields", self.settings_path)
        if not isinstance(settings.get("folders"), list):
            settings["folders"] = list(DEFAULT_SETTINGS["folders"])
        raw_hex = settings.get("accent_custom_hex", "")
        hex_value = ""
        if isinstance(raw_hex, str):
            candidate = raw_hex.strip()
            if _HEX_COLOR_RE.match(candidate):
                if len(candidate) == 4:
                    candidate = "#" + "".join(ch * 2 for ch in candidate[1:])
                hex_value = candidate.upper()
        settings["accent_custom_hex"] = hex_value
        accent = str(settings.get("accent", "pink") or "pink").lower().strip()
        if accent == "custom" and not hex_value:
            accent = "pink"
        settings["accent"] = accent
        perf_mode = str(settings.get("performance_mode", "auto")).lower().strip()
        if perf_mode not in ("auto", "normal", "lite"):
            perf_mode = "auto"
        settings["performance_mode"] = perf_mode
        settings["smooth_transitions"] = bool(settings.get("smooth_transitions", True))
        raw_last_ts = settings.get("last_export_timestamp_ms")
        last_ts: int | None = None
        if isinstance(raw_last_ts, (int, float)) and not isinstance(raw_last_ts, bool):
            last_ts = int(round(raw_last_ts))
        elif isinstance(raw_last_ts, str) and raw_last_ts.strip().isdigit():
            last_ts = int(raw_last_ts.strip())
        settings["last_export_timestamp_ms"] = last_ts if last_ts is not None and last_ts >= 0 else None
        settings["last_export_osu_path"] = str(settings.get("last_export_osu_path", "") or "")
        raw_force_nc = settings.get("export_force_new_combo", True)
        if isinstance(raw_force_nc, bool):
            force_nc = raw_force_nc
        elif isinstance(raw_force_nc, str):
            force_nc = raw_force_nc.strip().lower() not in ("0", "false", "no", "off", "")
        elif isinstance(raw_force_nc, (int, float)):
            force_nc = bool(raw_force_nc)
        else:
            force_nc = True
        settings["export_force_new_combo"] = force_nc
        # Custom skin paths: always plain strings; never trust non-string JSON values.
        raw_skins_dir = settings.get("skins_dir", "")
        settings["skins_dir"] = raw_skins_dir.strip() if isinstance(raw_skins_dir, str) else ""
        raw_selected_skin = settings.get("selected_skin", "")
        settings["selected_skin"] = raw_selected_skin.strip() if isinstance(raw_selected_skin, str) else ""
        raw_use_skin_combo = settings.get("use_skin_combo_colors", True)
        if isinstance(raw_use_skin_combo, bool):
            use_skin_combo = raw_use_skin_combo
        elif isinstance(raw_use_skin_combo, str):
            use_skin_combo = raw_use_skin_combo.strip().lower() not in ("0", "false", "no", "off", "")
        elif isinstance(raw_use_skin_combo, (int, float)):
            use_skin_combo = bool(raw_use_skin_combo)
        else:
            use_skin_combo = True
        settings["use_skin_combo_colors"] = use_skin_combo
        return settings

    def save_settings(self, settings: dict[str, Any]) -> None:
        _atomic_write_json(self.settings_path, settings)

    # ------------------------------------------------------------------
    # Patterns (100% backward compatible with v2 patterns.json)
    # ------------------------------------------------------------------

    def _infer_default_folder(self, rec: dict[str, Any]) -> str:
        """Infer a collection folder for legacy v2 patterns that lack 'folder'."""
        title = str(rec.get("title", "")).lower()
        tags = {str(t).lower() for t in (rec.get("tags") or [])}
        if "[formations]" in title or "formation" in tags:
            return "Formations"
        if "[jumps]" in title or "jump" in tags:
            return "Jumps"
        if "[rhythm]" in title or "stream" in tags:
            return "Streams & Rhythm"
        if "[sliders]" in title or ("slider" in tags and "stream" not in tags):
            return "Sliders"
        if "[unrankable]" in title or "reference-only" in tags or "[spinners]" in title:
            return "Reference"
        return ""

    def load_patterns(self) -> list[dict[str, Any]]:
        if not self.patterns_path.is_file():
            return []
        try:
            raw = json.loads(self.patterns_path.read_text(encoding="utf-8-sig"))
        except Exception:
            _log.exception("Could not read %s; returning empty pattern list", self.patterns_path)
            return []
        if not isinstance(raw, list):
            _log.error("Invalid patterns.json root type: %s", type(raw).__name__)
            return []

        records: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            rec = dict(item)
            rec.setdefault("id", f"pat_{uuid.uuid4().hex[:10]}")
            rec.setdefault("title", "Untitled Pattern")
            rec.setdefault("tags", [])
            rec.setdefault("bpm", None)
            rec.setdefault("source_map", "")
            rec.setdefault("notes", "")
            rec.setdefault("hit_objects", "")
            rec.setdefault("screenshot_filename", None)
            if not rec.get("fingerprint") and rec.get("hit_objects"):
                rec["fingerprint"] = compute_pattern_hash(rec["hit_objects"])
            # Preserve unknown v2 fields intact; only populate folder if missing
            if "folder" not in rec:
                rec["folder"] = self._infer_default_folder(rec)
            records.append(rec)
        return records

    def save_patterns(self, patterns: list[dict[str, Any]]) -> None:
        _atomic_write_json(self.patterns_path, patterns)

    def create_pattern(
        self,
        title: str = "New Pattern",
        hit_objects: str = "",
        bpm: float | None = 180,
        cs: float = 4.0,
        tags: list[str] | None = None,
        folder: str = "",
        source_map: str = "",
        notes: str = "",
        before_hit_objects: str = "",
    ) -> dict[str, Any]:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        return {
            "schema_version": 2,
            "id": f"pat_{uuid.uuid4().hex[:10]}",
            "fingerprint": compute_pattern_hash(hit_objects) if hit_objects else "",
            "title": title.strip() or "Untitled Pattern",
            "folder": folder,
            "tags": list(tags or []),
            "bpm": bpm,
            "cs": cs,
            "source_map": source_map,
            "creator": "",
            "license": "free-to-remix",
            "notes": notes,
            "hit_objects": hit_objects,
            "before_hit_objects": before_hit_objects,
            "screenshot_filename": None,
            "created_at": now,
            "updated_at": now,
        }

    def duplicate_pattern(self, pattern: dict[str, Any], suffix: str = " (Copy)") -> dict[str, Any]:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        copy = dict(pattern)
        copy["id"] = f"pat_{uuid.uuid4().hex[:10]}"
        copy["title"] = f"{pattern.get('title', 'Pattern')}{suffix}"
        copy["tags"] = list(pattern.get("tags") or [])
        copy["created_at"] = now
        copy["updated_at"] = now
        img_name = pattern.get("screenshot_filename")
        if img_name:
            src = self.images_dir / os.path.basename(img_name)
            if src.is_file():
                ext = src.suffix or ".png"
                new_name = f"img_{uuid.uuid4().hex[:10]}{ext}"
                shutil.copy2(src, self.images_dir / new_name)
                copy["screenshot_filename"] = new_name
            else:
                copy["screenshot_filename"] = None
        return copy

    def find_duplicate_by_fingerprint(
        self,
        patterns: list[dict[str, Any]],
        raw_hit_objects: str,
        exclude_id: str | None = None,
    ) -> dict[str, Any] | None:
        fp = compute_pattern_hash(raw_hit_objects)
        if not fp:
            return None
        for p in patterns:
            if exclude_id and p.get("id") == exclude_id:
                continue
            p_fp = p.get("fingerprint") or compute_pattern_hash(p.get("hit_objects", ""))
            if p_fp == fp:
                return p
        return None

    def save_image_file(self, source_path: str) -> str:
        """Copy an image file into data/images/ and return its basename."""
        src = Path(source_path)
        ext = src.suffix.lower() if src.suffix else ".png"
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
            ext = ".png"
        name = f"img_{uuid.uuid4().hex[:10]}{ext}"
        dest = self.images_dir / name
        shutil.copy2(src, dest)
        return name

    def save_pil_image(self, pil_image: Any, ext: str = ".png") -> str:
        """Save a PIL Image (e.g. from clipboard) into data/images/."""
        name = f"img_{uuid.uuid4().hex[:10]}{ext}"
        dest = self.images_dir / name
        pil_image.save(dest)
        return name

    def delete_image(self, filename: str | None) -> None:
        if not filename:
            return
        path = self.images_dir / os.path.basename(filename)
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                pass
