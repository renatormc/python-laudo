"""Python scripts of the laudo: macros that the user runs by hand, one at a time, whenever they want.

They are the ``.py`` files of ``.laudo/`` (as many as the user wants), edited in the window or by the AI agent
(``gui/main_window.py``). Each one runs on its own through ``uv``, which takes care of the Python version and of
the libraries declared in it (PEP 723); it may also import the others. Nothing runs by itself: neither opening
nor generating a laudo runs a script.

They travel with the laudo, also inside the ``.lau``. Because of that, they only run after the user has seen the
code and agreed (``approve``), once for each laudo. While an AI agent works, the approval is for the exact
content (``freeze_approval``): what it writes has to be approved too.
"""

import hashlib
import json
import locale
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path

from .config import config_path
from .errors import LaudoError
from .lau_file import DATA_DIR, SCRIPT_SUFFIX, WORKING_DIRS, LauFile, is_script_name, project_dir, walk

DEFAULT_TIMEOUT = 600  # seconds; the first run may have to download the dependencies
_MAX_OUTPUT = 3000  # characters shown in the error: the end, where the reason usually is
_MAX_SOURCE = 200_000  # characters shown to the user before approving
_MAX_APPROVED = 500

NEW_SCRIPT = '''\
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""O que este script faz.

Roda na pasta do laudo, quando você clica em Executar.
Variáveis: .laudo/variaveis.json     Textos: .laudo/<nome>.md
Dados:     .laudo/<nome>.json        Fotos:  fotos/
Bibliotecas externas: acrescente-as em dependencies, acima (ex.: ["openpyxl"]).
"""

import json
from pathlib import Path

DADOS = Path(".laudo")

# Exemplo: a variável "dados" do modelo e dos textos, a partir do dados.json
# (DADOS / "dados.json").write_text(json.dumps({"total": 10}, ensure_ascii=False), encoding="utf-8")
'''


class NotApprovedError(LaudoError):
    """The user has not agreed to run the scripts of this laudo yet."""


# ---------------------------------------------------------------- the scripts
def _sources(project: Path) -> dict[str, Path]:
    """``{name: file}`` of all the code in ``.laudo/``: the scripts and, in subfolders, modules they may import."""
    store = LauFile(project)
    if not store.is_folder or not store.data_dir.is_dir():
        return {}
    folder = store.data_dir
    found = {p.relative_to(folder): p for p in walk(folder) if p.suffix.lower() == SCRIPT_SUFFIX and p.is_file()}
    return {rel.as_posix(): p for rel, p in sorted(found.items()) if rel.parts[0] not in ("interno", *WORKING_DIRS)}


def source_text(project: Path, first: str) -> str:
    """The code that may run with the script ``first``, for the user to check: its own, then the others'."""
    sources = _sources(project)
    text = "\n\n".join(
        f"# ===== {name}\n{sources[name].read_text(encoding='utf-8', errors='replace')}"
        for name in sorted(sources, key=lambda n: n != first)
    )
    return text if len(text) <= _MAX_SOURCE else f"{text[:_MAX_SOURCE]}\n… (continua: veja os arquivos na pasta)"


def script_name_error(existing: Iterable[str], name: str, current: str | None = None) -> str | None:
    """Why the script ``name`` cannot be created among the ``existing`` ones (or ``current`` renamed to it)."""
    if not is_script_name(name) or any(c in name for c in '*?"<>|') or name != name.strip():
        return f"Nome inválido: {name!r}. Use um nome terminado em .py, como importar_planilha.py."
    if any(n.casefold() == name.casefold() for n in existing if n != current):
        return f"Já existe {name!r}."
    return None


# ---------------------------------------------------------------- approval
# By folder, so that the author is not asked again at each change; and by content, for a laudo that is
# stored in a .lau and opened again.
def _approved_file() -> Path:
    return config_path().with_name("scripts-aprovados.json")


def _approved() -> dict[str, list[str]]:
    try:
        data: object = json.loads(_approved_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    result: dict[str, list[str]] = {"folders": [], "contents": []}
    if isinstance(data, dict):
        for key in result:
            items = data.get(key)
            result[key] = [i for i in items if isinstance(i, str)] if isinstance(items, list) else []
    return result


def _save_approved(approved: dict[str, list[str]]) -> None:
    path = _approved_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {key: items[:_MAX_APPROVED] for key, items in approved.items()}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _key(project: Path) -> str:
    return os.path.normcase(project.resolve())


def content_digest(project: Path) -> str | None:
    """Identifies the current code of the scripts; None when there are none."""
    sources = _sources(project)
    if not sources:
        return None
    result = hashlib.sha256()
    for name, path in sources.items():
        result.update(f"{name}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return result.hexdigest()


def needs_approval(project: Path) -> bool:
    digest, approved = content_digest(project), _approved()
    return digest is not None and _key(project) not in approved["folders"] and digest not in approved["contents"]


def approve_content(digest: str) -> None:
    """Let the scripts run while their code is the one of ``digest``."""
    approved = _approved()
    approved["contents"] = [digest, *(c for c in approved["contents"] if c != digest)]
    _save_approved(approved)


def approve(project: Path) -> None:
    """Let the scripts of this laudo run, also after they change."""
    approved, key = _approved(), _key(project)
    approved["folders"] = [key, *(f for f in approved["folders"] if f != key)]
    _save_approved(approved)


def freeze_approval(project: Path) -> None:
    """From now on the approval is for the current content only: the folder is going away, and another laudo may
    take its place, or an AI agent may change the scripts."""
    approved, key = _approved(), _key(project)
    if key not in approved["folders"]:
        return
    approved["folders"].remove(key)
    digest = content_digest(project)
    if digest is not None:
        approved["contents"] = [digest, *(c for c in approved["contents"] if c != digest)]
    _save_approved(approved)


def after_unpack(project: Path) -> None:
    """A folder that has just come out of a ``.lau`` is only approved if its content was."""
    approved, key = _approved(), _key(project)
    if key in approved["folders"]:
        approved["folders"].remove(key)
        _save_approved(approved)
    if content_digest(project) is not None and not needs_approval(project):
        approve(project)


# ---------------------------------------------------------------- run
def _find_uv() -> str:
    # Programs opened from the applications menu may not have the folders of the user in PATH.
    places = [Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"]
    found = shutil.which("uv") or shutil.which("uv", path=os.pathsep.join(map(str, places)))
    if found is None:
        raise LaudoError(
            "Os scripts são executados com o uv, e ele não foi encontrado. "
            "Instale-o (https://docs.astral.sh/uv/getting-started/installation/) e tente de novo."
        )
    return found


def _kill(process: subprocess.Popen[bytes]) -> None:
    """Kill the program and what it started."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8").strip()
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False), errors="replace").strip()


def run_script(project: Path, name: str, *, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Run the script ``name`` in the folder of the laudo (not in ``.laudo/``) and return what it printed; raises
    ``LaudoError`` when it fails or takes too long."""
    if not LauFile(project).is_folder or not is_script_name(name) or name not in _sources(project):
        raise LaudoError(f"Script não encontrado: {name}.")
    if needs_approval(project):
        raise NotApprovedError(
            "Os scripts deste laudo ainda não foram autorizados neste computador. Clique em Executar, na janela, para "
            "conferi-los e autorizá-los."
        )
    # --no-project: a pyproject.toml in a folder above has nothing to do with it
    command = [_find_uv(), "run", "--quiet", "--no-project", "--script", f"{DATA_DIR}/{name}"]
    # Not the environment where laudo itself is installed.
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH")}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # The output goes to a file: with a pipe, a program left in the background would hold laudo.
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.Popen(
                command, cwd=project_dir(project), env=env,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=sys.platform != "win32",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # only exists on Windows
            )
        except OSError as e:
            raise LaudoError(f"Não foi possível executar o uv: {e}") from e
        problem = ""
        try:
            code = process.wait(timeout)
            if code != 0:
                problem = f"terminou com erro (código {code})"
        except subprocess.TimeoutExpired:
            _kill(process)
            problem = f"não terminou em {timeout:g} s e foi interrompido"
        output.seek(0)
        text = _decode(output.read())
    if not problem:
        return text
    raise LaudoError(
        f"O script {name} {problem}."
        + (f"\n\n{'…' if len(text) > _MAX_OUTPUT else ''}{text[-_MAX_OUTPUT:]}" if text else "")
    )
