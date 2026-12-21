from pathlib import Path

import pytest
from PIL import Image
from docx import Document

from laudo.lau_file import LauFile


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep tests (and CLI subprocesses) away from the real ~/.config/laudo/config.json."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("LAUDOS_TEMPLATES_FOLDER", raising=False)
    return home


@pytest.fixture
def template_path(tmp_path: Path) -> Path:
    path = tmp_path / "template.docx"
    doc = Document()
    
    doc.save(str(path))
    return path


@pytest.fixture
def sample_project(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()

    doc = Document()
    doc.save(str(folder / "template.docx"))  # packed with the texts below

    LauFile(folder).update({
        "intro.md": "# Introduction\nHello world.",
        "chapter 1.md": "## Chapter One\nContent here.",
        "context.txt": "author = John Doe\ntitle = My Doc\n",
    })

    fotos = folder / "fotos"
    fotos.mkdir()
    Image.new("RGB", (100, 100)).save(str(fotos / "logo.png"))
    Image.new("RGB", (200, 150)).save(str(fotos / "photo.jpg"))

    return folder
