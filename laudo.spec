# -*- mode: python ; coding: utf-8 -*-
# Packaged program (one folder, dist/laudo). Built by release/build.py.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

WINDOWS = sys.platform == "win32"

# Libraries every Linux desktop has and that must match its graphics drivers and configuration:
# https://github.com/AppImage/pkg2appimage/blob/master/excludelist (plus GLib, used by the GTK theme plugin).
HOST_LIBRARIES = (
    "libstdc++.so", "libgcc_s.so", "libGL.so", "libEGL.so", "libGLX.so", "libGLdispatch.so", "libOpenGL.so",
    "libdrm.so", "libgbm.so", "libglapi.so", "libxcb.so", "libxcb-dri2.so", "libxcb-dri3.so", "libX11.so",
    "libX11-xcb.so", "libwayland-client.so", "libfontconfig.so", "libfreetype.so", "libharfbuzz.so",
    "libexpat.so", "libfribidi.so", "libz.so", "libuuid.so", "libICE.so", "libSM.so", "libcom_err.so", "libgpg-error.so",
    "libglib-2.0.so", "libgobject-2.0.so", "libgio-2.0.so", "libgmodule-2.0.so", "libgthread-2.0.so",
)

datas = collect_data_files("laudo") + collect_data_files("docxcompose")
for package in ("laudo", "docxcompose"):  # they read their own version
    datas += copy_metadata(package)
# python-docx opens "docx/parts/../templates/…": the "parts" folder must exist, and its modules are not files here.
datas += [(source, "docx/parts") for source, _ in collect_data_files("docx", includes=["py.typed"])]
binaries, hiddenimports = [], []
if WINDOWS:
    # The embedded terminal: conpty.dll, OpenConsole.exe, winpty-agent.exe…
    pty_datas, binaries, hiddenimports = collect_all("winpty")
    datas += pty_datas

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "mypy"],
)
if not WINDOWS:
    a.binaries = [b for b in a.binaries if not Path(b[0]).name.startswith(HOST_LIBRARIES)]

pyz = PYZ(a.pure)
ICON = "src/laudo/gui/assets/icon.png"  # converted to .ico with Pillow

# No console: errors before the window opens are shown in a dialog by PyInstaller.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="laudo", console=False, upx=False,
          icon=ICON if WINDOWS else None)
COLLECT(exe, a.binaries, a.datas, upx=False, name="laudo")
