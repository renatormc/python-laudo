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

    template = Document()
    template.add_paragraph("${Foto|sala} Sala")
    template.add_paragraph("Ver foto ${sala}.")
    template.save(str(sample_project / "template.docx"))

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
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "install-desktop"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    menu = isolated_home / ".local" / "share" / "kio" / "servicemenus" / "laudo.desktop"
    content = menu.read_text(encoding="utf-8")
    assert "MimeType=inode/directory;" in content
    assert "-m laudo gui --dir %f" in content
    assert menu.stat().st_mode & 0o100
    share = isolated_home / ".local" / "share"
    app = share / "applications" / "laudo.desktop"
    app_entry = app.read_text(encoding="utf-8")
    assert "-m laudo gui\n" in app_entry
    assert "Categories=Office;" in app_entry  # shows in the application menu
    nemo = share / "nemo" / "actions"
    assert "Selection=s" in (nemo / "laudo.nemo_action").read_text(encoding="utf-8")
    assert "%P" in (nemo / "laudo-here.nemo_action").read_text(encoding="utf-8")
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
    assert not app.exists()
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

        (item,) = provider.get_file_items(*window, [FileInfo("/casos/a b")])
        item.activate()
        assert provider.get_file_items(*window, [FileInfo("/x.md", is_dir=False)]) == []
        assert provider.get_file_items(*window, [FileInfo("/a"), FileInfo("/b")]) == []
        (bg,) = provider.get_background_items(*window, FileInfo("/casos"))
        bg.activate()
        assert launched == [
            ["/py", "-m", "laudo", "gui", "--dir", "/casos/a b"],
            ["/py", "-m", "laudo", "gui", "--dir", "/casos"],
        ]
