# laudo

Convert markdown files to **docx** or **pdf** using `docxtpl` templates and LibreOffice headless.

## Architecture

```
src/laudo/
├── __init__.py          # Public API: convert(), compile_document(), Project, captions, errors, __version__
├── project.py           # Project: library facade over a .lau file (variables, texts, photos, generate/compile)
├── captions.py          # Public caption API: list_photos/get_photo/set_caption(s)/export… (Photo, CaptionUpdate)
├── __main__.py          # CLI entry point (click)
├── core.py              # Core conversion logic
├── render_env.py        # Builds the Jinja env (filters/globals) shared by render and subdoc
├── lau_file.py          # LauFile: reads/writes the .lau file (everything, including the photos by default), project paths, packs older loose projects
├── project_files.py     # read/write_variables, .md naming rules, shared models (init / save as model)
├── config.py            # User config (~/.config/laudo/config.json): templates_folder, output_name, ai_tool…
├── recent.py            # "Abrir recentes" list of the GUI (~/.config/laudo/recentes.json)
├── ai.py                # "Agente de IA" / `laudo ai`: interactive AI agent sessions on the .md texts, markup check, undo
│                        #   (gui/agent_api.py: local HTTP API the agent calls to drive the editor)
├── tempfiles.py         # temp_dir(): per-process temporary folder (thumbnails, extracted documents)
├── variables.py         # Typed variables (variaveis.json), form text conversion, older context.txt
├── errors.py            # LaudoError & friends: user-facing errors (CLI prints them without traceback)
├── docx_reference_replacer.py  # ${Label|ref} numbering (fast per-paragraph replace)
├── db.py                # Caption storage in the .lau file (laudo/legendas.json)
├── assets.py            # Asset (image) handling
├── exif.py              # EXIF caption read/write (legacy)
├── photos.py            # Rename/move photos and groups, updating captions and references
├── images.py            # Image listing, thumbnails, reduced
├── filters/             # Custom Jinja2 filters (markdown, etc.)
├── globals/             # Jinja2 globals (subdoc)
├── gui/                 # PySide6 main window (project file editor), image editor, theme (theme.py)
└── pdf.py               # PDF export via LibreOffice
```

## Public API

Library usage is documented (pt-BR) in `docs/library.md`; keep it in sync when changing anything below.

```python
def convert(project, output, *, debug=False, template=None, pos_edit=False, config=None) -> Path   # .docx only
def compile_document(source, output) -> Path                                                      # .docx only
class Project(project)       # project.py: variables()/update_variables()/texts()/read_text()/write_text()/set_template()/set_tables() (all in the .lau file),
                             # photos()/photo()/set_caption(s)()/missing_captions()/export_captions()/photos_inside/import_photos()/export_photos()/add_photos(),
                             # context()/generate(output=None, pos_edit=…)/compile()  (.docx only)
laudo.captions               # captions.py: functions taking the project first; return Photo(name, group, path, caption, label)
```

- The library API produces `.docx` only (a `.pdf` output raises `LaudoError`): PDF conversion is left to the caller. PDF export (`pdf.py`) is a CLI/GUI feature, reached through `core.gen_laudo`/`core.compile_laudo`, which the CLI and GUI call directly.
- `import laudo` must not import PySide6 (`tests/test_library.py` checks it); keep GUI imports inside `laudo.gui`.
- Public functions accept `str | Path` and never depend on the cwd.
- `config: Config | None` (`convert`, `Project`, `core.gen_laudo`/`render_doc`, `RenderEnv.config`, `template.get_template`) replaces `load_config()` so servers don't depend on `~/.config/laudo/config.json`; `None` keeps reading the user file. New code that reads config during generation must take it from there.
- `captions.set_captions` validates every name before writing (all or nothing), collapses captions to one line and stores the default label as empty (`db.normalize_label`). The GUI's agent API (`_api_captions`/`_api_caption`) reuses it.

## Input Folder Structure

The unit of work is a `.lau` file: a plain zip with everything of a laudo. The photos are inside it (default) or, if the user chooses, in `fotos/` next to it.

```
my_case/
├── case.lau               # zip; a folder may hold several .lau files (sharing fotos/)
│   ├── template.docx      #   (optional) docxtpl template with Jinja2 placeholders
│   ├── tabelas.docx       #   (optional) ready-made tables
│   ├── variaveis.json     #   (optional) Typed variables (variables.py)
│   ├── intro.md           #   One or more .md files
│   ├── data.json          #   (optional) one context variable per .json
│   ├── laudo/legendas.json  # Photo captions and labels
│   └── laudo/modelo.txt   #   (optional) name of the selected shared model
└── fotos/                 # (optional) Images, when they are kept outside the .lau
```

Functions take a *project* (parameters are still often called `folder`): the `.lau` path, or a folder with a single one. `lau_file.lau_path(project)` resolves it (several files raise `ProjectFileError`; none gives `<folder name>.lau`), `project_dir(project)` gives the folder (`fotos/`, output, cwd). Never build `project / "fotos"`: use `images.fotos_dir(project)`.

Photos inside the `.lau`: entries under `fotos/` plus the marker `laudo/fotos-internas.txt` (written with the first photo or by `import_photos`). Without the marker they also count as inside when there is no `fotos/` folder next to the file, so new files are inside by default and older ones keep their folder. The GUI offers to import an existing `fotos/` when it creates or converts a file (`MainWindow._offer_photos`); the CLI and the library never move photos on their own. `LauFile.photos_dir()` then returns a working copy in the temp dir, refreshed whenever the archive changes (stat, then CRC/size per entry); changes to it must be written with `save_photos()`. All of this is in `photos.py` (`_apply`, `_save`, `add_photos`, `remove_photos`, `import_photos`, `export_photos`; both move: the source is deleted after the copy is verified, except a `fotos/` shared with other `.lau` files): never write to `fotos_dir()` elsewhere. Photo entries are streamed and never appear in `_read_zip()`; `_write_zip` keeps them by default. `photos._projects()` gives the `.lau` files affected by a change (only itself when the photos are inside).

Nothing persistent lives outside the `.lau`: `.laudo/<name>-<hash>/` (`LauFile.state_dir()`) only exists while a document is open in Word or an AI session runs, and is removed when empty (`prune_workspace`). Internal entries are under `laudo/` (`read_internal`, `read_state(prefix)`). `absorb_old_state()` (GUI open, `laudo pack`) brings in what earlier versions kept in `.laudo/`.

All access to the entries goes through `lau_file.LauFile(project)`, by entry name (`str`), never by `Path`. `update({name: content | None})` applies all changes in one atomic rewrite (temp file + `os.replace`) and keeps unknown entries. Files zipped by hand inside `context/` or a single wrapper folder are read as root entries (`entry_names`) and written back at the root. An unreadable file raises `ProjectFileError` and is never overwritten. `read_all()`/`names()` return texts, `variaveis.json` and `.json`; captions and model name go through `read_internal()` (`db.py`, `project_files.read_template_name`).

Older projects (no `.lau`; loose files in the folder or in `context/`, captions in `.laudo/pics.sqlite`, model in `.laudo/.template`, or a `context.zip`) are still read; the first write (or `laudo pack`, or opening the folder in the GUI, which asks) creates the `.lau` with everything and deletes the originals after checking the archive (`_update(changes, originals)`; content that is not an entry as is goes to `laudo/antigo/` in it). With several `.lau` files in the folder nothing loose is taken over or moved. `LauFile.create()` makes an empty file that inherits nothing.

`template.docx` and `tabelas.docx` (`DOCUMENTS`): `document_path(name)` gives a file to read (the copy open in Word, else a temporary one, else the loose file). `editable_document(name)` gives a synced copy in `documents_dir`, for opening in Word (packing a loose one first); `import_document(name, source)` copies an outside `.docx` in (GUI "Importar template…", `Project.set_template`/`set_tables`), refused while the current one is open in Word. `close_documents()` removes the copies no longer open. `sync_documents()` takes edited copies back into the `.lau` (state in `.sincronizado.json`; half-saved files are skipped; conflicts go to `laudo/conflitos/` in the `.lau`) and runs on every `document_path` and GUI disk change. Documents open in Word/LibreOffice (lock file) are never packed. Shared models use `LauFile(dir, shared_model=True)`: their `template.docx` always stays loose. Other `.docx` (for `subdoc`) are loose files next to the `.lau`.

## Template Resolution

Templates are resolved in the following order:

1. **Working folder**: `template.docx` in the `.lau` file, else loose in the same folder.
2. **Shared model**: If not found, reads the selected model name (`laudo/modelo.txt` in the `.lau`; `.laudo/.template` in older projects).
3. **Templates folder**: If a model is selected, looks for `<templates_folder>/<template name>/<name>.docx`, where `templates_folder` comes from the user config (see [User configuration](#user-configuration)).

Example of model name:
```
my-report-template
```

This would look for `<templates_folder>/my-report-template/template.docx`.

4. **Built-in templates**: As a last resort, looks for `<name>.docx` in the package's own `src/laudo/templates/` folder (e.g. `image_group.docx`). This applies to every lookup via `get_template()`, including `subdoc(...)`.

## User configuration

`config.py` stores app settings in `~/.config/laudo/config.json` (no environment variables). Fields of the `Config` dataclass:

- `templates_folder` — shared templates folder (one subfolder per template).
- `output_name` — generated file name without extension, default `laudo`; `{pasta}` is replaced by the folder name and `{arquivo}` by the `.lau` name. Use `default_output()` / `default_compile_paths()` instead of hardcoding `laudo.docx`.
- `open_after_gen` (bool, default false) — open the generated file with the OS default app (`opener.open_file` in the CLI, `QDesktopServices` in the GUI) after `gen`/`compile`; the CLI's `--no-open` overrides it. Bool values are coerced by `parse_value()` (true/false, sim/não, 1/0).
- `editor_font` (default `""`) / `editor_font_size` (int, default `0`) — font family and point size (`6`–`72`, `0` = system default) for the `.md` text editor (`gui/project_editor.py`); empty/0 uses the system fixed-width font (`default_editor_font()`). Applied on window startup and immediately when saved in `SettingsDialog`.
- `theme` (default `sistema`) — `THEMES`: `sistema`, `claro` or `escuro`; applied on startup (`theme.apply_user_theme`) and immediately when saved in `SettingsDialog`.

- `ai_tool` (default `claude`) — preset of `ai.AI_PRESETS` (`claude`, `opencode`, `antigravity` → `agy`) used by AI editing.
- `ai_command` — full interactive command line with `{prompt}` (first message, appended when absent) and `{system}` (short system note); overrides `ai_tool` when not empty.

The legacy `LAUDOS_TEMPLATES_FOLDER` env var is only read while the config file does not exist. Edited via the GUI (**Configurações → Preferências…**, `gui/settings_dialog.py`) or `laudo config [key] [value]`. Tests isolate it by pointing `HOME`/`USERPROFILE` to a temp dir (autouse fixture in `tests/conftest.py`).

## Context Building

All data below is merged and passed to `docxtpl.DocxTemplate.render()`:

### From `variaveis.json`
- `variables.py`: `{name: {"tipo", "valor", "descricao"?}}` ↔ `dict[str, Variable]`; plain `{name: value}` is also read (type inferred). The template gets only the values (`template_values`; a list prints as `a, b`). Kinds: `KINDS`; form text ↔ value: `to_text`/`from_text`. Dates are `dd/mm/aaaa` strings; empty numbers and dates are `""`.
- `context.txt` (`name = value` lines) is the older format: `lau_file.upgrade_variables` converts it on every read and write (all as text; the comment right above a variable becomes its description), so the rest of the code only sees `variaveis.json`. The first write stores the original in `laudo/antigo/`.
- Parsed first so its variables are available for substitution in markdown files.

### From markdown files
- Every `.md` entry of the `.lau` file is read and its content is processed through Jinja2 with the variables.
- This means you can use `{{ varname }}` inside `.md` files to reference variables.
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
- `caption` is read from the `.lau` file via `db.py`.
- `thumb` and `reduced` are generated on demand via `images.py`, in the temporary folder of the process (`tempfiles.temp_dir()`).

### `subdoc` global function

- A Jinja2 global named `subdoc` is registered in the docxtpl environment.
- Pass the relative path to a `.docx` file alongside the main template.
- Optional keyword arguments are passed as context to the sub-template before embedding.
- The returned subdocument can be inserted using docxtpl's subdocument syntax (e.g., `{{p subdoc("cover.docx") }}` or `{{p subdoc("cover.docx", title=title) }}`).

### `table` global function

- `globals/table_func.py` registers `table(name)` (alias `tabela`) in the docxtpl environment: `{{p table("Valores") }}`.
- Looks for `tabelas.docx` in the `.lau` file (then loose in the working folder and in `context/`), finds the top-level table whose Word title (`w:tblPr/w:tblCaption`, Table Properties > Alt Text > Title) matches `name` (case/whitespace-insensitive), and inserts a subdoc containing only that table, so docxtpl/docxcompose carries its styles, numbering and images.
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

- `gui [path] [--dir <folder>]` — open the main PySide6 window (**default when no command is given**) on a `.lau` file, or the one of a folder (asks which when there are several; offers to convert an older project or create a file when there is none; with no argument and nothing in the current folder it starts with no laudo open). It edits the `.lau` file (`gui/project_editor.py`): side list with "Variáveis" (`gui/variables_form.py`: opens in fill mode, only the values; the "Editar" mode adds name, type, description, add and remove) and each `.md` (`gui/markdown_editor.py` `MarkdownEdit` + `gui/markdown_highlighter.py`; its right-click menu inserts `image(...)`, `image_group(..., cols)`, `table(...)` (titles via `table_func.table_titles`), `${refname}`, `{{ var }}` and formatting; data comes from `InsertSources` callables evaluated when the menu opens; line macros go on their own line); new/rename/delete (copy to trash) of texts; a `QFileSystemWatcher` keeps the list in sync with the `.lau` (and with the AI working copy, via `ai.sync_session`) and reloads unmodified texts. Toolbar: save all, gen (PDF and Pós-edição checkboxes, saves first), compile, captions, context, "Editar template" (opens `get_template("template", folder)` with the OS default app; when there is none, `_add_missing_template` offers to import one or create a `blank_template()`) and "Editar tabelas" (opens `LauFile.editable_document`; if missing, asks and creates it inside the `.lau` with `table_func.create_tables_file(dest, template)`: a copy of the template with an empty body (no headers/footers), so styles, numbering and page setup are kept, plus an example table titled "Exemplo"). The `.md` extension of the texts is hidden from the user (`lau_file.display_name` in every label and message); internally, and in the agent API, names keep it. If the `.lau` is moved while open, saving raises an error instead of creating an incomplete file. Arquivo menu: new laudo, open laudo, "Abrir recentes" (`recent.py`, updated by `_load`), open the laudo folder in the file manager, convert older folder, new text, save, "Novo a partir de modelo" (`copy_model_to_project`, same as `laudo init`) and "Salvar como modelo" (`save_project_as_model`: copies the texts + variables to `<templates_folder>/<name>/<name>.lau`, or as loose files when the model still has loose ones). Qt's own texts are translated with the system `qtbase` translator (`install_qt_translations`). `set_app_icon` also sets an explicit Windows AppUserModelID (`WINDOWS_APP_ID`), otherwise the taskbar shows the pythonw.exe icon. Tasks run in a background thread with a spinner, and errors are shown in a dialog.
- `--dir` (every command) and the positional of `gen`/`captions` accept a `.lau` file or a folder with one (default: current folder); `_enter_dir` returns the `.lau` path and enters its folder.
- `gen [project] [--dir <project>] [--debug]` — generate docx/pdf.
- `compile [source] [--dir <folder>] [--pdf] [--output <file>]` — number the `${...}` references of a document generated with `gen --pos-edit` (default: `laudo.docx` → `laudo-final.docx`/`.pdf`); the source is left untouched. Logic in `core.compile_laudo()`.
- `photos [import|export] [--dir <project>]` — show where the photos are, or move them into / out of the `.lau`.
- `pack [--dir <folder>]` — bring loose `.md`, `context.txt`, `.json`, `template.docx` and `tabelas.docx` files into the `.lau` (replacing same-named entries), creating it for an older project.
- `captions [--dir <folder>]` — open the image editor (PySide6).
- `template <name> [--dir <folder>]` — select the shared model.
- `ai [request] [-f <file.md>]... [--tool <preset>] [--check] [--undo] [--dir <folder>]` — interactive AI agent session for editing the `.md` texts, run in the current terminal (`ai.run_session_here`), then `check_session`. `ai.prepare_session` writes `instructions_file()`, under `ai_dir()` = `LauFile.state_dir()/ai` (an ASCII path, since it goes in command lines) (`ROLE` + files in scope + `RULES`: keep `[[sections]]`, `image`/`image_group`/`table` lines, `${...}`, `{{ }}`/`{% %}` unchanged, touch only the listed files + available pictures + optional first request), extracts the texts to the working copy the agent edits (`work_dir()`) and stores them, the captions and the scope under `laudo/ia/` in the `.lau`. `sync_session` carries changes both ways between the working copy and the `.lau`, comparing with the hashes of the last sync (`sincronizado.json`); when both sides changed, the agent's version wins and the other goes to `laudo/conflitos/` in the `.lau`. It runs on every disk change in the GUI, every second in `run_session_here`, and before check/undo; the tool starts in its own interactive UI with the short ASCII `first_prompt()` (read that file) and, for claude, `system_note()` via `--append-system-prompt` — short single-line arguments, safe through terminals and Windows. `check_session` compares the protected elements of each text with the backup (multiset) and flags out-of-scope file changes; `restore_backup` undoes the session; `end_session` (agent exited) syncs and deletes `ai_dir()`. In the GUI: Laudo → "Agente de IA" (Ctrl+Shift+I) shows the `gui/ai_panel.py` dock (agent combo, remembered in `ai_tool`; Iniciar/Encerrar) and starts the agent on all texts, no request, inside the embedded terminal `gui/terminal_widget.py` (PTY: pywinpty/ConPTY on Windows, ptyprocess elsewhere; VT emulation: pyte `HistoryScreen`, with `_EscapeFilter` dropping/rewriting the CSI sequences pyte misreads — `CSI >…`, kitty keyboard `CSI …u`, `:` sub-parameters). Keys go to the program (ShortcutOverride accepted), Ctrl+V/Ctrl+Shift+C paste/copy, bracketed paste, SGR wheel when the program enables the mouse. When the agent exits, the window runs the check; "Desfazer edição da IA" restores the backup. Editor API for the agent: `gui/agent_api.py` (`AgentApi`, a `ThreadingHTTPServer` on 127.0.0.1, free port, URLs `/<token>/<action>`; params from query + JSON/form body; each request is queued to the Qt thread and the HTTP thread waits for `reply`). `MainWindow._setup_agent_api` registers `status`, `open` (file, line, find → `ProjectEditor.open_text`, or `captions=1` → `ImageEditor`), `captions` (GET: list photos/captions; POST: alias for `caption`), `caption` (POST: edit one or batch captions/labels in `db.py` and refresh open `ImageEditor`), `message`, `save`, `gen`, `compile`, `context`, `check`; tasks reuse `_run_task` with `on_finish` and `quiet=True` (no error dialog). `ai.prepare_session(api_url=...)` appends `ai.EDITOR_API` ("Ações no editor": table + `curl -s <url>/...` examples) to the instructions and, for claude, adds `--allowedTools "Bash(curl -s <url>/*)"`. When adding an endpoint, update `EDITOR_API`, the user guide and `tests/test_agent_api.py`.
- `reduce-images <source> <dest> [--max N]` — CLI only (generation already uses reduced copies): reduce image sizes: folder → folder (recursive) or `.docx`/`.odt` → same format (embedded images). If `--max` is omitted, prompts for it with an `inquirer` list (default 450px; non-interactive stdin uses 450). `dest` may equal `source`.
- `config [key] [value]` — list, show or change the user configuration.
- `install-desktop [--remove]` — also in the GUI under Ferramentas → "Integrar ao sistema…" / "Remover integração com o sistema…". Desktop integration (`desktop.py`), running `<python> -m laudo gui ...` without a terminal (`pythonw.exe` on Windows): (0) `.lau` files open with a double click: MIME type `application/x-laudo` (`~/.local/share/mime/packages/laudo.xml` + `MimeType` of the app entry + `icons/hicolor/256x256/mimetypes/application-x-laudo.png`), on Windows `HKCU\Software\Classes\.lau` → class `laudo.lau`; (1) application menu entry: `~/.local/share/applications/laudo.desktop` (the GUI sets `desktopFileName` to `laudo`) or Start Menu `Laudo.lnk` (created via PowerShell `WScript.Shell`).
  No context menu entries: `_remove_old_menus()` and `_WIN_OLD_KEYS` delete, on install and remove, the "Abrir no laudo" ones of older versions.
- `install` — install the `laudo` wrapper script to `~/.local/bin/`.

## GUI (`gui/`)

`theme.py` holds the whole look: `apply_theme(app, mode)` (Fusion style, `LIGHT`/`DARK` palette by `Config.theme`, one style sheet), called before any window is created (`apply_user_theme`) and again when the theme changes, with windows open: it swaps the icons made by `theme.icon` in buttons, actions and `QListWidget` items; anything else that keeps colors (the markdown highlighter) listens to `theme.notifier.changed`. With `sistema` it follows system changes live. `create_app()` creates the `QApplication` with the `xdgdesktopportal` platform theme on Linux, for native file dialogs (the PySide6 wheels lack the KDE plugin); use the static `QFileDialog` functions, without `DontUseNativeDialog`. Never call `setStyleSheet` or hardcode colors in a widget: use `theme.set_role` (`title`, `muted`, `error`, `primary`, `pill`, `flat`…), `theme.set_state` (`invalid`, `selected`), `theme.colors()` and `theme.icon(name, color="text")` (`color`: a field name of `Colors`; stroke SVGs of `assets/icons`, with `currentColor`). Wrapped explanations use `theme.WrapLabel`, not `QLabel.setWordWrap` (which gets cut in short windows). Only the AI terminal keeps its own dark colors.

`main_window.py` is the project file editor described in the CLI section. It has no output panel: results and warnings go to dialogs (`_notify` for non-blocking ones, `_show_generated`, `TextDialog` for the context) and the status bar only gets short progress messages. `image_editor.py` (`ImageEditor`, toolbar "Imagens") shows the images of `fotos/` as cards with caption and label (saved to the `.lau` file via `db.py` by its button), and renames (pattern dialog), moves and groups the selected ones through `photos.py`, with undo; also adds photos, sends them to the trash (clears the undo) and switches them between `fotos/` and the `.lau` (bottom-left button). `before_change` lets the main window save dirty texts first, since a rename edits them. `photos.py` is GUI-free: files are renamed all or nothing through temporary names, and captions, `image(...)`, `${...}` and `image_group(...)` are updated in every `.lau` of the folder.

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
- `uv run laudo captions` — open the image editor
- `uv add <pkg>` — add a dependency
- `uv sync` — sync environment
- `uv run pytest` — run all tests
- `uv run pytest -v` — run tests verbosely

## Publishing to PyPI

Done by GitHub Actions (`.github/workflows/publish.yml`, PyPI trusted publishing, no token): bump `version` in `pyproject.toml`, commit, then push a tag `v<version>` (e.g. `git tag v0.3.0 && git push origin v0.3.0`). The workflow fails if the tag does not match the project version. There is no local publish command.
