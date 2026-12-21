import os
from pathlib import Path

import pytest
from PIL import Image

from laudo import captions, db, photos
from laudo.errors import LaudoError
from laudo.images import thumbnail_for
from laudo.lau_file import LauFile


@pytest.fixture
def lau(tmp_path: Path) -> Path:
    for name, color in {"sala": "red", "porta": "blue", "local/quarto": "green"}.items():
        path = tmp_path / "fotos" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (20, 20), color).save(path)
    store = LauFile(tmp_path / "caso.lau")
    store.update({"a.md": (
        "Foto ${sala} e ${Foto|sala}, ${Tabela|sala}, ${porta}.\n\n  image( sala )\nimage(salao)\n"
        "image_group(local, 2)\nimage_group(localidade, 2)\na sala (image) sala\n"
    )})
    db.set_pic_infos([("sala", db.PicInfo("A sala")), ("porta", db.PicInfo("A porta", "Figura"))], store.path)
    return store.path


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _foto(lau: Path, name: str) -> Path:
    return lau.parent / "fotos" / f"{name}.png"


def _color(lau: Path, name: str) -> object:
    with Image.open(_foto(lau, name)) as img:
        return img.getpixel((0, 0))


def test_rename_updates_captions_and_references(lau: Path) -> None:
    before = LauFile(lau).read_text("a.md")
    undo = photos.rename_photos(lau, {_foto(lau, "sala"): "foto 01", _foto(lau, "local/quarto"): "foto 02"})
    assert LauFile(lau).read_text("a.md") == (
        "Foto ${foto 01} e ${Foto|foto 01}, ${Tabela|sala}, ${porta}.\n\n  image( foto 01 )\nimage(salao)\n"
        "image_group(local, 2)\nimage_group(localidade, 2)\na sala (image) sala\n"
    )
    assert {p.name: (p.group, p.caption) for p in captions.list_photos(lau)} == {
        "foto 01": ("", "A sala"), "porta": ("", "A porta"), "foto 02": ("local", ""),
    }
    assert "sala" not in db.get_pic_infos(lau)
    photos.rename_photos(lau, undo)
    assert LauFile(lau).read_text("a.md") == before
    assert db.get_caption("sala", lau) == "A sala"


def test_swapping_names(lau: Path) -> None:
    sala, porta = _foto(lau, "sala"), _foto(lau, "porta")
    with Image.open(thumbnail_for(sala, lau)) as img:
        old = img.convert("RGB").getpixel((5, 5))
    photos.rename_photos(lau, {sala: "porta", porta: "sala"})
    assert _color(lau, "sala") == (0, 0, 255) and _color(lau, "porta") == (255, 0, 0)
    assert db.get_pic_infos(lau) == {"porta": db.PicInfo("A sala"), "sala": db.PicInfo("A porta", "Figura")}
    assert "${porta} e ${Foto|porta}, ${Tabela|sala}, ${sala}." in (LauFile(lau).read_text("a.md") or "")
    with Image.open(thumbnail_for(sala, lau)) as img:  # not the cached copy of the other photo
        assert img.convert("RGB").getpixel((5, 5)) != old


def test_every_lau_file_of_the_folder_follows(lau: Path) -> None:
    other = LauFile(lau.with_name("outro.lau"))
    other.create()
    other.update({"b.md": "image(sala)"})
    db.set_caption("sala", "Outra legenda", other.path)
    photos.rename_photos(lau, {_foto(lau, "sala"): "nova"})
    assert other.read_text("b.md") == "image(nova)" and db.get_captions(other.path) == {"nova": "Outra legenda"}


def test_same_name_in_two_groups_can_be_fixed(lau: Path) -> None:
    (lau.parent / "fotos" / "local" / "sala.png").write_bytes(_foto(lau, "sala").read_bytes())
    photos.rename_photos(lau, {_foto(lau, "local/sala"): "sala2"})
    assert db.get_caption("sala", lau) == db.get_caption("sala2", lau) == "A sala"
    assert "${sala}" in (LauFile(lau).read_text("a.md") or "")  # still the other photo


@pytest.mark.parametrize("name", ["", "a/b", "a,b", "a(1)", "a|b", ".a", "a}", "Porta", "quarto"])
def test_rename_refuses_bad_names(lau: Path, name: str) -> None:
    with pytest.raises(LaudoError):
        photos.rename_photos(lau, {_foto(lau, "sala"): name})
    assert _foto(lau, "sala").is_file()


def test_failure_puts_everything_back(lau: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(LauFile, "update", fail)
    with pytest.raises(LaudoError, match="nada foi alterado.*disco cheio"):
        photos.rename_photos(lau, {_foto(lau, "sala"): "x", _foto(lau, "porta"): "y"})
    names = sorted(p.name for p in (lau.parent / "fotos").iterdir())
    assert names == ["local", "porta.png", "sala.png"]


def test_move_between_groups(lau: Path) -> None:
    undo = photos.move_photos(lau, {_foto(lau, "sala"): "novo/dentro", _foto(lau, "local/quarto"): ""})
    assert {p.name: p.group for p in captions.list_photos(lau)} == {"sala": "novo/dentro", "porta": "", "quarto": ""}
    assert db.get_caption("sala", lau) == "A sala"
    assert photos.list_groups(lau) == ["local", "novo", "novo/dentro"]  # "local" is empty now
    photos.move_photos(lau, undo)
    assert _foto(lau, "sala").is_file() and _foto(lau, "local/quarto").is_file()
    _foto(lau, "local/sala").write_bytes(b"x")
    with pytest.raises(LaudoError, match="Já existe sala.png"):
        photos.move_photos(lau, {_foto(lau, "sala"): "local"})
    with pytest.raises(LaudoError):
        photos.move_photos(lau, {_foto(lau, "sala"): "../fora"})


def test_groups(lau: Path) -> None:
    photos.create_group(lau, "anexo")
    with pytest.raises(LaudoError, match="Já existe"):
        photos.create_group(lau, "anexo")
    with pytest.raises(LaudoError, match="Já existe"):
        photos.rename_group(lau, "local", "anexo")
    with pytest.raises(LaudoError, match="não está vazio"):
        photos.delete_group(lau, "local")
    photos.delete_group(lau, "anexo")
    photos.rename_group(lau, "local", "casa/dentro")
    assert _foto(lau, "casa/dentro/quarto").is_file()
    text = LauFile(lau).read_text("a.md") or ""
    assert "image_group(casa/dentro, 2)" in text and "image_group(localidade, 2)" in text


def test_image_editor(lau: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from laudo.gui.image_editor import ImageEditor, _RenameDialog

    allowed = [True]
    editor = ImageEditor(lau, before_change=lambda: allowed[0])
    editor.show()

    def names() -> dict[str, str]:
        return {c.name: c.group for c in editor.cards}

    def select(*wanted: str) -> None:
        for card in editor.cards:
            card.checkbox.setChecked(card.name in wanted)

    assert not editor.rename_btn.isEnabled() and not editor.undo_btn.isEnabled()
    select("sala", "porta")
    editor.cards[0].caption_edit.setText("não salva")
    first = editor.cards[0].name
    dialog = _RenameDialog(lau, [c.path for c in editor.selected()])
    assert list(dialog.names().values()) == ["foto_01", "foto_02"]
    dialog.pattern_edit.setText("{nome}_{n}")
    dialog.find_edit.setText("a")
    dialog.replace_edit.setText("{n}")
    dialog.digits_spin.setValue(1)
    assert list(dialog.names().values())[0].endswith("_1") and "{n}" in list(dialog.names().values())[0]
    assert dialog.error_label.text()  # braces are not allowed
    dialog.replace_edit.setText("e")
    assert dialog.names() == {_foto(lau, "porta"): "porte_1", _foto(lau, "sala"): "sele_2"}

    allowed[0] = False
    editor.rename(dialog.names())
    assert set(names()) == {"sala", "porta", "quarto"}
    allowed[0] = True
    editor.rename(dialog.names())
    assert names() == {"porte_1": "", "sele_2": "", "quarto": "local"}
    assert [c.name for c in editor.selected()] == ["porte_1", "sele_2"]  # ready to be moved
    renamed = {"porta": "porte_1", "sala": "sele_2", "quarto": "quarto"}[first]
    assert editor.modified_names() == [renamed]  # the caption typed is kept, and still not saved

    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("anexo", True))
    editor._on_move_to_new_group()
    assert names() == {"porte_1": "anexo", "sele_2": "anexo", "quarto": "local"}
    editor._on_undo()
    editor._on_undo()
    assert names() == {"sala": "", "porta": "", "quarto": "local"} and not editor.undo_btn.isEnabled()
    assert editor.modified_names() == [first]
    assert editor.save_changes() == [first] and db.get_caption(first, lau) == "não salva"

    # photos hidden by the filter are never changed
    select("sala", "quarto")
    editor.filter_edit.setText("quarto")
    editor.move_selected("anexo")
    assert names() == {"sala": "", "porta": "", "quarto": "anexo"}
    errors: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: errors.append(a[2]))
    editor.rename({_foto(lau, "anexo/quarto"): "sala"})
    assert "Já existe outra foto" in errors[0] and names()["quarto"] == "anexo"
    editor.close()
