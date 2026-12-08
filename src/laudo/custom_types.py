from dataclasses import dataclass
from pathlib import Path
from docxtpl import DocxTemplate
from jinja2 import Environment

from .config import Config


@dataclass
class RenderEnv:
    tpl: DocxTemplate
    jinja_env: Environment
    temp_folder: Path
    config: Config | None = None  # None: read the user config file when needed
