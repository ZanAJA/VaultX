"""Generator page — embeds the password generator dialog."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
)

from ..theme import THEME
from ..dialogs import GeneratorDialog


class GeneratorPage(QWidget):
    """Standalone password generator page."""

    def __init__(self):
        super().__init__()
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)

        title = QLabel("Password Generator")
        title.setObjectName("page_title")
        sub = QLabel("Cryptographically secure random passwords")
        sub.setObjectName("page_sub")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Reuse the dialog as embedded widget
        from PyQt6.QtCore import QTimer as _T
        embedded = GeneratorDialog(self)
        embedded.setWindowFlags(Qt.WindowType.Widget)
        # Hide its dialog buttons that close it
        for btn in embedded.findChildren(QPushButton):
            if btn.text() == "Use This Password":
                btn.setText("Copy & Done")
                try:
                    btn.clicked.disconnect()
                except Exception:
                    pass
                btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(embedded.result_password))
        layout.addWidget(embedded, 1)


