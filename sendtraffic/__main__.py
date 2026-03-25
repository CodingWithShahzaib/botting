"""Default launch: desktop GUI. Headless CLI: ``python -m sendtraffic.runner``."""

from __future__ import annotations

import sys


def _main() -> int:
    try:
        from sendtraffic.gui.main_window import run_app
    except ImportError as e:
        print(
            "GUI requires PySide6. Install dependencies:\n"
            "  pip install -r requirements.txt",
            file=sys.stderr,
        )
        print(f"ImportError: {e}", file=sys.stderr)
        return 1
    return run_app()


if __name__ == "__main__":
    sys.exit(_main())
