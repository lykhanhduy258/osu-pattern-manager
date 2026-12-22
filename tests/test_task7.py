"""Task 7 headless acceptance tests for osu! Pattern Manager (temp dirs only).

Run from the project root:
    python tests\\test_task7.py
    python -m unittest tests.test_task7 -v

Nothing in this file touches the real project ``data/`` folder (a few tests
only READ ``data/patterns.json`` / ``data/settings.json`` to report on their
encoding status), real clipboard contents, GUI windows, or external processes.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_backend import logger as app_logger  # noqa: E402
from app_backend.api import Api  # noqa: E402
from app_backend.clipboard_watcher import ClipboardWatcher  # noqa: E402
from app_backend.osu_parser import (  # noqa: E402
    format_osu_timestamp,
    inject_pattern_at_timestamp,
    parse_osu_timestamp,
    preview_inject_at_timestamp,
    shift_hit_objects,
)
from app_backend.storage import DEFAULT_SETTINGS, Storage  # noqa: E402

EXCLUDED_DIRS = {"node_modules", "dist", "ui_legacy", ".git", "__pycache__"}
SOURCE_EXTS = {".py", ".ts", ".tsx", ".json", ".html"}

# A question mark glued between word characters is never valid in source code
# or Vietnamese text (JS ternaries use " ? " / "?:", nullish coalescing uses
# "??", optional chaining uses "?.", URL query strings have non-word chars
# before the "?"). This catches corrupted Vietnamese syllables with '?'.
ABNORMAL_QMARK_RE = re.compile(r"\w\?\w")


def ok_data(response: dict[str, Any]) -> Any:
    assert response.get("ok") is True, f"Expected ok envelope, got: {response}"
    return response["data"]


def err_message(response: dict[str, Any]) -> str:
    assert response.get("ok") is False, f"Expected error envelope, got: {response}"
    message = str(response.get("error") or "")
    assert message, f"Error envelope without message: {response}"
    return message


def iter_source_files() -> list[tuple[Path, Path]]:
    """All app source files (excludes node_modules/, dist/, ui_legacy/, patterns.json)."""
    out: list[tuple[Path, Path]] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SOURCE_EXTS:
            continue
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if rel == Path("data") / "patterns.json":
            continue
        # Lockfiles contain package metadata / URLs (valid "?" query strings),
        # not app text; they are not part of the Vietnamese source scan.
        if path.name == "package-lock.json":
            continue
        out.append((path, rel))
    return out


def read_utf8(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def osu_document(hit_lines: list[str], newline: str = "\r\n", trailing: bool = True) -> str:
    head = [
        "osu file format v14",
        "",
        "[General]",
        "AudioFilename: audio.mp3",
        "",
        "[Metadata]",
        "Title:Bài Hát Tiếng Việt",
        "Artist:Nghệ Sĩ",
        "",
        "[Difficulty]",
        "CircleSize:4",
        "",
        "[HitObjects]",
    ]
    text = newline.join(head + hit_lines)
    return text + newline if trailing else text


SAMPLE_OSU = osu_document(
    [
        "64,192,1000,1,0,0:0:0:0:",
        "128,192,5200,1,0,0:0:0:0:",
        "160,192,5300,1,0,0:0:0:0:",
        "192,192,6000,1,0,0:0:0:0:",
        "256,192,9000,1,0,0:0:0:0:",
    ]
)

SAMPLE_PATTERN = "\n".join(
    [
        "64,192,100,1,0,0:0:0:0:",
        "192,192,100,1,0,0:0:0:0:",
        "320,192,600,5,0,0:0:0:0:",
    ]
)


def hit_rows(text: str) -> list[tuple[int, list[str]]]:
    rows: list[tuple[int, list[str]]] = []
    in_section = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped.lower() == "[hitobjects]"
            continue
        if not in_section or not stripped or stripped.startswith("//"):
            continue
        parts = [p.strip() for p in stripped.split(",")]
        rows.append((int(parts[2]), parts))
    return rows


class FakeWindow:
    def __init__(
        self,
        dialog_result: Any = None,
        dialog_error: BaseException | None = None,
        evaluate_error: BaseException | None = None,
    ) -> None:
        self.dialog_result = dialog_result
        self.dialog_error = dialog_error
        self.evaluate_error = evaluate_error
        self.dialog_calls: list[dict[str, Any]] = []
        self.js_calls: list[str] = []

    def create_file_dialog(self, dialog_type: int, **kwargs: Any) -> Any:
        self.dialog_calls.append({"dialog_type": dialog_type, "kwargs": kwargs})
        if self.dialog_error is not None:
            raise self.dialog_error
        return self.dialog_result

    def evaluate_js(self, script: str) -> Any:
        self.js_calls.append(script)
        if self.evaluate_error is not None:
            raise self.evaluate_error
        return None


class RejectOnceWindow(FakeWindow):
    """Mimics a dialog backend that rejects a valid-looking filter on first use."""

    def __init__(self, bad_marker: str, dialog_result: Any = None) -> None:
        super().__init__(dialog_result=dialog_result)
        self.bad_marker = bad_marker

    def create_file_dialog(self, dialog_type: int, **kwargs: Any) -> Any:
        self.dialog_calls.append({"dialog_type": dialog_type, "kwargs": kwargs})
        filters = tuple(kwargs.get("file_types") or ())
        if len(self.dialog_calls) == 1 and any(self.bad_marker in f for f in filters):
            raise ValueError(f"not a valid file filter: {filters}")
        return self.dialog_result


# ---------------------------------------------------------------------------
# 1. Source scans & real-data read-only report
# ---------------------------------------------------------------------------


class SourceScanTests(unittest.TestCase):
    def test_no_abnormal_vietnamese_question_marks_in_sources(self) -> None:
        problems: list[str] = []
        scanned = 0
        for path, rel in iter_source_files():
            text = read_utf8(path)
            scanned += 1
            if "\ufffd" in text:
                problems.append(f"{rel}: contains U+FFFD replacement character")
            for lineno, line in enumerate(text.splitlines(), start=1):
                if ABNORMAL_QMARK_RE.search(line):
                    problems.append(f"{rel}:{lineno}: {line.strip()[:140]}")
        self.assertGreater(scanned, 20, "source scan found suspiciously few files")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_locale_catalogs_have_clean_vietnamese_and_required_keys(self) -> None:
        for name in ("vi.json", "en.json"):
            catalog = json.loads(read_utf8(ROOT / "locales" / name))
            self.assertIn("export_inject.export_btn", catalog)
            self.assertIn("clipboard.use_timestamp", catalog)
            self.assertIn("tab.export_inject", catalog)
            for key, value in catalog.items():
                if not isinstance(value, str):
                    continue
                self.assertNotIn("\ufffd", value, f"{name}:{key}")
                self.assertIsNone(
                    re.search(r"\?\S", value),
                    f"{name}:{key} has an abnormal '?': {value!r}",
                )
        vi = json.loads(read_utf8(ROOT / "locales" / "vi.json"))
        self.assertEqual(
            vi["export_inject.reminder"],
            "Trong osu! Editor, hãy nhấn Ctrl+Shift+L hoặc đóng không lưu rồi mở lại "
            "để thấy pattern (đừng nhấn Ctrl+S trước khi tải lại).",
        )
        self.assertEqual(vi["clipboard.use_timestamp"], "Dùng timestamp này")
        self.assertEqual(vi["export_inject.export_btn"], "Xuất / Tiêm vào .osu")
        self.assertEqual(vi["export_inject.undo_btn"], "Hoàn tác lần tiêm gần nhất")
        self.assertEqual(vi["tab.export_inject"], "Xuất / Tiêm .osu")

    def test_text_open_calls_have_explicit_encoding_and_json_is_utf8(self) -> None:
        violations: list[str] = []
        py_files = [ROOT / "main.py"]
        py_files += sorted((ROOT / "app_backend").glob("*.py"))
        py_files += sorted((ROOT / "scripts").glob("*.py"))
        for path in py_files:
            rel = path.relative_to(ROOT)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                fname = ""
                is_text_open = False
                if isinstance(func, ast.Name) and func.id == "open":
                    fname = "open"
                    is_text_open = True
                elif (
                    isinstance(func, ast.Attribute)
                    and func.attr == "open"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "io"
                ):
                    fname = "io.open"
                    is_text_open = True
                elif isinstance(func, ast.Attribute) and func.attr in ("read_text", "write_text", "fdopen"):
                    fname = func.attr
                    is_text_open = True

                if is_text_open:
                    keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
                    mode = ""
                    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                        mode = str(node.args[1].value)
                    mode_kw = keywords.get("mode")
                    if isinstance(mode_kw, ast.Constant):
                        mode = str(mode_kw.value)
                    if "b" not in mode and "encoding" not in keywords:
                        violations.append(f"{rel}:{node.lineno}: {fname}() missing encoding=")

                if isinstance(func, ast.Attribute) and func.attr in ("dump", "dumps"):
                    keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
                    ensure = keywords.get("ensure_ascii")
                    if not (isinstance(ensure, ast.Constant) and ensure.value is False):
                        violations.append(
                            f"{rel}:{node.lineno}: json.{func.attr}() missing ensure_ascii=False"
                        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_real_user_data_files_read_only_report(self) -> None:
        """READ ONLY: report UTF-8 health of real data files; never modify them."""
        for name in ("patterns.json", "settings.json"):
            path = ROOT / "data" / name
            if not path.is_file():
                print(f"[report] data/{name}: missing")
                continue
            before = path.stat()
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
                decoded_ok = True
            except UnicodeDecodeError as exc:
                decoded_ok = False
                text = ""
                print(f"[report] data/{name}: UTF-8 decode FAILED: {exc}")
            if decoded_ok:
                try:
                    json.loads(text)
                    json_ok = True
                except Exception as exc:  # noqa: BLE001
                    json_ok = False
                    print(f"[report] data/{name}: JSON parse FAILED: {exc}")
                print(
                    f"[report] data/{name}: bytes={len(raw)} utf8=True json={json_ok} "
                    f"u_fffd={text.count(chr(0xFFFD))} qmark={text.count('?')}"
                )
                self.assertTrue(json_ok, f"real data/{name} is not valid JSON")
                self.assertNotIn("\ufffd", text, f"real data/{name} contains U+FFFD")
                self.assertIsNone(ABNORMAL_QMARK_RE.search(text))
            after = path.stat()
            self.assertEqual(before.st_size, after.st_size)
            self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)

    def test_frontend_no_invalid_exclamation_file_filters(self) -> None:
        for rel in (
            Path("frontend") / "src" / "App.tsx",
            Path("frontend") / "src" / "components" / "inspector" / "InjectTab.tsx",
            Path("frontend") / "src" / "components" / "inspector" / "ExportInjectTab.tsx",
        ):
            text = read_utf8(ROOT / rel)
            self.assertNotIn("osu! Beatmap (*.osu)", text, str(rel))
            self.assertNotIn("osu! Pattern Pack", text, str(rel))
        self.assertTrue(
            (ROOT / "frontend" / "src" / "components" / "inspector" / "ExportInjectTab.tsx").is_file()
        )
        html = read_utf8(ROOT / "frontend" / "index.html")
        head_start = html.lower().index("<head>")
        after_head = html[head_start + len("<head>") :].lstrip()
        self.assertTrue(
            after_head.startswith('<meta charset="UTF-8" />'),
            f"UTF-8 meta must be first in <head>, found: {after_head[:60]!r}",
        )
        css = read_utf8(ROOT / "frontend" / "src" / "index.css")
        self.assertIn('"Segoe UI", "Inter", system-ui, -apple-system, sans-serif', css)


# ---------------------------------------------------------------------------
# 2. pywebview filter validation & native dialog fallback
# ---------------------------------------------------------------------------


class FileTypesAndDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)
        self.log_file = self.tmp / "data" / "app.log"

    def tearDown(self) -> None:
        app_logger.shutdown_logging()
        try:
            self.api.shutdown()
        finally:
            self._tmp.cleanup()

    def test_pywebview_parse_file_type_accepts_new_and_fallback_filters(self) -> None:
        from webview.util import parse_file_type

        new_types = ("osu Beatmap (*.osu)", "All files (*.*)")
        for file_type in new_types:
            parsed = parse_file_type(file_type)
            self.assertEqual(len(parsed), 2)
            self.assertTrue(parsed[1])
        self.assertEqual(parse_file_type("osu Beatmap (*.osu)"), ("osu Beatmap", "*.osu"))
        self.assertEqual(parse_file_type(new_types[1]), ("All files", "*.*"))
        fallback = ("All files (*.*)",)
        self.assertEqual(tuple(parse_file_type(f) for f in fallback), (("All files", "*.*"),))
        with self.assertRaises(ValueError):
            parse_file_type("osu! Beatmap (*.osu)")

    def test_pick_osu_file_uses_valid_filters_directory_and_surfaces_errors(self) -> None:
        import webview

        songs = self.tmp / "Songs Nhạc Việt"
        songs.mkdir()
        self.api.settings["songs_dir"] = str(songs)

        win = FakeWindow(dialog_result=None)
        self.api.set_window(win)
        self.assertIsNone(ok_data(self.api.pick_osu_file({})))
        call = win.dialog_calls[0]
        self.assertEqual(call["dialog_type"], webview.OPEN_DIALOG)
        self.assertEqual(call["kwargs"]["file_types"], ("osu Beatmap (*.osu)", "All files (*.*)"))
        self.assertIs(call["kwargs"]["allow_multiple"], False)
        self.assertEqual(call["kwargs"]["directory"], str(songs))

        # Saved songs_dir no longer exists -> directory must fall back to "".
        self.api.settings["songs_dir"] = str(self.tmp / "gone_songs_dir")
        win2 = FakeWindow(dialog_result=None)
        self.api.set_window(win2)
        self.assertIsNone(ok_data(self.api.pick_osu_file({})))
        self.assertEqual(win2.dialog_calls[0]["kwargs"]["directory"], "")

        # Original exception text must be preserved in the structured error.
        win3 = FakeWindow(dialog_error=RuntimeError("original dialog boom 123!"))
        self.api.set_window(win3)
        message = err_message(self.api.pick_osu_file({}))
        self.assertIn("original dialog boom 123!", message)
        self.assertIn("Không mở được hộp thoại hệ thống", message)

    def test_invalid_filter_falls_back_with_ascii_warning(self) -> None:
        app_logger.setup_logging(log_file=self.log_file, force=True)
        win = FakeWindow(dialog_result=[str(self.tmp / "x.osu")])
        self.api.set_window(win)
        try:
            result = self.api._dialog("open", ("osu! Beatmap (*.osu)",))
        finally:
            for handler in logging.getLogger(app_logger.LOGGER_NAME).handlers:
                handler.flush()
            log_text = self.log_file.read_bytes().decode("utf-8")
            app_logger.shutdown_logging()
        self.assertEqual(result, str(self.tmp / "x.osu"))
        self.assertEqual(len(win.dialog_calls), 1)
        self.assertEqual(win.dialog_calls[0]["kwargs"]["file_types"], ("All files (*.*)",))
        self.assertIs(win.dialog_calls[0]["kwargs"]["allow_multiple"], False)
        warning_lines = [ln for ln in log_text.splitlines() if "Invalid native dialog file filter" in ln]
        self.assertTrue(warning_lines, log_text)
        for line in warning_lines:
            self.assertTrue(all(ord(ch) < 128 for ch in line), f"warning not ASCII: {line!r}")

    def test_dialog_side_filter_rejection_retries_with_fallback(self) -> None:
        app_logger.setup_logging(log_file=self.log_file, force=True)
        win = RejectOnceWindow("JSON", dialog_result=[str(self.tmp / "import.json")])
        self.api.set_window(win)
        try:
            result = self.api._dialog("open", ("JSON (*.json)", "All files (*.*)"))
        finally:
            for handler in logging.getLogger(app_logger.LOGGER_NAME).handlers:
                handler.flush()
            log_text = self.log_file.read_bytes().decode("utf-8")
            app_logger.shutdown_logging()
        self.assertEqual(result, str(self.tmp / "import.json"))
        self.assertEqual(len(win.dialog_calls), 2)
        self.assertEqual(win.dialog_calls[1]["kwargs"]["file_types"], ("All files (*.*)",))
        retry_lines = [ln for ln in log_text.splitlines() if "retrying with fallback" in ln]
        self.assertTrue(retry_lines, log_text)
        for line in retry_lines:
            self.assertTrue(all(ord(ch) < 128 for ch in line), f"warning not ASCII: {line!r}")


# ---------------------------------------------------------------------------
# 3. UTF-8 Vietnamese JSON and app.log round-trips
# ---------------------------------------------------------------------------


class Utf8RoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)

    def tearDown(self) -> None:
        app_logger.shutdown_logging()
        try:
            self.api.shutdown()
        finally:
            self._tmp.cleanup()

    def test_vietnamese_patterns_and_settings_json_are_readable_utf8(self) -> None:
        title = "Mẫu Nhảy Đẹp — 日本語"
        notes = "Ghi chú: Đường dẫn âm thanh, nhịp độ ổn định"
        created = ok_data(
            self.api.create_pattern(
                {
                    "title": title,
                    "hit_objects": "64,192,1000,1,0,0:0:0:0:\n192,192,1250,1,0,0:0:0:0:",
                    "folder": "Formations",
                    "notes": notes,
                }
            )
        )
        self.assertEqual(created["pattern"]["title"], title)
        patterns_raw = (self.tmp / "data" / "patterns.json").read_bytes().decode("utf-8")
        self.assertIn(title, patterns_raw)
        self.assertIn(notes, patterns_raw)
        self.assertNotIn("\\u", patterns_raw)
        self.assertNotIn("?", patterns_raw)
        self.assertNotIn("\ufffd", patterns_raw)
        parsed = json.loads(patterns_raw)
        self.assertEqual(parsed[0]["title"], title)

        songs_dir = "C:\\osu!\\Songs\\Nhạc Việt"
        merged = {**self.api.settings, "songs_dir": songs_dir}
        saved = ok_data(self.api.save_settings({"settings": merged}))
        self.assertEqual(saved["songs_dir"], songs_dir)
        settings_raw = (self.tmp / "data" / "settings.json").read_bytes().decode("utf-8")
        self.assertIn("Nhạc Việt", settings_raw)
        self.assertNotIn("\\u", settings_raw)
        self.assertNotIn("\ufffd", settings_raw)
        for key in ("last_export_timestamp_ms", "last_export_osu_path", "export_force_new_combo"):
            self.assertIn(key, saved)

    def test_app_log_is_utf8_without_question_mark_corruption(self) -> None:
        log_file = self.tmp / "data" / "app.log"
        app_logger.setup_logging(log_file=log_file, force=True)
        log = app_logger.get_logger("task7_test")
        message = "Kiểm tra UTF-8: Tiếng Việt có dấu — Đường dẫn ổn định"
        try:
            log.info(message)
            missing = self.tmp / "không_tồn_tại.osu"
            err_message(self.api.load_osu_file({"path": str(missing)}))
        finally:
            for handler in logging.getLogger(app_logger.LOGGER_NAME).handlers:
                handler.flush()
            raw = log_file.read_bytes()
            app_logger.shutdown_logging()
        log_text = raw.decode("utf-8")
        self.assertIn(message, log_text)
        self.assertIn("Không tìm thấy file .osu", log_text)
        self.assertNotIn("\ufffd", log_text)
        self.assertNotIn("?", log_text)


# ---------------------------------------------------------------------------
# 4. Timestamp parsing / formatting / shifting
# ---------------------------------------------------------------------------


class TimestampParserTests(unittest.TestCase):
    def test_parse_osu_timestamp_all_supported_forms(self) -> None:
        cases = {
            "00:42:050": 42050,
            "00:42:050 (1,2,3) - ": 42050,
            "01:23:456 (2) - ": 83456,
            "0:42:05": 42050,
            "0:42.050": 42050,
            "1:05.5": 65500,
            "42050": 42050,
            "00:42:050 (1,2,3) -": 42050,
            "00:42:050 - ": 42050,
            "\ufeff  00:42:050  ": 42050,
            "00:00:000": 0,
            "0:00.0": 0,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_osu_timestamp(text), expected)

    def test_parse_osu_timestamp_rejects_garbage_and_hitobject_lines(self) -> None:
        garbage = [
            "",
            "   ",
            "hello 123",
            "123",
            "42",
            "999",
            "42050 ms",
            "00:99:000",
            "00:42:050 xyz",
            "00:42:050 (1,2,3) - garbage",
            "64,192,1000,1,0,0:0:0:0:",
            "256,192,1337,2,0,B|320:192,1,280",
            "-42050",
            "12:34:5678",
        ]
        for text in garbage:
            with self.subTest(text=text):
                self.assertIsNone(parse_osu_timestamp(text))
        self.assertIsNone(parse_osu_timestamp(None))  # type: ignore[arg-type]

    def test_format_osu_timestamp_round_trip(self) -> None:
        self.assertEqual(format_osu_timestamp(42050), "00:42:050")
        self.assertEqual(format_osu_timestamp(83456), "01:23:456")
        self.assertEqual(format_osu_timestamp(0), "00:00:000")
        self.assertEqual(format_osu_timestamp(65500), "01:05:500")
        self.assertEqual(format_osu_timestamp(3661001), "61:01:001")
        for ms in (0, 5, 50, 500, 42050, 83456, 65500, 600000):
            self.assertEqual(parse_osu_timestamp(format_osu_timestamp(ms)), ms)


class ShiftHitObjectsTests(unittest.TestCase):
    RAW = "\n".join(
        [
            "64,192,1000,1,0,0:0:0:0:",
            "256,192,1250,2,0,B|320:192|384:192,2,280,0:0|1:0,0:0|1:0,0:0:0:0:Tiếng_Việt.wav",
            "100,100,2000,8,0,3200,0:0:0:0:",
        ]
    )

    def test_shift_preserves_gaps_sliders_repeats_samples_and_sets_nc(self) -> None:
        result = shift_hit_objects(self.RAW, 5000)
        self.assertEqual(result["start_ms"], 5000)
        self.assertEqual(result["end_ms"], 6000)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["offset_ms"], 4000)
        self.assertEqual(result["original_start_ms"], 1000)
        self.assertEqual(
            result["lines"],
            [
                "64,192,5000,5,0,0:0:0:0:",
                "256,192,5250,2,0,B|320:192|384:192,2,280,0:0|1:0,0:0|1:0,0:0:0:0:Tiếng_Việt.wav",
                "100,100,6000,8,0,7200,0:0:0:0:",
            ],
        )
        self.assertEqual(result["hit_objects"], "\n".join(result["lines"]))
        # Gaps preserved: 250 ms and 750 ms (spinner end moved by the same delta).
        times = [int(row[2]) for row in (ln.split(",") for ln in result["lines"])]
        self.assertEqual([times[1] - times[0], times[2] - times[1]], [250, 750])
        self.assertEqual(result["lines"][2].split(",")[5], "7200")

    def test_force_new_combo_false_keeps_original_types(self) -> None:
        result = shift_hit_objects(self.RAW, 5000, force_new_combo_first=False)
        self.assertEqual(result["lines"][0], "64,192,5000,1,0,0:0:0:0:")
        self.assertEqual(result["lines"][1].split(",")[3], "2")
        self.assertEqual(result["lines"][2].split(",")[3], "8")

    def test_first_note_already_new_combo_and_only_first_gets_bit(self) -> None:
        raw = "\n".join(
            [
                "64,192,1000,5,0,0:0:0:0:",
                "128,192,1100,6,0,0:0:0:0:",
                "192,192,1200,1,0,0:0:0:0:",
            ]
        )
        result = shift_hit_objects(raw, 2000, force_new_combo_first=True)
        self.assertEqual([ln.split(",")[3] for ln in result["lines"]], ["5", "6", "1"])

    def test_shift_rejects_empty_pattern_and_negative_target(self) -> None:
        with self.assertRaises(ValueError):
            shift_hit_objects("   ", 1000)
        with self.assertRaises(ValueError):
            shift_hit_objects("64,192,1000,1,0,0:0:0:0:", -1)


# ---------------------------------------------------------------------------
# 5. Preview / export-inject / undo
# ---------------------------------------------------------------------------


class ExportInjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)
        self.osu_path = self.tmp / "map [Test].osu"
        self.osu_path.write_bytes(SAMPLE_OSU.encode("utf-8"))
        self._orig_bytes = self.osu_path.read_bytes()

    def tearDown(self) -> None:
        app_logger.shutdown_logging()
        try:
            self.api.shutdown()
        finally:
            self._tmp.cleanup()

    def test_preview_does_not_modify_target_and_reports_range_and_replaced(self) -> None:
        result = preview_inject_at_timestamp(str(self.osu_path), SAMPLE_PATTERN, 5000)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["start_ms"], 5000)
        self.assertEqual(result["end_ms"], 5500)
        self.assertEqual(result["formatted_start"], "00:05:000")
        self.assertEqual(result["formatted_end"], "00:05:500")
        self.assertEqual(result["inject_count"], 3)
        self.assertEqual(result["replaced_count"], 2)
        self.assertEqual(result["replaced_times"], [5200, 5300])
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)
        self.assertFalse(Path(str(self.osu_path) + ".bak").exists())

        # Preview from raw .osu content (not a path) works the same way.
        by_content = preview_inject_at_timestamp(SAMPLE_OSU, SAMPLE_PATTERN, 5000)
        self.assertTrue(by_content["ok"], by_content)
        self.assertEqual(by_content["replaced_count"], 2)
        # Preview of an unrelated timestamp replaces nothing; outside notes kept.
        elsewhere = preview_inject_at_timestamp(str(self.osu_path), SAMPLE_PATTERN, 20000)
        self.assertTrue(elsewhere["ok"], elsewhere)
        self.assertEqual(elsewhere["replaced_count"], 0)

        # Api preview summary adds target metadata and backup status.
        api_preview = ok_data(
            self.api.preview_export_inject(
                {
                    "path": str(self.osu_path),
                    "hit_objects": SAMPLE_PATTERN,
                    "target_ms": 5000,
                    "force_new_combo_first": True,
                }
            )
        )
        self.assertEqual(api_preview["target_path"], str(self.osu_path))
        self.assertEqual(api_preview["file_name"], self.osu_path.name)
        self.assertEqual(api_preview["backup_available"], False)
        self.assertNotIn("updated_content", api_preview)
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)

    def test_preview_missing_section_or_target_returns_error(self) -> None:
        no_section = osu_document([]).replace("[HitObjects]", "[Colours]")
        res = preview_inject_at_timestamp(no_section, SAMPLE_PATTERN, 5000)
        self.assertIs(res["ok"], False)
        self.assertIn("HitObjects", res["error"])
        res2 = preview_inject_at_timestamp(str(self.tmp / "missing.osu"), SAMPLE_PATTERN, 5000)
        self.assertIs(res2["ok"], False)
        self.assertTrue(res2["error"])
        resp = self.api.preview_export_inject(
            {
                "path": str(self.tmp / "missing.osu"),
                "hit_objects": SAMPLE_PATTERN,
                "target_ms": 5000,
            }
        )
        message = err_message(resp)
        self.assertIn("missing.osu", message)

    def test_inject_helper_errors_leave_file_untouched_and_no_backup(self) -> None:
        target = self.tmp / "no_section.osu"
        original = osu_document([]).replace("[HitObjects]", "[Colours]")
        target.write_bytes(original.encode("utf-8"))
        result = inject_pattern_at_timestamp(str(target), SAMPLE_PATTERN, 5000)
        self.assertIs(result["ok"], False)
        self.assertTrue(result["error"])
        self.assertEqual(target.read_bytes(), original.encode("utf-8"))
        self.assertFalse(Path(str(target) + ".bak").exists())

        missing = inject_pattern_at_timestamp(str(self.tmp / "nope.osu"), SAMPLE_PATTERN, 5000)
        self.assertIs(missing["ok"], False)
        self.assertIn("nope.osu", missing["error"])

        bad_pattern = inject_pattern_at_timestamp(str(self.osu_path), "not, valid", 5000)
        self.assertIs(bad_pattern["ok"], False)
        self.assertTrue(bad_pattern["error"])
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)
        self.assertFalse(Path(str(self.osu_path) + ".bak").exists())

    def test_export_inject_replaces_range_sorts_preserves_outside_and_creates_bak(self) -> None:
        payload = {
            "path": str(self.osu_path),
            "hit_objects": SAMPLE_PATTERN,
            "target_ms": 5000,
            "force_new_combo_first": True,
        }
        data = ok_data(self.api.export_inject_osu(payload))
        self.assertEqual(data["target_path"], str(self.osu_path))
        self.assertEqual(data["backup_path"], str(self.osu_path) + ".bak")
        self.assertTrue(data["backup_created"])
        self.assertEqual(data["injected_count"], 3)
        self.assertEqual(data["inject_count"], 3)
        self.assertEqual(data["replaced_count"], 2)
        self.assertEqual(data["replaced_times"], [5200, 5300])
        self.assertEqual(data["formatted_start"], "00:05:000")
        self.assertEqual(data["formatted_end"], "00:05:500")
        self.assertEqual(data["file_name"], self.osu_path.name)

        # .osu.bak is a byte-identical copy of the original (shutil.copy2).
        bak_path = Path(str(self.osu_path) + ".bak")
        self.assertTrue(bak_path.is_file())
        self.assertEqual(bak_path.read_bytes(), self._orig_bytes)

        updated_bytes = self.osu_path.read_bytes()
        updated = updated_bytes.decode("utf-8")
        # CRLF line endings preserved everywhere.
        self.assertIn("\r\n", updated)
        self.assertEqual(updated.replace("\r\n", "").count("\n"), 0)
        self.assertEqual(updated.replace("\r\n", "").count("\r"), 0)
        # Unicode metadata kept intact.
        self.assertIn("Title:Bài Hát Tiếng Việt", updated)
        self.assertIn("Artist:Nghệ Sĩ", updated)
        self.assertIn("[HitObjects]", updated)
        self.assertNotIn("128,192,5200", updated)
        self.assertNotIn("160,192,5300", updated)

        rows = hit_rows(updated)
        self.assertEqual([t for t, _ in rows], [1000, 5000, 5000, 5500, 6000, 9000])
        # Stable sort: the two notes sharing t=5000 keep the pattern order.
        self.assertEqual(rows[1][1][:4], ["64", "192", "5000", "5"])
        self.assertEqual(rows[2][1][:4], ["192", "192", "5000", "1"])
        # Only the first note gets the New Combo bit (third note already had it).
        self.assertEqual(rows[3][1][:4], ["320", "192", "5500", "5"])
        # Outside notes are preserved verbatim.
        self.assertEqual(rows[0][1][:4], ["64", "192", "1000", "1"])
        self.assertEqual(rows[4][1][:4], ["192", "192", "6000", "1"])
        self.assertEqual(rows[5][1][:4], ["256", "192", "9000", "1"])

        # Settings were persisted with the export state.
        settings = json.loads((self.tmp / "data" / "settings.json").read_bytes().decode("utf-8"))
        self.assertEqual(settings["last_export_timestamp_ms"], 5000)
        self.assertEqual(settings["last_export_osu_path"], str(self.osu_path))
        self.assertIs(settings["export_force_new_combo"], True)
        self.assertEqual(self.api.settings["last_export_timestamp_ms"], 5000)

        # Preview now reports the backup as available.
        preview_after = ok_data(self.api.preview_export_inject(payload))
        self.assertIs(preview_after["backup_available"], True)

        # Undo restores the backup byte-for-byte.
        undone = ok_data(self.api.undo_last_inject({}))
        self.assertIs(undone["restored"], True)
        self.assertEqual(undone["target_path"], str(self.osu_path))
        self.assertEqual(undone["backup_path"], str(bak_path))
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)
        self.assertIsNone(self.api._last_inject)

        # Undo with an explicit path also works (uses <path>.bak).
        undone2 = ok_data(self.api.undo_last_inject({"path": str(self.osu_path)}))
        self.assertEqual(undone2["file_name"], self.osu_path.name)
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)

        # Missing backup -> structured error.
        bak_path.unlink()
        message = err_message(self.api.undo_last_inject({"path": str(self.osu_path)}))
        self.assertIn(".osu.bak", message)

    def test_export_force_new_combo_false_is_persisted_and_undo_restores(self) -> None:
        data = ok_data(
            self.api.export_inject_osu(
                {
                    "path": str(self.osu_path),
                    "hit_objects": SAMPLE_PATTERN,
                    "target_ms": 5000,
                    "force_new_combo_first": False,
                }
            )
        )
        self.assertEqual(data["injected_count"], 3)
        updated = self.osu_path.read_bytes().decode("utf-8")
        rows = hit_rows(updated)
        self.assertEqual(rows[1][1][:4], ["64", "192", "5000", "1"])
        self.assertEqual(rows[2][1][:4], ["192", "192", "5000", "1"])
        self.assertEqual(rows[3][1][:4], ["320", "192", "5500", "5"])
        self.assertIs(self.api.settings["export_force_new_combo"], False)
        ok_data(self.api.undo_last_inject({}))
        self.assertEqual(self.osu_path.read_bytes(), self._orig_bytes)

    def test_api_parse_timestamp_and_check_osu_target(self) -> None:
        parsed = ok_data(self.api.parse_timestamp({"text": "01:23:456 (2) - "}))
        self.assertEqual(parsed, {"valid": True, "ms": 83456, "formatted": "01:23:456"})
        invalid = ok_data(self.api.parse_timestamp({"text": "hello 123"}))
        self.assertEqual(invalid, {"valid": False, "ms": None, "formatted": ""})
        check = ok_data(self.api.check_osu_target({"path": str(self.osu_path)}))
        self.assertIs(check["exists"], True)
        self.assertIs(check["backup_available"], False)
        self.assertEqual(check["file_name"], self.osu_path.name)
        missing = ok_data(self.api.check_osu_target({"path": str(self.tmp / "none.osu")}))
        self.assertIs(missing["exists"], False)
        self.assertIs(missing["backup_available"], False)
        self.assertIn("missing.osu", err_message(self.api.export_inject_osu(
            {"path": str(self.tmp / "missing.osu"), "hit_objects": SAMPLE_PATTERN, "target_ms": 5000}
        )))


# ---------------------------------------------------------------------------
# 6. Settings backwards compatibility / normalization
# ---------------------------------------------------------------------------


class SettingsCompatTests(unittest.TestCase):
    def test_defaults_include_new_export_keys(self) -> None:
        self.assertIn("last_export_timestamp_ms", DEFAULT_SETTINGS)
        self.assertIsNone(DEFAULT_SETTINGS["last_export_timestamp_ms"])
        self.assertEqual(DEFAULT_SETTINGS["last_export_osu_path"], "")
        self.assertIs(DEFAULT_SETTINGS["export_force_new_combo"], True)

    def test_old_settings_get_new_keys_without_losing_existing_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            data_dir = tmp / "data"
            data_dir.mkdir()
            old_settings = {
                "language": "vi",
                "appearance_mode": "Light",
                "accent": "cyan",
                "songs_dir": "C:\\osu!\\Songs",
                "snap_grid": 8,
                "folders": ["A", "B"],
                "auto_watch_clipboard": True,
            }
            (data_dir / "settings.json").write_text(
                json.dumps(old_settings, ensure_ascii=False), encoding="utf-8"
            )
            storage = Storage(tmp)
            loaded = storage.load_settings()
            self.assertEqual(loaded["songs_dir"], "C:\\osu!\\Songs")
            self.assertEqual(loaded["appearance_mode"], "Light")
            self.assertEqual(loaded["accent"], "cyan")
            self.assertEqual(loaded["snap_grid"], 8)
            self.assertEqual(loaded["folders"], ["A", "B"])
            self.assertIs(loaded["auto_watch_clipboard"], True)
            self.assertIsNone(loaded["last_export_timestamp_ms"])
            self.assertEqual(loaded["last_export_osu_path"], "")
            self.assertIs(loaded["export_force_new_combo"], True)

            api = Api(app_dir=tmp, resources_dir=ROOT)
            try:
                boot = ok_data(api.get_bootstrap({}))
                self.assertIsNone(boot["settings"]["last_export_timestamp_ms"])
                self.assertEqual(boot["settings"]["last_export_osu_path"], "")
                self.assertIs(boot["settings"]["export_force_new_combo"], True)
            finally:
                api.shutdown()

    def test_new_settings_fields_are_normalized(self) -> None:
        cases = [
            ({"last_export_timestamp_ms": "42050"}, "last_export_timestamp_ms", 42050),
            ({"last_export_timestamp_ms": 42050.6}, "last_export_timestamp_ms", 42051),
            ({"last_export_timestamp_ms": 0}, "last_export_timestamp_ms", 0),
            ({"last_export_timestamp_ms": "abc"}, "last_export_timestamp_ms", None),
            ({"last_export_timestamp_ms": -5}, "last_export_timestamp_ms", None),
            ({"last_export_timestamp_ms": True}, "last_export_timestamp_ms", None),
            ({"last_export_timestamp_ms": None}, "last_export_timestamp_ms", None),
            ({"last_export_osu_path": None}, "last_export_osu_path", ""),
            ({"last_export_osu_path": 123}, "last_export_osu_path", "123"),
            ({"export_force_new_combo": False}, "export_force_new_combo", False),
            ({"export_force_new_combo": "false"}, "export_force_new_combo", False),
            ({"export_force_new_combo": "0"}, "export_force_new_combo", False),
            ({"export_force_new_combo": "true"}, "export_force_new_combo", True),
            ({"export_force_new_combo": None}, "export_force_new_combo", True),
            ({}, "export_force_new_combo", True),
        ]
        for payload, key, expected in cases:
            with self.subTest(payload=payload, key=key):
                with tempfile.TemporaryDirectory() as tmpdir:
                    tmp = Path(tmpdir)
                    (tmp / "data").mkdir()
                    (tmp / "data" / "settings.json").write_text(
                        json.dumps(payload), encoding="utf-8"
                    )
                    loaded = Storage(tmp).load_settings()
                    self.assertEqual(loaded[key], expected)
                    if expected is not None:
                        self.assertIsInstance(loaded[key], type(expected))


# ---------------------------------------------------------------------------
# 7. Clipboard watcher timestamp detection / dedupe
# ---------------------------------------------------------------------------


class ClipboardTimestampTests(unittest.TestCase):
    def test_hitobjects_first_then_strict_timestamp_with_dedupe(self) -> None:
        watcher = ClipboardWatcher()

        ts = watcher._detect_payload("00:42:050 (1,2,3) - ", 11)
        self.assertIsNotNone(ts)
        assert ts is not None
        self.assertEqual(ts["kind"], "timestamp_detected")
        self.assertEqual(ts["timestamp_ms"], 42050)
        self.assertEqual(ts["start_ms"], 42050)
        self.assertEqual(ts["formatted"], "00:42:050")
        self.assertEqual(ts["id"], "11")
        self.assertEqual(ts["sequence"], 11)
        self.assertEqual(ts["count"], 0)
        self.assertEqual(ts["text"], "00:42:050 (1,2,3) - ")

        # Same timestamp copied again (even with another combo group) is deduped.
        self.assertIsNone(watcher._detect_payload("00:42:050 (4,5) - ", 12))
        self.assertIsNone(watcher._detect_payload("00:42:050", 13))

        # A different timestamp is emitted again.
        ts2 = watcher._detect_payload("01:23:456 (2) - ", 14)
        self.assertIsNotNone(ts2)
        assert ts2 is not None
        self.assertEqual(ts2["timestamp_ms"], 83456)
        self.assertEqual(ts2["formatted"], "01:23:456")

        # Plain millisecond integers are NOT auto-classified from the clipboard.
        self.assertIsNone(watcher._detect_payload("42050", 15))
        self.assertIsNone(watcher._detect_payload("hello 123", 16))

        # Hit objects win over timestamp heuristics.
        ho = watcher._detect_payload("64,192,1000,1,0,0:0:0:0:", 17)
        self.assertIsNotNone(ho)
        assert ho is not None
        self.assertEqual(ho["kind"], "hitobjects")
        self.assertEqual(ho["count"], 1)

        # After hit objects, the same timestamp can be detected again.
        ts3 = watcher._detect_payload("00:42:050 (1,2,3) - ", 18)
        self.assertIsNotNone(ts3)
        assert ts3 is not None
        self.assertEqual(ts3["id"], "18")

        # Empty clipboard resets dedupe state.
        self.assertIsNone(watcher._detect_payload("", 19))
        self.assertIsNotNone(watcher._detect_payload("00:42:050", 20))

    def test_timestamp_payload_pushed_with_ensure_ascii_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            api = Api(app_dir=Path(tmpdir), resources_dir=ROOT)
            try:
                watcher = ClipboardWatcher()
                payload = watcher._detect_payload("00:42:050 (1,2,3) - ", 21)
                self.assertIsNotNone(payload)
                assert payload is not None
                payload["note"] = "Đã phát hiện timestamp"
                win = FakeWindow()
                api.set_window(win)
                api._push_clipboard_payload(payload)
                script = win.js_calls[0]
                self.assertIn("timestamp_detected", script)
                self.assertIn("Đã phát hiện timestamp", script)  # not \u escaped
                self.assertIn("42050", script)
            finally:
                api.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
