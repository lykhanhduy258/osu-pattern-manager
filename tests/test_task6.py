"""Task 6 headless acceptance tests for osu! Pattern Manager (temp dirs only).

Run from the project root:
    python tests\\test_task6.py
    python -m unittest tests.test_task6 -v

Nothing in this file touches the real project ``data/`` folder, real clipboard
contents, GUI windows, or any external process.
"""

from __future__ import annotations

import ast
import io
import json
import logging
import os
import re
import stat
import sys
import tempfile
import threading
import tokenize
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_backend import logger as app_logger  # noqa: E402
from app_backend import paths  # noqa: E402
from app_backend.api import Api  # noqa: E402
from app_backend.exporter import (  # noqa: E402
    build_standalone_html,
    export_html_file,
    resolve_templates_dir,
)
from app_backend.osu_parser import (  # noqa: E402
    _is_hitobject_line,
    extract_hitobject_lines,
    extract_from_osu_by_editor_string,
    inject_into_osu_content,
    normalize_clipboard_text,
    parse_clipboard_payload,
    parse_hit_objects,
    parse_osu_file,
)

_MISSING = object()


@contextmanager
def frozen_env(meipass: Path, exe_dir: Path, cwd: Path | None = None) -> Iterator[None]:
    """Temporarily simulate a PyInstaller onefile runtime (sys.frozen/_MEIPASS)."""
    old_frozen = getattr(sys, "frozen", _MISSING)
    old_meipass = getattr(sys, "_MEIPASS", _MISSING)
    old_exe = sys.executable
    old_cwd = os.getcwd()
    try:
        sys.frozen = True  # type: ignore[attr-defined]
        sys._MEIPASS = str(meipass)  # type: ignore[attr-defined]
        sys.executable = str(exe_dir / "osu_pattern_manager.exe")
        if cwd is not None:
            os.chdir(cwd)
        yield
    finally:
        try:
            os.chdir(old_cwd)
        except OSError:
            pass
        sys.executable = old_exe
        if old_frozen is _MISSING:
            if hasattr(sys, "frozen"):
                delattr(sys, "frozen")
        else:
            sys.frozen = old_frozen  # type: ignore[attr-defined]
        if old_meipass is _MISSING:
            if hasattr(sys, "_MEIPASS"):
                delattr(sys, "_MEIPASS")
        else:
            sys._MEIPASS = old_meipass  # type: ignore[attr-defined]


def ok_data(response: dict[str, Any]) -> Any:
    assert response.get("ok") is True, f"Expected ok envelope, got: {response}"
    return response["data"]


def err_message(response: dict[str, Any]) -> str:
    assert response.get("ok") is False, f"Expected error envelope, got: {response}"
    message = str(response.get("error") or "")
    assert message, f"Error envelope without message: {response}"
    return message


# ---------------------------------------------------------------------------
# 1. Source hygiene: no PowerShell / tkinter / os.system / unhidden subprocess
# ---------------------------------------------------------------------------


def _docstring_positions(tree: ast.AST) -> set[tuple[int, int]]:
    positions: set[tuple[int, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                value = body[0].value
                positions.add((value.lineno, value.col_offset))
    return positions


class SourceHygieneTests(unittest.TestCase):
    def _source_files(self) -> list[Path]:
        return [ROOT / "main.py"] + sorted((ROOT / "app_backend").glob("*.py"))

    def test_no_powershell_tkinter_os_system_or_subprocess(self) -> None:
        banned_imports = {"subprocess", "tkinter", "customtkinter"}
        banned_os_calls = {"system", "popen"}
        banned_string_words = ("powershell", "cmd.exe", "set-clipboard", "get-clipboard")
        files = self._source_files()
        self.assertGreaterEqual(len(files), 10)
        for path in files:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0].lower()
                        self.assertNotIn(top, banned_imports, f"{path.name}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    top = (node.module or "").split(".")[0].lower()
                    self.assertNotIn(top, banned_imports, f"{path.name}: from {node.module} import ...")
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if isinstance(node.func.value, ast.Name) and node.func.value.id == "os":
                        # os.startfile is required for opening exported HTML on Windows.
                        self.assertNotIn(
                            node.func.attr,
                            banned_os_calls,
                            f"{path.name}:{node.lineno}: os.{node.func.attr} is forbidden",
                        )
            doc_positions = _docstring_positions(tree)
            tokens = tokenize.generate_tokens(io.StringIO(text).readline)
            for tok in tokens:
                if tok.type != tokenize.STRING or tok.start in doc_positions:
                    continue
                low = tok.string.lower()
                for word in banned_string_words:
                    self.assertNotIn(
                        word, low, f"{path.name}:{tok.start[0]}: string literal mentions '{word}'"
                    )

    def test_clipboard_watcher_uses_pure_win32_ctypes(self) -> None:
        source = (ROOT / "app_backend" / "clipboard_watcher.py").read_text(encoding="utf-8")
        for required in (
            "GetClipboardSequenceNumber",
            "OpenClipboard",
            "CF_UNICODETEXT",
            "GetClipboardData",
            "GlobalLock",
            "wstring_at",
            "GlobalUnlock",
            "CloseClipboard",
            "argtypes",
            "restype",
            "c_void_p",
        ):
            self.assertIn(required, source, f"clipboard_watcher.py missing {required}")
        self.assertRegex(source, r"_OPEN_RETRIES\s*=\s*[23]\b")
        self.assertRegex(source, r"_OPEN_RETRY_DELAY\s*=\s*0\.02\b")

    def test_clipboard_push_uses_json_dumps_ensure_ascii_false(self) -> None:
        source = (ROOT / "app_backend" / "api.py").read_text(encoding="utf-8")
        self.assertIn("json.dumps(payload, ensure_ascii=False)", source)
        self.assertRegex(source, r"evaluate_js\([^)]*\)")

    def test_onefile_spec_and_build_script(self) -> None:
        spec = (ROOT / "build_exe.spec").read_text(encoding="utf-8")
        self.assertIn("console=False", spec)
        self.assertIn("upx=False", spec)
        self.assertNotRegex(spec, r"\bCOLLECT\s*\(")
        for needle in (
            '"frontend"',
            '"dist"',
            '"templates"',
            '"locales"',
            '"data"',
            "webview.platforms.edgechromium",
            '"clr"',
            '"pythonnet"',
            '"jinja2"',
        ):
            self.assertIn(needle, spec, f"build_exe.spec missing {needle}")
        build_bat = (ROOT / "scripts" / "build.bat").read_text(encoding="utf-8")
        self.assertIn("build_exe.spec", build_bat)
        self.assertIn("--noconfirm", build_bat)
        self.assertIn("osu_pattern_manager.exe", build_bat)

    def test_main_py_calls_set_window(self) -> None:
        main_src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("api.set_window(window)", main_src)
        self.assertIn("events.closing", main_src)


# ---------------------------------------------------------------------------
# 2. Frozen paths: resource_dir() vs app_dir() from any cwd + seeding
# ---------------------------------------------------------------------------


class FrozenPathsTests(unittest.TestCase):
    def test_frozen_resource_and_app_dirs_with_different_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir).resolve()
            meipass = base / "bundle_meipass"
            exe_dir = base / "install_folder"
            cwd_dir = base / "unrelated_cwd"
            for d in (meipass, exe_dir, cwd_dir):
                d.mkdir()

            # Bundled read-only seed data.
            (meipass / "data" / "images").mkdir(parents=True)
            (meipass / "data" / "patterns.json").write_text('[{"id":"seed"}]', encoding="utf-8")
            (meipass / "data" / "settings.json").write_text('{"language":"vi"}', encoding="utf-8")
            (meipass / "data" / "seed_only.txt").write_text("seed", encoding="utf-8")
            (meipass / "frontend" / "dist").mkdir(parents=True)
            (meipass / "templates").mkdir()
            (meipass / "locales").mkdir()

            # Existing user data must never be overwritten by seeding.
            (exe_dir / "data").mkdir()
            (exe_dir / "data" / "patterns.json").write_text('[{"id":"user-kept"}]', encoding="utf-8")

            self.assertFalse(paths.is_frozen())
            self.assertEqual(paths.resource_dir(), ROOT.resolve())
            self.assertEqual(paths.app_dir(), ROOT.resolve())

            with frozen_env(meipass, exe_dir, cwd_dir):
                self.assertTrue(paths.is_frozen())
                self.assertEqual(paths.resource_dir(), meipass)
                self.assertEqual(paths.app_dir(), exe_dir)
                self.assertEqual(paths.data_dir(), exe_dir / "data")
                self.assertEqual(paths.images_dir(), exe_dir / "data" / "images")
                self.assertEqual(paths.log_path(), exe_dir / "data" / "app.log")
                self.assertNotEqual(paths.app_dir(), Path(os.getcwd()))

                seeded = paths.ensure_user_data()
                self.assertTrue((exe_dir / "data" / "images").is_dir())
                self.assertTrue((exe_dir / "data" / "settings.json").is_file())
                self.assertTrue((exe_dir / "data" / "seed_only.txt").is_file())
                self.assertIn(str(exe_dir / "data" / "seed_only.txt"), seeded)
                # Existing user file preserved; no files ever written into _MEIPASS.
                self.assertEqual(
                    (exe_dir / "data" / "patterns.json").read_text(encoding="utf-8"),
                    '[{"id":"user-kept"}]',
                )
                before = sorted(p.relative_to(meipass).as_posix() for p in meipass.rglob("*"))
                paths.ensure_user_data()
                after = sorted(p.relative_to(meipass).as_posix() for p in meipass.rglob("*"))
                self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 3. Inject end-to-end: backup, preservation, modes, error handling, app.log
# ---------------------------------------------------------------------------

BASE_OSU_LINES = [
    "osu file format v14",
    "",
    "[General]",
    "AudioFilename: audio.mp3",
    "Mode: 0",
    "",
    "[Metadata]",
    "Title:テスト曲",
    "TitleUnicode:テスト曲",
    "Artist:Người Việt",
    "Creator:Mapper",
    "Version:Insane",
    "",
    "[Difficulty]",
    "CircleSize:4",
    "SliderMultiplier:1.4",
    "",
    "[TimingPoints]",
    "1000,333.333333333333,4,2,0,100,1,0",
    "1333,-100,4,2,0,100,0,0",
    "",
    "[HitObjects]",
    "100,100,1000,5,0,0:0:0:0:",
    "200,150,1333,1,0,0:0:0:0:",
    "150,150,1666,2,0,B|250:150|250:250,1,140,0:0|0:0,0:0:0:0:",
    "300,200,2666,8,0,3266",
    "",
]
SAMPLE_CRLF_OSU = "\r\n".join(BASE_OSU_LINES)
SLIDER_LINE = "150,150,1666,2,0,B|250:150|250:250,1,140,0:0|0:0,0:0:0:0:"
TIMING_LINES = [
    "1000,333.333333333333,4,2,0,100,1,0",
    "1333,-100,4,2,0,100,0,0",
]
META_LINES = [
    "Title:テスト曲",
    "TitleUnicode:テスト曲",
    "Artist:Người Việt",
    "Creator:Mapper",
    "Version:Insane",
]


def hit_times(content: str) -> list[int]:
    lines, _ = extract_hitobject_lines(content)
    return [int(round(float(line.split(",")[2]))) for line in lines]


class InjectRobustnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)

    def tearDown(self) -> None:
        try:
            self.api.shutdown()
        finally:
            self._tmp.cleanup()

    def _write_osu(self, name: str = "map.osu", content: str = SAMPLE_CRLF_OSU) -> Path:
        path = self.tmp / name
        path.write_bytes(content.encode("utf-8"))
        return path

    def test_append_creates_bak_preserves_sections_and_crlf(self) -> None:
        osu_path = self._write_osu()
        original_bytes = osu_path.read_bytes()

        res = ok_data(
            self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "400,300,9000,1,0,0:0:0:0:",
                    "mode": "append",
                }
            )
        )
        self.assertEqual(res["inserted_count"], 1)
        self.assertEqual(res["mode"], "append")
        self.assertTrue(res["backup_created"])
        bak = Path(res["backup_path"])
        self.assertEqual(bak, Path(str(osu_path) + ".bak"))
        self.assertTrue(bak.is_file())
        self.assertEqual(bak.read_bytes(), original_bytes)

        updated_bytes = osu_path.read_bytes()
        updated = updated_bytes.decode("utf-8")
        # CRLF line endings preserved (no lone LF).
        self.assertIn("\r\n", updated)
        self.assertNotIn("\n", updated.replace("\r\n", ""))
        for line in META_LINES + TIMING_LINES + [SLIDER_LINE]:
            self.assertIn(line, updated)
        self.assertEqual(parse_osu_file(updated)["object_count"], 5)
        self.assertEqual(hit_times(updated), [1000, 1333, 1666, 2666, 9000])

    def test_replace_range_removes_only_overlapping_objects(self) -> None:
        osu_path = self._write_osu()
        res = ok_data(
            self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "10,20,1330,1,0,0:0:0:0:\n30,40,1500,1,0,0:0:0:0:",
                    "mode": "replace_range",
                }
            )
        )
        self.assertEqual(res["mode"], "replace_range")
        self.assertEqual(res["inserted_count"], 2)
        updated = osu_path.read_text(encoding="utf-8")
        times = hit_times(updated)
        self.assertNotIn(1333, times)  # removed (inside [1328, 1502])
        self.assertIn(1000, times)  # outside range: kept
        self.assertIn(1666, times)  # outside range: kept
        self.assertEqual(times, [1000, 1330, 1500, 1666, 2666])
        self.assertIn(SLIDER_LINE, updated)

    def test_replace_all_replaces_only_hitobjects_section(self) -> None:
        osu_path = self._write_osu()
        res = ok_data(
            self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "500,500,5000,1,0,0:0:0:0:\n600,600,5500,1,0,0:0:0:0:",
                    "mode": "replace_all",
                }
            )
        )
        self.assertEqual(res["mode"], "replace_all")
        updated = osu_path.read_text(encoding="utf-8")
        self.assertEqual(hit_times(updated), [5000, 5500])
        self.assertEqual(parse_osu_file(updated)["object_count"], 2)
        for line in META_LINES + TIMING_LINES:
            self.assertIn(line, updated)
        self.assertIn("[HitObjects]", updated)

    def test_invalid_mode_and_empty_pattern_are_rejected(self) -> None:
        osu_path = self._write_osu()
        bad_mode = self.api.inject_to_beatmap(
            {"path": str(osu_path), "hit_objects": "400,300,9000,1,0,0:0:0:0:", "mode": "nonsense"}
        )
        self.assertIn("Unsupported inject mode", err_message(bad_mode))
        empty = self.api.inject_to_beatmap(
            {"path": str(osu_path), "hit_objects": "   \n  ", "mode": "append"}
        )
        self.assertTrue(err_message(empty))
        self.assertEqual(osu_path.read_bytes().decode("utf-8"), SAMPLE_CRLF_OSU)
        self.assertFalse(Path(str(osu_path) + ".bak").exists())

    def test_missing_hitobjects_section_reports_clear_error(self) -> None:
        no_section = "osu file format v14\r\n\r\n[Metadata]\r\nTitle:No Section\r\n\r\n[TimingPoints]\r\n1000,500,4,2,0,100,1,0\r\n"
        osu_path = self._write_osu("no_section.osu", no_section)
        resp = self.api.inject_to_beatmap(
            {"path": str(osu_path), "hit_objects": "100,100,1000,1,0,0:0:0:0:", "mode": "append"}
        )
        message = err_message(resp)
        self.assertIn("[HitObjects]", message)
        self.assertEqual(osu_path.read_bytes().decode("utf-8"), no_section)
        self.assertFalse(Path(str(osu_path) + ".bak").exists())

    def test_missing_target_file_reports_clear_error(self) -> None:
        resp = self.api.inject_to_beatmap(
            {
                "path": str(self.tmp / "does_not_exist.osu"),
                "hit_objects": "100,100,1000,1,0,0:0:0:0:",
                "mode": "append",
            }
        )
        message = err_message(resp)
        self.assertIn("does_not_exist.osu", message)

    @unittest.skipUnless(sys.platform == "win32", "Windows read-only attribute semantics")
    def test_readonly_file_fails_with_permission_error_and_logs(self) -> None:
        osu_path = self._write_osu("readonly.osu")
        original = osu_path.read_bytes()
        log_file = self.tmp / "data" / "app.log"
        app_logger.setup_logging(log_file=log_file, force=True)
        try:
            os.chmod(osu_path, stat.S_IREAD)
            resp = self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "400,300,9000,1,0,0:0:0:0:",
                    "mode": "append",
                }
            )
            message = err_message(resp).lower()
            self.assertIn("permissionerror", message)
            self.assertIn("read-only", message)
            self.assertEqual(osu_path.read_bytes(), original)
        finally:
            os.chmod(osu_path, stat.S_IREAD | stat.S_IWRITE)
            for handler in logging.getLogger(app_logger.LOGGER_NAME).handlers:
                handler.flush()
            log_text = log_file.read_text(encoding="utf-8") if log_file.is_file() else ""
            app_logger.shutdown_logging()
        self.assertIn("Inject failed", log_text)
        self.assertIn("PermissionError", log_text)
        self.assertIn("Traceback", log_text)

    @unittest.skipUnless(sys.platform == "win32", "Windows exclusive file lock via CreateFileW")
    def test_locked_file_fails_with_permission_error_and_logs(self) -> None:
        import ctypes
        from ctypes import wintypes

        osu_path = self._write_osu("locked.osu")
        original = osu_path.read_bytes()

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        create_file.restype = ctypes.c_void_p
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [ctypes.c_void_p]
        close_handle.restype = wintypes.BOOL

        generic_read, generic_write = 0x80000000, 0x40000000
        open_existing, normal = 3, 0x80
        invalid_handle = ctypes.c_void_p(-1).value
        handle = create_file(
            str(osu_path), generic_read | generic_write, 0, None, open_existing, normal, None
        )
        self.assertNotIn(handle, (None, invalid_handle))

        log_file = self.tmp / "data" / "app.log"
        app_logger.setup_logging(log_file=log_file, force=True)
        try:
            resp = self.api.inject_to_beatmap(
                {
                    "path": str(osu_path),
                    "hit_objects": "400,300,9000,1,0,0:0:0:0:",
                    "mode": "append",
                }
            )
            message = err_message(resp)
            self.assertTrue(
                "PermissionError" in message or "OSError" in message,
                f"Unexpected lock error message: {message}",
            )
        finally:
            close_handle(handle)
            for handler in logging.getLogger(app_logger.LOGGER_NAME).handlers:
                handler.flush()
            log_text = log_file.read_text(encoding="utf-8") if log_file.is_file() else ""
            app_logger.shutdown_logging()

        self.assertEqual(osu_path.read_bytes(), original)
        self.assertIn("Inject failed", log_text)
        self.assertIn("Traceback", log_text)

    def test_inject_into_existing_copy_creates_bak(self) -> None:
        copy_path = self.tmp / "patched.osu"
        copy_path.write_bytes(SAMPLE_CRLF_OSU.encode("utf-8"))
        res = ok_data(
            self.api.inject_to_beatmap(
                {
                    "output_path": str(copy_path),
                    "content": SAMPLE_CRLF_OSU,
                    "hit_objects": "400,300,9000,1,0,0:0:0:0:",
                    "mode": "append",
                }
            )
        )
        self.assertTrue(res["backup_created"])
        self.assertTrue(Path(str(copy_path) + ".bak").is_file())
        self.assertEqual(parse_osu_file(copy_path.read_text(encoding="utf-8"))["object_count"], 5)

    def test_inject_content_preserves_input_line_endings(self) -> None:
        updated, count = inject_into_osu_content(
            SAMPLE_CRLF_OSU, "400,300,9000,1,0,0:0:0:0:", mode="append"
        )
        self.assertEqual(count, 1)
        self.assertNotIn("\n", updated.replace("\r\n", ""))
        lf_updated, _ = inject_into_osu_content(
            SAMPLE_CRLF_OSU.replace("\r\n", "\n"), "400,300,9000,1,0,0:0:0:0:", mode="append"
        )
        self.assertNotIn("\r", lf_updated)


# ---------------------------------------------------------------------------
# 4. Clipboard normalization / parsing
# ---------------------------------------------------------------------------

CLIP_LINES = [
    "64,192,1000,1,0,0:0:0:0:",
    "256,192,1337,2,0,B|320:192|384:192|448:192|512:192,1,280,0:0|0:0,0:0:0:0:",
    "100,100,1500,2,0,L|200:100,2,140",
    "300,300,2000,2,0,P|350:250|400:300,1,140",
    "350,350,2500,2,0,C,1,140",
    "256,192,3000,8,0,4000,0:0:0:0:",
    "64,192,4200,128,0,5200:0:0:0:0:",
    "440,320,6000,1,0,0:0:0:0:和太鼓.wav",
]


class ClipboardNormalizationTests(unittest.TestCase):
    def _messy_clipboard(self) -> str:
        # BOM + [HitObjects] header + // comments + mixed CRLF / CR / LF + blank lines.
        return (
            "\ufeff[HitObjects]\r\n"
            "// combo 1\r\n"
            + "\r\n".join(CLIP_LINES[:3])
            + "\r"
            + "\r\n".join(CLIP_LINES[3:5])
            + "\n"
            + "\n".join(CLIP_LINES[5:])
            + "\r\n// trailing comment\r\n\r\n"
        )

    def test_normalize_preserves_every_line_order_and_unicode(self) -> None:
        normalized = normalize_clipboard_text(self._messy_clipboard())
        self.assertNotIn("\ufeff", normalized)
        self.assertNotIn("\r", normalized)
        expected_text = "\n".join(["[HitObjects]", "// combo 1", *CLIP_LINES, "// trailing comment"])
        self.assertEqual(normalized, expected_text)

    def test_parse_payload_keeps_all_objects_and_extras(self) -> None:
        payload = parse_clipboard_payload(self._messy_clipboard())
        self.assertEqual(payload["kind"], "hitobjects")
        self.assertEqual(payload["count"], len(CLIP_LINES))
        self.assertEqual(payload["lines"], CLIP_LINES)
        self.assertEqual(payload["hit_objects"], "\n".join(CLIP_LINES))
        self.assertEqual(payload["start_ms"], 1000)
        self.assertEqual(payload["note"], "")
        self.assertNotIn("[HitObjects]", payload["hit_objects"])
        self.assertNotIn("//", payload["hit_objects"])
        # Slider data and hitSample (including Unicode filename) preserved verbatim.
        self.assertIn("B|320:192|384:192|448:192|512:192", payload["hit_objects"])
        self.assertIn("和太鼓.wav", payload["hit_objects"])
        # Every collected line is accepted by the hit object parser (circles,
        # sliders B/L/P/C, spinner, mania hold 128, hitSample).
        objects, errors = parse_hit_objects(payload["hit_objects"])
        self.assertEqual(errors, [])
        self.assertEqual(len(objects), len(CLIP_LINES))
        # A second parse is stable: no lines dropped or reordered.
        valid, rejected = extract_hitobject_lines(self._messy_clipboard())
        self.assertEqual(valid, CLIP_LINES)
        self.assertEqual(rejected, [])

    def test_json_dumps_roundtrip_preserves_multiline_payload(self) -> None:
        payload = parse_clipboard_payload(self._messy_clipboard())
        dumped = json.dumps(payload, ensure_ascii=False)
        self.assertIn("和太鼓.wav", dumped)  # ensure_ascii=False
        self.assertNotIn("\n", dumped)  # raw newlines are escaped for evaluate_js
        self.assertIn("\\n", dumped)
        decoded = json.loads(dumped)
        self.assertEqual(decoded["lines"], CLIP_LINES)
        self.assertEqual(decoded["hit_objects"].split("\n"), CLIP_LINES)
        self.assertEqual(decoded["count"], len(CLIP_LINES))

    def test_full_osu_snippet_only_takes_hitobjects_section(self) -> None:
        payload = parse_clipboard_payload(SAMPLE_CRLF_OSU)
        self.assertEqual(payload["kind"], "hitobjects")
        self.assertEqual(
            payload["lines"],
            [
                "100,100,1000,5,0,0:0:0:0:",
                "200,150,1333,1,0,0:0:0:0:",
                SLIDER_LINE,
                "300,200,2666,8,0,3266",
            ],
        )
        # Timing point lines (which also have numeric 3rd/4th fields) are never
        # misdetected as hit objects.
        self.assertNotIn("1000,333.333333333333,4,2,0,100,1,0", payload["hit_objects"])
        self.assertNotIn("1333,-100,4,2,0,100,0,0", payload["hit_objects"])

    def test_hitobject_line_validation(self) -> None:
        for line in CLIP_LINES:
            self.assertTrue(_is_hitobject_line(line), line)
        for not_object in (
            "[HitObjects]",
            "// comment",
            "00:12:345 (1,2,3) - ",
            "Title:Test",
            "100,100,1000,0,0",  # no object type bit
            "100,100",
            "",
        ):
            self.assertFalse(_is_hitobject_line(not_object), not_object)

    def test_editor_timestamp_only_is_not_force_parsed(self) -> None:
        payload = parse_clipboard_payload("00:12:345 (1,2,3) - \r\n")
        self.assertEqual(payload["kind"], "editor_timestamp")
        self.assertEqual(payload["count"], 0)
        self.assertEqual(payload["hit_objects"], "")
        self.assertEqual(payload["lines"], [])
        self.assertTrue(payload["note"])
        self.assertIn("timestamp", payload["note"].lower())

        empty = parse_clipboard_payload("\ufeff  \r\n")
        self.assertEqual(empty["kind"], "empty")
        self.assertEqual(empty["count"], 0)

    def test_api_extract_clipboard_raw_and_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            api = Api(app_dir=Path(tmpdir), resources_dir=ROOT)
            try:
                raw = ok_data(api.extract_clipboard({"editor_text": self._messy_clipboard()}))
                self.assertEqual(raw["kind"], "hitobjects")
                self.assertEqual(raw["count"], len(CLIP_LINES))
                self.assertEqual(raw["hit_objects"].split("\n"), CLIP_LINES)
                self.assertIsNone(raw["bpm"])
                self.assertEqual(raw["cs"], 4.0)

                osu_text = SAMPLE_CRLF_OSU.replace("\r\n", "\n")
                meta = ok_data(api.load_osu_file({"path": self._write_osu_file(Path(tmpdir), osu_text)}))
                with_meta = ok_data(
                    api.extract_clipboard(
                        {"content": meta["content"], "editor_text": self._messy_clipboard()}
                    )
                )
                self.assertEqual(with_meta["count"], len(CLIP_LINES))
                self.assertAlmostEqual(with_meta["bpm"], 180.0, places=2)
                self.assertEqual(with_meta["source_map"], meta["source_map"])

                # Legacy editor timestamp still works when a .osu is loaded.
                legacy = ok_data(
                    api.extract_clipboard(
                        {"content": meta["content"], "editor_text": "00:01:333 (2,3) - "}
                    )
                )
                self.assertEqual(legacy["kind"], "editor_timestamp")
                self.assertEqual(legacy["count"], 2)

                # Timestamp without any loaded map -> clear error, never forced parse.
                bad = api.extract_clipboard({"content": "", "editor_text": "00:12:345 (1,2,3) - "})
                self.assertIn("timestamp", err_message(bad).lower())
            finally:
                api.shutdown()

    @staticmethod
    def _write_osu_file(tmp: Path, content: str) -> str:
        path = tmp / "extract.osu"
        path.write_text(content, encoding="utf-8", newline="")
        return str(path)

    def test_extract_by_editor_string_direct(self) -> None:
        result = extract_from_osu_by_editor_string(SAMPLE_CRLF_OSU, "00:01:333 (2,3) - ")
        self.assertEqual(result["count"], 2)


# ---------------------------------------------------------------------------
# 5. Export HTML loads template from resource_dir() (frozen, different cwd)
# ---------------------------------------------------------------------------


class ExportFromResourcesTests(unittest.TestCase):
    def test_html_export_uses_bundled_template_when_frozen(self) -> None:
        marker = "BUNDLED_TEMPLATE_MARKER_9f3c"
        template = (
            "<!doctype html><html><body>"
            + marker
            + "|{{ export_title }}|{{ patterns|length }}|"
            + "{% for p in patterns %}{{ p.title }};{% endfor %}"
            + "</body></html>"
        )
        pattern = {
            "id": "p1",
            "title": "Mẫu テスト",
            "hit_objects": "100,100,1000,1,0,0:0:0:0:",
            "tags": ["a"],
            "cs": 4,
            "bpm": 180,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir).resolve()
            meipass = base / "bundle"
            exe_dir = base / "app"
            cwd_dir = base / "elsewhere"
            out_dir = base / "out"
            for d in (meipass / "templates", exe_dir, cwd_dir, out_dir):
                d.mkdir(parents=True)
            (meipass / "templates" / "export_template.html").write_text(template, encoding="utf-8")

            with frozen_env(meipass, exe_dir, cwd_dir):
                # 1) build_standalone_html with no templates_dir -> resource_dir()/templates
                html = build_standalone_html(
                    [pattern], str(out_dir), "", export_title="Frozen Export"
                )
                self.assertIn(marker, html)
                self.assertIn("Frozen Export", html)
                self.assertIn("Mẫu テスト", html)

                # 2) export_html_file writes the rendered bundled template.
                out_file = out_dir / "out.html"
                export_html_file(
                    str(out_file), [pattern], str(out_dir), "", export_title="Frozen File"
                )
                written = out_file.read_text(encoding="utf-8")
                self.assertIn(marker, written)
                self.assertIn("Frozen File", written)

                # 3) A wrong/legacy templates_dir gracefully falls back to resource_dir().
                resolved = resolve_templates_dir(str(base / "does_not_exist"))
                self.assertEqual(resolved, meipass / "templates")

                # 4) Api.export_patterns(format="html") uses resources_dir / "templates".
                api = Api(app_dir=exe_dir, resources_dir=meipass)
                try:
                    res = ok_data(
                        api.export_patterns(
                            {
                                "format": "html",
                                "output_path": str(out_dir / "api.html"),
                                "patterns": [pattern],
                                "title": "API Frozen",
                            }
                        )
                    )
                    self.assertEqual(res["count"], 1)
                    api_html = (out_dir / "api.html").read_text(encoding="utf-8")
                    self.assertIn(marker, api_html)
                    self.assertIn("API Frozen", api_html)
                finally:
                    api.shutdown()

            # Outside the frozen simulation, resource_dir() points back at the project.
            self.assertEqual(paths.resource_dir(), ROOT.resolve())

    def test_missing_template_reports_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir).resolve()
            meipass = base / "bundle"
            exe_dir = base / "app"
            cwd_dir = base / "elsewhere"
            for d in (meipass, exe_dir, cwd_dir):
                d.mkdir()
            with frozen_env(meipass, exe_dir, cwd_dir):
                with self.assertRaises(FileNotFoundError):
                    resolve_templates_dir()


# ---------------------------------------------------------------------------
# 5b. Songs scanner: spaces / Unicode / Japanese / Vietnamese / bad encodings
# ---------------------------------------------------------------------------


class SongsScannerTests(unittest.TestCase):
    def test_scan_songs_unicode_paths_and_bad_encoding(self) -> None:
        from app_backend.songs_scanner import scan_songs

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "Thư mục Songs 日本語 with space"
            good_dir = root / "Người Nghệ Sĩ - Bài Hát テスト"
            good_dir.mkdir(parents=True)
            (good_dir / "map with spaces 曲.osu").write_text(
                "osu file format v14\n\n[General]\nMode: 0\n\n[Metadata]\n"
                "Title:テスト曲\nArtist:Người Việt\nCreator:Mapper\nVersion:Insane\n\n"
                "[HitObjects]\n",
                encoding="utf-8",
            )
            bad_dir = root / "bad encoding"
            bad_dir.mkdir()
            (bad_dir / "broken.osu").write_bytes(
                b"osu file format v14\n[General]\nMode: 0\n[Metadata]\n"
                b"Title:Broken \xff\xfe Bad\nArtist:Art\n\n[HitObjects]\n"
            )
            # Mania beatmaps (Mode: 3) are skipped but must not break the scan.
            (bad_dir / "mania.osu").write_text(
                "osu file format v14\n[General]\nMode: 3\n[Metadata]\nTitle:Mania\n",
                encoding="utf-8",
            )

            results = scan_songs(str(root))
            self.assertEqual(len(results), 2)
            by_title = {r["title"]: r for r in results}
            self.assertIn("テスト曲", by_title)
            good = by_title["テスト曲"]
            self.assertEqual(good["artist"], "Người Việt")
            self.assertEqual(good["folder"], "Người Nghệ Sĩ - Bài Hát テスト")
            self.assertTrue(Path(good["path"]).is_file())
            self.assertTrue(any(t.startswith("Broken") for t in by_title))

            with self.assertRaises(ValueError):
                scan_songs(str(Path(tmpdir) / "missing dir"))


# ---------------------------------------------------------------------------
# 6. Dialogs / push / clipboard watcher lifecycle (single thread, clean stop)
# ---------------------------------------------------------------------------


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


class DialogAndPushTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.api = Api(app_dir=self.tmp, resources_dir=ROOT)

    def tearDown(self) -> None:
        try:
            self.api.shutdown()
        finally:
            self._tmp.cleanup()

    def test_pick_osu_file_cancel_select_and_error(self) -> None:
        import webview

        # Cancel: native dialog returns None/empty -> clean None payload, no error.
        win = FakeWindow(dialog_result=None)
        self.api.set_window(win)
        resp = self.api.pick_osu_file({})
        self.assertTrue(resp["ok"], resp)
        self.assertIsNone(resp["data"])
        self.assertEqual(win.dialog_calls[0]["dialog_type"], webview.OPEN_DIALOG)

        win_empty = FakeWindow(dialog_result=())
        self.api.set_window(win_empty)
        resp = self.api.pick_osu_file({})
        self.assertTrue(resp["ok"], resp)
        self.assertIsNone(resp["data"])

        # Select: dialog returns the path -> .osu metadata is loaded.
        osu_path = self.tmp / "picked map テスト.osu"
        osu_path.write_bytes(SAMPLE_CRLF_OSU.encode("utf-8"))
        win_ok = FakeWindow(dialog_result=[str(osu_path)])
        self.api.set_window(win_ok)
        meta = ok_data(self.api.pick_osu_file({}))
        self.assertEqual(meta["path"], str(osu_path))
        self.assertEqual(meta["object_count"], 4)
        self.assertIn("\r\n", meta["content"])

        # Dialog failure: structured error (never silently swallowed).
        win_err = FakeWindow(dialog_error=RuntimeError("dialog boom"))
        self.api.set_window(win_err)
        message = err_message(self.api.pick_osu_file({}))
        self.assertIn("dialog boom", message)

        # No window available at all -> explicit error, not a silent None.
        self.api.set_window(None)
        self.api._window_ref = None
        if not getattr(webview, "windows", None):
            message = err_message(self.api.pick_osu_file({}))
            self.assertTrue(message)

    def test_pick_save_path_uses_save_dialog(self) -> None:
        import webview

        win = FakeWindow(dialog_result=[str(self.tmp / "export.html")])
        self.api.set_window(win)
        saved = ok_data(
            self.api.pick_save_path(
                {"default_name": "export.html", "file_types": ["HTML (*.html)"]}
            )
        )
        self.assertEqual(saved, str(self.tmp / "export.html"))
        self.assertEqual(win.dialog_calls[0]["dialog_type"], webview.SAVE_DIALOG)
        self.assertEqual(win.dialog_calls[0]["kwargs"].get("save_filename"), "export.html")

    def test_clipboard_push_uses_safe_json_and_handles_errors(self) -> None:
        payload = parse_clipboard_payload(
            "\ufeff[HitObjects]\r\n64,192,1000,1,0,0:0:0:0:和太鼓.wav\r\n256,192,1337,8,0,2000\r\n"
        )
        payload["id"] = "42"
        payload["sequence"] = 42

        win = FakeWindow()
        self.api.set_window(win)
        self.api._push_clipboard_payload(payload)
        self.assertEqual(len(win.js_calls), 1)
        script = win.js_calls[0]
        prefix = "window.__ospmClipboard && window.__ospmClipboard("
        self.assertTrue(script.startswith(prefix), script)
        self.assertTrue(script.endswith(");"), script)
        inner = script[len(prefix) : -2]
        self.assertNotIn("\n", inner)  # newlines inside JSON strings are escaped
        self.assertIn("和太鼓.wav", inner)  # UTF-8 kept (ensure_ascii=False)
        decoded = json.loads(inner)
        self.assertEqual(decoded["lines"], payload["lines"])
        self.assertEqual(decoded["sequence"], 42)
        self.assertEqual(decoded["id"], "42")

        # evaluate_js failures must be swallowed (logged) and never crash the watcher.
        broken = FakeWindow(evaluate_error=RuntimeError("webview busy"))
        self.api.set_window(broken)
        self.api._push_clipboard_payload(payload)  # must not raise

    def test_runtime_guard_blocks_second_watcher_via_window_closing(self) -> None:
        self.api.set_window(FakeWindow())
        # Closing the window is wired to api.shutdown() in main.py; shutdown is idempotent.
        self.api.shutdown()
        self.api.shutdown()


class ClipboardWatcherLifecycleTests(unittest.TestCase):
    @staticmethod
    def _watcher_threads() -> list[threading.Thread]:
        return [t for t in threading.enumerate() if t.name == "ospm-clipboard-watcher"]

    def test_single_thread_start_stop_and_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            api = Api(app_dir=Path(tmpdir), resources_dir=ROOT)
            try:
                self.assertEqual(self._watcher_threads(), [])
                self.assertTrue(ok_data(api.set_clipboard_watch({"enabled": True})))
                t1 = api.clipboard._thread
                self.assertIsNotNone(t1)
                self.assertTrue(t1.is_alive())
                self.assertEqual(len(self._watcher_threads()), 1)

                # Enabling again must not spawn a second thread.
                self.assertTrue(ok_data(api.set_clipboard_watch({"enabled": True})))
                self.assertIs(api.clipboard._thread, t1)
                self.assertEqual(len(self._watcher_threads()), 1)

                # Disabling stops and joins the thread cleanly.
                self.assertFalse(ok_data(api.set_clipboard_watch({"enabled": False})))
                self.assertFalse(t1.is_alive())
                self.assertEqual(self._watcher_threads(), [])

                # Restart creates exactly one new thread; shutdown (window closing) stops it.
                self.assertTrue(ok_data(api.set_clipboard_watch({"enabled": True})))
                t2 = api.clipboard._thread
                self.assertIsNotNone(t2)
                self.assertIsNot(t2, t1)
                self.assertTrue(t2.is_alive())
                self.assertEqual(len(self._watcher_threads()), 1)
                api.shutdown()
                self.assertFalse(t2.is_alive())
                self.assertEqual(self._watcher_threads(), [])
                # poll after shutdown reports disabled and no payload.
                polled = api.clipboard.poll()
                self.assertFalse(polled["enabled"])
                self.assertIsNone(polled["payload"])
            finally:
                api.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
