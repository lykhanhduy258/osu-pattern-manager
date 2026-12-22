"""osu! skin discovery, ``skin.ini`` parsing and sprite loading.

The module is intentionally dependency-light (stdlib + Pillow) and never raises
for a single missing/corrupt sprite: every asset falls back to ``None`` so the
frontend can keep drawing the app default for that component only.

Performance notes for low-spec machines (e.g. ThinkPad L570):
  * :func:`list_skins` only inspects folder names / two file names; it never
    opens or decodes images.
  * :func:`load_skin_assets` can prefer 1x sprites and downscale oversized
    images with Pillow ``Image.LANCZOS`` right at load time.
"""

from __future__ import annotations

import base64
import io
import os
import re
import sys
from pathlib import Path
from typing import Any

from PIL import Image

from app_backend.logger import get_logger

_log = get_logger("skin_loader")

SKIN_NOT_FOUND = "SKIN_NOT_FOUND"
DEFAULT_HITCIRCLE_PREFIX = "default"

# Lite-mode maximum sprite side lengths (pixels).
LITE_MAX_SIDES: dict[str, int] = {
    "hitcircle": 128,
    "hitcircleoverlay": 128,
    "approachcircle": 256,
    "digit": 96,
}

# Pillow >= 10 exposes Image.Resampling.LANCZOS; older versions expose Image.LANCZOS.
_LANCZOS = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)

_COMBO_KEY_RE = re.compile(r"^combo([1-8])$")
_INT_RE = re.compile(r"^[+-]?\d+$")


class SkinNotFoundError(FileNotFoundError):
    """Raised when the requested skin directory no longer exists."""

    code = SKIN_NOT_FOUND


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def detect_default_skins_dir() -> str:
    """Return ``%LOCALAPPDATA%/osu!/Skins`` when it exists on Windows, else ``""``."""
    if sys.platform != "win32":
        return ""
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if not local_app_data:
        return ""
    candidate = os.path.join(local_app_data, "osu!", "Skins")
    if os.path.isdir(candidate):
        return candidate
    return ""


def _file_map(directory: Path) -> dict[str, Path]:
    """Map lowercase file name -> Path for direct files in *directory* (no image loading)."""
    mapping: dict[str, Path] = {}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    if entry.is_file():
                        mapping[entry.name.lower()] = Path(entry.path)
                except OSError:
                    continue
    except OSError:
        return {}
    return mapping


def list_skins(skins_dir: str) -> list[dict[str, Any]]:
    """List direct sub-folders of *skins_dir* sorted case-insensitively by name.

    Supports Japanese/Vietnamese names, spaces and special characters. Only two
    existence checks are made per skin (``skin.ini`` and ``hitcircle.png`` /
    ``hitcircle@2x.png``); no images are decoded here.
    """
    root_text = str(skins_dir or "").strip()
    if not root_text:
        return []
    root = Path(root_text)
    try:
        if not root.is_dir():
            return []
    except OSError:
        return []

    skins: list[dict[str, Any]] = []
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                try:
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                skin_path = Path(entry.path)
                files = _file_map(skin_path)
                skins.append(
                    {
                        "name": entry.name,
                        "path": os.path.abspath(str(skin_path)),
                        "has_skin_ini": "skin.ini" in files,
                        "has_hitcircle": ("hitcircle.png" in files) or ("hitcircle@2x.png" in files),
                    }
                )
    except OSError as exc:
        _log.warning("list_skins: cannot scan dir (%s)", exc.__class__.__name__)
        return []
    skins.sort(key=lambda item: (item["name"].lower(), item["name"]))
    return skins


# ---------------------------------------------------------------------------
# skin.ini parsing
# ---------------------------------------------------------------------------


def _parse_bool_flag(value: str) -> bool | None:
    text = value.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    if _INT_RE.match(text):
        try:
            return int(text) != 0
        except ValueError:
            return None
    return None


def _parse_combo_color(value: str) -> str | None:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 3:
        return None
    channels: list[int] = []
    for part in parts:
        if not _INT_RE.match(part):
            return None
        try:
            channel = int(part)
        except ValueError:
            return None
        channels.append(max(0, min(255, channel)))
    return "#{:02X}{:02X}{:02X}".format(*channels)


def _sanitize_prefix(raw: str) -> str:
    """Normalize ``score\\num`` -> ``score/num`` and reject path traversal.

    Returns ``""`` when the prefix is empty or escapes the skin directory
    (``..`` segments, absolute paths, drive letters, NUL bytes).
    """
    text = str(raw or "").strip().strip('"').strip("'").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    if not text or text.startswith("/") or ":" in text or "\x00" in text:
        return ""
    parts: list[str] = []
    for part in text.split("/"):
        cleaned = part.strip()
        if cleaned in ("", "."):
            continue
        if cleaned == "..":
            return ""
        parts.append(cleaned)
    return "/".join(parts)


def _read_ini_text(ini_path: Path) -> str | None:
    """Read skin.ini as UTF-8 (BOM tolerated) and fall back to ANSI bytes."""
    try:
        try:
            with open(ini_path, "r", encoding="utf-8-sig") as handle:
                return handle.read()
        except UnicodeDecodeError:
            # Older skins saved in ANSI / Windows-1252: replace bad bytes only.
            with open(ini_path, "r", encoding="utf-8-sig", errors="replace") as handle:
                return handle.read()
    except OSError as exc:
        _log.warning("parse_skin_ini: cannot read skin.ini (%s)", exc.__class__.__name__)
        return None


def parse_skin_ini(skin_path: Path) -> dict[str, Any]:
    """Parse the subset of ``skin.ini`` used by the canvas preview.

    Never raises: missing files or malformed lines keep the documented default.
    """
    result: dict[str, Any] = {
        "hitcircle_overlay_above_number": True,
        "combo_colors": [],
        "hitcircle_prefix": DEFAULT_HITCIRCLE_PREFIX,
        "hitcircle_overlap": 0,
    }
    try:
        skin_dir = Path(skin_path)
        ini_path = skin_dir / "skin.ini"
        if not ini_path.is_file():
            return result
    except (OSError, TypeError, ValueError):
        return result

    text = _read_ini_text(ini_path)
    if text is None:
        return result

    section = ""
    combo_by_index: dict[int, str] = {}
    try:
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("//"):
                continue
            if "//" in line:
                line = line.split("//", 1)[0].strip()
                if not line:
                    continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if ":" not in line:
                continue
            raw_key, _, raw_value = line.partition(":")
            key = raw_key.strip().lower()
            value = raw_value.strip()
            if section == "general":
                if key == "hitcircleoverlayabovenumber":
                    flag = _parse_bool_flag(value)
                    if flag is not None:
                        result["hitcircle_overlay_above_number"] = flag
            elif section == "colours":
                match = _COMBO_KEY_RE.match(key)
                if match:
                    color = _parse_combo_color(value)
                    if color is not None:
                        combo_by_index[int(match.group(1))] = color
            elif section == "fonts":
                if key == "hitcircleprefix":
                    cleaned = _sanitize_prefix(value)
                    result["hitcircle_prefix"] = cleaned or DEFAULT_HITCIRCLE_PREFIX
                elif key == "hitcircleoverlap":
                    # Keep the exact signed value: positive pulls digits closer, 0 is
                    # neutral and negative spreads them apart. Never clamp to 0.
                    if _INT_RE.match(value):
                        try:
                            result["hitcircle_overlap"] = int(value)
                        except ValueError:
                            pass
    except Exception as exc:  # noqa: BLE001 - parser must never crash the app
        _log.warning("parse_skin_ini: unexpected error (%s)", exc.__class__.__name__)

    result["combo_colors"] = [combo_by_index[index] for index in sorted(combo_by_index)]
    return result


# ---------------------------------------------------------------------------
# Sprite loading
# ---------------------------------------------------------------------------


def _pick_sprite_path(files: dict[str, Path], base_name: str, prefer_hd: bool) -> Path | None:
    if prefer_hd:
        candidates = (f"{base_name}@2x.png", f"{base_name}.png")
    else:
        candidates = (f"{base_name}.png", f"{base_name}@2x.png")
    for name in candidates:
        found = files.get(name.lower())
        if found is not None:
            return found
    return None


def _downscale_to_max(img: Image.Image, max_side: int) -> Image.Image:
    width, height = img.size
    largest = max(width, height)
    if largest <= max_side or largest <= 0:
        return img
    scale = float(max_side) / float(largest)
    new_size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    # Pillow's Image.LANCZOS high-quality resampling keeps edges crisp.
    return img.resize(new_size, _LANCZOS)


def _encode_sprite(
    path: Path | None,
    max_side: int | None,
) -> tuple[str | None, bool, dict[str, Any] | None]:
    """Return ``(data_url_or_None, used_at_2x_source, logical_meta_or_None)``.

    ``logical_meta`` holds the osu! 1x logical size measured *before* any Lite
    downscale: ``{"logical_w", "logical_h", "is_2x"}``. In osu!, a 128 px
    hitcircle is the 1x reference and ``@2x`` sprites are exactly twice the
    pixel size of their 1x logical size, so ``HitCircleOverlap`` (always in 1x
    logical pixels) can be applied identically in Normal, @2x and Lite modes.
    """
    if path is None:
        return None, False, None
    used_hd = path.stem.lower().endswith("@2x")
    try:
        with Image.open(path) as opened:
            opened.load()
            img = opened.convert("RGBA")
        orig_w, orig_h = img.size
        logical_w = (float(orig_w) / 2.0) if used_hd else float(orig_w)
        logical_h = (float(orig_h) / 2.0) if used_hd else float(orig_h)
        if max_side is not None:
            img = _downscale_to_max(img, max_side)
        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        meta = {"logical_w": logical_w, "logical_h": logical_h, "is_2x": used_hd}
        return f"data:image/png;base64,{encoded}", used_hd, meta
    except Exception as exc:  # noqa: BLE001 - one broken sprite must not fail the skin
        safe_name = path.name.encode("ascii", "backslashreplace").decode("ascii")
        _log.warning(
            "load_skin_assets: cannot decode sprite %s (%s)",
            safe_name,
            exc.__class__.__name__,
        )
        return None, used_hd, None


def _safe_prefix_parent(skin_dir: Path, parts: list[str]) -> Path | None:
    """Resolve a normalized prefix parent folder, refusing to leave *skin_dir*."""
    try:
        base = skin_dir.resolve()
        candidate = skin_dir.joinpath(*parts).resolve() if parts else base
        candidate.relative_to(base)
    except (OSError, ValueError):
        return None
    try:
        if not candidate.is_dir():
            return None
    except OSError:
        return None
    return candidate


def load_skin_assets(skin_path: str, prefer_hd: bool = True) -> dict[str, Any]:
    """Load one skin's sprites as base64 PNG data URLs.

    ``prefer_hd=True`` prefers ``@2x`` files (kept at full resolution).
    ``prefer_hd=False`` (Lite mode) prefers 1x files and downscales oversized
    sprites to the per-asset limits in :data:`LITE_MAX_SIDES`.

    Raises :class:`SkinNotFoundError` when the skin folder does not exist.
    Missing or corrupt individual sprites (including each digit ``0``..``9``)
    are returned as ``None`` without failing the whole skin.

    The response also carries ``digit_meta``: for every loaded digit, its 1x
    logical size measured *before* any Lite downscale (``logical_w``,
    ``logical_h``) plus an ``is_2x`` flag, so the frontend can lay out combo
    numbers on osu!'s 128 px logical grid identically in Normal and Lite modes.
    """
    raw_path = str(skin_path or "").strip()
    skin_dir = Path(raw_path) if raw_path else None
    try:
        exists = bool(skin_dir is not None and skin_dir.is_dir())
    except OSError:
        exists = False
    if not exists or skin_dir is None:
        raise SkinNotFoundError(f"{SKIN_NOT_FOUND}: skin directory not found: {raw_path}")

    skin_dir = Path(os.path.abspath(str(skin_dir)))
    ini = parse_skin_ini(skin_dir)
    files = _file_map(skin_dir)

    max_sides: dict[str, int | None] = (
        {key: None for key in LITE_MAX_SIDES}
        if prefer_hd
        else dict(LITE_MAX_SIDES)
    )

    assets: dict[str, Any] = {
        "hitcircle": None,
        "hitcircleoverlay": None,
        "approachcircle": None,
        "digits": {str(digit): None for digit in range(10)},
    }
    used_hd_any = False

    for asset_key in ("hitcircle", "hitcircleoverlay", "approachcircle"):
        sprite_path = _pick_sprite_path(files, asset_key, prefer_hd)
        data_url, used_hd, _ = _encode_sprite(sprite_path, max_sides[asset_key])
        assets[asset_key] = data_url
        if data_url is not None and used_hd:
            used_hd_any = True

    # Digit prefix may contain sub-folders (e.g. "score/num"). parse_skin_ini
    # already rejected traversal; _safe_prefix_parent guards again.
    prefix_parts = [part for part in ini["hitcircle_prefix"].split("/") if part not in ("", ".")]
    digit_base = prefix_parts[-1] if prefix_parts else DEFAULT_HITCIRCLE_PREFIX
    parent_parts = prefix_parts[:-1]
    prefix_dir = _safe_prefix_parent(skin_dir, parent_parts)
    digit_files = files if (prefix_dir is None and not parent_parts) else (_file_map(prefix_dir) if prefix_dir is not None else {})

    digits: dict[str, str | None] = {str(digit): None for digit in range(10)}
    # 1x logical digit sizes (pre-downscale) keyed by digit character "0".."9".
    digit_meta: dict[str, dict[str, Any]] = {}
    for digit in range(10):
        sprite_path = _pick_sprite_path(digit_files, f"{digit_base}-{digit}", prefer_hd)
        data_url, used_hd, meta = _encode_sprite(sprite_path, max_sides["digit"])
        if data_url is not None:
            digits[str(digit)] = data_url
            if meta is not None:
                digit_meta[str(digit)] = meta
            if used_hd:
                used_hd_any = True
    assets["digits"] = digits

    return {
        "name": skin_dir.name,
        "path": str(skin_dir),
        "ini": ini,
        "assets": assets,
        "is_hd_mode": bool(used_hd_any),
        "digit_meta": digit_meta,
    }
