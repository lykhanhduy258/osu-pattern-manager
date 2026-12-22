"""Pure Win32 clipboard reader/writer and background watcher.

No PowerShell, cmd.exe, tkinter or other subprocesses are used – so nothing
can flash a console window on Windows.

The watcher polls ``user32.GetClipboardSequenceNumber()`` (cheap, no clipboard
read) and only opens the clipboard when the sequence number actually changed.
All ctypes functions declare explicit ``argtypes``/``restype`` (with
``c_void_p`` for 64-bit handles) to avoid segfaults on 64-bit Windows.
"""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
from typing import Any, Callable

from app_backend.logger import get_logger
from app_backend.osu_parser import (
    format_osu_timestamp,
    normalize_clipboard_text,
    parse_clipboard_payload,
    parse_osu_timestamp,
)

_log = get_logger("clipboard_watcher")

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
_OPEN_RETRIES = 3
_OPEN_RETRY_DELAY = 0.02  # 20 ms
_POLL_INTERVAL = 0.25  # seconds – very light on CPU

_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    _user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = ctypes.c_void_p
    _user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p
    _user32.GetClipboardSequenceNumber.argtypes = []
    _user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p
    _kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalFree.restype = ctypes.c_void_p


def _open_clipboard_with_retry() -> bool:
    """Open the clipboard, retrying briefly if another app (osu!) holds it."""
    if not _IS_WINDOWS:
        return False
    for attempt in range(_OPEN_RETRIES):
        if _user32.OpenClipboard(None):
            return True
        if attempt < _OPEN_RETRIES - 1:
            time.sleep(_OPEN_RETRY_DELAY)
    return False


def _read_clipboard_windows() -> str | None:
    """Read CF_UNICODETEXT via Win32 API.

    Returns:
      * the clipboard text (possibly '') when the clipboard was opened,
      * ``None`` when the clipboard stayed locked by another application
        after the short retry window – callers can retry on the next tick.
    """
    if not _IS_WINDOWS:
        return ""
    if not _open_clipboard_with_retry():
        return None
    try:
        if not _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return str(ctypes.wstring_at(pointer) or "")
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        # Always release the clipboard, even if locking/reading failed.
        try:
            _user32.CloseClipboard()
        except Exception:
            pass


def _write_clipboard_windows(text: str) -> bool:
    """Write CF_UNICODETEXT via Win32 API (no Set-Clipboard subprocess)."""
    if not _IS_WINDOWS:
        return False
    data = str(text or "")
    buffer = ctypes.create_unicode_buffer(data + "\0")
    size = ctypes.sizeof(buffer)
    handle = None
    try:
        handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            _kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(pointer, buffer, size)
        finally:
            _kernel32.GlobalUnlock(handle)

        if not _open_clipboard_with_retry():
            _kernel32.GlobalFree(handle)
            return False
        try:
            if not _user32.EmptyClipboard():
                _kernel32.GlobalFree(handle)
                return False
            result = _user32.SetClipboardData(CF_UNICODETEXT, handle)
            if not result:
                _kernel32.GlobalFree(handle)
                return False
            # Ownership transferred to the clipboard on success.
            handle = None
            return True
        finally:
            try:
                _user32.CloseClipboard()
            except Exception:
                pass
    except Exception:
        _log.exception("Failed to write clipboard text via Win32")
        if handle:
            try:
                _kernel32.GlobalFree(handle)
            except Exception:
                pass
        return False


def get_sequence_number() -> int:
    """Return the Win32 clipboard sequence number (0 on non-Windows)."""
    if not _IS_WINDOWS:
        return 0
    try:
        return int(_user32.GetClipboardSequenceNumber())
    except Exception:
        return 0


def read_clipboard_text() -> str:
    """Best-effort clipboard text reader (pure Win32 on Windows)."""
    if _IS_WINDOWS:
        try:
            return _read_clipboard_windows() or ""
        except Exception:
            _log.exception("Failed to read clipboard text via Win32")
            return ""
    # Non-Windows: safe no-op fallback (no tkinter, no subprocess).
    return ""


def write_clipboard_text(text: str) -> bool:
    """Write text to the clipboard (pure Win32 on Windows)."""
    if _IS_WINDOWS:
        return _write_clipboard_windows(text)
    return False


class ClipboardWatcher:
    """Background thread watching clipboard changes through the Win32 sequence number.

    A single thread is ever created; ``set_enabled(False)``/``shutdown()`` stop
    and join it cleanly so the frozen .exe leaves no zombie process behind.
    """

    def __init__(self) -> None:
        self.enabled = False
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_sequence = 0
        self._last_text = ""
        self._last_timestamp_ms: int | None = None
        self._pending: dict[str, Any] | None = None
        self._on_detect: Callable[[dict[str, Any]], None] | None = None
        self._last_logged_error = 0.0

    # ------------------------------------------------------------------
    # Callback / lifecycle
    # ------------------------------------------------------------------

    def set_callback(self, callback: Callable[[dict[str, Any]], None] | None) -> None:
        with self._lock:
            self._on_detect = callback

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled:
            with self._lock:
                if self.enabled and self._thread is not None and self._thread.is_alive():
                    return
                self.enabled = True
                self._pending = None
                self._prime()
                self._stop_event = threading.Event()
                thread = threading.Thread(
                    target=self._run,
                    name="ospm-clipboard-watcher",
                    daemon=True,
                )
                self._thread = thread
                thread.start()
        else:
            with self._lock:
                self.enabled = False
                event = self._stop_event
                thread = self._thread
                self._thread = None
            event.set()
            if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.5)

    def shutdown(self) -> None:
        self.set_enabled(False)

    def _prime(self) -> None:
        """Record the current clipboard so existing content is not reported."""
        self._last_sequence = get_sequence_number()
        self._last_text = normalize_clipboard_text(read_clipboard_text())
        self._last_timestamp_ms = None

    # ------------------------------------------------------------------
    # Worker
    # ------------------------------------------------------------------

    def _run(self) -> None:
        stop = self._stop_event
        while not stop.is_set():
            try:
                if _IS_WINDOWS:
                    sequence = get_sequence_number()
                    if sequence != self._last_sequence:
                        raw = _read_clipboard_windows()
                        if raw is None:
                            # Clipboard is temporarily locked (e.g. by osu!).
                            # Keep the old sequence so the next tick retries.
                            stop.wait(_OPEN_RETRY_DELAY)
                            continue
                        self._last_sequence = sequence
                        normalized = normalize_clipboard_text(raw)
                        if not normalized:
                            # Clipboard holds an image / file list etc.
                            self._last_text = ""
                            self._last_timestamp_ms = None
                        elif normalized != self._last_text:
                            self._last_text = normalized
                            payload = self._detect_payload(normalized, sequence)
                            if payload is not None:
                                with self._lock:
                                    self._pending = payload
                                    callback = self._on_detect
                                if callback is not None:
                                    try:
                                        callback(payload)
                                    except Exception:
                                        _log.exception("Clipboard detect callback failed")
            except Exception as exc:  # noqa: BLE001 - watcher thread must survive
                now = time.monotonic()
                if now - self._last_logged_error > 5.0:
                    self._last_logged_error = now
                    _log.exception("Clipboard watcher loop error: %s", exc)
            stop.wait(_POLL_INTERVAL)

    def _detect_payload(self, normalized: str, sequence: int) -> dict[str, Any] | None:
        """Classify a clipboard change: hit objects first, else a strict timestamp.

        Consecutive copies of the same timestamp (even with different combo
        numbers in the editor string) are deduplicated. Query strings are
        serialized with ``ensure_ascii=False`` so Vietnamese/Japanese text stays
        intact when pushed to the WebView.
        """
        if not normalized:
            self._last_timestamp_ms = None
            return None

        parsed = parse_clipboard_payload(normalized)
        if parsed.get("kind") == "hitobjects":
            self._last_timestamp_ms = None
            parsed["sequence"] = sequence
            parsed["id"] = f"{sequence}"
            return parsed

        # Auto-clipboard timestamp: require the colon syntax of osu! Editor
        # (plain integers such as "42050" are only accepted via parse_timestamp
        # from the explicit UI input, never auto-classified).
        timestamp_ms: int | None = None
        if "\n" not in normalized and ":" in normalized:
            timestamp_ms = parse_osu_timestamp(normalized)
        if timestamp_ms is None:
            self._last_timestamp_ms = None
            return None
        if self._last_timestamp_ms == timestamp_ms:
            return None
        self._last_timestamp_ms = timestamp_ms
        payload: dict[str, Any] = {
            "kind": "timestamp_detected",
            "id": f"{sequence}",
            "sequence": sequence,
            "count": 0,
            "hit_objects": "",
            "text": normalized,
            "lines": [],
            "start_ms": timestamp_ms,
            "timestamp_ms": timestamp_ms,
            "formatted": format_osu_timestamp(timestamp_ms),
            "note": "",
        }
        _log.info(
            "Clipboard timestamp detected: ms=%d payload=%s",
            timestamp_ms,
            json.dumps(payload, ensure_ascii=False),
        )
        return payload

    # ------------------------------------------------------------------
    # Frontend polling fallback
    # ------------------------------------------------------------------

    def poll(self) -> dict[str, Any]:
        """Return new pending payload (if any) plus current clipboard state."""
        if not self.enabled:
            return {"enabled": False, "detected": None, "clipboard": "", "payload": None}
        with self._lock:
            payload = self._pending
            self._pending = None
            last_text = self._last_text
        detected: str | None = None
        if payload:
            detected = str(payload.get("hit_objects") or payload.get("text") or "")
        return {
            "enabled": True,
            "detected": detected,
            "clipboard": last_text,
            "payload": payload,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            payload = self._pending
            last_text = self._last_text
        return {
            "enabled": self.enabled,
            "detected": (payload.get("hit_objects") or payload.get("text")) if payload else None,
            "clipboard": last_text,
            "payload": payload,
        }
