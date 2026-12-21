"""Project files edited by the GUI: the variables, the ``.md`` texts and shared models.

They live in the project's ``.lau`` file (see ``lau_file``). A shared model is a subfolder of the
templates folder; its texts, variables and data (in a ``.lau`` file or loose) go into the new
project's ``.lau`` (``laudo init``), its other non-``.docx`` files are copied next to it, and
"Salvar como modelo" copies the project's texts and variables back into the model.
"""

import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

from .config import load_config
from .lau_file import (
    MD_SUFFIX,
    MODEL_ENTRY,
    VARIABLES_JSON,
    LauFile,
    ProjectFileError,
    display_name,
    is_lau,
    is_text_name,
    project_dir,
    read_loose,
    upgrade_variables,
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
            "Pasta de modelos não configurada (Configurações → Preferências… ou "
            "'laudo config templates_folder <pasta>')."
        )
    if not path.is_dir():
        raise ProjectFileError(f"Pasta de modelos não encontrada: {path}")
    return path


def list_templates() -> list[str]:
    """Names of the subfolders of the templates folder."""
    return sorted(p.name for p in templates_dir().iterdir() if p.is_dir() and not p.name.startswith("."))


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


def model_files(name: str) -> list[str]:
    """Names of the files a model gives to new projects."""
    texts, others = _model_contents(name)
    return sorted([*texts, *(p.name for p in others)])


def existing_model_files(name: str, project: Path) -> list[str]:
    """Which of ``model_files(name)`` the project already has."""
    texts, others = _model_contents(name)
    current = LauFile(project).names()
    dest_dir = project_dir(project)
    return sorted([*(n for n in texts if n in current), *(p.name for p in others if (dest_dir / p.name).exists())])


def copy_model_to_project(name: str, project: Path, *, overwrite: bool = True) -> list[str]:
    """Select model ``name`` for ``project`` and copy its files: texts, variables and data into the
    ``.lau`` file, the others next to it."""
    texts, others = _model_contents(name)
    skip = set() if overwrite else set(existing_model_files(name, project))
    changes: dict[str, str | bytes | None] = {n: data for n, data in texts.items() if n not in skip}
    copied = list(changes)
    LauFile(project).update({**changes, MODEL_ENTRY: f"{name}\n"})
    for src in others:
        if src.name not in skip:
            shutil.copy2(src, project_dir(project) / src.name)
            copied.append(src.name)
    return sorted(copied)


def project_model_files(project: Path) -> dict[str, bytes]:
    """What "Salvar como modelo" copies: the texts and variables (not the data of the case)."""
    return {n: data for n, data in LauFile(project).read_all().items() if is_text_name(n) or n == VARIABLES_JSON}


def save_project_as_model(project: Path, name: str) -> list[str]:
    """Copy the project's texts and variables into model ``name`` (created if needed).

    They go into the model's ``.lau`` file, except when the model still has loose files: models
    are shared, and people with an older laudo only read the loose ones.
    """
    dest_dir = model_dir(name)
    files = project_model_files(project)
    dest_dir.mkdir(parents=True, exist_ok=True)
    store = LauFile(dest_dir, shared_model=True)
    if not store.is_packed and read_loose(dest_dir):
        for file_name, data in files.items():
            (dest_dir / file_name).write_bytes(data)
    elif files:
        store.update(files)
    return list(files)


def model_text_names(name: str) -> list[str]:
    """Texts/variables already in model ``name`` (empty when it does not exist)."""
    return list(_model_contents(name)[0]) if model_dir(name).is_dir() else []
