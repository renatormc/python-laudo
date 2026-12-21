"""``Project``: object-oriented facade over a ``.lau`` file, for library use."""

import zipfile
from collections.abc import Iterable, Mapping
from pathlib import Path

from . import captions as _captions
from . import photos as _photos
from .captions import Photo, UpdateValue
from .config import Config, default_compile_paths, default_output
from .lau_file import TABLES_DOCX, TEMPLATE_DOCX, LauFile, existing_project, lau_path
from .errors import LaudoError
from .project_files import markdown_name_error, read_variables, text_variable, write_variables
from .variables import JsonValue, make_variable, plain_values
from .template import get_template


def _file_name(name: str) -> str:
    return name if name.endswith(".md") else f"{name}.md"


class Project:
    """A laudo: a ``.lau`` file (texts, variables, captions, template and tables) and its photos,
    in the ``fotos/`` next to it or inside it.

    ``source`` is the ``.lau`` file (created on the first write when it does not exist) or a folder
    with a single one.

    Example::

        from laudo import Project

        proj = Project("meu_laudo/caso.lau")
        proj.set_caption("sala", "Vista geral da sala")
        proj.generate()

    ``config`` replaces the user config file (``~/.config/laudo/config.json``) for
    the templates folder and the default output name. On servers pass one
    (``Config()`` for the defaults) so the result does not depend on the account
    running the process.
    """

    def __init__(self, source: str | Path, *, config: Config | None = None) -> None:
        self.path = lau_path(existing_project(source))
        self.config = config

    def __repr__(self) -> str:
        return f"Project({str(self.path)!r})"

    # ------------------------------------------------------------ files
    @property
    def folder(self) -> Path:
        """The folder of the ``.lau`` file, where ``fotos/`` is."""
        return self.path.parent

    def template_path(self) -> Path:
        """Template used by ``generate`` (see "Template Resolution")."""
        return get_template("template", self.path, self.config)

    def set_template(self, source: str | Path) -> None:
        """Put a copy of ``source`` in the project as its ``template.docx``."""
        self._set_document(TEMPLATE_DOCX, Path(source))

    def set_tables(self, source: str | Path) -> None:
        """Put a copy of ``source`` in the project as its ``tabelas.docx``."""
        self._set_document(TABLES_DOCX, Path(source))

    def _set_document(self, name: str, source: Path) -> None:
        if not source.is_file():
            raise LaudoError(f"Arquivo não encontrado: {source}")
        if source.suffix.lower() != ".docx" or not zipfile.is_zipfile(source):
            raise LaudoError(f"Não é um documento .docx: {source}")
        LauFile(self.path).update({name: source.read_bytes()})

    def variables(self) -> dict[str, JsonValue]:
        """``{name: value}`` of the variables."""
        return plain_values(read_variables(self.path))

    def set_variables(self, variables: Mapping[str, JsonValue]) -> None:
        """Replace all the variables. Existing ones keep their type and description when the new
        value fits; otherwise the type is that of the value."""
        current = read_variables(self.path)
        write_variables(self.path, {n: make_variable(v, current.get(n)) for n, v in variables.items()})

    def update_variables(self, **changes: JsonValue) -> None:
        """Add or change some variables, keeping the others."""
        self.set_variables({**self.variables(), **changes})

    def texts(self) -> dict[str, str]:
        """``{variable name: file name in the .lau file}`` of the project's texts."""
        return {text_variable(n): n for n in LauFile(self.path).text_names()}

    def read_text(self, name: str) -> str:
        """Content of ``<name>.md`` (``name`` with or without ``.md``)."""
        file_name = _file_name(name)
        text = LauFile(self.path).read_text(file_name)
        if text is None:
            raise LaudoError(f"Texto não encontrado: {file_name}")
        return text

    def write_text(self, name: str, content: str) -> None:
        """Create or overwrite ``<name>.md``; new names follow the same rules as the GUI."""
        store = LauFile(self.path)
        file_name = _file_name(name)
        existing = store.text_names()
        if file_name not in existing:
            error = markdown_name_error(existing, Path(file_name).stem)
            if error:
                raise LaudoError(error)
        store.update({file_name: content})

    # ------------------------------------------------------------ photos
    def photos(self, group: str | None = None) -> list[Photo]:
        return _captions.list_photos(self.path, group)

    def groups(self) -> list[str]:
        return _captions.list_groups(self.path)

    def photo(self, name: str) -> Photo:
        return _captions.get_photo(self.path, name)

    def caption(self, name: str) -> str:
        return _captions.get_caption(self.path, name)

    def set_caption(self, name: str, caption: str | None = None, *, label: str | None = None) -> Photo:
        return _captions.set_caption(self.path, name, caption, label=label)

    def set_captions(
        self, updates: Mapping[str, UpdateValue] | Iterable[tuple[str, UpdateValue]]
    ) -> list[Photo]:
        return _captions.set_captions(self.path, updates)

    def clear_caption(self, name: str) -> Photo:
        return _captions.clear_caption(self.path, name)

    def missing_captions(self, group: str | None = None) -> list[Photo]:
        return _captions.missing_captions(self.path, group)

    def export_captions(self, group: str | None = None) -> dict[str, dict[str, str]]:
        return _captions.export_captions(self.path, group)

    @property
    def photos_inside(self) -> bool:
        """Whether the photos are inside the ``.lau`` file, instead of in the ``fotos/`` folder."""
        return _photos.photos_inside(self.path)

    def import_photos(self) -> None:
        """Move the photos of the ``fotos/`` folder into the ``.lau`` file and use them from there. The
        folder is kept only when other ``.lau`` files use it."""
        _photos.import_photos(self.path)

    def export_photos(self) -> None:
        """Move the photos out of the ``.lau`` file, to the ``fotos/`` folder next to it."""
        _photos.export_photos(self.path)

    def add_photos(self, files: Iterable[str | Path], group: str = "") -> list[Photo]:
        """Copy image files to a group. Repeated names get a number."""
        added = _photos.add_photos(self.path, [Path(f) for f in files], group)
        return [self.photo(path.stem) for path in added]

    # ------------------------------------------------------------ generation
    def context(self) -> dict[str, object]:
        """Context passed to the template (variables, texts, ``pics``)."""
        from .core import _build_context

        return _build_context(self.path).ctx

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

        out = output if output is not None else default_output(self.path, False, self.config)
        return convert(self.path, out, template=template, pos_edit=pos_edit, config=self.config)

    def compile(self, source: str | Path | None = None, output: str | Path | None = None) -> Path:
        """Number the ``${...}`` references of a ``.docx`` generated with ``pos_edit=True``."""
        from . import compile_document

        default_source, default_out = default_compile_paths(self.path, False, self.config)
        return compile_document(
            source if source is not None else default_source,
            output if output is not None else default_out,
        )
