"""Headless tests for the Custom Skin from osu!/Skins feature.

Run from the project root:
    python tests\\test_skin.py
    python -m unittest tests.test_skin -v

All files live in temporary directories; the real data/ folder and the real
osu!/Skins folder are never written to.
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_backend import skin_loader  # noqa: E402
from app_backend.api import Api  # noqa: E402
from app_backend.skin_loader import (  # noqa: E402
    SkinNotFoundError,
    detect_default_skins_dir,
    list_skins,
    load_skin_assets,
    parse_skin_ini,
)
from app_backend.storage import DEFAULT_SETTINGS, Storage  # noqa: E402


def make_png(path: Path, width: int, height: int, color: tuple[int, int, int, int] = (255, 255, 255, 255)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (width, height), color)
    # Draw a contrasting border so the file is a realistic sprite.
    for x in range(width):
        img.putpixel((x, 0), (0, 0, 0, 255))
        img.putpixel((x, height - 1), (0, 0, 0, 255))
    img.save(path, format="PNG")


def decode_data_url(data_url: str) -> Image.Image:
    prefix = "data:image/png;base64,"
    assert data_url.startswith(prefix), f"Unexpected data URL prefix: {data_url[:40]}"
    raw = base64.b64decode(data_url[len(prefix):], validate=True)
    img = Image.open(io.BytesIO(raw))
    img.load()
    return img


def make_skin(root: Path, name: str, ini_text: str | None = None) -> Path:
    skin_dir = root / name
    skin_dir.mkdir(parents=True, exist_ok=True)
    if ini_text is not None:
        (skin_dir / "skin.ini").write_text(ini_text, encoding="utf-8")
    make_png(skin_dir / "hitcircle.png", 64, 64)
    make_png(skin_dir / "hitcircle@2x.png", 128, 128)
    make_png(skin_dir / "hitcircleoverlay.png", 64, 64)
    make_png(skin_dir / "hitcircleoverlay@2x.png", 128, 128)
    make_png(skin_dir / "approachcircle.png", 128, 128)
    make_png(skin_dir / "approachcircle@2x.png", 256, 256)
    for d in range(10):
        make_png(skin_dir / f"default-{d}.png", 48, 48)
        make_png(skin_dir / f"default-{d}@2x.png", 96, 96)
    return skin_dir


class FakeWindow:
    def __init__(self, dialog_result: Any = None) -> None:
        self.dialog_result = dialog_result
        self.dialog_calls: list[dict[str, Any]] = []

    def create_file_dialog(self, dialog_type: int, **kwargs: Any) -> Any:
        self.dialog_calls.append({"dialog_type": dialog_type, "kwargs": kwargs})
        return self.dialog_result


class DetectDefaultDirTests(unittest.TestCase):
    def test_detects_localappdata_osu_skins_on_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)
            skins = local / "osu!" / "Skins"
            skins.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
                with mock.patch.object(skin_loader.sys, "platform", "win32"):
                    self.assertEqual(os.path.normcase(detect_default_skins_dir()), os.path.normcase(str(skins)))

    def test_missing_dir_returns_empty_string(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                with mock.patch.object(skin_loader.sys, "platform", "win32"):
                    self.assertEqual(detect_default_skins_dir(), "")

    def test_non_windows_returns_empty_string(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skins = Path(tmp) / "osu!" / "Skins"
            skins.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                with mock.patch.object(skin_loader.sys, "platform", "linux"):
                    self.assertEqual(detect_default_skins_dir(), "")


class ListSkinsTests(unittest.TestCase):
    def test_lists_direct_subdirs_sorted_and_unicode_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = ["zeta", "Alpha", "beta", "Ánh", "百鬼あやめ", "skin with space"]
            for name in names:
                (root / name).mkdir()
            (root / "Alpha" / "skin.ini").write_text("[General]\n", encoding="utf-8")
            (root / "Alpha" / "hitcircle@2x.png").write_bytes(b"not really a png")
            # Files inside Skins root itself are ignored.
            (root / "not_a_skin.txt").write_text("x", encoding="utf-8")
            nested = root / "beta" / "nested"
            nested.mkdir()

            result = list_skins(str(root))
            found_names = [item["name"] for item in result]
            self.assertEqual(found_names, sorted(names, key=lambda s: (s.lower(), s)))

            by_name = {item["name"]: item for item in result}
            self.assertTrue(by_name["Alpha"]["has_skin_ini"])
            self.assertTrue(by_name["Alpha"]["has_hitcircle"])
            self.assertEqual(by_name["Alpha"]["path"], os.path.abspath(str(root / "Alpha")))
            self.assertFalse(by_name["beta"]["has_skin_ini"])
            self.assertFalse(by_name["beta"]["has_hitcircle"])
            self.assertNotIn("nested", found_names)
            self.assertNotIn("not_a_skin.txt", found_names)

    def test_missing_or_empty_dir_returns_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list_skins(""), [])
            self.assertEqual(list_skins(tmp), [])
            self.assertEqual(list_skins(os.path.join(tmp, "missing")), [])


class ParseSkinIniTests(unittest.TestCase):
    def test_defaults_when_missing_or_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parsed = parse_skin_ini(Path(tmp))
            self.assertEqual(
                parsed,
                {
                    "hitcircle_overlay_above_number": True,
                    "combo_colors": [],
                    "hitcircle_prefix": "default",
                    "hitcircle_overlap": 0,
                },
            )

    def test_comments_whitespace_mixed_case_sections_colours_and_fonts(self) -> None:
        ini = "\n".join(
            [
                "// leading comment",
                "",
                "  [gEnErAl]  // inline section comment",
                "// HitCircleOverlayAboveNumber: 1",
                "  hitcircleoverlayabovenumber :  0  ",
                "",
                "[cOlOuRs]",
                "Combo4: 300, -20, 128",
                "Combo1 : 255, 0, 0",
                "Combo2: 1, 2",  # invalid (two channels) -> skipped
                "Combo3: a, b, c",  # invalid -> skipped
                "Combo9: 9, 9, 9",  # out of range -> skipped
                "Combo5: 12, 34, 56 // trailing comment",
                "Combo6: 0, 0, 0",
                "Combo7: 255, 255, 255",
                "Combo8: 10, 20, 30",
                "Combo1: 1, 2, 3",  # duplicate key -> last valid wins
                "",
                "[fOnTs]",
                "HitCirclePrefix:  score\\\\num  ",
                "HitCircleOverlap: -4",
                "// HitCircleOverlap: 99",
                "",
                "[General]",
                "Unknown: value",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            skin = Path(tmp)
            (skin / "skin.ini").write_text("\ufeff" + ini, encoding="utf-8")
            parsed = parse_skin_ini(skin)
            self.assertFalse(parsed["hitcircle_overlay_above_number"])
            self.assertEqual(
                parsed["combo_colors"],
                ["#010203", "#FF0080", "#0C2238", "#000000", "#FFFFFF", "#0A141E"],
            )
            self.assertEqual(parsed["hitcircle_prefix"], "score/num")
            self.assertEqual(parsed["hitcircle_overlap"], -4)

    def test_overlay_above_number_one_and_missing_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin = Path(tmp)
            (skin / "skin.ini").write_text("[General]\nHitCircleOverlayAboveNumber: 1\n", encoding="utf-8")
            self.assertTrue(parse_skin_ini(skin)["hitcircle_overlay_above_number"])
            (skin / "skin.ini").write_text("[General]\nAudioFilename: a.mp3\n", encoding="utf-8")
            self.assertTrue(parse_skin_ini(skin)["hitcircle_overlay_above_number"])

    def test_path_traversal_prefix_is_rejected_to_default(self) -> None:
        cases = ["..\\evil", "../evil", "..", "/absolute", "C:\\Windows", "a/../../b", ""]
        for raw in cases:
            with tempfile.TemporaryDirectory() as tmp:
                skin = Path(tmp)
                original = raw.replace("\\", "\\\\")
                (skin / "skin.ini").write_text(
                    "[Fonts]\nHitCirclePrefix: " + original + "\n", encoding="utf-8"
                )
                parsed = parse_skin_ini(skin)
                self.assertEqual(parsed["hitcircle_prefix"], "default", f"raw={raw!r}")
                self.assertNotIn("..", parsed["hitcircle_prefix"])

    def test_hitcircle_overlap_preserves_positive_zero_negative(self) -> None:
        cases = [("20", 20), ("+20", 20), ("0", 0), ("-2", -2), ("-4", -4), ("  -12  ", -12)]
        with tempfile.TemporaryDirectory() as tmp:
            skin = Path(tmp)
            for raw, expected in cases:
                (skin / "skin.ini").write_text(
                    "[Fonts]\nHitCircleOverlap: " + raw + "\n", encoding="utf-8"
                )
                parsed = parse_skin_ini(skin)
                self.assertEqual(parsed["hitcircle_overlap"], expected, msg=f"raw={raw!r}")
                self.assertIsInstance(parsed["hitcircle_overlap"], int)

    def test_malformed_lines_and_ansi_fallback_never_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin = Path(tmp)
            raw = b"// comment\n[General]\nHitCircleOverlayAboveNumber: maybe\n[Fonts]\nHitCircleOverlap: nope\n[Colours]\nCombo1: ---\n\xff\xfe broken ansi\n"
            (skin / "skin.ini").write_bytes(raw)
            parsed = parse_skin_ini(skin)
            self.assertTrue(parsed["hitcircle_overlay_above_number"])
            self.assertEqual(parsed["hitcircle_overlap"], 0)
            self.assertEqual(parsed["combo_colors"], [])
            self.assertEqual(parsed["hitcircle_prefix"], "default")


class LoadSkinAssetsTests(unittest.TestCase):
    def test_prefer_hd_true_picks_at_2x_and_false_picks_1x(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = make_skin(Path(tmp), "My Skin", "[General]\nHitCircleOverlayAboveNumber: 0\n")
            hd = load_skin_assets(str(skin_dir), prefer_hd=True)
            self.assertEqual(hd["name"], "My Skin")
            self.assertEqual(hd["path"], os.path.abspath(str(skin_dir)))
            self.assertTrue(hd["is_hd_mode"])
            self.assertFalse(hd["ini"]["hitcircle_overlay_above_number"])
            self.assertEqual(set(hd["ini"].keys()), {
                "hitcircle_overlay_above_number",
                "combo_colors",
                "hitcircle_prefix",
                "hitcircle_overlap",
            })
            self.assertEqual(decode_data_url(hd["assets"]["hitcircle"]).size, (128, 128))
            self.assertEqual(decode_data_url(hd["assets"]["hitcircleoverlay"]).size, (128, 128))
            self.assertEqual(decode_data_url(hd["assets"]["approachcircle"]).size, (256, 256))
            self.assertEqual(decode_data_url(hd["assets"]["digits"]["7"]).size, (96, 96))

            lite = load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertFalse(lite["is_hd_mode"])
            self.assertEqual(decode_data_url(lite["assets"]["hitcircle"]).size, (64, 64))
            self.assertEqual(decode_data_url(lite["assets"]["hitcircleoverlay"]).size, (64, 64))
            self.assertEqual(decode_data_url(lite["assets"]["approachcircle"]).size, (128, 128))
            self.assertEqual(decode_data_url(lite["assets"]["digits"]["0"]).size, (48, 48))

    def test_digit_meta_reports_1x_logical_size_for_1x_and_2x(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = make_skin(Path(tmp), "Meta")
            # make_skin digits: 1x 48x48 and @2x 96x96 -> logical 48x48 in both modes.
            hd = load_skin_assets(str(skin_dir), prefer_hd=True)
            self.assertEqual(set(hd["digit_meta"].keys()), {str(d) for d in range(10)})
            self.assertEqual(
                hd["digit_meta"]["0"], {"logical_w": 48.0, "logical_h": 48.0, "is_2x": True}
            )
            self.assertIs(hd["digit_meta"]["0"]["is_2x"], True)
            self.assertEqual(decode_data_url(hd["assets"]["digits"]["0"]).size, (96, 96))

            lite = load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertEqual(
                lite["digit_meta"]["0"], {"logical_w": 48.0, "logical_h": 48.0, "is_2x": False}
            )
            self.assertIs(lite["digit_meta"]["0"]["is_2x"], False)
            self.assertEqual(decode_data_url(lite["assets"]["digits"]["0"]).size, (48, 48))
            # Normal and Lite expose the exact same logical sizes.
            self.assertEqual(
                {k: (v["logical_w"], v["logical_h"]) for k, v in hd["digit_meta"].items()},
                {k: (v["logical_w"], v["logical_h"]) for k, v in lite["digit_meta"].items()},
            )

    def test_digit_meta_keeps_original_logical_size_after_lite_downscale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = Path(tmp) / "MetaDownscale"
            skin_dir.mkdir()
            make_png(skin_dir / "hitcircle@2x.png", 256, 256)
            # @2x digit 100x68 -> logical 50x34. Lite downscales 100 -> 96 (68 -> 65),
            # but digit_meta must still report the pre-resize 1x logical size.
            make_png(skin_dir / "default-0@2x.png", 100, 68)
            make_png(skin_dir / "default-1.png", 52, 34)
            lite = load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertEqual(decode_data_url(lite["assets"]["digits"]["0"]).size, (96, 65))
            self.assertEqual(
                lite["digit_meta"]["0"], {"logical_w": 50.0, "logical_h": 34.0, "is_2x": True}
            )
            self.assertEqual(decode_data_url(lite["assets"]["digits"]["1"]).size, (52, 34))
            self.assertEqual(
                lite["digit_meta"]["1"], {"logical_w": 52.0, "logical_h": 34.0, "is_2x": False}
            )
            # Missing digits have no metadata entry.
            self.assertNotIn("3", lite["digit_meta"])
            self.assertNotIn("9", lite["digit_meta"])

            hd = load_skin_assets(str(skin_dir), prefer_hd=True)
            self.assertEqual(decode_data_url(hd["assets"]["digits"]["0"]).size, (100, 68))
            self.assertEqual(
                hd["digit_meta"]["0"], {"logical_w": 50.0, "logical_h": 34.0, "is_2x": True}
            )

    def test_only_large_2x_sprite_is_downscaled_in_lite_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = Path(tmp) / "Large2x"
            skin_dir.mkdir()
            make_png(skin_dir / "hitcircle@2x.png", 512, 512)
            make_png(skin_dir / "approachcircle@2x.png", 512, 512)
            make_png(skin_dir / "default-1@2x.png", 300, 300)
            lite = load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertTrue(lite["is_hd_mode"])
            hitcircle = decode_data_url(lite["assets"]["hitcircle"])
            approach = decode_data_url(lite["assets"]["approachcircle"])
            digit = decode_data_url(lite["assets"]["digits"]["1"])
            self.assertEqual(hitcircle.size, (128, 128))
            self.assertEqual(approach.size, (256, 256))
            self.assertEqual(digit.size, (96, 96))
            self.assertEqual(hitcircle.mode, "RGBA")

            hd = load_skin_assets(str(skin_dir), prefer_hd=True)
            self.assertEqual(decode_data_url(hd["assets"]["hitcircle"]).size, (512, 512))

    def test_missing_or_corrupt_sprites_become_none_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = Path(tmp) / "Partial"
            skin_dir.mkdir()
            make_png(skin_dir / "hitcircle.png", 64, 64)
            make_png(skin_dir / "hitcircleoverlay.png", 64, 64)
            (skin_dir / "approachcircle.png").write_bytes(b"corrupt image bytes")
            for d in range(10):
                if d == 3:
                    (skin_dir / f"default-{d}.png").write_bytes(b"broken digit")
                # Other digits are intentionally absent.
            data = load_skin_assets(str(skin_dir), prefer_hd=True)
            assets = data["assets"]
            self.assertIsNotNone(assets["hitcircle"])
            self.assertIsNotNone(assets["hitcircleoverlay"])
            self.assertIsNone(assets["approachcircle"])
            self.assertEqual(set(assets["digits"].keys()), {str(d) for d in range(10)})
            self.assertTrue(all(value is None for value in assets["digits"].values()))
            self.assertEqual(data["digit_meta"], {})
            self.assertFalse(data["is_hd_mode"])

    def test_custom_prefix_subfolder_is_used_for_digits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skin_dir = make_skin(Path(tmp), "Prefixed", "[Fonts]\nHitCirclePrefix: score\\\\num\n")
            sub = skin_dir / "score"
            sub.mkdir()
            for d in range(10):
                make_png(sub / f"num-{d}.png", 40, 40)
            data = load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertEqual(decode_data_url(data["assets"]["digits"]["5"]).size, (40, 40))
            self.assertEqual(data["ini"]["hitcircle_prefix"], "score/num")

    def test_missing_or_deleted_skin_dir_raises_skin_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "ghost-skin"
            with self.assertRaises(SkinNotFoundError) as ctx:
                load_skin_assets(str(missing), prefer_hd=True)
            self.assertIn("SKIN_NOT_FOUND", str(ctx.exception))
            self.assertEqual(getattr(ctx.exception, "code", ""), "SKIN_NOT_FOUND")

            skin_dir = make_skin(Path(tmp), "Deleted")
            import shutil

            shutil.rmtree(skin_dir)
            with self.assertRaises(SkinNotFoundError) as ctx2:
                load_skin_assets(str(skin_dir), prefer_hd=False)
            self.assertIn("SKIN_NOT_FOUND", str(ctx2.exception))


class SettingsCompatTests(unittest.TestCase):
    def test_old_settings_json_gets_three_new_default_keys(self) -> None:
        old_settings = {
            "language": "vi",
            "appearance_mode": "Light",
            "accent": "cyan",
            "songs_dir": "D:/osu/Songs",
            "show_grid": False,
            "folders": ["Custom"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            storage = Storage(app_dir)
            storage.settings_path.write_text(json.dumps(old_settings), encoding="utf-8")
            loaded = storage.load_settings()
            self.assertEqual(loaded["skins_dir"], "")
            self.assertEqual(loaded["selected_skin"], "")
            self.assertIs(loaded["use_skin_combo_colors"], True)
            self.assertEqual(loaded["language"], "vi")
            self.assertEqual(loaded["appearance_mode"], "Light")
            self.assertEqual(loaded["accent"], "cyan")
            self.assertEqual(loaded["folders"], ["Custom"])
            for key in DEFAULT_SETTINGS:
                self.assertIn(key, loaded)
            # Reading must not rewrite the user's settings file.
            self.assertNotIn("skins_dir", storage.settings_path.read_text(encoding="utf-8"))

    def test_skin_settings_are_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            storage = Storage(app_dir)
            storage.settings_path.write_text(
                json.dumps(
                    {
                        "skins_dir": "  C:/osu/Skins  ",
                        "selected_skin": "  My Skin ",
                        "use_skin_combo_colors": "false",
                    }
                ),
                encoding="utf-8",
            )
            loaded = storage.load_settings()
            self.assertEqual(loaded["skins_dir"], "C:/osu/Skins")
            self.assertEqual(loaded["selected_skin"], "My Skin")
            self.assertIs(loaded["use_skin_combo_colors"], False)

            storage.settings_path.write_text(
                json.dumps({"skins_dir": 123, "selected_skin": None, "use_skin_combo_colors": "0"}),
                encoding="utf-8",
            )
            loaded2 = storage.load_settings()
            self.assertEqual(loaded2["skins_dir"], "")
            self.assertEqual(loaded2["selected_skin"], "")
            self.assertIs(loaded2["use_skin_combo_colors"], False)


class SkinApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.app_dir = self.tmp / "app"
        self.skins_root = self.tmp / "skins"
        self.skins_root.mkdir()
        self.api = Api(app_dir=self.app_dir, resources_dir=ROOT)

    def tearDown(self) -> None:
        self.api.shutdown()
        self._tmp.cleanup()

    def test_get_skins_info_auto_detects_when_setting_is_empty(self) -> None:
        local = self.tmp / "localappdata"
        osu_skins = local / "osu!" / "Skins"
        make_skin(osu_skins, "Auto Skin")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
            with mock.patch.object(skin_loader.sys, "platform", "win32"):
                api2 = Api(app_dir=self.tmp / "app_auto", resources_dir=ROOT)
                try:
                    res = api2.get_skins_info({})
                    boot_settings = api2.get_bootstrap({})["data"]["settings"]
                finally:
                    api2.shutdown()
        self.assertTrue(res["ok"], res)
        info = res["data"]
        self.assertTrue(info["auto_detected"])
        self.assertEqual(os.path.normcase(info["skins_dir"]), os.path.normcase(str(osu_skins)))
        self.assertEqual([s["name"] for s in info["skins"]], ["Auto Skin"])
        self.assertEqual(os.path.normcase(boot_settings["skins_dir"]), os.path.normcase(str(osu_skins)))
        self.assertEqual(boot_settings["selected_skin"], "")
        self.assertIs(boot_settings["use_skin_combo_colors"], True)

    def test_pick_skins_dir_uses_folder_dialog_saves_and_scans(self) -> None:
        make_skin(self.skins_root, "Picked Skin", "[General]\nHitCircleOverlayAboveNumber: 0\n")
        window = FakeWindow(dialog_result=str(self.skins_root))
        self.api.set_window(window)
        res = self.api.pick_skins_dir({})
        self.assertTrue(res["ok"], res)
        import webview

        self.assertEqual(len(window.dialog_calls), 1)
        self.assertEqual(window.dialog_calls[0]["dialog_type"], webview.FOLDER_DIALOG)
        info = res["data"]
        self.assertEqual(info["skins_dir"], os.path.abspath(str(self.skins_root)))
        self.assertFalse(info["auto_detected"])
        self.assertEqual([s["name"] for s in info["skins"]], ["Picked Skin"])
        self.assertEqual(self.api.settings["skins_dir"], os.path.abspath(str(self.skins_root)))
        saved = json.loads((self.app_dir / "data" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["skins_dir"], os.path.abspath(str(self.skins_root)))

    def test_pick_skins_dir_cancel_keeps_previous_dir(self) -> None:
        self.api.settings["skins_dir"] = str(self.skins_root)
        window = FakeWindow(dialog_result=None)
        self.api.set_window(window)
        res = self.api.pick_skins_dir({})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["data"]["skins_dir"], str(self.skins_root))
        self.assertEqual(res["data"]["skins"], [])

    def test_rescan_skins_uses_explicit_and_saved_dirs(self) -> None:
        make_skin(self.skins_root, "Rescan Me")
        res = self.api.rescan_skins({"skins_dir": str(self.skins_root)})
        self.assertTrue(res["ok"], res)
        self.assertEqual([s["name"] for s in res["data"]["skins"]], ["Rescan Me"])
        self.assertEqual(self.api.settings["skins_dir"], os.path.abspath(str(self.skins_root)))
        make_skin(self.skins_root, "Second Skin")
        res2 = self.api.rescan_skins({})
        self.assertTrue(res2["ok"], res2)
        self.assertEqual([s["name"] for s in res2["data"]["skins"]], ["Rescan Me", "Second Skin"])

    def test_load_skin_empty_name_returns_none_data(self) -> None:
        res = self.api.load_skin({"skin_name": "", "prefer_hd": True})
        self.assertEqual(res, {"ok": True, "data": None})

    def test_load_skin_missing_returns_skin_not_found_envelope(self) -> None:
        self.api.settings["skins_dir"] = str(self.skins_root)
        res = self.api.load_skin({"skin_name": "Không Tồn Tại", "prefer_hd": True})
        self.assertIs(res["ok"], False)
        self.assertEqual(res["error"], "SKIN_NOT_FOUND")
        self.assertTrue(isinstance(res.get("message"), str) and res["message"].strip())
        self.assertNotIn("Không", res["message"])  # ASCII-only log/error text

    def test_load_skin_success_returns_assets_and_respects_prefer_hd(self) -> None:
        make_skin(self.skins_root, "Api Skin", "[Fonts]\nHitCirclePrefix: default\n")
        self.api.settings["skins_dir"] = str(self.skins_root)
        hd = self.api.load_skin({"skin_name": "Api Skin", "prefer_hd": True})
        self.assertTrue(hd["ok"], hd)
        self.assertEqual(hd["data"]["name"], "Api Skin")
        self.assertTrue(hd["data"]["is_hd_mode"])
        self.assertEqual(decode_data_url(hd["data"]["assets"]["hitcircle"]).size, (128, 128))
        self.assertEqual(
            hd["data"]["digit_meta"]["0"], {"logical_w": 48.0, "logical_h": 48.0, "is_2x": True}
        )

        lite = self.api.load_skin({"skin_name": "api skin", "prefer_hd": False})
        self.assertTrue(lite["ok"], lite)
        self.assertFalse(lite["data"]["is_hd_mode"])
        self.assertEqual(decode_data_url(lite["data"]["assets"]["hitcircle"]).size, (64, 64))
        self.assertEqual(
            lite["data"]["digit_meta"]["0"], {"logical_w": 48.0, "logical_h": 48.0, "is_2x": False}
        )

    def test_load_skin_deleted_folder_after_listing_falls_back_to_not_found(self) -> None:
        skin_dir = make_skin(self.skins_root, "Vanishing")
        self.api.settings["skins_dir"] = str(self.skins_root)
        import shutil

        shutil.rmtree(skin_dir)
        res = self.api.load_skin({"skin_name": "Vanishing", "prefer_hd": True})
        self.assertIs(res["ok"], False)
        self.assertEqual(res["error"], "SKIN_NOT_FOUND")
        self.assertTrue(res.get("message"))

    def test_save_settings_roundtrips_skin_keys(self) -> None:
        current = self.api.get_bootstrap({})["data"]["settings"]
        current["skins_dir"] = str(self.skins_root)
        current["selected_skin"] = "Api Skin"
        current["use_skin_combo_colors"] = False
        res = self.api.save_settings({"settings": current})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["data"]["skins_dir"], str(self.skins_root))
        self.assertEqual(res["data"]["selected_skin"], "Api Skin")
        self.assertIs(res["data"]["use_skin_combo_colors"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
