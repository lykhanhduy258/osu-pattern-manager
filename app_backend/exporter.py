"""Multi-format exporters and importers: Offline HTML, JSON, .osupack (ZIP), and TXT."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import shutil
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app_backend import paths
from app_backend.logger import get_logger
from app_backend.osu_parser import (
    compute_pattern_hash,
    get_pattern_stats,
    render_pattern_svg,
    svg_to_data_uri,
)


def image_file_to_data_uri(image_path: str) -> str | None:
    if not image_path or not os.path.isfile(image_path):
        return None
    mime, _ = mimetypes.guess_type(image_path)
    if not mime:
        mime = "image/png"
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


_log = get_logger("exporter")


def resolve_templates_dir(templates_dir: str | None = None) -> Path:
    """Locate ``templates/export_template.html`` via resource_dir() when frozen.

    Always prefers the bundled read-only resources directory (``sys._MEIPASS``
    in a onefile .exe) and never depends on the current working directory.
    """
    candidates: list[Path] = []
    if templates_dir:
        candidates.append(Path(templates_dir))
    candidates.append(paths.resource_dir() / "templates")
    for candidate in candidates:
        if (candidate / "export_template.html").is_file():
            return candidate
    tried = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(f"export_template.html not found. Tried: {tried}")


def build_standalone_html(
    patterns: list[dict[str, Any]],
    images_dir: str,
    templates_dir: str,
    export_title: str = "osu! Pattern Library Export",
    active_filter: str = "",
) -> str:
    """Render a single self-contained offline dark-mode HTML file (v2 compatible)."""
    resolved_templates = resolve_templates_dir(templates_dir)
    prepared: list[dict[str, Any]] = []
    all_tags: set[str] = set()

    for p in patterns:
        raw_ho = p.get("hit_objects", "")
        cs_val = float(p.get("cs", 4.0) or 4.0)
        svg_markup = render_pattern_svg(
            raw_ho,
            show_numbers=True,
            show_flow=True,
            show_grid=True,
            show_sliders=True,
            cs=cs_val,
        )
        svg_uri = svg_to_data_uri(svg_markup)
        stats = get_pattern_stats(raw_ho, bpm=p.get("bpm"))

        screenshot_uri = None
        img_name = p.get("screenshot_filename")
        if img_name:
            candidate = os.path.join(images_dir, os.path.basename(img_name))
            screenshot_uri = image_file_to_data_uri(candidate)

        tags = [str(t).strip() for t in (p.get("tags") or []) if str(t).strip()]
        for t in tags:
            all_tags.add(t.lower())

        prepared.append(
            {
                "id": p.get("id", ""),
                "title": p.get("title", "Untitled Pattern"),
                "tags": tags,
                "tags_joined": ",".join(t.lower() for t in tags),
                "bpm": p.get("bpm", ""),
                "source_map": p.get("source_map", ""),
                "notes": p.get("notes", ""),
                "created_at": p.get("created_at", ""),
                "hit_objects": raw_ho,
                "svg_uri": svg_uri,
                "screenshot_uri": screenshot_uri,
                "stats": stats,
            }
        )

    env = Environment(
        loader=FileSystemLoader(str(resolved_templates)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("export_template.html")
    return template.render(
        export_title=export_title,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        active_filter=active_filter,
        total_count=len(prepared),
        all_tags=sorted(all_tags),
        patterns=prepared,
    )


def export_html_file(
    output_path: str,
    patterns: list[dict[str, Any]],
    images_dir: str,
    templates_dir: str,
    export_title: str = "osu! Pattern Library Export",
    active_filter: str = "",
) -> str:
    html_text = build_standalone_html(
        patterns=patterns,
        images_dir=images_dir,
        templates_dir=templates_dir,
        export_title=export_title,
        active_filter=active_filter,
    )
    Path(output_path).write_text(html_text, encoding="utf-8")
    return output_path


def export_json_file(output_path: str, patterns: list[dict[str, Any]]) -> str:
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(patterns, f, ensure_ascii=False, indent=2)
    return output_path


def export_txt_file(output_path: str, patterns: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for p in patterns:
        raw = str(p.get("hit_objects", "")).strip()
        if not raw:
            continue
        if len(patterns) > 1:
            blocks.append(f"// {p.get('title', 'Pattern')} (BPM: {p.get('bpm', '')})\n{raw}")
        else:
            blocks.append(raw)
    Path(output_path).write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return output_path


def export_osupack_file(
    output_path: str,
    patterns: list[dict[str, Any]],
    images_dir: str,
) -> str:
    """Create a .osupack ZIP archive containing patterns.json and referenced images/."""
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("patterns.json", json.dumps(patterns, ensure_ascii=False, indent=2))
        added_imgs: set[str] = set()
        for p in patterns:
            img_name = p.get("screenshot_filename")
            if not img_name:
                continue
            base = os.path.basename(img_name)
            if base in added_imgs:
                continue
            src = os.path.join(images_dir, base)
            if os.path.isfile(src):
                zf.write(src, arcname=f"images/{base}")
                added_imgs.add(base)
        manifest = {
            "format": "osupack",
            "schema_version": 2,
            "pattern_count": len(patterns),
            "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return output_path


def _normalize_imported_record(rec: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    raw_ho = str(rec.get("hit_objects", "")).strip()
    out = dict(rec)
    out.setdefault("schema_version", 2)
    out.setdefault("id", f"pat_{uuid.uuid4().hex[:10]}")
    out.setdefault("title", "Imported Pattern")
    out.setdefault("tags", [])
    out.setdefault("source_map", "")
    out.setdefault("notes", "")
    out.setdefault("screenshot_filename", None)
    out.setdefault("created_at", now)
    out.setdefault("updated_at", now)
    if not out.get("fingerprint") and raw_ho:
        out["fingerprint"] = compute_pattern_hash(raw_ho)
    return out


def import_json_file(json_path: str) -> list[dict[str, Any]]:
    with open(json_path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict):
        if "patterns" in data and isinstance(data["patterns"], list):
            items = data["patterns"]
        else:
            items = [data]
    elif isinstance(data, list):
        items = data
    else:
        raise ValueError("Unsupported JSON format: expected a list or object of patterns.")
    return [_normalize_imported_record(x) for x in items if isinstance(x, dict)]


def import_osupack_file(pack_path: str, images_dir: str) -> list[dict[str, Any]]:
    """Extract patterns and embedded images from a .osupack ZIP archive."""
    os.makedirs(images_dir, exist_ok=True)
    with zipfile.ZipFile(pack_path, "r") as zf:
        names = zf.namelist()
        if "patterns.json" not in names:
            raise ValueError("Invalid .osupack archive: missing patterns.json.")
        raw_json = zf.read("patterns.json").decode("utf-8-sig")
        data = json.loads(raw_json)
        if not isinstance(data, list):
            raise ValueError("Invalid patterns.json inside .osupack archive.")

        # Copy embedded images safely without path traversal
        img_remap: dict[str, str] = {}
        for member in names:
            if not member.startswith("images/") or member.endswith("/"):
                continue
            base = os.path.basename(member)
            if not base:
                continue
            dest_name = base
            dest_path = os.path.join(images_dir, dest_name)
            if os.path.exists(dest_path):
                stem, ext = os.path.splitext(base)
                dest_name = f"{stem}_{uuid.uuid4().hex[:6]}{ext}"
                dest_path = os.path.join(images_dir, dest_name)
            with zf.open(member, "r") as src_f, open(dest_path, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            img_remap[base] = dest_name

        records: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            rec = _normalize_imported_record(item)
            old_img = rec.get("screenshot_filename")
            if old_img:
                base = os.path.basename(old_img)
                if base in img_remap:
                    rec["screenshot_filename"] = img_remap[base]
            records.append(rec)
        return records
