"""Vault page — entry list + detail panel."""

import time
import datetime
import threading
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, QSize, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QPixmap, QPainter, QPainterPath, QColor
from PyQt6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QListWidget, QListWidgetItem, QStackedWidget, QSizePolicy,
    QMessageBox, QDialog,
)

from ..theme import THEME
from ..widgets import StrengthBar, TotpRing, hline, show_toast
from ..crack_time import CrackTimeEstimator
from ..dialogs import EntryDialog
from ..favicons import get_fetcher

try:
    from vaultx_core import VaultSession, Entry, CryptoEngine, CLIPBOARD_CLEAR_SECONDS
except ImportError:
    from ...vaultx_core import VaultSession, Entry, CryptoEngine, CLIPBOARD_CLEAR_SECONDS


def _make_circular_pixmap(src: QPixmap, size: int) -> QPixmap:
    """Crop a pixmap into a circle of the given diameter.

    The result has a transparent background outside the circle, so when it's
    set on a QLabel with a transparent background it visibly looks round.
    """
    # Scale the source so it fills the circle (cover, not contain)
    scaled = src.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    # Center-crop to exactly size×size if scaled is larger
    if scaled.width() > size or scaled.height() > size:
        x = max(0, (scaled.width() - size) // 2)
        y = max(0, (scaled.height() - size) // 2)
        scaled = scaled.copy(x, y, size, size)

    # Build a circular mask
    output = QPixmap(size, size)
    output.fill(Qt.GlobalColor.transparent)

    painter = QPainter(output)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        path = QPainterPath()
        path.addEllipse(0, 0, size, size)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, scaled)
    finally:
        painter.end()

    return output


class EntryListItem(QWidget):
    def __init__(self, entry: Entry):
        super().__init__()
        self.entry = entry
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Avatar — try to load favicon, fall back to colored letter
        color_map = {
            "Work": "#5C7CFA", "Personal": "#FF6B9D", "Finance": "#3DDC84",
            "Social": "#FFB300", "Dev": "#00E5FF", "General": "#8A8F98",
        }
        c = color_map.get(entry.category, "#8A8F98")

        self.icon = QLabel(entry.title[:1].upper() if entry.title else "?")
        self.icon.setFixedSize(40, 40)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._letter_style = f"""
            background-color: {c}22;
            color: {c};
            border: 1px solid {c}55;
            border-radius: 20px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 16px;
            font-weight: 700;
        """
        self.icon.setStyleSheet(self._letter_style)
        layout.addWidget(self.icon)

        # Try to fetch a favicon for this URL — falls back gracefully if no URL
        if entry.url:
            get_fetcher().get(entry.url, self._on_favicon)

        # Title + username column
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_row.setContentsMargins(0, 0, 0, 0)
        title = QLabel(entry.title)
        title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {THEME['text']};")
        title_row.addWidget(title)
        if entry.favorite:
            fav = QLabel("★")
            fav.setStyleSheet(f"color: {THEME['warn']}; font-size: 12px;")
            title_row.addWidget(fav)
        if entry.breached:
            br = QLabel("BREACHED")
            br.setStyleSheet(
                f"background-color: {THEME['danger']}22; color: {THEME['danger']}; "
                f"font-size: 9px; font-weight: 700; padding: 2px 6px; border-radius: 3px; "
                f"letter-spacing: 1px;"
            )
            title_row.addWidget(br)
        title_row.addStretch()
        text_col.addLayout(title_row)

        sub = QLabel(entry.username or "—")
        sub.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 11px; color: {THEME['text_dim']};"
        )
        text_col.addWidget(sub)

        layout.addLayout(text_col, 1)

        # Strength on right
        right = QVBoxLayout()
        right.setSpacing(4)
        right.setAlignment(Qt.AlignmentFlag.AlignRight)
        cat = QLabel(entry.category.upper() if entry.category else "—")
        cat.setStyleSheet(
            f"font-size: 9px; color: {c}; letter-spacing: 1.5px; font-weight: 600;"
        )
        cat.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(cat)

        bar = StrengthBar(entry.strength)
        bar.setFixedWidth(70)
        right.addWidget(bar, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addLayout(right)

    def _on_favicon(self, pixmap):
        """Called when favicon fetch completes — swap letter avatar for image.

        This may fire after the widget has been destroyed by a list refresh,
        so we guard against accessing deleted Qt objects.
        """
        if pixmap is None or pixmap.isNull():
            return
        try:
            _ = self.icon.objectName()
        except RuntimeError:
            return  # widget was deleted between fetch start and finish
        try:
            # Mask the favicon into a perfect circle
            circular = _make_circular_pixmap(pixmap, 40)
            self.icon.setText("")
            self.icon.setPixmap(circular)
            # Transparent background — the circular pixmap *is* the visible shape
            self.icon.setStyleSheet("""
                background-color: transparent;
                border: none;
                padding: 0;
            """)
        except (RuntimeError, Exception):
            pass


class DetailPanel(QWidget):
    edit_requested = pyqtSignal(object)
    delete_requested = pyqtSignal(object)
    back_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("detail_panel")
        self.entry: Optional[Entry] = None
        self.session: Optional[VaultSession] = None
        self._totp_ring = None
        self._build()

    def _go_back(self):
        """Emit back signal so the page can clear the list selection."""
        self.back_requested.emit()

    def _on_detail_favicon(self, pixmap):
        """Swap big detail-panel letter avatar for favicon image."""
        if pixmap is None or pixmap.isNull():
            return
        if not hasattr(self, '_detail_icon') or self._detail_icon is None:
            return
        try:
            _ = self._detail_icon.objectName()  # check liveness
        except RuntimeError:
            self._detail_icon = None
            return
        try:
            circular = _make_circular_pixmap(pixmap, 56)
            self._detail_icon.setText("")
            self._detail_icon.setPixmap(circular)
            self._detail_icon.setStyleSheet("""
                background-color: transparent;
                border: none;
                padding: 0;
            """)
        except (RuntimeError, Exception):
            pass

    def _build(self):
        self.layout_main = QVBoxLayout(self)
        self.layout_main.setContentsMargins(28, 28, 28, 28)
        self.layout_main.setSpacing(16)

        # Initial empty placeholder — replaced by dashboard once a session is set
        placeholder = QLabel("")
        self.layout_main.addStretch()
        self.layout_main.addWidget(placeholder)
        self.layout_main.addStretch()

    def _clear(self):
        # Drop the icon reference so any stale favicon callback no-ops
        self._detail_icon = None
        def clear_layout(layout):
            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                else:
                    sub = item.layout()
                    if sub:
                        clear_layout(sub)
                        sub.deleteLater()
        clear_layout(self.layout_main)

    def show_entry(self, entry: Optional[Entry], session: VaultSession):
        if self._totp_ring:
            self._totp_ring._timer.stop()
            self._totp_ring = None
        self._clear()
        self.entry = entry
        self.session = session

        if not entry:
            self._build_empty_dashboard(session)
            return

        # Back button — deselects entry and returns to dashboard
        back_row = QHBoxLayout()
        back_btn = QPushButton("←  Back")
        back_btn.setObjectName("icon_btn")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(self._go_back)
        back_row.addWidget(back_btn)
        back_row.addStretch()
        self.layout_main.addLayout(back_row)

        # Header
        header = QHBoxLayout()
        header.setSpacing(14)

        color_map = {
            "Work": "#5C7CFA", "Personal": "#FF6B9D", "Finance": "#3DDC84",
            "Social": "#FFB300", "Dev": "#00E5FF", "General": "#8A8F98",
        }
        c = color_map.get(entry.category, "#8A8F98")

        # Avatar — try favicon first, fall back to colored letter
        self._detail_icon = QLabel(entry.title[:1].upper() if entry.title else "?")
        self._detail_icon.setFixedSize(56, 56)
        self._detail_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_icon.setStyleSheet(f"""
            background-color: {c}22;
            color: {c};
            border: 1px solid {c}55;
            border-radius: 28px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 22px;
            font-weight: 700;
        """)
        header.addWidget(self._detail_icon)

        if entry.url:
            get_fetcher().get(entry.url, self._on_detail_favicon)

        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        title = QLabel(entry.title)
        title.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {THEME['text']};")
        title.setWordWrap(True)
        tcol.addWidget(title)
        cat = QLabel((entry.category or "General").upper())
        cat.setStyleSheet(f"font-size: 10px; color: {c}; letter-spacing: 2px; font-weight: 600;")
        tcol.addWidget(cat)
        header.addLayout(tcol, 1)
        self.layout_main.addLayout(header)

        if entry.breached:
            warn = QLabel("⚠  This password appears in a known data breach")
            warn.setStyleSheet(
                f"background-color: {THEME['danger']}15; color: {THEME['danger']}; "
                f"border: 1px solid {THEME['danger']}55; border-radius: 6px; "
                f"padding: 10px 12px; font-size: 12px; font-weight: 500;"
            )
            self.layout_main.addWidget(warn)

        self.layout_main.addWidget(hline())

        # Fields
        self.layout_main.addWidget(self._field_row("USERNAME", entry.username, copyable=True))
        self.layout_main.addWidget(self._password_row(entry.password))
        self.layout_main.addWidget(self._field_row("URL", entry.url, copyable=True, link=True))

        if entry.totp_secret:
            self.layout_main.addWidget(self._totp_block(entry.totp_secret))

        if entry.notes:
            self.layout_main.addWidget(self._notes_block(entry.notes))

        self.layout_main.addWidget(hline())

        # Strength card
        sc = QFrame()
        sc.setObjectName("metric_card")
        scl = QVBoxLayout(sc)
        scl.setSpacing(8)
        slabel = QLabel("PASSWORD STRENGTH")
        slabel.setProperty("class", "metric_label")
        slabel.setStyleSheet(f"font-size: 10px; color: {THEME['text_mute']}; letter-spacing: 2px; font-weight: 600;")
        scl.addWidget(slabel)
        srow = QHBoxLayout()
        bar = StrengthBar(entry.strength)
        bar.setMinimumHeight(8)
        score_lbl = QLabel(f"{entry.strength}/100")
        score_lbl.setStyleSheet(f"font-family: 'JetBrains Mono', monospace; font-size: 16px; font-weight: 700; color: {THEME['text']};")
        srow.addWidget(bar, 1)
        srow.addWidget(score_lbl)
        scl.addLayout(srow)
        self.layout_main.addWidget(sc)

        # Metadata
        meta = QLabel(
            f"Created  {self._fmt_date(entry.created_at)}    ·    "
            f"Updated  {self._fmt_date(entry.updated_at)}"
        )
        meta.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 10px; color: {THEME['text_mute']};"
        )
        self.layout_main.addWidget(meta)

        self.layout_main.addStretch()

        # Actions
        actions = QHBoxLayout()
        edit = QPushButton("Edit")
        edit.setObjectName("primary_btn")
        edit.clicked.connect(lambda: self.edit_requested.emit(entry))
        delete = QPushButton("Delete")
        delete.setObjectName("danger_btn")
        delete.clicked.connect(lambda: self.delete_requested.emit(entry))
        actions.addWidget(edit, 1)
        actions.addWidget(delete)
        self.layout_main.addLayout(actions)

    def _build_empty_dashboard(self, session: Optional[VaultSession]):
        """Dashboard shown when no entry is selected.

        Shows: total entries, recent activity, and a contextual tip.
        Visually distinct from a selected-entry view but uses the same panel.
        """
        # Header
        head_label = QLabel("OVERVIEW")
        head_label.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2.5px; font-weight: 700;"
        )
        self.layout_main.addWidget(head_label)

        title = QLabel("Welcome back")
        title.setStyleSheet(
            f"font-size: 22px; font-weight: 700; color: {THEME['text']};"
        )
        self.layout_main.addWidget(title)

        # Today's date as a subtle line
        date_str = datetime.datetime.now().strftime("%A, %B %d")
        sub = QLabel(date_str)
        sub.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 11px; "
            f"color: {THEME['text_dim']};"
        )
        self.layout_main.addWidget(sub)

        self.layout_main.addWidget(hline())

        if session is None:
            self.layout_main.addStretch()
            return

        entries = session.all()
        breached = [e for e in entries if e.breached]
        weak = [e for e in entries if e.strength < 50]

        # Stat block: vault size + key health metrics
        stat_card = QFrame()
        stat_card.setObjectName("metric_card")
        sl = QVBoxLayout(stat_card)
        sl.setSpacing(14)

        # "Total entries" with a big mono number
        total_row = QHBoxLayout()
        total_lbl = QLabel("ENTRIES")
        total_lbl.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600;"
        )
        total_val = QLabel(str(len(entries)))
        total_val.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 28px; "
            f"font-weight: 700; color: {THEME['text']};"
        )
        total_row.addWidget(total_lbl)
        total_row.addStretch()
        total_row.addWidget(total_val)
        sl.addLayout(total_row)

        # Mini health indicators
        if entries:
            health_row = QHBoxLayout()
            health_row.setSpacing(20)
            for label, count, color in [
                ("Breached", len(breached), THEME['danger']),
                ("Weak",     len(weak),     THEME['warn']),
                ("Healthy",  len(entries) - len(weak) - len(breached), THEME['success']),
            ]:
                item = QVBoxLayout()
                item.setSpacing(2)
                cnt = QLabel(str(count))
                cnt.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 16px; "
                    f"font-weight: 700; color: {color};"
                )
                lab = QLabel(label.upper())
                lab.setStyleSheet(
                    f"font-size: 9px; color: {THEME['text_mute']}; "
                    f"letter-spacing: 1.5px; font-weight: 600;"
                )
                item.addWidget(cnt)
                item.addWidget(lab)
                health_row.addLayout(item)
            health_row.addStretch()
            sl.addLayout(health_row)

        self.layout_main.addWidget(stat_card)

        # Recent activity
        try:
            audit = session.db.get_audit(limit=4)
        except Exception:
            audit = []

        if audit:
            recent_label = QLabel("RECENT ACTIVITY")
            recent_label.setStyleSheet(
                f"font-size: 10px; color: {THEME['text_mute']}; "
                f"letter-spacing: 2px; font-weight: 600; padding-top: 8px;"
            )
            self.layout_main.addWidget(recent_label)

            color_map = {
                "INIT": THEME['accent'], "UNLOCK": THEME['success'],
                "ADD": THEME['accent'], "EDIT": THEME['warn'],
                "DELETE": THEME['danger'], "CHANGE_PW": THEME['warn'],
                "LOCK": THEME['text_dim'], "EXIT": THEME['text_dim'],
            }
            for ts, action, detail in audit:
                row = QHBoxLayout()
                row.setSpacing(10)
                # Time ago
                rel = self._relative_time(ts)
                rt = QLabel(rel)
                rt.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 10px; "
                    f"color: {THEME['text_mute']}; min-width: 70px;"
                )
                # Action chip
                ac = color_map.get(action, THEME['text_dim'])
                chip = QLabel(action)
                chip.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 9px; "
                    f"font-weight: 700; color: {ac}; letter-spacing: 1px; "
                    f"min-width: 60px;"
                )
                # Detail (truncated)
                d = detail if len(detail) < 36 else detail[:33] + "..."
                dl = QLabel(d)
                dl.setStyleSheet(f"color: {THEME['text']}; font-size: 12px;")
                row.addWidget(rt)
                row.addWidget(chip)
                row.addWidget(dl, 1)
                self.layout_main.addLayout(row)

        self.layout_main.addStretch()

        # Tip card at the bottom
        tip_card = QFrame()
        tip_card.setObjectName("card")
        tl = QHBoxLayout(tip_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(12)

        bolt = QLabel("⚡")
        bolt.setStyleSheet(f"color: {THEME['accent']}; font-size: 16px;")
        tl.addWidget(bolt)

        # Pick a contextual tip
        tip = self._contextual_tip(entries, breached, weak)
        tip_label = QLabel(tip)
        tip_label.setStyleSheet(
            f"color: {THEME['text_dim']}; font-size: 12px;"
        )
        tip_label.setWordWrap(True)
        tl.addWidget(tip_label, 1)

        self.layout_main.addWidget(tip_card)

    @staticmethod
    def _relative_time(iso: str) -> str:
        try:
            dt = datetime.datetime.fromisoformat(iso)
            delta = datetime.datetime.utcnow() - dt
            seconds = int(delta.total_seconds())
            if seconds < 60: return f"{seconds}s ago"
            if seconds < 3600: return f"{seconds // 60}m ago"
            if seconds < 86400: return f"{seconds // 3600}h ago"
            return f"{seconds // 86400}d ago"
        except Exception:
            return "—"

    @staticmethod
    def _contextual_tip(entries, breached, weak) -> str:
        if not entries:
            return "Add your first entry — click \"+ New Entry\" or press Ctrl+N."
        if breached:
            return f"{len(breached)} entries appear in known breaches. Open Health to review."
        if weak:
            return f"{len(weak)} weak passwords detected. Consider regenerating them."
        if len(entries) < 5:
            return "Add more entries to make full use of your vault."
        return "Your vault looks healthy. Stay vigilant — review Health monthly."

    def _field_row(self, label: str, value: str, copyable=False, link=False, mono=False):
        f = QFrame()
        l = QVBoxLayout(f)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        lab = QLabel(label)
        lab.setStyleSheet(f"font-size: 10px; color: {THEME['text_mute']}; letter-spacing: 2px; font-weight: 600;")
        l.addWidget(lab)
        row = QHBoxLayout()
        val = QLabel(value or "—")
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        font_style = "font-family: 'JetBrains Mono', monospace;" if mono else ""
        color = THEME['accent'] if link else THEME['text']
        val.setStyleSheet(f"{font_style} font-size: 13px; color: {color};")
        row.addWidget(val, 1)
        if copyable and value:
            copy = QPushButton("Copy")
            copy.setObjectName("icon_btn")
            # Title-case the field label for the toast (e.g. "USERNAME" -> "Username")
            toast_label = label.title()
            copy.clicked.connect(lambda: self._copy_with_clear(value, toast_label))
            row.addWidget(copy)
        l.addLayout(row)
        return f

    def _password_row(self, password: str):
        f = QFrame()
        l = QVBoxLayout(f)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        lab = QLabel("PASSWORD")
        lab.setStyleSheet(f"font-size: 10px; color: {THEME['text_mute']}; letter-spacing: 2px; font-weight: 600;")
        l.addWidget(lab)
        row = QHBoxLayout()
        self.pw_label = QLabel("•" * 16)
        self.pw_label.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 14px; color: {THEME['text']};"
        )
        self.pw_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._pw_visible = False
        self._pw_real = password
        toggle = QPushButton("Show")
        toggle.setObjectName("icon_btn")
        toggle.setCheckable(True)
        def flip(checked):
            self._pw_visible = checked
            self.pw_label.setText(password if checked else "•" * 16)
            toggle.setText("Hide" if checked else "Show")
        toggle.toggled.connect(flip)
        copy = QPushButton("Copy")
        copy.setObjectName("icon_btn")
        copy.clicked.connect(lambda: self._copy_with_clear(password, "Password"))
        row.addWidget(self.pw_label, 1)
        row.addWidget(toggle)
        row.addWidget(copy)
        l.addLayout(row)
        return f

    def _notes_block(self, notes: str):
        f = QFrame()
        l = QVBoxLayout(f)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        lab = QLabel("NOTES")
        lab.setStyleSheet(f"font-size: 10px; color: {THEME['text_mute']}; letter-spacing: 2px; font-weight: 600;")
        l.addWidget(lab)
        body = QLabel(notes)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet(
            f"background-color: {THEME['bg_card']}; border: 1px solid {THEME['border']}; "
            f"border-radius: 6px; padding: 10px 12px; font-size: 12px; color: {THEME['text']};"
        )
        l.addWidget(body)
        return f

    def _totp_block(self, secret: str):
        f = QFrame()
        l = QHBoxLayout(f)
        l.setContentsMargins(0, 4, 0, 4)
        l.setSpacing(16)

        # Ring on the left
        self._totp_ring = TotpRing(secret)
        l.addWidget(self._totp_ring, alignment=Qt.AlignmentFlag.AlignVCenter)

        # Label + copy button on the right
        rcol = QVBoxLayout()
        rcol.setSpacing(6)
        lab = QLabel("TOTP CODE")
        lab.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600;"
        )
        hint = QLabel("Two-factor verification code, refreshes every 30 seconds")
        hint.setStyleSheet(f"color: {THEME['text_dim']}; font-size: 11px;")
        hint.setWordWrap(True)

        copy = QPushButton("Copy current code")
        copy.setObjectName("icon_btn")
        copy.clicked.connect(lambda: self._copy_with_clear(self._totp_ring.code, "TOTP code"))
        copy.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        rcol.addWidget(lab)
        rcol.addWidget(hint)
        rcol.addWidget(copy, alignment=Qt.AlignmentFlag.AlignLeft)
        l.addLayout(rcol, 1)
        return f

    def _copy_with_clear(self, text: str, label: str = "Copied"):
        QGuiApplication.clipboard().setText(text)
        show_toast(self, f"{label} copied · clears in {CLIPBOARD_CLEAR_SECONDS}s", "success")

        def clear():
            time.sleep(CLIPBOARD_CLEAR_SECONDS)
            try:
                if QGuiApplication.clipboard().text() == text:
                    QGuiApplication.clipboard().clear()
            except Exception:
                pass
        threading.Thread(target=clear, daemon=True).start()

    @staticmethod
    def _fmt_date(iso: str) -> str:
        try:
            dt = datetime.datetime.fromisoformat(iso)
            return dt.strftime("%b %d, %Y")
        except Exception:
            return iso[:10]


class VaultPage(QWidget):
    """Main vault page: search + list + detail."""

    def __init__(self, session: VaultSession):
        super().__init__()
        self.session = session
        self._build()
        self.refresh()
        # Show the welcome dashboard on first load
        self.detail.show_entry(None, self.session)

    def _build(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Left: list column
        left = QWidget()
        left.setObjectName("main_panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(28, 24, 16, 16)
        ll.setSpacing(14)

        # Header row
        head = QHBoxLayout()
        title = QLabel("Vault")
        title.setObjectName("page_title")
        sub = QLabel("All your encrypted credentials")
        sub.setObjectName("page_sub")
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        tcol.addWidget(title)
        tcol.addWidget(sub)
        head.addLayout(tcol, 1)

        add_btn = QPushButton("+  New Entry")
        add_btn.setObjectName("primary_btn")
        add_btn.clicked.connect(self._add_entry)
        head.addWidget(add_btn)
        ll.addLayout(head)

        # Quick stats strip
        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(8)
        self._build_stats_row()
        ll.addLayout(self.stats_row)

        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search title, username, URL, or category…")
        self.search.textChanged.connect(self._filter)
        ll.addWidget(self.search)

        # List with empty-state overlay
        self.list_stack = QStackedWidget()

        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.itemSelectionChanged.connect(self._on_select)
        self.list_stack.addWidget(self.list)

        # Empty state widget
        self.empty_state = self._build_empty_list_state()
        self.list_stack.addWidget(self.empty_state)

        ll.addWidget(self.list_stack, 1)

        layout.addWidget(left, 3)

        # Right: detail
        self.detail = DetailPanel()
        self.detail.edit_requested.connect(self._edit_entry)
        self.detail.delete_requested.connect(self._delete_entry)
        self.detail.back_requested.connect(self._go_back)
        layout.addWidget(self.detail, 2)

    def _go_back(self):
        """Clear list selection and return detail panel to dashboard."""
        self.list.clearSelection()
        self.detail.show_entry(None, self.session)

    def _build_empty_list_state(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(40, 20, 40, 40)
        v.addStretch()

        # A vault icon — composed from box drawing chars for cyberpunk feel
        icon = QLabel("◈")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(
            f"color: {THEME['accent']}; font-size: 64px; "
            f"font-family: 'JetBrains Mono', monospace;"
        )
        v.addWidget(icon)

        title = QLabel("Your vault is empty")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"color: {THEME['text']}; font-size: 18px; font-weight: 700; "
            f"padding-top: 12px;"
        )
        v.addWidget(title)

        sub = QLabel("Add your first credential to get started.\nEverything is encrypted with AES-256 before it touches your disk.")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet(
            f"color: {THEME['text_dim']}; font-size: 12px; padding-top: 6px;"
        )
        sub.setWordWrap(True)
        v.addWidget(sub)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn = QPushButton("+  Add your first entry")
        btn.setObjectName("primary_btn")
        btn.setMinimumHeight(40)
        btn.clicked.connect(self._add_entry)
        btn_row.addWidget(btn)
        btn_row.addStretch()
        v.addSpacing(16)
        v.addLayout(btn_row)

        v.addStretch()
        return w

    def _build_stats_row(self):
        """Compact stats: total / favorites / breached / weak."""
        # Clear existing — hide and reparent immediately so stale widgets
        # don't render on the next paint while waiting for deleteLater
        while self.stats_row.count():
            item = self.stats_row.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        entries = self.session.all()
        favorites = sum(1 for e in entries if e.favorite)
        breached = sum(1 for e in entries if e.breached)
        weak = sum(1 for e in entries if e.strength < 50)

        def make_chip(label, value, color):
            chip = QFrame()
            chip.setStyleSheet(f"""
                QFrame {{
                    background-color: {THEME['bg_card']};
                    border: 1px solid {THEME['border']};
                    border-radius: 6px;
                }}
            """)
            cl = QHBoxLayout(chip)
            cl.setContentsMargins(12, 8, 14, 8)
            cl.setSpacing(8)
            v = QLabel(str(value))
            v.setStyleSheet(
                f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
                f"font-weight: 700; color: {color}; background: transparent; border: none;"
            )
            l = QLabel(label.upper())
            l.setStyleSheet(
                f"font-size: 9px; color: {THEME['text_mute']}; "
                f"letter-spacing: 1.5px; font-weight: 600; "
                f"background: transparent; border: none;"
            )
            cl.addWidget(v)
            cl.addWidget(l)
            return chip

        self.stats_row.addWidget(make_chip("Total", len(entries), THEME['text']))
        self.stats_row.addWidget(make_chip("Favorites", favorites, THEME['warn']))
        self.stats_row.addWidget(make_chip(
            "Breached", breached,
            THEME['danger'] if breached else THEME['success']))
        self.stats_row.addWidget(make_chip(
            "Weak", weak,
            THEME['warn'] if weak else THEME['success']))
        self.stats_row.addStretch()

    def refresh(self):
        self.list.clear()
        entries = sorted(
            self.session.all(),
            key=lambda e: (not e.favorite, e.title.lower())
        )
        for e in entries:
            item = QListWidgetItem(self.list)
            widget = EntryListItem(e)
            item.setSizeHint(QSize(0, 64))
            item.setData(Qt.ItemDataRole.UserRole, e.id)
            self.list.addItem(item)
            self.list.setItemWidget(item, widget)
        # Swap list/empty depending on whether there are entries
        self.list_stack.setCurrentIndex(1 if not entries else 0)
        # Refresh the stats strip
        self._build_stats_row()
        # Refresh the dashboard if nothing is selected
        if self.detail.entry is None:
            self.detail.show_entry(None, self.session)
        self._filter()

    def _filter(self):
        q = self.search.text().lower().strip()
        for i in range(self.list.count()):
            item = self.list.item(i)
            entry_id = item.data(Qt.ItemDataRole.UserRole)
            entry = self.session.get(entry_id)
            visible = True
            if q and entry:
                visible = (q in entry.title.lower() or q in entry.username.lower()
                           or q in (entry.url or "").lower() or q in (entry.category or "").lower())
            item.setHidden(not visible)

    def _on_select(self):
        items = self.list.selectedItems()
        if not items:
            self.detail.show_entry(None, self.session)
            return
        entry_id = items[0].data(Qt.ItemDataRole.UserRole)
        entry = self.session.get(entry_id)
        self.detail.show_entry(entry, self.session)

    def _add_entry(self):
        dlg = EntryDialog(self.session, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            show_toast(self, "Entry added to vault", "success")

    def _edit_entry(self, entry: Entry):
        dlg = EntryDialog(self.session, entry=entry, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.detail.show_entry(self.session.get(entry.id), self.session)
            show_toast(self, f"\"{entry.title}\" updated", "success")

    def _delete_entry(self, entry: Entry):
        confirm = QMessageBox(self)
        confirm.setWindowTitle("Delete entry")
        confirm.setText(f"Delete \"{entry.title}\"? This cannot be undone.")
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        confirm.setStyleSheet(f"QLabel {{ color: {THEME['text']}; }}")
        if confirm.exec() == QMessageBox.StandardButton.Yes:
            title = entry.title
            self.session.delete_entry(entry.id)
            self.session.db.log_audit("DELETE", f"Entry: {title}")
            self.refresh()
            self.detail.show_entry(None, self.session)
            show_toast(self, f"\"{title}\" deleted", "warn")