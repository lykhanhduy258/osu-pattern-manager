"""Headless checks for the generated desktop icon and its wiring.

Run from the project root:
    python tests\\test_icon.py
"""

from __future__ import annotations

import ast
import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

ICO = ROOT / "assets" / "app_icon.ico"
PNG = ROOT / "assets" / "app_icon.png"
PUBLIC_PNG = ROOT / "frontend" / "public" / "app_icon.png"
EXPECTED_SIZES = [16, 32, 48, 64, 128, 256]


class IconAssetTests(unittest.TestCase):
    def test_png_is_256_rgba_with_transparent_corners(self) -> None:
        with Image.open(PNG) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size, (256, 256))
            self.assertEqual(im.mode, "RGBA")
            rgba = im.convert("RGBA")
            # Rounded corners are transparent; centre of the charcoal tile is opaque.
            self.assertEqual(rgba.getpixel((0, 0))[3], 0)
            self.assertEqual(rgba.getpixel((30, 30)), (30, 30, 34, 255))
            # Arrow tip lands on the optical centre (128, 137.5): the 2x2 pixels
            # around it are all bright white (anti-aliased on the half pixel).
            for x in (127, 128):
                for y in (137, 138):
                    red, green, blue, alpha = rgba.getpixel((x, y))
                    self.assertEqual(alpha, 255)
                    self.assertGreaterEqual(red, 220)
                    self.assertLessEqual(blue - red, 3)
        self.assertEqual(PUBLIC_PNG.read_bytes(), PNG.read_bytes())

    def test_ico_contains_exact_six_layers_and_decodes(self) -> None:
        data = ICO.read_bytes()
        reserved, image_type, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual((reserved, image_type), (0, 1))
        self.assertEqual(count, 6)
        sizes: list[int] = []
        for index in range(count):
            width, height, _colors, _reserved, _planes, bits, byte_size, offset = struct.unpack_from(
                "<BBBBHHII", data, 6 + index * 16
            )
            width = 256 if width == 0 else width
            height = 256 if height == 0 else height
            self.assertEqual(width, height)
            self.assertEqual(bits, 32)
            self.assertGreater(byte_size, 0)
            self.assertLessEqual(offset + byte_size, len(data))
            sizes.append(width)
        self.assertEqual(sizes, EXPECTED_SIZES)
        with Image.open(ICO) as ico:
            self.assertEqual(ico.format, "ICO")
            self.assertEqual(sorted(s for s, _ in ico.ico.sizes()), EXPECTED_SIZES)
            for size in EXPECTED_SIZES:
                frame = ico.ico.getimage((size, size)).convert("RGBA")
                self.assertEqual(frame.size, (size, size))
                # Opaque tile in the middle, transparent rounded corner on the 32+ frames.
                self.assertGreater(frame.getpixel((size // 2, size // 2))[3], 200)

    def test_design_geometry_ring_gap_and_arrow(self) -> None:
        with Image.open(PNG) as im:
            rgba = im.convert("RGBA")
            scale = 256 / 1024

            def sample(radius: float, screen_deg: float) -> tuple[int, int, int, int]:
                x = 512 + radius * math.cos(math.radians(screen_deg))
                y = 550 + radius * math.sin(math.radians(screen_deg))
                return rgba.getpixel((round(x * scale), round(y * scale)))

            white = (244, 244, 245, 255)
            background = (30, 30, 34, 255)
            # Ring is white on the bottom and left.
            self.assertEqual(sample(250, 90), white)
            self.assertEqual(sample(250, 180), white)
            # Wide opening in the top-right (math 35..75 deg = screen 285..325 deg).
            self.assertEqual(sample(260, 320), background)
            # Arrow shaft crosses the opening and its tail is white.
            self.assertEqual(sample(330, 305), white)
            self.assertEqual(sample(438, 305), white)

    def test_generator_is_self_contained_and_reproducible(self) -> None:
        script = ROOT / "scripts" / "generate_icon.py"
        source = script.read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("Image.Resampling.LANCZOS", source)
        self.assertNotIn("subprocess", source)
        self.assertNotIn("os.system", source)
        self.assertIn("1024", source)
        self.assertIn("0.22", source)
        before_ico = ICO.read_bytes()
        before_png = PNG.read_bytes()
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ICO.read_bytes(), before_ico)
        self.assertEqual(PNG.read_bytes(), before_png)


class IconWiringTests(unittest.TestCase):
    def test_spec_embeds_icon_and_bundles_assets(self) -> None:
        spec_src = (ROOT / "build_exe.spec").read_text(encoding="utf-8")
        ast.parse(spec_src)
        self.assertIn('icon=str(ROOT / "assets" / "app_icon.ico")', spec_src)
        self.assertIn('str(ROOT / "assets" / "app_icon.ico"), "assets"', spec_src)
        self.assertIn('str(ROOT / "assets" / "app_icon.png"), "assets"', spec_src)

    def test_main_resolves_icon_for_dev_and_frozen_and_sets_aumid(self) -> None:
        main_src = (ROOT / "main.py").read_text(encoding="utf-8")
        ast.parse(main_src)
        self.assertIn("SetCurrentProcessExplicitAppUserModelID", main_src)
        self.assertIn("com.osupatternmanager.desktop.v1", main_src)
        self.assertIn("sys._MEIPASS", main_src)
        self.assertIn("webview.start(", main_src)
        self.assertIn("icon=icon_path or None", main_src)
        self.assertNotIn("subprocess", main_src)

        import main

        resolved = Path(main.resolve_icon())
        self.assertTrue(resolved.is_file(), resolved)
        self.assertEqual(resolved.suffix.lower(), ".ico")
        self.assertEqual(resolved.resolve(), ICO.resolve())

        with tempfile.TemporaryDirectory() as tmpdir:
            meipass = Path(tmpdir) / "bundle"
            (meipass / "assets").mkdir(parents=True)
            bundled_icon = meipass / "assets" / "app_icon.ico"
            bundled_icon.write_bytes(b"fake-ico")
            old = getattr(sys, "_MEIPASS", None)
            sys._MEIPASS = str(meipass)
            try:
                self.assertEqual(Path(main.resolve_icon()), bundled_icon)
            finally:
                if old is None:
                    del sys._MEIPASS
                else:
                    sys._MEIPASS = old
        self.assertEqual(Path(main.resolve_icon()).resolve(), ICO.resolve())

    def test_frontend_favicon_points_to_generated_png(self) -> None:
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="icon" type="image/png" href="./app_icon.png" />', html)
        self.assertTrue(PUBLIC_PNG.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
