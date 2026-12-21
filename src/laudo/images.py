"""Image listing, thumbnails and reduced copies for a project's ``fotos/`` folder.

Every function takes an optional ``folder`` (the project: its ``.lau`` file or folder). When omitted,
the current working directory is used, which keeps the old call style working.
Passing ``folder`` explicitly is preferred: it avoids ``os.chdir`` and is safe
to call from background threads.
"""
import hashlib
from pathlib import Path

from PIL import Image, ImageOps

from . import db
from .lau_file import LauFile, find_lau_files, is_lau, project_dir
from .tempfiles import temp_dir

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp"}
_THUMB_MAX = 300
_REDUCED_MAX = 450
_JPEG_MODES = {"RGB", "L", "CMYK"}


def _root(folder: Path | None) -> Path:
    return project_dir(folder) if folder is not None else Path.cwd()


def fotos_dir(folder: Path | None = None) -> Path:
    """Folder with the photos of the project: a temporary copy of the ones inside the ``.lau`` file,
    or the ``fotos/`` next to it (see ``LauFile.photos_dir``)."""
    project = folder if folder is not None else Path.cwd()
    if not is_lau(project) and len(find_lau_files(project)) > 1:
        return project / "fotos"  # which file is not known, but they share the folder
    return LauFile(project).photos_dir()


def _thumbs_dir(folder: Path | None = None) -> Path:
    """Per-process cache: remade when needed, so that nothing is left next to the photos."""
    key = hashlib.sha256(str(_root(folder).resolve()).encode()).hexdigest()[:16]
    return temp_dir() / "fotos" / key


def _cached_path(original: Path, folder: Path | None, kind: str) -> Path:
    """Where the ``kind`` copy of ``original`` goes. The file's date and size are in the path because
    photos can be renamed: ``sala`` may be another picture now."""
    stat = original.stat()
    key = hashlib.sha256(f"{original.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()[:12]
    return _thumbs_dir(folder) / key / f"{original.stem}_{kind}.jpg"


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTENSIONS and path.is_file()


def _is_fresh(cached: Path, source: Path) -> bool:
    """True when ``cached`` exists and is not older than ``source``."""
    try:
        return cached.stat().st_mtime >= source.stat().st_mtime
    except FileNotFoundError:
        return False


def _save_resized(img: Image.Image, dest: Path, max_size: int) -> None:
    # For JPEGs, decode directly at a reduced scale (1/2, 1/4, 1/8) that is still
    # >= max_size: much faster than decoding the full image and shrinking it.
    img.draft(img.mode, (max_size, max_size))
    img = ImageOps.exif_transpose(img) or img
    img.thumbnail((max_size, max_size))
    if img.mode not in _JPEG_MODES:
        img = img.convert("RGB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest), "JPEG", quality=90)


def list_images(folder: Path | None = None) -> list[Path]:
    fotos = fotos_dir(folder)
    if not fotos.is_dir():
        return []
    return sorted(p for p in fotos.rglob("*") if is_image(p))


def get_image_path(name: str, folder: Path | None = None) -> Path | None:
    fotos = fotos_dir(folder)
    if not fotos.is_dir():
        return None
    # One directory walk instead of one rglob per extension (and per case).
    return next((p for p in fotos.rglob(f"{name}.*") if p.stem == name and is_image(p)), None)


def thumbnail_for(original: Path, folder: Path | None = None, *, source: Path | None = None) -> Path:
    """Thumbnail of ``original``; ``source`` may be a smaller copy to resize from."""
    thumb = _cached_path(original, folder, "thumb")
    src = source or original
    if not _is_fresh(thumb, src):
        with Image.open(src) as img:
            _save_resized(img, thumb, _THUMB_MAX)
    return thumb


def reduced_for(original: Path, folder: Path | None = None) -> Path:
    """Copy of ``original`` limited to ``_REDUCED_MAX`` px, or ``original`` if already small."""
    reduced = _cached_path(original, folder, "reduced")
    if _is_fresh(reduced, original):
        return reduced
    with Image.open(original) as img:  # only the header is read until resizing
        if max(img.size) <= _REDUCED_MAX:
            return original
        _save_resized(img, reduced, _REDUCED_MAX)
    return reduced


def get_thumbnail(name: str, folder: Path | None = None) -> Path | None:
    original = get_image_path(name, folder)
    return None if original is None else thumbnail_for(original, folder)


def get_reduced(name: str, folder: Path | None = None) -> Path | None:
    original = get_image_path(name, folder)
    return None if original is None else reduced_for(original, folder)


def get_caption(name: str, folder: Path | None = None) -> str:
    return db.get_caption(name, folder)


def set_caption(name: str, caption: str, folder: Path | None = None) -> None:
    if get_image_path(name, folder) is None:
        raise FileNotFoundError(f"Image '{name}' not found in fotos/")
    db.set_caption(name, caption, folder)
