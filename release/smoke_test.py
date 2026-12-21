"""Check that a packaged program works: ``uv run python release/smoke_test.py <program>``.

Generates a document (template, photo, table, captions) and keeps the main window open for a few seconds.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from PIL import Image

from laudo.globals.table_func import create_tables_file
from laudo.lau_file import LauFile

WINDOW_SECONDS = 10


def main() -> None:
    program = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp}

        template = Document()
        template.add_paragraph("{{p texto|markdown }}")
        template.save(str(folder / "template.docx"))
        create_tables_file(folder / "tabelas.docx", folder / "template.docx")
        (folder / "fotos").mkdir()
        Image.new("RGB", (1200, 900), "red").save(folder / "fotos" / "sala.jpg")
        project = LauFile(folder / "caso.lau")
        project.update({"texto.md": "# Titulo\n\nConforme Foto ${sala}.\n\nimage(sala)\n\ntable(Exemplo)\n"})
        # Loose documents next to the file are used as they are.
        code = subprocess.run([program, "--self-test", "caso.lau", "saida.docx"], cwd=folder, env=env, timeout=120).returncode
        error = folder / "saida.docx.erro.txt"
        if code != 0:
            sys.exit(f"generation failed ({code}):\n{error.read_text(encoding='utf-8') if error.is_file() else ''}")
        document = Document(str(folder / "saida.docx"))
        text = "\n".join(p.text for p in document.paragraphs)
        assert "Titulo" in text and "Conforme Foto 1." in text, text
        assert document.tables, "no table in the document"
        assert any("image" in r.reltype for r in document.part.rels.values()), "no picture in the document"
        print("gen: ok")

        log = folder / "janela.log"
        with log.open("wb") as out:
            process = subprocess.Popen([program, "caso.lau"], cwd=folder, env=env, stdout=out, stderr=out)
            try:
                closed: int | None = process.wait(timeout=WINDOW_SECONDS)
            except subprocess.TimeoutExpired:
                closed = None
                process.kill()
                process.wait()
        output = log.read_text(encoding="utf-8", errors="replace")
        print(output)
        if closed is not None or "Traceback" in output:
            sys.exit(f"the window did not stay open (exit code {closed})")
        print("gui: ok")


if __name__ == "__main__":
    main()
