import argparse
import json
import os
import stat
import sys
from pathlib import Path
from types import ModuleType

from .config import CONFIG_KEYS, config_path, default_compile_paths, default_output, load_config, parse_value, save_config
from .core import _build_context, compile_laudo, context_to_json, gen_laudo
from .errors import LaudoError
from .lau_file import DOCUMENTS, LauFile, is_lau, lau_path


def _find_project_root() -> Path:
    candidate = Path(__file__).resolve()
    for parent in [candidate] + list(candidate.parents):
        if (parent / "pyproject.toml").is_file():
            return parent
    return candidate.parent


def _cmd_install() -> None:
    bindir = Path.home() / ".local" / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    project_root = _find_project_root()

    if os.name == "nt":
        script = bindir / "laudo.bat"
        content = f"@uv run --project {project_root} laudo %*\n"
        script.write_text(content.lstrip())
        print(f"Installed laudo wrapper at {script}")
        path_sep = ";"
        path_hint = f"set PATH={bindir};%PATH%"
    else:
        script = bindir / "laudo-dev"
        content = f"#!/usr/bin/env bash\nexec uv run --project {project_root} laudo \"$@\"\n"
        script.write_text(content.lstrip())
        script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Installed laudo wrapper at {script}")
        path_sep = ":"
        path_hint = f'export PATH="$PATH:{bindir}"'

    if str(bindir) not in os.environ.get("PATH", "").split(path_sep):
        print(f"Warning: {bindir} is not in your PATH.", file=sys.stderr)
        if os.name == "nt":
            print("Add this to your PATH (Command Prompt: set PATH=... or via System Settings):")
            print(f"  {path_hint}")
        else:
            shell = Path(os.environ.get("SHELL", "/bin/bash")).name
            rc: Path | None = (
                Path.home() / ".bashrc"
                if shell == "bash"
                else Path.home() / ".zshrc"
                if shell == "zsh"
                else None
            )
            if rc is not None:
                print(f"Add this line to {rc}:")
                print(f"  {path_hint}")


def _cmd_install_desktop(remove: bool) -> None:
    from importlib.util import find_spec

    from .desktop import MENU_LABEL, install_desktop

    if not remove and find_spec("PySide6") is None:
        raise LaudoError(GUI_MISSING)
    locations = install_desktop(remove=remove)
    if remove:
        print("Desktop integration removed:")
    else:
        print(f"Desktop integration installed: .lau files (double click and context menu '{MENU_LABEL}') "
              "and application menu entry 'Laudo':")
    for location in locations:
        print(f"  {location}")
    if not remove and sys.platform.startswith("linux"):
        print("If something does not show up, restart the file manager (Dolphin: 'kbuildsycoca6'; "
              "Nautilus: 'nautilus -q'; Nemo: 'nemo -q') or log out and in.")


def _enter_dir(project: Path | None) -> Path:
    """The ``.lau`` file of ``project`` (a ``.lau`` file or folder; default: current folder), after
    entering its folder."""
    path = lau_path((project or Path.cwd()).resolve())
    os.chdir(path.parent)
    return path


def _write_template_name(folder: Path, name: str) -> None:
    from .project_files import write_template_name

    write_template_name(folder, name)
    print(f"Template '{name}' set for {folder}")


def _open_if_configured(path: Path, no_open: bool) -> None:
    if not no_open and load_config().open_after_gen:
        from .opener import open_file

        open_file(path)


def _cmd_gen(dir_: Path | None, debug: Path | bool, pdf: bool, output: Path | None, template: Path | None, pos_edit: bool, no_open: bool = False) -> None:
    folder = _enter_dir(dir_)
    if output is None:
        output = default_output(folder, pdf)
    result = gen_laudo(folder, output, debug=debug, template=template, pos_edit=pos_edit)
    print(f"Generated: {result}")
    _open_if_configured(result, no_open)


def _cmd_compile(dir_: Path | None, source: Path | None, pdf: bool, output: Path | None, no_open: bool = False) -> None:
    if dir_ is not None or source is None or output is None:
        default_source, default_out = default_compile_paths(_enter_dir(dir_), pdf)
        source, output = source or default_source, output or default_out
    assert source is not None and output is not None
    result = compile_laudo(source.resolve(), output.resolve())
    print(f"Compiled: {result}")
    _open_if_configured(result, no_open)


GUI_MISSING = (
    "A interface gráfica não está instalada. Instale o laudo com ela:\n"
    '  pipx install --force "laudo[gui]"     (ou: pip install "laudo[gui]")'
)
_GUI_PACKAGES = frozenset({"PySide6", "shiboken6", "pyte", "ptyprocess", "winpty"})


def _gui() -> ModuleType:
    """Import ``laudo.gui``; a missing optional GUI dependency becomes a LaudoError with install help."""
    try:
        from . import gui
    except ImportError as e:
        if (e.name or "").split(".")[0] in _GUI_PACKAGES:
            raise LaudoError(GUI_MISSING) from e
        raise
    return gui


def _cmd_captions(dir_: Path | None) -> None:
    _gui().run(_enter_dir(dir_))


def _cmd_gui(dir_: Path | None, path: Path | None = None) -> None:
    run_main = _gui().run_main
    target = path if path is not None else dir_
    if target is not None and not target.exists():
        raise LaudoError(f"Pasta ou arquivo não encontrado: {target}")
    run_main(target.resolve() if target is not None else None)


def _cmd_template(dir_: Path | None, name: str) -> None:
    _write_template_name(_enter_dir(dir_), name)


def _cmd_vars(dir_: Path | None) -> None:
    from .project_files import read_variables
    from .variables import plain_values

    print(json.dumps(plain_values(read_variables(_enter_dir(dir_))), indent=2, ensure_ascii=False))


def _cmd_pack(dir_: Path | None) -> None:
    store = LauFile(_enter_dir(dir_))
    packed = store.pack_loose()
    if packed:
        print(f"Packed into {store.path}: {', '.join(packed)}")
    else:
        print("No loose files to pack")
    skipped = [n for n in DOCUMENTS if store.loose_document(n) is not None]
    if skipped:
        print(f"Not packed (open in another program): {', '.join(skipped)}", file=sys.stderr)


def _cmd_context(dir_: Path | None, output: Path | None) -> None:
    if output is not None:
        output = output.resolve()
    formatted = context_to_json(_build_context(_enter_dir(dir_)).ctx)
    if output is not None:
        output.write_text(formatted, encoding="utf-8")
        print(f"Context written to {output}")
    else:
        print(formatted)


def _cmd_init(dir_: Path | None, name: str) -> None:
    folder = _enter_dir(dir_)
    if not folder.is_file() and not LauFile(folder).has_old_project():
        LauFile(folder).create()
    _write_template_name(folder, name)

    templates_dir = load_config().templates_path
    if templates_dir is None:
        print("Templates folder not configured (run 'laudo config templates_folder <path>'), skipping file copy")
        return

    src = templates_dir / name
    if not src.is_dir():
        print(f"Template folder not found: {src}, skipping file copy")
        return

    from .project_files import copy_model_to_project

    copied = len(copy_model_to_project(name, folder))
    print(f"Copied {copied} file(s) from {src} to {folder.name}")


def _cmd_config(key: str | None, value: str | None) -> None:
    config = load_config()
    if key is None:
        print(f"# {config_path()}")
        for k in CONFIG_KEYS:
            print(f"{k} = {getattr(config, k)}")
        return
    if key not in CONFIG_KEYS:
        raise LaudoError(f"Configuração desconhecida: {key}. Opções: {', '.join(CONFIG_KEYS)}")
    if value is None:
        print(getattr(config, key))
        return
    parsed = parse_value(key, value)
    setattr(config, key, parsed)
    print(f"{key} = {parsed} (saved to {save_config(config)})")


def _cmd_ai(dir_: Path | None, request: str | None, files: list[Path], tool: str | None, undo: bool, check: bool) -> None:
    from .ai import AI_PRESETS, check_session, end_session, restore_backup, run_session_here

    folder = _enter_dir(dir_)
    if undo:
        restored = restore_backup(folder)
        print("Restored: " + (", ".join(restored) or "nothing to change"))
        return
    if check:
        result = check_session(folder)
        print(result.summary())
        if result.problems:
            sys.exit(1)
        return
    config = load_config()
    if tool is not None:
        if tool not in AI_PRESETS:
            raise LaudoError(f"Ferramenta de IA desconhecida: {tool}. Opções: {', '.join(AI_PRESETS)}")
        config.ai_tool, config.ai_command = tool, ""
    run_session_here(folder, files or None, request or "", config=config)
    end_session(folder)
    result = check_session(folder)
    print()
    print(result.summary())
    if result.problems:
        sys.exit(1)


def _cmd_photos(dir_: Path | None, action: str | None) -> None:
    from . import photos

    folder = _enter_dir(dir_)
    if action == "import":
        others = photos.shares_folder(folder)
        failed = photos.import_photos(folder)
        print(f"Photos moved into {folder}")
        if others:
            print(f"The fotos/ folder was kept: it is also used by {', '.join(others)}")
        if failed:
            print("Could not be deleted from fotos/: " + ", ".join(p.name for p in failed))
    elif action == "export":
        old = photos.export_photos(folder)
        print("Photos moved to fotos/")
        if old is not None:
            print(f"The folder that was there is now {old.name}/")
    else:
        print("inside the .lau file" if photos.photos_inside(folder) else "in the fotos/ folder")


def _ask_max_resolution() -> int:
    from .reduce import DEFAULT_RESOLUTION, RESOLUTION_CHOICES

    if not sys.stdin.isatty():
        return DEFAULT_RESOLUTION
    import inquirer  # type: ignore[import-untyped]

    question = inquirer.List(
        "max_resolution",
        message="Maximum width/height in pixels",
        choices=[(f"{r}px", r) for r in RESOLUTION_CHOICES],
        default=DEFAULT_RESOLUTION,
    )
    answers = inquirer.prompt([question])
    if answers is None:
        sys.exit(1)
    return int(answers["max_resolution"])


def _cmd_reduce_images(source: Path, dest: Path, max_resolution: int | None) -> None:
    from .reduce import reduce_images

    if max_resolution is None:
        max_resolution = _ask_max_resolution()
    try:
        reduce_images(source, dest, max_resolution=max_resolution)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    print(f"Reduced images saved to {dest}")


def _existing_project(value: str) -> Path:
    p = Path(value)
    if not p.is_dir() and not (is_lau(p) and p.is_file()):
        raise argparse.ArgumentTypeError(f"not a folder or .lau file: {value}")
    return p


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert markdown files or open the editor."
    )
    sub = parser.add_subparsers(dest="command")

    gen_p = sub.add_parser("gen", help="Generate docx/pdf from markdown files.")
    gen_p.add_argument("project", nargs="?", type=_existing_project, default=None, help=".lau file (or folder with one)")
    gen_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")
    gen_p.add_argument("--debug", nargs="?", const=True, default=None, type=Path, help="Print the template context before rendering, or write to a file if a path is provided")
    gen_p.add_argument("--pdf", action="store_true", help="Generate PDF instead of DOCX (requires pandoc)")
    gen_p.add_argument("--output", type=Path, default=None, help="Output file path (default: configured output name, laudo.docx/.pdf unless changed)")
    gen_p.add_argument("--template", type=Path, default=None, help="Path to template file (default: template.docx in project folder)")
    gen_p.add_argument("--pos-edit", action="store_true", help="Keep ${...} references unnumbered so the document can be edited before 'laudo compile'")
    gen_p.add_argument("--no-open", action="store_true", help="Do not open the generated file, even if open_after_gen is set")
    comp_p = sub.add_parser("compile", help="Number the ${...} references of a document generated with 'gen --pos-edit'.")
    comp_p.add_argument("source", nargs="?", type=Path, default=None, help="Document generated with --pos-edit (default: <output name>.docx in working directory)")
    comp_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")
    comp_p.add_argument("--pdf", action="store_true", help="Generate PDF instead of DOCX")
    comp_p.add_argument("--no-open", action="store_true", help="Do not open the generated file, even if open_after_gen is set")
    comp_p.add_argument("--output", type=Path, default=None, help="Output file path (default: <output name>-final.docx/.pdf in working directory)")
    cap_p = sub.add_parser("captions", help="Open the image editor GUI (captions, names and groups of the photos).")
    cap_p.add_argument("project", nargs="?", type=_existing_project, default=None, help=".lau file (or folder with one)")
    cap_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    gui_p = sub.add_parser("gui", help="Open the main GUI (default when no command is given).")
    gui_p.add_argument("path", nargs="?", type=Path, default=None, help=".lau file (or folder with one) to open")
    gui_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    tpl_p = sub.add_parser("template", help="Select the shared model of a .lau file.")
    tpl_p.add_argument("name", help="Template name (without extension)")
    tpl_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    pack_p = sub.add_parser("pack", help="Bring the loose files of a folder (.md, context.txt, .json, template.docx, tabelas.docx, captions) into its .lau file, creating it if needed.")
    pack_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")
    pho_p = sub.add_parser("photos", help="Show where the photos are, or move them into (import) or out of (export) the .lau file.")
    pho_p.add_argument("action", nargs="?", choices=("import", "export"), default=None, help="Omit to show where the photos are")
    pho_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")
    vars_p = sub.add_parser("vars", help="Print the variables as JSON.")
    vars_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    ctx_p = sub.add_parser("context", help="Print the template context used to render the docx as JSON.")
    ctx_p.add_argument("output", nargs="?", type=Path, default=None, help="Save the context as JSON to this file instead of printing it")
    ctx_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    init_p = sub.add_parser("init", help="Initialize project from a template: saves template name and copies template files.")
    init_p.add_argument("name", help="Template name (without extension)")
    init_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    ai_p = sub.add_parser(
        "ai",
        help="Open an interactive session of an AI agent (claude, opencode, antigravity) in this terminal, "
             "instructed to edit the .md texts without changing the laudo markup (sections, image/image_group/"
             "table lines, ${...} references, {{ }} tags); the markup is checked when the session ends.",
    )
    ai_p.add_argument("request", nargs="?", default=None, help="Optional first request for the agent")
    ai_p.add_argument("--file", "-f", dest="files", action="append", type=Path, default=[],
                      help="Text the agent may edit, e.g. intro.md (repeatable; default: every .md)")
    ai_p.add_argument("--tool", default=None, help="AI tool preset: claude, opencode or antigravity (default: config ai_tool)")
    ai_p.add_argument("--check", action="store_true", help="Check the markup against the start of the last AI session")
    ai_p.add_argument("--undo", action="store_true", help="Restore the texts as they were when the last AI session started")
    ai_p.add_argument("--dir", type=_existing_project, default=None, help=".lau file or folder with one (default: current folder)")

    red_p = sub.add_parser("reduce-images", help="Reduce image sizes in a folder or inside a .docx file.")
    red_p.add_argument("source", type=Path, help="Source folder or .docx file")
    red_p.add_argument("dest", type=Path, help="Destination folder or .docx file (may be the same as source)")
    red_p.add_argument("--max", dest="max_resolution", type=int, default=None, help="Maximum width/height in pixels (prompted if omitted)")

    cfg_p = sub.add_parser("config", help=f"Show or change the user configuration ({config_path()}).")
    cfg_p.add_argument("key", nargs="?", choices=CONFIG_KEYS, default=None, help="Setting to show or change (omit to list all)")
    cfg_p.add_argument("value", nargs="?", default=None, help="New value (omit to show the current one)")

    sub.add_parser("install", help="Install the laudo wrapper script to ~/.local/bin.")

    desk_p = sub.add_parser(
        "install-desktop",
        help="Integrate with the desktop: open .lau files with a double click or 'Abrir no laudo' in their context menu "
             "(Dolphin, Nemo, Nautilus or Windows Explorer), "
             "and 'Laudo' entry in the application/Start menu.",
    )
    desk_p.add_argument("--remove", action="store_true", help="Remove the desktop integration instead")

    args = parser.parse_args()

    try:
        if args.command is None:
            _cmd_gui(None)
        else:
            _dispatch(args)
    except LaudoError as e:
        print(f"Erro: {e}", file=sys.stderr)
        sys.exit(1)


def _dispatch(args: argparse.Namespace) -> None:
    match args.command:
        case "install":
            _cmd_install()
        case "install-desktop":
            _cmd_install_desktop(args.remove)
        case "gen":
            _cmd_gen(args.project or args.dir, args.debug, args.pdf, args.output, args.template, args.pos_edit, args.no_open)
        case "compile":
            _cmd_compile(args.dir, args.source, args.pdf, args.output, args.no_open)
        case "captions":
            _cmd_captions(args.project or args.dir)
        case "gui":
            _cmd_gui(args.dir, args.path)
        case "template":
            _cmd_template(args.dir, args.name)
        case "pack":
            _cmd_pack(args.dir)
        case "photos":
            _cmd_photos(args.dir, args.action)
        case "vars":
            _cmd_vars(args.dir)
        case "context":
            _cmd_context(args.dir, args.output)
        case "init":
            _cmd_init(args.dir, args.name)
        case "config":
            _cmd_config(args.key, args.value)
        case "ai":
            _cmd_ai(args.dir, args.request, args.files, args.tool, args.undo, args.check)
        case "reduce-images":
            _cmd_reduce_images(args.source, args.dest, args.max_resolution)


if __name__ == "__main__":
    main()
