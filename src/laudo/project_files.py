"""Project files edited by the GUI: ``context.txt``, the ``.md`` texts and shared models.

Texts and variables are read from ``context/`` when that subfolder exists, else from the
project folder (``context_folder``). A shared model is a subfolder of the templates folder;
its non-``.docx`` files are copied into new projects (``laudo init``) and
"Salvar como modelo" copies the project's ``.md`` files and ``context.txt`` back into it.
"""

import shutil
from pathlib import Path

from .config import load_config
from .errors import LaudoError

CONTEXT_TXT = "context.txt"
MD_SUFFIX = ".md"
_TEMPLATE_REF = Path(".laudo") / ".template"


class ProjectFileError(LaudoError):
    """Invalid name, missing templates folder or similar problem with project files."""


def context_folder(folder: Path) -> Path:
    """Where context.txt / .json / .md are read from (``context/`` when it exists)."""
    sub = folder / "context"
    return sub if sub.is_dir() else folder


# ---------------------------------------------------------------- context.txt
def _parse_line(line: str) -> tuple[str, str] | None:
    """``(key, value)`` for a variable line; None for blanks, comments and lines without ``=``."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    key, _, value = stripped.partition("=")
    key = key.strip()
    return (key, value.strip()) if key else None


def read_context_txt(folder: Path) -> dict[str, str]:
    ctx_file = folder / CONTEXT_TXT
    if not ctx_file.is_file():
        return {}
    context: dict[str, str] = {}
    for line in ctx_file.read_text(encoding="utf-8").splitlines():
        parsed = _parse_line(line)
        if parsed is not None:
            context[parsed[0]] = parsed[1]
    return context


def write_context_txt(folder: Path, variables: dict[str, str]) -> Path:
    """Write ``variables`` keeping comments, blank lines, order and untouched lines as they were."""
    path = folder / CONTEXT_TXT
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    out: list[str] = []
    written: set[str] = set()
    for line in lines:
        parsed = _parse_line(line)
        if parsed is None:
            out.append(line)
            continue
        key, old_value = parsed
        if key not in variables or key in written:
            continue  # removed, or a duplicate of an earlier line
        value = variables[key]
        out.append(line if value == old_value else f"{key} = {value}")
        written.add(key)
    out.extend(f"{key} = {value}" for key, value in variables.items() if key not in written)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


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
def markdown_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob(f"*{MD_SUFFIX}") if p.is_file())


def text_variable(path: Path) -> str:
    """Context key of a ``.md`` file (same rule as ``core._read_context_markdown``)."""
    return path.stem.replace(" ", "_")


def markdown_name_error(folder: Path, stem: str, current: Path | None = None) -> str | None:
    """Why ``<stem>.md`` cannot be created in ``folder`` (or ``current`` renamed to it)."""
    stem = stem.strip()
    if not stem:
        return "O nome não pode ficar vazio."
    if any(c in stem for c in '/\\:*?"<>|') or stem.startswith("."):
        return f"Nome de arquivo inválido: {stem!r}."
    error = variable_name_error(stem.replace(" ", "_"))
    if error:
        return error
    target = folder / f"{stem}{MD_SUFFIX}"
    for other in markdown_files(folder):
        if current is not None and other.resolve() == current.resolve():
            continue
        if other.name.lower() == target.name.lower():
            return f"Já existe o arquivo {other.name}."
        if text_variable(other) == text_variable(target):
            return f"{other.name} já gera a variável {text_variable(target)!r}."
    return None


# ---------------------------------------------------------------- shared models
def read_template_name(folder: Path) -> str | None:
    ref = folder / _TEMPLATE_REF
    if not ref.is_file():
        return None
    name = Path(ref.read_text(encoding="utf-8").strip()).stem
    return name or None


def write_template_name(folder: Path, name: str) -> Path:
    ref = folder / _TEMPLATE_REF
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(f"{name}\n", encoding="utf-8")
    return ref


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


def model_files(name: str) -> list[Path]:
    """Files a model copies into new projects: everything except ``.docx``."""
    src = model_dir(name)
    if not src.is_dir():
        raise ProjectFileError(f"Modelo não encontrado: {src}")
    return sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() != ".docx")


def copy_model_to_project(name: str, folder: Path, *, overwrite: bool = True) -> list[Path]:
    """Select model ``name`` for ``folder`` and copy its files (into ``context/`` when it exists)."""
    dest_dir = context_folder(folder)
    copied: list[Path] = []
    for src in model_files(name):
        dest = dest_dir / src.name
        if dest.exists() and not overwrite:
            continue
        shutil.copy2(src, dest)
        copied.append(dest)
    write_template_name(folder, name)
    return copied


def project_model_files(folder: Path) -> list[Path]:
    """Files "Salvar como modelo" copies: the ``.md`` texts and ``context.txt``."""
    src = context_folder(folder)
    files = markdown_files(src)
    if (src / CONTEXT_TXT).is_file():
        files.append(src / CONTEXT_TXT)
    return files


def save_project_as_model(folder: Path, name: str) -> list[Path]:
    """Copy the project's ``.md`` files and ``context.txt`` into model ``name`` (created if needed)."""
    dest_dir = model_dir(name)
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for src in project_model_files(folder):
        dest = dest_dir / src.name
        shutil.copy2(src, dest)
        copied.append(dest)
    return copied
