"""Public API to read and edit the captions and labels of a project's photos.

Every function takes the project folder first. Photos are the images inside
``<folder>/fotos/`` (recursively); a photo is identified by its *name*, the file
name without extension (``fotos/local/sala.jpg`` → ``"sala"``), which is also
the name used in ``image(sala)`` and ``${sala}``. Names given with the image's
extension (``"sala.jpg"``) are accepted too.

Captions and labels are stored in ``<folder>/.laudo/pics.sqlite`` (see ``db``).
An empty stored label means the default one (``DEFAULT_LABEL``, "Foto").

Example::

    from laudo import captions

    for photo in captions.list_photos("meu_laudo"):
        print(photo.name, photo.label, photo.caption)
    captions.set_caption("meu_laudo", "sala", "Vista geral da sala")
    captions.set_captions("meu_laudo", {"porta": "Porta arrombada", "janela": {"label": "Figura"}})
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import db
from .errors import ImageNotFoundError, LaudoError
from .images import fotos_dir, list_images

DEFAULT_LABEL = db.DEFAULT_LABEL

__all__ = [
    "DEFAULT_LABEL",
    "CaptionUpdate",
    "Photo",
    "clear_caption",
    "export_captions",
    "get_caption",
    "get_photo",
    "list_groups",
    "list_photos",
    "missing_captions",
    "resolve_name",
    "set_caption",
    "set_captions",
]


@dataclass(frozen=True)
class Photo:
    """A photo of ``fotos/`` with its caption and label."""

    name: str  # file name without extension: the refname used in image(...) and ${...}
    group: str  # subfolder of fotos/ in POSIX form ("" for photos directly in fotos/)
    path: Path  # image file
    caption: str
    label: str  # effective label: DEFAULT_LABEL when none was set

    @property
    def has_caption(self) -> bool:
        return bool(self.caption.strip())

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "group": self.group,
            "path": str(self.path),
            "caption": self.caption,
            "label": self.label,
        }


@dataclass(frozen=True)
class CaptionUpdate:
    """Change for one photo; ``None`` keeps the current value."""

    caption: str | None = None
    label: str | None = None


UpdateValue = str | CaptionUpdate | Mapping[str, str | None] | None


def _folder(folder: str | Path) -> Path:
    path = Path(folder)
    if not path.is_dir():
        raise LaudoError(f"Pasta não encontrada: {path}")
    return path


def _group_of(img: Path, fotos: Path) -> str:
    rel = img.relative_to(fotos).parent
    return "" if rel == Path(".") else rel.as_posix()


def _photo(img: Path, fotos: Path, info: db.PicInfo) -> Photo:
    return Photo(
        name=img.stem,
        group=_group_of(img, fotos),
        path=img,
        caption=info.caption,
        label=info.label or DEFAULT_LABEL,
    )


def _normalize_caption(caption: str) -> str:
    """Captions are single-line paragraphs in the document."""
    return " ".join(caption.split())


def list_photos(folder: str | Path, group: str | None = None) -> list[Photo]:
    """Photos of ``fotos/`` sorted by group then name; ``group`` keeps only that subfolder."""
    folder = _folder(folder)
    fotos = fotos_dir(folder)
    infos = db.get_pic_infos(folder)
    wanted = None if group is None else group.strip().strip("/").replace("\\", "/")
    photos = [_photo(img, fotos, infos.get(img.stem, db.PicInfo())) for img in list_images(folder)]
    if wanted is not None:
        photos = [p for p in photos if p.group == wanted]
    photos.sort(key=lambda p: (p.group, p.name))
    return photos


def list_groups(folder: str | Path) -> list[str]:
    """Subfolders of ``fotos/`` that contain photos (``""`` for photos directly in ``fotos/``)."""
    return sorted({p.group for p in list_photos(folder)})


def _not_found(name: str, names: Iterable[str]) -> ImageNotFoundError:
    ordered = sorted(names)
    if not ordered:
        return ImageNotFoundError("A pasta fotos/ não existe ou não contém imagens.")
    shown = ", ".join(ordered[:15])
    more = f" (e mais {len(ordered) - 15})" if len(ordered) > 15 else ""
    return ImageNotFoundError(f"Foto '{name}' não encontrada em fotos/. Disponíveis: {shown}{more}.")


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


def resolve_name(folder: str | Path, name: str) -> str:
    """Photo name for ``name`` (``"sala"`` or ``"sala.jpg"``); raises ``ImageNotFoundError``."""
    return _resolve(name, {p.name: p for p in list_photos(folder)})


def get_photo(folder: str | Path, name: str) -> Photo:
    """One photo by name; raises ``ImageNotFoundError`` when it does not exist."""
    photos = {p.name: p for p in list_photos(folder)}
    return photos[_resolve(name, photos)]


def get_caption(folder: str | Path, name: str) -> str:
    return get_photo(folder, name).caption


def missing_captions(folder: str | Path, group: str | None = None) -> list[Photo]:
    """Photos still without a caption."""
    return [p for p in list_photos(folder, group) if not p.has_caption]


def export_captions(folder: str | Path, group: str | None = None) -> dict[str, dict[str, str]]:
    """``{name: {"caption": ..., "label": ...}}``, accepted back by ``set_captions``."""
    return {p.name: {"caption": p.caption, "label": p.label} for p in list_photos(folder, group)}


def _as_update(name: str, value: UpdateValue) -> CaptionUpdate:
    if value is None:
        return CaptionUpdate(caption="")
    if isinstance(value, str):
        return CaptionUpdate(caption=value)
    if isinstance(value, CaptionUpdate):
        update = value
    elif isinstance(value, Mapping):
        unknown = set(value) - {"caption", "label"}
        if unknown:
            raise LaudoError(f"Chave(s) inválida(s) para '{name}': {', '.join(sorted(map(str, unknown)))}.")
        update = CaptionUpdate(value.get("caption"), value.get("label"))
    else:
        raise LaudoError(f"Valor inválido para '{name}': esperado texto, dict ou CaptionUpdate.")
    for field, text in (("caption", update.caption), ("label", update.label)):
        if text is not None and not isinstance(text, str):
            raise LaudoError(f"{field} inválido para '{name}'.")
    if update.caption is None and update.label is None:
        raise LaudoError(f"Informe caption e/ou label para '{name}'.")
    return update


def set_captions(
    folder: str | Path,
    updates: Mapping[str, UpdateValue] | Iterable[tuple[str, UpdateValue]],
) -> list[Photo]:
    """Change captions and/or labels of several photos in one transaction.

    ``updates`` maps photo name to a caption (``str``; ``None`` clears it), a
    ``CaptionUpdate`` or a ``{"caption": ..., "label": ...}`` dict (missing keys keep
    the current value). Every name is checked before anything is written: an unknown
    photo raises ``ImageNotFoundError`` and nothing changes. Returns the updated photos.
    """
    folder = _folder(folder)
    photos = {p.name: p for p in list_photos(folder)}
    pairs = list(updates.items()) if isinstance(updates, Mapping) else list(updates)
    stored = db.get_pic_infos(folder)
    working: dict[str, db.PicInfo] = {}
    for raw_name, value in pairs:
        name = _resolve(raw_name, photos)
        update = _as_update(name, value)
        current = working.get(name) or stored.get(name, db.PicInfo())
        caption = _normalize_caption(update.caption) if update.caption is not None else current.caption
        label = db.normalize_label(update.label if update.label is not None else current.label)
        working[name] = db.PicInfo(caption, label)
    if working:
        db.set_pic_infos(working.items(), folder)
    return [
        Photo(name, photos[name].group, photos[name].path, info.caption, info.label or DEFAULT_LABEL)
        for name, info in working.items()
    ]


def set_caption(
    folder: str | Path,
    name: str,
    caption: str | None = None,
    *,
    label: str | None = None,
) -> Photo:
    """Change the caption and/or label of one photo; ``None`` keeps the current value."""
    return set_captions(folder, [(name, CaptionUpdate(caption, label))])[0]


def clear_caption(folder: str | Path, name: str) -> Photo:
    return set_caption(folder, name, "")
