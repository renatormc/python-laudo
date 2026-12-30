# laudo

Desktop editor (PySide6) of reports: markdown texts, photos and a `docxtpl` template in a folder (stored as a `.lau` file), generated as **docx** or **pdf** (LibreOffice headless). There is no command line and no library API: only the window.

## Architecture

```
src/laudo/
├── __init__.py          # __version__ only
├── captions.py          # Photo captions by name for the AI agent's MCP tools: list_photos/set_captions
├── __main__.py          # `laudo [file.lau]`: opens the window
├── core.py              # Core conversion logic
├── render_env.py        # Builds the Jinja env (filters/globals) shared by render and subdoc
├── lau_file.py          # LauFile: reads/writes the .lau file (everything, including the photos by default), project paths, packs older loose projects
├── convert.py           # .lau file <-> unpacked folder (unpack/pack, upgrade_folder for older projects)
├── scripts.py           # Python scripts of the laudo (.laudo/*.py), macros run by hand with uv; approval
├── project_files.py     # read/write_variables, .md naming rules, shared models (init / save as model)
├── config.py            # User config (~/.config/laudo/config.json): templates_folder, output_name, ai_tool…
├── recent.py            # "Abrir recentes" list of the GUI (~/.config/laudo/recentes.json)
├── ai.py                # "Agente de IA" / interactive AI agent sessions on the .md texts, markup check, undo
│                        #   (gui/mcp_server.py: MCP server whose tools the agent calls to drive the editor)
├── tempfiles.py         # temp_dir(): per-process temporary folder (thumbnails, extracted documents)
├── variables.py         # Typed variables (variaveis.json), form text conversion, older context.txt
├── updates.py           # Newer version check (v* tags on GitHub), only when asked in the Ajuda menu
├── errors.py            # LaudoError & friends: user-facing errors, shown in dialogs
├── docx_reference_replacer.py  # ${Label|ref} numbering (fast per-paragraph replace)
├── db.py                # Caption storage in the .lau file (laudo/legendas.json)
├── assets.py            # Asset (image) handling
├── photos.py            # Rename/move photos and groups, updating captions and references
├── images.py            # Image listing, thumbnails, reduced
├── filters/             # Custom Jinja2 filters (markdown, etc.)
├── globals/             # Jinja2 globals (subdoc)
├── gui/                 # PySide6 main window (project file editor), image editor, look helpers (theme.py)
└── pdf.py               # PDF export via LibreOffice
```

## Core and window

- Logic lives outside `laudo.gui` and never imports PySide6; the window calls `core.gen_laudo(project, output, pos_edit=…)`, `core.compile_laudo(source, output)` (`.docx`, or `.pdf` through `pdf.py`) and `core._build_context`.
- `captions.set_captions` validates every name before writing (all or nothing), collapses captions to one line and stores the default label as empty (`db.normalize_label`). Used by the MCP tools (`_api_captions`/`_api_caption`).

## Input Folder Structure

A laudo is edited as a folder; the `.lau` file (a plain zip with all of it, photos included) only stores it. The window unpacks a `.lau` to edit it ("Abrir .lau para edição…") and packs the folder back ("Fechar laudo").

```
my_case/                       # is_folder_project(): has .laudo/interno/legendas.json
├── fotos/                     # (optional) Images
├── laudo.docx, capa.docx…     # generated documents, .docx for subdoc, files of the user
└── .laudo/                    # LauFile.data_dir: everything edited through the window
    ├── template.docx          # (optional) docxtpl template with Jinja2 placeholders
    ├── tabelas.docx           # (optional) ready-made tables
    ├── variaveis.json         # (optional) Typed variables (variables.py)
    ├── intro.md               # One or more .md files
    ├── data.json              # (optional) one context variable per .json
    ├── importar.py            # (optional) any number of scripts, run by hand
    ├── interno/legendas.json  # Photo captions and labels
    ├── interno/modelo.txt     # (optional) name of the selected shared model
    └── ai/, excluidos/        # WORKING_DIRS, temporary: never packed
```

The code always uses **entry names**, the ones in the `.lau`: `intro.md`, `laudo/legendas.json`, `importar.py`. `lau_file.disk_name(entry)` gives the path in the folder (`.laudo/intro.md`, `.laudo/interno/legendas.json`) and `entry_from_disk` the opposite; in messages to the user, show the path in the folder. In the archive, what was visible in the folder (besides `fotos/`) is under `pasta/`; `HIDDEN_MARKER` tells such files from the ones packed by the previous version, where everything was visible. A folder of that version (`is_visible_layout`) is converted by `convert.hide_files` when opened (`MainWindow._hide_files`).

Functions take a *project* (parameters are still often called `folder`): the folder of a laudo, a `.lau` path, or another folder with a single `.lau`. `lau_file.lau_path(project)` resolves it (several files raise `ProjectFileError`; none gives `<folder name>.lau`), `project_dir(project)` gives the folder (`fotos/`, output, cwd). Never build `project / "fotos"`: use `images.fotos_dir(project)`.

Folder (`LauFile.is_folder`): `lau_path` returns the folder itself and `LauFile` keeps the same interface: `_read_zip` reads the files, `_update` ends in `_write_folder` (only what changed, with rollback), documents are opened in place, photos are always in `fotos/`, and housekeeping (`pack_loose`, `absorb_old_state`, `sync_documents`, `close_documents`) does nothing. So never use `project.is_file()`, `project.parent` or `project.stem` on a project: use `project_exists`, `project_dir` and `project_name`; use `projects_in(folder)` for the laudos sharing a folder and `is_ambiguous` for a folder with several. `LauFile.create_folder()` makes an empty one.

`convert.py`: `caso.lau` <-> `caso/` (`other_format`). `unpack`/`pack` write and check a copy; the window then trashes the original. `pack` stores the whole folder (except `WORKING_DIRS`, lock files and virtual environments, skipped by `lau_file.walk`), marked with `PACKED_MARKER`, so that `unpack` restores every file where it was. `upgrade_folder` converts an older project (loose files) in place. In the window: `MainWindow._unpack` and `_on_pack`.

`src/laudo/scripts.py`: every `.py` directly in `.laudo/` is a script of the user, a macro (`is_script_name`, `LauFile.read_scripts`). `run_script` runs one, always through `uv run --script` (libraries declared in it, PEP 723), with the folder of the laudo (not `.laudo/`) as cwd; a failure or timeout raises `LaudoError`. **Nothing runs by itself**: not when generating nor when opening a laudo, only by a click (toolbar button and menu "Scripts", `MainWindow._fill_scripts_menu`; "Executar" in the script page, `gui/script_editor.py`; Shift+F5) or by the `run_script` tool of the MCP server (`list_scripts`, `write_script` and `delete_script` read, write and trash them). The scripts travel with the laudo, so `run_script` raises `NotApprovedError` until the user has been shown the code and approved it (`MainWindow._approve_scripts`, once for each folder, for all its scripts; `freeze_approval`/`after_unpack` carry the approval through a `.lau` by content; stored in `~/.config/laudo/scripts-aprovados.json`). While an agent runs, the approval is only for the exact content of all the scripts (`freeze_approval` when the session starts and on each `write_script`; `approve_content`), so that whatever the agent writes, by the MCP server or not, is shown to the user before it runs. Keep these checks.

The rest of this section is about reading and writing a `.lau` directly. The window does not do it anymore (only shared models and `convert.py` do), but `LauFile` still supports it, also for what earlier versions left behind.

Photos inside the `.lau`: entries under `fotos/` plus the marker `laudo/fotos-internas.txt` (written with the first photo or by `import_photos`). Without the marker they also count as inside when there is no `fotos/` folder next to the file, so new files are inside by default and older ones keep their folder. `LauFile.photos_dir()` then returns a working copy in the temp dir, refreshed whenever the archive changes (stat, then CRC/size per entry); changes to it must be written with `save_photos()`. All of this is in `photos.py` (`_apply`, `_save`, `add_photos`, `remove_photos`, `import_photos`, `export_photos`; both move: the source is deleted after the copy is verified, except a `fotos/` shared with other `.lau` files): never write to `fotos_dir()` elsewhere. Photo entries are streamed and never appear in `_read_zip()`; `_write_zip` keeps them by default. `photos._projects()` gives the `.lau` files affected by a change (only itself when the photos are inside).

Nothing persistent lives outside the `.lau`: `.laudo/<name>-<hash>/` (`LauFile.state_dir()`) only exists while a document is open in Word or an AI session runs, and is removed when empty (`prune_workspace`). Internal entries are under `laudo/` (`read_internal`, `read_state(prefix)`). `absorb_old_state()` (when a file is opened) brings in what earlier versions kept in `.laudo/`.

All access to the entries goes through `lau_file.LauFile(project)`, by entry name (`str`), never by `Path`. `update({name: content | None})` applies all changes in one atomic rewrite (temp file + `os.replace`) and keeps unknown entries. Files zipped by hand inside `context/` or a single wrapper folder are read as root entries (`entry_names`) and written back at the root. An unreadable file raises `ProjectFileError` and is never overwritten. `read_all()`/`names()` return texts, `variaveis.json` and `.json`; captions and model name go through `read_internal()` (`db.py`, `project_files.read_template_name`).

Older projects (no `.lau`; loose files in the folder or in `context/`, captions in `.laudo/pics.sqlite`, model in `.laudo/.template`, or a `context.zip`) are still read; the first write creates the `.lau` with everything and deletes the originals after checking the archive (`_update(changes, originals)`; content that is not an entry as is goes to `laudo/antigo/` in it). With several `.lau` files in the folder nothing loose is taken over or moved. `LauFile.create()` makes an empty file that inherits nothing.

`template.docx` and `tabelas.docx` (`DOCUMENTS`): `document_path(name)` gives a file to read (the copy open in Word, else a temporary one, else the loose file). `editable_document(name)` gives a synced copy in `documents_dir`, for opening in Word (packing a loose one first); `import_document(name, source)` copies an outside `.docx` in ("Importar template…"), refused while the current one is open in Word. `close_documents()` removes the copies no longer open. `sync_documents()` takes edited copies back into the `.lau` (state in `.sincronizado.json`; half-saved files are skipped; conflicts go to `laudo/conflitos/` in the `.lau`) and runs on every `document_path` and GUI disk change. Documents open in Word/LibreOffice (lock file) are never packed. Shared models use `LauFile(dir, shared_model=True)`: their `template.docx` always stays loose. Other `.docx` (for `subdoc`) are loose files next to the `.lau`.

## Template Resolution

Templates are resolved in the following order:

1. **Working folder**: `template.docx` in `.laudo/` (in a `.lau` file: in it, else loose in the same folder). Other names (`subdoc`) are looked for in the folder itself.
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
- `editor_font` (default `""`) / `editor_font_size` (int, default `0`) — font family and point size (`6`–`72`, `0` = system default) for the `.md` text editor (`gui/project_editor.py`); empty/0 uses the system fixed-width font (`default_editor_font()`). Applied on window startup and immediately when saved in `SettingsDialog`.

- `ai_tool` (default `claude`) — preset of `ai.AI_PRESETS` (`claude`, `opencode`, `antigravity` → `agy`) used by AI editing.
- `ai_command` — full interactive command line with `{prompt}` (first message, appended when absent) and `{system}` (short system note); overrides `ai_tool` when not empty.

The legacy `LAUDOS_TEMPLATES_FOLDER` env var is only read while the config file does not exist. Edited via the GUI (**Configurações → Preferências…**, `gui/settings_dialog.py`). Tests isolate it by pointing `HOME`/`USERPROFILE` to a temp dir (autouse fixture in `tests/conftest.py`).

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

## GUI (`gui/`)

The window uses the default Qt style and palette of the operating system: never call `setStyle`, `setStyleSheet` or `app.setPalette`, and there is no theme setting. `theme.py` only has helpers built on the system palette. `create_app()` creates the `QApplication` with the `xdgdesktopportal` platform theme on Linux, for native file dialogs (the PySide6 wheels lack the KDE plugin); use the static `QFileDialog` functions, without `DontUseNativeDialog`. Do not hardcode colors in a widget: use `theme.set_role(label, …)` (`title`, `muted`, `error`, `empty`), `theme.set_invalid(field, bool)`, `QPalette` roles and `theme.icon(name)` (SVGs of `assets/icons`: colored, readable on light and dark backgrounds; the neutral ones use `currentColor`). When the system changes its colors with windows open, `changeEvent` (`PaletteChange`) of `MainWindow` swaps the icons (`theme.refresh_icons`) and the one of `ProjectEditor` recolors the markdown highlighter. Wrapped explanations use `theme.WrapLabel`, not `QLabel.setWordWrap` (which gets cut in short windows). Only the AI terminal keeps its own dark colors.

- **Window** (`run_main(path)`, `laudo [file.lau]`) — opens the folder of a laudo, or asks to unpack a `.lau` file (or the one of a folder; `_find_project`; offers to convert an older project or, when there is no laudo, to create one in a subfolder, blank or from a model, `_create_inside`; with no argument it does the same in the current folder, except in the ones where the applications menu starts programs, `_is_default_folder`: there it starts with no laudo open). It edits the files of the folder (`gui/project_editor.py`): side list with "Variáveis" (`gui/variables_form.py`: opens in fill mode, only the values; the "Editar" mode adds name, type, description, add and remove) each Python script (`gui/script_editor.py`) and each `.md` (`gui/markdown_editor.py` `MarkdownEdit` + `gui/markdown_highlighter.py`; its right-click menu inserts `image(...)`, `image_group(..., cols)`, `table(...)` (titles via `table_func.table_titles`), `${refname}`, `{{ var }}` and formatting; data comes from `InsertSources` callables evaluated when the menu opens; line macros go on their own line); new/rename/delete (copy to trash) of texts; a `QFileSystemWatcher` keeps the list in sync with the folder (and with the AI working copy, via `ai.sync_session`) and reloads unmodified texts. Toolbar: save all, gen (PDF and Pós-edição checkboxes, saves first), compile (`gui/compile_dialog.py` `CompileDialog` asks for the source and the destination, by default the same file, overwritten; only the MCP `compile` tool uses `default_compile_paths()`, `<name>-final`), captions, context, "Editar template" (opens `get_template("template", folder)` with the OS default app; when there is none, `_add_missing_template` offers to import one or create a `blank_template()`) and "Editar tabelas" (opens `LauFile.editable_document`; if missing, asks and creates it with `table_func.create_tables_file(dest, template)`: a copy of the template with an empty body (no headers/footers), so styles, numbering and page setup are kept, plus an example table titled "Exemplo"). The `.md` extension of the texts is hidden from the user (`lau_file.display_name` in every label and message); internally, and in the MCP tools, names keep it. If the laudo is moved while open, saving raises an error instead of creating an incomplete file. Arquivo menu: new laudo, open laudo (folder), "Abrir .lau para edição…", "Fechar laudo (compactar em .lau)" (`_on_pack`), "Abrir recentes" (`recent.py`, updated by `_load`; also listed in the welcome page, shown while no laudo is open), "Voltar à tela inicial" (`_on_close_lau`, leaves it unpacked), open the laudo folder in the file manager, new text, save, "Novo a partir de modelo" (`create_from_model`: asks for the model, a subfolder or a `.lau` of the templates folder, then for the folder of the new laudo, which it creates and opens; the photos and captions of a `.lau` come along, its generated documents do not) and "Salvar como modelo" (`save_project_as_model`: always writes a single `<templates_folder>/<name>.lau`, with texts, variables, scripts, template and tables; photos, captions and `.json` only if the user ticks the option). Qt's own texts are translated with the system `qtbase` translator (`install_qt_translations`). `set_app_icon` also sets an explicit Windows AppUserModelID (`WINDOWS_APP_ID`), otherwise the taskbar shows the pythonw.exe icon. Tasks run in a background thread with a spinner, and errors are shown in a dialog.
- **AI agent** (`ai.py`) — interactive AI agent session for editing the `.md` texts, in the embedded terminal, then `check_session`. `ai.prepare_session` writes `instructions_file()`, under `ai_dir()` = `LauFile.state_dir()/ai` (an ASCII path, since it goes in command lines) (`ROLE` + files in scope + `RULES`: keep `[[sections]]`, `image`/`image_group`/`table` lines, `${...}`, `{{ }}`/`{% %}` unchanged, touch only the listed files + available pictures + optional first request), extracts the texts to the working copy the agent edits (`work_dir()`) and stores them, the captions and the scope under `laudo/ia/` in the `.lau`. `sync_session` carries changes both ways between the working copy and the `.lau`, comparing with the hashes of the last sync (`sincronizado.json`); when both sides changed, the agent's version wins and the other goes to `laudo/conflitos/` in the `.lau`. It runs on every disk change in the GUI and and before check/undo; the tool starts in its own interactive UI with the short ASCII `first_prompt()` (read that file) and, for claude, `system_note()` via `--append-system-prompt` — short single-line arguments, safe through terminals and Windows. `check_session` compares the protected elements of each text with the backup (multiset) and flags out-of-scope file changes; `restore_backup` undoes the session, scripts included; `end_session` (agent exited) syncs and deletes `ai_dir()`. Laudo → "Agente de IA" (Ctrl+Shift+I) shows the `gui/ai_panel.py` dock (agent combo, remembered in `ai_tool`; Iniciar/Encerrar) and starts the agent on all texts, no request, inside the embedded terminal `gui/terminal_widget.py` (PTY: pywinpty/ConPTY on Windows, ptyprocess elsewhere; VT emulation: pyte `HistoryScreen`, with `_EscapeFilter` dropping/rewriting the CSI sequences pyte misreads — `CSI >…`, kitty keyboard `CSI …u`, `:` sub-parameters). Keys go to the program (ShortcutOverride accepted), Ctrl+V/Ctrl+Shift+C paste/copy, bracketed paste, SGR wheel when the program enables the mouse. When the agent exits, the window runs the check; "Desfazer edição da IA" restores the backup. MCP server for the agent: `gui/mcp_server.py` (`McpServer`, Streamable HTTP in its simplest form: one JSON-RPC message per POST, answered as `application/json`, no SSE nor sessions; `ThreadingHTTPServer` on 127.0.0.1, free port, URL `/<token>/mcp`; `initialize`, `ping`, `tools/list`, `tools/call`; each call is queued to the Qt thread and the HTTP thread waits for `reply`; handlers get the arguments as text and reply `{"ok": …}`, turned into the tool result with `isError`). `MainWindow._setup_mcp_tools` registers `status`, `open` (file, line, find → `ProjectEditor.open_text`, or `captions` → `ImageEditor`), `list_captions`, `set_captions` (one or a batch of captions/labels in `db.py`, refreshes an open `ImageEditor`), `list_scripts`/`write_script`/`delete_script`, `run_script` (asks the user for approval in the window, runs a script and returns its output), `message`, `save`, `generate`, `compile`, `context`, `check`; tasks reuse `_run_task` with `on_finish` and `quiet=True` (no error dialog). `ai.prepare_session(mcp_url=...)` returns an `AgentCommand` (argv + env added by the terminal), writes `mcp_config_file()` and starts the agent configured for the server (`_connect_mcp`): claude gets `--mcp-config=<file>` and `--allowedTools=mcp__laudo` (the `=` form, since both options are variadic), opencode `OPENCODE_CONFIG_CONTENT` (merged with the user's), agy the `laudo` entry in `.agents/mcp_config.json` of the laudo folder (it has no option for it; `end_session` removes the entry and keeps the user's servers); a custom `ai_command` uses `{mcp_config}`/`{mcp_url}`. The instructions get `ai.EDITOR_TOOLS` ("Ações no editor": the tools and how to use them). When adding a tool, update `EDITOR_TOOLS`, the user guide and `tests/test_mcp_server.py`.
- **Desktop integration** is not done by the program: it belongs to the user, with the commands of `docs/install.md` (on Linux, `laudo.desktop`, whose name the GUI sets as `desktopFileName`, and the MIME type `application/x-laudo`).
- **Updates** (`updates.py`, Ajuda → "Verificar atualizações…") — tells whether there is a newer `v*` tag and shows the pipx command; no automatic check, and the program never replaces itself.

`main_window.py` has no output panel: results and warnings go to dialogs (`_notify` for non-blocking ones, `_show_generated`, `TextDialog` for the context) and the status bar only gets short progress messages. `image_editor.py` (`ImageEditor`, toolbar "Imagens") shows the images of `fotos/` as cards with caption and label (saved to the `.lau` file via `db.py` by its button), and renames (pattern dialog), moves and groups the selected ones through `photos.py`, with undo; also adds photos and sends them to the trash (clears the undo). `before_change` lets the main window save dirty texts first, since a rename edits them. `photos.py` is GUI-free: files are renamed all or nothing through temporary names, and captions, `image(...)`, `${...}` and `image_group(...)` are updated in every `.lau` of the folder.

## Conventions

- Type hints everywhere, no `Any` unless strictly necessary.
- Use `pathlib.Path` for all file paths.
- Use `docxtpl.DocxTemplate` for template rendering.
- PDF conversion goes through `pdf.convert_to_pdf`: LibreOffice headless with a per-thread user profile (`-env:UserInstallation`, so concurrent conversions work), converting into a temp dir and moving the result; failures/timeouts raise `LaudoError`, a missing LibreOffice `LibreOfficeNotFoundError`.
- Business logic in `core.py`, I/O and assets in `assets.py`, pdf conversion in `pdf.py`.

## User documentation

- User-facing documentation must be written in **Brazilian Portuguese (pt-BR)**: `README.md`, `docs/user-guide.md`, `docs/install.md` and any new file in `docs/`. Code, comments and this file stay in English.
- `README.md`: keep it short (install with pipx, quick start) and link to `docs/` with absolute URLs (`https://github.com/renatormc/python-laudo/blob/main/docs/...`).
- When changing behavior (filters, globals, markdown syntax), update `docs/user-guide.md` in the same change.

## Dependencies

- `docxtpl` — Jinja2-based docx template engine
- `python-magic` (optional) — MIME type detection for assets
- LibreOffice installed system-wide for PDF conversion

## Commands

- `uv run laudo [file.lau]` — open the window
- `uv add <pkg>` — add a dependency
- `uv sync` — sync environment
- `uv run pytest` — run all tests
- `uv run pytest -v` — run tests verbosely

## Versions and distribution

There are no installers, packaged programs, GitHub releases or PyPI package (the `Private :: Do Not Upload` classifier blocks the latter). Users install from GitHub with pipx, from a tag or from `main`: `pipx install "git+https://github.com/renatormc/python-laudo.git@v<version>"`.

To release a version: bump `version` in `pyproject.toml` (and `uv.lock`) and the tag in the examples of `README.md` and `docs/install.md`, commit, then push a tag `v<version>` that matches it (`updates.py` compares the tags with the installed version). `main` must always be installable.
