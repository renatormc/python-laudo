"""Interactive AI agent sessions (Claude Code, opencode, Antigravity CLI) for editing the laudo texts.

``prepare_session`` writes ``instructions_file()`` (the agent's role, the rules that protect the
laudo syntax — sections, ``image(...)``/``image_group(...)``/``table(...)`` lines, ``${...}``
references, Jinja tags — the texts it may edit, the available pictures and an optional first
request) and returns the command line of the tool's own interactive interface, with a short ASCII
first prompt telling it to read that file. The GUI runs it in its embedded terminal
(``gui/terminal_widget.py``), ``laudo ai`` in the current one, always in the project folder. The user then talks to the agent as usual.

The texts live inside the ``.lau`` file, which agents cannot edit, so the session works on a copy in
``work_dir()``. ``sync_session`` carries changes both ways between that copy and
the ``.lau`` file; it runs while the agent works (GUI: on every change on disk; ``laudo ai``: every
second) and before each check or undo.

``end_session`` removes the copy.

The texts are also copied to ``laudo/ia/``, in the ``.lau`` file, when the session starts: ``check_session``
compares them with the current ones (protected elements removed or added, files out of scope) and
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
from .lau_file import CONFLICTS_PREFIX, LauFile, decode, digest, display_name, is_context_name, project_dir, read_loose
from .errors import LaudoError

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

# Entries of the .lau file with the state at the start of the last session.
_BACKUP_PREFIX = "laudo/ia/"
_BACKUP_TEXTS = _BACKUP_PREFIX + "textos/"
_BACKUP_SCOPE = "escopo.txt"
_BACKUP_CAPTIONS = "legendas.json"


def ai_dir(project: Path) -> Path:
    """Files of the AI session of this ``.lau``: ``.laudo/<name>/ai`` next to it."""
    return LauFile(project).state_dir() / "ai"


def instructions_file(project: Path) -> Path:
    return ai_dir(project) / "instrucoes.md"


def work_dir(project: Path) -> Path:
    """The copy of the texts that the agent edits."""
    return ai_dir(project) / "textos"


def _sync_file(project: Path) -> Path:
    return ai_dir(project) / "sincronizado.json"


def _rel(path: Path, project: Path) -> str:
    """``path`` as the agent sees it, from the folder it runs in."""
    return path.relative_to(LauFile(project).folder).as_posix()


# Both are kept short and ASCII: they travel as command-line arguments (terminals, Windows shims).
def system_note(project: Path) -> str:
    return (
        "You are assisting with the texts of a Brazilian forensic report (laudo). "
        f"The rules in {_rel(instructions_file(project), project)} apply to the whole session and "
        "override any other request."
    )


def first_prompt(project: Path) -> str:
    return (
        f"Read {_rel(instructions_file(project), project)} now. It explains your role and the rules for "
        "editing the texts of this report, which you must follow for the whole session. Then do what its "
        "'Pedido inicial' section asks; if there is none, answer in Brazilian Portuguese, briefly, that "
        "you are ready."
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
Word. Os arquivos listados acima são a cópia de trabalho dos textos guardados no
arquivo `.lau`: edite só a cópia; o laudo leva as alterações para o `.lau`. Nos arquivos `.md`, altere apenas o texto em prosa. As marcações abaixo devem continuar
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
   ações `captions`/`caption` de "Ações no editor"). Não altere as variáveis (`variaveis.json`), os
   outros arquivos `.json`, `.docx` e `.lau`, a pasta `fotos/` nem o resto da pasta `.laudo/` diretamente. Não execute comandos no terminal,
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
| `POST {url}/open` | mostrar um texto ao perito (rolando até a linha ou selecionando um trecho) ou abrir o editor de imagens (legendas) | `file` (ex.: `intro.md`), `line` (opcional), `find` (opcional); ou `captions=1` |
| `GET {url}/captions` | listar as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo | `group` (opcional, filtra por grupo) |
| `POST {url}/caption` | alterar a legenda (e, se pedido, o rótulo) de uma ou mais fotos | uma foto: `name` (ex.: `sala`), `caption` (vazio apaga), `label` (opcional, ex.: `Figura`); várias em JSON: `{"captions": {"sala": "legenda", ...}}` |
| `POST {url}/message` | escrever um aviso na janela (aparece num diálogo; use só para o que o perito precisa saber) | `text` |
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
- As legendas das fotos ficam dentro do `.lau` (não nos arquivos `.md`): use `captions` para ler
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
    changed: list[str] = field(default_factory=list)
    changed_captions: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if not self.changed and not self.changed_captions:
            return "Nenhum texto foi alterado pela IA."
        lines: list[str] = []
        if self.changed:
            lines.append("Textos alterados pela IA: " + ", ".join(map(display_name, self.changed)))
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


def build_command(template: str, prompt: str, system: str) -> list[str]:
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
def target_files(folder: Path, files: list[Path] | None = None) -> list[str]:
    """Names of the ``.md`` texts the agent may edit: ``files`` (validated) or all of them."""
    available = LauFile(folder).text_names()
    if not files:
        if not available:
            raise LaudoError("Não há arquivos .md para editar.")
        return available
    result: list[str] = []
    for f in files:
        name = f.name if f.suffix.lower() == ".md" else f"{f.name}.md"
        if name not in available:
            raise LaudoError(f"Texto não encontrado: {f}. Disponíveis: {', '.join(available) or 'nenhum'}.")
        result.append(name)
    return result


def _available_pictures(folder: Path) -> str:
    from .images import fotos_dir, list_images

    fotos = fotos_dir(folder)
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


def build_instructions(folder: Path, files: list[str], request: str = "", api_url: str | None = None) -> str:
    file_list = "\n".join(f"- `{_rel(work_dir(folder) / name, folder)}`" for name in files)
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
def _write_sync_state(folder: Path, files: dict[str, bytes]) -> None:
    state = {name: digest(data) for name, data in files.items()}
    tmp = _sync_file(folder).with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_sync_file(folder))


def _start_work_copy(folder: Path) -> None:
    work = work_dir(folder)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    files = LauFile(folder).read_all()
    for name, data in files.items():
        (work / name).write_bytes(data)
    _write_sync_state(folder, files)


def sync_session(folder: Path) -> list[str]:
    """Carry changes between the agent's working copy and the ``.lau`` file (no-op without a session).

    Each file is compared with its state at the previous sync, so the side that changed wins. When
    both did, the agent's version wins and the other one is kept in the ``.lau`` file too
    (``CONFLICTS_PREFIX``); returns the names of these files.
    """
    copy, state_file = work_dir(folder), _sync_file(folder)
    if not copy.is_dir() or not state_file.is_file():
        return []
    raw: object = json.loads(state_file.read_text(encoding="utf-8"))
    base: dict[str, object] = raw if isinstance(raw, dict) else {}
    store = LauFile(folder)
    work, packed = read_loose(copy), store.read_all()
    to_zip: dict[str, str | bytes | None] = {}
    to_work: dict[str, bytes | None] = {}
    conflicts: list[str] = []
    for name in sorted({*work, *packed, *(n for n in base if is_context_name(n))}):
        ours, theirs, last = work.get(name), packed.get(name), base.get(name)
        if ours == theirs:
            continue
        if digest(ours) == last or (ours is None and theirs is not None and digest(theirs) != last):
            to_work[name] = theirs
            continue
        if digest(theirs) != last and theirs is not None:
            conflicts.append(name)
            to_zip[CONFLICTS_PREFIX + name] = theirs
        to_zip[name] = ours
    if to_zip:
        store.update(to_zip)
    for name, data in to_work.items():
        if data is None:
            (copy / name).unlink(missing_ok=True)
        else:
            (copy / name).write_bytes(data)
    synced = {n: d for n, d in {**work, **to_work}.items() if d is not None}
    if {n: digest(d) for n, d in synced.items()} != base:
        _write_sync_state(folder, synced)
    return conflicts


def _project_texts(folder: Path) -> dict[str, str]:
    return {name: decode(data, errors="replace") for name, data in LauFile(folder).read_all().items()}


def _normalized_captions(folder: Path) -> dict[str, db.PicInfo]:
    return {
        name: db.PicInfo(info.caption, db.normalize_label(info.label))
        for name, info in db.get_pic_infos(folder).items()
    }


def _backup_captions(folder: Path) -> dict[str, db.PicInfo] | None:
    data = LauFile(folder).read_state(_BACKUP_PREFIX).get(_BACKUP_CAPTIONS)
    if data is None:
        return None
    raw: object = json.loads(data)
    if not isinstance(raw, dict):
        return {}
    result: dict[str, db.PicInfo] = {}
    for name, entry in raw.items():
        if isinstance(entry, dict):
            cap = str(entry.get("caption", ""))
            lbl = db.normalize_label(str(entry.get("label", "")))
            result[str(name)] = db.PicInfo(cap, lbl)
    return result


def _write_backup(folder: Path, targets: list[str]) -> None:
    """Store the current texts and captions in the ``.lau`` file, replacing the previous session's."""
    store = LauFile(folder)
    captions_data = {
        name: {"caption": info.caption, "label": info.label}
        for name, info in _normalized_captions(folder).items()
    }
    changes: dict[str, str | bytes | None] = {_BACKUP_PREFIX + name: None for name in store.read_state(_BACKUP_PREFIX)}
    changes |= {CONFLICTS_PREFIX + name: None for name in _conflicts(folder)}
    changes |= {f"{_BACKUP_TEXTS}{name}": data for name, data in store.read_all().items()}
    changes[_BACKUP_PREFIX + _BACKUP_SCOPE] = "\n".join(targets)
    changes[_BACKUP_PREFIX + _BACKUP_CAPTIONS] = json.dumps(captions_data, ensure_ascii=False, indent=2)
    store.update(changes)


def _conflicts(folder: Path) -> list[str]:
    """Texts of which a version was replaced during the session."""
    return [name for name in LauFile(folder).read_state(CONFLICTS_PREFIX) if is_context_name(name)]


def has_backup(folder: Path) -> bool:
    return bool(LauFile(folder).read_state(_BACKUP_PREFIX))


def check_session(folder: Path) -> SessionCheck:
    """Compare the texts and captions with the backup taken when the last AI session started."""
    if not has_backup(folder):
        raise LaudoError("Nenhuma sessão de IA foi aberta nesta pasta.")
    sync_session(folder)
    before = {name: decode(data, errors="replace") for name, data in LauFile(folder).read_state(_BACKUP_TEXTS).items()}
    after = _project_texts(folder)
    scope = set(LauFile(folder).read_state(_BACKUP_PREFIX)[_BACKUP_SCOPE].decode("utf-8").splitlines())
    result = SessionCheck()
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        result.changed.append(name)
        if name not in scope:
            what = "criado" if old is None else "apagado" if new is None else "alterado"
            result.problems.append(f"{display_name(name)}: {what}, mas não fazia parte da sessão")
            continue
        result.problems += [f"{display_name(name)}: {p}" for p in check_protected(old or "", new or "")]
    result.problems += [
        f"{display_name(name)}: também foi alterado fora da sessão; a outra versão está dentro do .lau, em {CONFLICTS_PREFIX}{name}"
        for name in _conflicts(folder)
    ]
    before_caps = _backup_captions(folder)
    if before_caps is not None:
        after_caps = _normalized_captions(folder)
        for name in sorted(set(before_caps) | set(after_caps)):
            if before_caps.get(name, db.PicInfo()) != after_caps.get(name, db.PicInfo()):
                result.changed_captions.append(name)
    return result


def restore_backup(folder: Path) -> list[str]:
    """Put the texts and captions back as they were when the last AI session started; returns the names of what changed.

    ``.md`` files created by the agent are left in place (they were not in the backup).
    """
    if not has_backup(folder):
        raise LaudoError("Não há edição da IA para desfazer.")
    sync_session(folder)
    store = LauFile(folder)
    current = store.read_all()
    changes: dict[str, str | bytes | None] = {
        name: data for name, data in LauFile(folder).read_state(_BACKUP_TEXTS).items() if current.get(name) != data
    }
    if changes:
        store.update(changes)
        sync_session(folder)  # the agent may still be running: its copy goes back too
    restored = list(changes)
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
            restored.append("legendas das fotos")
    store.update({_BACKUP_PREFIX + name: None for name in store.read_state(_BACKUP_PREFIX)})
    return restored


# ---------------------------------------------------------------- session
def prepare_session(
    folder: Path, files: list[Path] | None = None, request: str = "", *, config: Config | None = None,
    api_url: str | None = None,
) -> list[str]:
    """Write the instructions and the backup; returns the agent's interactive command line.

    ``api_url`` is the base URL of the editor's local API (GUI only): the instructions then
    explain how to call it."""
    folder = LauFile(folder.resolve()).path
    config = config or load_config()
    sync_session(folder)  # leftovers of a session interrupted with laudo closed
    targets = target_files(folder, files)
    command = build_command(command_template(config), first_prompt(folder), system_note(folder))
    if api_url and Path(command[0]).stem.lower() == "claude":
        # Let Claude Code call the editor API without asking every time (only that URL).
        command[1:1] = ["--allowedTools", f"Bash(curl -s {api_url}/*)"]
    path = instructions_file(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_instructions(folder, targets, request, api_url), encoding="utf-8")
    _write_backup(folder, targets)
    _start_work_copy(folder)
    return command


def end_session(folder: Path) -> None:
    """Take the last changes of the agent and remove its working files. The backup stays in the
    ``.lau`` file, for ``check_session`` and ``restore_backup``."""
    sync_session(folder)
    shutil.rmtree(ai_dir(folder), ignore_errors=True)
    LauFile(folder).prune_workspace()


def run_session_here(
    folder: Path, files: list[Path] | None = None, request: str = "", *, config: Config | None = None
) -> int:
    """Run the agent in the current terminal (``laudo ai``); returns its exit code."""
    command = prepare_session(folder, files, request, config=config)
    try:
        process = subprocess.Popen(command, cwd=project_dir(folder.resolve()))
    except OSError as e:
        raise LaudoError(f"Não foi possível executar {command[0]}: {e}") from e
    try:
        while True:
            try:
                return process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            try:
                sync_session(folder)
            except (LaudoError, OSError):
                pass  # e.g. a file being written; the next round or the final check gets it
    except KeyboardInterrupt:
        process.kill()
        process.wait()
        return 130
