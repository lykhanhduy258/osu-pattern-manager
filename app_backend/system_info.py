"""System capability detection used to auto-select the lightweight performance mode."""

from __future__ import annotations

import ctypes
import os
import sys
from typing import Any

LOW_SPEC_CPU_THREADS = 4
LOW_SPEC_RAM_GB = 9.0


def _total_ram_bytes() -> int | None:
    """Read total physical RAM safely (Windows GlobalMemoryStatusEx, POSIX fallback)."""
    if sys.platform == "win32":
        try:
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys)
        except Exception:
            return None
        return None
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        page_count = int(os.sysconf("SC_PHYS_PAGES"))
        if page_size > 0 and page_count > 0:
            return page_size * page_count
    except Exception:
        pass
    return None


def detect_low_spec_system() -> dict[str, Any]:
    """Return a safe low-spec heuristic snapshot.

    A machine is flagged as low spec when it exposes 4 or fewer logical CPU
    threads or reports less than 9 GB of total physical RAM. Every probe is
    wrapped defensively so unusual/blocked environments never raise.
    """
    try:
        cpu_threads = int(os.cpu_count() or 0)
    except Exception:
        cpu_threads = 0

    ram_gb: float | None = None
    try:
        ram_bytes = _total_ram_bytes()
        if ram_bytes:
            ram_gb = round(ram_bytes / (1024 ** 3), 2)
    except Exception:
        ram_gb = None

    low_cpu = cpu_threads > 0 and cpu_threads <= LOW_SPEC_CPU_THREADS
    low_ram = ram_gb is not None and ram_gb < LOW_SPEC_RAM_GB
    return {
        "is_low_spec": bool(low_cpu or low_ram),
        "cpu_threads": cpu_threads,
        "ram_gb": ram_gb,
    }
