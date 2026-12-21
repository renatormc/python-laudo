"""User configuration stored in ``~/.config/laudo/config.json``."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .errors import LaudoError
from .lau_file import lau_path, project_dir

DEFAULT_OUTPUT_NAME = "laudo"
FOLDER_PLACEHOLDER = "{pasta}"
FILE_PLACEHOLDER = "{arquivo}"
THEME_SYSTEM = "sistema"
THEME_LIGHT = "claro"
THEME_DARK = "escuro"
THEMES = (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)
MIN_EDITOR_FONT_SIZE = 6
MAX_EDITOR_FONT_SIZE = 72
_DOC_SUFFIXES = (".docx", ".odt", ".pdf")
_INVALID_NAME_CHARS = set('<>:"/\\|?*')
# Legacy: before the config file existed, the templates folder came from this env var.
_LEGACY_TEMPLATES_ENV = "LAUDOS_TEMPLATES_FOLDER"


@dataclass
class Config:
    templates_folder: str = ""
    output_name: str = DEFAULT_OUTPUT_NAME
    open_after_gen: bool = False
    editor_font: str = ""
    editor_font_size: int = 0
    theme: str = THEME_SYSTEM  # look of the windows, one of THEMES
    check_updates: bool = True  # look for a new release when the window opens (updates.py)
    # AI agent used by "Agente de IA": a preset name (see ai.AI_PRESETS)...
    ai_tool: str = "claude"
    # ...or a full command line, with {prompt} where the prompt goes (overrides ai_tool).
    ai_command: str = ""

    @property
    def templates_path(self) -> Path | None:
        return Path(self.templates_folder).expanduser() if self.templates_folder.strip() else None


CONFIG_KEYS: tuple[str, ...] = tuple(f.name for f in fields(Config))
_BOOL_KEYS = frozenset(f.name for f in fields(Config) if f.type in (bool, "bool"))
_INT_KEYS = frozenset(f.name for f in fields(Config) if f.type in (int, "int"))
_TRUE = {"1", "true", "yes", "sim", "s", "on"}
_FALSE = {"0", "false", "no", "nao", "não", "n", "off", ""}


def validate_editor_font_size(size: int) -> None:
    if isinstance(size, bool) or (size != 0 and not (MIN_EDITOR_FONT_SIZE <= size <= MAX_EDITOR_FONT_SIZE)):
        raise LaudoError(
            f"Tamanho da fonte inválido: {size} (use 0 para o padrão ou um valor entre "
            f"{MIN_EDITOR_FONT_SIZE} e {MAX_EDITOR_FONT_SIZE})."
        )


def validate_theme(theme: str) -> None:
    if theme not in THEMES:
        raise LaudoError(f"Tema inválido: {theme!r} (use {', '.join(THEMES)}).")


def parse_value(key: str, value: object) -> str | bool | int:
    """Coerce a raw value to the field's type."""
    if key in _BOOL_KEYS:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise LaudoError(f"Valor inválido para {key}: {value!r} (use true ou false).")
    if key in _INT_KEYS:
        if isinstance(value, bool):
            raise LaudoError(f"Valor inválido para {key}: {value!r} (esperado um número inteiro).")
        if isinstance(value, int):
            num = value
        else:
            raw = str(value).strip()
            if raw == "":
                num = 0
            else:
                try:
                    num = int(raw)
                except ValueError as e:
                    raise LaudoError(f"Valor inválido para {key}: {value!r} (esperado um número inteiro).") from e
        if key == "editor_font_size":
            validate_editor_font_size(num)
        return num
    if key == "theme":
        name = str(value).strip().lower() or THEME_SYSTEM
        validate_theme(name)
        return name
    return str(value)


def config_path() -> Path:
    return Path.home() / ".config" / "laudo" / "config.json"


def load_config() -> Config:
    path = config_path()
    if not path.is_file():
        return Config(templates_folder=os.environ.get(_LEGACY_TEMPLATES_ENV, ""))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise LaudoError(f"Arquivo de configuração inválido ({path}): {e}") from e
    if not isinstance(data, dict):
        raise LaudoError(f"Arquivo de configuração inválido ({path}): esperado um objeto JSON.")
    known = {k: parse_value(k, v) for k, v in data.items() if k in CONFIG_KEYS and v is not None}
    return Config(**known)  # type: ignore[arg-type]


def save_config(config: Config) -> Path:
    validate_output_name(config.output_name)
    validate_editor_font_size(config.editor_font_size)
    validate_theme(config.theme)
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(config), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _strip_doc_suffix(name: str) -> str:
    for suffix in _DOC_SUFFIXES:
        if name.lower().endswith(suffix):
            return name[: -len(suffix)]
    return name


def validate_output_name(name: str) -> None:
    stem = _strip_doc_suffix(name.strip())
    if not stem.replace(FOLDER_PLACEHOLDER, "x").replace(FILE_PLACEHOLDER, "x").strip():
        raise LaudoError("O nome do arquivo gerado não pode ficar vazio.")
    bad = sorted(_INVALID_NAME_CHARS & set(stem))
    if bad:
        raise LaudoError(f"O nome do arquivo gerado não pode conter: {' '.join(bad)}")


def output_stem(project: Path, config: Config | None = None) -> str:
    """Generated file name (no extension), with ``{pasta}`` replaced by the name of the folder and
    ``{arquivo}`` by the name of the ``.lau`` file."""
    config = config or load_config()
    name = _strip_doc_suffix(config.output_name.strip()) or DEFAULT_OUTPUT_NAME
    if FILE_PLACEHOLDER in name:
        name = name.replace(FILE_PLACEHOLDER, lau_path(project).stem)
    return name.replace(FOLDER_PLACEHOLDER, project_dir(project).resolve().name)


def default_output(project: Path, pdf: bool, config: Config | None = None) -> Path:
    return project_dir(project) / f"{output_stem(project, config)}{'.pdf' if pdf else '.docx'}"


def default_compile_paths(project: Path, pdf: bool, config: Config | None = None) -> tuple[Path, Path]:
    """(source, output) for ``compile``: ``<name>.docx`` -> ``<name>-final.docx/.pdf``."""
    stem, folder = output_stem(project, config), project_dir(project)
    return folder / f"{stem}.docx", folder / f"{stem}-final{'.pdf' if pdf else '.docx'}"
