"""PyWebView bridge exposing the osu! Pattern Manager backend to the React UI.

Every public method is JSON-serializable and returns ``{ok, data}`` or
``{ok: False, error}`` so a single failing call can never crash the WebView.
"""

from __future__ import annotations

import base64
import functools
import json
import mimetypes
import os
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app_backend.clipboard_watcher import (
    ClipboardWatcher,
    read_clipboard_text,
    write_clipboard_text,
)
from app_backend.exporter import (
    export_html_file,
    export_json_file,
    export_osupack_file,
    export_txt_file,
    import_json_file,
    import_osupack_file,
)
from app_backend.i18n import I18n
from app_backend.logger import get_logger
from app_backend.osu_parser import (
    _resolve_inject_mode,
    analyze_pattern,
    compute_pattern_hash,
    detect_overlaps,
    extract_from_osu_by_editor_string,
    extract_time_range,
    format_osu_timestamp,
    inject_into_osu_content,
    inject_into_osu_file_on_disk,
    inject_pattern_at_timestamp,
    normalize_clipboard_text,
    parse_clipboard_payload,
    parse_hit_objects,
    parse_osu_file,
    parse_osu_timestamp,
    preview_inject_at_timestamp,
    restore_backup_file,
    transform_hit_objects,
    write_text_atomic,
)
from app_backend.presets import list_wiki_presets, seed_missing_presets
from app_backend.skin_loader import (
    SkinNotFoundError,
    detect_default_skins_dir,
    list_skins,
    load_skin_assets,
)
from app_backend.songs_scanner import detect_osu_songs_dir, scan_songs
from app_backend.storage import Storage
from app_backend.system_info import detect_low_spec_system

APP_VERSION = "3.0.0"
_log = get_logger("api")


def safe_api(fn: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """Wrap a bridge method so exceptions become structured error payloads."""

    @functools.wraps(fn)
    def wrapper(self: "Api", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            data = fn(self, payload or {})
            return {"ok": True, "data": data}
        except Exception as exc:  # noqa: BLE001 - bridge must never raise
            try:
                _log.exception("API method %s failed: %s", fn.__name__, exc)
            except Exception:
                pass
            message = str(exc).strip() or exc.__class__.__name__
            code = getattr(exc, "code", None)
            if isinstance(code, str) and code.strip():
                return {"ok": False, "error": code.strip(), "message": message}
            return {"ok": False, "error": message}

    return wrapper


class Api:
    """Bridge class passed to ``webview.create_window(..., js_api=api)``."""

    def __init__(self, app_dir: Path, resources_dir: Path | None = None) -> None:
        self.app_dir = Path(app_dir)
        self.resources_dir = Path(resources_dir) if resources_dir else self.app_dir
        self.storage = Storage(self.app_dir)
        self.settings: dict[str, Any] = self.storage.load_settings()
        self.i18n = I18n(self.resources_dir / "locales", initial_lang=str(self.settings.get("language", "vi")))
        self.patterns: list[dict[str, Any]] = self.storage.load_patterns()
        self.clipboard = ClipboardWatcher()
        self.clipboard.set_callback(self._push_clipboard_payload)
        self._lock = threading.RLock()
        self._window_ref: Any = None
        self._last_inject: tuple[str, str] | None = None
        self._skins_dir_auto = False
        if not str(self.settings.get("skins_dir", "") or "").strip():
            auto_skins_dir = detect_default_skins_dir()
            if auto_skins_dir:
                self.settings["skins_dir"] = auto_skins_dir
                self._skins_dir_auto = True
                _log.info("Skins dir auto-detected: %s", self._ascii_text(auto_skins_dir))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _ok(data: Any = None) -> dict[str, Any]:
        return {"ok": True, "data": data}

    @staticmethod
    def _ascii_text(value: Any) -> str:
        """Make arbitrary (possibly Unicode) text safe for ASCII-only log/error lines."""
        return str(value).encode("ascii", "backslashreplace").decode("ascii")

    @staticmethod
    def _find(patterns: list[dict[str, Any]], pattern_id: str) -> dict[str, Any] | None:
        for p in patterns:
            if str(p.get("id", "")) == str(pattern_id):
                return p
        return None

    def set_window(self, window: Any) -> None:
        """Keep a reference to the PyWebView window for native dialogs/evaluate_js."""
        self._window_ref = window

    def _window(self) -> Any:
        if self._window_ref is not None:
            return self._window_ref
        try:
            import webview

            if webview.windows:
                return webview.windows[0]
        except Exception:
            return None
        return None

    def _dialog(
        self,
        kind: str,
        file_types: tuple[str, ...] | None = None,
        save_filename: str = "",
        directory: str = "",
    ) -> str:
        """Open a native PyWebView dialog. Returns '' on cancel, raises on failure."""
        window = self._window()
        if window is None:
            raise RuntimeError(
                "Cửa sổ ứng dụng chưa sẵn sàng để mở hộp thoại chọn file/thư mục. "
                "Hãy thử lại sau khi giao diện tải xong."
            )
        import webview

        types = tuple(file_types or ())
        fallback = ("All files (*.*)",)
        if types and kind in ("open", "save"):
            try:
                from webview.util import parse_file_type

                for item in types:
                    parse_file_type(item)
            except Exception as exc:
                # PyWebView's filter parser only allows [\w ] in the label;
                # characters such as '!' make the whole dialog fail.
                _log.warning(
                    "Invalid native dialog file filter %r (%s); using fallback 'All files (*.*)'",
                    types,
                    exc,
                )
                types = fallback

        def _call(dialog_types: tuple[str, ...]) -> Any:
            if kind == "open":
                return window.create_file_dialog(
                    webview.OPEN_DIALOG,
                    directory=directory,
                    allow_multiple=False,
                    file_types=dialog_types,
                )
            if kind == "folder":
                return window.create_file_dialog(webview.FOLDER_DIALOG)
            return window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=directory,
                save_filename=save_filename,
                file_types=dialog_types,
            )

        try:
            try:
                result = _call(types)
            except Exception as exc:
                filter_error = isinstance(exc, ValueError) or "not a valid file filter" in str(exc)
                if types and types != fallback and filter_error:
                    _log.warning(
                        "Native dialog rejected file filter %r (%s); retrying with fallback 'All files (*.*)'",
                        types,
                        exc,
                    )
                    types = fallback
                    result = _call(types)
                else:
                    raise
        except Exception as exc:
            _log.exception("Native file dialog failed (kind=%s)", kind)
            raise RuntimeError(f"Không mở được hộp thoại hệ thống: {exc}") from exc
        if not result:
            return ""
        if isinstance(result, (list, tuple)):
            return str(result[0]) if result else ""
        return str(result)

    def _image_data_url(self, filename: str) -> str:
        base = os.path.basename(str(filename or ""))
        if not base:
            return ""
        path = self.storage.images_dir / base
        if not path.is_file():
            return ""
        mime, _ = mimetypes.guess_type(str(path))
        if not mime:
            mime = "image/png"
        try:
            b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        except Exception as exc:
            _log.exception("Failed to read image %s", path)
            raise RuntimeError(f"Không đọc được ảnh '{base}': {exc}") from exc
        return f"data:{mime};base64,{b64}"

    def _push_clipboard_payload(self, payload: dict[str, Any]) -> None:
        """Push a clipboard detection payload into the WebView using safe JSON."""
        window = self._window()
        if window is None:
            return
        try:
            # ensure_ascii=False preserves Japanese/Vietnamese; json.dumps escapes
            # newlines so multi-line hit objects can never break the JS call.
            js_payload = json.dumps(payload, ensure_ascii=False)
            script = f"window.__ospmClipboard && window.__ospmClipboard({js_payload});"
            window.evaluate_js(script)
        except Exception:
            _log.exception("Failed to push clipboard payload to WebView")

    def start_background_services(self) -> None:
        """Start the clipboard watcher if the user had Auto Clipboard enabled."""
        if bool(self.settings.get("auto_watch_clipboard", False)):
            try:
                self.clipboard.set_enabled(True)
            except Exception:
                _log.exception("Failed to restore clipboard watcher")

    def shutdown(self) -> None:
        """Stop background threads cleanly (called on window closing)."""
        try:
            self.clipboard.shutdown()
        except Exception:
            _log.exception("Failed to stop clipboard watcher")
        _log.info("Application shutdown complete")

    def _persist_patterns(self) -> None:
        self.storage.save_patterns(self.patterns)

    def _persist_settings(self) -> None:
        self.storage.save_settings(self.settings)

    # ------------------------------------------------------------------
    # Bootstrap & persistence
    # ------------------------------------------------------------------

    @safe_api
    def get_bootstrap(self, _payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return {
                "app_version": APP_VERSION,
                "settings": self.settings,
                "patterns": self.patterns,
                "folders": list(self.settings.get("folders", [])),
                "locales": self.i18n.all_catalogs(),
                "system_info": detect_low_spec_system(),
                "presets": list_wiki_presets(),
            }

    @safe_api
    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        incoming = payload.get("settings", payload)
        if not isinstance(incoming, dict):
            raise ValueError("Invalid settings payload.")
        with self._lock:
            previous_dir = str(self.settings.get("skins_dir", "") or "").strip()
            self.storage.save_settings(incoming)
            self.settings = self.storage.load_settings()
            self.i18n.set_language(str(self.settings.get("language", "vi")))
            new_dir = str(self.settings.get("skins_dir", "") or "").strip()
            # Keep auto_detected only while the auto-detected path is still in use.
            if not new_dir or new_dir != previous_dir:
                self._skins_dir_auto = False
            return self.settings

    @safe_api
    def save_patterns(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        incoming = payload.get("patterns", [])
        if not isinstance(incoming, list):
            raise ValueError("Invalid patterns payload.")
        with self._lock:
            self.storage.save_patterns(incoming)
            self.patterns = self.storage.load_patterns()
            return self.patterns

    # ------------------------------------------------------------------
    # Pattern CRUD
    # ------------------------------------------------------------------

    @safe_api
    def create_pattern(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            record = self.storage.create_pattern(
                title=str(payload.get("title", "New Pattern")),
                hit_objects=str(payload.get("hit_objects", "")),
                bpm=payload.get("bpm"),
                cs=float(payload.get("cs", 4.0) or 4.0),
                tags=[str(t) for t in (payload.get("tags") or [])],
                folder=str(payload.get("folder", "") or ""),
                source_map=str(payload.get("source_map", "") or ""),
                notes=str(payload.get("notes", "") or ""),
                before_hit_objects=str(payload.get("before_hit_objects", "") or ""),
            )
            duplicate = self.storage.find_duplicate_by_fingerprint(self.patterns, record["hit_objects"])
            self.patterns.insert(0, record)
            self._persist_patterns()
            return {
                "pattern": record,
                "duplicate_of": duplicate.get("title", "") if duplicate else "",
                "patterns": self.patterns,
            }

    @safe_api
    def delete_pattern(self, payload: dict[str, Any]) -> dict[str, Any]:
        pattern_id = str(payload.get("id", ""))
        with self._lock:
            target = self._find(self.patterns, pattern_id)
            if target is None:
                raise ValueError("Pattern not found.")
            self.storage.delete_image(target.get("screenshot_filename"))
            self.patterns = [p for p in self.patterns if str(p.get("id")) != pattern_id]
            self._persist_patterns()
            return {"patterns": self.patterns, "deleted_id": pattern_id}

    @safe_api
    def duplicate_pattern(self, payload: dict[str, Any]) -> dict[str, Any]:
        pattern_id = str(payload.get("id", ""))
        with self._lock:
            target = self._find(self.patterns, pattern_id)
            if target is None:
                raise ValueError("Pattern not found.")
            copy = self.storage.duplicate_pattern(target)
            self.patterns.insert(0, copy)
            self._persist_patterns()
            return {"pattern": copy, "patterns": self.patterns}

    @safe_api
    def analyze_pattern(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw = str(payload.get("hit_objects", ""))
        return analyze_pattern(raw, bpm=payload.get("bpm"))

    @safe_api
    def apply_transform(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw = str(payload.get("hit_objects", ""))
        if not raw.strip():
            return {"hit_objects": "", "warnings": []}
        new_raw, warnings = transform_hit_objects(
            raw,
            target_offset=payload.get("target_offset"),
            source_bpm=payload.get("source_bpm"),
            target_bpm=payload.get("target_bpm"),
            flip_h=bool(payload.get("flip_h", False)),
            flip_v=bool(payload.get("flip_v", False)),
            shift_x=int(payload.get("shift_x", 0) or 0),
            shift_y=int(payload.get("shift_y", 0) or 0),
            rotate_deg=float(payload.get("rotate_deg", 0.0) or 0.0),
            scale_spatial=float(payload.get("scale_spatial", 1.0) or 1.0),
            bbox_clamp=bool(payload.get("bbox_clamp", True)),
            preserve_slider_shape=bool(payload.get("preserve_slider_shape", True)),
            resnap_divisor=int(payload.get("resnap_divisor", 0) or 0),
            combo_mode=str(payload.get("combo_mode", "keep")),
            hitsound_mode=str(payload.get("hitsound_mode", "keep")),
        )
        return {"hit_objects": new_raw, "warnings": warnings}

    # ------------------------------------------------------------------
    # Presets
    # ------------------------------------------------------------------

    @safe_api
    def list_presets(self, _payload: dict[str, Any]) -> list[dict[str, Any]]:
        return list_wiki_presets()

    @safe_api
    def seed_presets(self, payload: dict[str, Any]) -> dict[str, Any]:
        ids = payload.get("ids")
        preset_ids = [str(i) for i in ids] if isinstance(ids, list) else None
        with self._lock:
            updated, added = seed_missing_presets(self.patterns, preset_ids=preset_ids)
            if added:
                # Persisted records should carry a collection folder immediately so the
                # frontend does not need a reload to categorize newly seeded presets.
                for rec in updated:
                    if "folder" not in rec:
                        rec["folder"] = self.storage._infer_default_folder(rec)
                self.patterns = updated
                self._persist_patterns()
            return {"patterns": self.patterns, "added": added}

    # ------------------------------------------------------------------
    # Songs scanner
    # ------------------------------------------------------------------

    @safe_api
    def detect_songs_dir(self, _payload: dict[str, Any]) -> str:
        return detect_osu_songs_dir()

    @safe_api
    def scan_songs(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        songs_dir = str(payload.get("songs_dir", "") or "")
        if not songs_dir:
            songs_dir = detect_osu_songs_dir()
        if not songs_dir:
            raise ValueError(
                "Không tìm thấy thư mục osu!/Songs. Hãy bấm 'Chọn...' để chỉ đường dẫn thủ công."
            )
        result = scan_songs(songs_dir, max_files=int(payload.get("max_files", 8000) or 8000))
        _log.info("Songs scan OK: dir=%s found=%d", songs_dir, len(result))
        return result

    # ------------------------------------------------------------------
    # .osu loading, extraction, injection
    # ------------------------------------------------------------------

    @safe_api
    def pick_osu_file(self, _payload: dict[str, Any]) -> dict[str, Any] | None:
        songs_dir = str(self.settings.get("songs_dir", "") or "").strip()
        directory = songs_dir if songs_dir and os.path.isdir(songs_dir) else ""
        path = self._dialog(
            "open",
            ("osu Beatmap (*.osu)", "All files (*.*)"),
            directory=directory,
        )
        if not path:
            return None
        return self._load_osu_path(path)

    @safe_api
    def load_osu_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._load_osu_path(str(payload.get("path", "")))

    def _load_osu_path(self, path: str) -> dict[str, Any]:
        cleaned = str(path or "").strip().strip('"').strip("'")
        if not cleaned or not os.path.isfile(cleaned):
            raise FileNotFoundError(f"Không tìm thấy file .osu: {cleaned or path}")
        abs_path = os.path.abspath(cleaned)
        try:
            # newline='' preserves the original CRLF/LF line endings.
            with open(abs_path, "r", encoding="utf-8-sig", newline="") as f:
                content = f.read()
        except UnicodeDecodeError as exc:
            _log.exception("Unicode decode error reading .osu: %s", abs_path)
            raise ValueError(
                f"Không đọc được file .osu (UnicodeDecodeError): {abs_path} — {exc}"
            ) from exc
        except PermissionError as exc:
            _log.exception("Permission denied reading .osu: %s", abs_path)
            raise PermissionError(
                f"Không đọc được file .osu (PermissionError): {abs_path}. "
                "File có thể đang bị osu! hoặc ứng dụng khác khóa."
            ) from exc
        except OSError as exc:
            _log.exception("OS error reading .osu: %s", abs_path)
            raise OSError(f"Không đọc được file .osu (OSError): {abs_path} — {exc}") from exc
        meta = parse_osu_file(content)
        meta["path"] = abs_path
        meta["content"] = content
        return meta

    @safe_api
    def extract_range(self, payload: dict[str, Any]) -> dict[str, Any]:
        content = str(payload.get("content", ""))
        start = payload.get("start_ms")
        end = payload.get("end_ms")
        start_ms = int(start) if start not in (None, "") else None
        end_ms = int(end) if end not in (None, "") else None
        if content:
            meta = parse_osu_file(content)
            source = str(meta.get("hit_objects", ""))
        else:
            source = str(payload.get("hit_objects", ""))
        extracted = extract_time_range(source, start_ms, end_ms)
        objs, _ = parse_hit_objects(extracted)
        return {"hit_objects": extracted, "count": len(objs)}

    @safe_api
    def extract_clipboard(self, payload: dict[str, Any]) -> dict[str, Any]:
        content = str(payload.get("content", "") or "")
        editor_text = str(payload.get("editor_text", "") or "")
        if not editor_text:
            editor_text = read_clipboard_text()
        normalized = normalize_clipboard_text(editor_text)
        parsed = parse_clipboard_payload(normalized)
        kind = parsed.get("kind")

        # Raw hit object lines (from editor copy or a raw .osu snippet) win over
        # any timestamp heuristics – every valid line is kept in original order.
        if kind == "hitobjects":
            hit_objects = str(parsed["hit_objects"])
            count = int(parsed["count"])
            bpm: Any = None
            cs = 4.0
            source_map = ""
            if content:
                try:
                    meta = parse_osu_file(content)
                    bpm = meta.get("bpm")
                    cs = meta.get("cs", 4.0)
                    source_map = meta.get("source_map", "")
                except Exception:
                    _log.exception("extract_clipboard: could not parse loaded .osu metadata")
            return {
                "hit_objects": hit_objects,
                "count": count,
                "bpm": bpm,
                "cs": cs,
                "source_map": source_map,
                "start_ms": parsed.get("start_ms", 0),
                "kind": "hitobjects",
                "note": "",
            }

        # osu! editor copy with only a timestamp string: requires a loaded .osu
        # map to resolve the selected objects. Never pretend it is a pattern.
        if kind == "editor_timestamp":
            note = str(parsed.get("note") or "")
            if not content:
                raise ValueError(
                    (note + " " if note else "")
                    + "Hãy mở file .osu tương ứng trước, hoặc copy trực tiếp các dòng HitObjects."
                )
            result = extract_from_osu_by_editor_string(content, normalized)
            return {
                "hit_objects": result["hit_objects"],
                "count": result["count"],
                "bpm": result.get("bpm"),
                "cs": result.get("cs", 4.0),
                "source_map": result.get("source_map", ""),
                "start_ms": result.get("start_ms", 0),
                "kind": "editor_timestamp",
                "note": "",
            }

        raise ValueError(str(parsed.get("note") or "Clipboard không chứa hit object hợp lệ."))

    @safe_api
    def check_overlaps(self, payload: dict[str, Any]) -> dict[str, Any]:
        content = str(payload.get("content", ""))
        raw = str(payload.get("hit_objects", ""))
        if not content:
            raise ValueError("No .osu content loaded.")
        issues = detect_overlaps(content, raw)
        return {
            "issues": issues,
            "times": sorted({int(i["time"]) for i in issues if "time" in i}),
        }

    @safe_api
    def inject_to_beatmap(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw = str(payload.get("hit_objects", "") or "")
        replace_range = bool(payload.get("replace_range", False))
        mode = payload.get("mode")
        resolved_mode = _resolve_inject_mode(replace_range, str(mode) if mode else None)
        path = str(payload.get("path", "") or "").strip()
        output_path = str(payload.get("output_path", "") or "").strip()

        if not raw.strip():
            raise ValueError("Dữ liệu pattern rỗng: không có hit object nào để inject.")

        # Flow A2: inject into an exported copy (content supplied by frontend).
        if output_path:
            content = str(payload.get("content", "") or "")
            if not content.strip():
                raise ValueError("Thiếu nội dung .osu gốc để tạo bản sao đã inject.")
            cleaned_out = output_path.strip().strip('"').strip("'")
            if not cleaned_out.lower().endswith(".osu"):
                cleaned_out += ".osu"
            out_abs = os.path.abspath(cleaned_out)
            try:
                updated, count = inject_into_osu_content(
                    content, raw, replace_range=replace_range, mode=resolved_mode
                )
            except Exception:
                _log.exception("Inject-to-copy validation failed (output=%s mode=%s)", out_abs, resolved_mode)
                raise
            backup_path = ""
            backup_created = False
            if os.path.isfile(out_abs):
                backup_path = out_abs + ".bak"
                try:
                    shutil.copy2(out_abs, backup_path)
                    backup_created = True
                except PermissionError as exc:
                    _log.exception("Inject-to-copy backup permission error: %s", backup_path)
                    raise PermissionError(
                        f"Không tạo được bản sao lưu .osu.bak (PermissionError): {backup_path}. "
                        "File có thể đang bị ứng dụng khác khóa hoặc chỉ đọc."
                    ) from exc
                except OSError as exc:
                    _log.exception("Inject-to-copy backup OS error: %s", backup_path)
                    raise OSError(f"Không tạo được bản sao lưu .osu.bak: {backup_path} — {exc}") from exc
            try:
                write_text_atomic(out_abs, updated)
            except PermissionError as exc:
                _log.exception("Inject-to-copy write permission error: %s", out_abs)
                raise PermissionError(
                    f"Không ghi được file .osu (PermissionError): {out_abs}. "
                    "File có thể đang bị osu! hoặc chương trình khác khóa, hoặc đang ở chế độ chỉ đọc."
                ) from exc
            except OSError as exc:
                _log.exception("Inject-to-copy write OS error: %s", out_abs)
                raise OSError(f"Không ghi được file .osu (OSError): {out_abs} — {exc}") from exc
            _log.info(
                "Inject copy OK: target=%s mode=%s inserted=%d backup=%s",
                out_abs,
                resolved_mode,
                count,
                backup_path or "(none)",
            )
            return {
                "inserted_count": count,
                "target_path": out_abs,
                "output_path": out_abs,
                "backup_path": backup_path,
                "backup_created": backup_created,
                "mode": resolved_mode,
                "overlaps": [],
            }

        # Flow A1 / B: inject directly into a local .osu file (picker or Songs list).
        if not path:
            raise ValueError("Chưa chọn file .osu đích để inject.")
        result = inject_into_osu_file_on_disk(
            path, raw, replace_range=replace_range, mode=resolved_mode
        )
        return result

    # ------------------------------------------------------------------
    # Timestamp export / inject
    # ------------------------------------------------------------------

    @safe_api
    def parse_timestamp(self, payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text", "") or "")
        ms = parse_osu_timestamp(text)
        return {
            "valid": ms is not None,
            "ms": ms,
            "formatted": format_osu_timestamp(ms) if ms is not None else "",
        }

    @safe_api
    def check_osu_target(self, payload: dict[str, Any]) -> dict[str, Any]:
        cleaned = str(payload.get("path", "") or "").strip().strip('"').strip("'")
        abs_path = os.path.abspath(os.path.expanduser(cleaned)) if cleaned else ""
        exists = bool(abs_path and os.path.isfile(abs_path))
        return {
            "path": abs_path,
            "exists": exists,
            "backup_available": bool(exists and os.path.isfile(abs_path + ".bak")),
            "file_name": os.path.basename(abs_path) if abs_path else "",
        }

    @safe_api
    def preview_export_inject(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload.get("path", "") or "").strip().strip('"').strip("'")
        raw = str(payload.get("hit_objects", "") or "")
        force_nc = bool(payload.get("force_new_combo_first", True))
        target = payload.get("target_ms")
        if not path:
            raise ValueError("Chưa chọn file .osu đích để xuất / tiêm.")
        abs_path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f"Không tìm thấy file .osu đích: {abs_path}")
        if target in (None, ""):
            raise ValueError("Chưa có timestamp đích hợp lệ.")
        try:
            target_ms = int(round(float(target)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Timestamp đích không hợp lệ: {target}") from exc
        result = preview_inject_at_timestamp(
            abs_path, raw, target_ms, force_new_combo_first=force_nc
        )
        if not result.get("ok"):
            raise ValueError(str(result.get("error") or "Không xem trước được."))
        summary = {k: v for k, v in result.items() if k not in ("ok", "updated_content")}
        summary["target_path"] = abs_path
        summary["file_name"] = os.path.basename(abs_path)
        summary["backup_available"] = os.path.isfile(abs_path + ".bak")
        return summary

    @safe_api
    def export_inject_osu(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload.get("path", "") or "").strip().strip('"').strip("'")
        raw = str(payload.get("hit_objects", "") or "")
        force_nc = bool(payload.get("force_new_combo_first", True))
        target = payload.get("target_ms")
        if not path:
            raise ValueError("Chưa chọn file .osu đích để xuất / tiêm.")
        abs_path = os.path.abspath(os.path.expanduser(path))
        if target in (None, ""):
            raise ValueError("Chưa có timestamp đích hợp lệ.")
        try:
            target_ms = int(round(float(target)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Timestamp đích không hợp lệ: {target}") from exc
        result = inject_pattern_at_timestamp(
            abs_path, raw, target_ms, force_new_combo_first=force_nc
        )
        if not result.get("ok"):
            raise ValueError(str(result.get("error") or "Không xuất / tiêm được vào .osu."))
        with self._lock:
            self.settings["last_export_timestamp_ms"] = target_ms
            self.settings["last_export_osu_path"] = abs_path
            self.settings["export_force_new_combo"] = force_nc
            self._persist_settings()
            self._last_inject = (
                str(result.get("target_path") or abs_path),
                str(result.get("backup_path") or (abs_path + ".bak")),
            )
        return {k: v for k, v in result.items() if k != "ok"}

    @safe_api
    def undo_last_inject(self, payload: dict[str, Any]) -> dict[str, Any]:
        requested = str(payload.get("path", "") or "").strip().strip('"').strip("'")
        target = ""
        backup = ""
        if requested:
            target = os.path.abspath(os.path.expanduser(requested))
            backup = target + ".bak"
            self._last_inject = (target, backup)
        elif self._last_inject:
            target, backup = self._last_inject
        else:
            saved = str(self.settings.get("last_export_osu_path", "") or "").strip()
            if saved:
                target = os.path.abspath(os.path.expanduser(saved))
                backup = target + ".bak"
        if not target or not os.path.isfile(target):
            raise FileNotFoundError(f"Không tìm thấy file .osu đích: {target or requested}")
        if not os.path.isfile(backup):
            raise FileNotFoundError(f"Không tìm thấy file .osu.bak để hoàn tác: {backup}")
        restore_backup_file(target, backup)
        self._last_inject = None
        _log.info("Undo inject OK: target=%s backup=%s", target, backup)
        return {
            "restored": True,
            "target_path": target,
            "backup_path": backup,
            "file_name": os.path.basename(target),
        }

    @safe_api
    def open_exported_file(self, payload: dict[str, Any]) -> bool:
        """Open a generated file with the OS default handler (no shell subprocess)."""
        path = str(payload.get("path", "") or "").strip().strip('"').strip("'")
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"Không tìm thấy file: {path}")
        if sys.platform == "win32":
            os.startfile(os.path.abspath(path))  # type: ignore[attr-defined]
            return True
        raise RuntimeError("Mở file bằng ứng dụng mặc định chỉ được hỗ trợ trên Windows.")

    # ------------------------------------------------------------------
    # Import / export
    # ------------------------------------------------------------------

    @safe_api
    def import_patterns(self, payload: dict[str, Any]) -> dict[str, Any]:
        kind = str(payload.get("kind", "json"))
        path = str(payload.get("path", ""))
        skip_dup = bool(payload.get("skip_duplicates", True))
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"File not found: {path}")

        if kind == "osupack":
            records = import_osupack_file(path, str(self.storage.images_dir))
        elif kind == "osu":
            content = Path(path).read_text(encoding="utf-8-sig")
            meta = parse_osu_file(content)
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            records = [
                {
                    "schema_version": 2,
                    "id": f"pat_import_{os.urandom(4).hex()}",
                    "title": meta.get("title") or Path(path).stem,
                    "folder": "",
                    "tags": ["imported"],
                    "bpm": meta.get("bpm"),
                    "cs": meta.get("cs", 4.0),
                    "source_map": meta.get("source_map", ""),
                    "notes": f"Imported from {Path(path).name}",
                    "hit_objects": meta.get("hit_objects", ""),
                    "screenshot_filename": None,
                    "created_at": now,
                    "updated_at": now,
                }
            ]
        else:
            records = import_json_file(path)

        added = 0
        skipped = 0
        with self._lock:
            for raw_rec in records:
                rec = dict(raw_rec)
                ho = str(rec.get("hit_objects", ""))
                if skip_dup and ho and self.storage.find_duplicate_by_fingerprint(self.patterns, ho):
                    skipped += 1
                    continue
                rec.setdefault("folder", "")
                rec.setdefault("id", f"pat_{os.urandom(4).hex()}")
                if ho:
                    rec["fingerprint"] = compute_pattern_hash(ho)
                self.patterns.insert(0, rec)
                added += 1
            if added:
                self._persist_patterns()
            return {"patterns": self.patterns, "added": added, "skipped": skipped}

    @safe_api
    def export_patterns(self, payload: dict[str, Any]) -> dict[str, Any]:
        fmt = str(payload.get("format", "html"))
        output_path = str(payload.get("output_path", ""))
        patterns = payload.get("patterns")
        if not output_path:
            raise ValueError("No output path provided.")
        if not isinstance(patterns, list):
            patterns = self.patterns
        title = str(payload.get("title", "osu! Pattern Library Export"))
        try:
            if fmt == "html":
                templates_dir = self.resources_dir / "templates"
                if not (templates_dir / "export_template.html").is_file():
                    raise FileNotFoundError(
                        f"Không tìm thấy templates/export_template.html tại: {templates_dir}"
                    )
                export_html_file(
                    output_path,
                    patterns,
                    str(self.storage.images_dir),
                    str(templates_dir),
                    export_title=title,
                )
            elif fmt == "json":
                export_json_file(output_path, patterns)
            elif fmt == "osupack":
                export_osupack_file(output_path, patterns, str(self.storage.images_dir))
            elif fmt == "txt":
                export_txt_file(output_path, patterns)
            else:
                raise ValueError(f"Unsupported export format: {fmt}")
        except PermissionError as exc:
            _log.exception("Export permission error: %s", output_path)
            raise PermissionError(
                f"Không ghi được file xuất (PermissionError): {output_path}. "
                "File có thể đang mở trong ứng dụng khác hoặc thư mục chỉ đọc."
            ) from exc
        except OSError as exc:
            _log.exception("Export OS error: %s", output_path)
            raise OSError(f"Không ghi được file xuất (OSError): {output_path} — {exc}") from exc
        _log.info("Export OK: format=%s path=%s count=%d", fmt, output_path, len(patterns))
        return {"path": output_path, "count": len(patterns)}

    @safe_api
    def export_html(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Convenience wrapper kept for API parity: export the selected/all patterns as HTML."""
        data = dict(payload or {})
        data.setdefault("format", "html")
        return self.export_patterns(data)

    # ------------------------------------------------------------------
    # Custom skins (osu!/Skins)
    # ------------------------------------------------------------------

    def _current_skins_dir(self, explicit: str = "") -> tuple[str, bool]:
        """Return ``(skins_dir, auto_detected)``; empty dir tries osu!'s default."""
        text = str(explicit or "").strip()
        if text:
            return text, False
        current = str(self.settings.get("skins_dir", "") or "").strip()
        if current:
            return current, bool(self._skins_dir_auto)
        auto_dir = detect_default_skins_dir()
        if auto_dir:
            self.settings["skins_dir"] = auto_dir
            self._skins_dir_auto = True
            return auto_dir, True
        return "", False

    def _skins_info_payload(self, skins_dir: str, auto_detected: bool) -> dict[str, Any]:
        skins = list_skins(skins_dir) if skins_dir else []
        return {"skins_dir": skins_dir, "auto_detected": auto_detected, "skins": skins}

    @safe_api
    def get_skins_info(self, _payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            skins_dir, auto_detected = self._current_skins_dir()
            info = self._skins_info_payload(skins_dir, auto_detected)
            _log.info(
                "Skins info: dir=%s auto=%s count=%d",
                self._ascii_text(skins_dir),
                auto_detected,
                len(info["skins"]),
            )
            return info

    @safe_api
    def pick_skins_dir(self, _payload: dict[str, Any]) -> dict[str, Any]:
        path = self._dialog("folder")
        with self._lock:
            chosen = str(path or "").strip().strip('"').strip("'")
            if chosen:
                chosen = os.path.abspath(chosen)
                self.settings["skins_dir"] = chosen
                self._skins_dir_auto = False
                self._persist_settings()
                _log.info("Skins dir picked: %s", self._ascii_text(chosen))
            skins_dir, auto_detected = self._current_skins_dir()
            return self._skins_info_payload(skins_dir, auto_detected)

    @safe_api
    def rescan_skins(self, payload: dict[str, Any]) -> dict[str, Any]:
        explicit = str(payload.get("skins_dir", "") or "").strip()
        with self._lock:
            if explicit:
                chosen = os.path.abspath(explicit)
                if chosen != str(self.settings.get("skins_dir", "") or "").strip():
                    self.settings["skins_dir"] = chosen
                    self._skins_dir_auto = False
                    self._persist_settings()
            skins_dir, auto_detected = self._current_skins_dir()
            info = self._skins_info_payload(skins_dir, auto_detected)
            _log.info(
                "Skins rescan: dir=%s count=%d",
                self._ascii_text(skins_dir),
                len(info["skins"]),
            )
            return info

    @safe_api
    def load_skin(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        skin_name = str(payload.get("skin_name", payload.get("name", "")) or "").strip()
        raw_prefer = payload.get("prefer_hd", True)
        if isinstance(raw_prefer, str):
            prefer_hd = raw_prefer.strip().lower() not in ("0", "false", "no", "off", "")
        else:
            prefer_hd = bool(raw_prefer)
        if not skin_name:
            return None
        with self._lock:
            skins_dir, _ = self._current_skins_dir()
            target_path = ""
            if skins_dir:
                for item in list_skins(skins_dir):
                    if str(item.get("name", "")).lower() == skin_name.lower():
                        target_path = str(item.get("path", ""))
                        break
            if not target_path:
                _log.warning(
                    "Skin not found: name=%s dir=%s",
                    self._ascii_text(skin_name),
                    self._ascii_text(skins_dir),
                )
                raise SkinNotFoundError(f"SKIN_NOT_FOUND: skin not found: {self._ascii_text(skin_name)}")
            try:
                data = load_skin_assets(target_path, prefer_hd=prefer_hd)
            except SkinNotFoundError as exc:
                _log.warning(
                    "Skin directory unavailable: name=%s (%s)",
                    self._ascii_text(skin_name),
                    exc.__class__.__name__,
                )
                raise SkinNotFoundError(
                    f"SKIN_NOT_FOUND: skin not found: {self._ascii_text(skin_name)}"
                ) from exc
            except OSError as exc:
                _log.warning(
                    "Skin load OS error: name=%s (%s)",
                    self._ascii_text(skin_name),
                    exc.__class__.__name__,
                )
                raise SkinNotFoundError(
                    f"SKIN_NOT_FOUND: skin not found: {self._ascii_text(skin_name)}"
                ) from exc
            _log.info(
                "Skin loaded: name=%s is_hd=%s prefer_hd=%s",
                self._ascii_text(skin_name),
                bool(data.get("is_hd_mode")),
                prefer_hd,
            )
            return data

    # ------------------------------------------------------------------
    # File pickers & images
    # ------------------------------------------------------------------

    @safe_api
    def pick_folder(self, payload: dict[str, Any]) -> str:
        return self._dialog("folder")

    @safe_api
    def pick_open_file(self, payload: dict[str, Any]) -> str:
        kind = str(payload.get("kind", "json"))
        types = {
            "json": ("JSON (*.json)", "All files (*.*)"),
            "osupack": ("osu Pattern Pack (*.osupack;*.zip)", "All files (*.*)"),
            "osu": ("osu Beatmap (*.osu)", "All files (*.*)"),
        }.get(kind, ("All files (*.*)",))
        return self._dialog("open", types)

    @safe_api
    def pick_save_path(self, payload: dict[str, Any]) -> str:
        default_name = str(payload.get("default_name", "export"))
        file_types = payload.get("file_types")
        types = tuple(str(t) for t in file_types) if isinstance(file_types, list) else ()
        return self._dialog("save", types or None, save_filename=default_name)

    @safe_api
    def pick_image(self, _payload: dict[str, Any]) -> dict[str, Any] | None:
        path = self._dialog("open", ("Images (*.png;*.jpg;*.jpeg;*.webp;*.bmp)", "All files (*.*)"))
        if not path:
            return None
        filename = self.storage.save_image_file(path)
        return {"filename": filename, "data_url": self._image_data_url(filename)}

    @safe_api
    def paste_image(self, _payload: dict[str, Any]) -> dict[str, Any] | None:
        try:
            from PIL import Image, ImageGrab
        except Exception as exc:
            _log.exception("Pillow/ImageGrab unavailable")
            raise RuntimeError(f"Không thể đọc ảnh từ Clipboard vì thiếu Pillow: {exc}") from exc
        try:
            grabbed = ImageGrab.grabclipboard()
        except Exception as exc:
            # Empty clipboard / unsupported format is common; return None so the
            # UI can show its "no image in clipboard" warning.
            _log.warning("ImageGrab.grabclipboard failed: %s", exc)
            return None
        if isinstance(grabbed, list) and grabbed:
            filename = self.storage.save_image_file(str(grabbed[0]))
            return {"filename": filename, "data_url": self._image_data_url(filename)}
        if isinstance(grabbed, Image.Image):
            filename = self.storage.save_pil_image(grabbed)
            return {"filename": filename, "data_url": self._image_data_url(filename)}
        return None

    @safe_api
    def open_image_data_url(self, payload: dict[str, Any]) -> str:
        return self._image_data_url(str(payload.get("filename", "")))

    @safe_api
    def delete_image(self, payload: dict[str, Any]) -> bool:
        self.storage.delete_image(str(payload.get("filename", "")))
        return True

    # ------------------------------------------------------------------
    # Clipboard
    # ------------------------------------------------------------------

    @safe_api
    def set_clipboard_watch(self, payload: dict[str, Any]) -> bool:
        enabled = bool(payload.get("enabled", False))
        self.clipboard.set_callback(self._push_clipboard_payload)
        self.clipboard.set_enabled(enabled)
        self.settings["auto_watch_clipboard"] = enabled
        self._persist_settings()
        _log.info("Clipboard watcher %s", "enabled" if enabled else "disabled")
        return enabled

    @safe_api
    def poll_clipboard(self, _payload: dict[str, Any]) -> dict[str, Any]:
        return self.clipboard.poll()

    @safe_api
    def get_clipboard(self, _payload: dict[str, Any]) -> str:
        return read_clipboard_text()

    @safe_api
    def set_clipboard_text(self, payload: dict[str, Any]) -> bool:
        text = str(payload.get("text", ""))
        ok = write_clipboard_text(text)
        if not ok:
            raise RuntimeError(
                "Không ghi được vào Clipboard (clipboard có thể đang bị ứng dụng khác khóa)."
            )
        return True

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------

    @safe_api
    def get_app_paths(self, _payload: dict[str, Any]) -> dict[str, str]:
        return {
            "app_dir": str(self.app_dir),
            "data_dir": str(self.storage.data_dir),
            "images_dir": str(self.storage.images_dir),
            "resources_dir": str(self.resources_dir),
            "log_file": str(self.storage.data_dir / "app.log"),
        }

    @safe_api
    def system_info(self, _payload: dict[str, Any]) -> dict[str, Any]:
        return detect_low_spec_system()

    @safe_api
    def get_locales(self, _payload: dict[str, Any]) -> dict[str, Any]:
        return self.i18n.all_catalogs()

    @safe_api
    def get_versions(self, _payload: dict[str, Any]) -> dict[str, str]:
        import platform

        return {
            "app": APP_VERSION,
            "python": platform.python_version(),
            "platform": platform.platform(),
        }
