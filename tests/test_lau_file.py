import io
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from docx import Document

from laudo import LaudoError, Project, convert, db
from laudo.lau_file import CAPTIONS_ENTRY, CONFLICTS_PREFIX, OLD_FILES_PREFIX, LauFile
from laudo.core import _build_context
from laudo.globals.table_func import find_tables_file
from laudo.project_files import read_template_name, save_project_as_model
from laudo.config import Config, save_config
from laudo.template import get_template


def test_update_keeps_other_entries(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "caso.lau", "w") as zf:
        zf.writestr("introdução.md", "olá\r\nmundo")
        zf.writestr("context.txt", "a = 1\n")
        zf.writestr("anexos/leia.md", "não é um texto do laudo")
    store = LauFile(tmp_path)
    assert store.names() == ["introdução.md", "variaveis.json"]
    assert store.read_text("introdução.md") == "olá\nmundo"

    store.update({"b.md": "novo", "context.txt": None})
    assert store.names() == ["b.md", "introdução.md"]
    with zipfile.ZipFile(store.path) as zf:
        assert zf.testzip() is None
        assert "anexos/leia.md" in zf.namelist()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["caso.lau"]  # no temp file left
    with pytest.raises(LaudoError, match="Nome inválido"):
        store.update({"../fora.md": "x"})


@pytest.mark.parametrize("sub", ["", "context"])
def test_older_project_is_read_and_packed_on_first_write(tmp_path: Path, sub: str) -> None:
    ctx = tmp_path / sub
    ctx.mkdir(exist_ok=True)
    (ctx / "context.txt").write_text("nome = Ana\n", encoding="utf-8")
    (ctx / "a.md").write_text("Olá {{ nome }}", encoding="utf-8")
    (ctx / "dados.json").write_text("[1]", encoding="utf-8")
    assert _build_context(tmp_path).ctx["a"] == "Olá Ana"
    assert not list(tmp_path.glob("*.lau"))  # reading changes nothing

    Project(tmp_path).write_text("b", "B")
    assert LauFile(tmp_path).names() == ["a.md", "b.md", "dados.json", "variaveis.json"]
    assert not (ctx / "a.md").exists() and not (ctx / "dados.json").exists()
    assert list(LauFile(tmp_path).read_state(OLD_FILES_PREFIX)) == ["context.txt"]  # the others are entries
    context = _build_context(tmp_path).ctx
    assert context["a"] == "Olá Ana" and context["b"] == "B" and context["dados"] == [1]


def test_zip_wins_over_loose_files_until_packed(tmp_path: Path) -> None:
    store = LauFile(tmp_path)
    store.update({"a.md": "zip", "b.md": "b"})
    (tmp_path / "a.md").write_text("solto", encoding="utf-8")
    assert store.read_text("a.md") == "zip"
    for expected in ("a.md", "No loose"):
        result = subprocess.run(
            [sys.executable, "-m", "laudo", "pack", "--dir", str(tmp_path)], capture_output=True, text=True
        )
        assert result.returncode == 0 and expected in result.stdout
    assert store.read_texts() == {"a.md": "solto", "b.md": "b"}
    assert not (tmp_path / "a.md").exists()


def test_unreadable_zip_is_reported_and_not_overwritten(tmp_path: Path) -> None:
    (tmp_path / "caso.lau").write_bytes(b"isto nao e um zip")
    with pytest.raises(LaudoError, match="caso.lau"):
        _build_context(tmp_path)
    with pytest.raises(LaudoError, match="caso.lau"):
        Project(tmp_path).update_variables(a="1")
    assert (tmp_path / "caso.lau").read_bytes() == b"isto nao e um zip"


def test_text_not_in_utf8(tmp_path: Path) -> None:
    LauFile(tmp_path).update({"a.md": "ação".encode("latin-1")})
    with pytest.raises(LaudoError, match="'a' não está em UTF-8"):
        _build_context(tmp_path)


def _docx(text: str) -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _first_paragraph(path: Path) -> str:
    return Document(str(path)).paragraphs[0].text


def test_documents_are_packed_and_used_from_the_zip(tmp_path: Path) -> None:
    (tmp_path / "context").mkdir()
    (tmp_path / "template.docx").write_bytes(_docx("Olá {{ nome }}"))
    (tmp_path / "context" / "tabelas.docx").write_bytes(_docx("tabelas"))
    (tmp_path / "capa.docx").write_bytes(_docx("capa"))
    assert get_template("template", tmp_path) == tmp_path / "template.docx"  # older project

    proj = Project(tmp_path)
    proj.update_variables(nome="Ana")
    with zipfile.ZipFile(proj.path) as zf:
        assert sorted(zf.namelist()) == ["tabelas.docx", "template.docx", "variaveis.json"]
    assert not (tmp_path / "template.docx").exists() and not (tmp_path / "context" / "tabelas.docx").exists()
    assert (tmp_path / "capa.docx").is_file()  # other documents stay
    assert LauFile(tmp_path).names() == ["variaveis.json"]
    assert _first_paragraph(proj.generate()) == "Olá Ana"
    tables = find_tables_file(tmp_path)
    assert tables is not None and tmp_path not in tables.parents
    assert not (tmp_path / ".laudo").exists()


def test_edited_document_goes_back_to_the_zip(tmp_path: Path) -> None:
    store = LauFile(tmp_path)
    store.update({"template.docx": _docx("v1")})
    copy = store.editable_document("template.docx")
    assert copy is not None and _first_paragraph(copy) == "v1"

    copy.write_bytes(b"PK metade")  # half saved: ignored
    assert store.sync_documents().updated == []
    copy.unlink()  # editors replace the file: the zip entry must survive
    assert store.sync_documents().updated == []
    copy.write_bytes(_docx("v2"))
    assert store.sync_documents().updated == ["template.docx"]
    assert store.sync_documents().updated == []
    assert _first_paragraph(Project(tmp_path).generate()) == "v2"

    store.update({"template.docx": _docx("v3")})  # changed in the zip: the copy follows
    assert _first_paragraph(get_template("template", tmp_path)) == "v3"

    copy.write_bytes(_docx("editado"))
    outro = _docx("outro")
    store.update({"template.docx": outro})
    result = store.sync_documents()
    assert result.conflicts == ["template.docx"]
    assert _first_paragraph(get_template("template", tmp_path)) == "editado"
    assert store.read_state(CONFLICTS_PREFIX) == {"template.docx": outro}

    lock = copy.with_name("~$mplate.docx")
    lock.write_bytes(b"")
    store.close_documents()
    assert copy.is_file()  # still open in Word
    lock.unlink()
    copy.write_bytes(_docx("final"))
    store.close_documents()
    assert not (tmp_path / ".laudo").exists()
    assert _first_paragraph(get_template("template", tmp_path)) == "final"


@pytest.mark.parametrize("lock", ["~$mplate.docx", ".~lock.template.docx#"])
def test_document_open_in_word_is_not_moved(tmp_path: Path, lock: str) -> None:
    (tmp_path / "template.docx").write_bytes(_docx("aberto"))
    (tmp_path / lock).write_bytes(b"")
    store = LauFile(tmp_path)
    store.update({"a.md": "x"})
    assert store.editable_document("template.docx") == tmp_path / "template.docx"
    (tmp_path / lock).unlink()
    assert store.editable_document("template.docx") == LauFile(tmp_path).documents_dir / "template.docx"
    assert not (tmp_path / "template.docx").exists() and store.names() == ["a.md"]


def test_shared_model_keeps_its_template_loose(tmp_path: Path) -> None:
    model = tmp_path / "modelos" / "local"
    model.mkdir(parents=True)
    (model / "template.docx").write_bytes(_docx("modelo"))
    save_config(Config(templates_folder=str(tmp_path / "modelos")))
    project = tmp_path / "caso"
    project.mkdir()
    LauFile(project).update({"a.md": "x", "template.docx": _docx("do caso")})
    assert save_project_as_model(project, "local") == ["a.md"]
    assert _first_paragraph(model / "template.docx") == "modelo"
    assert LauFile(model).names() == ["a.md"]


def test_lau_has_everything_but_the_photos(tmp_path: Path) -> None:
    """A .lau moved with fotos/ to another place gives the same document, captions included."""
    from PIL import Image

    origin, dest = tmp_path / "origem", tmp_path / "destino"
    for folder in (origin, dest):
        (folder / "fotos").mkdir(parents=True)
        Image.new("RGB", (10, 10)).save(folder / "fotos" / "sala.png")
    proj = Project(origin / "caso 1.lau")
    proj.set_template(_template(tmp_path, "{{ nome }}: {{ pics.get('sala').caption }} {{ dados[0] }}"))
    proj.update_variables(nome="Ana")
    proj.set_caption("sala", "Vista da sala")
    LauFile(proj.path).update({"dados.json": "[7]"})
    assert not (origin / ".laudo" / "pics.sqlite").exists()

    (dest / "outro nome.lau").write_bytes(proj.path.read_bytes())
    assert _first_paragraph(Project(dest / "outro nome.lau").generate()) == "Ana: Vista da sala 7"
    assert Project(dest).path == dest / "outro nome.lau"


def _template(folder: Path, text: str) -> Path:
    path = folder / "modelo.docx"
    path.write_bytes(_docx(text))
    return path


def test_several_lau_files_in_a_folder(tmp_path: Path) -> None:
    (tmp_path / "template.docx").write_bytes(_docx("{{ x }}"))
    a, b = LauFile(tmp_path / "a.lau"), LauFile(tmp_path / "b.lau")
    a.create()
    b.create()
    a.update({"context.txt": "x = A\n"})
    b.update({"context.txt": "x = B\n"})
    with pytest.raises(LaudoError, match="a.lau, b.lau"):
        Project(tmp_path)
    with pytest.raises(LaudoError, match="a.lau, b.lau"):
        convert(tmp_path, tmp_path / "x.docx")
    config = Config(output_name="{arquivo}")
    outs = [Project(lau.path, config=config).generate() for lau in (a, b)]
    assert [(o.name, _first_paragraph(o)) for o in outs] == [("a.docx", "A"), ("b.docx", "B")]
    # the loose template is shared: taking it into one file must not remove it from the other
    a.editable_document("template.docx")
    assert (tmp_path / "template.docx").is_file()
    assert a.documents_dir != b.documents_dir

    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", str(b.path), "--output", str(tmp_path / "cli.docx")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert _first_paragraph(tmp_path / "cli.docx") == "B"
    with pytest.raises(LaudoError, match="não encontrado"):
        convert(tmp_path / "c.lau", tmp_path / "x.docx")  # typo in the name


def test_older_project_brings_captions_and_model(tmp_path: Path) -> None:
    import sqlite3

    state = tmp_path / ".laudo"
    state.mkdir()
    conn = sqlite3.connect(state / "pics.sqlite")
    conn.execute("CREATE TABLE pics (filename TEXT PRIMARY KEY, caption TEXT, label TEXT)")
    conn.execute("INSERT INTO pics VALUES ('sala', 'Sala', 'Figura')")
    conn.commit()
    conn.close()
    (state / ".template").write_text("pericia\n", encoding="utf-8")
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "pack", "--dir", str(tmp_path)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert not state.exists()
    assert db.get_pic_infos(tmp_path) == {"sala": db.PicInfo("Sala", "Figura")}
    assert read_template_name(tmp_path) == "pericia"
    assert LauFile(tmp_path).read_internal(CAPTIONS_ENTRY) is not None


def test_folder_with_context_zip_is_an_older_project(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "context.zip", "w") as zf:
        zf.writestr("a.md", "do zip")
        zf.writestr("template.docx", _docx("t"))
    (tmp_path / "dados.json").write_text("1", encoding="utf-8")
    (tmp_path / "a.md").write_text("ignorado", encoding="utf-8")
    store = LauFile(tmp_path)
    assert store.pack_loose() == ["a.md", "dados.json", "template.docx"]
    assert store.read_text("a.md") == "do zip"
    assert not (tmp_path / "context.zip").exists() and "context.zip" in store.read_state(OLD_FILES_PREFIX)


def test_invalid_json_names_the_file(tmp_path: Path) -> None:
    LauFile(tmp_path).update({"dados.json": "{"})
    with pytest.raises(LaudoError, match="dados.json não é um JSON válido"):
        _build_context(tmp_path)


@pytest.mark.parametrize("root", ["", "caso/", "laudo/"])
def test_lau_zipped_by_hand_from_a_folder(tmp_path: Path, root: str) -> None:
    path = tmp_path / "caso.lau"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(f"{root}context/", b"")
        zf.writestr(f"{root}context/a.md", "texto")
        zf.writestr(f"{root}context/context.txt", "x = 1\n")
        zf.writestr(f"{root}template.docx", _docx("t"))
        zf.writestr(f"{root}laudo/legendas.json", '{"sala": {"caption": "Sala", "label": ""}}')
        zf.writestr(f"{root}outros/nota.md", "desconhecido")
    store = LauFile(path)
    assert store.names() == ["a.md", "variaveis.json"]
    assert store.document_path("template.docx") is not None
    assert db.get_caption("sala", path) == "Sala"
    store.update({"a.md": "novo"})  # a write puts everything in its place, without copies
    with zipfile.ZipFile(path) as zf:
        assert sorted(zf.namelist()) == [
            "a.md", "laudo/antigo/context.txt", "laudo/legendas.json", "outros/nota.md", "template.docx", "variaveis.json",
        ]


def test_entry_names_keep_a_normal_file() -> None:
    from laudo.lau_file import entry_names

    for names in (["laudo/legendas.json", "laudo/modelo.txt"], ["a.md", "context/a.md"], []):
        assert entry_names(names) == {n: n for n in names}


def test_state_of_earlier_versions_goes_into_the_lau(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "caso.lau"
    with zipfile.ZipFile(path, "w") as zf:  # e.g. zipped by hand: without captions
        zf.writestr("a.md", "x")
    state = tmp_path / ".laudo"
    for name, content in {
        "thumbs/sala_thumb.jpg": "", "ai/pedido.md": "p", "ai/backup/a.md": "antes",
        "contexto-antigo/a.md": "x", "contexto-antigo/context.txt": "v = 1", "contexto-antigo-2/context.txt": "v = 2",
    }.items():
        (state / name).parent.mkdir(parents=True, exist_ok=True)
        (state / name).write_text(content, encoding="utf-8")
    conn = sqlite3.connect(state / "pics.sqlite")
    conn.execute("CREATE TABLE pics (filename TEXT PRIMARY KEY, caption TEXT, label TEXT)")
    conn.execute("INSERT INTO pics VALUES ('sala', 'Sala', '')")
    conn.commit()
    conn.close()

    LauFile(path).absorb_old_state()
    assert [p.name for p in tmp_path.iterdir()] == ["caso.lau"]
    assert db.get_caption("sala", path) == "Sala"
    assert LauFile(path).names() == ["a.md"]
    old = LauFile(path).read_state(OLD_FILES_PREFIX)
    assert set(old) == {"ai/pedido.md", "ai/backup/a.md", "context.txt", "context-2.txt", "pics.sqlite"}
    assert {old["context.txt"], old["context-2.txt"]} == {b"v = 1", b"v = 2"}
    before = path.stat().st_mtime_ns
    LauFile(path).absorb_old_state()
    assert path.stat().st_mtime_ns == before


def test_state_shared_by_several_lau_files_stays(tmp_path: Path) -> None:
    for name in ("a.lau", "b.lau"):
        LauFile(tmp_path / name).create()
    old = tmp_path / ".laudo" / "contexto-antigo" / "x.md"
    old.parent.mkdir(parents=True)
    old.write_text("x", encoding="utf-8")
    LauFile(tmp_path / "a.lau").absorb_old_state()
    assert old.is_file()


def test_generating_leaves_nothing_in_the_folder(tmp_path: Path) -> None:
    from PIL import Image

    LauFile(tmp_path / "caso.lau").update({"template.docx": _docx("{{ pics.get('sala').thumb }}")})
    (tmp_path / "fotos").mkdir()
    Image.new("RGB", (900, 900)).save(tmp_path / "fotos" / "sala.png")
    thumb = Path(_first_paragraph(Project(tmp_path).generate()))
    assert thumb.is_file() and sorted(p.name for p in tmp_path.iterdir()) == ["caso.lau", "fotos", "laudo.docx"]


def test_import_document_replaces_the_current_one(tmp_path: Path) -> None:
    source = tmp_path / "Meu modelo.docx"
    source.write_bytes(_docx("importado"))
    store = LauFile(tmp_path / "caso.lau")
    store.update({"a.md": "x", "template.docx": _docx("v1")})
    copy = store.editable_document("template.docx")
    assert copy is not None

    lock = copy.parent / "~$mplate.docx"
    lock.write_bytes(b"")
    with pytest.raises(LaudoError, match="aberto"):
        store.import_document("template.docx", source)
    lock.unlink()
    copy.write_bytes(b"PK metade")  # a broken leftover copy must not win over the import
    store.import_document("template.docx", source)
    path = store.document_path("template.docx")
    assert path is not None and _first_paragraph(path) == "importado"
    assert store.sync_documents().updated == [] and store.names() == ["a.md"]
    assert source.is_file()
