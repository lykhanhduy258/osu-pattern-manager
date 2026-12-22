"""Entry point for osu! Pattern Manager (Desktop Edition, PyWebView + React)."""

from __future__ import annotations

import os
import sys

# Force UTF-8 across the whole process (source, config/log files, WebView bridge,
# and console streams) before any other module is imported.
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream_name in ("stdout", "stderr"):
    _stream = getattr(sys, _stream_name, None)
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass
del _stream_name, _stream

from pathlib import Path  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app_backend import paths  # noqa: E402

DARK_BG = "#0F1116"
LIGHT_BG = "#F2F4F8"
APP_USER_MODEL_ID = "com.osupatternmanager.desktop.v1"


def app_dir() -> Path:
    """Writable application directory (next to the .exe when frozen)."""
    return paths.app_dir()


def resources_dir() -> Path:
    """Bundled read-only resources (PyInstaller temp dir when frozen)."""
    return paths.resource_dir()


def ensure_user_data() -> list[str]:
    """Create data/ next to the app and seed missing files from bundled resources."""
    return paths.ensure_user_data()


def resolve_frontend() -> str:
    """Return the URL/path used by the WebView window."""
    for idx, arg in enumerate(sys.argv):
        if arg == "--dev" and idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
        if arg.startswith("--dev="):
            return arg.split("=", 1)[1]
    candidate = resources_dir() / "frontend" / "dist" / "index.html"
    if candidate.is_file():
        return candidate.as_uri()
    return ""


def resolve_icon() -> str:
    """Return the path to the app icon, or "" when no icon file is available.

    Checks ``sys._MEIPASS`` first (PyInstaller onefile), then the bundled
    resources directory, the project root and finally the folder next to the
    executable. Prefers ``.ico`` (required by the Windows WinForms backend)
    and falls back to ``.png`` for other backends/favicon-like usage.
    """
    directories: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        directories.append(Path(meipass) / "assets")
    directories.append(resources_dir() / "assets")
    directories.append(BASE_DIR / "assets")
    try:
        directories.append(Path(sys.executable).resolve().parent / "assets")
    except Exception:
        pass

    seen: set[str] = set()
    for directory in directories:
        key = str(directory).lower()
        if key in seen:
            continue
        seen.add(key)
        for filename in ("app_icon.ico", "app_icon.png"):
            candidate = directory / filename
            try:
                if candidate.is_file():
                    return str(candidate)
            except OSError:
                continue
    return ""


def set_windows_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Give the process its own Windows taskbar identity/icon (no-op elsewhere)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except Exception:
        return False


def main() -> None:
    from app_backend import logger as app_logger
    from app_backend.logger import get_logger

    setup_logger = app_logger.setup_logging()
    app_logger.install_exception_hooks()
    _log = get_logger("main")

    api = None
    try:
        seeded = ensure_user_data()
        _log.info(
            "Starting osu! Pattern Manager: frozen=%s app_dir=%s resources_dir=%s cwd=%s",
            paths.is_frozen(),
            paths.app_dir(),
            paths.resource_dir(),
            Path.cwd(),
        )
        if seeded:
            _log.info("Seeded user data files from bundle: %s", ", ".join(seeded))

        if set_windows_app_user_model_id():
            _log.info("Windows AppUserModelID set: %s", APP_USER_MODEL_ID)

        try:
            import webview
        except ImportError as exc:
            _log.critical("Missing dependency: pywebview (%s)", exc)
            raise

        from app_backend.api import Api
        from app_backend.storage import Storage

        url = resolve_frontend()
        if not url:
            _log.critical(
                "frontend/dist/index.html not found in resources dir: %s",
                resources_dir(),
            )
            raise FileNotFoundError("frontend/dist/index.html not found.")

        settings = Storage(paths.app_dir()).load_settings()
        appearance = str(settings.get("appearance_mode", "Dark")).lower()
        background = LIGHT_BG if appearance == "light" else DARK_BG

        api = Api(app_dir=paths.app_dir(), resources_dir=paths.resource_dir())
        window = webview.create_window(
            "osu! Pattern Manager — Desktop Edition",
            url=url,
            js_api=api,
            width=1440,
            height=860,
            min_size=(1024, 620),
            background_color=background,
            frameless=False,
            text_select=True,
            confirm_close=False,
        )
        # Keep the window reference so native dialogs and evaluate_js work
        # reliably in both source runs and the frozen onefile .exe.
        api.set_window(window)

        def _on_closing() -> None:
            _log.info("Window closing event received")
            if api is not None:
                api.shutdown()

        try:
            window.events.closing += _on_closing
        except Exception:
            _log.exception("Could not bind window closing event")

        api.start_background_services()

        icon_path = resolve_icon()
        if icon_path:
            _log.info("Application icon: %s", icon_path)
        else:
            _log.warning("Application icon not found in bundled or source assets")

        debug = "--debug" in sys.argv
        # pywebview >= 6 applies the window/taskbar icon passed to start();
        # the WinForms backend loads .ico files through System.Drawing.Icon.
        webview.start(
            debug=debug,
            private_mode=False,
            icon=icon_path or None,
        )
        _log.info("WebView loop exited")
    except Exception:
        _log.exception("Fatal error during application startup/run")
        raise
    finally:
        if api is not None:
            try:
                api.shutdown()
            except Exception:
                _log.exception("Error during shutdown")
        # Flush and close handlers so the last lines are on disk before the
        # process exits and no log-file handle keeps the .exe folder locked.
        try:
            setup_logger.info("Application exit")
        except Exception:
            pass
        try:
            app_logger.shutdown_logging()
        except Exception:
            pass


if __name__ == "__main__":
    main()
