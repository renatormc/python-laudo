"""Entry point of the packaged program (see laudo.spec)."""

import sys

from laudo.frozen import restore_environment

restore_environment()


def self_test(project: str, output: str) -> None:
    """``--self-test``: generate a document without the window, for release/smoke_test.py. The program has
    no console on Windows, so an error goes to a file."""
    import traceback
    from pathlib import Path

    from laudo.core import gen_laudo

    try:
        gen_laudo(Path(project), Path(output))
    except Exception:  # noqa: BLE001
        Path(output + ".erro.txt").write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(1)


if sys.argv[1:2] == ["--self-test"]:
    self_test(*sys.argv[2:4])
else:
    from laudo.__main__ import main

    main()
