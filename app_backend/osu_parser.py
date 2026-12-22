"""Core osu! [HitObjects] parsing, transformation, analysis, SVG rendering, and safe injection."""

from __future__ import annotations

import base64
import hashlib
import html
import math
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app_backend.logger import get_logger

_log = get_logger("osu_parser")

PLAYFIELD_W = 512
PLAYFIELD_H = 384

TYPE_CIRCLE = 1
TYPE_SLIDER = 2
TYPE_NEW_COMBO = 4
TYPE_SPINNER = 8
TYPE_COMBO_SKIP_MASK = 16 | 32 | 64


@dataclass
class TimingPoint:
    time: float
    beat_length: float
    meter: int = 4
    sample_set: int = 1
    sample_index: int = 0
    volume: int = 100
    uninherited: bool = True
    effects: int = 0

    @property
    def bpm(self) -> float | None:
        if self.uninherited and self.beat_length > 0:
            return round(60000.0 / self.beat_length, 2)
        return None

    @property
    def sv_multiplier(self) -> float:
        if not self.uninherited and self.beat_length < 0:
            return max(0.1, min(10.0, -100.0 / self.beat_length))
        return 1.0


@dataclass
class HitObject:
    raw: str
    x: int
    y: int
    time: int
    obj_type: int
    hit_sound: int
    rest: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        if self.obj_type & TYPE_SLIDER:
            return "slider"
        if self.obj_type & TYPE_SPINNER:
            return "spinner"
        return "circle"

    @property
    def is_new_combo(self) -> bool:
        return bool(self.obj_type & TYPE_NEW_COMBO)

    def end_time(
        self,
        timing_points: list[TimingPoint] | None = None,
        slider_multiplier: float = 1.4,
    ) -> int:
        if self.kind == "spinner" and self.rest:
            try:
                return int(round(float(self.rest[0])))
            except (TypeError, ValueError):
                return self.time
        if self.kind == "slider" and self.rest:
            sdata = self.parse_slider()
            if sdata and sdata["length"] > 0:
                beat_len = 500.0
                sv = 1.0
                if timing_points:
                    beat_len, sv = get_timing_at(timing_points, self.time)
                px_per_beat = max(1e-3, slider_multiplier * 100.0 * sv)
                dur = (sdata["length"] / px_per_beat) * beat_len * sdata["slides"]
                return int(round(self.time + max(0.0, dur)))
        return self.time

    def parse_slider(self) -> dict[str, Any] | None:
        if self.kind != "slider" or not self.rest:
            return None
        curve_spec = self.rest[0]
        parts = curve_spec.split("|")
        curve_type = parts[0] if parts else "L"
        anchors: list[tuple[int, int]] = [(self.x, self.y)]
        for pt in parts[1:]:
            if ":" in pt:
                px_s, py_s = pt.split(":", 1)
                try:
                    anchors.append((int(round(float(px_s))), int(round(float(py_s)))))
                except ValueError:
                    continue
        slides = 1
        length = 0.0
        if len(self.rest) >= 2:
            try:
                slides = max(1, int(float(self.rest[1])))
            except ValueError:
                slides = 1
        if len(self.rest) >= 3:
            try:
                length = max(0.0, float(self.rest[2]))
            except ValueError:
                length = 0.0
        return {
            "curve_type": curve_type,
            "anchors": anchors,
            "slides": slides,
            "length": length,
        }


def clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def cs_to_radius(cs: float = 4.0) -> float:
    """osu!standard circle radius in 512x384 playfield units."""
    cs_val = max(0.0, min(10.0, float(cs)))
    return max(8.0, 54.4 - 4.48 * cs_val)


def _is_hitobject_line(line: str) -> bool:
    """Validate a raw hit object line ``x,y,time,type,hitSound[,params[,sample]]``.

    Slider lines (with ``B|L|P|C`` curves), spinners and mania hold notes are
    accepted; headers, comments and osu! editor timestamp strings are rejected.
    """
    s = (line or "").strip()
    if not s or s.startswith("//") or (s.startswith("[") and s.endswith("]")):
        return False
    parts = s.split(",")
    if len(parts) < 5:
        return False
    try:
        x = float(parts[0].strip())
        y = float(parts[1].strip())
        t = float(parts[2].strip())
        obj_type = int(parts[3].strip())
        _hit_sound = int(parts[4].strip())
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(t)):
        return False
    # Circle=1, Slider=2, Spinner=8, Mania hold=128 (with new-combo bits 4/16/32/64).
    if not (obj_type & (TYPE_CIRCLE | TYPE_SLIDER | TYPE_SPINNER | 128)):
        return False
    return True


def normalize_clipboard_text(text: str) -> str:
    """Normalize clipboard text without dropping or reordering any content line.

    * ``\\r\\n`` / ``\\r`` -> ``\\n``
    * BOM (``\\ufeff``) removed
    * each line trimmed, empty lines removed
    * Unicode (Japanese/Vietnamese), slider curves, hitSample extras all kept
    """
    if not text:
        return ""
    cleaned = text.replace("\ufeff", "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw_line in cleaned.split("\n"):
        line = raw_line.strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def extract_hitobject_lines(text: str) -> tuple[list[str], list[str]]:
    """Return (valid_hitobject_lines, rejected_lines) preserving original order.

    Header lines such as ``[HitObjects]`` and ``//`` comments are dropped from
    both lists. Lines that look like plain data but are not valid hit objects
    are reported in *rejected_lines* for diagnostics.
    """
    normalized = normalize_clipboard_text(text)
    all_lines = [line for line in normalized.split("\n") if line]

    def _is_header(line: str) -> bool:
        return line.startswith("[") and line.endswith("]")

    # When section headers are present (e.g. a copied full .osu snippet), only
    # lines inside [HitObjects] are candidates – otherwise [TimingPoints] lines
    # could be mistaken for sliders (their 4th/5th fields are numeric too).
    has_headers = any(_is_header(line) for line in all_lines)
    in_hitobjects = not has_headers

    valid: list[str] = []
    rejected: list[str] = []
    for line in all_lines:
        if _is_header(line):
            in_hitobjects = line.lower() == "[hitobjects]"
            continue
        if line.startswith("//"):
            continue
        if has_headers and not in_hitobjects:
            continue
        if _is_hitobject_line(line):
            valid.append(line)
        else:
            rejected.append(line)
    return valid, rejected


def parse_clipboard_payload(text: str) -> dict[str, Any]:
    """Classify clipboard text copied from osu! Editor / a raw ``.osu`` file.

    Returns ``kind``:
      * ``"hitobjects"`` – at least one valid raw hit object line was found
      * ``"editor_timestamp"`` – only an osu! editor timestamp string like
        ``00:12:345 (1,2,3) - `` (no coordinates), no objects
      * ``"empty"`` – nothing usable
    """
    normalized = normalize_clipboard_text(text)
    lines, rejected = extract_hitobject_lines(normalized)
    if lines:
        times: list[int] = []
        for line in lines:
            try:
                times.append(int(round(float(line.split(",")[2].strip()))))
            except (ValueError, IndexError):
                pass
        return {
            "kind": "hitobjects",
            "count": len(lines),
            "hit_objects": "\n".join(lines),
            "text": normalized,
            "lines": lines,
            "rejected_count": len(rejected),
            "start_ms": min(times) if times else 0,
            "note": "",
        }
    if normalized and parse_editor_clipboard_timestamps(normalized):
        return {
            "kind": "editor_timestamp",
            "count": 0,
            "hit_objects": "",
            "text": normalized,
            "lines": [],
            "rejected_count": len(rejected),
            "start_ms": 0,
            "note": (
                "Clipboard chỉ chứa chuỗi timestamp của osu! Editor "
                "(không có tọa độ x,y,time). Hãy copy trực tiếp hit object "
                "hoặc mở file .osu tương ứng trước khi trích xuất."
            ),
        }
    return {
        "kind": "empty",
        "count": 0,
        "hit_objects": "",
        "text": normalized,
        "lines": [],
        "rejected_count": len(rejected),
        "start_ms": 0,
        "note": "Clipboard không chứa dòng HitObjects hợp lệ.",
    }


def parse_timing_points(lines: list[str]) -> list[TimingPoint]:
    points: list[TimingPoint] = []
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        parts = s.split(",")
        if len(parts) < 2:
            continue
        try:
            t = float(parts[0])
            bl = float(parts[1])
            meter = int(parts[2]) if len(parts) >= 3 else 4
            sample_set = int(parts[3]) if len(parts) >= 4 else 1
            sample_index = int(parts[4]) if len(parts) >= 5 else 0
            volume = int(parts[5]) if len(parts) >= 6 else 100
            uninherited = (int(parts[6]) == 1) if len(parts) >= 7 else (bl > 0)
            effects = int(parts[7]) if len(parts) >= 8 else 0
            points.append(
                TimingPoint(
                    time=t,
                    beat_length=bl,
                    meter=meter,
                    sample_set=sample_set,
                    sample_index=sample_index,
                    volume=volume,
                    uninherited=uninherited,
                    effects=effects,
                )
            )
        except ValueError:
            continue
    points.sort(key=lambda p: (p.time, 0 if p.uninherited else 1))
    return points


def get_timing_at(timing_points: list[TimingPoint], time_ms: float) -> tuple[float, float]:
    """Return (beat_length_ms, sv_multiplier) active at time_ms."""
    beat_len = 500.0
    sv = 1.0
    found_red = False
    for tp in timing_points:
        if tp.time > time_ms + 1e-3:
            break
        if tp.uninherited and tp.beat_length > 0:
            beat_len = tp.beat_length
            sv = 1.0
            found_red = True
        elif not tp.uninherited and tp.beat_length < 0:
            sv = tp.sv_multiplier
    if not found_red:
        for tp in timing_points:
            if tp.uninherited and tp.beat_length > 0:
                beat_len = tp.beat_length
                break
    return beat_len, sv


def parse_hit_objects(raw_text: str) -> tuple[list[HitObject], list[str]]:
    """Parse raw [HitObjects] lines. Returns (objects, errors)."""
    objects: list[HitObject] = []
    errors: list[str] = []

    if not raw_text or not raw_text.strip():
        return [], ["No [HitObjects] text provided."]

    lines = raw_text.splitlines()
    in_section = False
    has_section_header = any(l.strip().lower() == "[hitobjects]" for l in lines)

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped.lower() == "[hitobjects]"
            continue
        if has_section_header and not in_section:
            continue

        parts = [p.strip() for p in stripped.split(",")]
        if len(parts) < 5:
            errors.append(f"Line {idx}: expected at least 5 comma-separated fields.")
            continue
        try:
            x = int(round(float(parts[0])))
            y = int(round(float(parts[1])))
            time_ms = int(round(float(parts[2])))
            obj_type = int(parts[3])
            hit_sound = int(parts[4])
        except ValueError:
            errors.append(f"Line {idx}: invalid numeric fields in '{stripped[:60]}'.")
            continue

        if not (obj_type & (TYPE_CIRCLE | TYPE_SLIDER | TYPE_SPINNER | 128)):
            errors.append(f"Line {idx}: unrecognized object type bitmask ({obj_type}).")
            continue

        objects.append(
            HitObject(
                raw=stripped,
                x=x,
                y=y,
                time=time_ms,
                obj_type=obj_type,
                hit_sound=hit_sound,
                rest=parts[5:],
            )
        )

    objects.sort(key=lambda o: o.time)
    return objects, errors


def parse_osu_file(content: str) -> dict[str, Any]:
    """Parse metadata, all timing points, BPM range, CS, SliderMultiplier, and [HitObjects]."""
    sections: dict[str, list[str]] = {}
    current = None
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(raw_line)

    if "HitObjects" not in sections:
        raise ValueError("Invalid .osu file: missing [HitObjects] section.")

    def get_kv(section: str, key: str) -> str:
        for line in sections.get(section, []):
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip() == key:
                    return v.strip()
        return ""

    title = get_kv("Metadata", "Title")
    artist = get_kv("Metadata", "Artist")
    creator = get_kv("Metadata", "Creator")
    version = get_kv("Metadata", "Version")
    beatmap_id = get_kv("Metadata", "BeatmapID")
    beatmap_set_id = get_kv("Metadata", "BeatmapSetID")
    source_map = f"{artist} - {title} [{version}]" if title or artist else (version or "Unknown Map")
    if creator:
        source_map += f" ({creator})"

    cs = 4.0
    slider_multiplier = 1.4
    try:
        cs_str = get_kv("Difficulty", "CircleSize")
        if cs_str:
            cs = float(cs_str)
    except ValueError:
        pass
    try:
        sm_str = get_kv("Difficulty", "SliderMultiplier")
        if sm_str:
            slider_multiplier = float(sm_str)
    except ValueError:
        pass

    timing_points = parse_timing_points(sections.get("TimingPoints", []))
    bpms = sorted({tp.bpm for tp in timing_points if tp.bpm is not None})
    bpm = bpms[0] if bpms else None

    hit_objects_text = "\n".join(l for l in sections.get("HitObjects", []) if l.strip())
    objects, errors = parse_hit_objects(hit_objects_text)
    if not objects:
        detail = errors[0] if errors else "No valid hit objects found."
        raise ValueError(f"Could not extract hit objects: {detail}")

    return {
        "source_map": source_map,
        "title": title,
        "artist": artist,
        "creator": creator,
        "version": version,
        "beatmap_id": beatmap_id,
        "beatmap_set_id": beatmap_set_id,
        "bpm": bpm,
        "bpms": bpms,
        "multi_bpm": len(bpms) > 1,
        "cs": cs,
        "slider_multiplier": slider_multiplier,
        "timing_points": [
            {
                "time": tp.time,
                "beat_length": tp.beat_length,
                "bpm": tp.bpm,
                "sv_multiplier": tp.sv_multiplier,
                "uninherited": tp.uninherited,
            }
            for tp in timing_points
        ],
        "object_count": len(objects),
        "start_ms": objects[0].time,
        "end_ms": objects[-1].end_time(timing_points, slider_multiplier),
        "errors": errors,
        "hit_objects": hit_objects_text,
        "objects": [
            {"x": o.x, "y": o.y, "time": o.time, "kind": o.kind, "raw": o.raw}
            for o in objects
        ],
    }


def extract_time_range(hit_objects_text: str, start_ms: int | None, end_ms: int | None) -> str:
    """Filter parsed hit objects to [start_ms, end_ms] inclusive."""
    objects, _ = parse_hit_objects(hit_objects_text)
    filtered = []
    for o in objects:
        if start_ms is not None and o.time < start_ms:
            continue
        if end_ms is not None and o.time > end_ms:
            continue
        filtered.append(o.raw)
    if not filtered:
        raise ValueError("No hit objects found in the selected time range.")
    return "\n".join(filtered)


def parse_editor_clipboard_timestamps(text: str) -> tuple[int, int, list[int]] | None:
    """Parse osu! editor Ctrl+C string like '01:23:456 (1,2,3) - ' -> (start_ms, end_ms, combo_nums)."""
    m = re.search(r"(\d{2,}):(\d{2}):(\d{3})\s*\(([\d,\s]+)\)", text or "")
    if not m:
        return None
    mins, secs, ms = int(m.group(1)), int(m.group(2)), int(m.group(3))
    start_ms = mins * 60000 + secs * 1000 + ms
    combo_nums = [int(x.strip()) for x in m.group(4).split(",") if x.strip().isdigit()]
    return start_ms, start_ms, combo_nums


def extract_from_osu_by_editor_string(osu_content: str, editor_str: str) -> dict[str, Any]:
    """Extract hit objects starting from an osu! editor copied timestamp string."""
    parsed_clip = parse_editor_clipboard_timestamps(editor_str)
    if not parsed_clip:
        raise ValueError("Could not find an osu! editor timestamp like '01:23:456 (1,2,3) - '.")
    start_ms, _, combo_nums = parsed_clip
    parsed_map = parse_osu_file(osu_content)
    objs, _ = parse_hit_objects(parsed_map["hit_objects"])
    # Pick objects starting within ±15ms of start_ms, count matches combo_nums length if available
    idx_start = None
    for i, o in enumerate(objs):
        if o.time >= start_ms - 15:
            idx_start = i
            break
    if idx_start is None:
        raise ValueError(f"No hit objects found near {start_ms} ms.")
    count = len(combo_nums) if combo_nums else 1
    selected = objs[idx_start : idx_start + count]
    if not selected:
        raise ValueError("No hit objects matched the copied selection.")
    # Determine local BPM at selection start
    tps = parse_timing_points(
        [l for l in osu_content.splitlines() if l.strip() and "," in l]
    )
    local_bpm = parsed_map["bpm"]
    for tp in parsed_map.get("timing_points", []):
        if tp["uninherited"] and tp["time"] <= selected[0].time + 1 and tp["bpm"]:
            local_bpm = tp["bpm"]
    return {
        "hit_objects": "\n".join(o.raw for o in selected),
        "bpm": local_bpm,
        "source_map": parsed_map["source_map"],
        "start_ms": selected[0].time,
        "end_ms": selected[-1].time,
        "count": len(selected),
        "cs": parsed_map["cs"],
    }


# ---------------------------------------------------------------------------
# Analysis, Auto-Tagging & Deduplication Hash
# ---------------------------------------------------------------------------

def compute_pattern_hash(raw_text: str) -> str:
    """Normalized structural fingerprint ignoring absolute offset, shift, and hitsounds."""
    objs, _ = parse_hit_objects(raw_text)
    if not objs:
        return ""
    t0 = objs[0].time
    x0, y0 = objs[0].x, objs[0].y
    tokens = []
    for o in objs:
        # Round slightly to absorb ±1ms/±1px jitter
        dt = round((o.time - t0) / 2) * 2
        dx = round((o.x - x0) / 2) * 2
        dy = round((o.y - y0) / 2) * 2
        tokens.append(f"{o.kind[0]}:{dt}:{dx}:{dy}")
    payload = "|".join(tokens).encode("utf-8")
    return hashlib.sha1(payload).hexdigest()[:16]


def analyze_pattern(raw_text: str, bpm: float | None = None) -> dict[str, Any]:
    """Extract quantitative stats, snap divisors, archetype, and suggested osu!std tags."""
    objects, errors = parse_hit_objects(raw_text)
    if not objects:
        return {
            "count": 0,
            "circles": 0,
            "sliders": 0,
            "spinners": 0,
            "start_ms": 0,
            "end_ms": 0,
            "duration_ms": 0,
            "avg_spacing": 0.0,
            "min_spacing": 0.0,
            "max_spacing": 0.0,
            "slider_ratio": 0.0,
            "rhythm": "unknown",
            "archetype": "empty",
            "suggested_tags": [],
            "fingerprint": "",
            "errors": errors,
        }

    circles = sum(1 for o in objects if o.kind == "circle")
    sliders = sum(1 for o in objects if o.kind == "slider")
    spinners = sum(1 for o in objects if o.kind == "spinner")
    spacings: list[float] = []
    dts: list[int] = []

    for i in range(len(objects) - 1):
        a, b = objects[i], objects[i + 1]
        dt = b.time - a.time
        if dt > 0:
            dts.append(dt)
        if a.kind != "spinner" and b.kind != "spinner":
            spacings.append(math.hypot(b.x - a.x, b.y - a.y))

    avg_sp = round(sum(spacings) / len(spacings), 1) if spacings else 0.0
    min_sp = round(min(spacings), 1) if spacings else 0.0
    max_sp = round(max(spacings), 1) if spacings else 0.0
    slider_ratio = round(sliders / len(objects), 2)

    # Rhythm detection using BPM
    rhythm = "unknown"
    suggested: list[str] = []
    div_counts: dict[str, int] = {}
    if bpm and bpm > 0 and dts:
        beat_ms = 60000.0 / float(bpm)
        candidates = [(1.0, "1/1"), (0.5, "1/2"), (1 / 3, "1/3"), (0.25, "1/4"), (1 / 6, "1/6"), (0.125, "1/8")]
        for dt in dts:
            ratio = dt / beat_ms
            best_label = min(candidates, key=lambda c: abs(ratio - c[0]))[1]
            div_counts[best_label] = div_counts.get(best_label, 0) + 1
        dominant = max(div_counts.items(), key=lambda kv: kv[1])[0]
        if len(div_counts) >= 3 or (len(div_counts) == 2 and min(div_counts.values()) >= 2):
            rhythm = "mixed"
            suggested.append("mixed-rhythm")
        else:
            rhythm = dominant
            suggested.append(dominant)

    # Archetype detection
    archetype = "general"
    if slider_ratio >= 0.6 and sliders >= 2:
        archetype = "slider-heavy"
        suggested.append("slider")
        if avg_sp >= 120:
            suggested.append("tech")
    elif rhythm in ("1/4", "1/3", "1/6") and circles >= 7 and avg_sp <= 90:
        archetype = "stream"
        suggested.extend(["stream", "flow"])
    elif rhythm in ("1/4", "1/3") and 3 <= circles <= 6 and avg_sp <= 85:
        archetype = "burst"
        suggested.append("burst")
    elif avg_sp >= 130:
        archetype = "jump"
        suggested.extend(["jump", "aim"])
        if max_sp >= 260:
            suggested.append("wide")
    elif avg_sp <= 15 and len(objects) >= 2:
        archetype = "stack"
        suggested.append("stack")

    if bpm and bpm >= 210:
        suggested.append("high-bpm")

    # Deduplicate suggested tags
    seen: set[str] = set()
    clean_suggested = []
    for t in suggested:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            clean_suggested.append(t)

    start_ms = objects[0].time
    end_ms = objects[-1].end_time()
    return {
        "count": len(objects),
        "circles": circles,
        "sliders": sliders,
        "spinners": spinners,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "duration_ms": max(0, end_ms - start_ms),
        "avg_spacing": avg_sp,
        "min_spacing": min_sp,
        "max_spacing": max_sp,
        "slider_ratio": slider_ratio,
        "rhythm": rhythm,
        "avg_angle": compute_avg_angle(raw_text),
        "density": round(len(objects) / max(0.001, max(0, end_ms - start_ms) / 1000.0), 2) if end_ms > start_ms else float(len(objects)),
        "archetype": archetype,
        "suggested_tags": clean_suggested,
        "fingerprint": compute_pattern_hash(raw_text),
        "errors": errors,
    }


def get_pattern_stats(raw_text: str, bpm: float | None = None) -> dict[str, Any]:
    return analyze_pattern(raw_text, bpm=bpm)


# ---------------------------------------------------------------------------
# Advanced Transformations
# ---------------------------------------------------------------------------

def _resnap_time(time_ms: float, origin_ms: float, target_bpm: float, divisor: int) -> int:
    if target_bpm <= 0 or divisor <= 0:
        return int(round(time_ms))
    step_ms = (60000.0 / target_bpm) / divisor
    n = round((time_ms - origin_ms) / step_ms)
    return int(round(origin_ms + n * step_ms))


def transform_hit_objects(
    raw_text: str,
    target_offset: int | None = None,
    source_bpm: float | None = None,
    target_bpm: float | None = None,
    flip_h: bool = False,
    flip_v: bool = False,
    shift_x: int = 0,
    shift_y: int = 0,
    rotate_deg: float = 0.0,
    scale_spatial: float = 1.0,
    bbox_clamp: bool = True,
    preserve_slider_shape: bool = True,
    resnap_divisor: int = 0,
    combo_mode: str = "keep",
    hitsound_mode: str = "keep",
    anchor_prev_x: int | None = None,
    anchor_prev_y: int | None = None,
    anchor_distance: float | None = None,
    anchor_angle_deg: float | None = None,
) -> tuple[str, list[str]]:
    """Apply timing, spatial, combo, hitsound, resnap, and anchor transforms safely."""
    objects, errors = parse_hit_objects(raw_text)
    if not objects:
        return "", errors or ["No valid hit objects to transform."]

    warnings: list[str] = list(errors)
    first_time = objects[0].time
    bpm_scale = 1.0
    if source_bpm and target_bpm and source_bpm > 0 and target_bpm > 0:
        bpm_scale = float(source_bpm) / float(target_bpm)

    eff_scale = max(0.1, min(5.0, float(scale_spatial or 1.0)))
    rad = math.radians(float(rotate_deg or 0.0))
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    # Compute pattern centroid from object positions for natural rotation/scaling
    cx = sum(o.x for o in objects) / len(objects)
    cy = sum(o.y for o in objects) / len(objects)

    def raw_tx(px: float, py: float) -> tuple[float, float]:
        nx = PLAYFIELD_W - px if flip_h else px
        ny = PLAYFIELD_H - py if flip_v else py
        # Flip centroid consistently
        rcx = PLAYFIELD_W - cx if flip_h else cx
        rcy = PLAYFIELD_H - cy if flip_v else cy
        dx = (nx - rcx) * eff_scale
        dy = (ny - rcy) * eff_scale
        rx = dx * cos_a - dy * sin_a + rcx + float(shift_x)
        ry = dx * sin_a + dy * cos_a + rcy + float(shift_y)
        return rx, ry

    # First pass: compute floating transformed positions for all objects and slider anchors
    tx_objs: list[dict[str, Any]] = []
    for o in objects:
        fx, fy = raw_tx(o.x, o.y)
        anchors_tx: list[tuple[float, float]] = []
        curve_type = None
        if o.kind == "slider" and o.rest:
            parts = o.rest[0].split("|")
            curve_type = parts[0] if parts else "L"
            for pt in parts[1:]:
                if ":" in pt:
                    px_s, py_s = pt.split(":", 1)
                    try:
                        anchors_tx.append(raw_tx(float(px_s), float(py_s)))
                    except ValueError:
                        continue
        tx_objs.append({"obj": o, "x": fx, "y": fy, "curve_type": curve_type, "anchors": anchors_tx})

    # Optional Anchor-to-Previous-Object alignment (shifts whole pattern cleanly)
    if anchor_prev_x is not None and anchor_prev_y is not None and tx_objs:
        dist = float(anchor_distance) if anchor_distance is not None else 0.0
        ang = math.radians(float(anchor_angle_deg or 0.0))
        dest_x = float(anchor_prev_x) + dist * math.cos(ang)
        dest_y = float(anchor_prev_y) + dist * math.sin(ang)
        off_x = dest_x - tx_objs[0]["x"]
        off_y = dest_y - tx_objs[0]["y"]
        for item in tx_objs:
            item["x"] += off_x
            item["y"] += off_y
            item["anchors"] = [(ax + off_x, ay + off_y) for ax, ay in item["anchors"]]

    # Bounding-box shift clamp keeps spacing & slider shapes intact
    if bbox_clamp and tx_objs:
        check_xs: list[float] = []
        check_ys: list[float] = []
        for item in tx_objs:
            check_xs.append(item["x"])
            check_ys.append(item["y"])
            if not preserve_slider_shape:
                for ax, ay in item["anchors"]:
                    check_xs.append(ax)
                    check_ys.append(ay)
        min_x, max_x = min(check_xs), max(check_xs)
        min_y, max_y = min(check_ys), max(check_ys)
        corr_x = 0.0
        corr_y = 0.0
        if min_x < 0:
            corr_x = -min_x
        elif max_x > PLAYFIELD_W:
            corr_x = PLAYFIELD_W - max_x
        if min_y < 0:
            corr_y = -min_y
        elif max_y > PLAYFIELD_H:
            corr_y = PLAYFIELD_H - max_y
        if corr_x or corr_y:
            for item in tx_objs:
                item["x"] += corr_x
                item["y"] += corr_y
                item["anchors"] = [(ax + corr_x, ay + corr_y) for ax, ay in item["anchors"]]
            warnings.append(
                f"Pattern shifted by ({int(round(corr_x))}, {int(round(corr_y))}) px to stay inside 512×384 playfield."
            )

    origin_time = float(target_offset) if target_offset is not None else float(first_time)
    effective_bpm = float(target_bpm or source_bpm or 0.0)

    out_lines: list[str] = []
    for idx, item in enumerate(tx_objs):
        o: HitObject = item["obj"]
        nx = int(round(item["x"]))
        ny = int(round(item["y"]))
        if not preserve_slider_shape:
            nx = clamp(nx, 0, PLAYFIELD_W)
            ny = clamp(ny, 0, PLAYFIELD_H)

        rel_time = o.time - first_time
        new_t_f = origin_time + rel_time * bpm_scale
        if resnap_divisor and resnap_divisor > 0 and effective_bpm > 0:
            new_time = _resnap_time(new_t_f, origin_time, effective_bpm, int(resnap_divisor))
        else:
            new_time = int(round(new_t_f))
        new_time = max(0, new_time)

        # Combo / NC remapping
        base_type = o.obj_type & ~(TYPE_NEW_COMBO | TYPE_COMBO_SKIP_MASK)
        if combo_mode == "clear_nc":
            new_type = base_type
        elif combo_mode == "force_nc_first":
            new_type = base_type | (TYPE_NEW_COMBO if idx == 0 else 0)
        elif combo_mode == "nc_every_other":
            new_type = base_type | (TYPE_NEW_COMBO if idx % 2 == 0 else 0)
        else:
            new_type = o.obj_type

        # Hitsound remapping
        new_hs = o.hit_sound
        if hitsound_mode == "strip_all":
            new_hs = 0

        rest = list(o.rest)
        if o.kind == "slider" and rest:
            if item["curve_type"] is not None:
                new_parts = [item["curve_type"]]
                for ax, ay in item["anchors"]:
                    iax, iay = int(round(ax)), int(round(ay))
                    if not preserve_slider_shape:
                        iax = clamp(iax, 0, PLAYFIELD_W)
                        iay = clamp(iay, 0, PLAYFIELD_H)
                    new_parts.append(f"{iax}:{iay}")
                rest[0] = "|".join(new_parts)
            # Scale slider pixel length if spatial scale changed
            if len(rest) >= 3 and abs(eff_scale - 1.0) > 1e-4:
                try:
                    old_len = float(rest[2])
                    rest[2] = f"{old_len * eff_scale:.2f}".rstrip("0").rstrip(".")
                except ValueError:
                    pass
            # Strip slider edgeSounds / edgeSets / hitSample if requested
            if hitsound_mode == "strip_all":
                if len(rest) >= 4:
                    slides = max(1, int(float(rest[1]))) if len(rest) >= 2 else 1
                    rest[3] = "|".join(["0"] * (slides + 1))
                if len(rest) >= 5:
                    slides = max(1, int(float(rest[1]))) if len(rest) >= 2 else 1
                    rest[4] = "|".join(["0:0"] * (slides + 1))
                if len(rest) >= 6:
                    rest[5] = "0:0:0:0:"
            elif hitsound_mode == "strip_custom":
                if len(rest) >= 5:
                    slides = max(1, int(float(rest[1]))) if len(rest) >= 2 else 1
                    rest[4] = "|".join(["0:0"] * (slides + 1))
                if len(rest) >= 6:
                    rest[5] = "0:0:0:0:"
        elif o.kind == "spinner" and rest:
            try:
                old_end = int(round(float(rest[0])))
                dur = max(0, old_end - o.time)
                rest[0] = str(new_time + int(round(dur * bpm_scale)))
            except ValueError:
                pass
            if hitsound_mode in ("strip_all", "strip_custom") and len(rest) >= 2:
                rest[1] = "0:0:0:0:"
        elif o.kind == "circle" and hitsound_mode in ("strip_all", "strip_custom") and rest:
            rest[0] = "0:0:0:0:"

        fields = [str(nx), str(ny), str(new_time), str(new_type), str(new_hs)] + rest
        out_lines.append(",".join(fields))

    return "\n".join(out_lines), warnings


# ---------------------------------------------------------------------------
# Overlap Detection
# ---------------------------------------------------------------------------

def detect_overlaps(existing_osu_content: str, new_hit_objects_text: str) -> list[dict[str, Any]]:
    """Detect exact timestamp collisions or close overlaps before injecting into .osu."""
    new_objs, _ = parse_hit_objects(new_hit_objects_text)
    if not new_objs:
        return []
    try:
        parsed_map = parse_osu_file(existing_osu_content)
    except ValueError:
        return []
    existing_objs, _ = parse_hit_objects(parsed_map["hit_objects"])
    tps = parse_timing_points(
        [l for l in existing_osu_content.splitlines() if "," in l]
    )
    sm = parsed_map.get("slider_multiplier", 1.4)

    issues: list[dict[str, Any]] = []
    for n in new_objs:
        for e in existing_objs:
            if abs(n.time - e.time) <= 2:
                issues.append(
                    {
                        "severity": "error",
                        "time": n.time,
                        "message": f"Timestamp collision at {n.time} ms with existing {e.kind} ({e.x}, {e.y}).",
                    }
                )
            elif e.kind == "slider":
                e_end = e.end_time(tps, sm)
                if e.time < n.time <= e_end + 2:
                    issues.append(
                        {
                            "severity": "warning",
                            "time": n.time,
                            "message": f"Object at {n.time} ms falls inside existing slider ({e.time}–{e_end} ms).",
                        }
                    )
    return issues[:20]


# ---------------------------------------------------------------------------
# Curve sampling for crisp SVG slider rendering (pure Python, no deps)
# ---------------------------------------------------------------------------

def _bezier_point(pts: list[tuple[float, float]], t: float) -> tuple[float, float]:
    work = list(pts)
    n = len(work)
    for r in range(1, n):
        for i in range(n - r):
            work[i] = (
                (1 - t) * work[i][0] + t * work[i + 1][0],
                (1 - t) * work[i][1] + t * work[i + 1][1],
            )
    return work[0]


def _sample_bezier_segment(segment: list[tuple[int, int]], steps: int = 24) -> list[tuple[float, float]]:
    if len(segment) < 2:
        return [(float(p[0]), float(p[1])) for p in segment]
    if len(segment) == 2:
        return [(float(segment[0][0]), float(segment[0][1])), (float(segment[1][0]), float(segment[1][1]))]
    pts = [(float(p[0]), float(p[1])) for p in segment]
    return [_bezier_point(pts, i / steps) for i in range(steps + 1)]


def _sample_perfect_circle(p1: tuple[int, int], p2: tuple[int, int], p3: tuple[int, int], steps: int = 28) -> list[tuple[float, float]]:
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-4:
        return [(float(ax), float(ay)), (float(bx), float(by)), (float(cx), float(cy))]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)

    a1 = math.atan2(ay - uy, ax - ux)
    a2 = math.atan2(by - uy, bx - ux)
    a3 = math.atan2(cy - uy, cx - ux)

    def normalize(a: float) -> float:
        while a < 0:
            a += 2 * math.pi
        while a >= 2 * math.pi:
            a -= 2 * math.pi
        return a

    na1, na2, na3 = normalize(a1), normalize(a2), normalize(a3)
    d2 = (na2 - na1) % (2 * math.pi)
    d3 = (na3 - na1) % (2 * math.pi)
    sweep = d3 if d2 < d3 else d3 - 2 * math.pi

    return [
        (ux + r * math.cos(a1 + sweep * (i / steps)), uy + r * math.sin(a1 + sweep * (i / steps)))
        for i in range(steps + 1)
    ]


def sample_slider_curve(slider: dict[str, Any]) -> list[tuple[float, float]]:
    anchors: list[tuple[int, int]] = slider["anchors"]
    ctype = slider["curve_type"]
    if len(anchors) < 2:
        return [(float(p[0]), float(p[1])) for p in anchors]

    if ctype == "L":
        pts = [(float(p[0]), float(p[1])) for p in anchors]
    elif ctype == "P" and len(anchors) == 3:
        pts = _sample_perfect_circle(anchors[0], anchors[1], anchors[2])
    elif ctype == "C" and len(anchors) >= 2:
        pts = _sample_catmull_chain(anchors)
    else:
        pts = []
        seg: list[tuple[int, int]] = [anchors[0]]
        for i in range(1, len(anchors)):
            if anchors[i] == anchors[i - 1]:
                sampled = _sample_bezier_segment(seg)
                pts.extend(sampled if not pts else sampled[1:])
                seg = [anchors[i]]
            else:
                seg.append(anchors[i])
        if seg:
            sampled = _sample_bezier_segment(seg)
            pts.extend(sampled if not pts else sampled[1:])

    target_len = float(slider.get("length") or 0)
    if target_len > 0 and len(pts) >= 2:
        trimmed = [pts[0]]
        acc = 0.0
        for i in range(1, len(pts)):
            seg_len = math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            if acc + seg_len >= target_len:
                remain = target_len - acc
                if seg_len > 1e-6:
                    ratio = remain / seg_len
                    trimmed.append(
                        (
                            pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * ratio,
                            pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * ratio,
                        )
                    )
                break
            trimmed.append(pts[i])
            acc += seg_len
        pts = trimmed

    return pts


def _points_to_svg_path(pts: list[tuple[float, float]]) -> str:
    if not pts:
        return ""
    cmds = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for x, y in pts[1:]:
        cmds.append(f"L {x:.1f} {y:.1f}")
    return " ".join(cmds)


def render_pattern_svg(
    raw_text: str,
    show_numbers: bool = True,
    show_flow: bool = True,
    show_grid: bool = True,
    show_sliders: bool = True,
    show_spacing: bool = False,
    cs: float = 4.0,
    ghost_raw: str | None = None,
    width: int = 512,
    height: int = 384,
) -> str:
    """Render a crisp dark-mode 512x384 osu! playfield SVG with optional CS, spacing, and ghost overlay."""
    objects, _ = parse_hit_objects(raw_text)
    radius = cs_to_radius(cs)
    scale_r = max(12.0, min(34.0, radius * 0.62))  # Visually comfortable proportions for SVG preview
    pad = 28
    vb_x, vb_y = -pad, -pad
    vb_w, vb_h = PLAYFIELD_W + pad * 2, PLAYFIELD_H + pad * 2

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb_x} {vb_y} {vb_w} {vb_h}" '
        f'width="{width}" height="{height}" role="img" aria-label="osu! pattern preview">',
        "<defs>",
        '<linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">'
        '<stop offset="0%" stop-color="#131722"/><stop offset="100%" stop-color="#0f1115"/>'
        "</linearGradient>",
        '<marker id="flowArrow" viewBox="0 0 10 10" refX="7" refY="5" '
        'markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#66ccff" fill-opacity="0.72"/></marker>',
        "</defs>",
        f'<rect x="{vb_x}" y="{vb_y}" width="{vb_w}" height="{vb_h}" rx="10" fill="#0d0f14"/>',
        f'<rect x="0" y="0" width="{PLAYFIELD_W}" height="{PLAYFIELD_H}" rx="4" '
        'fill="url(#bgGrad)" stroke="#2a3142" stroke-width="1.5"/>',
    ]

    if show_grid:
        for gx in range(64, PLAYFIELD_W, 64):
            stroke = "#2b3347" if gx == 256 else "#1c2130"
            parts.append(f'<line x1="{gx}" y1="0" x2="{gx}" y2="{PLAYFIELD_H}" stroke="{stroke}" stroke-width="1"/>')
        for gy in range(64, PLAYFIELD_H, 64):
            stroke = "#2b3347" if gy == 192 else "#1c2130"
            parts.append(f'<line x1="0" y1="{gy}" x2="{PLAYFIELD_W}" y2="{gy}" stroke="{stroke}" stroke-width="1"/>')
        parts.append('<line x1="256" y1="184" x2="256" y2="200" stroke="#66ccff" stroke-opacity="0.35" stroke-width="1.2"/>')
        parts.append('<line x1="248" y1="192" x2="264" y2="192" stroke="#66ccff" stroke-opacity="0.35" stroke-width="1.2"/>')

    # Optional Ghost ("Before") overlay
    if ghost_raw:
        ghost_objs, _ = parse_hit_objects(ghost_raw)
        if len(ghost_objs) > 1:
            for i in range(len(ghost_objs) - 1):
                a, b = ghost_objs[i], ghost_objs[i + 1]
                if a.kind == "spinner" or b.kind == "spinner":
                    continue
                parts.append(
                    f'<line x1="{a.x}" y1="{a.y}" x2="{b.x}" y2="{b.y}" '
                    'stroke="#9aa3b2" stroke-opacity="0.22" stroke-width="1.2" stroke-dasharray="3,4"/>'
                )
        for go in ghost_objs:
            if go.kind == "spinner":
                continue
            parts.append(
                f'<circle cx="{go.x}" cy="{go.y}" r="{scale_r}" fill="none" '
                'stroke="#9aa3b2" stroke-opacity="0.28" stroke-width="1.8" stroke-dasharray="4,3"/>'
            )

    if not objects:
        parts.append(
            '<text x="256" y="192" text-anchor="middle" dominant-baseline="middle" '
            'fill="#7b8496" font-family="system-ui, sans-serif" font-size="14">No valid HitObjects</text>'
        )
        parts.append("</svg>")
        return "\n".join(parts)

    # Layer 1: Flow / spacing lines
    if show_flow and len(objects) > 1:
        for i in range(len(objects) - 1):
            a, b = objects[i], objects[i + 1]
            if a.kind == "spinner" or b.kind == "spinner":
                continue
            dx, dy = b.x - a.x, b.y - a.y
            dist = math.hypot(dx, dy)
            if dist < 2:
                continue
            mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
            parts.append(
                f'<line x1="{a.x}" y1="{a.y}" x2="{b.x}" y2="{b.y}" '
                'stroke="#66ccff" stroke-opacity="0.35" stroke-width="1.8" stroke-dasharray="5,4"/>'
            )
            if dist >= 36:
                parts.append(
                    f'<line x1="{a.x}" y1="{a.y}" x2="{mx:.1f}" y2="{my:.1f}" '
                    'stroke="#66ccff" stroke-opacity="0.0" marker-end="url(#flowArrow)"/>'
                )
            if show_spacing and dist >= 22:
                parts.append(
                    f'<text x="{mx:.1f}" y="{my - 6:.1f}" text-anchor="middle" '
                    'fill="#a9dfff" font-family="ui-monospace, monospace" font-size="9">'
                    f'{int(round(dist))}px</text>'
                )

    # Layer 2: Spinners
    for o in objects:
        if o.kind == "spinner":
            parts.append(
                '<circle cx="256" cy="192" r="118" fill="#66ccff" fill-opacity="0.07" '
                'stroke="#66ccff" stroke-opacity="0.65" stroke-width="2.5" stroke-dasharray="10,6"/>'
            )
            parts.append(
                '<circle cx="256" cy="192" r="56" fill="none" stroke="#ff66aa" stroke-opacity="0.55" stroke-width="2"/>'
            )
            parts.append(
                '<circle cx="256" cy="192" r="12" fill="#171a21" stroke="#e6e9f0" stroke-width="2"/>'
            )

    # Layer 3: Slider bodies
    if show_sliders:
        for o in objects:
            if o.kind != "slider":
                continue
            sdata = o.parse_slider()
            if not sdata:
                continue
            curve_pts = sample_slider_curve(sdata)
            if len(curve_pts) < 2:
                continue
            d = _points_to_svg_path(curve_pts)
            parts.append(
                f'<path d="{d}" fill="none" stroke="#66ccff" stroke-opacity="0.65" '
                f'stroke-width="{scale_r * 2:.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            parts.append(
                f'<path d="{d}" fill="none" stroke="#182030" stroke-opacity="0.92" '
                f'stroke-width="{max(4.0, scale_r * 2 - 5):.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            tx, ty = curve_pts[-1]
            parts.append(
                f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="{max(4.0, scale_r - 12):.1f}" fill="#66ccff" fill-opacity="0.85"/>'
            )
            if sdata["slides"] > 1:
                parts.append(
                    f'<text x="{tx:.1f}" y="{ty - 14:.1f}" text-anchor="middle" '
                    'fill="#e6e9f0" font-family="system-ui, sans-serif" font-size="10" font-weight="700">'
                    f'{sdata["slides"]}x</text>'
                )

    # Layer 4: Hit circles & slider heads
    combo_palette = ["#ff66aa", "#66ccff", "#9b87f5", "#3ecf8e"]
    combo_idx = 0
    obj_colors: list[tuple[int, str, HitObject]] = []
    for idx, o in enumerate(objects, start=1):
        if o.is_new_combo and idx > 1:
            combo_idx = (combo_idx + 1) % len(combo_palette)
        obj_colors.append((idx, combo_palette[combo_idx], o))

    for order_idx, color, o in reversed(obj_colors):
        if o.kind == "spinner":
            continue
        parts.append(
            f'<circle cx="{o.x}" cy="{o.y}" r="{scale_r:.1f}" fill="#1f2433" '
            f'stroke="{color}" stroke-width="3.2"/>'
        )
        parts.append(
            f'<circle cx="{o.x}" cy="{o.y}" r="{max(3.0, scale_r - 5):.1f}" fill="{color}" fill-opacity="0.22"/>'
        )
        if show_numbers:
            label = html.escape(str(order_idx))
            font_sz = max(9, min(14, int(round(scale_r * 0.6))))
            parts.append(
                f'<text x="{o.x}" y="{o.y + 0.5}" text-anchor="middle" dominant-baseline="central" '
                f'fill="#f3f6fb" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
                f'font-size="{font_sz}" font-weight="700">{label}</text>'
            )

    parts.append(
        '<text x="8" y="-10" fill="#7c8599" font-family="ui-monospace, monospace" font-size="10">'
        f'512×384 · CS {cs:g} · {len(objects)} objects</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def svg_to_data_uri(svg_markup: str) -> str:
    encoded = base64.b64encode(svg_markup.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


INJECT_MODES = ("replace_range", "append", "replace_all")


def _resolve_inject_mode(replace_range: bool, mode: str | None) -> str:
    if mode:
        candidate = str(mode).strip().lower()
        if candidate not in INJECT_MODES:
            raise ValueError(
                f"Unsupported inject mode '{mode}'. Expected one of: {', '.join(INJECT_MODES)}."
            )
        return candidate
    return "replace_range" if replace_range else "append"


def inject_into_osu_content(
    osu_content: str,
    new_hit_objects_text: str,
    replace_range: bool = False,
    mode: str | None = None,
) -> tuple[str, int]:
    """Insert/replace hit objects inside ``[HitObjects]``, keeping all other sections.

    Modes:
      * ``replace_range`` – remove existing objects whose time lies within the
        injected pattern's [min_time - 2ms, max_time + 2ms] range.
      * ``append`` – keep every existing hit object and add the new ones.
      * ``replace_all`` – replace the whole ``[HitObjects]`` section.
    """
    resolved_mode = _resolve_inject_mode(replace_range, mode)
    if not osu_content or not osu_content.strip():
        raise ValueError("Target .osu content is empty.")
    raw_pattern = (new_hit_objects_text or "").strip()
    if not raw_pattern:
        raise ValueError("Pattern dữ liệu rỗng: không có hit object nào để inject.")

    new_objs, errors = parse_hit_objects(new_hit_objects_text)
    if not new_objs:
        detail = errors[0] if errors else "No valid [HitObjects] to inject."
        raise ValueError(f"Dữ liệu pattern không có hit object hợp lệ: {detail}")

    newline = "\r\n" if "\r\n" in osu_content else "\n"
    lines = osu_content.splitlines()

    start_idx = None
    end_idx = len(lines)
    for i, line in enumerate(lines):
        if line.strip().lower() == "[hitobjects]":
            start_idx = i
            continue
        if start_idx is not None and i > start_idx:
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                end_idx = i
                break

    if start_idx is None:
        raise ValueError(
            "Target .osu file is missing a [HitObjects] section "
            "(không tìm thấy section [HitObjects])."
        )

    r_min = new_objs[0].time - 2
    r_max = new_objs[-1].time + 2

    existing_lines = lines[start_idx + 1 : end_idx]
    kept_non_obj: list[str] = []
    parsed_entries: list[tuple[int, int, str]] = []
    seq = 0

    for line in existing_lines:
        s = line.strip()
        if not s:
            continue
        if _is_hitobject_line(s):
            if resolved_mode == "replace_all":
                continue
            try:
                t_ms = int(round(float(s.split(",")[2])))
            except (ValueError, IndexError):
                kept_non_obj.append(line)
                continue
            if resolved_mode == "replace_range" and r_min <= t_ms <= r_max:
                continue
            parsed_entries.append((t_ms, seq, s))
            seq += 1
        else:
            kept_non_obj.append(line)

    for obj in new_objs:
        parsed_entries.append((obj.time, seq, obj.raw))
        seq += 1

    parsed_entries.sort(key=lambda item: (item[0], item[1]))
    # Keep any non-object comments before the merged list, then all objects.
    merged_hit_lines = kept_non_obj + [item[2] for item in parsed_entries]

    updated_lines = lines[: start_idx + 1] + merged_hit_lines + lines[end_idx:]
    updated_content = newline.join(updated_lines)
    if not updated_content.endswith(newline):
        updated_content += newline
    return updated_content, len(new_objs)


def _read_osu_file_preserve_newlines(abs_path: str) -> str:
    with open(abs_path, "r", encoding="utf-8-sig", newline="") as f:
        return f.read()


def write_text_atomic(target_path: str, content: str) -> None:
    """Write UTF-8 text through a temp file + ``os.replace`` in the same folder."""
    abs_target = os.path.abspath(target_path)
    directory = os.path.dirname(abs_target) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=directory, prefix=".osu_inject_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
            try:
                f.flush()
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_name, abs_target)
    except Exception:
        try:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
        except OSError:
            pass
        raise


def _inject_error_message(exc: BaseException, abs_path: str) -> str | None:
    if isinstance(exc, PermissionError):
        return (
            f"Không thể ghi file .osu (PermissionError): {abs_path}. "
            "File có thể đang bị osu! hoặc chương trình khác khóa, hoặc đang ở chế độ chỉ đọc (read-only). "
            "Hãy đóng osu!/bỏ thuộc tính Read-only rồi thử lại."
        )
    if isinstance(exc, FileNotFoundError):
        return f"Không tìm thấy file .osu: {abs_path}"
    if isinstance(exc, OSError):
        return f"Lỗi hệ thống khi ghi file .osu (OSError): {abs_path} — {exc}"
    return None


def inject_into_osu_file_on_disk(
    target_path: str,
    new_hit_objects_text: str,
    replace_range: bool = False,
    mode: str | None = None,
) -> dict[str, Any]:
    """Safely inject hit objects into a local ``.osu`` file.

    Creates ``<file>.osu.bak`` with ``shutil.copy2`` before overwriting and
    writes the result atomically through a temp file + ``os.replace``.
    """
    resolved_mode = _resolve_inject_mode(replace_range, mode)
    cleaned = str(target_path or "").strip().strip('"').strip("'")
    abs_path = os.path.abspath(os.path.expanduser(cleaned)) if cleaned else ""
    if not abs_path or not os.path.isfile(abs_path):
        msg = f"Không tìm thấy file .osu đích: {abs_path or target_path}"
        _log.error("Inject failed (FileNotFoundError): %s", msg)
        raise FileNotFoundError(msg)
    if not abs_path.lower().endswith(".osu"):
        raise ValueError("File đích phải có phần mở rộng .osu.")

    try:
        original_content = _read_osu_file_preserve_newlines(abs_path)
    except Exception as exc:
        msg = _inject_error_message(exc, abs_path) or f"Không đọc được file .osu: {abs_path} — {exc}"
        _log.exception("Inject failed while reading %s", abs_path)
        if isinstance(exc, PermissionError):
            raise PermissionError(msg) from exc
        if isinstance(exc, OSError):
            raise OSError(msg) from exc
        raise

    overlaps = (
        detect_overlaps(original_content, new_hit_objects_text)
        if resolved_mode != "replace_range"
        else []
    )
    try:
        updated_content, inserted_count = inject_into_osu_content(
            original_content,
            new_hit_objects_text,
            replace_range=replace_range,
            mode=resolved_mode,
        )
    except Exception:
        _log.exception("Inject validation failed for %s (mode=%s)", abs_path, resolved_mode)
        raise

    bak_path = abs_path + ".bak"
    try:
        shutil.copy2(abs_path, bak_path)
    except Exception as exc:
        msg = _inject_error_message(exc, abs_path) or f"Không tạo được bản sao lưu .osu.bak: {exc}"
        _log.exception("Inject failed while creating backup %s", bak_path)
        if isinstance(exc, PermissionError):
            raise PermissionError(msg) from exc
        if isinstance(exc, OSError):
            raise OSError(msg) from exc
        raise

    try:
        write_text_atomic(abs_path, updated_content)
    except Exception as exc:
        msg = _inject_error_message(exc, abs_path) or f"Không ghi được file .osu: {abs_path} — {exc}"
        _log.exception("Inject failed while writing %s (backup: %s)", abs_path, bak_path)
        if isinstance(exc, PermissionError):
            raise PermissionError(msg) from exc
        if isinstance(exc, OSError):
            raise OSError(msg) from exc
        raise

    _log.info(
        "Inject OK: target=%s mode=%s inserted=%d backup=%s",
        abs_path,
        resolved_mode,
        inserted_count,
        bak_path,
    )
    return {
        "target_path": abs_path,
        "backup_path": bak_path,
        "backup_created": True,
        "inserted_count": inserted_count,
        "mode": resolved_mode,
        "overlaps": overlaps,
    }


# ---------------------------------------------------------------------------
# Timestamp export / inject (osu! Editor timestamp -> target .osu)
# ---------------------------------------------------------------------------

_TS_COLON_RE = re.compile(
    r"^(?P<minutes>\d{1,3}):(?P<seconds>\d{1,2})[:.](?P<frac>\d{1,3})"
    r"(?:\s+\((?P<combo>[\d,\s]*)\))?\s*-?\s*$"
)
_PURE_MS_RE = re.compile(r"^\d{4,}$")


def parse_osu_timestamp(text: str) -> int | None:
    """Parse an osu! Editor timestamp or a strict millisecond string.

    Supported forms: ``00:42:050``, ``00:42:050 (1,2,3) - ``, ``01:23:456 (2) - ``,
    and short forms ``0:42:05``, ``0:42.050``, ``1:05.5``. Fractional digits are
    scaled by their length (``05`` = 50 ms, ``050`` = 50 ms, ``.5`` = 500 ms).
    Pure milliseconds require at least 4 digits; short integers and arbitrary
    text are rejected so this never conflicts with hit-object detection.
    """
    if not isinstance(text, str):
        return None
    cleaned = text.replace("\ufeff", "").strip()
    if not cleaned:
        return None
    if _PURE_MS_RE.match(cleaned):
        return int(cleaned)
    match = _TS_COLON_RE.match(cleaned)
    if not match:
        return None
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    if seconds > 59:
        return None
    frac_raw = match.group("frac")
    if len(frac_raw) == 1:
        millis = int(frac_raw) * 100
    elif len(frac_raw) == 2:
        millis = int(frac_raw) * 10
    else:
        millis = int(frac_raw)
    return minutes * 60000 + seconds * 1000 + millis


def format_osu_timestamp(ms: int) -> str:
    """Format milliseconds as ``MM:SS:mmm`` (e.g. 42050 -> ``00:42:050``)."""
    total = max(0, int(round(float(ms))))
    minutes, rem = divmod(total, 60000)
    seconds, millis = divmod(rem, 1000)
    return f"{minutes:02d}:{seconds:02d}:{millis:03d}"


def shift_hit_objects(
    raw_ho: str,
    target_ms: int,
    force_new_combo_first: bool = True,
) -> dict[str, Any]:
    """Shift hit objects so the first note starts exactly at ``target_ms``.

    All relative millisecond gaps, coordinates, hitsounds, slider curves,
    repeats, pixel lengths, edgeSounds, edgeSets and hitSample data are kept.
    When ``force_new_combo_first`` is true, only the first note gets the
    New Combo bit (type |= 4).
    """
    objects, errors = parse_hit_objects(raw_ho)
    if not objects:
        detail = errors[0] if errors else "No valid hit objects."
        raise ValueError(f"Pattern dữ liệu rỗng hoặc không hợp lệ: {detail}")
    try:
        target = int(round(float(target_ms)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Timestamp đích không hợp lệ: {target_ms}") from exc
    if target < 0:
        raise ValueError(f"Timestamp đích không hợp lệ: {target_ms}")
    first_time = objects[0].time
    delta = target - first_time
    shifted_lines: list[str] = []
    shifted_times: list[int] = []
    for idx, obj in enumerate(objects):
        new_time = obj.time + delta
        if new_time < 0:
            raise ValueError(
                f"Không thể dịch pattern tới {target} ms: hit object sẽ có thời gian âm."
            )
        obj_type = int(obj.obj_type)
        if idx == 0 and force_new_combo_first:
            obj_type |= TYPE_NEW_COMBO
        rest = list(obj.rest)
        if obj.kind == "spinner" and rest:
            try:
                old_end = int(round(float(rest[0])))
                rest[0] = str(old_end + delta)
            except (TypeError, ValueError):
                pass
        line = ",".join(
            [
                str(int(obj.x)),
                str(int(obj.y)),
                str(int(new_time)),
                str(obj_type),
                str(int(obj.hit_sound)),
            ]
            + rest
        )
        shifted_lines.append(line)
        shifted_times.append(new_time)
    return {
        "hit_objects": "\n".join(shifted_lines),
        "lines": shifted_lines,
        "count": len(shifted_lines),
        "start_ms": target,
        "end_ms": max(shifted_times) if shifted_times else target,
        "original_start_ms": first_time,
        "offset_ms": delta,
    }


def _detect_newline(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    if "\n" in text:
        return "\n"
    if "\r" in text:
        return "\r"
    return "\n"


def _find_hitobjects_section(lines_with_endings: list[str]) -> tuple[int, int] | None:
    """Return (header_line_index, end_index) for the exact [HitObjects] section."""
    start_idx: int | None = None
    for i, raw in enumerate(lines_with_endings):
        if raw.strip().lower() == "[hitobjects]":
            start_idx = i
            break
    if start_idx is None:
        return None
    end_idx = len(lines_with_endings)
    for j in range(start_idx + 1, len(lines_with_endings)):
        s = lines_with_endings[j].strip()
        if s.startswith("[") and s.endswith("]"):
            end_idx = j
            break
    return start_idx, end_idx


def _build_timestamp_injection(
    osu_content: str,
    raw_ho: str,
    target_ms: int,
    force_new_combo_first: bool = True,
) -> dict[str, Any]:
    if not osu_content or not osu_content.strip():
        return {"ok": False, "error": "Target .osu content is empty."}
    try:
        shifted = shift_hit_objects(
            raw_ho, target_ms, force_new_combo_first=force_new_combo_first
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    lines = osu_content.splitlines(keepends=True)
    section = _find_hitobjects_section(lines)
    if section is None:
        return {
            "ok": False,
            "error": (
                "Target .osu file is missing a [HitObjects] section "
                "(không tìm thấy section [HitObjects])."
            ),
        }
    start_idx, end_idx = section
    body = lines[start_idx + 1 : end_idx]
    start_ms = int(shifted["start_ms"])
    end_ms = int(shifted["end_ms"])
    newline = _detect_newline(osu_content)

    entries: list[tuple[int, int, str]] = []
    kept_comments: list[str] = []
    replaced_times: list[int] = []
    seq = 0
    for raw_line in body:
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _is_hitobject_line(stripped):
            try:
                t_ms = int(round(float(stripped.split(",")[2])))
            except (ValueError, IndexError):
                kept_comments.append(stripped)
                continue
            if start_ms <= t_ms <= end_ms:
                replaced_times.append(t_ms)
                continue
            entries.append((t_ms, seq, stripped))
            seq += 1
        else:
            kept_comments.append(stripped)

    for line in shifted["lines"]:
        t_ms = int(line.split(",")[2])
        entries.append((t_ms, seq, line))
        seq += 1

    entries.sort(key=lambda item: (item[0], item[1]))
    body_lines = kept_comments + [item[2] for item in entries]
    before_text = "".join(lines[: start_idx + 1])
    after_text = "".join(lines[end_idx:])
    if body_lines and not (before_text.endswith("\n") or before_text.endswith("\r")):
        before_text += newline
    if body_lines:
        body_text = "".join(line + newline for line in body_lines)
        if not after_text and not (
            osu_content.endswith("\n") or osu_content.endswith("\r")
        ):
            # Preserve a missing trailing newline on the original last line.
            body_text = body_text[: -len(newline)]
    else:
        body_text = newline if after_text and not (
            before_text.endswith("\n") or before_text.endswith("\r")
        ) else ""
    updated_content = before_text + body_text + after_text
    return {
        "ok": True,
        "updated_content": updated_content,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "formatted_start": format_osu_timestamp(start_ms),
        "formatted_end": format_osu_timestamp(end_ms),
        "inject_count": int(shifted["count"]),
        "replaced_count": len(replaced_times),
        "replaced_times": sorted(replaced_times),
        "hit_objects": shifted["hit_objects"],
        "lines": shifted["lines"],
    }


def _looks_like_existing_osu_path(source: str) -> bool:
    if not isinstance(source, str):
        return False
    if "\n" in source or "\r" in source or "\x00" in source:
        return False
    cleaned = source.strip()
    if not cleaned or not cleaned.lower().endswith(".osu"):
        return False
    try:
        return os.path.isfile(os.path.abspath(os.path.expanduser(cleaned)))
    except OSError:
        return False


def _read_osu_source_text(source: str) -> str:
    if _looks_like_existing_osu_path(source):
        return _read_osu_file_preserve_newlines(
            os.path.abspath(os.path.expanduser(source.strip()))
        )
    return str(source or "")


def preview_inject_at_timestamp(
    osu_source: str,
    raw_ho: str,
    target_ms: int,
    force_new_combo_first: bool = True,
) -> dict[str, Any]:
    """Preview injecting ``raw_ho`` at ``target_ms`` without writing anything.

    ``osu_source`` may be a path to an existing .osu file or raw .osu content.
    Returns ``{ok: False, error}`` when the target/section is missing.
    """
    try:
        content = _read_osu_source_text(osu_source)
    except Exception as exc:
        return {"ok": False, "error": f"Không đọc được file .osu: {exc}"}
    result = _build_timestamp_injection(
        content, raw_ho, target_ms, force_new_combo_first=force_new_combo_first
    )
    if not result.get("ok"):
        return {"ok": False, "error": str(result.get("error") or "Preview failed.")}
    return {k: v for k, v in result.items() if k != "updated_content"}


def inject_pattern_at_timestamp(
    target_path: str,
    raw_ho: str,
    target_ms: int,
    force_new_combo_first: bool = True,
) -> dict[str, Any]:
    """Inject ``raw_ho`` into ``target_path`` at ``target_ms``.

    Replaces existing hit objects whose timestamps fall inside
    ``[start_ms, end_ms]``, keeps all notes outside the range, sorts the
    [HitObjects] section ascending (stable), creates ``<target>.osu.bak`` with
    ``shutil.copy2`` and writes atomically through a temp file + os.replace.
    Original line endings (CRLF/LF) are preserved.
    """
    cleaned = str(target_path or "").strip().strip('"').strip("'")
    abs_path = os.path.abspath(os.path.expanduser(cleaned)) if cleaned else ""
    if not abs_path or not os.path.isfile(abs_path):
        return {"ok": False, "error": f"Không tìm thấy file .osu đích: {abs_path or target_path}"}
    if not abs_path.lower().endswith(".osu"):
        return {"ok": False, "error": "File đích phải có phần mở rộng .osu."}
    try:
        original_content = _read_osu_file_preserve_newlines(abs_path)
    except Exception as exc:
        _log.exception("Timestamp inject failed while reading %s", abs_path)
        msg = _inject_error_message(exc, abs_path) or (
            f"Không đọc được file .osu: {abs_path} — {exc}"
        )
        return {"ok": False, "error": msg}

    result = _build_timestamp_injection(
        original_content, raw_ho, target_ms, force_new_combo_first=force_new_combo_first
    )
    if not result.get("ok"):
        return {"ok": False, "error": str(result.get("error") or "Không thể tiêm vào .osu.")}
    updated_content = str(result["updated_content"])

    bak_path = abs_path + ".bak"
    try:
        shutil.copy2(abs_path, bak_path)
    except Exception as exc:
        _log.exception("Timestamp inject failed while creating backup %s", bak_path)
        msg = _inject_error_message(exc, abs_path) or (
            f"Không tạo được bản sao lưu .osu.bak: {exc}"
        )
        return {"ok": False, "error": msg}

    try:
        write_text_atomic(abs_path, updated_content)
    except Exception as exc:
        _log.exception(
            "Timestamp inject failed while writing %s (backup: %s)", abs_path, bak_path
        )
        msg = _inject_error_message(exc, abs_path) or (
            f"Không ghi được file .osu: {abs_path} — {exc}"
        )
        return {"ok": False, "error": msg}

    _log.info(
        "Timestamp inject OK: target=%s start=%d end=%d injected=%d replaced=%d backup=%s",
        abs_path,
        result["start_ms"],
        result["end_ms"],
        result["inject_count"],
        result["replaced_count"],
        bak_path,
    )
    return {
        "ok": True,
        "target_path": abs_path,
        "backup_path": bak_path,
        "backup_created": True,
        "start_ms": result["start_ms"],
        "end_ms": result["end_ms"],
        "formatted_start": result["formatted_start"],
        "formatted_end": result["formatted_end"],
        "injected_count": result["inject_count"],
        "inject_count": result["inject_count"],
        "replaced_count": result["replaced_count"],
        "replaced_times": result["replaced_times"],
        "hit_objects": result["hit_objects"],
        "file_name": os.path.basename(abs_path),
    }


def restore_backup_file(target_path: str, backup_path: str) -> None:
    """Restore ``backup_path`` over ``target_path`` byte-for-byte (atomic)."""
    abs_target = os.path.abspath(target_path)
    directory = os.path.dirname(abs_target) or "."
    os.makedirs(directory, exist_ok=True)
    with open(backup_path, "rb") as src:
        data = src.read()
    fd, tmp_name = tempfile.mkstemp(dir=directory, prefix=".osu_undo_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as dst:
            dst.write(data)
            try:
                dst.flush()
                os.fsync(dst.fileno())
            except OSError:
                pass
        os.replace(tmp_name, abs_target)
    except Exception:
        try:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Desktop Edition Additions: Catmull curve, serialization, metrics
# ---------------------------------------------------------------------------

def _sample_catmull_chain(anchors: list[tuple[int, int]], steps_per_seg: int = 16) -> list[tuple[float, float]]:
    """Sample a Catmull-Rom spline chain through anchors (osu! curve type 'C')."""
    if len(anchors) < 2:
        return [(float(p[0]), float(p[1])) for p in anchors]
    pts = [(float(p[0]), float(p[1])) for p in anchors]
    out: list[tuple[float, float]] = [pts[0]]
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < n else pts[i + 1]
        for s in range(1, steps_per_seg + 1):
            t = s / steps_per_seg
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def serialize_hit_object(obj: HitObject) -> str:
    """Serialize a HitObject dataclass back into a canonical osu! [HitObjects] line."""
    fields = [str(int(obj.x)), str(int(obj.y)), str(int(obj.time)), str(int(obj.obj_type)), str(int(obj.hit_sound))]
    fields.extend(obj.rest)
    return ",".join(fields)


def serialize_hit_objects(objects: list[HitObject]) -> str:
    """Serialize a list of HitObjects sorted by timestamp."""
    ordered = sorted(objects, key=lambda o: o.time)
    return "\n".join(serialize_hit_object(o) for o in ordered)


def update_slider_anchors(obj: HitObject, anchors: list[tuple[int, int]]) -> HitObject:
    """Update a slider HitObject's head + control anchors and refresh raw text."""
    if obj.kind != "slider" or not obj.rest or not anchors:
        return obj
    head_x, head_y = int(round(anchors[0][0])), int(round(anchors[0][1]))
    parts = obj.rest[0].split("|")
    curve_type = parts[0] if parts else "B"
    new_curve = "|".join([curve_type] + [f"{int(round(px))}:{int(round(py))}" for px, py in anchors[1:]])
    new_rest = list(obj.rest)
    new_rest[0] = new_curve
    updated = HitObject(
        raw="",
        x=head_x,
        y=head_y,
        time=obj.time,
        obj_type=obj.obj_type,
        hit_sound=obj.hit_sound,
        rest=new_rest,
    )
    updated.raw = serialize_hit_object(updated)
    return updated


def pair_metrics(a: HitObject, b: HitObject) -> dict[str, float]:
    """Return distance (px), angle (deg), and delta time (ms) between two HitObjects."""
    dx = float(b.x - a.x)
    dy = float(b.y - a.y)
    dist = math.hypot(dx, dy)
    angle = math.degrees(math.atan2(dy, dx))
    return {
        "distance": round(dist, 1),
        "angle": round(angle, 1),
        "dt": float(b.time - a.time),
    }


def compute_avg_angle(raw_text: str) -> float:
    """Compute average turn angle (0..180 deg) between consecutive non-spinner vectors."""
    objs, _ = parse_hit_objects(raw_text)
    pts = [o for o in objs if o.kind != "spinner"]
    if len(pts) < 3:
        return 0.0
    angles: list[float] = []
    for i in range(len(pts) - 2):
        v1x, v1y = pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y
        v2x, v2y = pts[i + 2].x - pts[i + 1].x, pts[i + 2].y - pts[i + 1].y
        m1 = math.hypot(v1x, v1y)
        m2 = math.hypot(v2x, v2y)
        if m1 < 1e-4 or m2 < 1e-4:
            continue
        dot = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (m1 * m2)))
        angles.append(math.degrees(math.acos(dot)))
    return round(sum(angles) / len(angles), 1) if angles else 0.0


def classify_pattern_tags(pattern: dict[str, Any]) -> set[str]:
    """Derive filterable object/style types for a pattern record."""
    raw = str(pattern.get("hit_objects", ""))
    objs, _ = parse_hit_objects(raw)
    kinds = {o.kind for o in objs}
    tags = {str(t).strip().lower() for t in (pattern.get("tags") or []) if str(t).strip()}
    result: set[str] = set()
    if "circle" in kinds:
        result.add("circle")
    if "slider" in kinds or "slider" in tags:
        result.add("slider")
    if "spinner" in kinds or "spinner" in tags:
        result.add("spinner")
    for key in ("stream", "jump", "tech"):
        if key in tags:
            result.add(key)
    stats = analyze_pattern(raw, pattern.get("bpm"))
    arch = str(stats.get("archetype", "")).lower()
    if arch in ("stream", "jump"):
        result.add(arch)
    return result
