"""laudo: generate docx/pdf reports from markdown texts, photos and a docxtpl template.

Library entry points (see ``docs/library.md``):

- ``convert(folder, output)`` / ``compile_document(source, output)``: generate and number ``.docx`` documents
  (no PDF: the library leaves conversion to the caller; PDF export belongs to the CLI/GUI);
- ``Project(folder)``: object facade over a ``.lau`` file (texts, variables, photos, generation);
- ``laudo.captions``: functions to list photos and read/edit their captions and labels.

Importing ``laudo`` does not import the GUI (PySide6).
"""

from importlib.metadata import PackageNotFoundError, version as _version
from pathlib import Path

from . import captions
from .captions import DEFAULT_LABEL, CaptionUpdate, Photo
from .config import Config
from .core import compile_laudo, gen_laudo
from .errors import ImageNotFoundError, LaudoError, TableNotFoundError, TemplateNotFoundError
from .project import Project

try:
    __version__ = _version("laudo")
except PackageNotFoundError:  # running from a source tree without installation
    __version__ = "0.0.0"

__all__ = [
    "DEFAULT_LABEL",
    "CaptionUpdate",
    "Config",
    "ImageNotFoundError",
    "LaudoError",
    "Photo",
    "Project",
    "TableNotFoundError",
    "TemplateNotFoundError",
    "__version__",
    "captions",
    "compile_document",
    "convert",
]


def _docx_output(output: str | Path) -> Path:
    path = Path(output)
    if path.suffix.lower() != ".docx":
        raise LaudoError(
            f"A biblioteca gera apenas .docx (recebido: {path.name}). "
            "Para PDF, converta o .docx com a ferramenta de sua preferência."
        )
    return path


def convert(
    folder: str | Path,
    output: str | Path,
    *,
    debug: bool | Path = False,
    template: str | Path | None = None,
    pos_edit: bool = False,
    config: Config | None = None,
) -> Path:
    """Generate the ``.docx`` ``output`` from the project ``folder``: its ``.lau`` file, or the
    folder that has it (when there is only one).

    ``config`` replaces the user config file (``~/.config/laudo/config.json``);
    pass ``Config(templates_folder=...)`` on servers.
    """
    return gen_laudo(
        Path(folder),
        _docx_output(output),
        debug=debug,
        template=Path(template) if template else None,
        pos_edit=pos_edit,
        config=config,
    )


def compile_document(source: str | Path, output: str | Path) -> Path:
    """Number the ``${...}`` references of ``source`` (generated with ``pos_edit=True``) into the ``.docx`` ``output``."""
    return compile_laudo(Path(source), _docx_output(output))
