#!/usr/bin/env python3
"""VaultX GUI entry point — keeps thin so all logic lives in modules."""

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from ui.theme import QSS
from ui.main_window import VaultXApp


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)

    # Try to load the app icon — fall back gracefully if not found
    icon_path = Path(__file__).parent / "icon.ico"
    if not icon_path.exists():
        icon_path = Path(__file__).parent / "icon.png"
    if icon_path.exists():
        icon = QIcon(str(icon_path))
        app.setWindowIcon(icon)

    win = VaultXApp()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
