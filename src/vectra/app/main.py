from __future__ import annotations

import argparse
import sys
from typing import cast


def main() -> int:
    parser = argparse.ArgumentParser(description="VECTRA-NG motion-capture studio")
    parser.add_argument("--version", action="store_true", help="show version and exit")
    args = parser.parse_args()

    if args.version:
        from vectra import __version__

        print(f"VECTRA-NG {__version__}")
        return 0

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(
            'VECTRA-NG desktop UI is not installed. Run: python -m pip install -e ".[ui]"',
            file=sys.stderr,
        )
        return 2

    from vectra.ui.main_window import VectraMainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("VECTRA-NG")
    app.setOrganizationName("VECTRA")
    window = VectraMainWindow()
    window.show()
    return cast(int, app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
