"""laudo: desktop editor of reports, made from markdown texts, photos and a docxtpl template."""

from importlib.metadata import PackageNotFoundError, version as _version

try:
    __version__ = _version("laudo")
except PackageNotFoundError:  # running from a source tree without installation
    __version__ = "0.0.0"
