import io
from pathlib import Path

from laudo.config import load_config
from laudo.lau_file import DOCUMENTS, LauFile, project_dir
from laudo.errors import TemplateNotFoundError
from laudo.project_files import read_template_name


BUILTIN_TEMPLATES_DIR = Path(__file__).parent / "templates"


def blank_template() -> bytes:
    """An empty A4 ``.docx``, to start a new template from."""
    from docx import Document
    from docx.shared import Mm

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def get_template(name: str, workdir: Path) -> Path:
    """Resolve ``<name>.docx``.

    The project's own ``template.docx`` lives in the ``.lau`` file: the path is then its synced copy.
    """
    searched: list[Path] = []

    if f"{name}.docx" in DOCUMENTS:
        lau = LauFile(workdir)
        document = lau.document_path(f"{name}.docx")
        if document is not None:
            return document
        searched.append(lau.data_dir if lau.is_folder else lau.path)

    if f"{name}.docx" not in DOCUMENTS or not LauFile(workdir).is_folder:
        candidate = project_dir(workdir) / f"{name}.docx"
        if candidate.is_file():
            return candidate
        searched.append(candidate)

    tpl_name = read_template_name(workdir)
    if tpl_name is not None:
        templates_path = load_config().templates_path
        if templates_path is not None:
            if templates_path.is_dir():
                template_path = templates_path / tpl_name / f"{name}.docx"
                if template_path.is_file():
                    return template_path
                searched.append(template_path)

    builtin = BUILTIN_TEMPLATES_DIR / f"{name}.docx"
    if builtin.is_file():
        return builtin
    searched.append(builtin)

    locations = "\n".join(f"  - {p}" for p in searched)
    raise TemplateNotFoundError(
        f"Template '{name}.docx' não encontrado. Locais procurados:\n{locations}"
    )
