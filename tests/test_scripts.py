import shutil
import sys
import time
import zipfile
from pathlib import Path

import pytest
from docx import Document

from laudo import convert, scripts
from laudo.errors import LaudoError
from laudo.lau_file import LauFile
from laudo.scripts import NotApprovedError, approve, needs_approval, run_script

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # HOME is a temporary folder in the tests: use the Python that is running them, and no network.
    monkeypatch.setenv("UV_PYTHON", sys.executable)
    monkeypatch.setenv("UV_OFFLINE", "1")
    return LauFile.create_folder(tmp_path / "meu caso").folder


def _script(folder: Path, code: str, name: str = "tarefa.py") -> None:
    (folder / ".laudo" / name).write_text(code, encoding="utf-8")
    approve(folder)


@needs_uv
def test_scripts_run_in_the_folder_of_the_laudo(folder: Path) -> None:
    # a project of someone else, above, is not used
    (folder.parent / "pyproject.toml").write_text('[project]\nname="x"\nversion="0"\ndependencies=["nao-existe-zzz"]')
    _script(folder, "from pathlib import Path\nPath('.laudo/a.md').write_text(Path.cwd().name)")
    _script(folder, "import util\nprint(util.NOME)", "com espaço.py")
    _script(folder, "NOME = 'ção'", "util.py")
    assert run_script(folder, "tarefa.py") == "" and LauFile(folder).read_text("a.md") == "meu caso"
    assert run_script(folder, "com espaço.py") == "ção"
    for name in ("outro.py", "../fora.py", "a.md", ""):
        with pytest.raises(LaudoError, match="não encontrado"):
            run_script(folder, name)


@needs_uv
def test_libraries_come_from_the_script(folder: Path) -> None:
    _script(folder, "# /// script\n# dependencies = ['nao-existe-zzz']\n# ///\n")
    with pytest.raises(LaudoError, match="nao-existe-zzz"):
        run_script(folder, "tarefa.py")


@needs_uv
def test_failure_and_timeout(folder: Path) -> None:
    _script(folder, "import sys\nprint('planilha não encontrada')\nsys.exit(3)")
    with pytest.raises(LaudoError, match=r"(?s)código 3.*planilha não encontrada"):
        run_script(folder, "tarefa.py")
    _script(folder, "import time\ntime.sleep(4)\nopen('depois', 'w')")
    with pytest.raises(LaudoError, match="não terminou"):
        run_script(folder, 'tarefa.py', timeout=1.5)
    time.sleep(3)
    assert not (folder / "depois").exists()


def test_uv_is_missing(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    _script(folder, "")
    with pytest.raises(LaudoError, match="uv, e ele não foi encontrado"):
        run_script(folder, "tarefa.py")


def test_approval(folder: Path, tmp_path: Path) -> None:
    (folder / ".laudo/tarefa.py").write_text("1")
    with pytest.raises(NotApprovedError):
        run_script(folder, "tarefa.py")
    approve(folder)
    (folder / ".laudo/tarefa.py").write_text("2")  # the author goes on changing it
    assert not needs_approval(folder)

    # stored and opened again: still approved
    lau = tmp_path / "meu caso.lau"
    convert.pack(folder, lau)
    scripts.freeze_approval(folder)
    shutil.rmtree(folder)
    convert.unpack(lau, folder)
    scripts.after_unpack(folder)
    assert not needs_approval(folder)

    # another one takes its place: not approved
    (folder / ".laudo/tarefa.py").write_text("de outra pessoa")
    scripts.after_unpack(folder)
    assert needs_approval(folder)


def test_approval_covers_the_modules(folder: Path) -> None:
    (folder / ".laudo/tarefa.py").write_text("import util")
    (folder / ".laudo/util.py").write_text("1")
    approve(folder)
    scripts.freeze_approval(folder)
    assert not needs_approval(folder) and "util.py" in scripts.source_text(folder, "tarefa.py")
    (folder / ".laudo/util.py").write_text("2")
    assert needs_approval(folder)
    digest = scripts.content_digest(folder)
    assert digest is not None
    scripts.approve_content(digest)
    assert not needs_approval(folder)


def test_script_names() -> None:
    error = scripts.script_name_error
    assert error([], "a.py") is None and error(["a.py"], "Importar planilha.py") is None
    for name in ("", ".py", "x.md", "../x.py", "outra/x.py", ".x.py", "/x.py", "a?.py", "interno/x.py"):
        assert "Nome inválido" in (error([], name) or ""), name
    assert "Já existe" in (error(["util.py"], "Util.py") or "") and error(["util.py"], "Util.py", "util.py") is None


def test_virtual_environments_are_not_packed(folder: Path, tmp_path: Path) -> None:
    for venv in (folder / ".laudo/.venv", folder / ".venv", folder / "outro"):
        (venv / "lib").mkdir(parents=True)
        (venv / "lib" / "x.py").touch()
        if sys.platform != "win32":
            (venv / "lib64").symlink_to("lib")  # as in the real ones: must not be refused
    (folder / "outro" / "pyvenv.cfg").touch()
    (folder / ".laudo/a.py").touch()
    convert.pack(folder, tmp_path / "x.lau")
    with zipfile.ZipFile(tmp_path / "x.lau") as zf:
        assert [n for n in zf.namelist() if n.endswith(".py")] == ["a.py"]


@needs_uv
def test_window(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.chdir(tmp_path)
    from PySide6.QtWidgets import QApplication, QMessageBox

    from laudo.gui import main_window

    app = QApplication.instance() or QApplication([])
    doc = Document()
    doc.save(str(folder / ".laudo/template.docx"))
    for name in ("a", "b"):
        (folder / f".laudo/{name}.py").write_text(f"open('{name}.txt', 'w').close(); print('fim {name}')")
    window = main_window.MainWindow(folder)
    monkeypatch.setattr(window, "_show_generated", lambda *_a: None)
    shown: list[str] = []
    monkeypatch.setattr(main_window, "TextDialog", lambda _t, text, _p: (shown.append(text), window)[1])
    answer, asked = QMessageBox.StandardButton.Cancel, []

    def ask(box: QMessageBox) -> QMessageBox.StandardButton:
        asked.append(box.detailedText())
        return answer

    monkeypatch.setattr(QMessageBox, "exec", ask)

    def wait() -> None:
        end = time.monotonic() + 30
        while window._busy and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def click(text: str) -> None:
        window._fill_scripts_menu()
        next(a for a in window.scripts_menu.actions() if a.text() == text).trigger()
        wait()

    try:
        window.gen_action.trigger()  # generating runs none, and asks nothing
        wait()
        assert (folder / "laudo.docx").is_file() and not asked and not list(folder.glob("*.txt"))

        click("b")
        assert not list(folder.glob("*.txt")) and asked[0].index("fim b") < asked[0].index("fim a")
        answer = QMessageBox.StandardButton.Yes
        click("b")
        assert [p.name for p in folder.glob("*.txt")] == ["b.txt"] and shown == ["fim b"] and len(asked) == 2
        click("a")  # asked only once for each laudo
        assert (folder / "a.txt").is_file() and shown[-1] == "fim a" and len(asked) == 2

        window.editor.open_text("a.py")
        window.editor.script_page.editor.setPlainText("print('nova')")
        window.editor.script_page.editor.document().setModified(True)
        window.run_script_action.trigger()  # the open one, saved first
        wait()
        assert shown[-1] == "nova" and len(asked) == 2

        # also after being stored and opened again
        monkeypatch.setattr(main_window, "_to_trash", main_window._delete)
        monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
        window.pack_action.trigger()
        window._open_path(tmp_path / "meu caso.lau")
        assert window._project_path == folder and not needs_approval(folder)
    finally:
        window.mcp_server.stop()
        window.close()
