"""Modal dialogs: password generator and entry add/edit."""

import base64
import datetime
import re
import secrets
from typing import Optional
from urllib.parse import urlparse, parse_qs, unquote

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QDialog, QFrame, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QLineEdit, QPushButton, QCheckBox, QSpinBox, QComboBox, QPlainTextEdit,
    QSlider, QSizePolicy, QMessageBox, QRadioButton, QButtonGroup,
)

from .theme import THEME
from .widgets import StrengthBar
from .crack_time import CrackTimeEstimator

try:
    from vaultx_core import VaultSession, Entry, CryptoEngine
except ImportError:
    from ..vaultx_core import VaultSession, Entry, CryptoEngine


# ─────────────────────────────────────────────────────────────────────────────
# Base32 helpers for TOTP secrets
# ─────────────────────────────────────────────────────────────────────────────

# Base32 alphabet for TOTP (RFC 4648 — same one Google Authenticator uses)
_BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
_BASE32_RE = re.compile(r"^[A-Z2-7]+=*$")


def normalize_base32(text: str) -> str:
    """Strip whitespace and uppercase a Base32-looking string."""
    if not text:
        return ""
    # TOTP secrets often include spaces every 4 chars for readability — strip them
    return re.sub(r"\s+", "", text).upper()


def is_valid_base32(text: str) -> bool:
    """Return True if `text` decodes as Base32 and yields nonzero bytes."""
    if not text:
        return False
    cleaned = normalize_base32(text)
    if not _BASE32_RE.match(cleaned):
        return False
    # Pad to a multiple of 8 — TOTP secrets are often missing padding
    padding_needed = (-len(cleaned)) % 8
    padded = cleaned + ("=" * padding_needed)
    try:
        decoded = base64.b32decode(padded, casefold=False)
    except Exception:
        return False
    return len(decoded) > 0


def encode_to_base32(raw_text: str) -> str:
    """Encode arbitrary text/bytes as a Base32 string suitable for TOTP."""
    if not raw_text:
        return ""
    encoded = base64.b32encode(raw_text.encode("utf-8")).decode("ascii")
    # Strip padding — most TOTP UIs display secrets without it
    return encoded.rstrip("=")


def encode_hex_to_base32(hex_text: str) -> Optional[str]:
    """Convert a hex-encoded string to Base32. Returns None if not valid hex."""
    cleaned = re.sub(r"\s+", "", hex_text)
    # Must be even-length hex digits
    if not re.match(r"^[0-9a-fA-F]+$", cleaned) or len(cleaned) % 2 != 0:
        return None
    try:
        raw = bytes.fromhex(cleaned)
    except ValueError:
        return None
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def extract_secret_from_otpauth_uri(uri: str) -> Optional[str]:
    """Pull the secret parameter out of an `otpauth://totp/...?secret=...` URI."""
    if not uri or "otpauth://" not in uri:
        return None
    try:
        parsed = urlparse(uri.strip())
        if parsed.scheme != "otpauth" or parsed.netloc.lower() != "totp":
            return None
        params = parse_qs(parsed.query)
        secret = params.get("secret", [None])[0]
        if not secret:
            return None
        secret = unquote(secret).strip()
        return normalize_base32(secret) if is_valid_base32(secret) else None
    except Exception:
        return None


def generate_random_base32_secret(byte_length: int = 20) -> str:
    """Make a fresh random TOTP secret. 20 bytes = 160 bits, the RFC default."""
    raw = secrets.token_bytes(byte_length)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


# ─────────────────────────────────────────────────────────────────────────────
# Base32 encoder dialog — converts other formats to TOTP-ready Base32
# ─────────────────────────────────────────────────────────────────────────────

class Base32EncoderDialog(QDialog):
    """Helps the user produce a valid Base32 TOTP secret from any input.

    Four modes:
      - Paste otpauth:// URI (from a QR code)
      - Paste raw text — encode as Base32
      - Paste hex bytes — convert to Base32
      - Generate a fresh random secret
    """

    def __init__(self, parent=None, initial_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Base32 Encoder")
        self.setMinimumWidth(520)
        self.result_secret = ""
        self._build()
        if initial_text:
            self.input_box.setPlainText(initial_text)
            self._auto_detect_mode(initial_text)

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel("Encode TOTP Secret")
        title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {THEME['text']};"
        )
        layout.addWidget(title)

        sub = QLabel(
            "Paste whatever your authenticator setup gave you. "
            "VaultX will convert it to the Base32 format TOTP requires."
        )
        sub.setStyleSheet(f"color: {THEME['text_dim']}; font-size: 12px;")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        # Mode selector
        mode_label = QLabel("INPUT TYPE")
        mode_label.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600; padding-top: 4px;"
        )
        layout.addWidget(mode_label)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.mode_group = QButtonGroup(self)
        self.modes = {}
        for key, label in [
            ("uri",    "QR / otpauth:// URI"),
            ("text",   "Raw text"),
            ("hex",    "Hex bytes"),
            ("random", "Generate new"),
        ]:
            rb = QRadioButton(label)
            rb.setStyleSheet(f"color: {THEME['text']}; font-size: 12px;")
            self.mode_group.addButton(rb)
            mode_row.addWidget(rb)
            self.modes[key] = rb
        self.modes["uri"].setChecked(True)
        for rb in self.modes.values():
            rb.toggled.connect(self._on_mode_changed)
        mode_row.addStretch()
        layout.addLayout(mode_row)

        # Input box
        self.input_box = QPlainTextEdit()
        self.input_box.setObjectName("mono")
        self.input_box.setPlaceholderText(
            "otpauth://totp/Example:alice@example.com?secret=JBSWY3DPEHPK3PXP&issuer=Example"
        )
        self.input_box.setMaximumHeight(90)
        self.input_box.textChanged.connect(self._update_preview)
        layout.addWidget(self.input_box)

        # Result preview card
        self.preview_card = QFrame()
        self.preview_card.setObjectName("card")
        pc = QVBoxLayout(self.preview_card)
        pc.setContentsMargins(16, 14, 16, 14)
        pc.setSpacing(6)

        result_lab = QLabel("BASE32 OUTPUT")
        result_lab.setStyleSheet(
            f"font-size: 10px; color: {THEME['text_mute']}; "
            f"letter-spacing: 2px; font-weight: 600;"
        )
        pc.addWidget(result_lab)

        self.preview_value = QLabel("—")
        self.preview_value.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
            f"font-weight: 600; color: {THEME['accent']};"
        )
        self.preview_value.setWordWrap(True)
        self.preview_value.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        pc.addWidget(self.preview_value)

        self.preview_status = QLabel("")
        self.preview_status.setStyleSheet(
            f"font-size: 11px; color: {THEME['text_dim']}; padding-top: 2px;"
        )
        pc.addWidget(self.preview_status)

        layout.addWidget(self.preview_card)

        layout.addStretch()

        # Buttons
        btns = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary_btn")
        cancel.clicked.connect(self.reject)
        self.use_btn = QPushButton("Use This Secret")
        self.use_btn.setObjectName("primary_btn")
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self._accept_with_secret)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(self.use_btn)
        layout.addLayout(btns)

        self._update_preview()

    def _current_mode(self) -> str:
        for key, rb in self.modes.items():
            if rb.isChecked():
                return key
        return "uri"

    def _on_mode_changed(self):
        mode = self._current_mode()
        placeholders = {
            "uri":    "otpauth://totp/Example:alice@example.com?secret=JBSWY3DPEHPK3PXP&issuer=Example",
            "text":   "Any text — will be encoded as UTF-8 then Base32",
            "hex":    "0123456789abcdef0123456789abcdef01234567",
            "random": "(input ignored — click Use This Secret to get a fresh secret)",
        }
        self.input_box.setPlaceholderText(placeholders.get(mode, ""))
        if mode == "random":
            # Pre-generate a secret and disable the input box
            self.input_box.setReadOnly(True)
            self.input_box.setPlainText("")
        else:
            self.input_box.setReadOnly(False)
        self._update_preview()

    def _auto_detect_mode(self, text: str):
        """Best-guess the input mode from the pasted text."""
        text = text.strip()
        if "otpauth://" in text:
            self.modes["uri"].setChecked(True)
        elif re.match(r"^[0-9a-fA-F\s]+$", text) and len(text.replace(" ", "")) >= 16:
            self.modes["hex"].setChecked(True)
        else:
            self.modes["text"].setChecked(True)

    def _update_preview(self):
        mode = self._current_mode()
        text = self.input_box.toPlainText().strip()

        result, status, status_color = self._compute(mode, text)
        self.result_secret = result

        if result:
            # Format Base32 in groups of 4 for readability
            display = " ".join(result[i:i+4] for i in range(0, len(result), 4))
            self.preview_value.setText(display)
            self.preview_value.setStyleSheet(
                f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
                f"font-weight: 600; color: {THEME['accent']};"
            )
        else:
            self.preview_value.setText("—")
            self.preview_value.setStyleSheet(
                f"font-family: 'JetBrains Mono', monospace; font-size: 14px; "
                f"font-weight: 600; color: {THEME['text_mute']};"
            )

        self.preview_status.setText(status)
        self.preview_status.setStyleSheet(
            f"font-size: 11px; color: {status_color}; padding-top: 2px;"
        )

        self.use_btn.setEnabled(bool(result))

    def _compute(self, mode: str, text: str) -> tuple:
        """Returns (result_secret, status_text, status_color)."""
        if mode == "random":
            # Always present a fresh secret in random mode
            secret = generate_random_base32_secret()
            return (
                secret,
                "✓  Fresh 160-bit random secret generated",
                THEME['success'],
            )

        if not text:
            return ("", "Paste your input above to see the Base32 output.",
                    THEME['text_dim'])

        if mode == "uri":
            secret = extract_secret_from_otpauth_uri(text)
            if secret:
                return (secret,
                        "✓  Secret extracted from otpauth:// URI",
                        THEME['success'])
            # Maybe they pasted just the secret without the wrapper
            cleaned = normalize_base32(text)
            if is_valid_base32(cleaned):
                return (cleaned,
                        "✓  Already valid Base32 — no conversion needed",
                        THEME['success'])
            return ("", "✕  Could not extract a valid secret from this URI",
                    THEME['danger'])

        if mode == "text":
            # Two cases: input is already Base32, or it's raw text to encode
            cleaned = normalize_base32(text)
            if is_valid_base32(cleaned):
                return (cleaned,
                        "✓  Input is already valid Base32 — no conversion needed",
                        THEME['success'])
            secret = encode_to_base32(text)
            if secret:
                return (secret, "✓  Encoded text as Base32", THEME['success'])
            return ("", "✕  Could not encode this input", THEME['danger'])

        if mode == "hex":
            secret = encode_hex_to_base32(text)
            if secret:
                return (secret, "✓  Converted hex bytes to Base32", THEME['success'])
            return ("", "✕  Input is not valid hex (need pairs of 0-9a-f)",
                    THEME['danger'])

        return ("", "", THEME['text_dim'])

    def _accept_with_secret(self):
        if self.result_secret:
            self.accept()


class GeneratorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Password Generator")
        self.setMinimumWidth(480)
        self.result_password = ""
        self._build()
        self._regen()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        title = QLabel("Generate Password")
        title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {THEME['text']};")
        layout.addWidget(title)

        # Result display
        result_frame = QFrame()
        result_frame.setObjectName("card")
        rl = QVBoxLayout(result_frame)
        rl.setContentsMargins(16, 16, 16, 16)

        self.pw_display = QLineEdit()
        self.pw_display.setObjectName("mono")
        self.pw_display.setReadOnly(True)
        self.pw_display.setStyleSheet(
            f"background-color: transparent; border: none; font-size: 16px; "
            f"color: {THEME['accent']}; padding: 4px;"
        )
        rl.addWidget(self.pw_display)

        sl = QHBoxLayout()
        self.strength = StrengthBar()
        self.strength_label = QLabel("")
        self.strength_label.setStyleSheet(f"font-size: 11px; color: {THEME['text_dim']};")
        sl.addWidget(self.strength, 1)
        sl.addWidget(self.strength_label)
        rl.addLayout(sl)

        # Crack-time estimate row
        self.crack_label = QLabel("")
        self.crack_label.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 10px; "
            f"color: {THEME['text_mute']}; padding-top: 4px;"
        )
        rl.addWidget(self.crack_label)

        layout.addWidget(result_frame)

        # Mode
        mode_l = QHBoxLayout()
        mode_label = QLabel("MODE")
        mode_label.setStyleSheet(f"font-size: 10px; letter-spacing: 2px; color: {THEME['text_mute']};")
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Random password", "Memorable passphrase"])
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        mode_l.addWidget(mode_label)
        mode_l.addWidget(self.mode_combo, 1)
        layout.addLayout(mode_l)

        # Random options
        self.random_opts = QFrame()
        ro = QVBoxLayout(self.random_opts)
        ro.setContentsMargins(0, 0, 0, 0)
        ro.setSpacing(10)

        len_l = QHBoxLayout()
        len_label = QLabel("LENGTH")
        len_label.setStyleSheet(f"font-size: 10px; letter-spacing: 2px; color: {THEME['text_mute']};")
        len_label.setMinimumWidth(80)
        self.length_slider = QSlider(Qt.Orientation.Horizontal)
        self.length_slider.setRange(8, 64)
        self.length_slider.setValue(20)
        self.length_slider.setStyleSheet(f"""
            QSlider::groove:horizontal {{ height: 4px; background: {THEME['border']}; border-radius: 2px; }}
            QSlider::handle:horizontal {{ background: {THEME['accent']}; width: 14px; height: 14px;
                margin: -5px 0; border-radius: 7px; }}
            QSlider::sub-page:horizontal {{ background: {THEME['accent']}; border-radius: 2px; }}
        """)
        self.length_value = QLabel("20")
        self.length_value.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; color: {THEME['accent']}; "
            f"font-size: 14px; min-width: 30px;"
        )
        self.length_slider.valueChanged.connect(lambda v: self.length_value.setText(str(v)))
        self.length_slider.valueChanged.connect(self._regen)
        len_l.addWidget(len_label)
        len_l.addWidget(self.length_slider, 1)
        len_l.addWidget(self.length_value)
        ro.addLayout(len_l)

        opts_grid = QHBoxLayout()
        self.cb_upper = QCheckBox("A-Z")
        self.cb_digits = QCheckBox("0-9")
        self.cb_symbols = QCheckBox("!@#$")
        self.cb_ambig = QCheckBox("Exclude 0O1lI")
        for cb, default in [(self.cb_upper, True), (self.cb_digits, True),
                             (self.cb_symbols, True), (self.cb_ambig, False)]:
            cb.setChecked(default)
            cb.toggled.connect(self._regen)
            opts_grid.addWidget(cb)
        opts_grid.addStretch()
        ro.addLayout(opts_grid)

        layout.addWidget(self.random_opts)

        # Passphrase options
        self.phrase_opts = QFrame()
        po = QHBoxLayout(self.phrase_opts)
        po.setContentsMargins(0, 0, 0, 0)
        wc_label = QLabel("WORDS")
        wc_label.setStyleSheet(f"font-size: 10px; letter-spacing: 2px; color: {THEME['text_mute']};")
        wc_label.setMinimumWidth(80)
        self.word_count = QSpinBox()
        self.word_count.setRange(3, 10)
        self.word_count.setValue(5)
        self.word_count.valueChanged.connect(self._regen)
        po.addWidget(wc_label)
        po.addWidget(self.word_count, 1)
        self.phrase_opts.setVisible(False)
        layout.addWidget(self.phrase_opts)

        layout.addStretch()

        # Buttons
        btns = QHBoxLayout()
        regen_btn = QPushButton("↻  Regenerate")
        regen_btn.setObjectName("secondary_btn")
        regen_btn.clicked.connect(self._regen)
        copy_btn = QPushButton("Copy")
        copy_btn.setObjectName("secondary_btn")
        copy_btn.clicked.connect(self._copy)
        use_btn = QPushButton("Use This Password")
        use_btn.setObjectName("primary_btn")
        use_btn.clicked.connect(self.accept)
        btns.addWidget(regen_btn)
        btns.addWidget(copy_btn)
        btns.addStretch()
        btns.addWidget(use_btn)
        layout.addLayout(btns)

    def _mode_changed(self, idx):
        self.random_opts.setVisible(idx == 0)
        self.phrase_opts.setVisible(idx == 1)
        self._regen()

    def _regen(self):
        if self.mode_combo.currentIndex() == 0:
            pw = CryptoEngine.generate_password(
                length=self.length_slider.value(),
                use_upper=self.cb_upper.isChecked(),
                use_digits=self.cb_digits.isChecked(),
                use_symbols=self.cb_symbols.isChecked(),
                exclude_ambiguous=self.cb_ambig.isChecked(),
            )
        else:
            pw = CryptoEngine.generate_passphrase(self.word_count.value())
        self.pw_display.setText(pw)
        score = CryptoEngine.password_strength(pw)
        self.strength.setScore(score)
        if score < 40: label = "Weak"
        elif score < 70: label = "Fair"
        elif score < 90: label = "Strong"
        else: label = "Excellent"
        self.strength_label.setText(f"{score}/100  {label}")
        # Crack-time estimate against offline fast-hash attack
        result = CrackTimeEstimator.estimate(pw)
        crack_time = CrackTimeEstimator.format_duration(result["scenarios"]["offline_fast"])
        verdict_label = CrackTimeEstimator.verdict_label(result["verdict"])
        verdict_color = CrackTimeEstimator.verdict_color(result["verdict"])
        self.crack_label.setText(
            f"⏱  Cracks in {crack_time}  ·  {verdict_label}  ·  {result['entropy']:.0f} bits"
        )
        self.crack_label.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 10px; "
            f"color: {verdict_color}; padding-top: 4px;"
        )
        self.result_password = pw

    def _copy(self):
        QGuiApplication.clipboard().setText(self.result_password)


class EntryDialog(QDialog):
    def __init__(self, session: VaultSession, entry: Optional[Entry] = None, parent=None):
        super().__init__(parent)
        self.session = session
        self.entry = entry
        self.setWindowTitle("Edit Entry" if entry else "Add Entry")
        self.setMinimumWidth(520)
        self._build()
        if entry:
            self._populate(entry)

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(28, 24, 28, 24)

        title = QLabel("Edit Entry" if self.entry else "New Entry")
        title.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {THEME['text']};")
        layout.addWidget(title)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        def lbl(text):
            l = QLabel(text)
            l.setStyleSheet(
                f"font-size: 10px; letter-spacing: 2px; color: {THEME['text_mute']}; font-weight: 600;"
            )
            return l

        self.title_in = QLineEdit()
        self.title_in.setPlaceholderText("e.g. GitHub")
        form.addRow(lbl("TITLE"), self.title_in)

        self.user_in = QLineEdit()
        self.user_in.setPlaceholderText("you@example.com")
        form.addRow(lbl("USERNAME / EMAIL"), self.user_in)

        # Password row with generate + show/hide
        pw_row = QHBoxLayout()
        self.pw_in = QLineEdit()
        self.pw_in.setObjectName("mono")
        self.pw_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_in.textChanged.connect(self._update_strength)
        toggle = QPushButton("👁")
        toggle.setObjectName("icon_btn")
        toggle.setCheckable(True)
        toggle.toggled.connect(lambda c: self.pw_in.setEchoMode(
            QLineEdit.EchoMode.Normal if c else QLineEdit.EchoMode.Password
        ))
        gen = QPushButton("Generate")
        gen.setObjectName("icon_btn")
        gen.clicked.connect(self._generate)
        pw_row.addWidget(self.pw_in, 1)
        pw_row.addWidget(toggle)
        pw_row.addWidget(gen)
        form.addRow(lbl("PASSWORD"), pw_row)

        self.strength = StrengthBar()
        self.strength_label = QLabel("Enter a password")
        self.strength_label.setStyleSheet(f"font-size: 11px; color: {THEME['text_dim']};")
        s_row = QHBoxLayout()
        s_row.addWidget(self.strength, 1)
        s_row.addWidget(self.strength_label)
        form.addRow(lbl(""), s_row)

        # Crack-time line
        self.crack_label = QLabel("")
        self.crack_label.setStyleSheet(
            f"font-family: 'JetBrains Mono', monospace; font-size: 10px; "
            f"color: {THEME['text_mute']};"
        )
        form.addRow(lbl(""), self.crack_label)

        self.url_in = QLineEdit()
        self.url_in.setPlaceholderText("https://...")
        form.addRow(lbl("URL"), self.url_in)

        self.cat_in = QComboBox()
        self.cat_in.setEditable(True)
        self.cat_in.addItems(["General", "Work", "Personal", "Finance", "Social", "Dev"])
        form.addRow(lbl("CATEGORY"), self.cat_in)

        self.notes_in = QPlainTextEdit()
        self.notes_in.setMaximumHeight(80)
        form.addRow(lbl("NOTES"), self.notes_in)

        # TOTP secret with validity indicator + encoder helper
        totp_row = QHBoxLayout()
        totp_row.setSpacing(6)

        self.totp_in = QLineEdit()
        self.totp_in.setObjectName("mono")
        self.totp_in.setPlaceholderText("Base32 secret (optional) — paste from auth app or click Encode")
        self.totp_in.textChanged.connect(self._update_totp_status)
        totp_row.addWidget(self.totp_in, 1)

        # Status indicator: ✓ valid, ✕ invalid, — empty
        self.totp_status = QLabel("—")
        self.totp_status.setFixedWidth(22)
        self.totp_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.totp_status.setStyleSheet(
            f"color: {THEME['text_mute']}; font-size: 14px; font-weight: 700; "
            f"font-family: 'JetBrains Mono', monospace;"
        )
        totp_row.addWidget(self.totp_status)

        encode_btn = QPushButton("Encode")
        encode_btn.setObjectName("icon_btn")
        encode_btn.setToolTip("Convert from QR URI / hex / text, or generate a new secret")
        encode_btn.clicked.connect(self._open_base32_encoder)
        totp_row.addWidget(encode_btn)

        form.addRow(lbl("TOTP SECRET"), totp_row)

        self.fav_in = QCheckBox("Mark as favorite")
        form.addRow(lbl(""), self.fav_in)

        layout.addLayout(form)

        layout.addStretch()

        btns = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary_btn")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save Entry")
        save.setObjectName("primary_btn")
        save.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(save)
        layout.addLayout(btns)

    def _update_totp_status(self):
        """Show ✓/✕/— next to the TOTP input based on whether it's valid Base32."""
        text = self.totp_in.text().strip()
        if not text:
            self.totp_status.setText("—")
            self.totp_status.setStyleSheet(
                f"color: {THEME['text_mute']}; font-size: 14px; font-weight: 700; "
                f"font-family: 'JetBrains Mono', monospace;"
            )
            self.totp_status.setToolTip("")
            return
        if is_valid_base32(text):
            self.totp_status.setText("✓")
            self.totp_status.setStyleSheet(
                f"color: {THEME['success']}; font-size: 14px; font-weight: 700; "
                f"font-family: 'JetBrains Mono', monospace;"
            )
            self.totp_status.setToolTip("Valid Base32 secret")
        else:
            self.totp_status.setText("✕")
            self.totp_status.setStyleSheet(
                f"color: {THEME['danger']}; font-size: 14px; font-weight: 700; "
                f"font-family: 'JetBrains Mono', monospace;"
            )
            self.totp_status.setToolTip(
                "Not a valid Base32 secret — click Encode to convert"
            )

    def _open_base32_encoder(self):
        """Open the encoder dialog. If accepted, fill the TOTP field with the result."""
        dlg = Base32EncoderDialog(self, initial_text=self.totp_in.text())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_secret:
            self.totp_in.setText(dlg.result_secret)
            # _update_totp_status will fire automatically via the textChanged signal

    def _populate(self, e: Entry):
        self.title_in.setText(e.title)
        self.user_in.setText(e.username)
        self.pw_in.setText(e.password)
        self.url_in.setText(e.url)
        self.cat_in.setCurrentText(e.category or "General")
        self.notes_in.setPlainText(e.notes)
        self.totp_in.setText(e.totp_secret or "")
        self.fav_in.setChecked(e.favorite)
        # Update validity indicator for the loaded secret
        self._update_totp_status()

    def _update_strength(self):
        pw = self.pw_in.text()
        score = CryptoEngine.password_strength(pw)
        self.strength.setScore(score)
        if not pw:
            self.strength_label.setText("Enter a password")
        else:
            if score < 40: label = "Weak"
            elif score < 70: label = "Fair"
            elif score < 90: label = "Strong"
            else: label = "Excellent"
            self.strength_label.setText(f"{score}/100  {label}")

    def _generate(self):
        dlg = GeneratorDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.pw_in.setText(dlg.result_password)

    def _save(self):
        title = self.title_in.text().strip()
        if not title:
            QMessageBox.warning(self, "Missing field", "Title is required.")
            return
        pw = self.pw_in.text()
        if not pw:
            QMessageBox.warning(self, "Missing field", "Password is required.")
            return

        # If TOTP is non-empty but not valid Base32, warn before saving — otherwise
        # the secret will silently fail to generate codes later
        totp_text = self.totp_in.text().strip()
        if totp_text and not is_valid_base32(totp_text):
            reply = QMessageBox.question(
                self, "Invalid TOTP secret",
                "The TOTP secret you entered is not valid Base32.\n\n"
                "Saving it now means VaultX won't be able to generate codes from it. "
                "Do you want to continue anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.No:
                return

        now = datetime.datetime.utcnow().isoformat()
        if self.entry:
            e = self.entry
            e.title = title
            e.username = self.user_in.text()
            e.password = pw
            e.url = self.url_in.text()
            e.category = self.cat_in.currentText()
            e.notes = self.notes_in.toPlainText()
            e.totp_secret = self.totp_in.text().strip()
            e.favorite = self.fav_in.isChecked()
            e.strength = CryptoEngine.password_strength(pw)
            e.updated_at = now
        else:
            e = Entry(
                id=0,
                title=title,
                username=self.user_in.text(),
                password=pw,
                url=self.url_in.text(),
                notes=self.notes_in.toPlainText(),
                category=self.cat_in.currentText(),
                created_at=now,
                updated_at=now,
                strength=CryptoEngine.password_strength(pw),
                breached=False,
                favorite=self.fav_in.isChecked(),
                totp_secret=self.totp_in.text().strip(),
            )
        self.session.save_entry(e)
        self.session.db.log_audit(
            "EDIT" if self.entry else "ADD",
            f"Entry: {title}",
        )
        self.accept()