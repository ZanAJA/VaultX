"""Audit log page — recent vault activity."""

import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QScrollArea,
)

from ..theme import THEME

try:
    from vaultx_core import VaultSession
except ImportError:
    from ...vaultx_core import VaultSession


class AuditPage(QWidget):
    def __init__(self, session: VaultSession):
        super().__init__()
        self.session = session
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(16)

        title = QLabel("Audit Log")
        title.setObjectName("page_title")
        sub = QLabel("Recent activity in your vault")
        sub.setObjectName("page_sub")
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setSpacing(2)
        il.setContentsMargins(0, 0, 0, 0)

        events = self.session.db.get_audit(limit=200)
        if not events:
            empty_box = QFrame()
            ev = QVBoxLayout(empty_box)
            ev.setContentsMargins(0, 60, 0, 60)
            icon = QLabel("○")
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.setStyleSheet(
                f"color: {THEME['accent']}; font-size: 56px; "
                f"font-family: 'JetBrains Mono', monospace;"
            )
            ev.addWidget(icon)
            t = QLabel("Nothing logged yet")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setStyleSheet(
                f"color: {THEME['text']}; font-size: 16px; font-weight: 600; "
                f"padding-top: 10px;"
            )
            ev.addWidget(t)
            s = QLabel("Add or edit entries — events will show up here.")
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            s.setStyleSheet(
                f"color: {THEME['text_dim']}; font-size: 12px; padding-top: 4px;"
            )
            ev.addWidget(s)
            il.addWidget(empty_box)
        else:
            color_map = {
                "INIT": THEME['accent'], "UNLOCK": THEME['success'],
                "ADD": THEME['accent'], "EDIT": THEME['warn'],
                "DELETE": THEME['danger'], "CHANGE_PW": THEME['warn'],
            }
            for ts, action, detail in events:
                row = QFrame()
                row.setStyleSheet(
                    f"border-bottom: 1px solid {THEME['border']};"
                )
                rl = QHBoxLayout(row)
                rl.setContentsMargins(0, 10, 0, 10)

                ts_label = QLabel(self._fmt(ts))
                ts_label.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 11px; "
                    f"color: {THEME['text_mute']}; min-width: 160px;"
                )
                rl.addWidget(ts_label)

                act_color = color_map.get(action, THEME['text_dim'])
                act = QLabel(action)
                act.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 11px; "
                    f"font-weight: 700; color: {act_color}; min-width: 100px; "
                    f"letter-spacing: 1px;"
                )
                rl.addWidget(act)

                d = QLabel(detail)
                d.setStyleSheet(f"color: {THEME['text']}; font-size: 12px;")
                rl.addWidget(d, 1)

                il.addWidget(row)

        il.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

    @staticmethod
    def _fmt(iso):
        try:
            dt = datetime.datetime.fromisoformat(iso)
            return dt.strftime("%Y-%m-%d  %H:%M:%S")
        except Exception:
            return iso


