"""User configuration stored in ``~/.config/laudo/config.json``."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .errors import LaudoError

DEFAULT_OUTPUT_NAME = "laudo"
FOLDER_PLACEHOLDER = "{pasta}"
_DOC_SUFFIXES = (".docx", ".odt", ".pdf")
_INVALID_NAME_CHARS = set('<>:"/\\|?*')
# Legacy: before the config file existed, the templates folder came from this env var.
_LEGACY_TEMPLATES_ENV = "LAUDOS_TEMPLATES_FOLDER"


@dataclass
class Config:
    templates_folder: str = ""
    output_name: str = DEFAULT_OUTPUT_NAME
    open_after_gen: bool = False

    @property
    def templates_path(self) -> Path | None:
        return Path(self.templates_folder).expanduser() if self.templates_folder.strip() else None


CONFIG_KEYS: tuple[str, ...] = tuple(f.name for f in fields(Config))
_BOOL_KEYS = frozenset(f.name for f in fields(Config) if f.type in (bool, "bool"))
_TRUE = {"1", "true", "yes", "sim", "s", "on"}
_FALSE = {"0", "false", "no", "nao", "não", "n", "off", ""}


def parse_value(key: str, value: object) -> str | bool:
    """Coerce a raw value (from JSON or the command line) to the field's type."""
    if key not in _BOOL_KEYS:
        return str(value)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise LaudoError(f"Valor inválido para {key}: {value!r} (use true ou false).")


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
    if not stem.replace(FOLDER_PLACEHOLDER, "x").strip():
        raise LaudoError("O nome do arquivo gerado não pode ficar vazio.")
    bad = sorted(_INVALID_NAME_CHARS & set(stem))
    if bad:
        raise LaudoError(f"O nome do arquivo gerado não pode conter: {' '.join(bad)}")


def output_stem(folder: Path, config: Config | None = None) -> str:
    """Generated file name (no extension), with ``{pasta}`` replaced by the folder name."""
    config = config or load_config()
    name = _strip_doc_suffix(config.output_name.strip()) or DEFAULT_OUTPUT_NAME
    return name.replace(FOLDER_PLACEHOLDER, folder.resolve().name)


def default_output(folder: Path, pdf: bool, config: Config | None = None) -> Path:
    return folder / f"{output_stem(folder, config)}{'.pdf' if pdf else '.docx'}"


def default_compile_paths(folder: Path, pdf: bool, config: Config | None = None) -> tuple[Path, Path]:
    """(source, output) for ``compile``: ``<name>.docx`` -> ``<name>-final.docx/.pdf``."""
    stem = output_stem(folder, config)
    return folder / f"{stem}.docx", folder / f"{stem}-final{'.pdf' if pdf else '.docx'}"
