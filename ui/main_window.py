"""Main application window — sidebar nav + page stack + lock cycle."""

import base64
import secrets
import time
from typing import Optional

from PyQt6.QtCore import (
    Qt, QTimer, pyqtSignal, QPropertyAnimation, QEasingCurve,
)
from PyQt6.QtGui import QShortcut, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QLineEdit, QStackedWidget, QMessageBox, QInputDialog,
    QGraphicsOpacityEffect,
)

from .theme import THEME
from .widgets import AnimatedBackground, NavRow, Toast, show_toast
from .unlock import UnlockScreen
from .pages.vault import VaultPage
from .pages.generator import GeneratorPage
from .pages.strength_lab import StrengthLabPage
from .pages.health import HealthPage
from .pages.audit import AuditPage

try:
    from vaultx_core import VaultDB, VaultSession, CryptoEngine, AUTO_LOCK_SECONDS
except ImportError:
    from ..vaultx_core import VaultDB, VaultSession, CryptoEngine, AUTO_LOCK_SECONDS


class MainWindow(QMainWindow):
    lock_requested = pyqtSignal()

    def __init__(self, session: VaultSession, db: VaultDB):
        super().__init__()
        self.session = session
        self.db = db
        self.setWindowTitle("VaultX")
        self.resize(1200, 760)
        self.setMinimumSize(960, 600)

        # Auto-lock activity tracking
        self._idle_timer = QTimer(self)
        self._idle_timer.timeout.connect(self._check_idle)
        self._idle_timer.start(10_000)

        self._build()
        self._setup_shortcuts()

    def _setup_shortcuts(self):
        """Wire up global keyboard shortcuts."""
        shortcuts = [
            ("Ctrl+N", self._shortcut_new_entry,    "New entry"),
            ("Ctrl+F", self._shortcut_focus_search, "Focus search"),
            ("Ctrl+L", self._lock,                  "Lock vault"),
            ("Ctrl+C", self._shortcut_copy_password,"Copy password of selected entry"),
            ("Esc",    self._shortcut_escape,       "Back / clear search"),
            ("Ctrl+1", lambda: self._switch("vault"),     "Vault"),
            ("Ctrl+2", lambda: self._switch("generator"), "Generator"),
            ("Ctrl+3", lambda: self._switch("strength"),  "Strength Lab"),
            ("Ctrl+4", lambda: self._switch("health"),    "Health"),
            ("Ctrl+5", lambda: self._switch("audit"),     "Audit Log"),
        ]
        self._shortcuts = []
        for keys, fn, desc in shortcuts:
            sc = QShortcut(QKeySequence(keys), self)
            sc.activated.connect(fn)
            sc.setWhatsThis(desc)
            self._shortcuts.append(sc)

    def _shortcut_new_entry(self):
        """Open the New Entry dialog from anywhere."""
        self._switch("vault")
        self.pages["vault"]._add_entry()

    def _shortcut_focus_search(self):
        """Jump to the Vault search field."""
        self._switch("vault")
        self.pages["vault"].search.setFocus()
        self.pages["vault"].search.selectAll()

    def _shortcut_copy_password(self):
        """Copy password of the currently-selected vault entry."""
        # Don't hijack Ctrl+C if user is typing in a text input
        focused = QApplication.focusWidget()
        if isinstance(focused, (QLineEdit,)) and focused.hasSelectedText():
            # Let the default copy behavior handle it
            return
        # Only act if we're on the vault page with an entry selected
        if self.stack.currentIndex() != self.PAGE_KEYS.index("vault"):
            return
        entry = self.pages["vault"].detail.entry
        if entry is None:
            show_toast(self, "No entry selected", "warn")
            return
        from PyQt6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(entry.password)
        show_toast(self, f"Password copied · {entry.title}", "success")

    def _shortcut_escape(self):
        """Context-dependent escape: clear search, deselect entry, etc."""
        if self.stack.currentIndex() != self.PAGE_KEYS.index("vault"):
            return
        page = self.pages["vault"]
        # If search is focused and has text, clear it
        if page.search.hasFocus() and page.search.text():
            page.search.clear()
            return
        # If an entry is selected, go back to dashboard
        if page.detail.entry is not None:
            page._go_back()

    def resizeEvent(self, e):
        # Resize the animated background to fill the central widget
        if hasattr(self, '_bg') and self.centralWidget():
            self._bg.setGeometry(0, 0, self.centralWidget().width(), self.centralWidget().height())
        # Reposition any visible toasts to stick to bottom-right
        for t in list(Toast._active):
            if t.parent() is self:
                t._reposition_stack()
                break  # _reposition_stack handles all siblings together
        super().resizeEvent(e)

    def _build(self):
        central = QWidget()
        central.setObjectName("main_panel")
        self.setCentralWidget(central)

        # Animated cyberpunk background — sits behind everything
        self._bg = AnimatedBackground(central, show_glow=False)
        self._bg.setGeometry(0, 0, central.width(), central.height())
        self._bg.lower()

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(0, 22, 0, 16)
        sl.setSpacing(0)

        # Brand
        brand = QLabel("V A U L T X")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(brand)
        sl.addSpacing(8)
        bsub = QLabel("v2.0")
        bsub.setObjectName("brand_sub")
        bsub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(bsub)
        sl.addSpacing(32)

        section = QLabel("MANAGE")
        section.setObjectName("section_title")
        sl.addWidget(section)

        self.nav_buttons = []
        # Icons chosen from a cohesive geometric set — all roughly square,
        # similar visual weight, render well in monospace
        for icon, text, key in [
            ("▣", "Vault",         "vault"),
            ("◈", "Generator",     "generator"),
            ("◉", "Strength Lab",  "strength"),
            ("♥", "Health",        "health"),
            ("▤", "Audit Log",     "audit"),
        ]:
            row = NavRow(icon, text, key)
            row.clicked_key.connect(self._switch)
            sl.addWidget(row)
            self.nav_buttons.append((key, row))

        sl.addStretch()

        # Bottom area
        section2 = QLabel("ACCOUNT")
        section2.setObjectName("section_title")
        sl.addWidget(section2)

        change_pw_row = NavRow("⚙", "Change Master", "_change_master")
        change_pw_row.clicked_key.connect(lambda _: self._change_master())
        sl.addWidget(change_pw_row)

        lock_row = NavRow("⎋", "Lock Vault", "_lock")
        lock_row.clicked_key.connect(lambda _: self._lock())
        sl.addWidget(lock_row)
        sl.addSpacing(8)

        root.addWidget(sidebar)

        # Pages
        self.stack = QStackedWidget()
        self.pages = {}
        self.pages["vault"] = VaultPage(self.session)
        self.pages["generator"] = GeneratorPage()
        self.pages["strength"] = StrengthLabPage()
        self.pages["health"] = HealthPage(self.session)
        self.pages["audit"] = AuditPage(self.session)
        for key in ["vault", "generator", "strength", "health", "audit"]:
            self.stack.addWidget(self.pages[key])
        root.addWidget(self.stack, 1)

        self._switch("vault")

    PAGE_KEYS = ["vault", "generator", "strength", "health", "audit"]

    def _switch(self, key):
        for k, row in self.nav_buttons:
            row.set_active(k == key)
        idx = self.PAGE_KEYS.index(key)
        # rebuild data-driven pages so they pick up latest state
        if key == "health":
            new_page = HealthPage(self.session)
            old = self.pages["health"]
            self.stack.removeWidget(old)
            old.deleteLater()
            self.pages["health"] = new_page
            self.stack.insertWidget(idx, new_page)
        elif key == "audit":
            new_page = AuditPage(self.session)
            old = self.pages["audit"]
            self.stack.removeWidget(old)
            old.deleteLater()
            self.pages["audit"] = new_page
            self.stack.insertWidget(idx, new_page)
        elif key == "vault":
            self.pages["vault"].refresh()
        self.stack.setCurrentIndex(idx)
        self._fade_in_current_page()
        self.session.touch()

    def _fade_in_current_page(self):
        """Smoothly fade in the new page."""
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        page = self.stack.currentWidget()
        if not page:
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity")
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        # Keep a reference so it doesn't get garbage collected mid-animation
        self._page_anim = anim
        anim.start()

    def _check_idle(self):
        if time.time() - self.session._last_activity > AUTO_LOCK_SECONDS:
            self._idle_timer.stop()
            QMessageBox.information(self, "Locked", "Vault auto-locked after inactivity.")
            self._lock()

    def _change_master(self):
        from PyQt6.QtWidgets import QInputDialog
        old_pw, ok = QInputDialog.getText(
            self, "Change master password", "Current master password:",
            QLineEdit.EchoMode.Password
        )
        if not ok: return
        salt = base64.b64decode(self.db.get_meta("salt"))
        old_key, _ = CryptoEngine.derive_key(old_pw, salt)
        try:
            if CryptoEngine.decrypt(self.db.get_meta("verify"), old_key) != "vaultx_verified":
                raise ValueError()
        except Exception:
            QMessageBox.warning(self, "Error", "Incorrect current password.")
            return

        new_pw, ok = QInputDialog.getText(
            self, "New master password", "New master password (min 12 chars):",
            QLineEdit.EchoMode.Password
        )
        if not ok or len(new_pw) < 12:
            QMessageBox.warning(self, "Error", "Password must be at least 12 characters.")
            return
        confirm, ok = QInputDialog.getText(
            self, "Confirm", "Confirm new master password:",
            QLineEdit.EchoMode.Password
        )
        if not ok or confirm != new_pw:
            QMessageBox.warning(self, "Error", "Passwords do not match.")
            return

        new_salt = secrets.token_bytes(32)
        new_enc, new_mac = CryptoEngine.derive_key(new_pw, new_salt)
        for row in self.db.all_entries():
            entry_id, data_enc, _, _ = row
            data_json = CryptoEngine.decrypt(data_enc, self.session.enc_key)
            new_data_enc = CryptoEngine.encrypt(data_json, new_enc)
            self.db.conn.execute("UPDATE entries SET data=? WHERE id=?", (new_data_enc, entry_id))
        self.db.conn.commit()
        self.db.set_meta("salt", base64.b64encode(new_salt).decode())
        self.db.set_meta("verify", CryptoEngine.encrypt("vaultx_verified", new_enc))
        self.session.enc_key = new_enc
        self.session.mac_key = new_mac
        self.db.log_audit("CHANGE_PW", "Master password changed via GUI")
        QMessageBox.information(self, "Success", "Master password changed.")

    def _lock(self):
        self._idle_timer.stop()
        self.db.log_audit("LOCK", "Vault locked")
        # Wipe in-memory keys so they can't be recovered
        try:
            self.session.enc_key = b""
            self.session.mac_key = b""
            self.session._entries.clear()
        except Exception:
            pass
        self.lock_requested.emit()


class VaultXApp(QMainWindow):
    """Wraps unlock and main window in a single window.

    Uses a QStackedWidget so we can swap between the unlock screen and the
    main vault view without ever closing the window. Lock returns to a fresh
    unlock screen; unlock swaps in a fresh MainWindow.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("VaultX")
        self.resize(1200, 760)
        self.setMinimumSize(560, 600)
        self.db = VaultDB()
        self.session = None
        self.main = None

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self._show_unlock()

    def _show_unlock(self):
        """Display the unlock/init screen."""
        unlock = UnlockScreen(self.db, is_init=not self.db.is_initialized())
        unlock.unlocked.connect(self._on_unlocked)
        self.stack.addWidget(unlock)
        self.stack.setCurrentWidget(unlock)
        # Drop any previous main window from the stack
        if self.main is not None:
            self.stack.removeWidget(self.main)
            self.main.deleteLater()
            self.main = None

    def _on_unlocked(self, session, db):
        """User successfully unlocked — swap in the main window."""
        self.session = session
        self.main = MainWindow(session, db)
        self.main.lock_requested.connect(self._on_lock_requested)
        self.stack.addWidget(self.main)
        self.stack.setCurrentWidget(self.main)
        # Remove the unlock screen now that we don't need it
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            if isinstance(w, UnlockScreen):
                self.stack.removeWidget(w)
                w.deleteLater()
                break

    def _on_lock_requested(self):
        """User locked the vault — return to unlock screen."""
        self._show_unlock()

    def closeEvent(self, event):
        """Clean shutdown when the user closes the window."""
        try:
            if self.session:
                self.db.log_audit("EXIT", "App closed")
            self.db.close()
        except Exception:
            pass
        super().closeEvent(event)