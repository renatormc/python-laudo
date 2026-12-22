"""Build the downloadable files of a release, for the system it runs on:

- Linux: ``dist/laudo-linux-x86_64.AppImage``
- Windows: ``dist/laudo-windows-x86_64-setup.exe`` (needs Inno Setup 6)

Usage: ``uv run python release/build.py``. The names have no version on purpose: the menu entry
of the user points to the file, so replacing it with a newer one keeps it working.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
PROGRAM = DIST / "laudo"

APPIMAGETOOL_URL = "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
APPIMAGETOOL_SHA256 = "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"


def appimagetool() -> Path:
    tool = BUILD / "appimagetool-1.9.1.AppImage"
    if not tool.is_file():
        with urllib.request.urlopen(APPIMAGETOOL_URL) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != APPIMAGETOOL_SHA256:
            sys.exit("appimagetool: unexpected checksum")
        tool.write_bytes(content)
        tool.chmod(0o755)
    return tool


def build_appimage() -> Path:
    appdir = BUILD / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    shutil.copytree(PROGRAM, appdir / "usr" / "lib" / "laudo", symlinks=True)
    (appdir / "AppRun").symlink_to("usr/lib/laudo/laudo")
    shutil.copy(ROOT / "release" / "laudo.desktop", appdir)
    shutil.copy(ROOT / "src" / "laudo" / "gui" / "assets" / "icon.png", appdir / "laudo.png")
    (appdir / ".DirIcon").symlink_to("laudo.png")
    output = DIST / "laudo-linux-x86_64.AppImage"
    output.unlink(missing_ok=True)
    subprocess.run(
        [str(appimagetool()), "--no-appstream", str(appdir), str(output)],
        env={**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"},  # no FUSE in containers
        check=True,
    )
    return output


def inno_setup() -> str:
    found = shutil.which("iscc")
    if found:
        return found
    folders = [os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")]
    folders.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"))
    for folder in folders:
        exe = Path(folder) / "Inno Setup 6" / "ISCC.exe"
        if exe.is_file():
            return str(exe)
    sys.exit("Inno Setup 6 not found: https://jrsoftware.org/isdl.php")


def windows_icon() -> None:
    """``build/laudo.ico``, for laudo.exe (laudo.spec) and the installer. Bitmaps, not the PNGs Pillow writes
    by default: parts of Windows do not show small icons stored as PNG."""
    from PIL import Image

    BUILD.mkdir(exist_ok=True)
    sizes = [(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 256)]
    with Image.open(ROOT / "src" / "laudo" / "gui" / "assets" / "icon.png") as icon:
        icon.save(BUILD / "laudo.ico", sizes=sizes, bitmap_format="bmp")


def build_installer() -> Path:
    with (ROOT / "pyproject.toml").open("rb") as f:
        version = tomllib.load(f)["project"]["version"]
    subprocess.run([inno_setup(), "/Qp", f"/DAppVersion={version}", str(ROOT / "release" / "laudo.iss")], check=True)
    return DIST / "laudo-windows-x86_64-setup.exe"


def main() -> None:
    if sys.platform == "win32":
        windows_icon()
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "laudo.spec"], cwd=ROOT, check=True)
    output = build_installer() if sys.platform == "win32" else build_appimage()
    print(f"Built {output} ({output.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
