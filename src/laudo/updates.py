"""Is there a newer release on GitHub? (Only tells; the user downloads and replaces the program.)

Asks where ``releases/latest`` redirects to instead of using the API, whose limit of requests per
address is easily reached behind a shared connection. Nothing about the user is sent.
"""

import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from .config import Config, config_path, load_config
from .errors import LaudoError
from .frozen import is_frozen

RELEASES_URL = "https://github.com/renatormc/python-laudo/releases/latest"
CHECK_INTERVAL = timedelta(days=1)
_TIMEOUT = 8  # seconds
_VERSION = re.compile(r"v?(\d+(?:\.\d+)*)")
# The OpenSSL of the packaged program does not know where each distribution keeps its certificates.
_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
)


def current_version() -> str:
    from . import __version__

    return __version__


def _parse(version: str) -> tuple[int, ...] | None:
    match = _VERSION.fullmatch(version.strip())
    if match is None:
        return None
    parts = [int(p) for p in match[1].split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(version: str, than: str) -> bool:
    new, old = _parse(version), _parse(than)
    return new is not None and old is not None and new > old


def _ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if sys.platform.startswith("linux") and "SSL_CERT_FILE" not in os.environ:
        for bundle in _CA_BUNDLES:
            if Path(bundle).is_file():
                with suppress(OSError):  # ssl.SSLError included
                    context.load_verify_locations(bundle)
                    break
    return context


def latest_version() -> str | None:
    """Version of the latest release (without the ``v``), None when there is none yet."""
    request = urllib.request.Request(RELEASES_URL, method="HEAD", headers={"User-Agent": "laudo"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT, context=_ssl_context()) as response:
            url: str = response.url
    except (OSError, ValueError) as e:  # URLError and timeouts are OSError
        reason = e.reason if isinstance(e, urllib.error.URLError) else e
        raise LaudoError(f"Não foi possível verificar se há atualizações: {reason}") from e
    _, found, tag = url.partition("/releases/tag/")
    if not found or _parse(tag) is None:
        return None
    return tag.removeprefix("v")


def check() -> str | None:
    """The version to update to, or None when this one is the latest."""
    version = latest_version()
    _save_state(verificado=datetime.now().isoformat(timespec="seconds"))
    return version if version is not None and is_newer(version, current_version()) else None


# ---------------------------------------------------------------- automatic check (GUI startup)
def _state_path() -> Path:
    return config_path().with_name("atualizacao.json")


def _load_state() -> dict[str, str]:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def _save_state(**changes: str) -> None:
    path = _state_path()
    with suppress(OSError):  # only a convenience
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({**_load_state(), **changes}, indent=2) + "\n", encoding="utf-8")


def ignore_version(version: str) -> None:
    """Do not tell about ``version`` again in the automatic check."""
    _save_state(ignorada=version)


def is_ignored(version: str) -> bool:
    return _load_state().get("ignorada") == version


def automatic_check_due(config: Config | None = None) -> bool:
    """At most once a day, and only in the packaged program (others update from the repository)."""
    if not is_frozen():
        return False
    try:
        if not (config or load_config()).check_updates:
            return False
    except LaudoError:
        return False
    try:
        elapsed = datetime.now() - datetime.fromisoformat(_load_state().get("verificado", ""))
    except (ValueError, TypeError):
        return True
    return not timedelta(0) <= elapsed < CHECK_INTERVAL
