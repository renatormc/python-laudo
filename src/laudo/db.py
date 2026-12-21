"""Captions and labels of the photos, stored in the project's ``.lau`` file (``laudo/legendas.json``).

``project`` is a ``.lau`` file or a folder with a single one (default: the current folder).
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .lau_file import CAPTIONS_ENTRY, LauFile, ProjectFileError, dump_captions, write_lock

DEFAULT_LABEL = "Foto"


@dataclass(frozen=True)
class PicInfo:
    caption: str = ""
    label: str = ""  # empty means DEFAULT_LABEL


def normalize_label(text: str) -> str:
    """Store the default label as empty so it keeps following DEFAULT_LABEL."""
    text = text.strip()
    return "" if text == DEFAULT_LABEL else text


def get_pic_infos(project: Path | None = None) -> dict[str, PicInfo]:
    """Caption and label of every stored image (refname -> PicInfo)."""
    lau = LauFile(project or Path.cwd())
    data = lau.read_internal(CAPTIONS_ENTRY)
    if data is None:
        return {}
    try:
        raw: object = json.loads(data)
    except ValueError as e:
        raise ProjectFileError(f"Legendas ilegíveis em {lau.path}: {e}") from e
    if not isinstance(raw, dict):
        return {}
    return {
        str(name): PicInfo(str(entry.get("caption", "")), str(entry.get("label", "")))
        for name, entry in raw.items()
        if isinstance(entry, dict)
    }


def get_captions(project: Path | None = None) -> dict[str, str]:
    """Every stored caption (refname -> caption)."""
    return {name: info.caption for name, info in get_pic_infos(project).items()}


def set_pic_infos(infos: Iterable[tuple[str, PicInfo]], project: Path | None = None) -> None:
    """Change caption and label of several images in one write."""
    project = project or Path.cwd()
    with write_lock:
        stored = get_pic_infos(project)
        stored.update(infos)
        entries = {name: {"caption": i.caption, "label": i.label} for name, i in stored.items()}
        LauFile(project).update({CAPTIONS_ENTRY: dump_captions(entries)})


def get_caption(filename: str, project: Path | None = None) -> str:
    return get_pic_infos(project).get(filename, PicInfo()).caption


def set_captions(captions: Iterable[tuple[str, str]], project: Path | None = None) -> None:
    """Change the caption of several images, keeping their labels."""
    with write_lock:
        stored = get_pic_infos(project)
        set_pic_infos([(n, PicInfo(c, stored.get(n, PicInfo()).label)) for n, c in captions], project)


def set_caption(filename: str, caption: str, project: Path | None = None) -> None:
    set_captions([(filename, caption)], project)


def clear_caption(filename: str, project: Path | None = None) -> None:
    set_caption(filename, "", project)


def has_caption(filename: str, project: Path | None = None) -> bool:
    return bool(get_caption(filename, project))
