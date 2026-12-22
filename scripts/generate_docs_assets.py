#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render the offline documentation illustrations for osu! Pattern Manager.

The script uses only Pillow (no network, no external SVG rasterizer). Every
diagram is drawn at 2x and downscaled with ``Image.LANCZOS`` so text and thin
lines stay crisp on high-DPI screens.

Outputs (default):
    docs/assets/app_layout_overview.png
    docs/assets/export_inject_workflow.png
    docs/assets/lite_vs_normal_and_skin.png
    docs/assets/troubleshooting_guide.png

Optional:
    python scripts/generate_docs_assets.py --html docs/index.html
        Embed every PNG as a base64 ``data:`` URL in the self-contained wiki.
    python scripts/generate_docs_assets.py --emit-base64
        Print the data URLs (useful for debugging the embed step).
    python scripts/generate_docs_assets.py --json docs/assets/embedded_base64.json
        Write a JSON map of asset name -> data URL.

The drawings intentionally mirror the real UI labels from
``frontend/src/components/*`` and the real workflow in
``frontend/src/components/inspector/ExportInjectTab.tsx`` +
``app_backend/osu_parser.py``.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Global look & feel
# ---------------------------------------------------------------------------

SS = 2  # supersampling factor (render 2x, downscale with LANCZOS)
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "docs" / "assets"
DEFAULT_HTML = ROOT / "docs" / "index.html"

BG = "#F5F7FB"
CARD = "#FFFFFF"
INK = "#121620"
MUTED = "#5A6476"
DIM = "#8B95A7"
BORDER = "#DCE2EC"
BORDER_SOFT = "#E9EDF4"
SOFT = "#F4F6FA"

PINK = "#E4519A"
PINK_FILL = "#F06AA9"
PINK_SOFT = "#FDEBF4"
CYAN = "#268FC9"
CYAN_SOFT = "#E7F4FB"
GREEN = "#1D9460"
GREEN_SOFT = "#E6F6EE"
AMBER = "#A96C14"
AMBER_SOFT = "#FCF2E1"
RED = "#CF3F58"
RED_SOFT = "#FBEAEE"
PURPLE = "#7A5AD6"
PURPLE_SOFT = "#F0ECFC"

DARK = "#161C27"
DARK_2 = "#1E2635"
DARK_3 = "#2A3446"
CODE_BG = "#10151E"
CODE_TEXT = "#DCE6F5"

OSU_COLORS = ["#F06AA9", "#5BB8E8", "#9B7BE8", "#3FC28A", "#F0B24A"]


# ---------------------------------------------------------------------------
# Font discovery (Vietnamese-capable first)
# ---------------------------------------------------------------------------

_WINDOWS_FONTS = Path("C:/Windows/Fonts")


def _font_candidates() -> dict[str, list[Path]]:
    win = _WINDOWS_FONTS
    return {
        "regular": [
            win / "segoeui.ttf",
            win / "arial.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        ],
        "semibold": [
            win / "seguisb.ttf",
            win / "segoeuib.ttf",
            win / "arialbd.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ],
        "bold": [
            win / "segoeuib.ttf",
            win / "seguisb.ttf",
            win / "arialbd.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ],
        "mono": [
            win / "consola.ttf",
            win / "cour.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
            Path("/System/Library/Fonts/Supplemental/Courier New.ttf"),
        ],
        "mono_bold": [
            win / "consolab.ttf",
            win / "consola.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
        ],
    }


def _first_existing(paths: Iterable[Path]) -> Path | None:
    for path in paths:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


FONT_PATHS: dict[str, Path | None] = {
    key: _first_existing(value) for key, value in _font_candidates().items()
}
if FONT_PATHS["regular"] is None:
    raise SystemExit(
        "Không tìm thấy font hỗ trợ tiếng Việt. Cài Segoe UI (Windows), "
        "DejaVu Sans (Linux) hoặc Arial (macOS) rồi chạy lại."
    )
for _key in ("semibold", "bold", "mono", "mono_bold"):
    FONT_PATHS.setdefault(_key, FONT_PATHS["regular"])


def _lanczos():
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)


# ---------------------------------------------------------------------------
# Tiny drawing toolkit
# ---------------------------------------------------------------------------


class Art:
    """A supersampled RGB canvas with logical-pixel drawing helpers."""

    def __init__(self, width: int, height: int, bg: str = BG) -> None:
        self.w = width
        self.h = height
        self.img = Image.new("RGB", (width * SS, height * SS), bg)
        self.d = ImageDraw.Draw(self.img)
        self._fonts: dict[tuple[int, str, bool], ImageFont.FreeTypeFont] = {}

    # -- primitives -------------------------------------------------------
    def px(self, value: float) -> int:
        return int(round(value * SS))

    def font(self, size: float, weight: str = "regular", mono: bool = False):
        key = (max(6, int(round(size))), weight, mono)
        if key in self._fonts:
            return self._fonts[key]
        if mono:
            path = FONT_PATHS["mono_bold" if weight in ("semibold", "bold") else "mono"]
        else:
            path = FONT_PATHS["bold" if weight == "bold" else "semibold" if weight == "semibold" else "regular"]
        assert path is not None
        font = ImageFont.truetype(str(path), max(6, int(round(size * SS))))
        self._fonts[key] = font
        return font

    def tw(self, text: str, size: float, weight: str = "regular", mono: bool = False) -> float:
        return float(self.d.textlength(str(text), font=self.font(size, weight, mono))) / SS

    def text(
        self,
        xy: tuple[float, float],
        text: str,
        size: float = 14,
        color: str = INK,
        weight: str = "regular",
        mono: bool = False,
        anchor: str = "la",
        leading: float = 1.34,
    ) -> float:
        """Draw text; ``\\n`` creates multiple lines. Returns the next y."""
        font = self.font(size, weight, mono)
        x, y = xy
        lines = str(text).split("\n")
        for index, line in enumerate(lines):
            self.d.text(
                (self.px(x), self.px(y + index * size * leading)),
                line,
                font=font,
                fill=color,
                anchor=anchor,
            )
        return y + len(lines) * size * leading

    def wrap(self, text: str, max_width: float, size: float, weight: str = "regular", mono: bool = False) -> list[str]:
        words = str(text).split()
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            if self.tw(candidate, size, weight, mono) <= max_width or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    def para(
        self,
        xy: tuple[float, float],
        text: str,
        max_width: float,
        size: float = 12,
        color: str = MUTED,
        weight: str = "regular",
        leading: float = 1.45,
    ) -> float:
        x, y = xy
        lines = self.wrap(text, max_width, size, weight)
        for index, line in enumerate(lines):
            self.text((x, y + index * size * leading), line, size, color, weight)
        return y + len(lines) * size * leading

    def rrect(
        self,
        box: tuple[float, float, float, float],
        radius: float = 12,
        fill: str | None = None,
        outline: str | None = None,
        width: float = 1,
    ) -> None:
        self.d.rounded_rectangle(
            [self.px(v) for v in box],
            radius=self.px(radius),
            fill=fill,
            outline=outline,
            width=max(1, self.px(width)),
        )

    def rect(
        self,
        box: tuple[float, float, float, float],
        fill: str | None = None,
        outline: str | None = None,
        width: float = 1,
    ) -> None:
        self.d.rectangle(
            [self.px(v) for v in box],
            fill=fill,
            outline=outline,
            width=max(1, self.px(width)),
        )

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        fill: str | None = None,
        outline: str | None = None,
        width: float = 1,
    ) -> None:
        self.d.ellipse(
            [self.px(cx - r), self.px(cy - r), self.px(cx + r), self.px(cy + r)],
            fill=fill,
            outline=outline,
            width=max(1, self.px(width)),
        )

    def line(
        self,
        points: list[tuple[float, float]],
        fill: str,
        width: float = 1,
    ) -> None:
        self.d.line(
            [(self.px(x), self.px(y)) for x, y in points],
            fill=fill,
            width=max(1, self.px(width)),
            joint="curve",
        )

    def dashed(
        self,
        points: list[tuple[float, float]],
        fill: str,
        width: float = 1,
        dash: float = 7,
        gap: float = 5,
    ) -> None:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            if length <= 0:
                continue
            ux, uy = (x2 - x1) / length, (y2 - y1) / length
            pos = 0.0
            while pos < length:
                end = min(pos + dash, length)
                self.line([(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)], fill, width)
                pos += dash + gap

    def polygon(self, points: list[tuple[float, float]], fill: str) -> None:
        self.d.polygon([(self.px(x), self.px(y)) for x, y in points], fill=fill)

    def arc(
        self,
        cx: float,
        cy: float,
        r: float,
        start: float,
        end: float,
        color: str,
        width: float = 2,
    ) -> None:
        self.d.arc(
            [self.px(cx - r), self.px(cy - r), self.px(cx + r), self.px(cy + r)],
            start,
            end,
            fill=color,
            width=max(1, self.px(width)),
        )

    def arrow(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: str = DIM,
        width: float = 2,
        head: float = 8,
    ) -> None:
        x1, y1 = start
        x2, y2 = end
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if length < 1:
            return
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        base_x, base_y = x2 - ux * head, y2 - uy * head
        self.line([(x1, y1), (base_x, base_y)], color, width)
        px, py = -uy, ux
        self.polygon(
            [
                (x2, y2),
                (base_x + px * head * 0.55, base_y + py * head * 0.55),
                (base_x - px * head * 0.55, base_y - py * head * 0.55),
            ],
            color,
        )

    def pill(
        self,
        xy: tuple[float, float],
        label: str,
        size: float = 10,
        fg: str = MUTED,
        bg: str = SOFT,
        border: str | None = None,
        pad_x: float = 9,
        height: float = 22,
        mono: bool = False,
        weight: str = "semibold",
    ) -> float:
        x, y = xy
        width = self.tw(label, size, weight, mono) + pad_x * 2
        self.rrect((x, y, x + width, y + height), height / 2, bg, border, 1)
        self.text((x + pad_x, y + height / 2 - 0.5), label, size, fg, weight, mono, anchor="lm")
        return width

    def keycap(
        self,
        xy: tuple[float, float],
        label: str,
        size: float = 12,
        width: float | None = None,
        height: float = 30,
        fill: str = CARD,
        fg: str = INK,
        border: str = "#C9D2E0",
    ) -> float:
        x, y = xy
        width = width or max(26, self.tw(label, size, "semibold", True) + 16)
        self.rrect((x, y + 2, x + width, y + height + 2), 6, "#D6DCE6")
        self.rrect((x, y, x + width, y + height), 6, fill, border, 1)
        self.text((x + width / 2, y + height / 2 - 1), label, size, fg, "semibold", True, anchor="mm")
        return width

    def check(self, cx: float, cy: float, r: float = 8, color: str = GREEN) -> None:
        self.circle(cx, cy, r, GREEN_SOFT if color == GREEN else RED_SOFT)
        self.line(
            [(cx - r * 0.45, cy + r * 0.02), (cx - r * 0.08, cy + r * 0.38), (cx + r * 0.5, cy - r * 0.34)],
            color,
            max(1.8, r * 0.28),
        )

    def chevron(self, cx: float, cy: float, size: float = 4, color: str = MUTED) -> None:
        self.line([(cx - size, cy - size * 0.45), (cx, cy + size * 0.55), (cx + size, cy - size * 0.45)], color, 1.6)

    def image_icon(self, x: float, y: float, w: float = 12, h: float = 10, color: str = CYAN) -> None:
        self.rrect((x, y, x + w, y + h), 2, None, color, 1.2)
        self.circle(x + w * 0.32, y + h * 0.36, 1.3, color)
        self.line([(x + 2, y + h - 2), (x + w * 0.45, y + h * 0.55), (x + w * 0.68, y + h * 0.72), (x + w - 2, y + h * 0.4)], color, 1.2)

    def cross(self, cx: float, cy: float, r: float = 8, color: str = RED) -> None:
        self.circle(cx, cy, r, RED_SOFT)
        self.line([(cx - r * 0.38, cy - r * 0.38), (cx + r * 0.38, cy + r * 0.38)], color, 2)
        self.line([(cx - r * 0.38, cy + r * 0.38), (cx + r * 0.38, cy - r * 0.38)], color, 2)

    def warn(self, cx: float, cy: float, r: float = 9, color: str = AMBER) -> None:
        self.circle(cx, cy, r, AMBER_SOFT)
        self.text((cx, cy - 0.5), "!", r * 1.4, color, "bold", anchor="mm")

    def search_icon(self, cx: float, cy: float, r: float = 5, color: str = DIM) -> None:
        self.circle(cx, cy, r, outline=color, width=1.5)
        self.line([(cx + r * 0.7, cy + r * 0.7), (cx + r * 1.5, cy + r * 1.5)], color, 1.5)

    def folder_icon(self, x: float, y: float, w: float = 14, h: float = 11, color: str = DIM) -> None:
        self.rrect((x, y + 2, x + w * 0.45, y + 5), 1.5, color)
        self.rrect((x, y + 4, x + w, y + h), 2, color)

    def play_icon(self, cx: float, cy: float, r: float = 5, color: str = CARD) -> None:
        self.polygon([(cx - r * 0.5, cy - r), (cx - r * 0.5, cy + r), (cx + r, cy)], color)

    def gear_icon(self, cx: float, cy: float, r: float = 6, color: str = MUTED) -> None:
        self.circle(cx, cy, r, outline=color, width=1.6)
        self.circle(cx, cy, r * 0.35, fill=color)
        for index in range(8):
            import math

            angle = index * math.pi / 4
            self.line(
                [
                    (cx + math.cos(angle) * r, cy + math.sin(angle) * r),
                    (cx + math.cos(angle) * (r + 2.2), cy + math.sin(angle) * (r + 2.2)),
                ],
                color,
                1.6,
            )

    def sun_icon(self, cx: float, cy: float, r: float = 4.5, color: str = MUTED) -> None:
        self.circle(cx, cy, r * 0.55, outline=color, width=1.4)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7)):
            self.line([(cx + dx * r, cy + dy * r), (cx + dx * (r + 2), cy + dy * (r + 2))], color, 1.3)

    # -- composed ---------------------------------------------------------
    def card(
        self,
        box: tuple[float, float, float, float],
        radius: float = 14,
        fill: str = CARD,
        outline: str = BORDER,
        shadow: bool = True,
    ) -> None:
        if shadow:
            self.rrect((box[0] + 2, box[1] + 4, box[2] + 2, box[3] + 4), radius, "#E8ECF3")
        self.rrect(box, radius, fill, outline, 1)

    def section_label(self, xy: tuple[float, float], label: str, color: str = DIM) -> None:
        self.text(xy, label.upper(), 9, color, "bold")

    def header(self, title: str, subtitle: str, kicker: str, tag: str = "v0.1.0-beta") -> None:
        self.text((48, 30), kicker.upper(), 10.5, PINK, "bold")
        self.text((48, 50), title, 33, INK, "bold")
        self.text((48, 96), subtitle, 15, MUTED)
        tag_w = self.tw(tag, 11, "semibold", True) + 24
        self.rrect((self.w - 48 - tag_w, 46, self.w - 48, 74), 14, PINK_SOFT, "#F6C9DE", 1)
        self.text((self.w - 48 - tag_w / 2, 60), tag, 11, PINK, "semibold", True, anchor="mm")
        self.line([(48, 128), (self.w - 48, 128)], BORDER, 1)

    def footer(self, left: str, right: str) -> None:
        self.line([(48, self.h - 34), (self.w - 48, self.h - 34)], BORDER_SOFT, 1)
        self.text((48, self.h - 24), left, 9, DIM)
        self.text((self.w - 48, self.h - 24), right, 9, DIM, anchor="ra")

    def finish(self) -> Image.Image:
        return self.img.resize((self.w, self.h), _lanczos())


# ---------------------------------------------------------------------------
# Shared mock widgets
# ---------------------------------------------------------------------------


def app_button(
    art: Art,
    x: float,
    y: float,
    label: str,
    width: float | None = None,
    height: float = 26,
    fill: str = CARD,
    fg: str = INK,
    border: str = BORDER,
    size: float = 10,
    weight: str = "semibold",
) -> float:
    width = width or max(40, art.tw(label, size, weight) + 18)
    art.rrect((x, y, x + width, y + height), 6, fill, border, 1)
    art.text((x + width / 2, y + height / 2 - 0.5), label, size, fg, weight, anchor="mm")
    return width


def toggle_chip(art: Art, x: float, y: float, label: str, active: bool = True, size: float = 9.5) -> float:
    width = art.tw(label, size, "semibold") + 24
    art.rrect(
        (x, y, x + width, y + 24),
        5,
        PINK_SOFT if active else CARD,
        "#F3BFD6" if active else BORDER,
        1,
    )
    art.rrect((x + 7, y + 7.5, x + 16, y + 16.5), 2.5, PINK if active else CARD, None if active else BORDER, 1)
    if active:
        art.line([(x + 9, y + 12), (x + 11.5, y + 14), (x + 14.5, y + 9.5)], CARD, 1.6)
    art.text((x + 20, y + 12), label, size, INK if active else MUTED, "semibold", anchor="lm")
    return width


def draw_playfield(
    art: Art,
    box: tuple[float, float, float, float],
    *,
    with_ghost: bool = True,
    with_selection: bool = True,
    compact: bool = False,
) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    art.rrect(box, 8, "#0C1118", "#263145", 1)

    def P(px: float, py: float) -> tuple[float, float]:
        return (x0 + px / 512 * w, y0 + py / 384 * h)

    # grid
    for gx in range(0, 513, 64):
        a = P(gx, 0)
        b = P(gx, 384)
        art.line([a, b], "#1B2432", 0.8)
    for gy in range(0, 385, 64):
        a = P(0, gy)
        b = P(512, gy)
        art.line([a, b], "#1B2432", 0.8)
    c1, c2 = P(256, 0), P(256, 384)
    art.line([c1, c2], "#2A3548", 1)
    c3, c4 = P(0, 192), P(512, 192)
    art.line([c3, c4], "#2A3548", 1)

    # slider curve
    slider = [P(206, 132), P(250, 96), P(300, 110), P(342, 160), P(366, 226)]
    art.line(slider, "#5BB8E8", 7)
    art.line(slider, "#BDE9FA", 2)
    # slider end
    ex, ey = slider[-1]
    art.circle(ex, ey, 11, "#0C1118", "#5BB8E8", 3)
    art.circle(ex, ey, 3.5, "#5BB8E8")

    points = [
        (P(96, 286), 1, 0),
        (P(150, 220), 2, 1),
        (P(206, 132), 3, 2),
        (P(342, 160), 4, 3),
        (P(366, 226), 5, 0),
        (P(300, 306), 6, 1),
    ]
    if with_ghost:
        for (gx, gy), number, color_index in points[2:4]:
            art.circle(gx, gy, (17 if compact else 20) + 4, outline="#5B6780", width=1.4)
    for (cx, cy), number, color_index in points:
        r = 17 if compact else 20
        color = OSU_COLORS[color_index]
        art.circle(cx + 1.5, cy + 2.5, r, "#070A0F")
        art.circle(cx, cy, r, color)
        art.circle(cx, cy, r - 4, "#151B26", color, 2.5)
        art.text((cx, cy - 0.5), str(number), 12 if compact else 14, "#F4F7FC", "bold", anchor="mm")
    # flow
    for index in range(len(points) - 1):
        a = points[index][0]
        b = points[index + 1][0]
        art.dashed([a, b], "#72809A", 1.2, 5, 5)
    # spacing label
    if not compact:
        mx = (points[1][0][0] + points[2][0][0]) / 2
        my = (points[1][0][1] + points[2][0][1]) / 2
        art.line([(mx - 18, my - 2), (mx + 18, my - 2)], "#F0B24A", 1.5)
        art.line([(mx - 18, my - 7), (mx - 18, my + 3)], "#F0B24A", 1.5)
        art.line([(mx + 18, my - 7), (mx + 18, my + 3)], "#F0B24A", 1.5)
        art.text((mx, my - 13), "42 px", 8.5, "#F0B24A", "semibold", True, anchor="mb")
    if with_selection:
        sx, sy = points[5][0]
        art.rrect((sx - 32, sy - 30, sx + 32, sy + 30), 5, None, "#F0B24A", 1.4)
        art.text((sx, sy + 38), "selected", 8, "#F0B24A", "semibold", True, anchor="ma")
    # HUD
    art.text((x0 + 12, y0 + 10), "512 × 384 · CS 4", 8.5, "#8290A8", "semibold", True)
    art.text((x1 - 12, y0 + 10), "DPR ≤ 2 · 60 FPS", 8.5, "#8290A8", "semibold", True, anchor="ra")


def draw_toast(
    art: Art,
    box: tuple[float, float, float, float],
    title: str,
    value: str,
    button: str,
) -> None:
    x0, y0, x1, y1 = box
    art.rrect((x0 + 2, y0 + 4, x1 + 2, y1 + 4), 10, "#DDE4EE")
    art.rrect(box, 10, CARD, "#D3DBE7", 1)
    art.rrect((x0, y0, x0 + 5, y1), 2.5, PINK)
    art.text((x0 + 18, y0 + 12), title, 9.5, MUTED, "semibold")
    art.text((x0 + 18, y0 + 29), value, 16, INK, "bold", True)
    bx = x1 - 18 - art.tw(button, 9.5, "semibold") - 18
    app_button(art, bx, y1 - 40, button, height=26, fill=PINK, fg=CARD, border=PINK, size=9.5)


def draw_osu_editor(
    art: Art,
    box: tuple[float, float, float, float],
    *,
    timestamp: str | None = "00:42:050",
    reload_overlay: bool = False,
    warning: bool = False,
    new_pattern: bool = False,
) -> None:
    x0, y0, x1, y1 = box
    art.rrect(box, 8, "#121826", "#2A3446", 1)
    art.rrect((x0, y0, x1, y0 + 22), 8, "#20293A")
    art.rect((x0, y0 + 12, x1, y0 + 22), fill="#20293A")
    for index, color in enumerate(("#FF5F57", "#FEBC2E", "#28C840")):
        art.circle(x0 + 12 + index * 12, y0 + 11, 3, color)
    art.text((x0 + 52, y0 + 11), "osu! — beatmap editor", 8, "#AEB9CC", "semibold", anchor="lm")

    field = (x0 + 14, y0 + 32, x1 - 14, y1 - 40)
    fx0, fy0, fx1, fy1 = field
    art.rrect(field, 4, "#0A0E16")
    w, h = fx1 - fx0, fy1 - fy0

    def P(px: float, py: float) -> tuple[float, float]:
        return (fx0 + px / 512 * w, fy0 + py / 384 * h)

    for gx in range(0, 513, 128):
        art.line([P(gx, 0), P(gx, 384)], "#161D2A", 0.8)
    for gy in range(0, 385, 96):
        art.line([P(0, gy), P(512, gy)], "#161D2A", 0.8)

    if new_pattern:
        pts = [(P(110, 290), 0), (P(170, 210), 1), (P(250, 150), 2), (P(340, 190), 3), (P(400, 270), 0)]
    else:
        pts = [(P(120, 250), 0), (P(190, 190), 1), (P(270, 240), 2), (P(340, 180), 3)]
    if len(pts) > 2:
        art.line([p[0] for p in pts[:3]], "#3E7FA8", 4)
    for (cx, cy), color_index in pts:
        color = OSU_COLORS[color_index]
        art.circle(cx, cy, 13, color)
        art.circle(cx, cy, 9, "#11161F", color, 2)

    # timeline
    art.rect((x0, y1 - 36, x1, y1 - 8), fill="#0C1119")
    art.line([(x0 + 10, y1 - 22), (x1 - 10, y1 - 22)], "#2D3950", 2)
    art.line([(x0 + 10 + (x1 - x0 - 20) * 0.36, y1 - 28), (x0 + 10 + (x1 - x0 - 20) * 0.36, y1 - 16)], "#F06AA9", 2)

    if timestamp:
        label_w = art.tw(timestamp, 9, "semibold", True) + 16
        art.rrect((x0 + 10, y1 - 34, x0 + 10 + label_w, y1 - 12), 4, "#F06AA9")
        art.text((x0 + 18, y1 - 23), timestamp, 9, CARD, "semibold", True, anchor="lm")
        art.text((x0 + 16 + label_w, y1 - 23), "← copy", 7.5, "#9AA6BA", "semibold", anchor="lm")

    if reload_overlay:
        pw, ph = 214, 62
        cx = (x0 + x1) / 2
        px = cx - pw / 2
        py = (y0 + y1) / 2 - ph / 2 + 14
        art.rrect((px + 2, py + 4, px + pw + 2, py + ph + 4), 7, "#05080D")
        art.rrect((px, py, px + pw, py + ph), 7, "#1B2230", "#3E4C66", 1)
        # circular "reload" arrow
        icx, icy, ir = px + 27, py + ph / 2, 10
        art.arc(icx, icy, ir, 35, 320, "#8FD3F5", 2.2)
        art.polygon(
            [(icx + ir * 0.95, icy - ir * 0.62), (icx + ir * 1.25, icy - ir * 0.05), (icx + ir * 0.55, icy - ir * 0.12)],
            "#8FD3F5",
        )
        art.text((px + 50, py + 13), "Mở lại map", 10.5, "#F2F6FC", "bold")
        art.text((px + 50, py + 34), "hoặc nhấn Ctrl+Shift+L", 8.4, "#A9B6CC", "semibold")
    if warning:
        text = "ĐỪNG nhấn Ctrl+S trước khi tải lại"
        tw = art.tw(text, 8.5, "bold") + 20
        bx = (x0 + x1) / 2 - tw / 2
        art.rrect((bx, y0 + 32, bx + tw, y0 + 58), 5, "#3A1B24", "#B94A62", 1)
        art.text((x0 + (x1 - x0) / 2, y0 + 45), text, 8.5, "#FFB7C6", "bold", anchor="mm")


def draw_bullet(art: Art, x: float, y: float, kind: str, text: str) -> None:
    """Draw a checklist bullet: ok = green tick, bad = amber warning, no = red cross."""
    if kind == "ok":
        art.check(x, y, 6.5, GREEN)
    elif kind == "bad":
        art.warn(x, y, 6.5, AMBER)
    else:
        art.cross(x, y, 6.5, RED)
    art.text((x + 15, y - 5.5), text, 8.6, MUTED)


# ---------------------------------------------------------------------------
# Diagram 1 — application layout
# ---------------------------------------------------------------------------


def render_app_layout() -> Image.Image:
    art = Art(1680, 1040)
    art.header(
        "Bố cục tổng quan ứng dụng",
        "Bốn vùng cố định: TopBar · Sidebar · PatternCanvas · InspectorPanel (5 tab)",
        "osu! Pattern Manager · Documentation",
    )

    # window shell
    art.rrect((40, 150, 1640, 1002), 16, CARD, BORDER, 1)
    art.rrect((40, 150, 1640, 192), 16, DARK)
    art.rect((40, 172, 1640, 192), fill=DARK)
    for index, color in enumerate(("#FF5F57", "#FEBC2E", "#28C840")):
        art.circle(60 + index * 16, 171, 4, color)
    art.text((112, 171), "osu! Pattern Manager — Desktop Edition", 11, "#C8D3E6", "semibold", anchor="lm")
    art.text((1624, 171), "1440 × 860 · WebView2", 9, "#7F8BA3", anchor="rm")

    # top bar
    art.rect((40, 192, 1640, 252), fill=CARD)
    art.line([(40, 252), (1640, 252)], BORDER, 1)
    art.circle(64, 222, 15, PINK_FILL)
    art.text((64, 221), "osu", 9.5, CARD, "bold", anchor="mm")
    art.text((86, 207), "Pattern Manager", 13.5, INK, "bold")
    art.text((86, 226), "Desktop Edition", 8.5, DIM)

    x = 246
    specs = [
        ("+ Mới", 52, PINK_FILL, CARD, PINK_FILL),
        ("Lưu", 44, CARD, INK, BORDER),
        ("Nhân bản", 66, CARD, INK, BORDER),
        ("Xóa", 44, RED_SOFT, RED, "#F2C6CE"),
        ("14 Presets", 74, CARD, INK, BORDER),
        ("Nhập", 44, CARD, INK, BORDER),
        ("Xuất", 44, CARD, INK, BORDER),
    ]
    for label, width, fill, fg, border in specs:
        app_button(art, x, 208, label, width, 28, fill, fg, border, 9.5)
        x += width + 6

    # right controls
    rx = 1228
    art.rrect((rx, 207, rx + 150, 237), 6, CARD, BORDER, 1)
    art.text((rx + 10, 222), "Hiệu năng: Tự động", 9.5, INK, "semibold", anchor="lm")
    art.chevron(rx + 134, 221, 4, MUTED)
    art.pill((rx + 156, 209), "LITE", 8.5, AMBER, AMBER_SOFT, "#EED6AE", 8, 26)
    app_button(art, rx + 204, 208, "VI", 30, 28, CARD, INK, BORDER, 9.5)
    art.sun_icon(rx + 250, 222)
    art.text((rx + 260, 222), "Sáng", 9.5, INK, "semibold", anchor="lm")
    art.gear_icon(rx + 308, 222)
    art.text((rx + 320, 222), "Cài đặt", 9.5, INK, "semibold", anchor="lm")

    # Region legend (top-right, under the badge — keeps the mock UI uncluttered)
    legend = [
        ("TopBar", PINK, PINK_SOFT, "#F4C5DB"),
        ("Sidebar", CYAN, CYAN_SOFT, "#C4E3F3"),
        ("PatternCanvas", GREEN, GREEN_SOFT, "#C6E9D8"),
        ("InspectorPanel", PURPLE, PURPLE_SOFT, "#D8CDF8"),
    ]
    legend_w = [art.tw(label, 8.5, "semibold", True) + 18 for label, *_ in legend]
    lx = 1632 - sum(legend_w) - 6 * (len(legend) - 1)
    for (label, fg, soft, border), width in zip(legend, legend_w):
        art.rrect((lx, 96, lx + width, 118), 11, soft, border, 1)
        art.circle(lx + 9, 107, 3, fg)
        art.text((lx + 16, 106.5), label, 8.5, fg, "semibold", True, anchor="lm")
        lx += width + 6

    # ----------------------------- sidebar -----------------------------
    art.rect((40, 276, 392, 1002), fill=CARD)
    art.line([(392, 252), (392, 1002)], BORDER, 1)
    art.text((54, 286), "THƯ VIỆN PATTERN", 9, MUTED, "bold")
    art.text((378, 286), "50 / 120", 8.5, DIM, "semibold", True, anchor="ra")

    art.rrect((54, 304, 378, 336), 7, SOFT, BORDER, 1)
    art.search_icon(68, 320)
    art.text((80, 320), "Tìm tiêu đề, tag, mô tả, BPM...", 9.5, DIM, anchor="lm")

    art.text((54, 350), "BỘ SƯU TẬP / THƯ MỤC", 8.5, MUTED, "bold")
    app_button(art, 292, 344, "+", 20, 19, CARD, INK, BORDER, 10)
    app_button(art, 316, 344, "Đổi tên", 42, 19, CARD, MUTED, BORDER, 8)
    app_button(art, 362, 344, "Xóa", 28, 19, CARD, MUTED, BORDER, 8)

    art.rrect((54, 368, 378, 422), 7, "#F7F8FB", BORDER, 1)
    chips = [
        (60, 373, "Tất cả", 50, True),
        (114, 373, "Chưa phân loại", 86, False),
        (204, 373, "Formations", 72, False),
        (60, 397, "Jumps", 48, False),
        (112, 397, "Streams & Rhythm", 104, False),
        (220, 397, "Sliders", 52, False),
        (276, 397, "Reference", 64, False),
    ]
    for cx, cy, label, width, active in chips:
        art.rrect(
            (cx, cy, cx + width, cy + 19),
            4,
            PINK_SOFT if active else CARD,
            "#F3BFD6" if active else BORDER,
            1,
        )
        art.text((cx + width / 2, cy + 9.5), label, 8, INK if active else MUTED, "semibold", anchor="mm")

    art.text((54, 436), "BỘ LỌC", 8.5, MUTED, "bold")
    art.text((378, 436), "Xóa lọc", 8, PINK, "semibold", anchor="ra")
    art.rrect((54, 450, 378, 556), 7, "#F7F8FB", BORDER, 1)
    art.text((64, 458), "Tag", 7.5, DIM)
    art.rrect((64, 470, 200, 494), 5, CARD, BORDER, 1)
    art.text((72, 482), "Tất cả", 8.5, INK, anchor="lm")
    art.text((214, 458), "Loại", 7.5, DIM)
    art.rrect((214, 470, 368, 494), 5, CARD, BORDER, 1)
    art.text((222, 482), "Stream", 8.5, INK, anchor="lm")
    art.text((64, 502), "BPM từ", 7.5, DIM)
    art.rrect((64, 514, 200, 538), 5, CARD, BORDER, 1)
    art.text((72, 526), "150", 8.5, INK, "semibold", True, anchor="lm")
    art.text((214, 502), "đến", 7.5, DIM)
    art.rrect((214, 514, 368, 538), 5, CARD, BORDER, 1)
    art.text((222, 526), "220", 8.5, INK, "semibold", True, anchor="lm")
    art.rrect((64, 544, 73, 553), 2.5, CARD, BORDER, 1)
    art.text((78, 548), "Chỉ có screenshot", 8, MUTED, anchor="lm")

    # pattern cards
    cards = [
        (566, "Stream 180 — 1/4 burst", "180 BPM · Streams & Rhythm", ["stream", "1/4", "aim"], 0, True),
        (660, "Jump square 220", "220 BPM · Jumps", ["jump", "square"], 1, False),
        (754, "Slider wave 140", "140 BPM · Sliders", ["slider", "flow"], 2, False),
        (848, "Tech alt 200", "200 BPM · Formations", ["tech", "alt"], 3, False),
    ]
    for y, title, meta, tags, color_index, has_shot in cards:
        art.rrect((54, y, 378, y + 90), 7, CARD, BORDER, 1)
        art.circle(68, y + 16, 4, OSU_COLORS[color_index])
        art.text((78, y + 8), title, 9.5, INK, "semibold")
        art.text((78, y + 25), meta, 8, DIM)
        if has_shot:
            art.image_icon(358, y + 10, 12, 10, CYAN)
        tx = 78
        for tag in tags:
            width = art.tw(tag, 7.5, "semibold") + 12
            art.rrect((tx, y + 43, tx + width, y + 59), 3.5, SOFT, BORDER_SOFT, 1)
            art.text((tx + width / 2, y + 51), tag, 7.5, MUTED, "semibold", anchor="mm")
            tx += width + 4
        art.rrect((78, y + 65, 170, y + 83), 4, CARD, BORDER, 1)
        art.text((84, y + 74), "—", 7.5, MUTED, anchor="lm")
        art.text((364, y + 74), "Chuyển vào thư mục", 6.8, DIM, anchor="rm")

    app_button(art, 54, 946, "Xem thêm (+50)", 324, 30, CARD, INK, BORDER, 9.5)

    # ----------------------------- canvas ------------------------------
    art.rect((392, 276, 1272, 1002), fill="#F8FAFD")
    art.line([(1272, 252), (1272, 1002)], BORDER, 1)

    # toolbar
    art.rect((392, 276, 1272, 338), fill=CARD)
    art.line([(392, 338), (1272, 338)], BORDER, 1)
    tx = 404
    for label, active in (("Lưới", True), ("Flow", True), ("Số thứ tự", True), ("Khoảng cách", False), ("Ghost", False)):
        width = toggle_chip(art, tx, 284, label, active, 8.2)
        tx += width + 5
    art.line([(738, 284), (738, 306)], BORDER, 1)
    art.text((748, 296), "Snap", 8.5, MUTED, anchor="lm")
    art.rrect((780, 284, 844, 308), 4, CARD, BORDER, 1)
    art.text((788, 296), "1/16", 8.5, INK, "semibold", True, anchor="lm")

    bx = 404
    for label, width in (("Hoàn tác", 58), ("Làm lại", 54), ("Nhân bản obj", 76), ("Xóa obj", 52), ("Đặt lại góc nhìn", 94)):
        app_button(art, bx, 310, label, width, 22, CARD, MUTED, BORDER, 8)
        bx += width + 4
    art.line([(756, 312), (756, 330)], BORDER, 1)
    art.text((766, 321), "Skin", 8, MUTED, "semibold", anchor="lm")
    art.rrect((796, 310, 962, 332), 4, CARD, BORDER, 1)
    art.text((804, 321), "Mặc định của app", 8, INK, anchor="lm")
    art.chevron(952, 321, 3.5, MUTED)
    art.text((1258, 321), "Zoom: 100%", 8, DIM, "semibold", True, anchor="ra")

    draw_playfield(art, (512, 382, 1152, 862), with_ghost=True, with_selection=True)

    # playback bar
    art.rect((392, 934, 1272, 1002), fill=CARD)
    art.line([(392, 934), (1272, 934)], BORDER, 1)
    art.rrect((404, 948, 470, 978), 5, PINK_FILL)
    art.play_icon(420, 963, 4.5)
    art.text((430, 963), "Phát", 8.5, CARD, "semibold", anchor="lm")
    app_button(art, 476, 948, "Dừng", 52, 30, CARD, MUTED, BORDER, 8.5)
    app_button(art, 534, 948, "Lặp", 44, 30, CARD, MUTED, BORDER, 8.5)
    art.text((590, 963), "Tốc độ", 8, MUTED, anchor="lm")
    art.rrect((628, 948, 686, 978), 4, CARD, BORDER, 1)
    art.text((636, 963), "1×", 8, INK, "semibold", True, anchor="lm")
    art.chevron(676, 963, 3, MUTED)
    # small speaker icon + volume label
    art.polygon([(704, 960), (708, 960), (712, 956), (712, 970), (708, 966), (704, 966)], MUTED)
    art.line([(715, 959), (717, 963), (715, 967)], MUTED, 1.2)
    art.line([(718, 957), (721, 963), (718, 969)], MUTED, 1.2)
    art.text((726, 963), "Âm", 8.5, MUTED, anchor="lm")
    art.rrect((752, 959, 812, 967), 4, "#E3E8F1")
    art.circle(796, 963, 5, PINK)
    art.rrect((826, 960, 1164, 966), 3, "#E3E8F1")
    art.circle(1030, 963, 5, PINK)
    art.text((1258, 963), "0 / 4 200 ms", 8, DIM, "semibold", True, anchor="ra")

    # ----------------------------- inspector ---------------------------
    art.rect((1272, 276, 1640, 1002), fill=CARD)
    art.text((1286, 286), "INSPECTOR PANEL", 9, MUTED, "bold")
    art.pill((1550, 282), "5 TABS", 8, PURPLE, PURPLE_SOFT, "#D8CDF8", 7, 20, True)

    tabs = [("Chi tiết", 58), ("Biến đổi", 62), ("Nhập / Tiêm", 80), ("Xuất / Tiêm", 80), ("Raw", 40)]
    tab_x = 1286
    for index, (label, width) in enumerate(tabs):
        active = index == 0
        art.rrect(
            (tab_x, 306, tab_x + width, 330),
            4,
            PINK_SOFT if active else SOFT,
            "#F3BFD6" if active else BORDER_SOFT,
            1,
        )
        art.text((tab_x + width / 2, 318), label, 7.8, PINK if active else MUTED, "semibold", anchor="mm")
        tab_x += width + 4

    cards = [
        (
            "1",
            "Chi tiết",
            "Tiêu đề, thư mục, BPM, CS, tags, ghi chú, thống kê phân tích, ảnh screenshot.",
            ["Thống kê", "Screenshot", "Lưu (Ctrl+S)"],
            PINK,
            PINK_SOFT,
        ),
        (
            "2",
            "Biến đổi",
            "Xoay, scale, dịch X/Y, mirror, BPM/offset, resnap, combo & hitsound.",
            ["Xem trước", "Áp dụng (Undo)"],
            CYAN,
            CYAN_SOFT,
        ),
        (
            "3",
            "Nhập / Tiêm .osu",
            "Chọn .osu, trích xuất theo ms, quét Songs, bắt Clipboard, kiểm tra overlap.",
            ["3 chế độ inject", "Clipboard", "Overlap"],
            GREEN,
            GREEN_SOFT,
        ),
        (
            "4",
            "Xuất / Tiêm .osu",
            "Timestamp osu! Editor → [start..end], xem trước, .osu.bak và Hoàn tác.",
            ["Toast", "Preview", "Hoàn tác"],
            AMBER,
            AMBER_SOFT,
        ),
        (
            "5",
            "Raw HitObjects",
            "Sửa trực tiếp x,y,time,type,hitSound; kiểm tra cú pháp; đồng bộ 2 chiều.",
            ["Đồng bộ → Canvas", "Kiểm tra lỗi"],
            PURPLE,
            PURPLE_SOFT,
        ),
    ]
    cy = 342
    for number, title, desc, chips, color, soft in cards:
        art.rrect((1286, cy, 1626, cy + 116), 8, CARD, BORDER, 1)
        art.circle(1304, cy + 22, 12, soft)
        art.text((1304, cy + 21), number, 10, color, "bold", anchor="mm")
        art.text((1324, cy + 12), title, 10.5, INK, "bold")
        art.para((1324, cy + 32), desc, 288, 8.2, MUTED, leading=1.45)
        cx = 1300
        for chip in chips:
            width = art.pill((cx, cy + 84), chip, 7.2, color, soft, None, 6, 18, False, "semibold")
            cx += width + 4
        cy += 124

    art.text((1286, 970), "Tab Chi tiết mở mặc định · Ctrl+S lưu cả metadata + canvas", 7.5, DIM)

    art.footer(
        "Tự render bằng Pillow · docs/assets/app_layout_overview.png",
        "Nguồn: frontend/src/App.tsx · components/{TopBar,Sidebar,PatternCanvas,InspectorPanel}.tsx",
    )
    return art.finish()


# ---------------------------------------------------------------------------
# Diagram 2 — export / inject at timestamp
# ---------------------------------------------------------------------------


def render_export_workflow() -> Image.Image:
    art = Art(1720, 900)
    art.header(
        "Xuất / Tiêm .osu theo Timestamp",
        "4 bước: copy timestamp trong osu! Editor → áp dụng trong app → xem trước → tải lại map",
        "Workflow · Export / Inject",
    )

    card_y = 160
    card_h = 560
    xs = [48, 468, 888, 1308]
    titles = [
        ("1", "Copy timestamp", "osu! Editor · góc dưới trái"),
        ("2", "App tự bắt", "Toast · Win32 API"),
        ("3", "Xem trước & ghi", "Khoảng [start..end]"),
        ("4", "Tải lại map", "osu! Editor · Ctrl+Shift+L"),
    ]
    for (number, title, sub), x in zip(titles, xs):
        art.card((x, card_y, x + 364, card_y + card_h), 14)
        art.circle(x + 26, card_y + 26, 15, PINK_FILL)
        art.text((x + 26, card_y + 25), number, 11, CARD, "bold", anchor="mm")
        art.text((x + 52, card_y + 14), title, 13, INK, "bold")
        art.text((x + 52, card_y + 35), sub, 8.5, DIM)

    # arrows between cards
    for index in range(3):
        ax = xs[index] + 364 + 10
        art.arrow((ax, 440), (ax + 36, 440), "#B7C1D2", 2, 7)

    # --- card 1
    x = xs[0]
    draw_osu_editor(art, (x + 16, card_y + 62, x + 348, card_y + 300), timestamp="00:42:050")
    art.text((x + 16, card_y + 316), "Copy đúng chuỗi thời gian", 10.5, INK, "bold")
    art.para(
        (x + 16, card_y + 334),
        "Đưa playhead tới vị trí muốn chèn rồi copy chuỗi thời gian hiển thị trong osu! Editor.",
        328,
        8.6,
        MUTED,
    )
    bullets = [
        "Chọn đúng thời điểm trên timeline",
        "Copy từ cửa sổ osu! Editor (không phải app)",
        "Chỉ copy chuỗi thời gian, không kèm note",
    ]
    by = card_y + 414
    for item in bullets:
        draw_bullet(art, x + 22, by + 6, "ok", item)
        by += 27

    # --- card 2
    x = xs[1]
    art.rrect((x + 16, card_y + 62, x + 348, card_y + 300), 10, "#F3F6FB", BORDER, 1)
    art.text((x + 28, card_y + 76), "osu! Pattern Manager", 8.5, DIM, "semibold")
    draw_toast(
        art,
        (x + 28, card_y + 92, x + 336, card_y + 176),
        "Phát hiện timestamp osu! Editor",
        "00:42:050",
        "Dùng timestamp này",
    )
    art.pill((x + 28, card_y + 192), "Win32 API · 0% CMD", 8, GREEN, GREEN_SOFT, "#C6E9D8", 7, 20, False)
    art.text((x + 28, card_y + 224), "Clipboard sequence number · poll 250 ms", 7.6, DIM, "semibold", True)
    art.text((x + 28, card_y + 244), "Toast chỉ hiện — chưa ghi bất cứ thứ gì.", 7.8, MUTED)
    art.text((x + 16, card_y + 316), "Bấm “Dùng timestamp này”", 10.5, INK, "bold")
    art.para(
        (x + 16, card_y + 334),
        "Không mở CMD/PowerShell, không flash cửa sổ đen. App đọc clipboard bằng ctypes Win32.",
        328,
        8.6,
        MUTED,
    )
    bullets = [
        "Tự bắt khi copy trong osu! Editor",
        "Chỉ nhận timestamp có dấu “:”",
        "Số ms thuần (42050) phải nhập tay",
    ]
    by = card_y + 414
    for item in bullets:
        draw_bullet(art, x + 22, by + 6, "ok", item)
        by += 27

    # --- card 3
    x = xs[2]
    art.rrect((x + 16, card_y + 62, x + 348, card_y + 300), 10, "#F7F8FB", BORDER, 1)
    art.text((x + 28, card_y + 74), "3. Tùy chọn & xem trước", 8, DIM, "bold")
    rows = [
        ("Bắt đầu", "00:42:050", INK),
        ("Kết thúc", "00:42:850", INK),
        ("Hit object sẽ tiêm", "12", GREEN),
        ("Bị thay thế trong khoảng", "0", GREEN),
    ]
    ry = card_y + 92
    for label, value, color in rows:
        art.text((x + 28, ry), label, 8, MUTED)
        art.text((x + 336, ry), value, 8.5, color, "bold", True, anchor="ra")
        art.line([(x + 28, ry + 17), (x + 336, ry + 17)], BORDER_SOFT, 1)
        ry += 25
    art.rrect((x + 28, card_y + 200, x + 43, card_y + 213), 2.5, CARD, BORDER, 1)
    art.line([(x + 31, card_y + 207), (x + 34, card_y + 210), (x + 40, card_y + 202)], PINK, 1.6)
    art.text((x + 48, card_y + 206.5), "Đặt New Combo ở note đầu", 7.6, MUTED, anchor="lm")
    art.rrect((x + 28, card_y + 228, x + 336, card_y + 258), 5, PINK_FILL)
    art.text((x + 182, card_y + 243), "Xuất / Tiêm vào .osu", 9.5, CARD, "bold", anchor="mm")
    art.text((x + 28, card_y + 270), "Tự tạo map.osu.bak trước khi ghi", 7.5, AMBER, "semibold")
    art.text((x + 16, card_y + 316), "Xem trước trước khi ghi", 10.5, INK, "bold")
    art.para(
        (x + 16, card_y + 334),
        "Khoảng tiêm = [timestamp, timestamp + độ dài pattern]. Note cũ trong khoảng sẽ bị thay thế.",
        328,
        8.6,
        MUTED,
    )
    bullets = [
        "Replace > 0 → hộp xác nhận",
        "Ghi atomic, giữ CRLF/LF gốc",
        "Hoàn tác được bằng .osu.bak",
    ]
    by = card_y + 414
    for item in bullets:
        draw_bullet(art, x + 22, by + 6, "ok", item)
        by += 27

    # --- card 4
    x = xs[3]
    draw_osu_editor(
        art,
        (x + 16, card_y + 62, x + 348, card_y + 300),
        timestamp=None,
        reload_overlay=True,
        warning=True,
        new_pattern=True,
    )
    art.text((x + 16, card_y + 316), "Quay lại osu! Editor", 10.5, INK, "bold")
    art.para(
        (x + 16, card_y + 334),
        "Nhấn Ctrl+Shift+L (reload map của osu!) hoặc đóng không lưu rồi mở lại để đọc pattern vừa tiêm từ đĩa.",
        328,
        8.6,
        MUTED,
    )
    bullets = [
        ("ok", "Ctrl+Shift+L hoặc đóng không lưu rồi mở lại"),
        ("bad", "Ctrl+S sẽ ghi đè file bằng map cũ trong RAM"),
        ("ok", "Lỡ nhấn: Hoàn tác → tiêm lại → reload"),
    ]
    by = card_y + 414
    for kind, item in bullets:
        if kind == "bad":
            draw_bullet(art, x + 22, by + 6, "bad", item)
        else:
            draw_bullet(art, x + 22, by + 6, "ok", item)
        by += 27

    # bottom timestamp strip
    art.card((48, 744, 1672, 846), 12, CARD, BORDER, True)
    art.text((68, 758), "Định dạng timestamp hỗ trợ", 9.5, INK, "bold")
    art.text((68, 776), "MM:SS:mmm · phân số 1–3 chữ số · số ms thuần ≥ 4 chữ số", 8, DIM)
    chips = ["00:42:050", "00:42:050 (1,2,3) - ", "0:42:05", "42050"]
    cx = 68
    for chip in chips:
        width = art.tw(chip, 9, "semibold", True) + 20
        art.rrect((cx, 798, cx + width, 826), 5, "#0F141D")
        art.text((cx + 10, 812), chip, 9, "#E7EEF9", "semibold", True, anchor="lm")
        cx += width + 8
    art.text((1648, 802), "Tự bắt clipboard: chỉ dạng có “:”", 7.8, AMBER, "semibold", anchor="ra")
    art.text((1648, 818), "Nhập tay: thêm dạng ms thuần", 7.8, DIM, anchor="ra")

    art.footer(
        "Tự render bằng Pillow · docs/assets/export_inject_workflow.png",
        "Nguồn: ExportInjectTab.tsx · clipboard_watcher.py · osu_parser.py",
    )
    return art.finish()


# ---------------------------------------------------------------------------
# Diagram 3 — Lite vs Normal + HitCircleOverlap
# ---------------------------------------------------------------------------


def _compare_row(art: Art, x: float, y: float, label: str, value: str, good: bool, color: str) -> None:
    if good:
        art.check(x, y + 8, 7, color)
    else:
        art.cross(x, y + 8, 7, color)
    art.text((x + 18, y), label, 9, INK, "semibold")
    art.text((x + 150, y), value, 9, MUTED)


def render_lite_vs_normal() -> Image.Image:
    art = Art(1680, 1080)
    art.header(
        "Normal vs Lite & Custom Skin",
        "Cùng một skin, cùng một pattern — khác cách tối ưu tài nguyên và căn số combo",
        "Performance · Skin",
    )

    # two cards
    normal = (48, 160, 824, 656)
    lite = (856, 160, 1632, 656)
    for box, title, device, badge, color, soft in (
        (normal, "Normal", "Lenovo LOQ 15IAX9E", "FULL", CYAN, CYAN_SOFT),
        (lite, "Lite", "ThinkPad L570 hoặc yếu hơn", "LITE", AMBER, AMBER_SOFT),
    ):
        art.card(box, 14)
        art.rrect((box[0], box[1], box[2], box[1] + 64), 14, soft)
        art.rect((box[0], box[1] + 42, box[2], box[1] + 64), fill=soft)
        art.text((box[0] + 20, box[1] + 16), title, 18, INK, "bold")
        art.text((box[0] + 20, box[1] + 41), device, 9, MUTED)
        bw = art.tw(badge, 9, "bold", True) + 22
        art.rrect((box[2] - 20 - bw, box[1] + 18, box[2] - 20, box[1] + 44), 13, CARD, color, 1)
        art.text((box[2] - 20 - bw / 2, box[1] + 31), badge, 9, color, "bold", True, anchor="mm")

    rows_normal = [
        ("Sprite", "@2x ưu tiên, giữ độ phân giải gốc", True, CYAN),
        ("DPR canvas", "tối đa 2× theo màn hình", True, CYAN),
        ("Playback", "60 FPS (requestAnimationFrame)", True, CYAN),
        ("Transition", "~150 ms, chuyển cảnh mượt", True, CYAN),
        ("Blur / shadow", "bật đầy đủ", True, CYAN),
        ("Sprite cache", "nhuộm màu offscreen, dùng lại", True, CYAN),
        ("Thiết bị", "Lenovo LOQ 15IAX9E", True, CYAN),
    ]
    rows_lite = [
        ("Sprite", "1x ưu tiên + downscale LANCZOS", True, AMBER),
        ("DPR canvas", "khóa 1×", True, AMBER),
        ("Playback", "~30 FPS (cap 31 ms/frame)", True, AMBER),
        ("Transition", "tắt", True, AMBER),
        ("Blur / shadow", "tắt hẳn, bo góc 2px", True, AMBER),
        ("Sprite cache", "tint offscreen + cache, giảm decode", True, AMBER),
        ("Thiết bị", "ThinkPad L570 hoặc yếu hơn", True, AMBER),
    ]
    y = 244
    for label, value, good, color in rows_normal:
        _compare_row(art, 72, y, label, value, good, color)
        y += 45
    y = 244
    for label, value, good, color in rows_lite:
        _compare_row(art, 880, y, label, value, good, color)
        y += 45

    art.text((72, 570), "Auto: ≤ 4 luồng CPU hoặc < 9 GB RAM → Lite", 8.5, CYAN, "semibold")
    art.text((880, 570), "Auto: ≤ 4 luồng CPU hoặc < 9 GB RAM → Lite", 8.5, AMBER, "semibold")
    art.text((72, 592), "Đổi trong TopBar hoặc Cài đặt → Hiệu năng.", 8, DIM)
    art.text((880, 592), "DPR=1 + 1x sprite giảm tải GPU/CPU rõ rệt.", 8, DIM)
    art.text((72, 616), "Phù hợp máy khỏe, màn hình Retina/2K.", 8, DIM)
    art.text((880, 616), "Phù hợp máy yếu, pin lâu, ít nóng.", 8, DIM)

    art.circle(840, 408, 16, CARD, BORDER, 1)
    art.text((840, 407), "VS", 8, MUTED, "bold", anchor="mm")

    # HitCircleOverlap panel
    panel = (48, 680, 1632, 1044)
    art.card(panel, 14)
    art.text((68, 698), "HitCircleOverlap — căn số combo trên lưới 128 px", 14, INK, "bold")
    art.text((68, 720), "skin.ini → [Fonts] HitCircleOverlap: 16 · đơn vị px logic 1x · âm = giãn ra", 8.5, MUTED)

    # formula
    art.rrect((68, 744, 700, 950), 8, CODE_BG)
    formula = [
        ("unitScale", "= circleDiameter / 128", PINK_FILL),
        ("overlapPx", "= HitCircleOverlap × unitScale", "#8FD3F5"),
        ("totalWidth", "= Σ digitWidth − (n − 1) × overlapPx", "#9BE3B8"),
        ("startX", "= cx − totalWidth / 2", "#F0C77A"),
    ]
    fy = 764
    for key, value, color in formula:
        art.text((86, fy), key, 10, color, "semibold", True)
        art.text((196, fy), value, 10, "#DCE6F5", "regular", True)
        fy += 38
    art.text((86, 914), "// mọi giá trị skin.ini dùng lưới 1x; @2x chỉ là 2× pixel", 8, "#7F8CA3", "regular", True)

    # visuals
    art.text((724, 746), "Overlap 0 → chữ số tách nhau", 9, AMBER, "bold")
    art.text((1000, 746), "Overlap 16 → chữ số khít nhau", 9, GREEN, "bold")

    # no-overlap example (still centered, but a visible gap between digits)
    bx, by = 800, 856
    art.dashed([(bx, 780), (bx, 930)], "#C9D2E0", 1, 5, 5)
    art.circle(bx, by, 58, "#F7F8FB", BORDER, 1)
    art.rrect((bx - 50, by - 26, bx - 10, by + 26), 5, CARD, "#E8C08B", 1)
    art.text((bx - 30, by), "1", 26, AMBER, "bold", anchor="mm")
    art.rrect((bx + 10, by - 26, bx + 50, by + 26), 5, CARD, "#E8C08B", 1)
    art.text((bx + 30, by), "0", 26, AMBER, "bold", anchor="mm")
    art.arrow((bx - 5, by + 44), (bx + 5, by + 44), AMBER, 1.5, 4)
    art.arrow((bx + 5, by + 44), (bx - 5, by + 44), AMBER, 1.5, 4)
    art.text((bx, by + 52), "khoảng hở", 7, AMBER, "semibold", anchor="ma")

    # overlap 16 examples: 2-digit combos 10, 11, 16
    centers = [1000, 1220, 1440]
    numbers = ["10", "11", "16"]
    for index, (cx, number) in enumerate(zip(centers, numbers)):
        art.dashed([(cx, 780), (cx, 930)], "#C9D2E0", 1, 5, 5)
        art.circle(cx, by, 58, "#F7F8FB", BORDER, 1)
        digit_w, digit_h, overlap = 34, 52, 13
        total = digit_w * 2 - overlap
        start = cx - total / 2
        for char_index, char in enumerate(number):
            dx = start + char_index * (digit_w - overlap)
            art.rrect((dx, by - digit_h / 2, dx + digit_w, by + digit_h / 2), 5, CARD, "#B9DCC9", 1)
            art.text((dx + digit_w / 2, by), char, 26, GREEN, "bold", anchor="mm")
        art.text((cx, 938), f"combo {number}", 7.5, GREEN, "semibold", True, anchor="ma")

    art.arrow((876, 856), (934, 856), "#B7C1D2", 2, 7)
    art.text((905, 838), "+ overlap", 7.5, MUTED, "semibold", anchor="ma")

    art.text((724, 970), "startX luôn canh giữa nhóm (dù overlap dương hay âm), nên “10”, “11”, “16” không bị lệch tâm.", 8, DIM)
    art.text((724, 988), "Overlap dương kéo chữ số lại gần; overlap âm giãn ra — giá trị không bị kẹp về 0.", 8, DIM)

    art.footer(
        "Tự render bằng Pillow · docs/assets/lite_vs_normal_and_skin.png",
        "Nguồn: canvasDraw.ts · skin_loader.py · skin.ts · system_info.py",
    )
    return art.finish()


# ---------------------------------------------------------------------------
# Diagram 4 — troubleshooting
# ---------------------------------------------------------------------------


def render_troubleshooting() -> Image.Image:
    art = Art(1680, 900)
    art.header(
        "Sửa lỗi nhanh trong 3 tình huống",
        "SmartScreen · hoàn tác tiêm nhầm · thu thập app.log để báo lỗi",
        "Troubleshooting",
    )

    xs = [48, 596, 1144]
    card_y = 160
    card_h = 560
    for x in xs:
        art.card((x, card_y, x + 488, card_y + card_h), 14)

    # --- card 1: SmartScreen
    x = xs[0]
    art.circle(x + 26, card_y + 26, 15, "#1F6FB2")
    art.text((x + 26, card_y + 25), "1", 11, CARD, "bold", anchor="mm")
    art.text((x + 52, card_y + 14), "Windows SmartScreen", 13, INK, "bold")
    art.text((x + 52, card_y + 35), "Cảnh báo app chưa ký số", 8.5, DIM)

    # SmartScreen dialog mock
    dx0, dy0, dx1, dy1 = x + 24, card_y + 64, x + 464, card_y + 310
    art.rrect((dx0 + 2, dy0 + 4, dx1 + 2, dy1 + 4), 8, "#DCE3ED")
    art.rrect((dx0, dy0, dx1, dy1), 8, CARD, "#C9D3E1", 1)
    art.rrect((dx0, dy0, dx1, dy0 + 34), 8, "#0B5FA5")
    art.rect((dx0, dy0 + 20, dx1, dy0 + 34), fill="#0B5FA5")
    art.circle(dx0 + 18, dy0 + 17, 8, "#FFFFFF")
    art.text((dx0 + 18, dy0 + 16), "!", 9, "#0B5FA5", "bold", anchor="mm")
    art.text((dx0 + 34, dy0 + 17), "Windows protected your PC", 9, CARD, "semibold", anchor="lm")
    art.text((dx0 + 18, dy0 + 50), "Microsoft Defender SmartScreen prevented an", 7.8, INK)
    art.text((dx0 + 18, dy0 + 65), "unrecognised app from starting.", 7.8, INK)
    art.text((dx0 + 18, dy0 + 86), "App: osu_pattern_manager.exe", 7.4, DIM, "regular", True)
    art.text((dx0 + 18, dy0 + 106), "Publisher: Unknown publisher", 7.4, DIM, "regular", True)
    art.text((dx0 + 18, dy0 + 134), "More info", 8, "#0B5FA5", "semibold")
    art.line([(dx0 + 18, dy0 + 146), (dx0 + 58, dy0 + 146)], "#0B5FA5", 1)
    # arrow 1 -> More info
    art.arrow((dx0 + 74, dy0 + 136), (dx0 + 62, dy0 + 140), PINK, 1.5, 4)
    # buttons
    art.rrect((dx1 - 190, dy1 - 38, dx1 - 108, dy1 - 14), 4, "#EDF0F5", "#C9D3E1", 1)
    art.text((dx1 - 149, dy1 - 26), "Don't run", 7.8, INK, "semibold", anchor="mm")
    art.rrect((dx1 - 100, dy1 - 38, dx1 - 18, dy1 - 14), 4, "#0B5FA5")
    art.text((dx1 - 59, dy1 - 26), "Run anyway", 7.8, CARD, "semibold", anchor="mm")
    # cursor
    art.polygon(
        [
            (dx1 - 74, dy1 - 20),
            (dx1 - 74, dy1 + 2),
            (dx1 - 69, dy1 - 3),
            (dx1 - 65, dy1 + 5),
            (dx1 - 61, dy1 + 3),
            (dx1 - 65, dy1 - 5),
            (dx1 - 58, dy1 - 5),
        ],
        INK,
    )
    art.pill((x + 24, card_y + 322), "Unsigned build · cảnh báo là bình thường", 7.5, AMBER, AMBER_SOFT, "#EED6AE", 7, 20)

    art.text((x + 24, card_y + 360), "Các bước", 9.5, INK, "bold")
    steps = [
        ("1", "Bấm “More info” trong hộp thoại."),
        ("2", "Bấm “Run anyway” để mở app."),
        ("3", "Chỉ tải .exe từ GitHub Releases chính thức."),
    ]
    sy = card_y + 382
    for number, text in steps:
        art.circle(x + 32, sy + 8, 9, PINK_SOFT)
        art.text((x + 32, sy + 7), number, 7.5, PINK, "bold", anchor="mm")
        art.text((x + 48, sy), text, 8.8, MUTED)
        sy += 30
    art.para(
        (x + 24, card_y + 486),
        "Nếu Windows chặn tải file: chuột phải → Properties → Unblock. Không tắt toàn bộ Defender.",
        440,
        8,
        DIM,
    )

    # --- card 2: undo injection
    x = xs[1]
    art.circle(x + 26, card_y + 26, 15, GREEN)
    art.text((x + 26, card_y + 25), "2", 11, CARD, "bold", anchor="mm")
    art.text((x + 52, card_y + 14), "Hoàn tác tiêm nhầm", 13, INK, "bold")
    art.text((x + 52, card_y + 35), "Khôi phục từ .osu.bak", 8.5, DIM)

    # file rows
    fx0, fy0 = x + 24, card_y + 70
    art.rrect((fx0, fy0, fx0 + 440, fy0 + 96), 8, "#F7F8FB", BORDER, 1)
    art.folder_icon(fx0 + 14, fy0 + 14, 14, 11, "#C2A24E")
    art.text((fx0 + 36, fy0 + 12), "Beatmap folder", 8, DIM, "semibold")
    art.text((fx0 + 36, fy0 + 30), "map.osu", 9.5, INK, "semibold", True)
    art.text((fx0 + 440 - 14, fy0 + 30), "bản đã tiêm", 7.5, PINK, "semibold", anchor="ra")
    art.text((fx0 + 36, fy0 + 52), "map.osu.bak", 9.5, GREEN, "semibold", True)
    art.text((fx0 + 440 - 14, fy0 + 52), "bản trước khi tiêm", 7.5, GREEN, "semibold", anchor="ra")
    art.arrow((fx0 + 200, fy0 + 74), (fx0 + 270, fy0 + 74), GREEN, 2, 7)
    art.text((fx0 + 235, fy0 + 84), "restore", 7, GREEN, "semibold", anchor="ma")

    # app mock
    ay0 = card_y + 186
    art.rrect((x + 24, ay0, x + 464, ay0 + 130), 8, CARD, BORDER, 1)
    art.text((x + 38, ay0 + 12), "Xuất / Tiêm .osu", 8.5, INK, "bold")
    art.text((x + 38, ay0 + 30), "map.osu · 12 hit object", 7.5, DIM)
    art.rrect((x + 38, ay0 + 48, x + 450, ay0 + 78), 5, CARD, BORDER, 1)
    art.text((x + 244, ay0 + 63), "Hoàn tác lần tiêm gần nhất", 8.5, INK, "semibold", anchor="mm")
    art.text((x + 38, ay0 + 90), "Nút chỉ bật khi tìm thấy .osu.bak hợp lệ.", 7.5, DIM)
    art.text((x + 38, ay0 + 106), "Hoàn tác ghi đè byte-for-byte, không sửa gì khác.", 7.5, DIM)
    art.arrow((x + 430, ay0 + 63), (x + 456, ay0 + 63), GREEN, 1.5, 5)

    art.text((x + 24, card_y + 360), "Các bước", 9.5, INK, "bold")
    steps = [
        ("1", "Mở tab “Xuất / Tiêm .osu”."),
        ("2", "Bấm “Hoàn tác lần tiêm gần nhất”."),
        ("3", "Trong osu!: Ctrl+Shift+L hoặc mở lại map."),
    ]
    sy = card_y + 382
    for number, text in steps:
        art.circle(x + 32, sy + 8, 9, GREEN_SOFT)
        art.text((x + 32, sy + 7), number, 7.5, GREEN, "bold", anchor="mm")
        art.text((x + 48, sy), text, 8.8, MUTED)
        sy += 30
    art.para(
        (x + 24, card_y + 486),
        "Không có nút Hoàn tác? Copy map.osu.bak đè lên map.osu (đổi tên thành .osu). Đóng osu! trước.",
        440,
        8,
        DIM,
    )

    # --- card 3: app.log
    x = xs[2]
    art.circle(x + 26, card_y + 26, 15, PURPLE)
    art.text((x + 26, card_y + 25), "3", 11, CARD, "bold", anchor="mm")
    art.text((x + 52, card_y + 14), "Báo lỗi / kiểm tra sự cố", 13, INK, "bold")
    art.text((x + 52, card_y + 35), "data/app.log nằm cạnh .exe", 8.5, DIM)

    # path box
    px0, py0 = x + 24, card_y + 66
    art.rrect((px0, py0, px0 + 440, py0 + 46), 7, "#0F141D")
    art.text((px0 + 12, py0 + 8), "…\\osu_pattern_manager\\data\\", 7.5, "#8FA0BA", "semibold", True)
    art.text((px0 + 12, py0 + 24), "app.log", 9, "#E7EEF9", "semibold", True)
    art.pill((px0 + 440 - 118, py0 + 12), "UTF-8 · 1 MB × 2", 6.8, "#9BE3B8", "#1D2A24", "#2E4A3B", 6, 18, True)

    # log lines
    ly0 = py0 + 60
    art.rrect((px0, ly0, px0 + 440, ly0 + 150), 7, "#0F141D")
    log_lines = [
        ("2026-12-22 21:04:11", "INFO", "Timestamp inject OK: start=42050 end=42850"),
        ("2026-12-22 21:04:11", "INFO", "backup=C:\\...\\map.osu.bak"),
        ("2026-12-22 21:05:02", "ERROR", "PermissionError: map.osu is locked"),
        ("2026-12-22 21:05:02", "ERROR", "Traceback (most recent call last):"),
        ("2026-12-22 21:05:02", "INFO", "Clipboard watcher disabled"),
    ]
    ly = ly0 + 12
    for time, level, message in log_lines:
        color = RED if level == "ERROR" else "#8FA0BA"
        art.text((px0 + 12, ly), time, 6.5, "#65748C", "regular", True)
        art.text((px0 + 122, ly), level, 6.5, color, "bold", True)
        art.text((px0 + 158, ly), message, 6.5, "#D6E2F3", "regular", True)
        ly += 26

    art.text((x + 24, card_y + 360), "Các bước", 9.5, INK, "bold")
    steps = [
        ("1", "Mở data/app.log ngay cạnh file .exe."),
        ("2", "Tìm dòng ERROR / Traceback cuối cùng."),
        ("3", "Gửi kèm version, bước tái hiện, ảnh chụp."),
    ]
    sy = card_y + 382
    for number, text in steps:
        art.circle(x + 32, sy + 8, 9, PURPLE_SOFT)
        art.text((x + 32, sy + 7), number, 7.5, PURPLE, "bold", anchor="mm")
        art.text((x + 48, sy), text, 8.8, MUTED)
        sy += 30
    art.para(
        (x + 24, card_y + 486),
        "Log tự xoay vòng: app.log → app.log.1 → app.log.2. Đóng app nếu file bị khóa khi copy.",
        440,
        8,
        DIM,
    )

    # bottom checklist
    art.card((48, 744, 1632, 842), 12)
    art.text((68, 758), "Thứ tự kiểm tra nhanh", 9.5, INK, "bold")
    checks = [
        ("1", "Đã tải lại map trong osu! chưa?"),
        ("2", "Có file .osu.bak cạnh map chưa?"),
        ("3", "app.log nói gì ở dòng cuối?"),
        ("4", "Máy yếu? Bật Lite + DPR 1."),
    ]
    cx = 68
    for number, text in checks:
        width = 360
        art.rrect((cx, 782, cx + width, 820), 6, "#F7F8FB", BORDER_SOFT, 1)
        art.circle(cx + 18, 801, 10, PINK_SOFT)
        art.text((cx + 18, 800), number, 8, PINK, "bold", anchor="mm")
        art.text((cx + 34, 801), text, 8.3, MUTED, anchor="lm")
        cx += width + 12

    art.footer(
        "Tự render bằng Pillow · docs/assets/troubleshooting_guide.png",
        "Nguồn: api.py · osu_parser.py · logger.py · paths.py",
    )
    return art.finish()


# ---------------------------------------------------------------------------
# Build / embed
# ---------------------------------------------------------------------------

ASSETS = {
    "app_layout_overview": ("app_layout_overview.png", render_app_layout),
    "export_inject_workflow": ("export_inject_workflow.png", render_export_workflow),
    "lite_vs_normal_and_skin": ("lite_vs_normal_and_skin.png", render_lite_vs_normal),
    "troubleshooting_guide": ("troubleshooting_guide.png", render_troubleshooting),
}


def generate(out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: dict[str, Path] = {}
    for name, (filename, renderer) in ASSETS.items():
        image = renderer()
        path = out_dir / filename
        image.save(path, "PNG", optimize=True)
        generated[name] = path
        print(f"  [ok] {path.relative_to(ROOT)}  {image.width}x{image.height}  {path.stat().st_size:,} bytes")
    return generated


def _data_url(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def embed_into_html(html_path: Path, generated: dict[str, Path]) -> bool:
    if not html_path.is_file():
        print(f"  [skip] {html_path} chưa tồn tại (tạo index.html trước rồi chạy lại).")
        return False
    text = html_path.read_text(encoding="utf-8")
    replaced = 0
    for name, path in generated.items():
        data_url = _data_url(path)
        marker = "{{IMG:" + name + "}}"
        if marker in text:
            text = text.replace(marker, data_url)
            replaced += 1
            continue
        # Re-embed on later runs: find the <img> tag carrying data-asset="name".
        pattern = re.compile(
            r'(<img\b[^>]*\bdata-asset="' + re.escape(name) + r'"[^>]*\bsrc=")[^"]*(")',
            re.DOTALL,
        )
        text, count = pattern.subn(lambda m: m.group(1) + data_url + m.group(2), text)
        replaced += count
    html_path.write_text(text, encoding="utf-8")
    print(f"  [ok] embedded {replaced} image(s) into {html_path.relative_to(ROOT)}")
    return replaced > 0


def verify(out_dir: Path) -> bool:
    ok = True
    for name, (filename, _) in ASSETS.items():
        path = out_dir / filename
        if not path.is_file() or path.stat().st_size <= 0:
            print(f"  [FAIL] missing/empty: {path}")
            ok = False
            continue
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                print(f"  [ok] {filename}: {image.format} {image.size[0]}x{image.size[1]}")
        except Exception as exc:  # noqa: BLE001
            print(f"  [FAIL] cannot open {path}: {exc}")
            ok = False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render the offline docs illustrations.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default: docs/assets)")
    parser.add_argument("--html", type=Path, default=DEFAULT_HTML, help="index.html to embed base64 into")
    parser.add_argument("--no-embed", action="store_true", help="do not touch index.html")
    parser.add_argument("--emit-base64", action="store_true", help="print data URLs")
    parser.add_argument("--json", type=Path, default=None, help="write asset name -> data URL JSON")
    args = parser.parse_args(argv)

    print("Rendering documentation assets (Pillow, 2x supersampling → LANCZOS)…")
    generated = generate(args.out)
    if not verify(args.out):
        return 1
    if not args.no_embed:
        embed_into_html(args.html, generated)
    if args.emit_base64:
        for name, path in generated.items():
            print(f"\n{name}:\n{_data_url(path)}")
    if args.json:
        payload = {name: _data_url(path) for name, path in generated.items()}
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  [ok] wrote {args.json}")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
