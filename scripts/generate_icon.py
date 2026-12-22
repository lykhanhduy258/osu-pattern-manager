#!/usr/bin/env python3
"""Generate the osu! Pattern Manager desktop icon (no external image files).

Design (minimal monochrome white/grey):
  * Rounded-square charcoal background (#1E1E22, ~22% corner radius).
  * Very thin dark-grey border (#3A3A40) so the icon separates cleanly on both
    dark and light Windows taskbars.
  * Thick white hitcircle ring (#F4F4F5) with a wide opening in the top-right
    (35 deg .. 75 deg) and rounded stroke ends.
  * A thick white arrow with a rounded tail cap enters from the top-right
    through the opening and points exactly at the ring center.

Everything is rendered on a 1024x1024 supersampled canvas and downscaled with
Image.Resampling.LANCZOS to each target size (16..256) so edges stay crisp.

Outputs:
  * assets/app_icon.png            256x256 RGBA
  * assets/app_icon.ico            16, 32, 48, 64, 128, 256 px layers
  * frontend/public/app_icon.png   copy used as the WebView favicon

Run from anywhere:
    python scripts/generate_icon.py
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
PUBLIC_DIR = ROOT / "frontend" / "public"
PNG_PATH = ASSETS_DIR / "app_icon.png"
ICO_PATH = ASSETS_DIR / "app_icon.ico"
PUBLIC_PNG_PATH = PUBLIC_DIR / "app_icon.png"

ICO_SIZES: tuple[int, ...] = (16, 32, 48, 64, 128, 256)

# ---- Canvas & palette ------------------------------------------------------
CANVAS = 1024
BG_COLOR = (30, 30, 34, 255)       # #1E1E22 charcoal
BORDER_COLOR = (58, 58, 64, 255)   # #3A3A40 dark grey hairline
WHITE = (244, 244, 245, 255)       # #F4F4F5 soft white

# ---- Background ------------------------------------------------------------
BG_INSET = 5
BG_RADIUS = round(CANVAS * 0.22)   # ~22% of canvas width
BG_BORDER_WIDTH = 10               # very thin hairline after downscale

# ---- Hitcircle ring --------------------------------------------------------
CENTER = (CANVAS * 0.5, CANVAS * 0.537)   # (512, 550): optically centred
RING_OUTER_RADIUS = 292.0
RING_STROKE = 86.0                  # ~14.7% of outer diameter (584)
GAP_START_DEG = 35.0                # math angle (0 deg = +x, CCW)
GAP_END_DEG = 75.0                  # opening in the top-right quadrant

# ---- Arrow (from top-right through the gap to the exact center) -----------
ARROW_ANGLE_MATH_DEG = 55.0         # dead centre of the 35..75 deg gap
ARROW_TAIL_DISTANCE = 438.0         # center -> rounded tail cap center
ARROW_HEAD_LENGTH = 150.0           # base center -> tip (at ring center)
ARROW_HEAD_HALF_WIDTH = 106.0
ARROW_SHAFT_WIDTH = 68.0
ARROW_JOIN_RADIUS = 10.0            # slight rounding on arrowhead base corners
ARROW_TIP_RADIUS = 9.0              # rounded tip; outer edge lands on CENTER


def _polar(radius: float, screen_deg: float) -> tuple[float, float]:
    """Point at ``radius`` / ``screen_deg`` (0 = +x, clockwise because y is down)."""
    rad = math.radians(screen_deg)
    return (CENTER[0] + radius * math.cos(rad), CENTER[1] + radius * math.sin(rad))


def _circle(draw: ImageDraw.ImageDraw, center: tuple[float, float], radius: float) -> None:
    draw.ellipse(
        [center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius],
        fill=255,
    )


def _draw_background() -> Image.Image:
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        [BG_INSET, BG_INSET, CANVAS - BG_INSET, CANVAS - BG_INSET],
        radius=BG_RADIUS,
        fill=BG_COLOR,
        outline=BORDER_COLOR,
        width=BG_BORDER_WIDTH,
    )
    return canvas


def _draw_glyph_mask() -> Image.Image:
    """Return an L-mode mask of the white ring + arrow (255 = white)."""
    mask = Image.new("L", (CANVAS, CANVAS), 0)
    draw = ImageDraw.Draw(mask)

    # --- Ring -------------------------------------------------------------
    cap_radius = RING_STROKE / 2.0
    midline_radius = RING_OUTER_RADIUS - cap_radius
    # Screen angles: 0 deg = right, 90 deg = down. Math 35..75 deg above +x
    # maps to screen 285..325 deg (top-right). Rounded caps extend into the gap,
    # so rotate the arc endpoints outward by the cap's angular half-width to
    # keep the visible opening at ~40 degrees (35..75).
    gap_low_screen = 360.0 - GAP_END_DEG      # 285
    gap_high_screen = 360.0 - GAP_START_DEG   # 325
    cap_angular_half = math.degrees(math.asin(cap_radius / midline_radius))
    arc_start = gap_high_screen + cap_angular_half
    arc_end = gap_low_screen - cap_angular_half
    sweep = (arc_end - arc_start) % 360.0
    steps = 600
    arc_points = [
        _polar(midline_radius, arc_start + sweep * (i / steps))
        for i in range(steps + 1)
    ]
    draw.line(arc_points, fill=255, width=round(RING_STROKE), joint="curve")
    for endpoint in (arc_points[0], arc_points[-1]):
        _circle(draw, endpoint, cap_radius)

    # --- Arrow ------------------------------------------------------------
    screen_angle = -ARROW_ANGLE_MATH_DEG  # top-right in y-down coordinates
    rad = math.radians(screen_angle)
    ux, uy = math.cos(rad), math.sin(rad)  # center -> top-right
    px, py = -uy, ux                       # perpendicular unit vector

    # The tip is slightly rounded: its apex sits ARROW_TIP_RADIUS behind the
    # ring center and the cap circle reaches exactly to CENTER.
    tip = (
        CENTER[0] - ux * ARROW_TIP_RADIUS,
        CENTER[1] - uy * ARROW_TIP_RADIUS,
    )
    base = (CENTER[0] + ux * ARROW_HEAD_LENGTH, CENTER[1] + uy * ARROW_HEAD_LENGTH)
    tail = (CENTER[0] + ux * ARROW_TAIL_DISTANCE, CENTER[1] + uy * ARROW_TAIL_DISTANCE)
    corner_a = (
        base[0] + px * ARROW_HEAD_HALF_WIDTH,
        base[1] + py * ARROW_HEAD_HALF_WIDTH,
    )
    corner_b = (
        base[0] - px * ARROW_HEAD_HALF_WIDTH,
        base[1] - py * ARROW_HEAD_HALF_WIDTH,
    )

    # Shaft with a rounded tail cap (butt end merges into the arrowhead base).
    draw.line([tail, base], fill=255, width=round(ARROW_SHAFT_WIDTH), joint="curve")
    _circle(draw, tail, ARROW_SHAFT_WIDTH / 2.0)

    # Arrowhead: rounded tip reaching the ring center, rounded base joins.
    draw.polygon([tip, corner_a, corner_b], fill=255)
    _circle(draw, tip, ARROW_TIP_RADIUS)
    for corner in (corner_a, corner_b):
        _circle(draw, corner, ARROW_JOIN_RADIUS)

    return mask


def render_master() -> Image.Image:
    """Render the 1024x1024 RGBA master icon."""
    background = _draw_background()
    glyph_mask = _draw_glyph_mask()
    glyph = Image.new("RGBA", (CANVAS, CANVAS), WHITE)
    glyph.putalpha(glyph_mask)
    return Image.alpha_composite(background, glyph)


def _downscale(master: Image.Image, size: int) -> Image.Image:
    return master.resize((size, size), Image.Resampling.LANCZOS)


def generate_icons() -> dict[str, object]:
    """Render the master icon and write PNG + multi-size ICO outputs."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)

    master = render_master()
    frames = {size: _downscale(master, size) for size in ICO_SIZES}

    # 256x256 RGBA PNG (main UI / window icon source).
    png_image = frames[256]
    png_image.save(PNG_PATH, format="PNG", optimize=True)

    # Multi-layer Windows ICO with the exact six requested sizes. Passing the
    # pre-rendered LANCZOS frames via append_images avoids double resampling.
    ordered_sizes = sorted(ICO_SIZES)
    ico_image = frames[256]
    ico_image.save(
        ICO_PATH,
        format="ICO",
        sizes=[(size, size) for size in ordered_sizes],
        append_images=[frames[size] for size in ordered_sizes if size != 256],
        bitmap_format="bmp",  # DIB frames: best compatibility with Windows/PyInstaller
    )

    # Keep the WebView favicon in sync (Vite copies frontend/public -> dist).
    PUBLIC_PNG_PATH.write_bytes(PNG_PATH.read_bytes())

    entries = verify_ico(ICO_PATH, ICO_SIZES)
    return {"png": PNG_PATH, "ico": ICO_PATH, "public_png": PUBLIC_PNG_PATH, "entries": entries}


def verify_ico(path: Path, expected_sizes: tuple[int, ...] = ICO_SIZES) -> list[tuple[int, int, int, int]]:
    """Verify ICO header layers and that Pillow can decode every frame.

    Returns ``[(width, height, bit_count, byte_size), ...]`` in header order.
    """
    data = path.read_bytes()
    if len(data) < 6:
        raise ValueError(f"ICO too small: {path}")
    reserved, image_type, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or image_type != 1:
        raise ValueError(f"Not a valid ICO header in {path}")
    if count != len(expected_sizes):
        raise ValueError(f"ICO layer count {count} != expected {len(expected_sizes)}")

    entries: list[tuple[int, int, int, int]] = []
    seen: set[int] = set()
    for index in range(count):
        width, height, _colors, _reserved, _planes, bit_count, byte_size, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + index * 16
        )
        width = 256 if width == 0 else width
        height = 256 if height == 0 else height
        if width != height:
            raise ValueError(f"Non-square ICO layer {width}x{height}")
        if offset + byte_size > len(data) or byte_size <= 0:
            raise ValueError(f"ICO layer {width}x{height} is out of bounds")
        if bit_count not in (32, 24, 8, 4, 1):
            raise ValueError(f"Unexpected ICO bit count {bit_count}")
        seen.add(width)
        entries.append((width, height, bit_count, byte_size))

    if seen != set(expected_sizes):
        raise ValueError(f"ICO layer sizes {sorted(seen)} != expected {sorted(expected_sizes)}")

    with Image.open(path) as ico:
        if ico.format != "ICO":
            raise ValueError(f"Unexpected format {ico.format!r} for {path}")
        available = set(ico.ico.sizes())
        if available != {(size, size) for size in expected_sizes}:
            raise ValueError(f"Pillow sees sizes {sorted(available)} in {path}")
        for size in expected_sizes:
            frame = ico.ico.getimage((size, size)).convert("RGBA")
            if frame.size != (size, size):
                raise ValueError(f"Frame {size} decoded with wrong size {frame.size}")
            if frame.getpixel((size // 2, size // 2))[3] == 0:
                raise ValueError(f"Frame {size} center is fully transparent")

    return entries


def main() -> int:
    try:
        result = generate_icons()
    except Exception as exc:  # noqa: BLE001
        print(f"[generate_icon] ERROR: {exc}", file=sys.stderr)
        return 1
    entries = result["entries"]
    print(f"PNG : {PNG_PATH} ({Image.open(PNG_PATH).size[0]}x{Image.open(PNG_PATH).size[1]}, RGBA)")
    print(f"ICO : {ICO_PATH} ({len(entries)} layers)")
    for width, height, bits, size in entries:
        print(f"  - {width}x{height}, {bits}-bit, {size} bytes")
    print(f"FAV : {PUBLIC_PNG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
