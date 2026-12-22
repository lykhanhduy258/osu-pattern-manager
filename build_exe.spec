# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for osu! Pattern Manager (PyWebView + React, ONEFILE, windowed).

Builds a single ``dist/osu_pattern_manager.exe`` (no console window). Bundled
assets are unpacked to ``sys._MEIPASS`` at runtime; writable user data is
stored next to the .exe (see app_backend/paths.py).
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()

# Bundle the built frontend + read-only assets under sys._MEIPASS.
datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "data"), "data"),
    (str(ROOT / "locales"), "locales"),
    (str(ROOT / "templates"), "templates"),
    # Desktop icon: .ico for the Windows window/taskbar icon, .png for other
    # backends. Unpacked to sys._MEIPASS/assets at runtime.
    (str(ROOT / "assets" / "app_icon.ico"), "assets"),
    (str(ROOT / "assets" / "app_icon.png"), "assets"),
]

hiddenimports = [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "webview.platforms.mshtml",
    "clr",
    "clr_loader",
    "pythonnet",
    "jinja2",
    "jinja2.ext",
    "markupsafe",
    "PIL.Image",
    "PIL.ImageGrab",
]

# Legacy CustomTkinter / pygame UI and the old core/ package are intentionally not shipped.
excludes = [
    "customtkinter",
    "pygame",
    "ui_legacy",
    "ui",
    "core",
    "tkinter",
    "pytest",
]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(ROOT / "scripts" / "runtime_hook_utf8.py")],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

# ONEFILE: EXE embeds binaries + datas directly (no COLLECT directory).
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="osu_pattern_manager",
    icon=str(ROOT / "assets" / "app_icon.ico"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
