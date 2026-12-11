"""Reusable custom widgets used across pages."""

import math
import time
import threading

from PyQt6.QtCore import (
    Qt, QTimer, QPoint, QPointF, QRectF, pyqtSignal,
    QPropertyAnimation, QEasingCurve,
)
from PyQt6.QtGui import (
    QPainter, QColor, QBrush, QPen, QFont, QGuiApplication,
    QRadialGradient, QLinearGradient,
)
from PyQt6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QSizePolicy,
)

from .theme import THEME

# Required by TotpRing
try:
    from vaultx_core import CryptoEngine, CLIPBOARD_CLEAR_SECONDS
except ImportError:
    from ..vaultx_core import CryptoEngine, CLIPBOARD_CLEAR_SECONDS


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def hline():
    f = QFrame()
    f.setObjectName("divider")
    f.setFrameShape(QFrame.Shape.HLine)
    return f


def shadow(widget, blur=24, y=4, alpha=80):
    e = QGraphicsDropShadowEffect()
    e.setBlurRadius(blur)
    e.setOffset(0, y)
    e.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(e)


# ─────────────────────────────────────────────────────────────────────────────
# Toast notifications
# ─────────────────────────────────────────────────────────────────────────────

class Toast(QWidget):
    """Small notification that slides up from the bottom and fades out.

    Stacks if multiple toasts appear together. Click to dismiss early.
    """

    DURATION_MS = 2800
    SLIDE_MS = 220
    _active: list = []  # Track active toasts for stacking

    KIND_STYLES = {
        "success": ("✓", "#3DDC84"),
        "info":    ("◆", "#00E5FF"),
        "warn":    ("!", "#FFB300"),
        "error":   ("✕", "#FF4757"),
    }

    def __init__(self, parent: QWidget, message: str, kind: str = "info"):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        icon_char, color = self.KIND_STYLES.get(kind, self.KIND_STYLES["info"])

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {THEME['bg_card']};
                border: 1px solid {color};
                border-radius: 8px;
            }}
            QLabel {{
                background: transparent;
                border: none;
            }}
        """)
        shadow(self, blur=30, y=8, alpha=140)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(10)

        icon = QLabel(icon_char)
        icon.setStyleSheet(
            f"color: {color}; font-size: 14px; font-weight: 700; "
            f"font-family: 'JetBrains Mono', monospace;"
        )
        icon.setFixedWidth(18)
        icon.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(icon)

        msg = QLabel(message)
        msg.setStyleSheet(f"color: {THEME['text']}; font-size: 12.5px;")
        msg.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(msg, 1)

        # Minimum width keeps short messages from looking cramped + ensures
        # left-alignment is visible (not just sized-to-content)
        self.setMinimumWidth(320)
        self.adjustSize()
        # Cap maximum width so long messages wrap reasonably
        if self.width() > 380:
            msg.setWordWrap(True)
            self.setFixedWidth(380)
            self.adjustSize()

    def show_animated(self):
        """Slide up + fade in, then auto-dismiss."""
        Toast._active.append(self)
        # Show first so the widget gets a real size, then position
        self.adjustSize()
        self.show()
        self.raise_()
        self._reposition_stack()

        # Fade in
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        self._opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity)
        self._fade_in = QPropertyAnimation(self._opacity, b"opacity")
        self._fade_in.setDuration(self.SLIDE_MS)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_in.start()

        # Slide up — start 24px below final position
        target = self.pos()
        start = QPoint(target.x(), target.y() + 24)
        self.move(start)
        self._slide = QPropertyAnimation(self, b"pos")
        self._slide.setDuration(self.SLIDE_MS)
        self._slide.setStartValue(start)
        self._slide.setEndValue(target)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.start()

        QTimer.singleShot(self.DURATION_MS, self.dismiss)

    def _reposition_stack(self):
        """Stack visible toasts vertically from bottom-center of parent."""
        parent = self.parent()
        if not parent:
            return
        pw = parent.width()
        ph = parent.height()
        if pw <= 0 or ph <= 0:
            return
        margin = 32
        spacing = 8
        siblings = [t for t in Toast._active
                     if t.parent() is parent and not t.isHidden()]
        # Stack newest-on-bottom: iterate from oldest, accumulate y from bottom
        y = ph - margin
        for t in reversed(siblings):
            t.adjustSize()
            tw = t.width()
            th = t.height()
            y -= th
            # Centered horizontally — out of the way of side-panel buttons
            x = (pw - tw) // 2
            t.move(x, y)
            y -= spacing

    def dismiss(self):
        """Fade out + remove."""
        if self not in Toast._active:
            return
        try:
            self._fade_out = QPropertyAnimation(self._opacity, b"opacity")
            self._fade_out.setDuration(self.SLIDE_MS)
            self._fade_out.setStartValue(1.0)
            self._fade_out.setEndValue(0.0)
            self._fade_out.finished.connect(self._cleanup)
            self._fade_out.start()
        except Exception:
            self._cleanup()

    def _cleanup(self):
        if self in Toast._active:
            Toast._active.remove(self)
        self.hide()
        self.deleteLater()

    def mousePressEvent(self, e):
        self.dismiss()



def show_toast(parent: QWidget, message: str, kind: str = "info"):
    """Show a toast on the top-level window of `parent`."""
    if parent is None:
        return
    top = parent.window()
    toast = Toast(top, message, kind)
    toast.show_animated()


# ─────────────────────────────────────────────────────────────────────────────
# Sidebar navigation row
# ─────────────────────────────────────────────────────────────────────────────

class NavRow(QWidget):
    """A clickable row with an icon and text label.

    Uses a fixed-width monospace icon column so all icons align vertically
    regardless of glyph width. Click emits a Qt signal carrying the row's key.
    """

    clicked_key = pyqtSignal(str)

    def __init__(self, icon: str, text: str, key: str, parent=None):
        super().__init__(parent)
        self.setObjectName("nav_row")
        # Without WA_StyledBackground, custom QWidget subclasses don't paint
        # their QSS background-color / border. This is the missing piece.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("active", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Track mouse so :hover triggers without needing a click
        self.setMouseTracking(True)
        self._key = key

        l = QHBoxLayout(self)
        l.setContentsMargins(20, 0, 20, 0)
        l.setSpacing(12)
        self.setMinimumHeight(40)

        self.icon_label = QLabel(icon)
        self.icon_label.setObjectName("nav_icon")
        # Pass mouse events through child labels to the parent NavRow
        self.icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        l.addWidget(self.icon_label)

        self.text_label = QLabel(text)
        self.text_label.setObjectName("nav_text")
        self.text_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        l.addWidget(self.text_label, 1)

    @property
    def key(self) -> str:
        return self._key

    def set_active(self, active: bool):
        self.setProperty("active", active)
        self.icon_label.setProperty("active", active)
        self.text_label.setProperty("active", active)
        # Force re-evaluation of QSS dynamic properties
        for w in (self, self.icon_label, self.text_label):
            w.style().unpolish(w)
            w.style().polish(w)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked_key.emit(self._key)
        super().mousePressEvent(e)



# ─────────────────────────────────────────────────────────────────────────────
# Strength bar
# ─────────────────────────────────────────────────────────────────────────────

class StrengthBar(QWidget):
    """Custom-painted strength bar."""

    def __init__(self, score: int = 0, parent=None):
        super().__init__(parent)
        self.score = score
        self.setFixedHeight(6)
        self.setMinimumWidth(80)

    def setScore(self, score: int):
        self.score = max(0, min(100, score))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Background track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(THEME['border'])))
        p.drawRoundedRect(0, 0, self.width(), self.height(), 3, 3)
        # Fill
        if self.score < 40:
            color = QColor(THEME['danger'])
        elif self.score < 70:
            color = QColor(THEME['warn'])
        elif self.score < 90:
            color = QColor(THEME['success'])
        else:
            color = QColor(THEME['accent'])
        fill_w = int(self.width() * self.score / 100)
        p.setBrush(QBrush(color))
        p.drawRoundedRect(0, 0, fill_w, self.height(), 3, 3)



# ─────────────────────────────────────────────────────────────────────────────
# Animated cyberpunk background
# ─────────────────────────────────────────────────────────────────────────────

class AnimatedBackground(QWidget):
    """Subtle drifting dot grid + scanline for unlock screen.

    Painted at ~30fps. Stops when widget is hidden so no CPU drain after unlock.
    """

    GRID_SPACING = 38       # pixels between dots
    DOT_RADIUS = 1.2
    DRIFT_SPEED = 8.0       # pixels per second
    PULSE_PERIOD = 4.0      # seconds for one breathing cycle

    def __init__(self, parent=None, show_glow: bool = True):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._t = 0.0  # seconds since start
        self._show_glow = show_glow
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)  # ~30fps

    def _tick(self):
        self._t += 0.033
        self.update()

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        if not self._timer.isActive():
            self._timer.start(33)
        super().showEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # 1. Solid base background
        p.fillRect(0, 0, w, h, QColor(THEME['bg']))

        # 2. Radial cyan glow — only shown when explicitly enabled (e.g. unlock screen)
        if self._show_glow:
            glow = QRadialGradient(w / 2, h / 2, max(w, h) * 0.7)
            glow.setColorAt(0.0, QColor(0, 229, 255, 18))   # faint cyan center
            glow.setColorAt(0.5, QColor(0, 229, 255, 6))
            glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(0, 0, w, h, QBrush(glow))

        # 3. Drifting dot grid
        # Drift offset wraps so the grid never visibly resets
        offset_x = (self._t * self.DRIFT_SPEED) % self.GRID_SPACING
        offset_y = (self._t * self.DRIFT_SPEED * 0.6) % self.GRID_SPACING

        # Pulsing alpha — soft breathing
        pulse = 0.5 + 0.5 * math.sin(2 * math.pi * self._t / self.PULSE_PERIOD)
        base_alpha = int(35 + pulse * 25)  # 35..60

        p.setPen(Qt.PenStyle.NoPen)

        # Distance from center where dots fade out (vignette)
        cx, cy = w / 2, h / 2
        max_dist = math.sqrt(cx * cx + cy * cy)

        # Iterate grid
        x_start = -self.GRID_SPACING + offset_x
        y_start = -self.GRID_SPACING + offset_y
        y = y_start
        while y < h + self.GRID_SPACING:
            x = x_start
            while x < w + self.GRID_SPACING:
                # Distance-based fade: dimmer near edges (only when glow mode is on)
                if self._show_glow:
                    dx = x - cx
                    dy = y - cy
                    dist = math.sqrt(dx * dx + dy * dy)
                    edge_factor = 1.0 - min(1.0, dist / max_dist) ** 1.4
                    alpha = int(base_alpha * edge_factor)
                else:
                    alpha = base_alpha

                # Twinkle: a few dots flicker brighter based on position+time
                twinkle_seed = (int(x / self.GRID_SPACING) * 31
                                + int(y / self.GRID_SPACING) * 17)
                twinkle = 0.5 + 0.5 * math.sin(self._t * 1.3 + twinkle_seed)
                if twinkle > 0.92:  # rare bright pulse
                    p.setBrush(QBrush(QColor(0, 229, 255, min(220, alpha * 4))))
                    p.drawEllipse(QPointF(x, y), self.DOT_RADIUS * 1.8, self.DOT_RADIUS * 1.8)
                else:
                    p.setBrush(QBrush(QColor(120, 140, 160, alpha)))
                    p.drawEllipse(QPointF(x, y), self.DOT_RADIUS, self.DOT_RADIUS)
                x += self.GRID_SPACING
            y += self.GRID_SPACING

        # 4. Subtle horizontal scanline drifting downward
        scan_y = (self._t * 60) % (h + 200) - 100
        scan_grad = QLinearGradient(0, scan_y - 30, 0, scan_y + 30)
        scan_grad.setColorAt(0.0, QColor(0, 229, 255, 0))
        scan_grad.setColorAt(0.5, QColor(0, 229, 255, 14))
        scan_grad.setColorAt(1.0, QColor(0, 229, 255, 0))
        p.fillRect(0, int(scan_y - 30), w, 60, QBrush(scan_grad))



# ─────────────────────────────────────────────────────────────────────────────
# Animated TOTP countdown ring
# ─────────────────────────────────────────────────────────────────────────────

class TotpRing(QWidget):
    """Circular countdown ring around a 6-digit TOTP code.

    Updates 10x per second for smooth ring drain. Color shifts from cyan to
    amber to red as time runs out, signaling the user to copy quickly.
    """

    SIZE = 96
    RING_WIDTH = 4

    def __init__(self, secret: str, parent=None):
        super().__init__(parent)
        self.secret = secret
        self._code = "------"
        self._seconds_left = 30.0
        self.setFixedSize(self.SIZE, self.SIZE)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(100)  # 10fps for smooth ring drain
        self._tick()

    def _tick(self):
        try:
            self._code = CryptoEngine.generate_totp_code(self.secret)
            now = time.time()
            self._seconds_left = 30.0 - (now % 30.0)
        except Exception:
            self._code = "ERROR"
            self._seconds_left = 0
        self.update()

    @property
    def code(self) -> str:
        return self._code

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        if not self._timer.isActive():
            self._timer.start(100)
        super().showEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.RING_WIDTH, self.RING_WIDTH,
                      self.SIZE - 2 * self.RING_WIDTH,
                      self.SIZE - 2 * self.RING_WIDTH)

        # 1. Track (faint background ring)
        p.setPen(QPen(QColor(THEME['border']), self.RING_WIDTH))
        p.drawEllipse(rect)

        # 2. Color shift: cyan → amber → red as time runs out
        progress = self._seconds_left / 30.0  # 1.0 → 0.0
        if progress > 0.5:
            ring_color = QColor(THEME['accent'])           # cyan
        elif progress > 0.2:
            ring_color = QColor(THEME['warn'])             # amber
        else:
            ring_color = QColor(THEME['danger'])           # red

        # 3. Drain ring (sweeps clockwise from 12 o'clock)
        p.setPen(QPen(ring_color, self.RING_WIDTH, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        # Qt angles: 16ths of a degree; 90*16 = 12 o'clock; negative = clockwise
        span_angle = -int(360 * 16 * progress)
        p.drawArc(rect, 90 * 16, span_angle)

        # 4. The 6-digit code in the middle (mono)
        p.setPen(QColor(THEME['text']))
        font = QFont("JetBrains Mono", 13, QFont.Weight.Bold)
        if not font.exactMatch():
            font = QFont("Courier New", 13, QFont.Weight.Bold)
        p.setFont(font)
        # Draw in upper portion of widget (centered horizontally)
        code_rect = QRectF(0, self.SIZE / 2 - 14, self.SIZE, 20)
        p.drawText(code_rect, Qt.AlignmentFlag.AlignCenter, self._code)

        # 5. Seconds-left in tiny mono below the code
        p.setPen(QColor(THEME['text_mute']))
        font_small = QFont("JetBrains Mono", 8)
        p.setFont(font_small)
        sub_rect = QRectF(0, self.SIZE / 2 + 6, self.SIZE, 14)
        p.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, f"{int(self._seconds_left)}s")