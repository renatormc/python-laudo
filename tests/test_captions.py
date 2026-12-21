from pathlib import Path

import pytest
from PIL import Image

from laudo import captions, db
from laudo.captions import CaptionUpdate
from laudo.errors import ImageNotFoundError, LaudoError


@pytest.fixture
def photos_project(sample_project: Path) -> Path:
    sub = sample_project / "fotos" / "externo"
    sub.mkdir()
    Image.new("RGB", (20, 20)).save(sub / "fachada.jpg")
    return sample_project


def test_list_photos(photos_project: Path) -> None:
    db.set_pic_infos([("logo", db.PicInfo("Logotipo", "Figura"))], photos_project)
    photos = captions.list_photos(photos_project)
    assert [(p.name, p.group) for p in photos] == [("logo", ""), ("photo", ""), ("fachada", "externo")]
    assert photos[0].caption == "Logotipo" and photos[0].label == "Figura"
    assert photos[1].label == db.DEFAULT_LABEL and photos[1].caption == ""
    assert [p.name for p in captions.list_photos(photos_project, "externo")] == ["fachada"]


def test_set_captions(photos_project: Path) -> None:
    updated = captions.set_captions(photos_project, [
        ("logo.png", CaptionUpdate("  Linha 1\nLinha 2 ")),
        ("photo", CaptionUpdate(label="Imagem")),
        ("fachada", CaptionUpdate("Fachada", "Figura")),
    ])
    assert [(p.name, p.caption, p.label) for p in updated] == [
        ("logo", "Linha 1 Linha 2", "Foto"), ("photo", "", "Imagem"), ("fachada", "Fachada", "Figura"),
    ]
    # the default label is stored empty, and the caption is kept
    captions.set_captions(photos_project, [("fachada", CaptionUpdate(label="Foto"))])
    assert db.get_pic_infos(photos_project)["fachada"] == db.PicInfo("Fachada", "")


def test_set_captions_validates_before_writing(photos_project: Path) -> None:
    with pytest.raises(ImageNotFoundError, match="inexistente"):
        captions.set_captions(photos_project, [("logo", CaptionUpdate("x")), ("inexistente", CaptionUpdate("y"))])
    with pytest.raises(ImageNotFoundError):
        captions.set_captions(photos_project, [("logo.jpg", CaptionUpdate("extensão errada"))])
    with pytest.raises(LaudoError, match="caption e/ou label"):
        captions.set_captions(photos_project, [("logo", CaptionUpdate())])
    assert db.get_pic_infos(photos_project) == {}


def test_no_photos(tmp_path: Path) -> None:
    assert captions.list_photos(tmp_path) == []
    with pytest.raises(ImageNotFoundError, match="não tem nenhuma foto"):
        captions.set_captions(tmp_path, [("x", CaptionUpdate("y"))])
