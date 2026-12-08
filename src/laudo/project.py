"""``Project``: object-oriented facade over a laudo project folder, for library use."""

from collections.abc import Iterable, Mapping
from pathlib import Path

from . import captions as _captions
from .captions import Photo, UpdateValue
from .config import Config, default_compile_paths, default_output
from .errors import LaudoError
from .project_files import (
    context_folder,
    markdown_files,
    markdown_name_error,
    read_context_txt,
    text_variable,
    write_context_txt,
)
from .template import get_template


class Project:
    """A laudo project folder (texts ``.md``, ``context.txt``, ``fotos/``, template).

    Example::

        from laudo import Project

        proj = Project("meu_laudo")
        proj.set_caption("sala", "Vista geral da sala")
        proj.generate()

    ``config`` replaces the user config file (``~/.config/laudo/config.json``) for
    the templates folder and the default output name. On servers pass one
    (``Config()`` for the defaults) so the result does not depend on the account
    running the process.
    """

    def __init__(self, folder: str | Path, *, config: Config | None = None) -> None:
        self.folder = Path(folder)
        self.config = config
        if not self.folder.is_dir():
            raise LaudoError(f"Pasta não encontrada: {self.folder}")

    def __repr__(self) -> str:
        return f"Project({str(self.folder)!r})"

    # ------------------------------------------------------------ files
    @property
    def context_folder(self) -> Path:
        """Where ``context.txt`` and the ``.md`` texts live (``context/`` when it exists)."""
        return context_folder(self.folder)

    def template_path(self) -> Path:
        """Template used by ``generate`` (see "Template Resolution")."""
        return get_template("template", self.folder, self.config)

    def variables(self) -> dict[str, str]:
        """Variables of ``context.txt``."""
        return read_context_txt(self.context_folder)

    def set_variables(self, variables: Mapping[str, str]) -> Path:
        """Rewrite ``context.txt`` with exactly ``variables``, keeping comments and order."""
        return write_context_txt(self.context_folder, dict(variables))

    def update_variables(self, **changes: str) -> Path:
        """Add or change some variables, keeping the others."""
        merged = self.variables()
        merged.update(changes)
        return write_context_txt(self.context_folder, merged)

    def texts(self) -> dict[str, Path]:
        """``{variable name: .md path}`` of the project's texts."""
        return {text_variable(p): p for p in markdown_files(self.context_folder)}

    def _text_path(self, name: str) -> Path:
        stem = name[:-3] if name.endswith(".md") else name
        return self.context_folder / f"{stem}.md"

    def read_text(self, name: str) -> str:
        """Content of ``<name>.md`` (``name`` with or without ``.md``)."""
        path = self._text_path(name)
        if not path.is_file():
            raise LaudoError(f"Texto não encontrado: {path.name}")
        return path.read_text(encoding="utf-8")

    def write_text(self, name: str, content: str) -> Path:
        """Create or overwrite ``<name>.md``; new names follow the same rules as the GUI."""
        path = self._text_path(name)
        if not path.is_file():
            error = markdown_name_error(self.context_folder, path.stem)
            if error:
                raise LaudoError(error)
        path.write_text(content, encoding="utf-8")
        return path

    # ------------------------------------------------------------ photos
    def photos(self, group: str | None = None) -> list[Photo]:
        return _captions.list_photos(self.folder, group)

    def groups(self) -> list[str]:
        return _captions.list_groups(self.folder)

    def photo(self, name: str) -> Photo:
        return _captions.get_photo(self.folder, name)

    def caption(self, name: str) -> str:
        return _captions.get_caption(self.folder, name)

    def set_caption(self, name: str, caption: str | None = None, *, label: str | None = None) -> Photo:
        return _captions.set_caption(self.folder, name, caption, label=label)

    def set_captions(
        self, updates: Mapping[str, UpdateValue] | Iterable[tuple[str, UpdateValue]]
    ) -> list[Photo]:
        return _captions.set_captions(self.folder, updates)

    def clear_caption(self, name: str) -> Photo:
        return _captions.clear_caption(self.folder, name)

    def missing_captions(self, group: str | None = None) -> list[Photo]:
        return _captions.missing_captions(self.folder, group)

    def export_captions(self, group: str | None = None) -> dict[str, dict[str, str]]:
        return _captions.export_captions(self.folder, group)

    # ------------------------------------------------------------ generation
    def context(self) -> dict[str, object]:
        """Context passed to the template (variables, texts, ``pics``)."""
        from .core import _build_context

        return _build_context(self.folder).ctx

    def generate(
        self,
        output: str | Path | None = None,
        *,
        pos_edit: bool = False,
        template: str | Path | None = None,
    ) -> Path:
        """Generate the ``.docx``; ``output`` defaults to the configured name in the folder.

        No PDF here: convert the result with whatever tool the caller prefers.
        """
        from . import convert

        out = output if output is not None else default_output(self.folder, False, self.config)
        return convert(self.folder, out, template=template, pos_edit=pos_edit, config=self.config)

    def compile(self, source: str | Path | None = None, output: str | Path | None = None) -> Path:
        """Number the ``${...}`` references of a ``.docx`` generated with ``pos_edit=True``."""
        from . import compile_document

        default_source, default_out = default_compile_paths(self.folder, False, self.config)
        return compile_document(
            source if source is not None else default_source,
            output if output is not None else default_out,
        )
