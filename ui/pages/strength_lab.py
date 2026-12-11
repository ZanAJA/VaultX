"""Strength Lab page — interactive crack-time analyzer."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QLineEdit, QScrollArea, QSizePolicy,
)

from ..theme import THEME
from ..crack_time import CrackTimeEstimator


class StrengthLabPage(QWidget):
    """Real-time password crack-time analyzer.

    User types a password; we display entropy, verdict, and crack time across
    five attack scenarios. Useful for understanding *why* a password is weak.
    """

    def __init__(self):
        super().__init__()
        self._build()
        self._update("")

    def _build(self):
        # Outer layout — just holds the scroll area
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        # Inner content widget that the scroll area scrolls
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(18)

        # Header
        title = QLabel("Strength Lab")
        title.setObjectName("page_title")
        sub = QLabel("Type any password to see how long it would take to crack")
        sub.setObjectName("page_sub")
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(8)

        # Input card — fixed height so it doesn't collapse
        input_card = QFrame()
        input_card.setObjectName("card")
        input_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ic = QVBoxLayout(input_card)
        ic.setContentsMargins(20, 18, 20, 18)
        ic.setSpacing(10)

        in_lab = QLabel("ENTER PASSWORD")
        in_lab.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600;"
        )
        in_lab.setFixedHeight(16)
        ic.addWidget(in_lab)

        # Input row: text field + show/hide + clear
        row = QHBoxLayout()
        row.setSpacing(8)
        self.pw_input = QLineEdit()
        self.pw_input.setObjectName("mono")
        self.pw_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_input.setPlaceholderText("Try a password — won't be saved or sent anywhere")
        self.pw_input.setFixedHeight(42)
        self.pw_input.textChanged.connect(self._update)

        self.toggle = QPushButton("Show")
        self.toggle.setObjectName("icon_btn")
        self.toggle.setCheckable(True)
        self.toggle.setFixedHeight(42)
        self.toggle.toggled.connect(self._toggle_visibility)

        clear = QPushButton("Clear")
        clear.setObjectName("icon_btn")
        clear.setFixedHeight(42)
        clear.clicked.connect(lambda: self.pw_input.setText(""))

        row.addWidget(self.pw_input, 1)
        row.addWidget(self.toggle)
        row.addWidget(clear)
        ic.addLayout(row)

        # Privacy reassurance
        privacy = QLabel("◆  This analysis runs entirely locally. Nothing leaves your device.")
        privacy.setStyleSheet(
            f"color: {THEME['text_mute']}; font-size: 11px; "
            f"font-family: 'JetBrains Mono', monospace;"
        )
        privacy.setFixedHeight(16)
        ic.addWidget(privacy)

        layout.addWidget(input_card)

        # Big verdict banner — fixed height so 36px text fits
        self.verdict_card = QFrame()
        self.verdict_card.setObjectName("card")
        self.verdict_card.setFixedHeight(120)
        self.verdict_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        vc = QVBoxLayout(self.verdict_card)
        vc.setContentsMargins(24, 16, 24, 16)
        vc.setSpacing(8)

        small_lab = QLabel("VERDICT  ·  Time to crack against an offline fast-hash attack")
        small_lab.setStyleSheet(
            f"font-size: 9px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600;"
        )
        small_lab.setFixedHeight(14)
        vc.addWidget(small_lab)

        verdict_row = QHBoxLayout()
        verdict_row.setSpacing(20)

        # Big time value
        self.big_time = QLabel("—")
        self.big_time.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 32px; "
            f"font-weight: 700; color: {THEME['text']};"
        )
        self.big_time.setMinimumHeight(48)
        self.big_time.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        verdict_row.addWidget(self.big_time)

        verdict_row.addStretch()

        # Verdict label (right side)
        verdict_col = QVBoxLayout()
        verdict_col.setSpacing(4)
        self.big_verdict = QLabel("—")
        self.big_verdict.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
            f"font-weight: 700; color: {THEME['text_mute']}; "
            f"letter-spacing: 1.5px;"
        )
        self.big_verdict.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        verdict_col.addWidget(self.big_verdict)

        self.entropy_label = QLabel("0.0 bits of entropy")
        self.entropy_label.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 11px; "
            f"color: {THEME['text_dim']};"
        )
        self.entropy_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        verdict_col.addWidget(self.entropy_label)
        verdict_row.addLayout(verdict_col)

        vc.addLayout(verdict_row)

        layout.addWidget(self.verdict_card)

        # Scenarios breakdown
        scenarios_label = QLabel("CRACK TIME BY ATTACK SCENARIO")
        scenarios_label.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600; padding-top: 6px;"
        )
        scenarios_label.setFixedHeight(24)
        layout.addWidget(scenarios_label)

        # Container for scenario rows
        self.scenario_rows = {}
        for key, label, rate, desc in CrackTimeEstimator.SCENARIOS:
            card = self._make_scenario_row(key, label, rate, desc)
            layout.addWidget(card)

        # Educational footer
        footer = QLabel(
            "All crack-time estimates assume the attacker knows your character classes "
            "and length. Real-world attacks can be slower (or faster) depending on "
            "specific hardware, hash algorithm, and dictionary attacks. Treat this as "
            "an order-of-magnitude estimate."
        )
        footer.setStyleSheet(
            f"color: {THEME['text_mute']}; font-size: 11px; padding-top: 8px;"
        )
        footer.setWordWrap(True)
        layout.addWidget(footer)
        layout.addStretch()

    def _make_scenario_row(self, key, label, rate, desc):
        """One scenario row: label on left, time on right."""
        card = QFrame()
        card.setFixedHeight(64)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME['bg_card']};
                border: 1px solid {THEME['border']};
                border-radius: 8px;
            }}
            QLabel {{ background: transparent; border: none; }}
        """)
        l = QHBoxLayout(card)
        l.setContentsMargins(18, 12, 18, 12)
        l.setSpacing(14)

        # Left: label + description
        left = QVBoxLayout()
        left.setSpacing(2)
        name = QLabel(label)
        name.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {THEME['text']};"
        )
        d = QLabel(desc)
        d.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_dim']};"
        )
        left.addWidget(name)
        left.addWidget(d)
        l.addLayout(left, 1)

        # Middle: rate
        rate_str = self._fmt_rate(rate)
        rate_lab = QLabel(rate_str)
        rate_lab.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 11px; "
            f"color: {THEME['text_mute']}; min-width: 130px;"
        )
        rate_lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(rate_lab)

        # Right: time value
        time_val = QLabel("—")
        time_val.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 16px; "
            f"font-weight: 700; color: {THEME['text']}; min-width: 130px;"
        )
        time_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        l.addWidget(time_val)

        self.scenario_rows[key] = time_val
        return card

    @staticmethod
    def _fmt_rate(rate: int) -> str:
        if rate >= 1e12: return f"{rate/1e12:.0f}T guesses/sec"
        if rate >= 1e9:  return f"{rate/1e9:.0f}B guesses/sec"
        if rate >= 1e6:  return f"{rate/1e6:.0f}M guesses/sec"
        if rate >= 1e3:  return f"{rate/1e3:.0f}K guesses/sec"
        return f"{rate} guesses/sec"

    def _toggle_visibility(self, checked: bool):
        self.pw_input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.toggle.setText("Hide" if checked else "Show")

    def _update(self, text: str):
        result = CrackTimeEstimator.estimate(text)

        # Verdict colors and labels
        verdict = result["verdict"]
        color = CrackTimeEstimator.verdict_color(verdict)
        label = CrackTimeEstimator.verdict_label(verdict)

        # Big time = the offline_fast scenario (the realistic threat)
        if not text:
            self.big_time.setText("—")
        else:
            self.big_time.setText(
                CrackTimeEstimator.format_duration(result["scenarios"]["offline_fast"])
            )
        self.big_time.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 36px; "
            f"font-weight: 700; color: {color};"
        )

        self.big_verdict.setText(label)
        self.big_verdict.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
            f"font-weight: 700; color: {color}; letter-spacing: 1.5px;"
        )

        # Verdict card border picks up the verdict color too
        self.verdict_card.setStyleSheet(f"""
            QFrame#card {{
                background-color: {THEME['bg_card']};
                border: 1px solid {color};
                border-radius: 10px;
            }}
        """)

        # Entropy label
        if text:
            ent_str = f"{result['entropy']:.1f} bits of entropy"
            if result["is_common"]:
                ent_str += "  ·  found in common-passwords list"
            self.entropy_label.setText(ent_str)
        else:
            self.entropy_label.setText("0.0 bits of entropy")

        # Update each scenario row
        for key, time_val_widget in self.scenario_rows.items():
            if not text:
                time_val_widget.setText("—")
                time_val_widget.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 16px; "
                    f"font-weight: 700; color: {THEME['text_mute']}; min-width: 130px;"
                )
            else:
                seconds = result["scenarios"][key]
                time_val_widget.setText(CrackTimeEstimator.format_duration(seconds))
                # Color each row's value by its own danger level
                if seconds < 60:
                    c = THEME['danger']
                elif seconds < 86400:
                    c = THEME['warn']
                elif seconds < 86400 * 365:
                    c = THEME['warn']
                elif seconds < 86400 * 365 * 100:
                    c = THEME['success']
                else:
                    c = THEME['accent']
                time_val_widget.setStyleSheet(
                    f"font-family: 'JetBrains Mono', monospace; font-size: 16px; "
                    f"font-weight: 700; color: {c}; min-width: 130px;"
                )


