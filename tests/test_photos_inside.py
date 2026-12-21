import os
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from laudo import captions, db, photos
from laudo.errors import LaudoError
from laudo.images import fotos_dir, list_images
from laudo.lau_file import PHOTOS_MARKER, LauFile


def _picture(path: Path, color: str, size: int = 20) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (size, size), color).save(path)
    return path


@pytest.fixture
def lau(tmp_path: Path) -> Path:
    for name, color in {"sala": "red", "porta": "blue", "local/quarto": "green"}.items():
        _picture(tmp_path / "caso" / "fotos" / f"{name}.png", color)
    (tmp_path / "caso" / "fotos" / "vazio").mkdir()
    store = LauFile(tmp_path / "caso" / "caso.lau")
    store.update({"a.md": "${sala}\n\nimage(sala)\nimage_group(local, 2)\n"})
    db.set_caption("sala", "A sala", store.path)
    return store.path


def _files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _entries(lau: Path) -> set[str]:
    with zipfile.ZipFile(lau) as zf:
        assert zf.testzip() is None
        return {n for n in zf.namelist() if n.startswith("fotos/")}


def test_import_and_export(lau: Path) -> None:
    outside = lau.parent / "fotos"
    before = _files(outside)
    assert not photos.photos_inside(lau) and fotos_dir(lau) == outside
    photos.import_photos(lau)
    assert photos.photos_inside(lau) and not outside.exists()
    assert _entries(lau) >= {"fotos/sala.png", "fotos/local/quarto.png", "fotos/vazio/"}
    inside = fotos_dir(lau)
    assert inside != outside and _files(inside) == before
    assert photos.list_groups(lau) == ["local", "vazio"]
    assert db.get_caption("sala", lau) == "A sala"
    with pytest.raises(LaudoError, match="já estão dentro"):
        photos.import_photos(lau)

    assert photos.export_photos(lau) is None
    assert _files(outside) == before and (outside / "vazio").is_dir()
    assert not photos.photos_inside(lau) and fotos_dir(lau) == outside and not _entries(lau)
    assert LauFile(lau).read_text("a.md") and db.get_caption("sala", lau) == "A sala"
    with pytest.raises(LaudoError, match="já estão na pasta"):
        photos.export_photos(lau)


def test_other_changes_keep_the_photos(lau: Path) -> None:
    photos.import_photos(lau)
    before = _files(fotos_dir(lau))
    LauFile(lau).update({"b.md": "novo"})
    db.set_caption("porta", "A porta", lau)
    # another process changes the file: the working copy follows
    assert _files(fotos_dir(lau)) == before and len(list_images(lau)) == 3
    assert all(not n.startswith("fotos/") for n in LauFile(lau)._read_zip())


def test_working_copy_follows_the_file(lau: Path, tmp_path: Path) -> None:
    photos.import_photos(lau)
    old = fotos_dir(lau) / "sala.png"
    data, stamp = old.read_bytes(), old.stat().st_mtime_ns
    other = tmp_path / "outro.lau"
    red = _picture(tmp_path / "nova.png", "yellow")
    with zipfile.ZipFile(lau) as src, zipfile.ZipFile(other, "w") as dest:
        for info in src.infolist():
            if info.filename == "fotos/porta.png":
                continue
            dest.writestr(info, red.read_bytes() if info.filename == "fotos/sala.png" else src.read(info))
    os.replace(other, lau)
    assert {p.name for p in list_images(lau)} == {"sala.png", "quarto.png"}
    assert old.read_bytes() == red.read_bytes() != data
    assert old.stat().st_mtime_ns != stamp  # same size and date: thumbnails must be remade anyway


def test_operations_are_saved_in_the_file(lau: Path, tmp_path: Path) -> None:
    other = LauFile(lau.with_name("outro.lau"))
    other.create()
    other.update({"b.md": "image(sala)"})
    photos.import_photos(lau)
    folder = fotos_dir(lau)
    undo = photos.rename_photos(lau, {folder / "sala.png": "nova"})
    assert "fotos/nova.png" in _entries(lau) and "fotos/sala.png" not in _entries(lau)
    assert "image(nova)" in (LauFile(lau).read_text("a.md") or "") and db.get_caption("nova", lau) == "A sala"
    assert other.read_text("b.md") == "image(sala)"  # it uses the folder, where nothing changed
    photos.rename_photos(lau, undo)
    photos.move_photos(lau, {folder / "sala.png": "anexo"})
    photos.rename_group(lau, "local", "casa")
    photos.create_group(lau, "novo")
    photos.delete_group(lau, "vazio")
    added = photos.add_photos(lau, [_picture(tmp_path / "IMG (1).png", "white"), _picture(tmp_path / "x" / "Porta.png", "black")], "novo")
    assert [p.stem for p in added] == ["IMG _1_", "Porta_2"]
    names = {n for n in _entries(lau) if not n.endswith("/")}
    assert names == {
        "fotos/anexo/sala.png", "fotos/porta.png", "fotos/casa/quarto.png", "fotos/novo/IMG _1_.png", "fotos/novo/Porta_2.png",
    }
    assert "fotos/vazio/" not in _entries(lau) and "image_group(casa, 2)" in (LauFile(lau).read_text("a.md") or "")

    data = (folder / "porta.png").read_bytes()
    trashed: list[bytes] = []
    photos.remove_photos(lau, [folder / "porta.png"], lambda p: bool(trashed.append(p.read_bytes()) or True))
    assert trashed == [data] and "fotos/porta.png" not in _entries(lau)
    with pytest.raises(LaudoError, match="lixeira"):
        photos.remove_photos(lau, [folder / "anexo" / "sala.png"], lambda _p: False)
    assert "fotos/anexo/sala.png" in _entries(lau) and not (lau.parent / ".laudo").exists()


def test_failure_keeps_file_and_copy(lau: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    photos.import_photos(lau)
    folder, data = fotos_dir(lau), lau.read_bytes()

    def fail(*_a: object, **_k: object) -> None:
        raise OSError("disco cheio")

    with monkeypatch.context() as m:
        m.setattr(LauFile, "_write_zip", fail)
        with pytest.raises(LaudoError, match="nada foi alterado"):
            photos.rename_photos(lau, {folder / "sala.png": "x"})
        with pytest.raises(LaudoError):
            photos.move_photos(lau, {folder / "sala.png": "y"})
        with pytest.raises(LaudoError):
            photos.add_photos(lau, [folder / "sala.png"])
        with pytest.raises(OSError):
            photos.create_group(lau, "z")
    assert lau.read_bytes() == data
    assert photos.list_groups(lau) == ["local", "vazio"]
    assert {p.name for p in list_images(lau)} == {"sala.png", "porta.png", "quarto.png"}


def test_export_does_not_mix_folders(lau: Path) -> None:
    outside = lau.parent / "fotos"
    before = _files(outside)
    other = LauFile(lau.with_name("outro.lau"))
    other.create()
    photos.import_photos(lau)
    assert _files(outside) == before and len(list_images(other.path)) == 3  # the other one still uses it
    photos.rename_photos(lau, {fotos_dir(lau) / "sala.png": "nova"})
    with pytest.raises(LaudoError, match="outro.lau"):
        photos.export_photos(lau)
    assert photos.photos_inside(lau) and _files(outside) == before
    # alone in the folder, the photos that are there are set aside
    other.path.unlink()
    old = photos.export_photos(lau)
    assert old is not None and old.name == "fotos-antigas" and _files(old) == before
    assert "nova.png" in _files(outside) and "sala.png" not in _files(outside)


def test_originals_stay_when_something_fails(lau: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = lau.parent / "fotos"
    before, data = _files(outside), lau.read_bytes()

    def fail(*_a: object, **_k: object) -> None:
        raise OSError("disco cheio")

    with monkeypatch.context() as m:
        m.setattr(LauFile, "_write_zip", fail)
        with pytest.raises(OSError):
            photos.import_photos(lau)
    assert _files(outside) == before and lau.read_bytes() == data and not photos.photos_inside(lau)

    with monkeypatch.context() as m:
        m.setattr("laudo.lau_file.file_crc", lambda _p: 1)
        with pytest.raises(LaudoError, match="Os originais foram mantidos"):
            photos.import_photos(lau)
    assert _files(outside) == before
    assert not photos.photos_inside(lau)  # still in the folder: nothing in two places

    photos.import_photos(lau)
    with monkeypatch.context() as m:
        m.setattr(photos.shutil, "copytree", fail)
        with pytest.raises(LaudoError, match="continuam no .lau"):
            photos.export_photos(lau)
    assert photos.photos_inside(lau) and not outside.exists() and len(list_images(lau)) == 3


def test_other_files_of_the_folder_stay(lau: Path) -> None:
    note = lau.parent / "fotos" / "local" / "notas.txt"
    note.write_text("x")
    photos.import_photos(lau)
    assert _files(lau.parent / "fotos") == {"local/notas.txt": b"x"}
    assert photos.export_photos(lau) is None
    assert set(_files(lau.parent / "fotos")) == {"local/notas.txt", "local/quarto.png", "sala.png", "porta.png"}


def test_file_zipped_by_hand(lau: Path, tmp_path: Path) -> None:
    target = tmp_path / "mao" / "mao.lau"
    target.parent.mkdir()
    with zipfile.ZipFile(target, "w") as zf:
        zf.writestr("caso/a.md", "image(sala)")
        zf.write(lau.parent / "fotos" / "sala.png", "caso/fotos/sala.png")
        zf.writestr("caso/fotos/../../fora.png", b"x")  # write() would normalize the name
    assert photos.photos_inside(target) and [p.name for p in list_images(target)] == ["sala.png"]
    assert not list(tmp_path.rglob("fora.png"))
    # with a fotos/ folder next to it, that is the one used; importing keeps what was in the file
    _picture(target.parent / "fotos" / "sala.png", "black", 30)
    assert not photos.photos_inside(target)
    LauFile(target).update({"b.md": "x"})
    assert "fotos/sala.png" in _entries(target)


def test_import_keeps_unused_photos_of_the_file(tmp_path: Path) -> None:
    target = tmp_path / "caso.lau"
    old, extra = _picture(tmp_path / "x" / "a.png", "red"), _picture(tmp_path / "x" / "b.png", "green")
    with zipfile.ZipFile(target, "w") as zf:
        zf.writestr("t.md", "x")
        zf.write(old, "fotos/a.png")
        zf.write(extra, "fotos/b.png")
    new = _picture(tmp_path / "fotos" / "a.png", "black", 30).read_bytes()
    photos.import_photos(target)
    assert {p.name for p in list_images(target)} == {"a.png", "b.png"}
    assert (fotos_dir(target) / "a.png").read_bytes() == new
    assert LauFile(target).read_state("laudo/conflitos/") == {"fotos/a.png": old.read_bytes()}


def test_project_without_photos(tmp_path: Path) -> None:
    project = tmp_path / "caso.lau"
    photos.import_photos(project)
    assert photos.photos_inside(project) and captions.list_photos(project) == []
    photos.add_photos(project, [_picture(tmp_path / "sala.png", "red")], "local")
    assert [(p.name, p.group) for p in captions.list_photos(project)] == [("sala", "local")]
    LauFile(project).update({"laudo.md": "image(sala)"})
    photos.export_photos(project)
    assert not photos.photos_inside(project) and (tmp_path / "fotos" / "local" / "sala.png").is_file()


def test_old_photo_dates(lau: Path) -> None:
    os.utime(lau.parent / "fotos" / "sala.png", (0, 0))  # zip has no dates before 1980
    photos.import_photos(lau)
    assert LauFile(lau)._read_zip()[PHOTOS_MARKER]
    assert len(list_images(lau)) == 3


def test_image_editor(lau: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from laudo.gui import image_editor

    app = QApplication.instance() or QApplication([])
    assert app is not None
    trashed: list[str] = []

    def trash(path: Path) -> bool:
        trashed.append(path.name)
        path.unlink()
        return True

    monkeypatch.setattr(image_editor, "_to_trash", trash)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    messages: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: messages.append(a[2]))
    editor = image_editor.ImageEditor(lau)
    editor.show()
    assert "pasta" in editor.place_btn.text()
    next(c for c in editor.cards if c.name == "sala").caption_edit.setText("não salva")
    monkeypatch.setattr(QMessageBox, "exec", lambda _self: QMessageBox.StandardButton.Cancel)
    editor._on_place(True)
    assert "pasta" in editor.place_btn.text() and editor._folder_action.isChecked()
    monkeypatch.setattr(QMessageBox, "exec", lambda _self: QMessageBox.StandardButton.Ok)
    editor._on_place(True)
    assert editor._inside_action.isChecked() and not editor._folder_action.isChecked()
    assert "dentro" in editor.place_btn.text() and editor.modified_names() == ["sala"]
    assert not trashed and not (lau.parent / "fotos").exists()
    editor.add_files([_picture(tmp_path / "nova.png", "white")])
    for card in editor.cards:
        card.checkbox.setChecked(card.name == "porta")
    editor._on_delete()
    assert sorted(c.name for c in editor.cards) == ["nova", "quarto", "sala"] and editor.modified_names() == ["sala"]
    assert trashed == ["porta.png"]
    editor._on_place(False)
    assert not photos.photos_inside(lau) and not messages
    assert editor.save_changes() == ["sala"] and db.get_caption("sala", lau) == "não salva"
    editor.close()


def test_photos_are_inside_by_default(tmp_path: Path) -> None:
    picture = _picture(tmp_path / "x" / "sala.png", "red")
    new = LauFile(tmp_path / "caso" / "novo.lau")
    new.folder.mkdir()
    new.create()
    assert photos.photos_inside(new.path) and list_images(new.path) == []
    photos.add_photos(new.path, [picture], "local")
    assert _entries(new.path) >= {"fotos/local/sala.png"} and not (new.folder / "fotos").exists()
    # they stay the ones of the laudo when a fotos/ folder appears
    _picture(new.folder / "fotos" / "outra.png", "blue")
    assert [p.name for p in list_images(new.path)] == ["sala.png"]

    # the .lau file does not exist yet
    project = tmp_path / "x" / "novo.lau"
    photos.add_photos(project, [picture])
    assert photos.photos_inside(project) and "fotos/sala.png" in _entries(project)


def test_existing_folder_is_still_used(tmp_path: Path) -> None:
    _picture(tmp_path / "fotos" / "sala.png", "red")
    store = LauFile(tmp_path / "caso.lau")
    store.create()
    assert not photos.photos_inside(store.path) and [p.name for p in list_images(store.path)] == ["sala.png"]
    photos.add_photos(store.path, [_picture(tmp_path / "porta.png", "blue")])
    assert (tmp_path / "fotos" / "porta.png").is_file() and not _entries(store.path)


def test_empty_laudo_can_use_the_folder(tmp_path: Path) -> None:
    store = LauFile(tmp_path / "caso.lau")
    store.create()
    assert photos.export_photos(store.path) is None
    assert not photos.photos_inside(store.path) and (tmp_path / "fotos").is_dir()


def test_gui_new_laudo_keeps_folder_when_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from laudo.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    assert app is not None
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.No)
    window = MainWindow()
    try:
        store = LauFile(tmp_path / "caso.lau")
        store.create()
        window._offer_photos(store.path)
        assert asked == []  # nothing to move
        _picture(tmp_path / "fotos" / "sala.png", "red")
        window._offer_photos(store.path)
        assert len(asked) == 1 and not photos.photos_inside(store.path)
        LauFile(tmp_path / "outro.lau").create()
        window._offer_photos(store.path)
        assert "outro.lau" in asked[-1] and (tmp_path / "fotos" / "sala.png").is_file()
    finally:
        window.agent_api.stop()
        window.close()
