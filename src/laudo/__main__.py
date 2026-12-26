"""``laudo [file.lau | folder]``: open the window."""

import sys
from pathlib import Path


def main() -> None:
    from .gui import run_main

    paths = [a for a in sys.argv[1:] if not a.startswith("-")]
    run_main(Path(paths[0]) if paths else None)


if __name__ == "__main__":
    main()
