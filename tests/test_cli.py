import subprocess
import sys
from pathlib import Path


def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "usage:" in result.stdout
    assert "install" in result.stdout
    assert "gen" in result.stdout
    assert "captions" in result.stdout


def test_cli_converts_docx(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen"],
        capture_output=True, text=True,
        cwd=str(sample_project),
    )
    assert result.returncode == 0
    assert "Generated:" in result.stdout
    output = sample_project / "laudo.docx"
    assert output.is_file()
    assert output.stat().st_size > 0


def test_cli_debug_shows_context(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--debug"],
        capture_output=True, text=True,
        cwd=str(sample_project),
    )
    assert result.returncode == 0
    assert "--- context ---" in result.stdout
    assert "intro" in result.stdout
    assert "chapter_1" in result.stdout


def test_cli_converts_with_dir_flag(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--dir", str(sample_project)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "Generated:" in result.stdout
    output = sample_project / "laudo.docx"
    assert output.is_file()
    assert output.stat().st_size > 0


def test_cli_install():
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "install"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "Installed" in result.stdout


def test_cli_pos_edit_then_compile(sample_project: Path):
    from docx import Document

    from laudo import Project

    template = Document()
    template.add_paragraph("${Foto|sala} Sala")
    template.add_paragraph("Ver foto ${sala}.")
    template.save(str(sample_project / "novo.docx"))
    Project(sample_project).set_template(sample_project / "novo.docx")

    gen = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--pos-edit"],
        capture_output=True, text=True, cwd=str(sample_project),
    )
    assert gen.returncode == 0, gen.stderr
    generated = [p.text for p in Document(str(sample_project / "laudo.docx")).paragraphs]
    assert "${Foto|sala} Sala" in generated

    comp = subprocess.run(
        [sys.executable, "-m", "laudo", "compile"],
        capture_output=True, text=True, cwd=str(sample_project),
    )
    assert comp.returncode == 0, comp.stderr
    assert "Compiled:" in comp.stdout
    final = [p.text for p in Document(str(sample_project / "laudo-final.docx")).paragraphs]
    assert "Foto 1 Sala" in final
    assert "Ver foto 1." in final
    # the editable source keeps its markers
    assert "${Foto|sala} Sala" in [p.text for p in Document(str(sample_project / "laudo.docx")).paragraphs]


def test_cli_compile_missing_source(tmp_path: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "compile"],
        capture_output=True, text=True, cwd=str(tmp_path),
    )
    assert result.returncode == 1
    assert "pós-edição" in result.stderr


def test_cli_install_desktop_linux(isolated_home: Path, monkeypatch):
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("KDE_SESSION_VERSION", raising=False)
    old_nemo = isolated_home / ".local" / "share" / "nemo" / "actions" / "laudo-here.nemo_action"
    old_nemo.parent.mkdir(parents=True)
    old_nemo.write_text("folder menu of an older version", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "install-desktop"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    menu = isolated_home / ".local" / "share" / "kio" / "servicemenus" / "laudo.desktop"
    content = menu.read_text(encoding="utf-8")
    assert "MimeType=application/x-laudo;" in content
    assert "-m laudo gui %f" in content
    assert menu.stat().st_mode & 0o100
    share = isolated_home / ".local" / "share"
    app = share / "applications" / "laudo.desktop"
    app_entry = app.read_text(encoding="utf-8")
    assert "-m laudo gui %f\n" in app_entry and "MimeType=application/x-laudo;" in app_entry
    mime = share / "mime" / "packages" / "laudo.xml"
    assert 'glob pattern="*.lau"' in mime.read_text(encoding="utf-8")
    assert "Categories=Office;" in app_entry  # shows in the application menu
    nemo = share / "nemo" / "actions"
    assert "Extensions=lau;" in (nemo / "laudo.nemo_action").read_text(encoding="utf-8")
    assert not old_nemo.exists()
    icon = share / "icons" / "hicolor" / "256x256" / "mimetypes" / "application-x-laudo.png"
    assert icon.is_file()
    from laudo.desktop import nautilus_python_available

    if nautilus_python_available():
        nautilus = share / "nautilus-python" / "extensions" / "laudo_menu.py"
    else:
        nautilus = share / "nautilus" / "scripts" / "Abrir no laudo"
        assert nautilus.stat().st_mode & 0o100
    assert nautilus.is_file()

    result = subprocess.run(
        [sys.executable, "-m", "laudo", "install-desktop", "--remove"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert not menu.exists()
    assert not app.exists() and not mime.exists() and not icon.exists()
    assert not (nemo / "laudo.nemo_action").exists()
    assert not nautilus.exists()


def test_desktop_quote():
    from laudo.desktop import _desktop_quote

    assert _desktop_quote("/usr/bin/python") == "/usr/bin/python"
    assert _desktop_quote("/a b/python") == '"/a b/python"'
    assert _desktop_quote("/a$b") == '"/a\\\\$b"'
    assert _desktop_quote("/50%") == "/50%%"


def test_nautilus_extension_both_apis(monkeypatch, tmp_path: Path):
    """Run the generated extension against a fake ``gi`` for Nautilus API 4.0 and 3.0."""
    import types

    from laudo.desktop import nautilus_extension

    for api in ("4.0", "3.0"):
        launched: list[list[str]] = []

        class MenuItem:
            def __init__(self, name, label, icon):
                self.label = label
                self._cb = None

            def connect(self, signal, cb):
                self._cb = cb

            def activate(self):
                self._cb(self)

        class FileInfo:
            def __init__(self, path, is_dir=True):
                self._path, self._dir = path, is_dir

            def is_directory(self):
                return self._dir

            def get_location(self):
                return types.SimpleNamespace(get_path=lambda: self._path)

        def require_version(name, version, api=api):
            if version != api:
                raise ValueError(version)

        gi = types.ModuleType("gi")
        gi.require_version = require_version
        repo = types.ModuleType("gi.repository")
        repo.GObject = types.SimpleNamespace(GObject=type("GObject", (), {}))
        repo.Nautilus = types.SimpleNamespace(MenuProvider=type("MenuProvider", (), {}), MenuItem=MenuItem)
        monkeypatch.setitem(sys.modules, "gi", gi)
        monkeypatch.setitem(sys.modules, "gi.repository", repo)

        namespace: dict = {}
        exec(compile(nautilus_extension("/py"), "laudo_menu.py", "exec"), namespace)
        monkeypatch.setattr(namespace["subprocess"], "Popen", lambda cmd, **kw: launched.append(cmd))
        provider = namespace["LaudoMenuProvider"]()
        window = () if api == "4.0" else (object(),)

        (item,) = provider.get_file_items(*window, [FileInfo("/casos/a b.lau", is_dir=False)])
        item.activate()
        assert provider.get_file_items(*window, [FileInfo("/x.md", is_dir=False)]) == []
        assert provider.get_file_items(*window, [FileInfo("/a.lau", False), FileInfo("/b.lau", False)]) == []
        assert provider.get_file_items(*window, [FileInfo("/casos")]) == []
        assert provider.get_background_items(*window, FileInfo("/casos")) == []
        assert launched == [["/py", "-m", "laudo", "gui", "/casos/a b.lau"]]


def test_nautilus_script_only_opens_lau_files():
    if not sys.platform.startswith("linux"):
        return
    from laudo.desktop import nautilus_script

    def run(selected: str) -> str:
        env = {"PATH": "/usr/bin:/bin", "NAUTILUS_SCRIPT_SELECTED_FILE_PATHS": selected + "\n"}
        return subprocess.run(["sh", "-c", nautilus_script("echo")], env=env, capture_output=True, text=True).stdout

    assert run("/casos/a b.lau") == "-m laudo gui /casos/a b.lau\n"
    assert run("/casos") == run("/casos/x.docx") == run("") == ""
