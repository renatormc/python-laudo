"""Project files edited by the GUI: the variables, the ``.md`` texts and shared models.

They live in the project's ``.lau`` file (see ``lau_file``). "Novo a partir de modelo" creates a laudo from
a shared model, which is, in the templates folder, either:

- a subfolder: its texts, variables and data (in a ``.lau`` file or loose) go into the new laudo, its other
  non-``.docx`` files are copied next to it, and its ``template.docx`` stays there, used by all of them;
- a laudo (a ``.lau`` file, or an unpacked one): the new laudo gets its own copy of the texts, variables, data,
  scripts, template, tables, photos and captions, but not of the other files of its folder (generated documents...).

"Salvar como modelo" always writes a model of the second kind, a ``.lau`` file.
"""

import shutil
import uuid
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from pathlib import Path

from .config import load_config
from .errors import LaudoError, TemplateNotFoundError
from .lau_file import (
    CAPTIONS_ENTRY,
    DOCUMENTS,
    JSON_SUFFIX,
    LAU_SUFFIX,
    MD_SUFFIX,
    MODEL_ENTRY,
    PHOTOS_PREFIX,
    VARIABLES_JSON,
    LauFile,
    ProjectFileError,
    display_name,
    dump_captions,
    is_lau,
    is_script_name,
    is_text_name,
    read_loose,
    upgrade_variables,
    walk,
)
from .variables import Variable, parse_variables, render_variables


# ---------------------------------------------------------------- variables
def read_variables(project: Path) -> dict[str, Variable]:
    return parse_variables(LauFile(project).read_text(VARIABLES_JSON) or "")


def write_variables(project: Path, variables: Mapping[str, Variable]) -> None:
    LauFile(project).update({VARIABLES_JSON: render_variables(variables)})


def normalize_name(name: str) -> str:
    """Surrounding blanks dropped, inner whitespace → ``_``."""
    return "_".join(name.split())


def variable_name_error(name: str) -> str | None:
    """Why ``name`` cannot be a context variable, or None when it is valid."""
    if not name:
        return "O nome não pode ficar vazio."
    if not name.isidentifier():
        return f"Nome inválido: {name!r}. Use letras, números e _ (sem começar com número)."
    if name == "pics":
        return "O nome 'pics' é reservado para as fotos."
    return None


# ---------------------------------------------------------------- markdown texts
def text_variable(name: str) -> str:
    """Context key of the text ``name`` (e.g. ``exame local.md`` → ``exame_local``)."""
    return Path(name).stem.replace(" ", "_")


def markdown_name_error(
    existing: Iterable[str], stem: str, current: str | None = None, suffix: str = MD_SUFFIX
) -> str | None:
    """Why ``<stem><suffix>`` cannot be created among the ``existing`` texts (or ``current`` renamed to it)."""
    stem = stem.strip()
    if not stem:
        return "O nome não pode ficar vazio."
    if any(c in stem for c in '/\\:*?"<>|') or stem.startswith("."):
        return f"Nome inválido: {stem!r}."
    error = variable_name_error(stem.replace(" ", "_"))
    if error:
        return error
    target = f"{stem}{suffix}"
    if target.lower() == VARIABLES_JSON:
        return f"O nome {VARIABLES_JSON!r} é reservado para as variáveis."
    for other in existing:
        if other == current:
            continue
        if other.lower() == target.lower():
            return f"Já existe {display_name(other)!r}."
        if text_variable(other) == text_variable(target):
            return f"{display_name(other)!r} já gera a variável {text_variable(target)!r}."
    return None


# ---------------------------------------------------------------- shared models
def read_template_name(project: Path) -> str | None:
    """The shared model selected for ``project``."""
    data = LauFile(project).read_internal(MODEL_ENTRY)
    return Path(data.decode("utf-8", errors="replace").strip()).stem or None if data else None


def write_template_name(project: Path, name: str) -> None:
    LauFile(project).update({MODEL_ENTRY: f"{name}\n"})


def templates_dir() -> Path:
    path = load_config().templates_path
    if path is None:
        raise ProjectFileError(
            "Pasta de modelos não configurada (Configurações → Preferências…)."
        )
    if not path.is_dir():
        raise ProjectFileError(f"Pasta de modelos não encontrada: {path}")
    return path


def list_templates() -> list[str]:
    """Names of the subfolders of the templates folder."""
    return sorted(p.name for p in templates_dir().iterdir() if p.is_dir() and not p.name.startswith("."))


def list_models() -> list[str]:
    """What a new laudo can be created from: ``list_templates()`` and the ``.lau`` files of the templates folder."""
    laus = [p.name for p in templates_dir().iterdir() if is_lau(p) and p.is_file() and not p.name.startswith(".")]
    return sorted([*list_templates(), *laus], key=str.lower)


def model_dir(name: str) -> Path:
    if not name or Path(name).name != name or name.startswith("."):
        raise ProjectFileError(f"Nome de modelo inválido: {name!r}")
    return templates_dir() / name


def _model_contents(name: str) -> tuple[dict[str, bytes], list[Path]]:
    """Texts/variables of model ``name`` and its other files (everything else except ``.docx``)."""
    src = model_dir(name)
    if not src.is_dir():
        raise ProjectFileError(f"Modelo não encontrado: {src}")
    store = LauFile(src, shared_model=True)
    loose = read_loose(src)
    texts = store.read_all() if store.is_packed else upgrade_variables(loose)
    others = sorted(
        p for p in src.iterdir()
        if p.is_file() and p.suffix.lower() != ".docx" and not is_lau(p) and p.name not in loose
    )
    return texts, others


def create_from_model(name: str, folder: Path) -> list[str]:
    """Create a laudo in ``folder`` from the model ``name`` (of ``list_models``) and return the names of the files
    copied. As in ``LauFile.create_folder``, the folder may exist, and what is already in it is kept."""
    changes: dict[str, str | bytes | None]
    others: list[Path] = []
    photos: Path | None = None
    src = model_dir(name)
    laudo = LauFile(src)
    if (src.is_file() and is_lau(src)) or (src.is_dir() and laudo.is_folder):
        changes = {**laudo.read_all(), **laudo.read_scripts()}
        for document in DOCUMENTS:
            path = laudo.document_path(document)
            if path is not None:
                changes[document] = path.read_bytes()
        photos = laudo.photos_dir()
        # Photos already in the folder are the ones of the case: not mixed with those of the model.
        if photos.is_dir() and not (folder / "fotos").exists():
            changes[CAPTIONS_ENTRY] = laudo.read_internal(CAPTIONS_ENTRY) or dump_captions({})
        else:
            photos = None
        reference = laudo.read_internal(MODEL_ENTRY)  # it may use the template of another model
    else:
        texts, others = _model_contents(name)
        changes = {**texts, **{p.name: p.read_bytes() for p in others if is_script_name(p.name)}}
        others = [p for p in others if not is_script_name(p.name)]
        reference = f"{name}\n".encode()
    existed = folder.exists()
    store = LauFile.create_folder(folder)
    try:
        for document in DOCUMENTS:
            if store.loose_document(document) is not None:
                changes.pop(document, None)
        copied = [n for n in changes if n != CAPTIONS_ENTRY]
        if photos is not None:
            shutil.copytree(photos, folder / "fotos")
            copied.append("fotos")
        store.update({**changes, **({MODEL_ENTRY: reference} if reference else {})})
        for path in others:
            if not (folder / path.name).exists():
                shutil.copy2(path, folder / path.name)
                copied.append(path.name)
    except (LaudoError, OSError):
        if not existed:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    return sorted(copied)


def saved_model_names() -> list[str]:
    """Names to offer in "Salvar como modelo": the models there are, without ``.lau``."""
    return sorted({n[: -len(LAU_SUFFIX)] if is_lau(Path(n)) else n for n in list_models()}, key=str.lower)


def saved_model_path(name: str) -> Path:
    """The ``.lau`` file where "Salvar como modelo" puts the model ``name`` (with or without the extension)."""
    name = name.strip()
    if is_lau(Path(name)):
        name = name[: -len(LAU_SUFFIX)]
    if any(c in name for c in '/\\:*?"<>|'):
        raise ProjectFileError(f"Nome de modelo inválido: {name!r}")
    return model_dir(name + LAU_SUFFIX if name else "")


def project_model_files(project: Path, *, case_data: bool = False) -> dict[str, bytes]:
    """What "Salvar como modelo" keeps: the texts, variables, scripts, template and tables (also the ones that come
    from the shared model of the laudo, since the new model has to work alone) and, with ``case_data``, the ``.json``."""
    from .template import get_template  # it imports this module

    store = LauFile(project)
    files = {n: data for n, data in store.read_all().items() if case_data or is_text_name(n) or n == VARIABLES_JSON}
    files |= store.read_scripts()
    for document in DOCUMENTS:
        with suppress(TemplateNotFoundError):
            files[document] = get_template(Path(document).stem, project).read_bytes()
    return files


def has_case_data(project: Path) -> bool:
    """Whether the laudo has photos or ``.json`` data, which only go into a model if the user wants."""
    store = LauFile(project)
    photos = store.photos_dir()
    return any(n.endswith(JSON_SUFFIX) and n != VARIABLES_JSON for n in store.names()) or (
        photos.is_dir() and any(p.is_file() for p in walk(photos)))


def save_project_as_model(
    project: Path, name: str, *, case_data: bool = False, discard: Callable[[Path], bool] | None = None,
) -> Path:
    """Write the laudo as the model ``<templates folder>/<name>.lau``, always a single file, and return its path.
    ``case_data``: also the photos, captions and ``.json``. An existing model is replaced as a whole, after ``discard``
    takes the old file away (e.g. to the trash)."""
    target = saved_model_path(name)
    store = LauFile(project)
    entries = {CAPTIONS_ENTRY: dump_captions({}), VARIABLES_JSON: b"{}\n", **project_model_files(project, case_data=case_data)}
    reference = store.read_internal(MODEL_ENTRY)  # the template may insert the subdocuments of that model
    if reference:
        entries[MODEL_ENTRY] = reference
    photos: dict[str, Path | None] = {}
    if case_data:
        entries[CAPTIONS_ENTRY] = store.read_internal(CAPTIONS_ENTRY) or entries[CAPTIONS_ENTRY]
        folder = store.photos_dir()
        if folder.is_dir():
            photos = {PHOTOS_PREFIX + p.relative_to(folder).as_posix(): p for p in walk(folder) if p.is_file()}
    new = target.with_name(f".{uuid.uuid4().hex[:8]}-{target.name}")
    try:
        LauFile(new).write_new(entries, photos)
        if target.exists() and discard is not None and not discard(target):
            raise ProjectFileError(f"Não foi possível mover o modelo anterior para a lixeira: {target}")
        new.replace(target)
    finally:
        new.unlink(missing_ok=True)
    return target
