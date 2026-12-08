import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

import laudo
from laudo import CaptionUpdate, ImageNotFoundError, LaudoError, Project, captions, db


@pytest.fixture
def photos_project(sample_project: Path) -> Path:
    sub = sample_project / "fotos" / "externo"
    sub.mkdir()
    Image.new("RGB", (20, 20)).save(sub / "fachada.jpg")
    return sample_project


def test_list_photos_and_groups(photos_project: Path) -> None:
    db.set_pic_infos([("logo", db.PicInfo("Logotipo", "Figura"))], photos_project)
    photos = captions.list_photos(photos_project)
    assert [(p.name, p.group) for p in photos] == [("logo", ""), ("photo", ""), ("fachada", "externo")]
    assert photos[0].caption == "Logotipo" and photos[0].label == "Figura"
    assert photos[1].label == captions.DEFAULT_LABEL and not photos[1].has_caption
    assert captions.list_groups(photos_project) == ["", "externo"]
    assert [p.name for p in captions.list_photos(photos_project, "externo")] == ["fachada"]
    assert photos[2].to_dict()["path"].endswith("fachada.jpg")


def test_set_caption_keeps_label_and_normalizes(photos_project: Path) -> None:
    captions.set_caption(photos_project, "logo", label="Figura")
    photo = captions.set_caption(photos_project, "logo.png", "  Linha 1\nLinha 2 ")
    assert photo.name == "logo" and photo.caption == "Linha 1 Linha 2" and photo.label == "Figura"
    assert captions.get_caption(photos_project, "logo") == "Linha 1 Linha 2"
    # the default label is stored empty
    captions.set_caption(photos_project, "logo", label="Foto")
    assert db.get_pic_infos(photos_project)["logo"].label == ""
    assert captions.clear_caption(photos_project, "logo").caption == ""


def test_set_captions_batch_formats(photos_project: Path) -> None:
    updated = captions.set_captions(
        photos_project,
        {
            "logo": "Logo",
            "photo": {"label": "Imagem"},
            "fachada": CaptionUpdate("Fachada", "Figura"),
        },
    )
    assert [(p.name, p.caption, p.label) for p in updated] == [
        ("logo", "Logo", "Foto"),
        ("photo", "", "Imagem"),
        ("fachada", "Fachada", "Figura"),
    ]
    assert [p.name for p in captions.missing_captions(photos_project)] == ["photo"]
    exported = captions.export_captions(photos_project)
    assert exported["fachada"] == {"caption": "Fachada", "label": "Figura"}
    # export output is accepted back
    captions.set_captions(photos_project, exported)
    assert captions.export_captions(photos_project) == exported


def test_set_captions_validates_before_writing(photos_project: Path) -> None:
    with pytest.raises(ImageNotFoundError, match="inexistente"):
        captions.set_captions(photos_project, {"logo": "x", "inexistente": "y"})
    assert db.get_pic_infos(photos_project) == {}
    with pytest.raises(ImageNotFoundError):
        captions.set_caption(photos_project, "logo.jpg", "extensão errada")
    with pytest.raises(LaudoError, match="caption e/ou label"):
        captions.set_caption(photos_project, "logo")
    with pytest.raises(LaudoError, match="inválida"):
        captions.set_captions(photos_project, {"logo": {"legenda": "x"}})
    with pytest.raises(LaudoError, match="Pasta não encontrada"):
        captions.list_photos(photos_project / "nada")


def test_no_photos(tmp_path: Path) -> None:
    assert captions.list_photos(tmp_path) == []
    with pytest.raises(ImageNotFoundError, match="não contém imagens"):
        captions.get_photo(tmp_path, "x")


def test_project_facade(photos_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # works without chdir into the project
    proj = Project(photos_project)
    assert proj.variables() == {"author": "John Doe", "title": "My Doc"}
    proj.update_variables(title="Novo")
    assert proj.variables()["title"] == "Novo"
    assert set(proj.texts()) == {"intro", "chapter_1"}
    assert proj.read_text("intro.md").startswith("# Introduction")
    proj.write_text("conclusao", "Fim.")
    assert proj.read_text("conclusao") == "Fim."
    with pytest.raises(LaudoError):
        proj.write_text("pics", "nome reservado")

    proj.set_caption("logo", "Logo da empresa")
    assert proj.photo("logo").caption == "Logo da empresa"
    assert proj.caption("logo") == "Logo da empresa"
    assert proj.groups() == ["", "externo"]
    assert {p.name for p in proj.missing_captions()} == {"photo", "fachada"}
    ctx = proj.context()
    assert ctx["pics"].get("logo")["caption"] == "Logo da empresa"  # type: ignore[attr-defined]

    out = proj.generate()
    assert out == photos_project / "laudo.docx" and out.is_file()
    custom = proj.generate(tmp_path / "saida.docx", pos_edit=True)
    final = proj.compile(custom, tmp_path / "saida-final.docx")
    assert final.is_file()

    with pytest.raises(LaudoError):
        Project(tmp_path / "nada")


def test_top_level_api(sample_project: Path, tmp_path: Path) -> None:
    out = laudo.convert(sample_project, tmp_path / "out.docx", pos_edit=True)
    assert out.is_file()
    assert laudo.compile_document(out, tmp_path / "final.docx").is_file()
    assert isinstance(laudo.__version__, str)
    for name in laudo.__all__:
        assert hasattr(laudo, name)


def test_import_does_not_load_gui() -> None:
    code = "import sys, laudo; sys.exit(1 if any(m.startswith('PySide6') for m in sys.modules) else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_explicit_config_ignores_user_file(sample_project: Path, tmp_path: Path) -> None:
    from docx import Document

    from laudo import Config
    from laudo.config import save_config

    shared = tmp_path / "modelos"
    (shared / "pericia").mkdir(parents=True)
    Document().save(str(shared / "pericia" / "template.docx"))
    (sample_project / "template.docx").unlink()
    (sample_project / ".laudo").mkdir(exist_ok=True)
    (sample_project / ".laudo" / ".template").write_text("pericia", encoding="utf-8")
    save_config(Config(templates_folder=str(tmp_path / "outra"), output_name="errado"))

    proj = Project(sample_project, config=Config(templates_folder=str(shared), output_name="caso-{pasta}"))
    assert proj.template_path() == shared / "pericia" / "template.docx"
    assert proj.generate() == sample_project / "caso-project.docx"
    assert laudo.convert(sample_project, tmp_path / "a.docx", config=Config(templates_folder=str(shared))).is_file()
    with pytest.raises(laudo.TemplateNotFoundError):
        laudo.convert(sample_project, tmp_path / "b.docx")  # user file points elsewhere


def test_gui_missing_message() -> None:
    code = (
        "import sys; sys.modules['PySide6'] = None; sys.argv = ['laudo', 'gui']\n"
        "from laudo.__main__ import main; main()"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 1 and "laudo[gui]" in result.stderr


@pytest.mark.skipif(
    __import__("shutil").which("libreoffice") is None and __import__("shutil").which("soffice") is None,
    reason="LibreOffice not installed",
)
def test_concurrent_pdf_cli_path(sample_project: Path, tmp_path: Path) -> None:
    """PDF export used by the CLI/GUI (not part of the library API)."""
    from concurrent.futures import ThreadPoolExecutor

    from laudo.core import gen_laudo

    (sample_project / "laudo.docx").write_bytes(b"keep")  # must not be clobbered by pdf generation
    outputs = [tmp_path / f"saida{i}.pdf" for i in range(3)]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda out: gen_laudo(sample_project, out), outputs))
    assert results == outputs
    assert all(out.read_bytes().startswith(b"%PDF") for out in outputs)
    assert (sample_project / "laudo.docx").read_bytes() == b"keep"


def test_library_rejects_pdf(sample_project: Path, tmp_path: Path) -> None:
    with pytest.raises(LaudoError, match="apenas .docx"):
        laudo.convert(sample_project, tmp_path / "out.pdf")
    with pytest.raises(LaudoError, match="apenas .docx"):
        laudo.compile_document(tmp_path / "x.docx", tmp_path / "x.pdf")
    assert not hasattr(laudo, "LibreOfficeNotFoundError")
    with pytest.raises(TypeError):
        Project(sample_project).generate(pdf=True)  # type: ignore[call-arg]
