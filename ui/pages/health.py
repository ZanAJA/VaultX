"""Health page — vault hygiene metrics and breach checking."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QScrollArea, QMessageBox, QApplication,
)

from ..theme import THEME

try:
    from vaultx_core import VaultSession, CryptoEngine
except ImportError:
    from ...vaultx_core import VaultSession, CryptoEngine


class HealthPage(QWidget):
    def __init__(self, session: VaultSession):
        super().__init__()
        self.session = session
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)

        title = QLabel("Health Report")
        title.setObjectName("page_title")
        sub = QLabel("Overview of your password hygiene")
        sub.setObjectName("page_sub")
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(8)

        report = self.session.health_report()

        # Metrics
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(14)

        def metric(label, value, color=None):
            f = QFrame()
            f.setObjectName("metric_card")
            l = QVBoxLayout(f)
            l.setSpacing(6)
            lbl = QLabel(label.upper())
            lbl.setStyleSheet(
                f"font-size: 10px; color: {THEME['text_mute']}; letter-spacing: 2px; font-weight: 600;"
            )
            val = QLabel(str(value))
            val.setStyleSheet(
                f"font-family: 'JetBrains Mono', monospace; font-size: 30px; "
                f"font-weight: 700; color: {color or THEME['text']};"
            )
            l.addWidget(lbl)
            l.addWidget(val)
            return f

        metrics_row.addWidget(metric("Total entries", report['total']))
        metrics_row.addWidget(metric("Weak passwords", len(report['weak']),
                                      THEME['warn'] if report['weak'] else THEME['success']))
        metrics_row.addWidget(metric("Reused passwords", len(report['reused']),
                                      THEME['warn'] if report['reused'] else THEME['success']))
        metrics_row.addWidget(metric("Breached", len(report['breached']),
                                      THEME['danger'] if report['breached'] else THEME['success']))
        metrics_row.addWidget(metric("Stale (>90d)", len(report['old']),
                                      THEME['warn'] if report['old'] else THEME['success']))

        layout.addLayout(metrics_row)
        layout.addSpacing(8)

        # Lists
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setSpacing(16)
        il.setContentsMargins(0, 0, 0, 0)

        if report['weak']:
            il.addWidget(self._section("Weak passwords",
                                        [(e.title, e.username) for e in report['weak']],
                                        THEME['warn']))
        if report['breached']:
            il.addWidget(self._section("Breached passwords",
                                        [(e.title, e.username) for e in report['breached']],
                                        THEME['danger']))
        if report['reused']:
            il.addWidget(self._section("Reused passwords",
                                        [(", ".join(titles), f"{len(titles)} entries")
                                         for titles in report['reused'].values()],
                                        THEME['warn']))
        if report['old']:
            il.addWidget(self._section("Stale passwords (>90 days)",
                                        [(e.title, e.username) for e in report['old']],
                                        THEME['text_dim']))

        if not (report['weak'] or report['breached'] or report['reused'] or report['old']):
            ok = QLabel("✓  All clear — your vault looks healthy")
            ok.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ok.setStyleSheet(
                f"font-size: 14px; color: {THEME['success']}; padding: 40px;"
            )
            il.addWidget(ok)

        il.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        # Action buttons
        actions = QHBoxLayout()
        check_btn = QPushButton("Run Breach Check on All")
        check_btn.setObjectName("secondary_btn")
        check_btn.clicked.connect(self._breach_check)
        actions.addStretch()
        actions.addWidget(check_btn)
        layout.addLayout(actions)

    def _section(self, title, items, color):
        f = QFrame()
        f.setObjectName("card")
        l = QVBoxLayout(f)
        l.setContentsMargins(20, 16, 20, 16)
        l.setSpacing(8)
        h = QLabel(title)
        h.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {color}; "
            f"letter-spacing: 0.5px;"
        )
        l.addWidget(h)
        for primary, secondary in items[:20]:
            row = QHBoxLayout()
            p = QLabel(primary)
            p.setStyleSheet(f"color: {THEME['text']}; font-size: 13px;")
            s = QLabel(secondary or "")
            s.setStyleSheet(f"color: {THEME['text_dim']}; font-size: 11px; font-family: 'JetBrains Mono', monospace;")
            row.addWidget(p, 1)
            row.addWidget(s)
            l.addLayout(row)
        return f

    def _breach_check(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Breach check")
        msg.setText(
            "This will check each password against the HaveIBeenPwned database.\n"
            "Only hash prefixes are sent (k-anonymity). Continue?"
        )
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if msg.exec() != QMessageBox.StandardButton.Yes:
            return

        progress = QMessageBox(self)
        progress.setWindowTitle("Checking...")
        progress.setText("Checking passwords against HaveIBeenPwned...")
        progress.setStandardButtons(QMessageBox.StandardButton.NoButton)
        progress.show()
        QApplication.processEvents()

        breached_count = 0
        for entry in self.session.all():
            is_breached, _ = CryptoEngine.check_breach(entry.password)
            if is_breached != entry.breached:
                entry.breached = is_breached
                self.session.save_entry(entry)
            if is_breached:
                breached_count += 1
            QApplication.processEvents()

        progress.close()
        QMessageBox.information(
            self, "Breach check complete",
            f"Scanned {len(self.session.all())} entries.\n"
            f"{breached_count} found in known breaches."
        )


