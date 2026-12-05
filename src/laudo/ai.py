"""Interactive AI agent sessions (Claude Code, opencode, Antigravity CLI) for editing the laudo texts.

``prepare_session`` writes ``.laudo/ai/instrucoes.md`` (the agent's role, the rules that protect the
laudo syntax — sections, ``image(...)``/``image_group(...)``/``table(...)`` lines, ``${...}``
references, Jinja tags — the texts it may edit, the available pictures and an optional first
request) and returns the command line of the tool's own interactive interface, with a short ASCII
first prompt telling it to read that file. The GUI runs it in its embedded terminal
(``gui/terminal_widget.py``), ``laudo ai`` in the current one, always in the project folder. The user then talks to the agent as usual.

The texts are copied to ``.laudo/ai/backup/`` when the session starts: ``check_session`` compares
them with the current files (protected elements removed or added, files out of scope) and
``restore_backup`` undoes everything the agent did.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import db
from .config import Config, load_config
from .errors import LaudoError
from .project_files import CONTEXT_TXT, context_folder, markdown_files

PROMPT_PLACEHOLDER = "{prompt}"
SYSTEM_PLACEHOLDER = "{system}"

# name -> interactive command line; {prompt} is the first message, {system} a short system note.
AI_PRESETS: dict[str, str] = {
    "claude": "claude --append-system-prompt {system} {prompt}",
    "opencode": "opencode --prompt {prompt}",
    "antigravity": "agy --dangerously-skip-permissions -i {prompt}",
}
AI_LABELS: dict[str, str] = {
    "claude": "Claude Code",
    "opencode": "opencode",
    "antigravity": "Antigravity CLI (agy)",
}
DEFAULT_AI_TOOL = "claude"

_AI_DIR = Path(".laudo") / "ai"
INSTRUCTIONS_FILE = _AI_DIR / "instrucoes.md"
BACKUP_DIR = _AI_DIR / "backup"
_SCOPE_FILE = BACKUP_DIR / ".escopo"
_CAPTIONS_FILE = BACKUP_DIR / ".legendas.json"
_INSTRUCTIONS_POSIX = INSTRUCTIONS_FILE.as_posix()

# Kept short and ASCII: they travel as command-line arguments (terminals, Windows shims).
SYSTEM_NOTE = (
    "You are assisting with the texts of a Brazilian forensic report (laudo). "
    f"The rules in {_INSTRUCTIONS_POSIX} apply to the whole session and override any other request."
)
FIRST_PROMPT = (
    f"Read {_INSTRUCTIONS_POSIX} now. It explains your role and the rules for editing the texts of "
    "this report, which you must follow for the whole session. Then do what its 'Pedido inicial' "
    "section asks; if there is none, answer in Brazilian Portuguese, briefly, that you are ready."
)

# Elements of the laudo syntax that the agent must keep exactly as they are.
_PROTECTED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("seção", re.compile(r"\[\[.+?\]\]")),
    ("macro", re.compile(r"^[ \t]*(?:image_group|image|table|tabela)\(.*\)[ \t]*$", re.MULTILINE)),
    ("referência", re.compile(r"\$\{[^}\n]*\}")),
    ("variável", re.compile(r"\{\{.*?\}\}", re.DOTALL)),
    ("bloco", re.compile(r"\{%.*?%\}", re.DOTALL)),
    ("comentário", re.compile(r"\{#.*?#\}", re.DOTALL)),
)

ROLE = """\
# Instruções para a edição do laudo

Você é um assistente de redação de laudos periciais. Nesta sessão, o perito vai pedir alterações
nos textos do laudo (revisão, reescrita, novos parágrafos, padronização etc.) ou nas legendas das
fotos. Converse sempre em português do Brasil. Depois de cada alteração, diga em poucas palavras o
que mudou e onde. O programa laudo recarrega os arquivos sozinho: não é preciso gerar o documento,
a não ser que o perito peça.
"""

RULES = """\
## Regras obrigatórias (valem para a sessão inteira)

Os textos estão em markdown com marcações especiais que o programa laudo transforma em documento
Word. Nos arquivos `.md`, altere apenas o texto em prosa. As marcações abaixo devem continuar
**exatamente iguais** (mesmo texto, mesma quantidade, cada uma na mesma posição em relação ao texto
em volta). Se um pedido exigir mexer nelas, explique o motivo e peça confirmação antes:

1. Seções: linhas `[[nome]]`. Não renomeie, não remova, não crie e não mude a ordem.
2. Linhas de imagem e tabela: `image(nome)`, `image_group(grupo, colunas)`, `table(título)` e
   `tabela(título)`. Cada uma fica sozinha na sua linha. Não altere nomes, grupos, colunas ou
   títulos, não junte com texto na mesma linha e não remova.
3. Referências entre `${` e `}`, como `${sala}` (cita a foto "sala" e vira o número dela) ou
   `${Tabela|valores}`. Não altere o nome dentro das chaves e não troque por números: a numeração
   é automática. Ao reescrever uma frase que cita uma foto, mantenha a referência na frase
   (ex.: "Conforme Foto ${sala}, ..."). Só cite fotos da lista "Fotos disponíveis".
4. Variáveis e comandos de template: `{{ ... }}`, `{% ... %}` e `{# ... #}`. Não altere.
5. Não crie, renomeie nem apague arquivos. Altere somente os arquivos listados em "Textos que
   podem ser alterados" e, quando o perito pedir, as legendas das fotos (exclusivamente pelas
   ações `captions`/`caption` de "Ações no editor"). Não altere `context.txt`, os arquivos
   `.docx`, a pasta `fotos/` nem a pasta `.laudo/` diretamente. Não execute comandos no terminal,
   exceto as chamadas ao editor descritas em "Ações no editor" (quando houver essa seção).
6. Mantenha o markdown simples já usado: títulos com `#`, listas com `-`, **negrito** e *itálico*.
   Não use tabelas markdown, HTML, blocos de código nem links.
7. Linguagem técnica e formal de laudo pericial. Não invente fatos, valores, datas, nomes ou
   achados que não estejam nos textos, nas fotos ou nos pedidos do perito.
"""

# Actions of the editor window (gui/agent_api.py); {url} is http://127.0.0.1:<port>/<token>.
EDITOR_API = """\
## Ações no editor

O perito acompanha a sessão na janela do programa laudo, que tem uma API local para você acionar o
editor. Use-a com `curl`, sem pedir licença, quando ajudar o perito; é o único comando de terminal
permitido. Endereço base (vale só nesta sessão): `{url}`

| Ação | Para quê | Parâmetros |
|---|---|---|
| `GET {url}/status` | pasta, textos, texto aberto e itens com alterações não salvas | — |
| `POST {url}/open` | mostrar um texto ao perito (rolando até a linha ou selecionando um trecho) ou abrir o editor de legendas | `file` (ex.: `intro.md`), `line` (opcional), `find` (opcional); ou `captions=1` |
| `GET {url}/captions` | listar as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo | `group` (opcional, filtra por grupo) |
| `POST {url}/caption` | alterar a legenda (e, se pedido, o rótulo) de uma ou mais fotos | uma foto: `name` (ex.: `sala`), `caption` (vazio apaga), `label` (opcional, ex.: `Figura`); várias em JSON: `{"captions": {"sala": "legenda", ...}}` |
| `POST {url}/message` | escrever um aviso na janela (painel de resultados) | `text` |
| `POST {url}/save` | salvar as alterações não salvas do perito (textos e legendas) | — |
| `POST {url}/gen` | gerar o laudo (docx); a resposta traz o arquivo gerado ou o erro | `pdf=1` gera PDF, `pos_edit=1` mantém `${...}` sem numerar |
| `POST {url}/compile` | numerar as referências de um laudo gerado com `pos_edit=1` | `pdf=1` gera PDF |
| `GET {url}/context` | tudo o que o modelo do laudo recebe (variáveis, textos, fotos), em JSON | — |
| `GET {url}/check` | conferir as marcações do laudo desde o início da sessão | — |

Exemplos (no PowerShell do Windows, escreva `curl.exe` em vez de `curl`):

```
curl -s {url}/status
curl -s {url}/open --data-urlencode "file=intro.md" --data-urlencode "line=12"
curl -s {url}/open --data-urlencode "file=intro.md" --data-urlencode "find=trecho alterado"
curl -s {url}/captions
curl -s {url}/caption --data-urlencode "name=sala" --data-urlencode "caption=Vista geral da sala"
curl -s {url}/message --data-urlencode "text=Revisei a descrição do local."
curl -s {url}/gen -d ""
curl -s {url}/gen -d "pdf=1"
```

Comece sempre o comando com `curl -s {url}/` (como nos exemplos): o `-d`/`--data-urlencode` faz o
POST; nas ações POST sem parâmetros, use `-d ""`.

As respostas são JSON: `{"ok": true, ...}` ou `{"ok": false, "error": "..."}`.

- Depois de alterar um texto, use `open` com `find` (ou `line`) para mostrar ao perito onde mudou.
- As legendas das fotos ficam no banco do projeto (não nos arquivos `.md`): use `captions` para ler
  as legendas atuais (e ver o arquivo em `fotos/`, se o perito pedir para analisar a imagem) e
  `caption` para gravá-las. Escreva apenas o texto descritivo da legenda, sem prefixo como
  `Foto 1 - ` (o laudo acrescenta `<rótulo> <número> - ` automaticamente).
- Antes de editar textos ou legendas, veja em `status` se há alterações não salvas do perito
  (`modified` ou `modified_captions`); se houver, peça para ele salvar ou use `save`.
- Use `gen` quando o perito pedir ou para conferir se o laudo gera sem erros depois de uma mudança
  grande. A geração pode levar alguns segundos.
- Use `check` antes de encerrar uma tarefa grande e corrija o que aparecer.
"""


@dataclass
class SessionCheck:
    changed: list[Path] = field(default_factory=list)
    changed_captions: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if not self.changed and not self.changed_captions:
            return "Nenhum texto foi alterado pela IA."
        lines: list[str] = []
        if self.changed:
            lines.append("Arquivos alterados pela IA: " + ", ".join(p.name for p in self.changed))
        if self.changed_captions:
            lines.append("Legendas alteradas pela IA: " + ", ".join(self.changed_captions))
        if self.problems:
            lines += ["", "ATENÇÃO — marcações do laudo alteradas:"]
            lines += [f"  • {p}" for p in self.problems]
            lines.append("Use 'Desfazer edição da IA' (ou 'laudo ai --undo') para voltar ao início da sessão.")
        elif self.changed:
            lines.append("As marcações do laudo (seções, imagens, tabelas, referências e variáveis) estão intactas.")
        return "\n".join(lines)


# ---------------------------------------------------------------- command
def command_template(config: Config | None = None) -> str:
    """The configured command line: ``ai_command`` when set, else the preset of ``ai_tool``."""
    config = config or load_config()
    if config.ai_command.strip():
        return config.ai_command.strip()
    tool = config.ai_tool.strip() or DEFAULT_AI_TOOL
    if tool not in AI_PRESETS:
        raise LaudoError(
            f"Ferramenta de IA desconhecida: {tool}. Opções: {', '.join(AI_PRESETS)} "
            "(ou defina ai_command com a linha de comando completa)."
        )
    return AI_PRESETS[tool]


def _split(template: str, what: str) -> list[str]:
    try:
        parts = shlex.split(template, posix=os.name != "nt")
    except ValueError as e:
        raise LaudoError(f"{what} inválido ({template!r}): {e}") from e
    if os.name == "nt":
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    return parts


def build_command(template: str, prompt: str = FIRST_PROMPT, system: str = SYSTEM_NOTE) -> list[str]:
    """Split ``template``, filling ``{prompt}`` (appended when absent) and ``{system}``."""
    parts = _split(template, "Comando da IA")
    if not parts:
        raise LaudoError("Linha de comando da IA vazia.")
    if not any(PROMPT_PLACEHOLDER in p for p in parts):
        parts.append(PROMPT_PLACEHOLDER)
    filled = []
    for p in parts:
        if p == PROMPT_PLACEHOLDER:
            filled.append(prompt)
        elif p == SYSTEM_PLACEHOLDER:
            filled.append(system)
        else:
            filled.append(p.replace(PROMPT_PLACEHOLDER, prompt).replace(SYSTEM_PLACEHOLDER, system))
    exe = shutil.which(filled[0])
    if exe is None:
        raise LaudoError(
            f"Programa '{filled[0]}' não encontrado. Instale a ferramenta de IA ou ajuste o "
            "comando em Configurações (ai_command)."
        )
    return [exe, *filled[1:]]


# ---------------------------------------------------------------- instructions
def target_files(folder: Path, files: list[Path] | None = None) -> list[Path]:
    """The ``.md`` texts the agent may edit: ``files`` (validated) or all of them."""
    ctx = context_folder(folder)
    available = markdown_files(ctx)
    if not files:
        if not available:
            raise LaudoError("Não há arquivos .md para editar.")
        return available
    by_name = {p.resolve(): p for p in available}
    result: list[Path] = []
    for f in files:
        path = f if f.is_absolute() else ctx / f
        if path.suffix.lower() != ".md":
            path = path.with_suffix(".md")
        if path.resolve() not in by_name:
            names = ", ".join(p.name for p in available) or "nenhum"
            raise LaudoError(f"Texto não encontrado: {f}. Disponíveis: {names}.")
        result.append(by_name[path.resolve()])
    return result


def _available_pictures(folder: Path) -> str:
    from .images import list_images

    fotos = folder / "fotos"
    images = list_images(folder)
    if not images:
        return "\n## Fotos disponíveis\n\nNenhuma. Não cite fotos.\n"
    names = sorted(img.stem for img in images)
    groups = sorted({img.relative_to(fotos).parent.as_posix() for img in images} - {"."})
    text = "\n## Fotos disponíveis\n\nNomes que podem ser citados com `${nome}`: " + ", ".join(names) + ".\n"
    if groups:
        text += "Grupos (subpastas de fotos/): " + ", ".join(groups) + ".\n"
    return text


def editor_api_doc(base_url: str) -> str:
    """The "Ações no editor" section: how the agent calls the window's local API (gui/agent_api.py)."""
    return EDITOR_API.replace("{url}", base_url)


def build_instructions(folder: Path, files: list[Path], request: str = "", api_url: str | None = None) -> str:
    rel = [p.resolve().relative_to(folder.resolve()).as_posix() for p in files]
    file_list = "\n".join(f"- `{r}`" for r in rel)
    text = f"{ROLE}\n## Textos que podem ser alterados\n\n{file_list}\n\n{RULES}{_available_pictures(folder)}"
    if api_url:
        text += "\n" + editor_api_doc(api_url)
    if request.strip():
        text += f"\n## Pedido inicial\n\n{request.strip()}\n"
    return text


# ---------------------------------------------------------------- protection
def protected_elements(text: str) -> Counter[str]:
    found: Counter[str] = Counter()
    for kind, pattern in _PROTECTED_PATTERNS:
        for m in pattern.finditer(text):
            found[f"{kind} {' '.join(m.group(0).split())}"] += 1
    return found


def check_protected(before: str, after: str) -> list[str]:
    """Descriptions of the protected elements removed from or added to ``before``."""
    old, new = protected_elements(before), protected_elements(after)
    problems = [f"removido: {k}" + (f" (×{n})" if n > 1 else "") for k, n in (old - new).items()]
    problems += [f"adicionado: {k}" + (f" (×{n})" if n > 1 else "") for k, n in (new - old).items()]
    return problems


# ---------------------------------------------------------------- backup
def _project_texts(folder: Path) -> dict[str, str]:
    ctx = context_folder(folder)
    paths = markdown_files(ctx) + ([ctx / CONTEXT_TXT] if (ctx / CONTEXT_TXT).is_file() else [])
    return {p.name: p.read_text(encoding="utf-8", errors="replace") for p in paths}


def _normalized_captions(folder: Path) -> dict[str, db.PicInfo]:
    return {
        name: db.PicInfo(info.caption, db.normalize_label(info.label))
        for name, info in db.get_pic_infos(folder).items()
    }


def _backup_captions(folder: Path) -> dict[str, db.PicInfo] | None:
    path = folder / _CAPTIONS_FILE
    if not path.is_file():
        return None
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    result: dict[str, db.PicInfo] = {}
    for name, entry in raw.items():
        if isinstance(entry, dict):
            cap = str(entry.get("caption", ""))
            lbl = db.normalize_label(str(entry.get("label", "")))
            result[str(name)] = db.PicInfo(cap, lbl)
    return result


def _write_backup(folder: Path, targets: list[Path]) -> None:
    backup = folder / BACKUP_DIR
    if backup.exists():
        shutil.rmtree(backup)
    backup.mkdir(parents=True)
    for name, text in _project_texts(folder).items():
        (backup / name).write_text(text, encoding="utf-8")
    (folder / _SCOPE_FILE).write_text("\n".join(p.name for p in targets), encoding="utf-8")
    captions_data = {
        name: {"caption": info.caption, "label": info.label}
        for name, info in _normalized_captions(folder).items()
    }
    (folder / _CAPTIONS_FILE).write_text(
        json.dumps(captions_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _backup_texts(folder: Path) -> dict[str, str]:
    backup = folder / BACKUP_DIR
    return {
        p.name: p.read_text(encoding="utf-8")
        for p in sorted(backup.iterdir())
        if p.is_file() and not p.name.startswith(".")
    }


def has_backup(folder: Path) -> bool:
    return (folder / BACKUP_DIR).is_dir()


def check_session(folder: Path) -> SessionCheck:
    """Compare the texts and captions with the backup taken when the last AI session started."""
    if not has_backup(folder):
        raise LaudoError("Nenhuma sessão de IA foi aberta nesta pasta.")
    before, after = _backup_texts(folder), _project_texts(folder)
    scope_file = folder / _SCOPE_FILE
    scope = set(scope_file.read_text(encoding="utf-8").splitlines()) if scope_file.is_file() else set(before)
    ctx = context_folder(folder)
    result = SessionCheck()
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        result.changed.append(ctx / name)
        if name not in scope:
            what = "criado" if old is None else "apagado" if new is None else "alterado"
            result.problems.append(f"{name}: arquivo {what}, mas não fazia parte da sessão")
            continue
        result.problems += [f"{name}: {p}" for p in check_protected(old or "", new or "")]
    before_caps = _backup_captions(folder)
    if before_caps is not None:
        after_caps = _normalized_captions(folder)
        for name in sorted(set(before_caps) | set(after_caps)):
            if before_caps.get(name, db.PicInfo()) != after_caps.get(name, db.PicInfo()):
                result.changed_captions.append(name)
    return result


def restore_backup(folder: Path) -> list[Path]:
    """Put the texts and captions back as they were when the last AI session started; returns the files written.

    ``.md`` files created by the agent are left in place (they were not in the backup).
    """
    if not has_backup(folder):
        raise LaudoError("Não há edição da IA para desfazer.")
    ctx = context_folder(folder)
    restored: list[Path] = []
    for name, text in _backup_texts(folder).items():
        target = ctx / name
        if not target.is_file() or target.read_text(encoding="utf-8", errors="replace") != text:
            target.write_text(text, encoding="utf-8")
            restored.append(target)
    before_caps = _backup_captions(folder)
    if before_caps is not None:
        after_caps = _normalized_captions(folder)
        cap_updates = [
            (name, before_caps.get(name, db.PicInfo()))
            for name in sorted(set(before_caps) | set(after_caps))
            if before_caps.get(name, db.PicInfo()) != after_caps.get(name, db.PicInfo())
        ]
        if cap_updates:
            db.set_pic_infos(cap_updates, folder)
            restored.append(db.db_path(folder))
    shutil.rmtree(folder / BACKUP_DIR)
    return restored


# ---------------------------------------------------------------- session
def prepare_session(
    folder: Path, files: list[Path] | None = None, request: str = "", *, config: Config | None = None,
    api_url: str | None = None,
) -> list[str]:
    """Write the instructions and the backup; returns the agent's interactive command line.

    ``api_url`` is the base URL of the editor's local API (GUI only): the instructions then
    explain how to call it."""
    folder = folder.resolve()
    config = config or load_config()
    targets = target_files(folder, files)
    command = build_command(command_template(config))
    if api_url and Path(command[0]).stem.lower() == "claude":
        # Let Claude Code call the editor API without asking every time (only that URL).
        command[1:1] = ["--allowedTools", f"Bash(curl -s {api_url}/*)"]
    path = folder / INSTRUCTIONS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_instructions(folder, targets, request, api_url), encoding="utf-8")
    _write_backup(folder, targets)
    return command


def run_session_here(
    folder: Path, files: list[Path] | None = None, request: str = "", *, config: Config | None = None
) -> int:
    """Run the agent in the current terminal (``laudo ai``); returns its exit code."""
    command = prepare_session(folder, files, request, config=config)
    try:
        return subprocess.run(command, cwd=folder.resolve()).returncode
    except OSError as e:
        raise LaudoError(f"Não foi possível executar {command[0]}: {e}") from e
    except KeyboardInterrupt:
        return 130
