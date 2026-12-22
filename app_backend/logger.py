"""Rotating file logging for API errors, injection history, and clipboard issues.

Log file: ``<app_dir>/data/app.log`` (max 1 MB, 2 backups, UTF-8).
When frozen, ``<app_dir>`` is the folder containing the ``.exe`` – never the
temporary PyInstaller ``_MEIPASS`` directory.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import traceback
from pathlib import Path
from typing import Any

from app_backend import paths

LOGGER_NAME = "osu_pattern_manager"
_MAX_BYTES = 1024 * 1024  # 1 MB
_BACKUP_COUNT = 2
_FORMAT = "%(asctime)s [%(levelname)s] [%(threadName)s] %(name)s: %(message)s"
_configured = False
_lock = threading.RLock()

# Avoid "No handlers could be found" / lastResort stderr noise before
# setup_logging() is called (e.g. in unit tests).
logging.getLogger(LOGGER_NAME).addHandler(logging.NullHandler())


def get_logger(name: str = LOGGER_NAME) -> logging.Logger:
    """Return a child logger under ``osu_pattern_manager`` so all handlers apply."""
    if name != LOGGER_NAME and not name.startswith(LOGGER_NAME + "."):
        name = f"{LOGGER_NAME}.{name}"
    return logging.getLogger(name)


def setup_logging(log_file: Path | None = None, force: bool = False) -> logging.Logger:
    """Configure the rotating file handler. Safe to call multiple times."""
    global _configured
    with _lock:
        logger = logging.getLogger(LOGGER_NAME)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if _configured and not force:
            return logger

        target = Path(log_file) if log_file is not None else paths.log_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                str(target),
                maxBytes=_MAX_BYTES,
                backupCount=_BACKUP_COUNT,
                encoding="utf-8",
                delay=False,
            )
            handler.setFormatter(logging.Formatter(_FORMAT))
            handler._ospm_handler = True  # type: ignore[attr-defined]
            # Remove stale ospm handlers (e.g. tests re-configuring the path).
            for old in list(logger.handlers):
                if getattr(old, "_ospm_handler", False):
                    logger.removeHandler(old)
                    try:
                        old.close()
                    except Exception:
                        pass
            logger.addHandler(handler)
        except Exception:
            # Last-resort: never crash because logging could not be initialized.
            if sys.stderr is not None:
                try:
                    print(f"[logger] Could not open log file: {target}", file=sys.stderr)
                except Exception:
                    pass

        # In development also mirror to stderr; in a windowed frozen build there
        # is no console and writing to it can be noisy.
        if not paths.is_frozen() and sys.stderr is not None:
            has_console = any(
                isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                for h in logger.handlers
            )
            if not has_console:
                stream = logging.StreamHandler(sys.stderr)
                stream.setFormatter(logging.Formatter(_FORMAT))
                stream._ospm_handler = True  # type: ignore[attr-defined]
                logger.addHandler(stream)

        _configured = True
        return logger


def shutdown_logging() -> None:
    """Flush, close and remove OSPM handlers (used on exit and by tests)."""
    global _configured
    with _lock:
        logger = logging.getLogger(LOGGER_NAME)
        for handler in list(logger.handlers):
            if getattr(handler, "_ospm_handler", False):
                logger.removeHandler(handler)
                try:
                    handler.flush()
                except Exception:
                    pass
                try:
                    handler.close()
                except Exception:
                    pass
        _configured = False


def log_exception(exc: BaseException, context: str = "", logger_name: str = LOGGER_NAME) -> None:
    """Log an exception with full traceback without ever raising."""
    try:
        logger = get_logger(logger_name)
        message = f"{context}: {exc}" if context else str(exc)
        logger.error(message, exc_info=(type(exc), exc, exc.__traceback__))
    except Exception:
        pass


def _handle_sys_exception(exc_type: Any, exc_value: BaseException, exc_tb: Any) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        try:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
        except Exception:
            pass
        return
    try:
        get_logger().critical(
            "Unhandled exception: %s", exc_value, exc_info=(exc_type, exc_value, exc_tb)
        )
    except Exception:
        pass
    try:
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    except Exception:
        pass


def _handle_thread_exception(args: threading.ExceptHookArgs) -> None:
    try:
        get_logger().error(
            "Unhandled exception in thread %s: %s",
            getattr(args.thread, "name", "?"),
            args.exc_value,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
    except Exception:
        pass


def _handle_unraisable(unraisable: Any) -> None:
    try:
        get_logger().error(
            "Unraisable exception: %s",
            getattr(unraisable, "err_msg", ""),
            exc_info=(
                getattr(unraisable, "exc_type", None),
                getattr(unraisable, "exc_value", None),
                getattr(unraisable, "exc_traceback", None),
            ),
        )
    except Exception:
        pass


def install_exception_hooks() -> None:
    """Route unhandled main-thread and worker-thread exceptions to app.log."""
    try:
        sys.excepthook = _handle_sys_exception
    except Exception:
        pass
    try:
        threading.excepthook = _handle_thread_exception  # type: ignore[assignment]
    except Exception:
        pass
    try:
        if hasattr(sys, "unraisablehook"):
            sys.unraisablehook = _handle_unraisable  # type: ignore[assignment]
    except Exception:
        pass


def format_current_exception() -> str:
    """Return the current traceback as text (used in error messages/tests)."""
    return traceback.format_exc()
