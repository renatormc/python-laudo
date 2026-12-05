# laudo

Convert markdown files to **docx** or **pdf** using `docxtpl` templates and LibreOffice headless.

## Architecture

```
src/laudo/
├── __init__.py          # Public API: convert()
├── __main__.py          # CLI entry point (click)
├── core.py              # Core conversion logic
├── render_env.py        # Builds the Jinja env (filters/globals) shared by render and subdoc
├── project_files.py     # context.txt read/write (keeps comments), .md naming rules, shared models (init / save as model)
├── config.py            # User config (~/.config/laudo/config.json): templates_folder, output_name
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

```python
def convert(
    folder: str | Path,   # Folder containing the project files
    output: str | Path,   # Output path — use .docx or .pdf extension
) -> Path
```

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
- Use `subprocess.run(["libreoffice", "--headless", "--convert-to", "pdf", ...])` for pdf conversion.
- Business logic in `core.py`, I/O and assets in `assets.py`, pdf conversion in `pdf.py`.
- Main function `convert()` lives in `__init__.py` as the public entry point.

## User documentation

- User-facing documentation must be written in **Brazilian Portuguese (pt-BR)**: `README.md`, `docs/user-guide.md`, `docs/install-pipx.md` and any new file in `docs/`. Code, comments and this file stay in English.
- `README.md` is also the PyPI page: keep it short (installation with `pipx install laudo`, quick start) and link to `docs/` with absolute URLs (`https://github.com/renatormc/python-laudo/blob/main/docs/...`); relative links break on PyPI.
- When changing behavior (filters, globals, CLI options, markdown syntax), update `docs/user-guide.md` in the same change.

## Dependencies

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
