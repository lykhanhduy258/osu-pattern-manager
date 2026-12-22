"""Built-in osu! Wiki Mapping Techniques preset library (14 techniques with Before/After variants).

Based on: https://osu.ppy.sh/wiki/en/Beatmapping/Mapping_techniques
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app_backend.osu_parser import compute_pattern_hash

WIKI_SOURCE = "osu! Wiki — Mapping techniques"

WIKI_PRESETS: list[dict[str, Any]] = [
    # ------------------------------------------------------------------
    # FORMATIONS (Creative & Symmetrical Shapes)
    # ------------------------------------------------------------------
    {
        "id": "wiki_blanket_01",
        "title": "Blanket Combos",
        "category": "Formations",
        "subcategory": "Creative",
        "bpm": 180,
        "tags": ["formation", "blanket", "flow", "slider", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Circle ôm sát phần cong của slider (đồng tâm) để tạo bố cục gọn mắt và flow tự nhiên. "
            "Before: circle đặt lệch tâm, rời rạc khỏi đường cong slider."
        ),
        "before_hit_objects": (
            "156,220,1000,6,0,P|256:110|356:220,1,280\n"
            "212,268,1333,1,0,0:0:0:0:\n"
            "320,256,1500,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "156,220,1000,6,0,P|256:110|356:220,1,280\n"
            "256,220,1333,1,0,0:0:0:0:\n"
            "256,174,1500,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_flower_02",
        "title": "Flower Combos",
        "category": "Formations",
        "subcategory": "Creative",
        "bpm": 175,
        "tags": ["formation", "flower", "symmetry", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "1 tâm ở giữa + các note xếp vòng như cánh hoa, dễ đọc và tạo điểm nhấn ở đầu kiai/chorus. "
            "Before: các note rải méo mó, mất tính đối xứng."
        ),
        "before_hit_objects": (
            "244,198,1000,5,0,0:0:0:0:\n"
            "268,102,1171,1,0,0:0:0:0:\n"
            "348,162,1343,1,0,0:0:0:0:\n"
            "308,284,1514,1,0,0:0:0:0:\n"
            "166,262,1686,1,0,0:0:0:0:\n"
            "184,142,1857,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "256,192,1000,5,0,0:0:0:0:\n"
            "256,104,1171,1,0,0:0:0:0:\n"
            "340,165,1343,1,0,0:0:0:0:\n"
            "308,263,1514,1,0,0:0:0:0:\n"
            "204,263,1686,1,0,0:0:0:0:\n"
            "172,165,1857,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_star_03",
        "title": "Star Formations",
        "category": "Formations",
        "subcategory": "Symmetrical Shapes",
        "bpm": 180,
        "tags": ["formation", "star", "jump", "symmetry", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "5 đỉnh nối chéo thành hình ngôi sao 5 cánh — kinh điển cho jump 1/2 nhịp đều và aesthetic cao. "
            "Before: nối vòng quanh chu vi (chỉ thành ngũ giác, thiếu snap)."
        ),
        "before_hit_objects": (
            "256,80,1000,5,0,0:0:0:0:\n"
            "363,157,1167,1,0,0:0:0:0:\n"
            "322,283,1333,1,0,0:0:0:0:\n"
            "190,283,1500,1,0,0:0:0:0:\n"
            "149,157,1667,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "256,80,1000,5,0,0:0:0:0:\n"
            "322,283,1167,1,0,0:0:0:0:\n"
            "149,157,1333,1,0,0:0:0:0:\n"
            "363,157,1500,1,0,0:0:0:0:\n"
            "190,283,1667,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_diamond_04",
        "title": "Diamond / Square Formation",
        "category": "Formations",
        "subcategory": "Symmetrical Shapes",
        "bpm": 170,
        "tags": ["formation", "diamond", "symmetry", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Hình thoi đối xứng 4 hướng theo trục playfield, cực dễ đọc và phối tốt với Distance Snap. "
            "Before: 4 điểm lệch trục, khoảng cách không đều."
        ),
        "before_hit_objects": (
            "252,96,1000,5,0,0:0:0:0:\n"
            "378,204,1176,1,0,0:0:0:0:\n"
            "238,298,1353,1,0,0:0:0:0:\n"
            "144,174,1529,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "256,96,1000,5,0,0:0:0:0:\n"
            "368,192,1176,1,0,0:0:0:0:\n"
            "256,288,1353,1,0,0:0:0:0:\n"
            "144,192,1529,1,0,0:0:0:0:"
        ),
    },
    # ------------------------------------------------------------------
    # JUMPS (Hit Circle & Slider)
    # ------------------------------------------------------------------
    {
        "id": "wiki_antijump_05",
        "title": "Anti-Jumps",
        "category": "Jumps",
        "subcategory": "Hit Circle",
        "bpm": 180,
        "tags": ["jump", "anti-jump", "reading", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Nhảy nhưng xen kẽ cặp stack/overlap nhẹ hoặc hướng ngược kỳ vọng (visual misdirection) để tạo tension. "
            "Before: jump đối xứng thuần túy 1-2 thẳng."
        ),
        "before_hit_objects": (
            "140,120,1000,5,0,0:0:0:0:\n"
            "372,264,1167,1,0,0:0:0:0:\n"
            "140,120,1333,1,0,0:0:0:0:\n"
            "372,264,1500,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "140,120,1000,5,0,0:0:0:0:\n"
            "372,264,1167,1,0,0:0:0:0:\n"
            "316,220,1333,1,0,0:0:0:0:\n"
            "148,112,1500,1,0,0:0:0:0:\n"
            "204,160,1667,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_endpoint_06",
        "title": "Endpoint Slider Jumps",
        "category": "Jumps",
        "subcategory": "Slider",
        "bpm": 185,
        "tags": ["jump", "slider", "aim", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Khoảng nhảy được tính từ **tail (endpoint)** của slider trước đến head của object kế tiếp để spacing chuẩn. "
            "Before: đặt head theo head của slider, làm jump thực tế quá ngắn hoặc quá xa."
        ),
        "before_hit_objects": (
            "112,120,1000,6,0,L|208:120,1,96\n"
            "320,264,1324,2,0,L|416:264,1,96\n"
            "140,264,1649,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "112,120,1000,6,0,L|208:120,1,96\n"
            "392,264,1324,2,0,L|296:264,1,96\n"
            "120,264,1649,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_orbital_07",
        "title": "Orbital Sliders",
        "category": "Jumps",
        "subcategory": "Slider",
        "bpm": 170,
        "tags": ["jump", "slider", "orbital", "flow", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Các slider cong quay quanh 1 tâm chung như quỹ đạo, tạo chuyển động tròn mượt và giữ momentum. "
            "Before: các slider đặt song song cứng nhắc."
        ),
        "before_hit_objects": (
            "160,120,1000,6,0,L|280:120,1,120\n"
            "160,200,1353,2,0,L|280:200,1,120\n"
            "160,280,1706,2,0,L|280:280,1,120"
        ),
        "hit_objects": (
            "256,88,1000,6,0,P|346:134|358:234,1,170\n"
            "346,258,1353,2,0,P|256:298|166:258,1,170\n"
            "154,234,1706,2,0,P|166:134|256:88,1,170"
        ),
    },
    # ------------------------------------------------------------------
    # RHYTHM (Spacing & Streams)
    # ------------------------------------------------------------------
    {
        "id": "wiki_accel_08",
        "title": "Accelerated Spacing",
        "category": "Rhythm",
        "subcategory": "Spacing",
        "bpm": 180,
        "tags": ["rhythm", "spacing", "buildup", "stream", "1/4"],
        "license": "free-to-remix",
        "notes": (
            "Spacing tăng dần đều theo từng note để biểu diễn cao trào (crescendo/buildup). "
            "Before: spacing đều nhau nên không thể hiện được sự tăng năng lượng."
        ),
        "before_hit_objects": (
            "96,192,1000,5,0,0:0:0:0:\n"
            "136,192,1083,1,0,0:0:0:0:\n"
            "176,192,1167,1,0,0:0:0:0:\n"
            "216,192,1250,1,0,0:0:0:0:\n"
            "256,192,1333,1,0,0:0:0:0:\n"
            "296,192,1417,1,0,0:0:0:0:\n"
            "336,192,1500,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "96,192,1000,5,0,0:0:0:0:\n"
            "118,192,1083,1,0,0:0:0:0:\n"
            "148,188,1167,1,0,0:0:0:0:\n"
            "188,180,1250,1,0,0:0:0:0:\n"
            "240,168,1333,1,0,0:0:0:0:\n"
            "308,160,1417,1,0,0:0:0:0:\n"
            "396,176,1500,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_15deg_09",
        "title": "15 Degree Patterns",
        "category": "Rhythm",
        "subcategory": "Spacing",
        "bpm": 180,
        "tags": ["rhythm", "flow", "15-degree", "alt", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Mỗi note xoay thêm ~15° so với vector trước tạo đường cong cực mềm cho flow aim và reading. "
            "Before: góc bẻ đột ngột 90° khiến flow bị khựng."
        ),
        "before_hit_objects": (
            "120,240,1000,5,0,0:0:0:0:\n"
            "200,240,1167,1,0,0:0:0:0:\n"
            "200,160,1333,1,0,0:0:0:0:\n"
            "280,160,1500,1,0,0:0:0:0:\n"
            "280,80,1667,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "120,240,1000,5,0,0:0:0:0:\n"
            "192,226,1167,1,0,0:0:0:0:\n"
            "256,194,1333,1,0,0:0:0:0:\n"
            "308,146,1500,1,0,0:0:0:0:\n"
            "344,86,1667,1,0,0:0:0:0:"
        ),
    },
    {
        "id": "wiki_zigzag_stream_10",
        "title": "Zig-Zag Streams",
        "category": "Rhythm",
        "subcategory": "Streams",
        "bpm": 180,
        "tags": ["rhythm", "stream", "zig-zag", "1/4", "tech"],
        "license": "free-to-remix",
        "notes": (
            "Stream 1/4 chạy zic-zac biên độ kiểm soát để nhấn mạnh nhịp hoặc tăng độ khó flow aim. "
            "Before: biên độ quá rộng + lệch pha làm khó đọc/không công bằng."
        ),
        "before_hit_objects": (
            "120,120,1000,5,0,0:0:0:0:\n"
            "150,256,1083,1,0,0:0:0:0:\n"
            "196,104,1167,1,0,0:0:0:0:\n"
            "226,264,1250,1,0,0:0:0:0:\n"
            "272,118,1333,1,0,0:0:0:0:\n"
            "312,248,1417,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "120,170,1000,5,0,0:0:0:0:\n"
            "156,214,1083,1,0,0:0:0:0:\n"
            "192,170,1167,1,0,0:0:0:0:\n"
            "228,214,1250,1,0,0:0:0:0:\n"
            "264,170,1333,1,0,0:0:0:0:\n"
            "300,214,1417,1,0,0:0:0:0:\n"
            "336,170,1500,1,0,0:0:0:0:\n"
            "372,214,1583,1,0,0:0:0:0:"
        ),
    },
    # ------------------------------------------------------------------
    # SLIDERS (Patterns & Stylish)
    # ------------------------------------------------------------------
    {
        "id": "wiki_wave_11",
        "title": "Wave Sliders",
        "category": "Sliders",
        "subcategory": "Stylish",
        "bpm": 160,
        "tags": ["slider", "wave", "slider-art", "flow", "1/1"],
        "license": "free-to-remix",
        "notes": (
            "Đường Bézier sóng sine đều đặn, rất hợp với vocal/synth mượt kéo dài. "
            "Before: anchor bẻ gấp khúc nhọn thành đường răng cưa."
        ),
        "before_hit_objects": (
            "80,192,1000,6,0,L|160:112|240:272|320:112|400:272,1,452"
        ),
        "hit_objects": (
            "80,192,1000,6,0,B|120:96|180:96|220:192|220:192|260:288|320:288|360:192|360:192|400:96|440:96,1,430"
        ),
    },
    {
        "id": "wiki_parallel_12",
        "title": "Parallel Sliders",
        "category": "Sliders",
        "subcategory": "Patterns",
        "bpm": 170,
        "tags": ["slider", "parallel", "symmetry", "read", "1/2"],
        "license": "free-to-remix",
        "notes": (
            "Các slider đặt song song cùng hướng & chiều dài đồng nhất, tạo cấu trúc sạch sẽ và dễ đoán. "
            "Before: góc nghiêng và độ dài lệch nhau."
        ),
        "before_hit_objects": (
            "120,120,1000,6,0,L|260:100,1,141\n"
            "140,200,1353,2,0,L|300:230,1,163\n"
            "110,280,1706,2,0,L|230:270,1,120"
        ),
        "hit_objects": (
            "140,116,1000,6,0,L|300:116,1,160\n"
            "172,192,1353,2,0,L|332:192,1,160\n"
            "204,268,1706,2,0,L|364:268,1,160"
        ),
    },
    # ------------------------------------------------------------------
    # SPINNERS
    # ------------------------------------------------------------------
    {
        "id": "wiki_spinner_13",
        "title": "Pre/Post-Spinner Note",
        "category": "Spinners",
        "subcategory": "Additional Effects",
        "bpm": 180,
        "tags": ["spinner", "ending", "transition", "comfort"],
        "license": "free-to-remix",
        "notes": (
            "Đặt note dẫn vào tâm trước spinner và note thoát ra sau spinner có khoảng nghỉ hợp lý (≥1 beat) để không giật tay. "
            "Before: note sát ngay sau end-time spinner gây miss bất ngờ."
        ),
        "before_hit_objects": (
            "80,80,1000,5,0,0:0:0:0:\n"
            "256,192,1100,12,0,2600,0:0:0:0:\n"
            "460,320,2650,5,0,0:0:0:0:"
        ),
        "hit_objects": (
            "192,192,1000,5,0,0:0:0:0:\n"
            "256,192,1333,12,0,2667,0:0:0:0:\n"
            "320,192,3000,5,0,0:0:0:0:"
        ),
    },
    # ------------------------------------------------------------------
    # UNRANKABLE (Reference Only)
    # ------------------------------------------------------------------
    {
        "id": "wiki_unrankable_14",
        "title": "Stack Zero / Unrankable Ref",
        "category": "Unrankable",
        "subcategory": "Unrankable",
        "bpm": 180,
        "tags": ["unrankable", "stack-zero", "gimmick", "reference-only"],
        "license": "reference-only",
        "notes": (
            "Ví dụ kỹ thuật **Unrankable** (2 object trùng timestamp `1000 ms` — lỗi Stack Zero) chỉ dùng để nghiên cứu/test Overlap Detector, **không dùng cho map rank**. "
            "Before: Stack Zero (lỗi). After: Tách đúng 1/4 beat để rankable."
        ),
        "before_hit_objects": (
            "256,192,1000,5,0,0:0:0:0:\n"
            "256,192,1000,1,0,0:0:0:0:\n"
            "320,192,1167,1,0,0:0:0:0:"
        ),
        "hit_objects": (
            "256,192,1000,5,0,0:0:0:0:\n"
            "256,192,1083,1,0,0:0:0:0:\n"
            "320,192,1167,1,0,0:0:0:0:"
        ),
    },
]


def list_wiki_presets() -> list[dict[str, Any]]:
    """Return metadata + HitObjects for all built-in wiki mapping technique presets."""
    out = []
    for p in WIKI_PRESETS:
        item = dict(p)
        item["source_map"] = WIKI_SOURCE
        item["fingerprint"] = compute_pattern_hash(p["hit_objects"])
        out.append(item)
    return out


def to_library_record(preset: dict[str, Any]) -> dict[str, Any]:
    """Convert a preset dict into a patterns.json schema v2 record."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return {
        "schema_version": 2,
        "id": preset["id"],
        "fingerprint": compute_pattern_hash(preset["hit_objects"]),
        "title": f"[{preset['category']}] {preset['title']}",
        "tags": list(preset.get("tags", [])),
        "bpm": preset.get("bpm"),
        "source_map": WIKI_SOURCE,
        "creator": "osu! Wiki Contributors",
        "license": preset.get("license", "free-to-remix"),
        "notes": preset.get("notes", ""),
        "hit_objects": preset["hit_objects"],
        "before_hit_objects": preset.get("before_hit_objects", ""),
        "screenshot_filename": None,
        "created_at": now,
        "updated_at": now,
    }


def seed_missing_presets(existing_patterns: list[dict[str, Any]], preset_ids: list[str] | None = None) -> tuple[list[dict[str, Any]], int]:
    """Append built-in wiki presets that aren't already in existing_patterns (by id or fingerprint)."""
    known_ids = {str(p.get("id", "")) for p in existing_patterns}
    known_fps = {
        str(p.get("fingerprint") or compute_pattern_hash(p.get("hit_objects", "")))
        for p in existing_patterns
        if p.get("hit_objects")
    }
    wanted = set(preset_ids) if preset_ids else None
    added = 0
    out = list(existing_patterns)
    for preset in WIKI_PRESETS:
        if wanted is not None and preset["id"] not in wanted:
            continue
        rec = to_library_record(preset)
        if rec["id"] in known_ids or (rec["fingerprint"] and rec["fingerprint"] in known_fps):
            continue
        out.append(rec)
        known_ids.add(rec["id"])
        if rec["fingerprint"]:
            known_fps.add(rec["fingerprint"])
        added += 1
    return out, added
