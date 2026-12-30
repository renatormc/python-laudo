"""Captions and labels of the photos, by photo name (used by the AI agent through the MCP server, ``gui/mcp_server.py``).

The name of a photo is its file name without extension (``fotos/local/sala.jpg`` → ``"sala"``), the one
used in ``image(sala)`` and ``${sala}``; names with the extension of the image are accepted too.
Stored in the ``.lau`` file (see ``db``), where an empty label means the default one.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import db
from .errors import ImageNotFoundError, LaudoError
from .images import fotos_dir, list_images


@dataclass(frozen=True)
class Photo:
    name: str  # file name without extension
    group: str  # subfolder of fotos/ in POSIX form ("" for photos directly in fotos/)
    path: Path
    caption: str
    label: str  # effective label: the default one when none was set


@dataclass(frozen=True)
class CaptionUpdate:
    """Change for one photo; ``None`` keeps the current value."""

    caption: str | None = None
    label: str | None = None


def _group_of(img: Path, fotos: Path) -> str:
    rel = img.relative_to(fotos).parent
    return "" if rel == Path(".") else rel.as_posix()


def list_photos(project: Path, group: str | None = None) -> list[Photo]:
    """Photos sorted by group then name; ``group`` keeps only that subfolder."""
    fotos = fotos_dir(project)
    infos = db.get_pic_infos(project)
    photos = []
    for img in list_images(project):
        info = infos.get(img.stem, db.PicInfo())
        photos.append(Photo(img.stem, _group_of(img, fotos), img, info.caption, info.label or db.DEFAULT_LABEL))
    if group is not None:
        wanted = group.strip().strip("/").replace("\\", "/")
        photos = [p for p in photos if p.group == wanted]
    return sorted(photos, key=lambda p: (p.group, p.name))


def _not_found(name: str, names: Iterable[str]) -> ImageNotFoundError:
    ordered = sorted(names)
    if not ordered:
        return ImageNotFoundError("O laudo não tem nenhuma foto.")
    shown = ", ".join(ordered[:15])
    more = f" (e mais {len(ordered) - 15})" if len(ordered) > 15 else ""
    return ImageNotFoundError(f"Foto '{name}' não encontrada no laudo. Disponíveis: {shown}{more}.")


def _resolve(name: str, photos: Mapping[str, Photo]) -> str:
    candidate = name.strip()
    if not candidate:
        raise LaudoError("Informe o nome da foto (sem extensão, ex.: sala).")
    if candidate in photos:
        return candidate
    stem = Path(candidate).stem
    if Path(candidate).suffix and stem in photos and photos[stem].path.name.lower() == Path(candidate).name.lower():
        return stem
    raise _not_found(candidate, photos)


def set_captions(project: Path, updates: Iterable[tuple[str, CaptionUpdate]]) -> list[Photo]:
    """Change captions and/or labels in one transaction; returns the updated photos.

    Every name is checked before anything is written: an unknown photo raises
    ``ImageNotFoundError`` and nothing changes. Captions become a single line.
    """
    photos = {p.name: p for p in list_photos(project)}
    stored = db.get_pic_infos(project)
    working: dict[str, db.PicInfo] = {}
    for raw_name, update in updates:
        name = _resolve(raw_name, photos)
        if update.caption is None and update.label is None:
            raise LaudoError(f"Informe caption e/ou label para '{name}'.")
        current = working.get(name) or stored.get(name, db.PicInfo())
        caption = " ".join(update.caption.split()) if update.caption is not None else current.caption
        label = db.normalize_label(update.label if update.label is not None else current.label)
        working[name] = db.PicInfo(caption, label)
    if working:
        db.set_pic_infos(working.items(), project)
    return [
        Photo(name, photos[name].group, photos[name].path, info.caption, info.label or db.DEFAULT_LABEL)
        for name, info in working.items()
    ]
