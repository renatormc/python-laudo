# laudo

Convert markdown files to **docx** or **pdf** using `docxtpl` templates and LibreOffice headless.

## Architecture

```
src/laudo/
├── __init__.py          # Public API: convert(), compile_document(), Project, captions, errors, __version__
├── project.py           # Project: library facade over a project folder (variables, texts, photos, generate/compile)
├── captions.py          # Public caption API: list_photos/get_photo/set_caption(s)/export… (Photo, CaptionUpdate)
├── __main__.py          # CLI entry point (click)
├── core.py              # Core conversion logic
├── render_env.py        # Builds the Jinja env (filters/globals) shared by render and subdoc
├── project_files.py     # context.txt read/write (keeps comments), .md naming rules, shared models (init / save as model)
├── config.py            # User config (~/.config/laudo/config.json): templates_folder, output_name, ai_tool…
├── ai.py                # "Agente de IA" / `laudo ai`: interactive AI agent sessions on the .md texts, markup check, undo
│                        #   (gui/agent_api.py: local HTTP API the agent calls to drive the editor)
├── errors.py            # LaudoError & friends: user-facing errors (CLI prints them without traceback)
├── docx_reference_replacer.py  # ${Label|ref} numbering (fast per-paragraph replace)
├── db.py                # SQLite caption storage (bulk get_captions/set_captions)
├── assets.py            # Asset (image) handling
├── exif.py              # EXIF caption read/write (legacy)
├── images.py            # Image listing, thumbnails, reduced
├── filters/             # Custom Jinja2 filters (markdown, etc.)
├── globals/             # Jinja2 globals (subdoc)
├── gui/                 # PySide6 main window (project file editor), caption editor
└── pdf.py               # PDF export via LibreOffice
```

## Public API

Library usage is documented (pt-BR) in `docs/library.md`; keep it in sync when changing anything below.

```python
def convert(folder, output, *, debug=False, template=None, pos_edit=False, config=None) -> Path   # .docx only
def compile_document(source, output) -> Path                                                      # .docx only
class Project(folder)        # project.py: variables()/update_variables()/texts()/read_text()/write_text(),
                             # photos()/photo()/set_caption(s)()/missing_captions()/export_captions(),
                             # context()/generate(output=None, pos_edit=…)/compile()  (.docx only)
laudo.captions               # captions.py: functions taking the folder first; return Photo(name, group, path, caption, label)
```

- The library API produces `.docx` only (a `.pdf` output raises `LaudoError`): PDF conversion is left to the caller. PDF export (`pdf.py`) is a CLI/GUI feature, reached through `core.gen_laudo`/`core.compile_laudo`, which the CLI and GUI call directly.
- `import laudo` must not import PySide6 (`tests/test_library.py` checks it); keep GUI imports inside `laudo.gui`.
- Public functions accept `str | Path` and never depend on the cwd.
- `config: Config | None` (`convert`, `Project`, `core.gen_laudo`/`render_doc`, `RenderEnv.config`, `template.get_template`) replaces `load_config()` so servers don't depend on `~/.config/laudo/config.json`; `None` keeps reading the user file. New code that reads config during generation must take it from there.
- `captions.set_captions` validates every name before writing (all or nothing), collapses captions to one line and stores the default label as empty (`db.normalize_label`). The GUI's agent API (`_api_captions`/`_api_caption`) reuses it.

## Input Folder Structure

The `folder` parameter must contain:

```
my_project/
├── template.docx          # (optional) docxtpl template with Jinja2 placeholders
├── .laudo/                # (created automatically)
│   ├── .template          # (optional) file containing template name (without extension)
│   ├── pics.sqlite        # Image captions database
│   └── thumbs/            # Generated thumbnails and reduced images
├── fotos/                 # Images with captions (stored in SQLite)
│   ├── image1.png
│   └── image2.jpg
├── context.txt            # (optional) Variables one per line: varname = value
├── intro.md               # One or more .md files
└── chapter-1.md
```

## Template Resolution

Templates are resolved in the following order:

1. **Working folder**: Looks for `template.docx` in the project folder.
2. **`.template` file**: If not found, reads the `.template` file in the `.laudo/` folder. The file should contain the template name (without extension).
3. **Templates folder**: If `.template` exists, looks for `<templates_folder>/<template name>/<name>.docx`, where `templates_folder` comes from the user config (see [User configuration](#user-configuration)).

Example `.template` file:
```
my-report-template
```

This would look for `<templates_folder>/my-report-template/template.docx`.

4. **Built-in templates**: As a last resort, looks for `<name>.docx` in the package's own `src/laudo/templates/` folder (e.g. `image_group.docx`). This applies to every lookup via `get_template()`, including `subdoc(...)`.

## User configuration

`config.py` stores app settings in `~/.config/laudo/config.json` (no environment variables). Fields of the `Config` dataclass:

- `templates_folder` — shared templates folder (one subfolder per template).
- `output_name` — generated file name without extension, default `laudo`; `{pasta}` is replaced by the working folder name. Use `default_output()` / `default_compile_paths()` instead of hardcoding `laudo.docx`.
- `open_after_gen` (bool, default false) — open the generated file with the OS default app (`opener.open_file` in the CLI, `QDesktopServices` in the GUI) after `gen`/`compile`; the CLI's `--no-open` overrides it. Bool values are coerced by `parse_value()` (true/false, sim/não, 1/0).
- `editor_font` (default `""`) / `editor_font_size` (int, default `0`) — font family and point size (`6`–`72`, `0` = system default) for the `.md` text editor (`gui/project_editor.py`); empty/0 uses the system fixed-width font (`default_editor_font()`). Applied on window startup and immediately when saved in `SettingsDialog`.

- `ai_tool` (default `claude`) — preset of `ai.AI_PRESETS` (`claude`, `opencode`, `antigravity` → `agy`) used by AI editing.
- `ai_command` — full interactive command line with `{prompt}` (first message, appended when absent) and `{system}` (short system note); overrides `ai_tool` when not empty.

The legacy `LAUDOS_TEMPLATES_FOLDER` env var is only read while the config file does not exist. Edited via the GUI (**Configurações → Preferências…**, `gui/settings_dialog.py`) or `laudo config [key] [value]`. Tests isolate it by pointing `HOME`/`USERPROFILE` to a temp dir (autouse fixture in `tests/conftest.py`).

## Context Building

All data below is merged and passed to `docxtpl.DocxTemplate.render()`:

### From `context.txt`
- Format: `varname = value` (one per line)
- Lines starting with `#`, empty lines, and lines without `=` are skipped.
- Parsed first so its variables are available for substitution in markdown files.

### From markdown files
- Every `.md` file is read and its content is processed through Jinja2 with the variables from `context.txt`.
- This means you can use `{{ varname }}` inside `.md` files to reference values from `context.txt`.
- After substitution, the result is added to the context.
- The variable name is the filename without extension, with whitespace replaced by underscores.
- Example: `intro.md` → context key `intro`, `chapter 1.md` → context key `chapter_1`.

### From fotos folder
- All image files inside `fotos/` are listed recursively (including subdirectories).
- Images are wrapped in a `PicsContext` object injected as the `pics` context variable:
  - `.pics` — `list[dict]` of all images
  - `.pics_map` — `dict[str, dict]` keyed by `refname`
  - `.all()` — all images (use the `filter_dashes(list, "refname")` global to drop those starting with `_`)
  - `.require(refname)` / `.require_group(name)` — like `get`/`group` but raise `ImageNotFoundError` with a helpful message
  - `.group(name)` — images in a given subfolder group
  - `.get(refname)` — single image dict by refname
  - `__bool__` — `True` when any images exist
- Each image dict: `{"refname": str, "path": Path, "caption": str, "thumb": Path, "reduced": Path, "label": str, "group": str}`.
- `group` is `""` for images directly in `fotos/`, or the relative subfolder path (e.g. `"events"`, `"events/party"`) for images in subdirectories.
- Result is sorted first by `group`, then by `refname`.
- `caption` is read from the SQLite database `pics.sqlite` in the `.laudo/` folder via `db.py`.
- `thumb` and `reduced` are generated on demand via `images.py` and stored in `.laudo/thumbs/`.

### `subdoc` global function

- A Jinja2 global named `subdoc` is registered in the docxtpl environment.
- Pass the relative path to a `.docx` file alongside the main template.
- Optional keyword arguments are passed as context to the sub-template before embedding.
- The returned subdocument can be inserted using docxtpl's subdocument syntax (e.g., `{{p subdoc("cover.docx") }}` or `{{p subdoc("cover.docx", title=title) }}`).

### `table` global function

- `globals/table_func.py` registers `table(name)` (alias `tabela`) in the docxtpl environment: `{{p table("Valores") }}`.
- Looks for `tabelas.docx` in the working folder (then `context/`), finds the top-level table whose Word title (`w:tblPr/w:tblCaption`, Table Properties > Alt Text > Title) matches `name` (case/whitespace-insensitive), and inserts a subdoc containing only that table, so docxtpl/docxcompose carries its styles, numbering and images.
- Missing file, unknown title (lists available titles) or duplicated titles raise `TableNotFoundError`.
- By default an empty paragraph is added before and after the table (the markdown filter drops blank lines and zeroes paragraph spacing, so the table would stick to the text); `table(name, space=False)` disables it.
- In `.md` files, `table(name)` (or `tabela(name)`) alone on a line expands to `{{p table('name') }}` (`core._replace_pos_vars`, like `image(...)` / `image_group(...)`).

### `markdown` Jinja2 filter
- A custom filter named `markdown` is registered in the docxtpl environment.
- For now it simply returns the raw markdown text unchanged.
- Future: it will parse markdown and return proper docx elements (paragraphs, headings, lists, images, etc.).

Example template usage:

```jinja2
{{p intro|markdown }}
```

## CLI (`__main__.py`)

Uses **click**:

```bash
laudo [command] [options]
```

- `gui [path] [--dir <folder>]` — open the main PySide6 window (**default when no command is given**) on a folder (a file path opens its folder and selects it). It edits the files of `context_folder(folder)` (`gui/project_editor.py`): side list with "Variáveis" (`context.txt` as a form, written by `project_files.write_context_txt`, which keeps comments/order) and each `.md` (`gui/markdown_editor.py` `MarkdownEdit` + `gui/markdown_highlighter.py`; its right-click menu inserts `image(...)`, `image_group(..., cols)`, `table(...)` (titles via `table_func.table_titles`), `${refname}`, `{{ var }}` and formatting; data comes from `InsertSources` callables evaluated when the menu opens; line macros go on their own line); new/rename/delete (to trash) of `.md` files; a `QFileSystemWatcher` keeps the list in sync with the disk and reloads unmodified files. Toolbar: save all, gen (PDF and Pós-edição checkboxes, saves first), compile, captions, context, "Editar template" (opens `get_template("template", folder)` with the OS default app) and "Editar tabelas" (opens `table_func.find_tables_file(folder)`; if missing, asks and creates `context_folder(folder)/tabelas.docx` with `table_func.create_tables_file(dest, template)`: a copy of the template with an empty body (no headers/footers), so styles, numbering and page setup are kept, plus an example table titled "Exemplo"). Arquivo menu: new text, open folder, save, "Novo a partir de modelo" (`copy_model_to_project`, same as `laudo init`) and "Salvar como modelo" (`save_project_as_model`: copies `.md` + `context.txt` to `<templates_folder>/<name>/`). Qt's own texts are translated with the system `qtbase` translator (`install_qt_translations`). `set_app_icon` also sets an explicit Windows AppUserModelID (`WINDOWS_APP_ID`), otherwise the taskbar shows the pythonw.exe icon. Tasks run in a background thread with a spinner, and errors are shown in a dialog.
- `gen [--dir <folder>] [--debug]` — generate docx/pdf from markdown files (default: current directory).
- `compile [source] [--dir <folder>] [--pdf] [--output <file>]` — number the `${...}` references of a document generated with `gen --pos-edit` (default: `laudo.docx` → `laudo-final.docx`/`.pdf`); the source is left untouched. Logic in `core.compile_laudo()`.
- `captions [--dir <folder>]` — open the caption editor (PySide6).
- `template <name> [--dir <folder>]` — set the template name for a folder (creates `.laudo/.template` file).
- `ai [request] [-f <file.md>]... [--tool <preset>] [--check] [--undo] [--dir <folder>]` — interactive AI agent session for editing the `.md` texts, run in the current terminal (`ai.run_session_here`), then `check_session`. `ai.prepare_session` writes `.laudo/ai/instrucoes.md` (`ROLE` + files in scope + `RULES`: keep `[[sections]]`, `image`/`image_group`/`table` lines, `${...}`, `{{ }}`/`{% %}` unchanged, touch only the listed files + available pictures + optional first request) and backs the texts up to `.laudo/ai/backup/` (with the scope); the tool starts in its own interactive UI with the short ASCII `FIRST_PROMPT` (read that file) and, for claude, `SYSTEM_NOTE` via `--append-system-prompt` — short single-line arguments, safe through terminals and Windows. `check_session` compares the protected elements of each text with the backup (multiset) and flags out-of-scope file changes; `restore_backup` undoes the session. In the GUI: Laudo → "Agente de IA" (Ctrl+Shift+I) shows the `gui/ai_panel.py` dock (agent combo, remembered in `ai_tool`; Iniciar/Encerrar) and starts the agent on all texts, no request, inside the embedded terminal `gui/terminal_widget.py` (PTY: pywinpty/ConPTY on Windows, ptyprocess elsewhere; VT emulation: pyte `HistoryScreen`, with `_EscapeFilter` dropping/rewriting the CSI sequences pyte misreads — `CSI >…`, kitty keyboard `CSI …u`, `:` sub-parameters). Keys go to the program (ShortcutOverride accepted), Ctrl+V/Ctrl+Shift+C paste/copy, bracketed paste, SGR wheel when the program enables the mouse. When the agent exits, the window runs the check; "Desfazer edição da IA" restores the backup. Editor API for the agent: `gui/agent_api.py` (`AgentApi`, a `ThreadingHTTPServer` on 127.0.0.1, free port, URLs `/<token>/<action>`; params from query + JSON/form body; each request is queued to the Qt thread and the HTTP thread waits for `reply`). `MainWindow._setup_agent_api` registers `status`, `open` (file, line, find → `ProjectEditor.open_text`, or `captions=1` → `CaptionEditor`), `captions` (GET: list photos/captions; POST: alias for `caption`), `caption` (POST: edit one or batch captions/labels in `db.py` and refresh open `CaptionEditor`), `message`, `save`, `gen`, `compile`, `context`, `check`; tasks reuse `_run_task` with `on_finish` and `quiet=True` (no error dialog). `ai.prepare_session(api_url=...)` appends `ai.EDITOR_API` ("Ações no editor": table + `curl -s <url>/...` examples) to the instructions and, for claude, adds `--allowedTools "Bash(curl -s <url>/*)"`. When adding an endpoint, update `EDITOR_API`, the user guide and `tests/test_agent_api.py`.
- `reduce-images <source> <dest> [--max N]` — reduce image sizes: folder → folder (recursive) or `.docx`/`.odt` → same format (embedded images). If `--max` is omitted, prompts for it with an `inquirer` list (default 450px; non-interactive stdin uses 450). `dest` may equal `source`.
- `config [key] [value]` — list, show or change the user configuration.
- `install-desktop [--remove]` — also in the GUI under Ferramentas → "Integrar ao sistema…" / "Remover integração com o sistema…". Desktop integration (`desktop.py`), running `<python> -m laudo gui ...` without a terminal (`pythonw.exe` on Windows): (1) "Abrir no laudo" folder context menu → `gui --dir <folder>`: on Linux all of them are installed — KDE Plasma service menu (`~/.local/share/kio/servicemenus/laudo.desktop`, `kservices5/ServiceMenus` on Plasma 5), Nemo actions (`~/.local/share/nemo/actions/laudo{,-here}.nemo_action`, `%F`/`%P` with `Quote=double`), Nautilus: nautilus-python extension (`~/.local/share/nautilus-python/extensions/laudo_menu.py`, API 3.0/4.0) when `libnautilus-python.so` is found, else a script (`~/.local/share/nautilus/scripts/Abrir no laudo`); on Windows Windows registry `HKCU\Software\Classes\Directory[\Background]\shell\laudo`; (2) application menu entry: `~/.local/share/applications/laudo.desktop` (the GUI sets `desktopFileName` to `laudo`) or Start Menu `Laudo.lnk` (created via PowerShell `WScript.Shell`).
- `install` — install the `laudo` wrapper script to `~/.local/bin/`.

## GUI (`gui/`)

`main_window.py` is the project file editor described in the CLI section. `caption_editor.py` is a PySide6 caption editor that displays all images from `fotos/` as thumbnails with a text field for each caption. Captions are saved to the SQLite database `pics.sqlite` in the `.laudo/` folder via `db.py`.

## Conventions

- Type hints everywhere, no `Any` unless strictly necessary.
- Use `pathlib.Path` for all file paths.
- Use `docxtpl.DocxTemplate` for template rendering.
- PDF conversion goes through `pdf.convert_to_pdf`: LibreOffice headless with a per-thread user profile (`-env:UserInstallation`, so concurrent conversions work), converting into a temp dir and moving the result; failures/timeouts raise `LaudoError`, a missing LibreOffice `LibreOfficeNotFoundError`.
- Business logic in `core.py`, I/O and assets in `assets.py`, pdf conversion in `pdf.py`.
- Main function `convert()` lives in `__init__.py` as the public entry point.

## User documentation

- User-facing documentation must be written in **Brazilian Portuguese (pt-BR)**: `README.md`, `docs/user-guide.md`, `docs/install-pipx.md` and any new file in `docs/`. Code, comments and this file stay in English.
- `README.md` is also the PyPI page: keep it short (installation with `pipx install "laudo[gui]"`, quick start) and link to `docs/` with absolute URLs (`https://github.com/renatormc/python-laudo/blob/main/docs/...`); relative links break on PyPI.
- When changing behavior (filters, globals, CLI options, markdown syntax), update `docs/user-guide.md` in the same change.

## Dependencies

- Core dependencies must stay GUI-free (library use on servers). GUI-only packages (`PySide6`, `pyte`, `ptyprocess`, `pywinpty`) live in the `gui` extra (`pip install "laudo[gui]"`); the `dev` group pulls `laudo[gui]`. `__main__._gui()` turns a missing GUI package into a `LaudoError` with install help (`GUI_MISSING`), and `install-desktop` refuses without PySide6.
- `docxtpl` — Jinja2-based docx template engine
- `python-magic` (optional) — MIME type detection for assets
- LibreOffice installed system-wide for PDF conversion

## Commands

- `uv run laudo gen` — run the CLI
- `uv run laudo captions` — open the caption editor
- `uv add <pkg>` — add a dependency
- `uv sync` — sync environment
- `uv run pytest` — run all tests
- `uv run pytest -v` — run tests verbosely

## Publishing to PyPI

1. Create an API token at https://pypi.org/manage/account/token/
2. Set it permanently on Windows (run once in PowerShell):

```powershell
[System.Environment]::SetEnvironmentVariable("UV_PUBLISH_TOKEN", "pypi-...", "User")
```

Replace `pypi-...` with your actual token. Restart PowerShell afterwards.
To publish, run:

```powershell
.\dev.ps1 publish
```
