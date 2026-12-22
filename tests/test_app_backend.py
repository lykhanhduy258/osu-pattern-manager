"""Headless backend tests for osu! Pattern Manager (temp dirs, no GUI, no dialogs).

Run from the project root:
    python tests\\test_app_backend.py
    python -m unittest tests.test_app_backend -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_backend.api import Api  # noqa: E402
from app_backend.exporter import import_json_file  # noqa: E402
from app_backend.osu_parser import (  # noqa: E402
    analyze_pattern,
    compute_pattern_hash,
    detect_overlaps,
    inject_into_osu_content,
    parse_hit_objects,
    parse_osu_file,
    serialize_hit_objects,
    transform_hit_objects,
)
from app_backend.storage import DEFAULT_SETTINGS, Storage  # noqa: E402
from app_backend.system_info import detect_low_spec_system  # noqa: E402

SAMPLE_HIT_OBJECTS = "\n".join(
    [
        "100,100,1000,5,0,0:0:0:0:",
        "200,150,1333,1,0,0:0:0:0:",
        "150,150,1666,2,0,B|250:150|250:250,1,140",
        "300,200,2666,8,0,3266",
    ]
)

SAMPLE_OSU = """osu file format v14

[General]
AudioFilename: audio.mp3
Mode: 0

[Metadata]
Title:Test Song
Artist:Test Artist
Creator:Mapper
Version:Insane
BeatmapID:123

[Difficulty]
CircleSize:4
SliderMultiplier:1.4

[TimingPoints]
1000,333.333333333333,4,2,0,100,1,0

[HitObjects]
100,100,1000,5,0,0:0:0:0:
200,150,1333,1,0,0:0:0:0:
150,150,1666,2,0,B|250:150|250:250,1,140
300,200,2666,8,0,3266
"""


def ok_data(response: dict) -> object:
    assert response.get("ok") is True, f"Expected ok envelope, got: {response}"
    assert "data" in response
    return response["data"]


class SystemInfoTests(unittest.TestCase):
    def test_detect_low_spec_shape(self) -> None:
        info = detect_low_spec_system()
        self.assertIsInstance(info, dict)
        self.assertIn("is_low_spec", info)
        self.assertIn("cpu_threads", info)
        self.assertIn("ram_gb", info)
        self.assertIsInstance(info["is_low_spec"], bool)
        self.assertIsInstance(info["cpu_threads"], int)
        self.assertGreater(info["cpu_threads"], 0)
        self.assertTrue(info["ram_gb"] is None or isinstance(info["ram_gb"], float))
        json.dumps(info)


class SettingsMergeTests(unittest.TestCase):
    def _write_old_settings(self, tmp: Path, payload: dict) -> None:
        (tmp / "data").mkdir(parents=True, exist_ok=True)
        (tmp / "data" / "settings.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_old_settings_get_new_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            # Legacy v2 settings: no accent/accent_custom_hex/smooth_transitions/performance_mode.
            self._write_old_settings(
                tmp,
                {
                    "language": "en",
                    "appearance_mode": "Light",
                    "songs_dir": "D:/osu/Songs",
                    "folders": ["Mine"],
                    "sound_volume": 0.5,
                },
            )
            settings = Storage(tmp).load_settings()
            self.assertEqual(settings["language"], "en")
            self.assertEqual(settings["appearance_mode"], "Light")
            self.assertEqual(settings["songs_dir"], "D:/osu/Songs")
            self.assertEqual(settings["folders"], ["Mine"])
            # New keys merged from defaults.
            self.assertEqual(settings["accent"], "pink")
            self.assertEqual(settings["accent_custom_hex"], "")
            self.assertEqual(settings["performance_mode"], "auto")
            self.assertIs(settings["smooth_transitions"], True)
            for key in DEFAULT_SETTINGS:
                self.assertIn(key, settings)

    def test_invalid_new_values_are_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases = [
                ({"accent": "custom", "accent_custom_hex": "not-a-color"}, "pink", ""),
                ({"accent": "custom", "accent_custom_hex": "#22c"}, "custom", "#2222CC"),
                ({"accent": "custom", "accent_custom_hex": "22c55e"}, "pink", ""),
                ({"accent": "purple", "accent_custom_hex": "#22C55E"}, "purple", "#22C55E"),
                ({"accent": "cyan", "accent_custom_hex": "#F59E0B"}, "cyan", "#F59E0B"),
            ]
            for payload, expected_accent, expected_hex in cases:
                with self.subTest(payload=payload):
                    self._write_old_settings(tmp, payload)
                    settings = Storage(tmp).load_settings()
                    self.assertEqual(settings["accent"], expected_accent)
                    self.assertEqual(settings["accent_custom_hex"], expected_hex)

            self._write_old_settings(tmp, {"performance_mode": "turbo"})
            self.assertEqual(Storage(tmp).load_settings()["performance_mode"], "auto")
            self._write_old_settings(tmp, {"performance_mode": "lite", "smooth_transitions": False})
            loaded = Storage(tmp).load_settings()
            self.assertEqual(loaded["performance_mode"], "lite")
            self.assertIs(loaded["smooth_transitions"], False)

    def test_defaults_when_no_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            loaded = Storage(Path(tmpdir)).load_settings()
            self.assertEqual(loaded["accent"], "pink")
            self.assertEqual(loaded["performance_mode"], "auto")
            self.assertIs(loaded["smooth_transitions"], True)
            self.assertTrue((Path(tmpdir) / "data" / "images").is_dir())


class OsuParserTests(unittest.TestCase):
    def test_parse_hit_objects_and_serialize(self) -> None:
        objects, errors = parse_hit_objects(SAMPLE_HIT_OBJECTS)
        self.assertEqual(errors, [])
        kinds = [o.kind for o in objects]
        self.assertEqual(kinds, ["circle", "circle", "slider", "spinner"])
        self.assertTrue(objects[0].is_new_combo)
        self.assertEqual(serialize_hit_objects(objects), SAMPLE_HIT_OBJECTS)

        bad_objects, bad_errors = parse_hit_objects("1,2,3\nfoo,bar,1,1,0\n100,100,500,1,0,0:0:0:0:")
        self.assertEqual(len(bad_objects), 1)
        self.assertEqual(len(bad_errors), 2)

    def test_parse_osu_file(self) -> None:
        meta = parse_osu_file(SAMPLE_OSU)
        self.assertEqual(meta["title"], "Test Song")
        self.assertEqual(meta["artist"], "Test Artist")
        self.assertEqual(meta["creator"], "Mapper")
        self.assertEqual(meta["version"], "Insane")
        self.assertEqual(meta["object_count"], 4)
        self.assertEqual(meta["start_ms"], 1000)
        self.assertAlmostEqual(meta["bpm"], 180.0, places=2)
        self.assertAlmostEqual(meta["cs"], 4.0)
        self.assertEqual(meta["errors"], [])
        self.assertIn("Test Artist - Test Song [Insane] (Mapper)", meta["source_map"])

        with self.assertRaises(ValueError):
            parse_osu_file("[Metadata]\nTitle:No Objects\n")

    def test_analysis_and_hash(self) -> None:
        stats = analyze_pattern(SAMPLE_HIT_OBJECTS, bpm=180)
        self.assertEqual(stats["count"], 4)
        self.assertEqual(stats["circles"], 2)
        self.assertEqual(stats["sliders"], 1)
        self.assertEqual(stats["spinners"], 1)
        self.assertEqual(stats["errors"], [])
        self.assertTrue(stats["fingerprint"])
        self.assertEqual(stats["fingerprint"], compute_pattern_hash(SAMPLE_HIT_OBJECTS))
        self.assertIsInstance(stats["suggested_tags"], list)

    def test_transform_flip_shift_and_offset(self) -> None:
        raw = "100,100,1000,1,0,0:0:0:0:\n300,200,1500,1,0,0:0:0:0:"
        transformed, warnings = transform_hit_objects(
            raw,
            flip_h=True,
            shift_x=10,
            target_offset=5000,
            target_bpm=180,
            source_bpm=180,
        )
        self.assertEqual(warnings, [])
        objs, errors = parse_hit_objects(transformed)
        self.assertEqual(errors, [])
        self.assertEqual(objs[0].time, 5000)  # first object lands on target_offset
        self.assertEqual(objs[1].time, 5500)
        # x -> 512 - x + 10
        self.assertEqual(objs[0].x, 422)
        self.assertEqual(objs[1].x, 222)

    def test_overlap_detection_and_injection(self) -> None:
        issues = detect_overlaps(SAMPLE_OSU, "100,100,1333,1,0,0:0:0:0:")
        self.assertTrue(issues)
        self.assertEqual(issues[0]["severity"], "error")
        self.assertEqual(issues[0]["time"], 1333)

        injected, count = inject_into_osu_content(
            SAMPLE_OSU,
            "400,300,9000,1,0,0:0:0:0:",
            replace_range=False,
        )
        self.assertEqual(count, 1)
        self.assertIn("400,300,9000,1,0,0:0:0:0:", injected)
        meta = parse_osu_file(injected)
        self.assertEqual(meta["object_count"], 5)


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)

    def tearDown(self) -> None:
        self.api.shutdown()
        self._tmp.cleanup()

    def test_bootstrap_and_settings_roundtrip(self) -> None:
        boot = ok_data(self.api.get_bootstrap({}))
        self.assertIn("settings", boot)
        self.assertIn("locales", boot)
        self.assertIn("system_info", boot)
        self.assertIn("presets", boot)
        self.assertEqual(boot["patterns"], [])
        self.assertGreaterEqual(len(boot["presets"]), 14)

        updated = dict(boot["settings"])
        updated.update(
            {
                "language": "en",
                "appearance_mode": "Light",
                "accent": "custom",
                "accent_custom_hex": "#22C55E",
                "performance_mode": "lite",
                "smooth_transitions": False,
            }
        )
        saved = ok_data(self.api.save_settings({"settings": updated}))
        self.assertEqual(saved["accent"], "custom")
        self.assertEqual(saved["accent_custom_hex"], "#22C55E")
        self.assertEqual(saved["performance_mode"], "lite")
        self.assertIs(saved["smooth_transitions"], False)
        # Persisted on disk and re-read through bootstrap.
        disk = json.loads((self.tmp / "data" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(disk["language"], "en")
        boot2 = ok_data(self.api.get_bootstrap({}))
        self.assertEqual(boot2["settings"]["accent"], "custom")

    def test_pattern_crud_and_save(self) -> None:
        created = ok_data(
            self.api.create_pattern(
                {
                    "title": "Unit Pattern",
                    "hit_objects": SAMPLE_HIT_OBJECTS,
                    "bpm": 180,
                    "cs": 4,
                    "tags": ["unit"],
                    "folder": "Tests",
                }
            )
        )
        pattern = created["pattern"]
        self.assertEqual(pattern["title"], "Unit Pattern")
        self.assertEqual(created["duplicate_of"], "")
        self.assertEqual(len(created["patterns"]), 1)

        dup_create = ok_data(
            self.api.create_pattern({"title": "Copycat", "hit_objects": SAMPLE_HIT_OBJECTS})
        )
        self.assertEqual(dup_create["duplicate_of"], "Unit Pattern")

        duplicated = ok_data(self.api.duplicate_pattern({"id": pattern["id"]}))
        self.assertIn("(Copy)", duplicated["pattern"]["title"])
        self.assertEqual(len(duplicated["patterns"]), 3)

        patterns = duplicated["patterns"]
        patterns[0]["notes"] = "edited note"
        saved = ok_data(self.api.save_patterns({"patterns": patterns}))
        self.assertEqual(saved[0]["notes"], "edited note")

        deleted = ok_data(self.api.delete_pattern({"id": duplicated["pattern"]["id"]}))
        self.assertEqual(deleted["deleted_id"], duplicated["pattern"]["id"])
        self.assertEqual(len(deleted["patterns"]), 2)

        missing = self.api.delete_pattern({"id": "does_not_exist"})
        self.assertFalse(missing["ok"])
        self.assertIn("error", missing)

    def test_analyze_and_transform_endpoints(self) -> None:
        stats = ok_data(self.api.analyze_pattern({"hit_objects": SAMPLE_HIT_OBJECTS, "bpm": 180}))
        self.assertEqual(stats["count"], 4)

        result = ok_data(
            self.api.apply_transform(
                {
                    "hit_objects": SAMPLE_HIT_OBJECTS,
                    "flip_h": True,
                    "shift_y": 5,
                    "target_offset": 1000,
                    "rotate_deg": 0,
                    "scale_spatial": 1,
                    "bbox_clamp": True,
                    "preserve_slider_shape": True,
                }
            )
        )
        self.assertTrue(result["hit_objects"])
        objs, errors = parse_hit_objects(result["hit_objects"])
        self.assertEqual(errors, [])
        self.assertEqual(len(objs), 4)

    def test_presets_and_import_export_roundtrip(self) -> None:
        presets = ok_data(self.api.list_presets({}))
        self.assertGreaterEqual(len(presets), 14)
        seeded = ok_data(self.api.seed_presets({"ids": [presets[0]["id"], presets[1]["id"]]}))
        self.assertEqual(seeded["added"], 2)
        for rec in seeded["patterns"]:
            self.assertIn("folder", rec)
        seeded_again = ok_data(self.api.seed_presets({"ids": [presets[0]["id"]]}))
        self.assertEqual(seeded_again["added"], 0)

        # Export JSON then import into a fresh instance (duplicate skipped, new added).
        json_out = self.tmp / "export.json"
        exported = ok_data(
            self.api.export_patterns(
                {"format": "json", "output_path": str(json_out), "patterns": seeded["patterns"]}
            )
        )
        self.assertEqual(exported["count"], 2)
        self.assertTrue(json_out.is_file())
        self.assertEqual(len(import_json_file(str(json_out))), 2)

        for fmt, suffix in (("html", ".html"), ("txt", ".txt"), ("osupack", ".osupack")):
            out = self.tmp / f"export{suffix}"
            data = ok_data(
                self.api.export_patterns(
                    {
                        "format": fmt,
                        "output_path": str(out),
                        "patterns": seeded["patterns"],
                        "title": "Unit Export",
                    }
                )
            )
            self.assertTrue(out.is_file(), f"missing {fmt} export")
            self.assertEqual(data["count"], 2)
            self.assertGreater(out.stat().st_size, 0)

        html_out = self.tmp / "export_html_wrapper.html"
        ok_data(
            self.api.export_html(
                {
                    "output_path": str(html_out),
                    "patterns": seeded["patterns"][:1],
                    "title": "Wrapper",
                }
            )
        )
        self.assertIn("Wrapper", html_out.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as other_dir:
            other = Api(app_dir=Path(other_dir), resources_dir=ROOT)
            imported = ok_data(
                other.import_patterns({"kind": "json", "path": str(json_out), "skip_duplicates": True})
            )
            self.assertEqual(imported["added"], 2)
            self.assertEqual(imported["skipped"], 0)
            again = ok_data(
                other.import_patterns({"kind": "json", "path": str(json_out), "skip_duplicates": True})
            )
            self.assertEqual(again["added"], 0)
            self.assertEqual(again["skipped"], 2)

            pack_out = self.tmp / "export.osupack"
            imported_pack = ok_data(
                other.import_patterns(
                    {"kind": "osupack", "path": str(pack_out), "skip_duplicates": False}
                )
            )
            self.assertEqual(imported_pack["added"], 2)

    def test_osu_loading_extract_overlap_and_inject(self) -> None:
        osu_path = self.tmp / "test.osu"
        osu_path.write_text(SAMPLE_OSU, encoding="utf-8")

        meta = ok_data(self.api.load_osu_file({"path": str(osu_path)}))
        self.assertEqual(meta["object_count"], 4)
        self.assertEqual(meta["path"], str(osu_path))
        # Original CRLF/LF line endings are preserved in loaded content.
        self.assertEqual(meta["content"].replace("\r\n", "\n"), SAMPLE_OSU)

        extracted = ok_data(
            self.api.extract_range({"content": meta["content"], "start_ms": 1300, "end_ms": 2000})
        )
        self.assertEqual(extracted["count"], 2)
        self.assertNotIn("100,100,1000", extracted["hit_objects"])

        clip = ok_data(
            self.api.extract_clipboard(
                {"content": meta["content"], "editor_text": "00:01:333 (2,3) - "}
            )
        )
        self.assertEqual(clip["count"], 2)
        self.assertAlmostEqual(clip["bpm"], 180.0, places=2)
        self.assertEqual(clip["source_map"], meta["source_map"])

        overlap = ok_data(
            self.api.check_overlaps(
                {"content": meta["content"], "hit_objects": "100,100,1333,1,0,0:0:0:0:"}
            )
        )
        self.assertTrue(overlap["issues"])
        self.assertIn(1333, overlap["times"])

        # Inject to a copy (non-destructive output_path)
        copy_path = self.tmp / "patched.osu"
        injected = ok_data(
            self.api.inject_to_beatmap(
                {
                    "output_path": str(copy_path),
                    "content": meta["content"],
                    "hit_objects": "400,300,9000,1,0,0:0:0:0:",
                    "replace_range": False,
                }
            )
        )
        self.assertEqual(injected["inserted_count"], 1)
        self.assertTrue(copy_path.is_file())
        self.assertEqual(parse_osu_file(copy_path.read_text(encoding="utf-8"))["object_count"], 5)

        # Inject directly to disk with backup + replace_range over a time span.
        direct = ok_data(
            self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "10,10,1000,1,0,0:0:0:0:\n20,20,1500,1,0,0:0:0:0:",
                    "replace_range": True,
                }
            )
        )
        self.assertEqual(direct["inserted_count"], 2)
        self.assertTrue(direct["backup_path"])
        self.assertTrue(Path(direct["backup_path"]).is_file())
        patched_meta = parse_osu_file(osu_path.read_text(encoding="utf-8"))
        self.assertIn("10,10,1000,1,0,0:0:0:0:", patched_meta["hit_objects"])

    def test_error_envelope_on_bad_input(self) -> None:
        shaped = self.api.apply_transform({"hit_objects": "", "rotate_deg": 0})
        self.assertTrue(shaped["ok"])
        self.assertEqual(shaped["data"]["hit_objects"], "")

        bad = self.api.load_osu_file({"path": str(self.tmp / "missing.osu")})
        self.assertFalse(bad["ok"])
        self.assertTrue(bad["error"])

    def test_clipboard_watch_toggle(self) -> None:
        enabled = ok_data(self.api.set_clipboard_watch({"enabled": True}))
        self.assertTrue(enabled)
        self.assertTrue(self.api.settings["auto_watch_clipboard"])
        disabled = ok_data(self.api.set_clipboard_watch({"enabled": False}))
        self.assertFalse(disabled)
        self.assertFalse(self.api.settings["auto_watch_clipboard"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
