"""Interactive AI agent sessions (Claude Code, opencode, Antigravity CLI) for editing the laudo texts.

``prepare_session`` writes ``instructions_file()`` (the agent's role, the rules that protect the
laudo syntax — sections, ``image(...)``/``image_group(...)``/``table(...)`` lines, ``${...}``
references, Jinja tags — the texts it may edit, the available pictures and an optional first
request) and returns the command line of the tool's own interactive interface, with a short ASCII
first prompt telling it to read that file. The GUI runs it in its embedded terminal
(``gui/terminal_widget.py``), in the project folder. The user then
talks to the agent as usual.

The window drives nothing through the terminal: it has an MCP server (``gui/mcp_server.py``) whose
tools the agent calls to show texts, save, generate, edit captions and scripts. ``prepare_session``
starts the agent already configured to use it (``_connect_mcp``: ``--mcp-config`` for Claude Code,
``OPENCODE_CONFIG_CONTENT`` for opencode, ``.agents/mcp_config.json`` of the folder for the
Antigravity CLI, removed by ``end_session``; ``{mcp_config}``/``{mcp_url}`` in a custom command).

The session does not touch the files of the laudo: it works on a copy of the texts in
``work_dir()``. ``sync_session`` carries changes both ways between that copy and
the ``.lau`` file; it runs while the agent works (on every change on disk) and before each check or undo.

``end_session`` removes the copy.

The texts, captions and scripts are also copied to ``laudo/ia/`` (``.laudo/interno/ia/`` in the folder) when the session starts: ``check_session``
compares them with the current ones (protected elements removed or added, files out of scope) and
``restore_backup`` undoes everything the agent did.
"""

import json
import os
import re
import shlex
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import db
from .config import Config, load_config
from .lau_file import CONFLICTS_PREFIX, LauFile, decode, digest, disk_name, display_name, is_context_name, project_dir, read_loose
from .errors import LaudoError

PROMPT_PLACEHOLDER = "{prompt}"
SYSTEM_PLACEHOLDER = "{system}"
MCP_CONFIG_PLACEHOLDER = "{mcp_config}"  # path of a JSON file {"mcpServers": {"laudo": {...}}}
MCP_URL_PLACEHOLDER = "{mcp_url}"
MCP_SERVER_NAME = "laudo"  # the agent sees the tools as mcp__laudo__status etc.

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
_BACKUP_SCRIPTS = "scripts.json"  # {name: code}; missing in the sessions of earlier versions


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
nos textos do laudo (revisão, reescrita, novos parágrafos, padronização etc.), nas legendas das
fotos ou nos scripts em Python. Converse sempre em português do Brasil. Depois de cada alteração, diga em poucas palavras o
que mudou e onde. O programa laudo recarrega os arquivos sozinho: não é preciso gerar o documento,
a não ser que o perito peça.
"""

RULES = """\
## Regras obrigatórias (valem para a sessão inteira)

Os textos estão em markdown com marcações especiais que o programa laudo transforma em documento
Word. Os arquivos listados acima são a cópia de trabalho dos textos do laudo:
edite só a cópia; o programa leva as alterações para o laudo (os originais ficam na pasta `.laudo/`, em
que você não deve mexer). Nos arquivos `.md`, altere apenas o texto em prosa. As marcações abaixo devem continuar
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
   podem ser alterados" e, quando o perito pedir, as legendas das fotos e os scripts em
   Python (exclusivamente pelas ferramentas de "Ações no editor"). Não altere as variáveis
   (`variaveis.json`), os outros arquivos `.json`, `.docx` e `.lau`, a pasta `fotos/` nem o resto da
   pasta `.laudo/` diretamente. Não execute comandos no terminal.
6. Mantenha o markdown simples já usado: títulos com `#`, listas com `-`, **negrito** e *itálico*.
   Não use tabelas markdown, HTML, blocos de código nem links.
7. Linguagem técnica e formal de laudo pericial. Não invente fatos, valores, datas, nomes ou
   achados que não estejam nos textos, nas fotos ou nos pedidos do perito.
"""

# How the agent drives the editor window: the tools of its MCP server (gui/mcp_server.py).
EDITOR_TOOLS = """\
## Ações no editor

O perito acompanha a sessão na janela do programa laudo. Você tem as ferramentas do servidor MCP
`laudo`, que comandam essa janela: use-as, sem pedir licença, quando ajudar o perito. Cada ferramenta
traz a descrição dos seus parâmetros.

| Ferramenta | Para quê |
|---|---|
| `status` | pasta, textos, scripts, texto aberto e itens com alterações não salvas |
| `open` | mostrar um texto ao perito (na linha ou selecionando um trecho) ou abrir o editor de imagens |
| `list_captions` | listar as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo |
| `set_captions` | alterar a legenda (e, se pedido, o rótulo) de uma ou mais fotos |
| `list_scripts` | ler os scripts em Python do laudo e se o perito já autorizou o código atual |
| `write_script` | criar ou substituir um script (o arquivo inteiro) |
| `delete_script` | mandar um script para a lixeira |
| `run_script` | executar um script; o resultado traz o que ele imprimiu ou o erro |
| `message` | mostrar um aviso na janela (só para o que o perito precisa saber) |
| `save` | salvar as alterações não salvas do perito (textos e legendas) |
| `generate` | gerar o laudo (docx ou PDF); o resultado traz o arquivo gerado ou o erro |
| `compile` | numerar as referências de um laudo gerado com `pos_edit` |
| `context` | tudo o que o modelo do laudo recebe (variáveis, textos, fotos), em JSON |
| `check` | conferir as marcações do laudo desde o início da sessão |

- Depois de alterar um texto, use `open` com `find` (ou `line`) para mostrar ao perito onde mudou.
- As legendas das fotos ficam dentro do laudo (não nos arquivos `.md`): use `list_captions` para ler
  as legendas atuais (e ver o arquivo em `fotos/`, se o perito pedir para analisar a imagem) e
  `set_captions` para gravá-las. Escreva apenas o texto descritivo da legenda, sem prefixo como
  `Foto 1 - ` (o laudo acrescenta `<rótulo> <número> - ` automaticamente).
- Antes de editar textos ou legendas, veja em `status` se há alterações não salvas do perito
  (`modified` ou `modified_captions`); se houver, peça para ele salvar ou use `save`.
- Use `generate` quando o perito pedir ou para conferir se o laudo gera sem erros depois de uma
  mudança grande. A geração pode levar alguns segundos.
- Use `check` antes de encerrar uma tarefa grande e corrija o que aparecer.

### Scripts em Python

O laudo pode ter quantos scripts o perito quiser. Eles funcionam como macros: cada um faz uma tarefa
(preparar dados, variáveis, textos ou fotos) e só roda, com `uv`, quando o perito clica nele ou quando
você usa `run_script`. **Nenhum roda sozinho ao gerar o laudo.** Só crie, altere ou execute um script
quando o perito pedir. Dê um nome que diga o que ele faz, como `importar_planilha.py`, e grave o
código inteiro com `write_script`. Exemplo de conteúdo:

```python
# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
import json
from pathlib import Path

Path(".laudo/dados.json").write_text(json.dumps({"total": 10}), encoding="utf-8")
```

- O script roda **na pasta do laudo** (a que contém `fotos/` e onde o laudo é gerado). Os arquivos
  do laudo ficam em `.laudo/`: `.laudo/variaveis.json` (`{"nome": {"tipo": "texto", "valor": "..."}}`:
  altere só o `valor`, mantendo o resto), `.laudo/<texto>.md` e `.laudo/<dados>.json`, em que cada
  `.json` vira uma variável com o nome do arquivo. As planilhas e outros arquivos do perito ficam na
  pasta do laudo. Não mexa em `.laudo/interno/` nem em `.laudo/ai/`.
- As bibliotecas externas vão no bloco `# /// script` de cada script. Um script pode importar outro
  (`import util` para o `util.py`), mas as bibliotecas valem as do que é executado. Não dê a um script
  o nome de uma biblioteca (ex.: `docx.py`).
- O perito pode executar o script mais de uma vez: sempre que possível, repetir tem de dar no mesmo,
  sem acumular. Leia e grave em UTF-8, pare com uma mensagem clara (`raise SystemExit("...")`) se faltar um
  arquivo e use `print` só para o que ajudar o perito.
- Leia o código atual com `list_scripts` antes de alterá-lo. Nunca grave scripts direto em `.laudo/`
  nem os execute por conta própria: use `write_script` e `run_script`.
- Sempre que os scripts mudam, a execução precisa ser autorizada de novo: em `run_script`, a janela
  mostra o código ao perito, que decide se o executa. Avise-o antes.
"""


@dataclass
class SessionCheck:
    changed: list[str] = field(default_factory=list)
    changed_captions: list[str] = field(default_factory=list)
    changed_scripts: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def any_change(self) -> bool:
        return bool(self.changed or self.changed_captions or self.changed_scripts)

    def summary(self) -> str:
        if not self.any_change:
            return "Nenhum texto foi alterado pela IA."
        lines: list[str] = []
        if self.changed:
            lines.append("Textos alterados pela IA: " + ", ".join(map(display_name, self.changed)))
        if self.changed_captions:
            lines.append("Legendas alteradas pela IA: " + ", ".join(self.changed_captions))
        if self.changed_scripts:
            lines.append("Scripts alterados pela IA: " + ", ".join(self.changed_scripts))
        if self.problems:
            lines += ["", "ATENÇÃO — marcações do laudo alteradas:"]
            lines += [f"  • {p}" for p in self.problems]
            lines.append("Use 'Desfazer edição da IA' para voltar ao início da sessão.")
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


def build_command(template: str, prompt: str, system: str, extra: dict[str, str] | None = None) -> list[str]:
    """Split ``template``, filling ``{prompt}`` (appended when absent), ``{system}`` and the
    placeholders of ``extra`` (``{mcp_config}``, ``{mcp_url}``)."""
    parts = _split(template, "Comando da IA")
    if not parts:
        raise LaudoError("Linha de comando da IA vazia.")
    if not any(PROMPT_PLACEHOLDER in p for p in parts):
        parts.append(PROMPT_PLACEHOLDER)
    values = {PROMPT_PLACEHOLDER: prompt, SYSTEM_PLACEHOLDER: system, **(extra or {})}
    filled = []
    for p in parts:
        if p in values:
            filled.append(values[p])
        else:
            for key, value in values.items():
                p = p.replace(key, value)
            filled.append(p)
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


def build_instructions(folder: Path, files: list[str], request: str = "", editor_tools: bool = False) -> str:
    """The instructions of the session; ``editor_tools`` adds "Ações no editor" (the MCP server of the window)."""
    file_list = "\n".join(f"- `{_rel(work_dir(folder) / name, folder)}`" for name in files)
    text = f"{ROLE}\n## Textos que podem ser alterados\n\n{file_list}\n\n{RULES}{_available_pictures(folder)}"
    if editor_tools:
        text += "\n" + EDITOR_TOOLS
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


def _dump_scripts(scripts: dict[str, bytes]) -> str:
    return json.dumps({n: data.decode("utf-8", "surrogateescape") for n, data in scripts.items()}, indent=2)


def _backup_scripts(folder: Path) -> dict[str, bytes] | None:
    data = LauFile(folder).read_state(_BACKUP_PREFIX).get(_BACKUP_SCRIPTS)
    raw: object = json.loads(data) if data is not None else None
    if not isinstance(raw, dict):
        return None
    return {str(n): str(text).encode("utf-8", "surrogateescape") for n, text in raw.items()}


def _write_backup(folder: Path, targets: list[str]) -> None:
    """Store the current texts, captions and scripts in the ``.lau`` file, replacing the previous session's."""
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
    changes[_BACKUP_PREFIX + _BACKUP_SCRIPTS] = _dump_scripts(store.read_scripts())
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
        f"{display_name(name)}: também foi alterado fora da sessão; a outra versão está em {disk_name(CONFLICTS_PREFIX + name)}"
        for name in _conflicts(folder)
    ]
    before_caps = _backup_captions(folder)
    if before_caps is not None:
        after_caps = _normalized_captions(folder)
        for name in sorted(set(before_caps) | set(after_caps)):
            if before_caps.get(name, db.PicInfo()) != after_caps.get(name, db.PicInfo()):
                result.changed_captions.append(name)
    before_scripts = _backup_scripts(folder)
    if before_scripts is not None:
        scripts = LauFile(folder).read_scripts()
        result.changed_scripts = [
            n for n in sorted({*before_scripts, *scripts}) if before_scripts.get(n) != scripts.get(n)
        ]
    return result


def restore_backup(folder: Path) -> list[str]:
    """Put the texts, captions and scripts back as they were when the last AI session started; returns the names of
    what changed. Scripts created since then would go on running: they are moved to ``CONFLICTS_PREFIX``.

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
    old_scripts = _backup_scripts(folder)
    if old_scripts is not None:
        scripts = store.read_scripts()
        script_changes: dict[str, str | bytes | None] = {n: data for n, data in old_scripts.items() if scripts.get(n) != data}
        for name in scripts.keys() - old_scripts.keys():
            script_changes[name] = None
            restored.append(name)
            script_changes[CONFLICTS_PREFIX + name] = scripts[name]
        restored += [n for n in script_changes if n in old_scripts]
        if script_changes:
            store.update(script_changes)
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
@dataclass
class AgentCommand:
    """What the terminal runs: the command line and the environment variables to add."""
    argv: list[str]
    env: dict[str, str] = field(default_factory=dict)


def mcp_config_file(project: Path) -> Path:
    """``{"mcpServers": {"laudo": {"type": "http", "url": ...}}}``, for Claude Code and ``{mcp_config}``."""
    return ai_dir(project) / "mcp.json"


def _antigravity_config(project: Path) -> Path:
    """The workspace MCP configuration of the Antigravity CLI: it has no option for it on the command line."""
    return project_dir(project) / ".agents" / "mcp_config.json"


def _read_json_object(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _set_antigravity_server(project: Path, url: str | None) -> None:
    """Add (``url``) or remove (``None``) the laudo server in ``.agents/mcp_config.json`` of the folder,
    keeping the servers the user has there."""
    path = _antigravity_config(project)
    data = _read_json_object(path)
    servers = data.get("mcpServers")
    servers = dict(servers) if isinstance(servers, dict) else {}
    if url is None:
        if MCP_SERVER_NAME not in servers:
            return
        del servers[MCP_SERVER_NAME]
    else:
        servers[MCP_SERVER_NAME] = {"serverUrl": url}
    if servers:
        data["mcpServers"] = servers
    else:
        data.pop("mcpServers", None)
    if data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()  # only when empty
    except OSError:
        pass


def _opencode_config(url: str) -> str:
    """``OPENCODE_CONFIG_CONTENT``: the laudo server added to what is already in that variable."""
    try:
        data = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    mcp = data.get("mcp")
    data["mcp"] = {**(mcp if isinstance(mcp, dict) else {}), MCP_SERVER_NAME: {"type": "remote", "url": url, "enabled": True}}
    return json.dumps(data, ensure_ascii=False)


def _connect_mcp(folder: Path, command: list[str], url: str) -> dict[str, str]:
    """Configure the agent of ``command`` to use the MCP server of the window; returns the environment variables
    to add. Commands of other programs only get it through ``{mcp_config}``/``{mcp_url}``."""
    program = Path(command[0]).stem.lower()
    if program == "claude":
        if not any(arg.startswith("--mcp-config") for arg in command):
            command[1:1] = [f"--mcp-config={mcp_config_file(folder)}"]
        # its tools run without asking every time (only the ones of this server); the = form keeps the
        # variadic options from taking the arguments after them
        command[1:1] = [f"--allowedTools=mcp__{MCP_SERVER_NAME}"]
    elif program == "opencode":
        return {"OPENCODE_CONFIG_CONTENT": _opencode_config(url)}
    elif program == "agy":
        _set_antigravity_server(folder, url)
    return {}


def prepare_session(
    folder: Path, files: list[Path] | None = None, request: str = "", *, config: Config | None = None,
    mcp_url: str | None = None,
) -> AgentCommand:
    """Write the instructions and the backup; returns the agent's interactive command line.

    ``mcp_url`` is the MCP server of the window (GUI only, gui/mcp_server.py): the agent is started
    configured to use it and the instructions describe its tools."""
    folder = LauFile(folder.resolve()).path
    config = config or load_config()
    sync_session(folder)  # leftovers of a session interrupted with laudo closed
    targets = target_files(folder, files)
    extra: dict[str, str] = {}
    if mcp_url:
        config_file = mcp_config_file(folder)
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(json.dumps(
            {"mcpServers": {MCP_SERVER_NAME: {"type": "http", "url": mcp_url}}}, indent=2) + "\n", encoding="utf-8")
        extra = {MCP_CONFIG_PLACEHOLDER: str(config_file), MCP_URL_PLACEHOLDER: mcp_url}
    command = build_command(command_template(config), first_prompt(folder), system_note(folder), extra)
    env = _connect_mcp(folder, command, mcp_url) if mcp_url else {}
    path = instructions_file(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_instructions(folder, targets, request, editor_tools=bool(mcp_url)), encoding="utf-8")
    _write_backup(folder, targets)
    _start_work_copy(folder)
    return AgentCommand(command, env)


def end_session(folder: Path) -> None:
    """Take the last changes of the agent and remove its working files. The backup stays in the
    ``.lau`` file, for ``check_session`` and ``restore_backup``."""
    sync_session(folder)
    shutil.rmtree(ai_dir(folder), ignore_errors=True)
    _set_antigravity_server(folder, None)
    LauFile(folder).prune_workspace()
