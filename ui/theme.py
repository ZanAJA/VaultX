"""Theme constants and QSS stylesheet for VaultX."""

# ─────────────────────────────────────────────────────────────────────────────
# Theme
# ─────────────────────────────────────────────────────────────────────────────

THEME = {
    "bg":        "#0A0B0E",   # near-black background
    "bg_alt":    "#111318",   # panels
    "bg_card":   "#15181F",   # cards
    "bg_hover":  "#1C2029",
    "border":    "#23272F",
    "text":      "#E6E8EC",
    "text_dim":  "#8A8F98",
    "text_mute": "#5A5F68",
    "accent":    "#00E5FF",   # electric cyan
    "accent_dim":"#0099AA",
    "warn":      "#FFB300",   # amber for caution
    "danger":    "#FF4757",   # red for breached/weak
    "success":   "#3DDC84",   # green for strong
}

QSS = f"""
* {{
    font-family: "Inter", "SF Pro Text", "Segoe UI", sans-serif;
    color: {THEME['text']};
    outline: none;
}}

QMainWindow, QDialog {{
    background-color: {THEME['bg']};
}}

QWidget#sidebar {{
    background-color: {THEME['bg_alt']};
    border-right: 1px solid {THEME['border']};
}}

QWidget#main_panel {{
    background-color: transparent;
}}

QWidget#detail_panel {{
    background-color: {THEME['bg_alt']};
    border-left: 1px solid {THEME['border']};
}}

QLabel#brand {{
    font-family: "JetBrains Mono", "Cascadia Code", monospace;
    font-size: 22px;
    font-weight: 700;
    color: {THEME['accent']};
    letter-spacing: 4px;
}}

QLabel#brand_sub {{
    font-family: "JetBrains Mono", monospace;
    font-size: 9px;
    color: {THEME['text_mute']};
    letter-spacing: 3px;
}}

QLabel#section_title {{
    font-size: 10px;
    font-weight: 600;
    color: {THEME['text_mute']};
    letter-spacing: 2px;
    padding: 16px 20px 8px 20px;
}}

QLabel#page_title {{
    font-size: 28px;
    font-weight: 700;
    color: {THEME['text']};
    letter-spacing: -0.5px;
}}

QLabel#page_sub {{
    font-size: 13px;
    color: {THEME['text_dim']};
}}

QLabel.metric_value {{
    font-family: "JetBrains Mono", monospace;
    font-size: 32px;
    font-weight: 700;
    color: {THEME['text']};
}}

QLabel.metric_label {{
    font-size: 11px;
    color: {THEME['text_mute']};
    letter-spacing: 1.5px;
    text-transform: uppercase;
}}

QPushButton#nav_btn {{
    text-align: left;
    padding: 11px 20px;
    background-color: transparent;
    border: none;
    border-left: 2px solid transparent;
    color: {THEME['text_dim']};
    font-size: 13px;
    font-weight: 500;
}}

/* Icon prefix on nav buttons — fixed width via monospace */
QLabel#nav_icon {{
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
    font-size: 14px;
    color: {THEME['text_mute']};
    min-width: 22px;
    max-width: 22px;
    qproperty-alignment: AlignCenter;
}}

QLabel#nav_icon[active="true"] {{
    color: {THEME['accent']};
}}

QLabel#nav_text {{
    font-size: 13px;
    color: {THEME['text_dim']};
    font-weight: 500;
}}

QLabel#nav_text[active="true"] {{
    color: {THEME['accent']};
    font-weight: 600;
}}

QWidget#nav_row {{
    background-color: transparent;
    border: 1px solid transparent;
    border-left: 2px solid transparent;
    border-radius: 6px;
    margin: 1px 8px;
}}

QWidget#nav_row:hover {{
    background-color: {THEME['bg_hover']};
    border: 1px solid {THEME['accent_dim']};
    border-left: 2px solid {THEME['accent_dim']};
}}

QWidget#nav_row[active="true"] {{
    background-color: {THEME['bg_hover']};
    border: 1px solid {THEME['accent']};
    border-left: 2px solid {THEME['accent']};
}}

QPushButton#nav_btn:hover {{
    background-color: {THEME['bg_hover']};
    color: {THEME['text']};
}}

QPushButton#nav_btn:checked {{
    background-color: {THEME['bg_hover']};
    color: {THEME['accent']};
    border-left: 2px solid {THEME['accent']};
    font-weight: 600;
}}

QPushButton#primary_btn {{
    background-color: {THEME['accent']};
    color: #001014;
    border: none;
    border-radius: 6px;
    padding: 10px 18px;
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.3px;
}}

QPushButton#primary_btn:hover {{
    background-color: #33EBFF;
}}

QPushButton#primary_btn:pressed {{
    background-color: {THEME['accent_dim']};
}}

QPushButton#secondary_btn {{
    background-color: transparent;
    color: {THEME['text']};
    border: 1px solid {THEME['border']};
    border-radius: 6px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#secondary_btn:hover {{
    border: 1px solid {THEME['accent']};
    color: {THEME['accent']};
}}

QPushButton#danger_btn {{
    background-color: transparent;
    color: {THEME['danger']};
    border: 1px solid {THEME['border']};
    border-radius: 6px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#danger_btn:hover {{
    border: 1px solid {THEME['danger']};
    background-color: rgba(255, 71, 87, 0.08);
}}

QPushButton#icon_btn {{
    background-color: transparent;
    border: 1px solid {THEME['border']};
    border-radius: 6px;
    padding: 6px 10px;
    color: {THEME['text_dim']};
    font-family: "JetBrains Mono", monospace;
    font-size: 11px;
}}

QPushButton#icon_btn:hover {{
    color: {THEME['accent']};
    border: 1px solid {THEME['accent']};
}}

QLineEdit, QPlainTextEdit, QSpinBox, QComboBox {{
    background-color: {THEME['bg_card']};
    border: 1px solid {THEME['border']};
    border-radius: 6px;
    padding: 9px 12px;
    color: {THEME['text']};
    font-size: 13px;
    selection-background-color: {THEME['accent_dim']};
}}

QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {THEME['accent']};
}}

QLineEdit#search {{
    padding: 10px 14px;
    font-size: 13px;
    background-color: {THEME['bg_alt']};
}}

QLineEdit#mono, QPlainTextEdit#mono {{
    font-family: "JetBrains Mono", "Cascadia Code", monospace;
    font-size: 13px;
}}

QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px 8px;
}}

QListWidget::item {{
    background-color: {THEME['bg_card']};
    border: 1px solid {THEME['border']};
    border-radius: 8px;
    padding: 14px 16px;
    margin: 4px 0px;
    color: {THEME['text']};
}}

QListWidget::item:hover {{
    border: 1px solid {THEME['accent_dim']};
    background-color: {THEME['bg_hover']};
}}

QListWidget::item:selected {{
    border: 1px solid {THEME['accent']};
    background-color: {THEME['bg_hover']};
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: {THEME['bg']};
    width: 10px;
    border: none;
}}

QScrollBar::handle:vertical {{
    background: {THEME['border']};
    border-radius: 5px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {THEME['text_mute']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QFrame#card {{
    background-color: {THEME['bg_card']};
    border: 1px solid {THEME['border']};
    border-radius: 10px;
}}

QFrame#metric_card {{
    background-color: {THEME['bg_card']};
    border: 1px solid {THEME['border']};
    border-radius: 10px;
    padding: 16px;
}}

QFrame#divider {{
    background-color: {THEME['border']};
    max-height: 1px;
    min-height: 1px;
}}

QCheckBox {{
    color: {THEME['text']};
    font-size: 13px;
    spacing: 8px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {THEME['border']};
    border-radius: 3px;
    background-color: {THEME['bg_card']};
}}

QCheckBox::indicator:checked {{
    background-color: {THEME['accent']};
    border: 1px solid {THEME['accent']};
}}

QComboBox::drop-down {{
    border: none;
    width: 20px;
}}

QComboBox QAbstractItemView {{
    background-color: {THEME['bg_card']};
    border: 1px solid {THEME['border']};
    selection-background-color: {THEME['bg_hover']};
    color: {THEME['text']};
    padding: 4px;
}}

QToolTip {{
    background-color: {THEME['bg_card']};
    color: {THEME['text']};
    border: 1px solid {THEME['border']};
    padding: 6px 10px;
    border-radius: 4px;
}}
"""