"""PDF export via LibreOffice headless.

Each thread uses its own LibreOffice user profile (``-env:UserInstallation``):
conversions sharing the default profile cannot run at the same time (the second
one exits without converting), which breaks servers handling concurrent requests.
Profiles are kept for the life of the process, so only the first conversion of
each thread pays for creating one, and removed at exit.
"""

import atexit
import platform
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from .errors import LaudoError, LibreOfficeNotFoundError

DEFAULT_TIMEOUT = 300  # seconds

_profiles: dict[int, Path] = {}
_profiles_lock = threading.Lock()


def _find_libreoffice() -> str:
    for name in ("libreoffice", "soffice"):
        path = shutil.which(name)
        if path:
            return path

    if platform.system() == "Windows":
        candidates = [
            Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
            Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)

    raise LibreOfficeNotFoundError(
        "LibreOffice não encontrado (necessário para gerar PDF). Instale o LibreOffice ou adicione-o ao PATH."
    )


def _remove_profiles() -> None:
    with _profiles_lock:
        for path in _profiles.values():
            shutil.rmtree(path, ignore_errors=True)
        _profiles.clear()


def _profile_dir() -> Path:
    """LibreOffice user profile of the calling thread (created on first use)."""
    tid = threading.get_ident()
    with _profiles_lock:
        path = _profiles.get(tid)
        if path is None:
            if not _profiles:
                atexit.register(_remove_profiles)
            path = Path(tempfile.mkdtemp(prefix="laudo-lo-profile-"))
            _profiles[tid] = path
        return path


def convert_to_pdf(docx_path: Path, pdf_path: Path, *, timeout: float | None = DEFAULT_TIMEOUT) -> Path:
    """Convert ``docx_path`` to ``pdf_path`` (any name: LibreOffice's own naming is not relied on)."""
    lo = _find_libreoffice()
    outdir = Path(tempfile.mkdtemp(prefix="laudo-pdf-"))
    try:
        try:
            result = subprocess.run(
                [
                    lo,
                    f"-env:UserInstallation={_profile_dir().as_uri()}",
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(outdir),
                    str(docx_path.resolve()),
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as e:
            raise LaudoError(f"O LibreOffice não terminou a conversão para PDF em {timeout:g} s.") from e
        produced = outdir / f"{docx_path.stem}.pdf"
        if result.returncode != 0 or not produced.is_file():
            details = (result.stderr or result.stdout or "").strip()
            raise LaudoError(
                f"O LibreOffice não conseguiu converter '{docx_path.name}' para PDF"
                + (f":\n{details}" if details else ".")
            )
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(produced), str(pdf_path))
        return pdf_path
    finally:
        shutil.rmtree(outdir, ignore_errors=True)
