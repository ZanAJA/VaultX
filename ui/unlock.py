"""Unlock screen — initial password entry / vault initialization."""

import base64
import secrets

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QLabel, QLineEdit, QPushButton,
)

from .theme import THEME
from .widgets import AnimatedBackground, shadow

try:
    from vaultx_core import VaultDB, VaultSession, CryptoEngine
except ImportError:
    from ..vaultx_core import VaultDB, VaultSession, CryptoEngine


class UnlockScreen(QWidget):
    unlocked = pyqtSignal(object, object)  # session, db

    def __init__(self, db: VaultDB, is_init: bool):
        super().__init__()
        self.db = db
        self.is_init = is_init
        self._build()

    def resizeEvent(self, e):
        if hasattr(self, 'bg'):
            self.bg.setGeometry(0, 0, self.width(), self.height())
        super().resizeEvent(e)

    def _build(self):
        # Animated background sits beneath everything
        self.bg = AnimatedBackground(self)
        self.bg.lower()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch()

        center = QWidget()
        center.setFixedWidth(420)
        cl = QVBoxLayout(center)
        cl.setSpacing(0)
        cl.setContentsMargins(0, 0, 0, 0)

        # Brand mark
        brand = QLabel("V A U L T X")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(brand)

        sub = QLabel("AES-256 · ARGON2ID · ZERO-KNOWLEDGE")
        sub.setObjectName("brand_sub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(sub)

        cl.addSpacing(40)

        card = QFrame()
        card.setObjectName("card")
        card_l = QVBoxLayout(card)
        card_l.setContentsMargins(28, 28, 28, 28)
        card_l.setSpacing(14)
        shadow(card, blur=40, y=6, alpha=120)

        title = QLabel("Initialize your vault" if self.is_init else "Unlock your vault")
        title.setStyleSheet(f"font-size: 18px; font-weight: 600; color: {THEME['text']};")
        card_l.addWidget(title)

        if self.is_init:
            hint = QLabel("Choose a master password (min 12 chars). It cannot be recovered.")
        else:
            hint = QLabel("Enter your master password to continue.")
        hint.setStyleSheet(f"color: {THEME['text_dim']}; font-size: 12px;")
        hint.setWordWrap(True)
        card_l.addWidget(hint)

        card_l.addSpacing(8)

        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw1.setPlaceholderText("Master password")
        self.pw1.setObjectName("mono")
        self.pw1.setMinimumHeight(40)
        card_l.addWidget(self.pw1)

        if self.is_init:
            self.pw2 = QLineEdit()
            self.pw2.setEchoMode(QLineEdit.EchoMode.Password)
            self.pw2.setPlaceholderText("Confirm master password")
            self.pw2.setObjectName("mono")
            self.pw2.setMinimumHeight(40)
            card_l.addWidget(self.pw2)

        self.error = QLabel("")
        self.error.setStyleSheet(f"color: {THEME['danger']}; font-size: 12px;")
        self.error.setVisible(False)
        card_l.addWidget(self.error)

        btn = QPushButton("Initialize" if self.is_init else "Unlock")
        btn.setObjectName("primary_btn")
        btn.setMinimumHeight(42)
        btn.clicked.connect(self._submit)
        card_l.addWidget(btn)

        self.pw1.returnPressed.connect(self._submit)
        if self.is_init:
            self.pw2.returnPressed.connect(self._submit)

        cl.addWidget(card)

        outer.addWidget(center, alignment=Qt.AlignmentFlag.AlignCenter)
        outer.addStretch()

    def _submit(self):
        pw = self.pw1.text()
        if self.is_init:
            if len(pw) < 12:
                self._err("Master password must be at least 12 characters.")
                return
            if pw != self.pw2.text():
                self._err("Passwords do not match.")
                return
            self._do_init(pw)
        else:
            self._do_unlock(pw)

    def _err(self, msg: str):
        self.error.setText(msg)
        self.error.setVisible(True)

    def _do_init(self, pw: str):
        salt = secrets.token_bytes(32)
        enc_key, mac_key = CryptoEngine.derive_key(pw, salt)
        self.db.set_meta("salt", base64.b64encode(salt).decode())
        verify_token = CryptoEngine.encrypt("vaultx_verified", enc_key)
        self.db.set_meta("verify", verify_token)
        self.db.set_meta("version", "2.0-gui")
        self.db.log_audit("INIT", "Vault initialized via GUI")
        session = VaultSession(self.db, enc_key, mac_key)
        self.unlocked.emit(session, self.db)

    def _do_unlock(self, pw: str):
        salt = base64.b64decode(self.db.get_meta("salt"))
        enc_key, mac_key = CryptoEngine.derive_key(pw, salt)
        try:
            token = self.db.get_meta("verify")
            if CryptoEngine.decrypt(token, enc_key) == "vaultx_verified":
                self.db.log_audit("UNLOCK", "Vault unlocked via GUI")
                session = VaultSession(self.db, enc_key, mac_key)
                self.unlocked.emit(session, self.db)
                return
        except Exception:
            pass
        self._err("Incorrect master password.")
        self.pw1.clear()


