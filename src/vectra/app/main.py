from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="VECTRA-NG motion-capture studio")
    parser.add_argument("--version", action="store_true", help="show version and exit")
    args = parser.parse_args()

    if args.version:
        from vectra import __version__
        print(f"VECTRA-NG {__version__}")
        return 0

    try:
        from PySide6.QtWidgets import QApplication, QLabel, QMainWindow
    except ImportError:
        print(
            "VECTRA-NG core is installed. Install the desktop UI with "
            "`python -m pip install -e '.[ui]'`.",
            file=sys.stderr,
        )
        return 2

    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle("VECTRA-NG")
    window.resize(1100, 700)
    window.setCentralWidget(QLabel(
        "VECTRA-NG\n\nFoundation build — camera, calibration, tracking, skeleton, "
        "recording, and output modules are being brought online."
    ))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
