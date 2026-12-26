"""Is there a newer version tag on GitHub? (Only tells; the user updates with pipx.)

Reads the list of tags the way ``git ls-remote`` does instead of using the API, whose limit of requests
per address is easily reached behind a shared connection. Nothing about the user is sent.
"""

import re
import urllib.error
import urllib.request

from .errors import LaudoError

REPOSITORY_URL = "https://github.com/renatormc/python-laudo.git"
_TAGS_URL = f"{REPOSITORY_URL}/info/refs?service=git-upload-pack"
_TIMEOUT = 8  # seconds
_VERSION_TAG = re.compile(r"refs/tags/v(\d+(?:\.\d+)*)$", re.MULTILINE)
_VERSION = re.compile(r"\d+(?:\.\d+)*")


def current_version() -> str:
    from . import __version__

    return __version__


def _parse(version: str) -> tuple[int, ...]:
    """Comparable form of a version; empty (older than any other) when it is not a plain one."""
    if _VERSION.fullmatch(version) is None:
        return ()
    parts = [int(p) for p in version.split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(version: str, than: str) -> bool:
    return _parse(version) > _parse(than)


def latest_version() -> str | None:
    """Highest version among the ``v<version>`` tags (without the ``v``), None when there is none."""
    request = urllib.request.Request(_TAGS_URL, headers={"User-Agent": "laudo"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            refs: str = response.read().decode("utf-8", errors="replace")
    except (OSError, ValueError) as e:  # URLError and timeouts are OSError
        reason = e.reason if isinstance(e, urllib.error.URLError) else e
        raise LaudoError(f"Não foi possível verificar se há atualizações: {reason}") from e
    return max(_VERSION_TAG.findall(refs), key=_parse, default=None)


def check() -> str | None:
    """The version to update to, or None when this one is the latest."""
    version = latest_version()
    return version if version is not None and is_newer(version, current_version()) else None


def install_command(version: str) -> str:
    return f'pipx install --force "git+{REPOSITORY_URL}@v{version}"'
