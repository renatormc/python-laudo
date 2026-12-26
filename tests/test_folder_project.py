"""Laudos unpacked in a folder, and the conversion from and to a ``.lau`` file."""

import os
import shutil
import zipfile
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from laudo import ai, convert, db, photos
from laudo.config import Config, default_output, output_stem
from laudo.core import gen_laudo
from laudo.errors import LaudoError
from laudo.images import fotos_dir, list_images
from laudo.lau_file import HIDDEN_MARKER, LauFile, is_folder_project, is_visible_layout, lau_path


def _picture(path: Path, color: str = "red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (20, 20), color).save(path)
    return path


def _docx(path: Path, text: str) -> Path:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))
    return path


def _files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "caso 1.2"
    LauFile.create_folder(path)
    _docx(path / ".laudo/template.docx", "{{ autor }}")
    LauFile(path).update({"a.md": "Foto ${sala}\n\nimage(sala)\n", "variaveis.json": '{"autor": "Ana"}'})
    _picture(path / "fotos" / "sala.png")
    _picture(path / "fotos" / "local" / "porta.png", "blue")
    db.set_caption("sala", "A sala", path)
    return path


def test_folder_is_the_laudo(folder: Path) -> None:
    store = LauFile(folder)
    assert is_folder_project(folder) and store.is_folder and store.is_packed and lau_path(folder) == folder
    assert not list(folder.glob("*.lau"))
    assert (folder / ".laudo/a.md").read_text().startswith("Foto") and store.text_names() == ["a.md"]
    assert db.get_caption("sala", folder) == "A sala"
    assert store.document_path("template.docx") == store.editable_document("template.docx") == folder / ".laudo/template.docx"
    assert fotos_dir(folder) == folder / "fotos" and not photos.photos_inside(folder)
    assert output_stem(folder, Config(output_name="{arquivo}")) == "caso 1.2"
    output = gen_laudo(folder, default_output(folder, pdf=False))
    assert output.parent == folder and "Ana" in Document(str(output)).paragraphs[0].text
    with pytest.raises(LaudoError, match="sempre na pasta"):
        photos.import_photos(folder)


def test_housekeeping_keeps_the_loose_files(folder: Path) -> None:
    before = _files(folder)
    store = LauFile(folder)
    store.absorb_old_state()
    store.close_documents()
    assert store.pack_loose() == [] and _files(folder) == before


def test_update_touches_only_what_changed(folder: Path) -> None:
    os.utime(folder / ".laudo/a.md", (1, 1))
    LauFile(folder).update({"b.md": "b"})
    assert (folder / ".laudo/a.md").stat().st_mtime == 1
    LauFile(folder).update({"b.md": None})
    assert not (folder / ".laudo/b.md").exists()


def test_failed_update_goes_back(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = _files(folder)
    original = LauFile._write_copy

    def fail(self: LauFile, path: Path, data: bytes) -> None:
        if path.name == "z.md":
            raise OSError("disco cheio")
        original(self, path, data)

    monkeypatch.setattr(LauFile, "_write_copy", fail)
    with pytest.raises(OSError, match="disco cheio"):
        LauFile(folder).update({"a.md": "novo", "z.md": "z"})
    assert _files(folder) == before


def test_old_variables_are_converted(folder: Path) -> None:
    (folder / ".laudo/variaveis.json").unlink()
    (folder / ".laudo/context.txt").write_text("cidade = Goiânia\n")
    assert "Goiânia" in (LauFile(folder).read_text("variaveis.json") or "")
    LauFile(folder).update({"b.md": "b"})
    assert not (folder / ".laudo/context.txt").exists() and (folder / ".laudo/variaveis.json").is_file()
    assert (folder / ".laudo/interno/antigo/context.txt").read_text() == "cidade = Goiânia\n"


def test_rename_photo_updates_every_laudo_of_the_folder(folder: Path) -> None:
    other = LauFile(folder / "outro.lau")
    other.create()
    other.update({"o.md": "image(sala)"})
    assert (folder / ".laudo/a.md").is_file()  # nothing of the folder went into the new file
    photos.rename_photos(folder, {folder / "fotos/sala.png": "quarto"})
    assert "image(quarto)" in (folder / ".laudo/a.md").read_text() and other.read_text("o.md") == "image(quarto)"
    assert db.get_caption("quarto", folder) == "A sala"
    assert photos.shares_folder(other.path) == [folder.name]


def test_ai_session(folder: Path) -> None:
    ai._write_backup(folder, ["a.md"])
    ai.ai_dir(folder).mkdir(parents=True)
    ai._start_work_copy(folder)
    (ai.work_dir(folder) / "a.md").write_text("Foto ${sala} nova\n\nimage(sala)\n")
    ai.sync_session(folder)
    assert "nova" in (folder / ".laudo/a.md").read_text()
    ai.end_session(folder)
    assert not (folder / ".laudo/ai").exists()
    assert ai.check_session(folder).changed == ["a.md"]
    ai.restore_backup(folder)
    assert "nova" not in (folder / ".laudo/a.md").read_text()


def test_create_folder_uses_the_documents_already_there(tmp_path: Path) -> None:
    _docx(tmp_path / "template.docx", "t")
    store = LauFile.create_folder(tmp_path)
    assert store.document_path("template.docx") == tmp_path / ".laudo/template.docx"
    assert sorted(p.name for p in tmp_path.iterdir()) == [".laudo"]


def test_create_folder_refuses_other_files(folder: Path, tmp_path: Path) -> None:
    with pytest.raises(LaudoError, match="já tem um laudo"):
        LauFile.create_folder(folder)
    old = tmp_path / "antigo"
    old.mkdir()
    (old / "x.md").write_text("x")
    with pytest.raises(LaudoError, match="versão anterior"):
        LauFile.create_folder(old)


# ---------------------------------------------------------------- conversion
def test_round_trip(folder: Path, tmp_path: Path) -> None:
    """The .lau has the whole folder, not only what the laudo uses."""
    (folder / "fotos" / "vazio").mkdir()
    _docx(folder / "laudo.docx", "gerado")
    _docx(folder / "capa.docx", "capa")
    for name in ("preparar.py", "dados/planilha.csv", "context/nota.md", ".oculto", "nota.md", "laudo/meu.txt", ".laudo/interno/antigo/x.txt",
                 ".laudo/preprocess.py", ".laudo/util.py", ".laudo/tabela.csv", ".laudo/lib/x.py"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(name)
    (folder / "preparar.py").chmod(0o755)
    before = _files(folder)
    (folder / "~$aberto.docx").touch()
    (folder / ".laudo/ai").mkdir()
    (folder / ".laudo/ai/resto").touch()
    lau = tmp_path / "caso.lau"
    convert.pack(folder, lau)
    assert photos.photos_inside(lau) and len(list_images(lau)) == 2 and photos.list_groups(lau) == ["local", "vazio"]
    assert db.get_caption("sala", lau) == "A sala"
    original = lau.read_bytes()

    dest = tmp_path / "volta"
    dest.mkdir()  # an empty one can be used
    assert convert.unpack(lau, dest) == []
    assert _files(dest) == before and (dest / "fotos/vazio").is_dir()
    assert os.access(dest / "preparar.py", os.X_OK) or os.name == "nt"
    assert is_folder_project(dest) and lau.read_bytes() == original


def test_unpack_takes_what_is_loose_next_to_the_file(tmp_path: Path) -> None:
    lau = tmp_path / "x.lau"
    with zipfile.ZipFile(lau, "w") as zf:  # made by hand: no captions
        zf.writestr("a.md", "a")
    _docx(tmp_path / "template.docx", "t")
    _docx(tmp_path / "capa.docx", "c")
    (tmp_path / "dados.json").write_text("{}")
    _picture(tmp_path / "fotos" / "sala.png")
    assert convert.unpack(lau, tmp_path / "x") == ["capa.docx"]
    assert set(_files(tmp_path / "x")) == {
        ".laudo/a.md", ".laudo/template.docx", ".laudo/dados.json", ".laudo/variaveis.json",
        ".laudo/interno/legendas.json", "fotos/sala.png",
    }
    assert (tmp_path / "fotos" / "sala.png").is_file()


def _visible_layout(folder: Path) -> None:
    """Undo ``convert.hide_files``: as the previous version left the folder."""
    (folder / ".laudo/interno").rename(folder / "laudo")
    for path in (folder / ".laudo").iterdir():
        path.rename(folder / path.name)
    (folder / ".laudo").rmdir()


def test_hide_files(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("preprocess.py", "util.py", "context.txt"):
        (folder / ".laudo" / name).write_text(name)
    hidden = _files(folder)
    _visible_layout(folder)
    (folder / "laudo.docx").touch()
    visible = _files(folder)
    assert is_visible_layout(folder) and not is_folder_project(folder)
    with pytest.raises(LaudoError, match="versão anterior"):
        lau_path(folder)
    with pytest.raises(LaudoError, match="já tem um laudo"):
        LauFile.create_folder(folder)

    rename = Path.rename

    def fail(self: Path, target: Path) -> Path:
        if self.name == "variaveis.json" and ".laudo" in str(target):
            raise OSError("em uso")
        return rename(self, target)

    with monkeypatch.context() as m:
        m.setattr(Path, "rename", fail)
        with pytest.raises(LaudoError, match="nada foi alterado"):
            convert.hide_files(folder)
    assert _files(folder) == visible

    lock = folder / ".~lock.template.docx#"
    lock.touch()
    with pytest.raises(LaudoError, match="Feche no Word"):
        convert.hide_files(folder)
    lock.unlink()
    convert.hide_files(folder)
    assert _files(folder) == {**hidden, "laudo.docx": b""} and db.get_caption("sala", folder) == "A sala"


def test_unpack_file_of_the_previous_version(folder: Path, tmp_path: Path) -> None:
    """Packed when everything was visible in the folder: it had the same names, without the marker."""
    (folder / ".laudo/tarefa.py").write_text("x")
    before = _files(folder)
    convert.pack(folder, tmp_path / "novo.lau")
    old = tmp_path / "x.lau"
    with zipfile.ZipFile(tmp_path / "novo.lau") as src, zipfile.ZipFile(old, "w") as zf:
        for name in src.namelist():
            if name != HIDDEN_MARKER:
                zf.writestr(name, src.read(name))
        zf.writestr("capa.docx", "c")
        zf.writestr("context/nota.md", "n")
    convert.unpack(old, tmp_path / "x")
    assert _files(tmp_path / "x") == {**before, "capa.docx": b"c", "context/nota.md": b"n"}


@pytest.mark.parametrize("root", ["", "caso/"])
def test_folder_zipped_by_hand(folder: Path, tmp_path: Path, root: str) -> None:
    (folder / "nota.md").write_text("solta")
    before = _files(folder)
    lau = tmp_path / "x.lau"
    with zipfile.ZipFile(lau, "w") as zf:
        for name, data in before.items():
            zf.writestr(root + name, data)
    assert LauFile(lau).text_names() == ["a.md"]
    LauFile(lau).update({"b.md": "b"})  # still the same kind of file after being written
    convert.unpack(lau, tmp_path / "x")
    assert _files(tmp_path / "x") == {**before, ".laudo/b.md": b"b"}


def test_reserved_names_are_not_packed(folder: Path, tmp_path: Path) -> None:
    (folder / ".laudo/pasta").mkdir()
    (folder / ".laudo/pasta/x").touch()
    with pytest.raises(LaudoError, match="reservado"):
        convert.pack(folder, tmp_path / "x.lau")


def test_unpack_refuses(folder: Path, tmp_path: Path) -> None:
    lau = tmp_path / "x.lau"
    convert.pack(folder, lau)
    with pytest.raises(LaudoError, match="já tem outro laudo"):
        convert.unpack(lau, folder)
    mixed = tmp_path / "outra"
    mixed.mkdir()
    (mixed / "x.md").touch()
    with pytest.raises(LaudoError, match="se misturariam.*x.md"):
        convert.unpack(lau, mixed)
    shutil.rmtree(mixed)
    with zipfile.ZipFile(lau, "a") as zf:
        zf.writestr("../fora.md", "x")
        zf.writestr("pasta//tmp/fora", "x")
    with pytest.raises(LaudoError, match="nomes inválidos"):
        convert.unpack(lau, tmp_path / "x")
    assert sorted(p.name for p in tmp_path.iterdir()) == [folder.name, "x.lau"]


def test_pack_refuses(folder: Path, tmp_path: Path) -> None:
    with pytest.raises(LaudoError, match="fora da pasta"):
        convert.pack(folder, folder / "x.lau")
    LauFile(folder / "outro.lau").create()  # the folder is trashed afterwards
    with pytest.raises(LaudoError, match="outros laudos: outro.lau"):
        convert.pack(folder, tmp_path / "x.lau")
    (folder / "outro.lau").unlink()
    (folder / ".laudo/.~lock.template.docx#").touch()
    with pytest.raises(LaudoError, match="Feche no Word"):
        convert.pack(folder, tmp_path / "x.lau")
    (folder / ".laudo/.~lock.template.docx#").unlink()
    (tmp_path / "x.lau").touch()
    with pytest.raises(LaudoError, match="Já existe"):
        convert.pack(folder, tmp_path / "x.lau")


def test_other_format(folder: Path) -> None:
    lau = convert.other_format(folder)
    assert lau.name == "caso 1.2.lau" and convert.other_format(lau) == folder


# ---------------------------------------------------------------- window
def test_window(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.chdir(tmp_path)
    from PySide6.QtWidgets import QApplication, QMessageBox

    from laudo.gui import main_window
    from laudo.gui.image_editor import ImageEditor
    from laudo.recent import recent_files

    _app = QApplication.instance() or QApplication([])
    asked: list[str] = []
    answer = QMessageBox.StandardButton.No

    def question(_parent: object, _title: str, text: str, *_args: object) -> QMessageBox.StandardButton:
        asked.append(text)
        return answer

    monkeypatch.setattr(QMessageBox, "question", question)
    window = main_window.MainWindow(folder)
    try:
        assert window._project_path == folder and Path.cwd() == folder and not asked
        assert str(folder / ".laudo/a.md") in window.editor._watcher.files()
        editor = ImageEditor(folder)
        assert len(editor.cards) == 2
        editor.close()

        (folder / ".laudo/a.md").write_text("de fora")  # another program
        window.editor.reload_from_disk()
        assert window.editor._entries[0].document.toPlainText() == "de fora"
        window.editor._entries[0].document.setPlainText("da janela")
        window.editor._entries[0].document.setModified(True)
        assert window._save() and (folder / ".laudo/a.md").read_text() == "da janela"

        lau = tmp_path / "caso 1.2.lau"
        answer = QMessageBox.StandardButton.Yes
        monkeypatch.setattr(main_window, "_to_trash", main_window._delete)
        for _ in range(2):
            window.pack_action.trigger()  # stored: nothing stays open
            assert window._project_path is None and lau.is_file() and not folder.exists() and recent_files() == [lau]
            assert not window.pack_action.isEnabled() and "compactado" in window.recent_list.item(0).text()
            window._open_recent(lau)
            assert "descompactado" in asked.pop() and window._project_path == folder and not lau.exists()
            assert recent_files() == [folder] and not asked
        assert (folder / ".laudo/a.md").read_text() == "da janela"

        errors: list[str] = []
        monkeypatch.setattr(QMessageBox, "critical", lambda _p, _t, text: errors.append(text))
        lau.touch()  # taken
        window.pack_action.trigger()
        assert "Já existe" in errors[0] and window._project_path == folder
        lau.unlink()

        monkeypatch.setattr(main_window, "_to_trash", lambda _p: False)
        answer = QMessageBox.StandardButton.No
        window.pack_action.trigger()  # no trash: the original is only deleted if the user says so
        assert lau.is_file() and "definitivamente" in asked[-1] and is_folder_project(folder)
        window._open_path(lau)  # refused by the user
        assert window._project_path is None and lau.is_file()
    finally:
        window.close()
