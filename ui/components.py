"""Design-system widgets: one button hierarchy, settings rows, status dots, banners, chips, titles, empty states.

Every widget here styles itself from ui.theme tokens in `restyle()`, which runs again on theme/font changes.
"""
import math
from PyQt6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QMenu, QPushButton, QSizePolicy,
                             QSlider, QStyle,
                             QToolButton, QVBoxLayout, QWidget)

from ui import theme as T


class Button(QPushButton):
    """kind: "primary" (one per page), "secondary", "subtle" (text only), "destructive" (delete only)."""
    KINDS = ("primary", "secondary", "subtle", "destructive")

    def __init__(self, text, kind="secondary", parent=None, large=False):
        super().__init__(text, parent)
        assert kind in self.KINDS, kind
        self.kind = kind
        self.large = large  # the page's main call to action (Home: Start sniping) is a bit taller
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click doesn't leave a focus ring lit; Tab still shows it
        self.restyle()

    def restyle(self):
        if self.property("link"):  # a text link (e.g. "How do I get my token?"): accent text, no box
            c = T.colors()
            self.setMinimumHeight(T.px(20))
            T.style(self, f"QPushButton {{ font-family: '{T.font_family(13)}'; font-size: {T.px(13)}px; font-weight: 500;"
                          f" color: {T.rgb(c['accent_text'])}; background: transparent; border: none; padding: 0; text-align: left; }}"
                          f"QPushButton:hover {{ text-decoration: underline; }}"
                          f"QPushButton:focus {{ text-decoration: underline; outline: none; }}")
            return
        height = T.px(40 if self.large else T.CONTROL_HEIGHT)
        self.setMinimumHeight(height)
        T.style(self, button_css(self.kind, bool(self.property("muted")), height))


def button_css(kind="secondary", muted=False, height=None):
    """The design-system button look, also for old QPushButtons that other code still drives."""
    c = T.colors()
    h = height or T.px(T.CONTROL_HEIGHT)
    weight = T.WEIGHT_STRONG if kind == "primary" else T.WEIGHT_MEDIUM
    common = (f"font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px; font-weight: {weight};"
              f"border-radius: {T.RADIUS_CONTROL}px; padding: 0 {T.px(12)}px; min-height: {h - 2}px;")
    # frosted glass: a see-through tint with a faint edge. The clear buttons get a brighter top edge, where light
    # catches glass; the solid main buttons don't (on them it read as a 3D bevel)
    edge = (255, 255, 255) if not c["light"] else (0, 0, 0)
    if kind == "primary":  # tinted glass, only a little see-through: still the clear main action
        css = (f"QPushButton {{ {common} background: {T.rgb(c['accent'], 205)}; color: {T.rgb(c['on_accent'])};"
               f" border: 1px solid {T.rgb(c['accent'], 235)}; }}"
               f"QPushButton:hover {{ background: {T.rgb(c['accent_hover'], 225)}; border-color: {T.rgb(c['accent_hover'])}; }}"
               f"QPushButton:pressed {{ background: {T.rgb(c['accent_pressed'], 235)}; border-color: {T.rgb(c['accent_pressed'])}; }}")
    elif kind == "destructive":
        css = (f"QPushButton {{ {common} background: transparent; color: {T.rgb(c['error'])};"
               f" border: 1px solid {T.rgb(c['error'], 140)}; }}"
               f"QPushButton:hover {{ background: {T.rgb(c['error'], 30)}; }}")
    elif kind == "subtle":
        tone = c["text_secondary"] if muted else c["text"]  # muted: IDs and other secondary info
        css = (f"QPushButton {{ {common} background: transparent; color: {T.rgb(tone)}; border: 1px solid transparent; }}"
               f"QPushButton:hover {{ background: {T.rgb(c['hover'])}; }}"
               f"QPushButton:pressed {{ background: {T.rgb(c['pressed'])}; }}")
    else:  # clear frosted glass
        light = c["light"]
        fill = (255, 255, 255)
        css = (f"QPushButton {{ {common} background: {T.rgb(fill, 150 if light else 20)}; color: {T.rgb(c['text'])};"
               f" border: 1px solid {T.rgb(edge, 30 if light else 34)}; border-top-color: {T.rgb(edge if light else fill, 40 if light else 62)}; }}"
               f"QPushButton:hover {{ background: {T.rgb(fill, 190 if light else 34)}; border-color: {T.rgb(edge, 45 if light else 52)};"
               f" border-top-color: {T.rgb(edge if light else fill, 55 if light else 84)}; }}"
               f"QPushButton:pressed {{ background: {T.rgb(fill, 120 if light else 14)}; }}")
    css += (f"QPushButton:disabled {{ color: {T.rgb(c['text_disabled'])}; }}"
            f"QPushButton:focus {{ outline: none; border: 2px solid {T.rgb(c['focus'])}; }}")
    return css


def equal_width(*buttons):
    """Buttons side by side the same width (the widest one's), so a row of actions reads as one set."""
    widest = max(b.sizeHint().width() for b in buttons)
    for b in buttons:
        b.setMinimumWidth(widest)


def field_css(selector="QLineEdit"):
    c = T.colors()
    return (f"{selector} {{ font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px; color: {T.rgb(c['text'])};"
            f" background: {T.rgb(c['layer_alt'])}; border: 1px solid {T.rgb(c['border'])};"
            f" border-radius: {T.RADIUS_CONTROL}px; padding: 0 {T.px(10)}px; min-height: {T.px(T.CONTROL_HEIGHT) - 2}px;"
            f" selection-background-color: {T.rgb(c['accent'])}; }}"
            f"{selector}:focus {{ border-color: {T.rgb(c['focus'])}; }}")


def keycap_css(listening=False):
    """A key name shown like a keyboard key; accent-tinted while waiting for a key press."""
    c = T.colors()
    edge, fill = (c["accent"], T.rgb(c["accent"], 40)) if listening else (c["border_strong"], T.rgb(c["layer_alt"]))
    return (f"QLabel {{ font-family: '{T.font_family(14)}'; font-size: {T.px(13)}px; font-weight: 600; color: {T.rgb(c['text'])};"
            f" background: {fill}; border: 1px solid {T.rgb(edge)}; border-bottom-width: 2px;"
            f" border-radius: {T.RADIUS_CONTROL}px; padding: 0 {T.px(10)}px; min-height: {T.px(T.CONTROL_HEIGHT) - 4}px;"
            f" min-width: {T.px(36)}px; }}")


def table_css():
    """Flat table: hairline rows, muted header, tinted selection (History and Logs)."""
    c = T.colors()
    return (f"QTableWidget {{ background: transparent; alternate-background-color: transparent; color: {T.rgb(c['text'])};"
            f" border: none; font-family: '{T.font_family(14)}'; font-size: {T.px(13)}px; outline: none; gridline-color: transparent; }}"
            f"QTableWidget::item {{ padding: 0 {T.px(8)}px; border: none; border-bottom: 1px solid {T.rgb(c['border'])}; }}"
            f"QTableWidget::item:selected {{ background: {T.rgb(c['accent'], 40)}; color: {T.rgb(c['text'])}; }}"
            f"QHeaderView {{ background: transparent; border: none; }}"
            f"QHeaderView::section {{ background: transparent; color: {T.rgb(c['text_secondary'])}; border: none;"
            f" border-bottom: 1px solid {T.rgb(c['border_strong'])}; padding: {T.px(6)}px {T.px(8)}px;"
            f" font-family: '{T.font_family(12)}'; font-size: {T.px(12)}px; font-weight: 600; }}"
            f"QTableCornerButton::section {{ background: transparent; border: none; }}")


class Label(QLabel):
    """Text in one of the type roles: caption, body, emphasis, subtitle, title. tone: "primary" or "secondary"."""

    def __init__(self, text="", role="body", tone="primary", weight=None, parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.role, self.tone = role, tone
        self.weight = weight or (T.WEIGHT_STRONG if role in ("subtitle", "title") else T.WEIGHT_REGULAR)
        self.on_art = False
        self.restyle()

    def set_on_art(self):
        """For text straight on the background art (not inside a card): a soft halo of the page colour behind it,
        so it stays readable over bright parts of the picture."""
        from PyQt6.QtWidgets import QGraphicsDropShadowEffect
        self.on_art = True
        effect = QGraphicsDropShadowEffect(self)
        effect.setOffset(0, 0)
        effect.setBlurRadius(T.px(10))
        self.setGraphicsEffect(effect)
        self.restyle()
        return self

    def restyle(self):
        c = T.colors()
        size = T.TYPE[self.role]
        # On the bare art, quiet grey text vanishes over bright parts: use the full text colour there.
        color = c["text"] if self.tone == "primary" or getattr(self, "on_art", False) else c["text_secondary"]
        T.style(self, f"QLabel {{ font-family: '{T.font_family(size)}'; font-size: {T.px(size)}px;"
                      f" font-weight: {self.weight}; color: {T.rgb(color)}; background: transparent; }}")
        if not self.wordWrap():  # one line: reserve the line height for this size (measured before the style applies)
            self.setMinimumHeight(round(T.px(size) * 1.4))
        if getattr(self, "on_art", False) and self.graphicsEffect():
            dark = T.luminance(c["layer"]) < 0.3
            self.graphicsEffect().setColor(QColor(0, 0, 0, 230) if dark else QColor(255, 255, 255, 240))


class SettingRow(QWidget):
    """Windows-Settings-style row: title with an optional description underneath, the control on the right."""

    def __init__(self, title, description="", control=None, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, T.SPACE["m"], 0, T.SPACE["m"])
        row.setSpacing(T.SPACE["l"])
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = Label(title, "body")
        text.addWidget(self.title)
        self.description = Label(description, "caption", "secondary") if description else None
        if self.description:
            self.description.setWordWrap(True)
            text.addWidget(self.description)
        row.addLayout(text, 1)
        self.control = control
        if control is not None:
            row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.divider = True  # hairline under the row (the last row of a card has none)
        self._flash = False
        self.setProperty("_ds", True)

    def restyle(self):
        self.update()

    def flash(self):
        """Briefly tint the row (Settings search: "here it is")."""
        self._flash = True
        self.update()
        QTimer.singleShot(1600, lambda: (setattr(self, "_flash", False), self.update()))

    def paintEvent(self, event):
        if self._flash:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*T.colors()["accent"], 40))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(-6, 2, 6, -2), 6, 6)
            p.end()
        if not self.divider:
            return
        p = QPainter(self)
        c = T.colors()
        p.setPen(QColor(*c["border"]))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


LIVE_STATES = ("success",)  # only a running state pulses (sniping); paused or starting is a still amber light
PULSE_PERIOD = 2.0  # seconds per pulse


def paint_status_dot(p, center, color, core=3.5, pulse=None, idle=False):
    """A status light: a flat bright core with a soft glow of its own colour around it, no rings, no 3D shading. pulse (0-1, or
    None): the glow breathes, for live states. Idle: a plain grey dot, unlit."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QRadialGradient
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    center = QPointF(center)
    if idle:
        c = QColor(*color)
        p.setBrush(c)
        p.drawEllipse(center, core * 0.85, core * 0.85)
        p.restore()
        return
    c = QColor(*T.glow_color(color))  # every colour glows equally bright
    breath = 0.5 - 0.5 * math.cos(2 * math.pi * pulse) if pulse is not None else 0.6  # 0-1, smooth in and out
    glow_r = core * (2.4 + 0.5 * breath)
    glow = QRadialGradient(center, glow_r)
    for stop, alpha in ((0.0, 0.55 + 0.25 * breath), (0.35, 0.30 + 0.15 * breath), (0.7, 0.08 + 0.05 * breath), (1.0, 0.0)):
        g = QColor(c)
        g.setAlphaF(min(1.0, alpha))
        glow.setColorAt(stop, g)
    p.setBrush(glow)
    p.drawEllipse(center, glow_r, glow_r)
    p.setBrush(c.lighter(112))  # flat core, a touch brighter than its glow (no 3D shading)
    p.drawEllipse(center, core, core)
    p.restore()


class LiveDot(QWidget):
    """Just the light, sized for its halo and pulse (15 px). Pulses at ~30 fps only while live and on screen."""

    def __init__(self, state="idle", parent=None, core=3.5):
        super().__init__(parent)
        self.state, self.core = state, core
        side = round(2 * core * 2.9) + 1  # room for the widest glow
        self.setFixedSize(side, side)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self.set_state(state)

    def set_state(self, state):
        self.state = state
        if state in LIVE_STATES:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def _tick(self):
        if self.isVisible():
            self.update()

    def color(self):
        c = T.colors()
        return c["text_secondary"] if self.state == "idle" else c[self.state]

    def paintEvent(self, event):
        import time
        p = QPainter(self)
        pulse = (time.monotonic() % PULSE_PERIOD) / PULSE_PERIOD if self.state in LIVE_STATES else None
        paint_status_dot(p, QRectF(self.rect()).center(), self.color(), self.core, pulse, self.state == "idle")
        p.end()


class StatusDot(QWidget):
    """A status light + label: state is "success", "warning", "error", "info" or "idle"."""

    def __init__(self, label="", state="idle", parent=None):
        super().__init__(parent)
        self.state = state
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T.SPACE["s"])
        self.dot = LiveDot(state)
        row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.label = Label(label, "body")
        row.addWidget(self.label)
        self.setProperty("_ds", True)

    def set(self, label, state):
        self.label.setText(label)
        self.state = state
        if self.dot.state != state:
            self.dot.set_state(state)

    def restyle(self):
        self.dot.update()


class Banner(QFrame):
    """Inline problem/notice bar at the top of a page: coloured edge, one line of text, optional action button."""
    action = pyqtSignal()
    secondary = pyqtSignal()
    dismissed = pyqtSignal()

    def __init__(self, text, kind="warning", action_text="", dismissible=False, parent=None, secondary_text=""):
        super().__init__(parent)
        self.kind = kind
        row = QHBoxLayout(self)
        row.setContentsMargins(T.SPACE["l"], T.SPACE["s"], T.SPACE["s"], T.SPACE["s"])
        row.setSpacing(T.SPACE["m"])
        self.text = Label(text, "body")
        self.text.setWordWrap(True)
        row.addWidget(self.text, 1)
        self.button = self.secondary_button = None
        if secondary_text:  # a quieter extra choice, left of the main one (e.g. "How to get it")
            self.secondary_button = Button(secondary_text, "subtle")
            self.secondary_button.clicked.connect(self.secondary.emit)
            row.addWidget(self.secondary_button)
        if action_text:
            self.button = Button(action_text, "secondary")
            self.button.clicked.connect(self.action.emit)
            row.addWidget(self.button)
        if dismissible:
            close = Button("Dismiss", "subtle")
            close.clicked.connect(lambda: (self.hide(), self.dismissed.emit()))
            row.addWidget(close)
        self.restyle()

    def set_text(self, text):
        self.text.setText(text)

    def restyle(self):
        T.style(self, "Banner { background: transparent; border: none; }")  # drawn in paintEvent
        self.update()

    def paintEvent(self, event):
        # tinted box with a hairline border, and a straight colour edge on the left that the rounded border clips
        # (a style-sheet border-left would bend around the corner)
        edge = T.colors()[self.kind]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), T.RADIUS_PANEL, T.RADIUS_PANEL)
        p.fillPath(path, QColor(*edge, 26))
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, 3, self.height()), QColor(*edge))
        p.restore()
        p.setPen(QPen(QColor(*edge, 90), 1))
        p.drawPath(path)


class Chip(QFrame):
    """A removable keyword chip: text + a small x (the x only shows on hover)."""
    removed = pyqtSignal(str)

    def __init__(self, text, removable=True, parent=None):
        super().__init__(parent)
        self.value = text
        row = QHBoxLayout(self)
        row.setContentsMargins(T.SPACE["m"], 2, 4 if removable else T.SPACE["m"], 2)
        row.setSpacing(4)
        self.label = Label(text, "body")
        row.addWidget(self.label)
        self.close = None
        if removable:
            self.close = QToolButton()
            self.close.setText("✕")
            self.close.setCursor(Qt.CursorShape.PointingHandCursor)
            self.close.setToolTip(f"Remove “{text}”")
            self.close.setAccessibleName(f"Remove {text}")
            self.close.clicked.connect(lambda: self.removed.emit(self.value))
            row.addWidget(self.close)
        self.setToolTip(text)
        self.restyle()

    def restyle(self):
        c = T.colors()
        css = (f"Chip {{ background: {T.rgb(c['layer_alt'])}; border: 1px solid {T.rgb(c['border'])};"
               f" border-radius: {T.px(14)}px; min-height: {T.px(26)}px; }}"
               f"Chip:hover {{ border-color: {T.rgb(c['border_strong'])}; }}")
        T.style(self, css)
        if self.close:
            T.style(self.close, f"QToolButton {{ border: none; background: transparent; color: {T.rgb(c['text_secondary'])};"
                                f" font-size: {T.px(11)}px; padding: 2px 6px; border-radius: {T.px(10)}px; }}"
                                f"QToolButton:hover {{ background: {T.rgb(c['error'], 40)}; color: {T.rgb(c['error'])}; }}")


class TextField(QLineEdit):
    def __init__(self, placeholder="", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.restyle()

    def restyle(self):
        c = T.colors()
        h = T.px(T.CONTROL_HEIGHT)
        self.setFixedHeight(h)
        T.style(self, f"QLineEdit {{ font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px; color: {T.rgb(c['text'])};"
                      f" background: {T.rgb(c['layer_alt'])}; border: 1px solid {T.rgb(c['border'])};"
                      f" border-bottom: 1px solid {T.rgb(c['border_strong'])}; border-radius: {T.RADIUS_CONTROL}px;"
                      f" padding: 0 {T.px(10)}px; selection-background-color: {T.rgb(c['accent'])}; }}"
                      f"QLineEdit:focus {{ border-color: {T.rgb(c['focus'])}; }}")


class EmptyState(QWidget):
    """Centered one-line explanation + optional action, for lists with nothing in them yet."""
    action = pyqtSignal()

    def __init__(self, text, action_text="", parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, T.SPACE["xl"], 0, T.SPACE["xl"])
        col.setSpacing(T.SPACE["m"])
        self.text = Label(text, "body", "secondary").set_on_art()
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setWordWrap(True)
        self.text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        col.addWidget(self.text)
        if action_text:
            button = Button(action_text, "secondary")
            button.clicked.connect(self.action.emit)
            col.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)
        self.setProperty("_ds", True)

    def restyle(self):
        pass


def page_title(text):
    return Label(text, "title")


def section_title(text):
    return Label(text, "subtitle")


class FlowLayout(QLayout):
    """Items wrap onto new lines like words (used for keyword chips)."""
    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(width, apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect.width(), apply=True, origin=rect.topLeft())

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, width, apply, origin=None):
        x = y = line = 0
        for item in self._items:
            hint = item.sizeHint()
            if x and x + hint.width() > width:
                x, y, line = 0, y + line + self._spacing, 0
            if apply:
                item.setGeometry(QRect(QPoint(origin.x() + x, origin.y() + y), hint))
            x += hint.width() + self._spacing
            line = max(line, hint.height())
        return y + line


DISCORD_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50" fill="#fff" viewBox="0 0 16 16">
    <path d="M13.545 2.907a13.2 13.2 0 0 0-3.257-1.011.05.05 0 0 0-.052.025c-.141.25-.297.577-.406.833a12.2 12.2 0 0 0-3.658 0 8 8 0 0 0-.412-.833.05.05 0 0 0-.052-.025c-1.125.194-2.22.534-3.257 1.011a.04.04 0 0 0-.021.018C.356 6.024-.213 9.047.066 12.032q.003.022.021.037a13.3 13.3 0 0 0 3.995 2.02.05.05 0 0 0 .056-.019q.463-.63.818-1.329a.05.05 0 0 0-.01-.059l-.018-.011a9 9 0 0 1-1.248-.595.05.05 0 0 1-.02-.066l.015-.019q.127-.095.248-.195a.05.05 0 0 1 .051-.007c2.619 1.196 5.454 1.196 8.041 0a.05.05 0 0 1 .053.007q.121.1.248.195a.05.05 0 0 1-.004.085 8 8 0 0 1-1.249.594.05.05 0 0 0-.03.03.05.05 0 0 0 .003.041c.24.465.515.909.817 1.329a.05.05 0 0 0 .056.019 13.2 13.2 0 0 0 4.001-2.02.05.05 0 0 0 .021-.037c.334-3.451-.559-6.449-2.366-9.106a.03.03 0 0 0-.02-.019m-8.198 7.307c-.789 0-1.438-.724-1.438-1.612s.637-1.613 1.438-1.613c.807 0 1.45.73 1.438 1.613 0 .888-.637 1.612-1.438 1.612m5.316 0c-.788 0-1.438-.724-1.438-1.612s.637-1.613 1.438-1.613c.807 0 1.451.73 1.438 1.613 0 .888-.631 1.612-1.438 1.612"/>
</svg>"""

ICON_FONT = ("Segoe Fluent Icons", "Segoe MDL2 Assets")  # Windows 11 / Windows 10 icon fonts (same code points)
# Filled sidebar icons from Bootstrap Icons (MIT license, ui/BOOTSTRAP-ICONS-LICENSE.txt), same set as the Discord logo.
NAV_SVGS = {
    "Home": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-house-fill" viewBox="0 0 16 16"> <path d="M8.707 1.5a1 1 0 0 0-1.414 0L.646 8.146a.5.5 0 0 0 .708.708L8 2.207l6.646 6.647a.5.5 0 0 0 .708-.708L13 5.793V2.5a.5.5 0 0 0-.5-.5h-1a.5.5 0 0 0-.5.5v1.293z"/> <path d="m8 3.293 6 6V13.5a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 13.5V9.293z"/> </svg>',
    "History": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-clock-fill" viewBox="0 0 16 16"> <path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0M8 3.5a.5.5 0 0 0-1 0V9a.5.5 0 0 0 .252.434l3.5 2a.5.5 0 0 0 .496-.868L8 8.71z"/> </svg>',
    "Keywords": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-tags-fill" viewBox="0 0 16 16"> <path d="M2 2a1 1 0 0 1 1-1h4.586a1 1 0 0 1 .707.293l7 7a1 1 0 0 1 0 1.414l-4.586 4.586a1 1 0 0 1-1.414 0l-7-7A1 1 0 0 1 2 6.586zm3.5 4a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3"/> <path d="M1.293 7.793A1 1 0 0 1 1 7.086V2a1 1 0 0 0-1 1v4.586a1 1 0 0 0 .293.707l7 7a1 1 0 0 0 1.414 0l.043-.043z"/> </svg>',
    "Accounts": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-people-fill" viewBox="0 0 16 16"> <path d="M7 14s-1 0-1-1 1-4 5-4 5 3 5 4-1 1-1 1zm4-6a3 3 0 1 0 0-6 3 3 0 0 0 0 6m-5.784 6A2.24 2.24 0 0 1 5 13c0-1.355.68-2.75 1.936-3.72A6.3 6.3 0 0 0 5 9c-4 0-5 3-5 4s1 1 1 1zM4.5 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5"/> </svg>',
    "Settings": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-gear-fill" viewBox="0 0 16 16"> <path d="M9.405 1.05c-.413-1.4-2.397-1.4-2.81 0l-.1.34a1.464 1.464 0 0 1-2.105.872l-.31-.17c-1.283-.698-2.686.705-1.987 1.987l.169.311c.446.82.023 1.841-.872 2.105l-.34.1c-1.4.413-1.4 2.397 0 2.81l.34.1a1.464 1.464 0 0 1 .872 2.105l-.17.31c-.698 1.283.705 2.686 1.987 1.987l.311-.169a1.464 1.464 0 0 1 2.105.872l.1.34c.413 1.4 2.397 1.4 2.81 0l.1-.34a1.464 1.464 0 0 1 2.105-.872l.31.17c1.283.698 2.686-.705 1.987-1.987l-.169-.311a1.464 1.464 0 0 1 .872-2.105l.34-.1c1.4-.413 1.4-2.397 0-2.81l-.34-.1a1.464 1.464 0 0 1-.872-2.105l.17-.31c.698-1.283-.705-2.686-1.987-1.987l-.311.169a1.464 1.464 0 0 1-2.105-.872zM8 10.93a2.929 2.929 0 1 1 0-5.86 2.929 2.929 0 0 1 0 5.858z"/> </svg>',
    "About": b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-info-circle-fill" viewBox="0 0 16 16"> <path d="M8 16A8 8 0 1 0 8 0a8 8 0 0 0 0 16m.93-9.412-1 4.705c-.07.34.029.533.304.533.194 0 .487-.07.686-.246l-.088.416c-.287.346-.92.598-1.465.598-.703 0-1.002-.422-.808-1.319l.738-3.468c.064-.293.006-.399-.287-.47l-.451-.081.082-.381 2.29-.287zM8 5.5a1 1 0 1 1 0-2 1 1 0 0 1 0 2"/> </svg>',
    "Servers": DISCORD_SVG,  # Discord servers: the Discord logo
}


def icon_font(px=16):
    from PyQt6.QtGui import QFont, QFontDatabase
    families = set(QFontDatabase.families())
    f = QFont(next((name for name in ICON_FONT if name in families), ICON_FONT[-1]))
    f.setPixelSize(px)
    return f


class NavButton(QPushButton):
    """Sidebar row: icon + label, drawn from the theme tokens (the sliding pill behind it marks the current page)."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(32)
        self.setProperty("_ds", True)
        T.style(self, "QPushButton { background: transparent; border: none; }")

    def restyle(self):
        self.setFixedHeight(T.px(32))  # grows with the font size setting
        self.update()

    def paintEvent(self, event):
        c = T.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if self.underMouse() and not on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*c["hover"]))
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 6, 6)
        color = QColor(*(c["text"] if on or self.underMouse() else c["text_secondary"]))
        p.setPen(color)
        icon_px = T.px(16)
        x = T.px(14)
        svg = NAV_SVGS.get(self.text())
        if svg:  # filled icon in the same colour as the text
            tinted = svg.replace(b'fill="#fff"', f'fill="{color.name()}"'.encode())
            QSvgRenderer(tinted).render(p, QRectF(x, (self.height() - icon_px) / 2, icon_px, icon_px))
        f = T.qfont("body", T.WEIGHT_STRONG if on else 500)
        p.setFont(f)
        tx = x + icon_px + T.px(12)
        p.drawText(QRect(tx, 0, self.width() - tx, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        p.end()


def themed(widget, css):
    """Give an existing widget a design-system look that follows theme changes: css() is re-run by restyle_all."""
    if isinstance(widget, QPushButton):
        widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # no focus ring left lit after a click
    widget.restyle = lambda: T.style(widget, css())
    widget.restyle()
    return widget


class ToggleChip(QPushButton):
    """A small on/off filter chip (e.g. log levels)."""

    def __init__(self, text, checked=True, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.restyle()

    def restyle(self):
        c = T.colors()
        T.style(self, f"QPushButton {{ font-family: '{T.font_family(13)}'; font-size: {T.px(13)}px; font-weight: 500;"
                      f" color: {T.rgb(c['text_secondary'])}; background: transparent; border: 1px solid {T.rgb(c['border_strong'])};"
                      f" border-radius: {T.px(14)}px; padding: 0 {T.px(12)}px; min-height: {T.px(28)}px; }}"
                      f"QPushButton:hover {{ background: {T.rgb(c['hover'])}; }}"
                      f"QPushButton:checked {{ color: {T.rgb(c['text'])}; background: {T.rgb(c['accent'], 45)};"
                      f" border-color: {T.rgb(c['accent'], 160)}; }}")


def scrollbar_css():
    """Thin neutral scrollbars (they widen a little on hover) for everything inside the content panel."""
    c = T.colors()
    handle, hover = T.rgb(c["border_strong"]), T.rgb(c["text_secondary"], 160)
    return (f"QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; border: none; }}"
            f"QScrollBar::handle:vertical {{ background: {handle}; border-radius: 3px; min-height: 32px; margin: 0; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {hover}; margin: 0; }}"
            f"QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; border: none; }}"
            f"QScrollBar::handle:horizontal {{ background: {handle}; border-radius: 3px; min-width: 32px; margin: 0; }}"
            f"QScrollBar::handle:horizontal:hover {{ background: {hover}; margin: 0; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}"
            f"QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}")


PRIMARY_WORDS = {"ok", "save", "submit", "select", "yes", "add", "join server", "test", "export", "import", "apply", "done"}


def popup_css():
    """App-wide: tooltips, menus, message boxes and dropdown lists in the neutral theme colours."""
    c = T.colors()
    font = f"font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px;"
    return (f"QToolTip {{ background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])}; border: 1px solid {T.rgb(c['border_strong'])};"
            f" border-radius: 6px; padding: 5px 8px; {font} font-size: {T.px(12)}px; }}"
            f"QMenu {{ background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])}; border: 1px solid {T.rgb(c['border_strong'])};"
            f" border-radius: 8px; padding: 4px; {font} }}"
            f"QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 4px; background: transparent; }}"
            f"QMenu::item:selected {{ background: {T.rgb(c['hover'])}; }}"
            f"QMenu::item:disabled {{ color: {T.rgb(c['text_disabled'])}; }}"
            f"QMenu::separator {{ height: 1px; background: {T.rgb(c['border'])}; margin: 4px 8px; }}"
            f"QComboBox QAbstractItemView {{ background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])};"
            f" border: 1px solid {T.rgb(c['border_strong'])}; border-radius: 6px; padding: 4px; outline: 0;"
            f" selection-background-color: {T.rgb(c['hover'])}; selection-color: {T.rgb(c['text'])}; }}")


def dialog_css():
    c = T.colors()
    font = f"font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px;"
    lists = "QTreeWidget, QTableWidget, QListWidget, QTreeView, QTableView, QListView"
    return (f"QDialog, QMessageBox, QInputDialog {{ background: {T.rgb(c['layer'])}; }}"
            f"QLabel {{ color: {T.rgb(c['text'])}; background: transparent; border: none; {font} }}"
            + button_css("secondary")
            + button_css("primary").replace("QPushButton", 'QPushButton[primary="true"]')
            + field_css("QLineEdit") + field_css("QTextEdit") + field_css("QPlainTextEdit")
            + f"QTextEdit, QPlainTextEdit {{ padding: {T.px(8)}px; }}"
            f"{lists} {{ background: {T.rgb(c['layer_alt'])}; alternate-background-color: {T.rgb(c['layer_alt'])};"
            f" color: {T.rgb(c['text'])}; border: 1px solid {T.rgb(c['border'])}; border-radius: {T.RADIUS_PANEL}px;"
            f" outline: none; {font} }}"
            f"QTreeWidget::item, QTableWidget::item, QListWidget::item {{ padding: {T.px(4)}px {T.px(6)}px; border: none; }}"
            f"QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{"
            f" background: {T.rgb(c['accent'], 45)}; color: {T.rgb(c['text'])}; }}"
            f"QHeaderView::section {{ background: transparent; color: {T.rgb(c['text_secondary'])}; border: none;"
            f" border-bottom: 1px solid {T.rgb(c['border'])}; padding: {T.px(6)}px {T.px(8)}px; font-weight: 600;"
            f" font-family: '{T.font_family(12)}'; font-size: {T.px(12)}px; }}"
            f"QCheckBox, QRadioButton {{ color: {T.rgb(c['text'])}; {font} }}" + scrollbar_css())


def adopt_dialog(dialog):
    """Give any dialog (old or new) the design-system look: neutral surface, one button style with the main action
    in the accent colour, flat fields and lists. Old per-widget styles are dropped; design-system widgets keep theirs.
    Frameless dialogs that paint themselves are left alone."""
    if (dialog.property("_ds_dialog") or dialog.property("_keep_style")
            or (dialog.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) and not dialog.property("_glass"))):
        return
    dialog.setProperty("_ds_dialog", True)
    for child in dialog.findChildren(QWidget):
        if child.property("_ds") or isinstance(child, QCheckBox):
            continue
        if child.styleSheet():
            T.style(child, "")
            child.setProperty("_ds", None)
        if isinstance(child, QPushButton):
            text = child.text().replace("&", "").strip().lower()
            child.setProperty("primary", child.isDefault() or text in PRIMARY_WORDS)
            child.setMinimumSize(0, 0)  # old fixed sizes (tiny buttons) give way to the standard control height
            child.setMaximumSize(16777215, 16777215)
            child.setProperty("_base_fixed", (0, 0))  # and the old font scaler leaves them alone
            child.setMinimumHeight(T.px(T.CONTROL_HEIGHT))
            if dialog.property("_panel"):
                child.setMinimumWidth(T.px(96))  # OK and Cancel the same size
            child.setCursor(Qt.CursorShape.PointingHandCursor)
            child.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # Enter still presses the default button
    T.style(dialog, dialog_css() + ("QDialog, QMessageBox, QInputDialog { background: transparent; }"
                                    if dialog.property("_glass") else ""))
    dialog.setProperty("_ds", None)


WINDOW_RADIUS = 10  # the app window's corners (the dimmed layer follows them)


class _Dim(QWidget):
    """Dims the app window behind an open panel. A child of the window, so it moves and resizes with it."""

    def __init__(self, host):
        super().__init__(host)
        self.panels = []
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), WINDOW_RADIUS, WINDOW_RADIUS)
        base = T.colors()["base"]
        p.fillPath(path, QColor(base[0], base[1], base[2], 150))


def _round_window(widget):
    """Windows 11 rounded corners and border for a frameless panel (ignored on older Windows)."""
    try:
        import ctypes
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(widget.winId()), 33, ctypes.byref(pref), 4)
    except Exception:
        pass


def plural(n, word):
    """'1 server', '2 servers': counts read right."""
    return f"{n} {word}" if n == 1 else f"{n} {word}es" if word.endswith(("s", "x", "ch")) else f"{n} {word}s"


_EYE = ('<path d="M10.5 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0"/><path d="M0 8s3-5.5 8-5.5S16 8 16 8s-3 5.5-8 5.5S0 8 0 8'
        'm8 3.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7"/>')
_EYE_SLASH = ('<path d="m10.79 12.912-1.614-1.615a3.5 3.5 0 0 1-4.474-4.474l-2.06-2.06C.938 6.278 0 8 0 8s3 5.5 8 5.5a7 7 0 0 0 '
              '2.79-.588M5.21 3.088A7 7 0 0 1 8 2.5c5 0 8 5.5 8 5.5s-.939 1.721-2.641 3.238l-2.062-2.062a3.5 3.5 0 0 0-4.474'
              '-4.474z"/><path d="M5.525 7.646a2.5 2.5 0 0 0 2.829 2.829zm4.95.708-2.829-2.83a2.5 2.5 0 0 1 2.829 2.829zm3.171 '
              '6-12-12 .708-.708 12 12z"/>')  # Bootstrap Icons eye-fill / eye-slash-fill (MIT)


class RevealButton(QPushButton):
    """An eye button that shows or hides a text field's content, or a whole section (any other widget). Hidden to
    start."""

    def __init__(self, field, tooltip="Show or hide", parent=None, kind="secondary"):
        super().__init__(parent)
        self.field = field
        self.kind = kind  # "subtle": see-through, no fill or border until hovered
        self.shown = False
        if isinstance(field, QLineEdit):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        else:
            field.setVisible(False)
        side = T.px(T.CONTROL_HEIGHT)
        self.setFixedSize(side, side)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self.toggle)
        self.setProperty("_ds", True)
        self.restyle()

    def restyle(self):
        T.style(self, button_css(self.kind) + "QPushButton { padding: 0; }")

    def toggle(self):
        self.shown = not self.shown
        if isinstance(self.field, QLineEdit):
            self.field.setEchoMode(QLineEdit.EchoMode.Normal if self.shown else QLineEdit.EchoMode.Password)
        else:
            self.field.setVisible(self.shown)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        from PyQt6.QtCore import QByteArray
        color = "#%02x%02x%02x" % T.colors()["text"]
        path = _EYE if self.shown else _EYE_SLASH
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="{color}">{path}</svg>'
        p = QPainter(self)
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF((self.width() - 16) / 2, (self.height() - 16) / 2, 16, 16))
        p.end()


def tabular(font):
    """Same-width digits, so a changing number (35% -> 36%) doesn't shift sideways."""
    from PyQt6.QtGui import QFont
    font = QFont(font)
    font.setFeature(QFont.Tag("tnum"), 1)
    return font


def paint_progress(p, rect, fraction, accent):
    """A thin progress line: faint track, accent fill that brightens toward its leading edge, fully rounded caps."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    r = rect.height() / 2
    p.setBrush(QColor(255, 255, 255, 20))
    p.drawRoundedRect(rect, r, r)
    if fraction > 0:
        fill = QRectF(rect.x(), rect.y(), max(rect.height(), rect.width() * min(1.0, fraction)), rect.height())
        a = QColor(*accent)
        grad = QLinearGradient(fill.left(), 0, fill.right(), 0)
        grad.setColorAt(0, a.darker(115))
        grad.setColorAt(1, a.lighter(125))
        p.setBrush(grad)
        p.drawRoundedRect(fill, r, r)
    p.restore()


class ProgressLine(QWidget):
    """The progress line as a widget (0-1), for panels. It glides to each new value at 60 fps instead of jumping."""

    def __init__(self, height=4, parent=None):
        super().__init__(parent)
        self.fraction = 0.0  # what it shows
        self.target = 0.0
        self.setFixedHeight(height)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)

    def set_fraction(self, fraction):
        self.target = max(self.target, max(0.0, min(1.0, fraction)))  # progress never goes backwards
        if not self._timer.isActive():
            self._timer.start()

    def _step(self):
        self.fraction += (self.target - self.fraction) * 0.12  # ease out: ~0.3 s to settle at 60 fps
        if abs(self.target - self.fraction) < 0.0005:
            self.fraction = self.target
            self._timer.stop()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        paint_progress(p, QRectF(self.rect()), self.fraction, T.colors()["accent"])
        p.end()


def blur_policy(level=None, tint=None):
    """(accent_state, flags, abgr_color) for Windows SetWindowCompositionAttribute from blur level 0-100.
    0: disabled (state 0). 1-100: Acrylic frost (ACCENT_ENABLE_ACRYLICBLURBEHIND, state 4) whose tint alpha
    ramps 1..80, so the frost deepens smoothly from just-off to heavy (Windows' plain blur-behind has no
    strength control, which made 0 % -> 1 % a jump). None keeps the old standard blur (the main window)."""
    if level is None:
        return (3, 0, 0)
    level = max(0, min(100, int(level)))
    if level <= 0:
        return (0, 0, 0)
    rgb = tint if tint is not None else T.colors()["layer"]
    r, g, b = (max(0, min(255, int(v))) for v in rgb[:3])
    # Acrylic needs alpha >= 1 (0 renders broken on Windows 11); ramp 1..80 across 1..100
    alpha = max(1, round(level * 0.8))
    return (4, 0, (alpha << 24) | (b << 16) | (g << 8) | r)


def desktop_blur(widget, level=None, tint=None):
    """Frosted glass over whatever is behind a frameless, translucent top-level window (desktop, game, other apps):
    Windows blurs it, the widget paints a see-through tint on top. Corners: Windows 11 rounds them at 8 px, so the
    widget paints 8 px corners too. level (0-100, or None for standard blur): 0 turns blur off, 1-50 uses Windows'
    standard blur, 51-100 uses heavier Acrylic frost tinted with `tint` (RGB, default theme layer).
    Returns False when blur is off or Windows can't (the widget then paints a more opaque fill)."""
    import sys
    if level is not None and max(0, min(100, int(level))) <= 0:
        if sys.platform == "win32" and not widget.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
            blur_off(int(widget.winId()))
        widget.setProperty("_desktop_blur", False)
        return False
    if sys.platform != "win32" or widget.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
        return False
    ok = blur_behind(int(widget.winId()), level=level, tint=tint)
    widget.setProperty("_desktop_blur", ok)
    return ok


def blur_off(hwnd):
    """Stop Windows blurring behind a window (before fading it out: a blur can't fade, it would pop at the end)."""
    try:
        import ctypes
        from ctypes import wintypes

        class AccentPolicy(ctypes.Structure):
            _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", wintypes.DWORD),
                        ("animation", ctypes.c_int)]

        class CompositionData(ctypes.Structure):
            _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]
        accent = AccentPolicy(0, 0, 0, 0)
        data = CompositionData(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p), ctypes.sizeof(accent))
        ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


def ease_out(t):
    """Cubic ease-out (0-1): quick start, soft landing. The curve used for every appear/leave animation."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def blur_behind(hwnd, level=None, tint=None):
    """Windows blurs what's behind this window and rounds its corners. Any thread (when level is None/0-50 or tint is
    given). Windows 11 only: Windows 10 can't round them, and a square blurred box around a rounded card looks broken
    (it then gets a solid card instead)."""
    state, flags, color = blur_policy(level, tint)
    if state == 0:
        blur_off(hwnd)
        return False
    try:
        import ctypes
        import sys as _sys
        if _sys.getwindowsversion().build < 22000:
            return False
        from ctypes import wintypes

        class AccentPolicy(ctypes.Structure):
            _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", wintypes.DWORD),
                        ("animation", ctypes.c_int)]

        class CompositionData(ctypes.Structure):
            _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]
        accent = AccentPolicy(state, flags, color, 0)
        data = CompositionData(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p), ctypes.sizeof(accent))  # WCA_ACCENT_POLICY
        ok = bool(ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
    except Exception:
        return False
    return ok


def _host_window(dialog):
    """The app window a panel opens over: its parent's window, else the app's main window when it's showing."""
    from PyQt6.QtWidgets import QApplication
    parent = dialog.parentWidget()
    while parent is not None and isinstance(parent.window(), QDialog):
        parent = parent.window().parentWidget()
    if parent is not None and parent.window().isVisible():
        return parent.window()
    for w in QApplication.topLevelWidgets():
        if type(w).__name__ == "MainWindow" and w.isVisible() and not w.isMinimized():
            return w
    return None


def make_panel(dialog):
    """Before a dialog first shows: no Windows title bar (– □ ✕); its title becomes a heading inside. Esc closes it
    (Qt's own Esc = Cancel). Native file pickers aren't Qt dialogs and keep Windows' own look."""
    if dialog.property("_panel") or type(dialog).__name__ == "QFileDialog":
        return
    dialog.setProperty("_panel", True)
    flags = dialog.windowFlags()
    dialog.setWindowFlags((flags & ~Qt.WindowType.WindowContextHelpButtonHint) | Qt.WindowType.FramelessWindowHint
                          | Qt.WindowType.Dialog)
    pad = T.px(24)
    if type(dialog).__name__ == "QMessageBox":  # no dated system icon
        from PyQt6.QtWidgets import QMessageBox
        dialog.setProperty("_alert", dialog.icon() != QMessageBox.Icon.NoIcon)  # Windows would have played a sound
        dialog.setIcon(QMessageBox.Icon.NoIcon)
        if hasattr(dialog.layout(), "setHorizontalSpacing"):
            dialog.layout().setHorizontalSpacing(0)  # the empty icon column would indent the text
    if dialog.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) or dialog.property("_keep_style"):
        return  # has its own look (Installing Roblox, the snake game): only dimmed and centered
    dialog.setProperty("_glass", True)  # painted by _paint_glass: frosted copy of the app behind, tinted
    dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    title = dialog.windowTitle().strip()
    if title and not any(lbl.text().strip() == title for lbl in dialog.findChildren(QLabel)):
        heading = QLabel(title, dialog)
        heading.setObjectName("_panelTitle")
        heading.setProperty("_ds", True)
        heading.setStyleSheet(f"font-size: {T.px(18)}px; font-weight: 600; color: {T.rgb(T.colors()['text'])};"
                              " background: transparent;")
        top = pad
        dialog.setContentsMargins(0, top + heading.sizeHint().height(), 0, 0)
        dialog.setProperty("_panel_title_top", top)
    lay = dialog.layout()
    if lay is not None:  # at least the standard padding all round (just a small gap under a heading)
        m = lay.contentsMargins()
        top = T.px(12) if dialog.findChild(QLabel, "_panelTitle") is not None else max(m.top(), pad)
        lay.setContentsMargins(max(m.left(), pad), top, max(m.right(), pad), max(m.bottom(), pad))


PANEL_RADIUS = 12


def _frosted(image, steps=(8, 4)):
    """A cheap, smooth blur: shrink and grow back twice."""
    for k in steps:
        small = image.scaled(max(1, image.width() // k), max(1, image.height() // k),
                             Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        image = small.scaled(image.width(), image.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image


def _capture_backdrop(dialog):
    """What the panel sits on (the dimmed app window), blurred: the glass shows it through its tint."""
    host = dialog.property("_panel_host")
    if host is None or not dialog.isVisible():
        dialog.setProperty("_backdrop", None)
        # No desktop blur behind a hostless panel (the update panel at opening): on Windows 11 it hid the whole
        # panel, leaving only a frosted blank (seen in 4.13.2). It's a solid card instead.
        return
    area = QRect(host.mapFromGlobal(dialog.mapToGlobal(QPoint(0, 0))), dialog.size()).intersected(host.rect())
    if area.isEmpty():
        return
    dialog.setProperty("_backdrop", _frosted(host.grab(area).toImage()))
    dialog.update()


def _paint_glass(dialog):
    c = T.colors()
    p = QPainter(dialog)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    blurred = bool(dialog.property("_desktop_blur"))
    radius = 8 if blurred else PANEL_RADIUS  # 8: Windows 11's own rounding of a blurred window
    path.addRoundedRect(QRectF(dialog.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.setClipPath(path)
    backdrop = dialog.property("_backdrop")
    if isinstance(backdrop, QImage) and not backdrop.isNull():
        p.drawImage(QRectF(dialog.rect()), backdrop)
        tint = 0.78  # how much of the theme colour covers the frosted picture
    elif blurred:
        tint = 0.74  # Windows blurs the desktop behind it
    else:
        tint = 0.97  # nothing to frost (opened before the window shows): nearly solid
    p.fillPath(path, QColor(*c["layer"], round(255 * tint)))
    sheen = QLinearGradient(0, 0, 0, T.px(72))  # a faint light on the upper edge, fading out
    sheen.setColorAt(0, QColor(255, 255, 255, 60 if c["light"] else 14))
    sheen.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(0, 0, dialog.width(), T.px(72)), sheen)
    p.setClipping(False)
    p.setPen(QPen(QColor(0, 0, 0, 30) if c["light"] else QColor(255, 255, 255, 36), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.end()


def _widen(dialog):
    """Small forms get room to breathe (message boxes size themselves). Runs at show: QInputDialog only builds and
    size-locks its layout then."""
    if type(dialog).__name__ == "QMessageBox" or not dialog.property("_glass") or dialog.width() >= T.px(400):
        return
    lay = dialog.layout()
    if lay is not None and lay.sizeConstraint() in (QLayout.SizeConstraint.SetFixedSize,
                                                    QLayout.SizeConstraint.SetMinAndMaxSize):
        lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    if lay is not None:
        lay.setSpacing(max(lay.spacing(), T.px(12)))
    dialog.setMaximumWidth(16777215)
    dialog.setMinimumWidth(T.px(400))
    dialog.resize(T.px(400), dialog.height())


def _place_panel(dialog, recapture=True):
    heading = dialog.findChild(QLabel, "_panelTitle")
    if heading is not None:
        lay = dialog.layout()
        left = lay.contentsMargins().left() if lay is not None else T.px(20)
        text = dialog.findChild(QLabel, "qt_msgbox_label")  # line up with a message box's text
        if text is not None and text.x() > 0 and lay is not None:
            m = lay.contentsMargins()
            extra = text.x() + text.contentsMargins().left() - m.left()  # Qt's hidden icon column
            if extra > 0 and not dialog.property("_panel_evened"):
                dialog.setProperty("_panel_evened", True)
                lay.setContentsMargins(max(0, m.left() - extra), m.top(), m.right(), m.bottom())
                lay.activate()
            left = text.x() + text.contentsMargins().left()
        heading.setGeometry(left, dialog.property("_panel_title_top") or 0, dialog.width() - 2 * left,
                            heading.sizeHint().height())
    host = dialog.property("_panel_host")
    if host is not None:
        center = host.mapToGlobal(host.rect().center())
        dialog.move(center.x() - dialog.width() // 2, center.y() - dialog.height() // 2)
    if recapture and dialog.property("_glass"):
        _capture_backdrop(dialog)


ALERT_SOUND = None  # set by the app: plays the user's notification sound where Windows would play its own


def _drag_window(window):
    """Move a window with the mouse until the left button is let go (works while a panel blocks the window)."""
    import ctypes
    from PyQt6.QtGui import QCursor
    start_cursor, start_pos = QCursor.pos(), window.pos()
    timer = QTimer(window)

    def follow():
        if not ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000:  # left button released
            timer.stop()
            timer.deleteLater()
            return
        window.move(start_pos + QCursor.pos() - start_cursor)
    timer.timeout.connect(follow)
    timer.start(8)


class PanelDrag(QAbstractNativeEventFilter):
    """While a panel is open the app window behind it is blocked, and Windows dings at a click there. Instead the
    click drags the app window (the panel moves with it), with no sound."""

    def nativeEventFilter(self, event_type, message):
        if event_type != b"windows_generic_MSG":
            return False, 0
        from ctypes import wintypes
        from PyQt6.QtWidgets import QApplication
        msg = wintypes.MSG.from_address(int(message))
        lparam = (msg.lParam or 0) & 0xFFFFFFFF
        blocked_click = msg.message == 0x0020 and lparam >> 16 == 0x0201 and lparam & 0xFFFF == 0xFFFE  # WM_SETCURSOR, HTERROR
        if not (blocked_click or msg.message in (0x0201, 0x00A1)):  # or WM_LBUTTONDOWN / WM_NCLBUTTONDOWN
            return False, 0
        panel = QApplication.activeModalWidget()
        if panel is None or not panel.property("_panel"):
            return False, 0
        host = _host_window(panel)
        if host is None or int(host.winId()) not in (msg.hWnd, msg.wParam if blocked_click else 0):
            return False, 0
        _drag_window(host)
        return True, 1


class SmoothScroll(QObject):
    """App-wide: a mouse wheel notch glides the page instead of jumping (touchpads already scroll smoothly)."""
    STEP = 110  # pixels per notch, before UI scaling
    MS = 220

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Wheel or not event.pixelDelta().isNull() or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False
        from PyQt6.QtCore import QEasingCurve, QVariantAnimation
        from PyQt6.QtWidgets import QAbstractItemView, QAbstractScrollArea
        area = obj.parent()
        if not isinstance(area, QAbstractScrollArea) or obj is not area.viewport():
            return False
        if isinstance(area, QAbstractItemView) and area.verticalScrollMode() != QAbstractItemView.ScrollMode.ScrollPerPixel:
            return False
        dy = event.angleDelta().y()
        bar = area.verticalScrollBar()
        if not dy or bar.maximum() <= bar.minimum():
            return False
        anim = getattr(bar, "_smooth", None)
        if anim is None:
            anim = bar._smooth = QVariantAnimation(bar)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda v, b=bar: b.setValue(int(v)))
        start = anim.endValue() if anim.state() == QVariantAnimation.State.Running else bar.value()
        step = area.property("smooth_step") or self.STEP  # a list can ask for its own step and glide (Logs)
        target = max(bar.minimum(), min(bar.maximum(), int(start - dy / 120 * T.px(step))))
        anim.stop()
        anim.setDuration(area.property("smooth_ms") or self.MS)
        anim.setStartValue(bar.value())
        anim.setEndValue(target)
        anim.start()
        return True


class DialogStyler(QObject):
    """Installed on the application: styles every dialog the moment it is first shown, and opens it as a panel over
    the app window (dimmed behind) instead of a separate Windows window."""

    def eventFilter(self, obj, event):
        kind = event.type()
        if (kind == QEvent.Type.MouseButtonPress and isinstance(obj, QDialog) and obj.property("_panel")
                and event.button() == Qt.MouseButton.LeftButton):  # the panel's empty space drags the app with it
            host = _host_window(obj)
            if host is not None:
                _drag_window(host)
                return True
        if kind == QEvent.Type.Polish and isinstance(obj, QDialog):
            try:
                make_panel(obj)
            except RuntimeError:
                pass
        elif kind == QEvent.Type.Paint and isinstance(obj, QDialog) and obj.property("_glass"):
            try:
                _paint_glass(obj)
            except RuntimeError:
                pass
        elif isinstance(obj, QDialog) and obj.property("_panel") and kind in (QEvent.Type.Hide, QEvent.Type.Resize):
            try:
                if kind == QEvent.Type.Hide:
                    self._undim(obj)
                else:
                    _place_panel(obj)
            except RuntimeError:
                pass
        elif kind in (QEvent.Type.Resize, QEvent.Type.Move) and isinstance(obj, QWidget) and obj.property("_dim_host"):
            dim = obj.findChild(_Dim)
            if dim is not None:
                dim.setGeometry(obj.rect())
                for panel in list(dim.panels):
                    _place_panel(panel, recapture=kind == QEvent.Type.Resize)  # same view behind when only moved
        if event.type() == QEvent.Type.Show:
            try:
                if isinstance(obj, QDialog):
                    if obj.property("_panel"):
                        self._dim(obj)
                    if obj.property("_alert") and ALERT_SOUND:
                        obj.setProperty("_alert", False)
                        ALERT_SOUND()
                    adopt_dialog(obj)
                    layout = obj.layout()
                    if layout is not None and layout.hasHeightForWidth():  # wrapped text: grow to fit, never squeeze
                        needed = layout.totalHeightForWidth(obj.width())
                        if needed > obj.height():
                            obj.resize(obj.width(), needed)
                    if obj.property("_panel"):
                        _widen(obj)
                        _place_panel(obj)
                        _round_window(obj)
                        QTimer.singleShot(0, lambda d=obj: _place_panel(d) if d.isVisible() else None)  # after layout
                elif isinstance(obj, QMenu):  # menus inherit the window's old style otherwise
                    T.style(obj, popup_css())
                elif type(obj).__name__ in ("QComboBoxPrivateContainer", "QTipLabel"):  # dropdown lists, tooltips:
                    T.style(obj, popup_css())  # coloured for the current theme each time they open
            except RuntimeError:
                pass
        return False

    def _dim(self, dialog):
        host = _host_window(dialog)
        dialog.setProperty("_panel_host", host)
        if host is None:
            return
        dim = host.findChild(_Dim, options=Qt.FindChildOption.FindDirectChildrenOnly)
        if dim is None:
            dim = _Dim(host)
            host.setProperty("_dim_host", True)
            host.installEventFilter(self)
        if dialog not in dim.panels:
            dim.panels.append(dialog)
        dim.setGeometry(host.rect())
        dim.raise_()
        dim.show()

    @staticmethod
    def _undim(dialog):
        host = dialog.property("_panel_host")
        dim = host.findChild(_Dim, options=Qt.FindChildOption.FindDirectChildrenOnly) if host is not None else None
        if dim is not None:
            if dialog in dim.panels:
                dim.panels.remove(dialog)
            if not dim.panels:
                dim.hide()


class Card(QFrame):
    """A grouped surface (settings groups, stat tiles, lists on Home): card colour, hairline border, rounded."""

    def __init__(self, margins=None, spacing=0, parent=None):
        super().__init__(parent)
        self.body = QVBoxLayout(self)
        m = T.SPACE["l"] if margins is None else margins
        self.body.setContentsMargins(*(m if isinstance(m, tuple) else (m, m, m, m)))
        self.body.setSpacing(spacing)
        self.restyle()

    def restyle(self):
        T.style(self, "Card { background: transparent; border: none; }")  # drawn in paintEvent
        self.update()

    def paintEvent(self, event):
        # drawn here (not a style sheet) so the transparency slider updates every card instantly with a repaint
        c = T.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        r = T.RADIUS_PANEL + 2
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r)
        p.fillPath(path, QColor(*c["card"], round(255 * max(0.0, min(1.0, T.surface_alpha())))))
        p.setPen(QPen(QColor(*c["border"]), 1))
        p.drawPath(path)


class StatTile(Card):
    """A number with a caption above and a short note under it (Home: today's snipes, join times)."""

    def __init__(self, caption, parent=None):
        super().__init__((T.SPACE["l"], T.SPACE["m"], T.SPACE["l"], T.SPACE["m"]), 2, parent)
        self.caption = Label(caption, "caption", "secondary", weight=T.WEIGHT_MEDIUM)
        self.value = Label("—", "subtitle", weight=T.WEIGHT_BOLD)
        self.note = Label("", "caption", "secondary")
        for w in (self.caption, self.value, self.note):
            self.body.addWidget(w)

    def set(self, value, note=""):
        self.value.setText(value)
        self.note.setText(note)


class Divider(QWidget):
    """A 1 px hairline in the border colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setProperty("_ds", True)

    def restyle(self):
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(*T.colors()["border"]))


def dot_icon(color, size=None):
    """A small glowing light as an icon (table and list cells): the same size as Home's recent-snipe lights
    (14 px box, 2.6 px core), so its glow isn't cut off. Show it at size x size (setIconSize)."""
    from PyQt6.QtGui import QIcon, QPixmap
    size = size or T.px(14)
    pix = QPixmap(size * 2, size * 2)  # drawn at 2x so it stays crisp on high-DPI screens
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    paint_status_dot(p, QRectF(0, 0, size, size).center(), color, core=T.px(2.6))  # same light, no pulse
    p.end()
    return QIcon(pix)


class ListRow(QWidget):
    """A row inside a carded list: draws a hairline above itself, except for the first row (set `first`)."""
    first = False

    def paintEvent(self, event):
        if self.first:
            return
        p = QPainter(self)
        p.setPen(QColor(*T.colors()["border"]))
        p.drawLine(T.SPACE["m"], 0, self.width() - T.SPACE["m"], 0)



class JumpSlider(QSlider):
    """A slider whose handle jumps to where you click on the track (then keeps following the mouse)."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.orientation() == Qt.Orientation.Horizontal:
            value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), round(event.position().x()) - 8,
                                                   max(1, self.width() - 16))
            self.setValue(value)
        super().mousePressEvent(event)  # the handle is under the mouse now, so the drag continues from here


class SidebarStatus(QWidget):
    """Its own panel under the sidebar (the window background draws it, like the other panels): the sniper's state
    (dot + text) and one Start / Stop / Resume button. 12 px padding on every side, 8 px between the two."""
    toggle = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.body = QVBoxLayout(self)
        # 12 px visual padding all round: the status line is ~6 px taller than its text, so its top margin is 9
        self.body.setContentsMargins(T.SPACE["m"], T.SPACE["m"] - 3, T.SPACE["m"], T.SPACE["m"])
        self.body.setSpacing(T.SPACE["s"])
        self.status = StatusDot("Stopped", "idle")
        self.status.layout().setContentsMargins(2, 0, 0, 0)  # the dot lines up with the button's rounded edge
        self.body.addWidget(self.status)
        self.button = Button("Start sniping", "primary")
        self.button.clicked.connect(self.toggle.emit)
        self.body.addWidget(self.button)
        self._shown = None

    def set_state(self, state, detail=""):
        """state: "Sniping", "Paused" or "Stopped"."""
        shown = (state, detail)
        if shown == self._shown:  # refreshed every second: only touch the widgets when something changed
            return
        self._shown = shown
        level = {"Sniping": "success", "Paused": "warning", "Starting": "warning"}.get(state, "idle")
        self.status.set(f"{state} \u00b7 {detail}" if detail else state, level)
        self.button.setText({"Sniping": "Stop sniping", "Paused": "Resume",
                             "Starting": "Initializing\u2026"}.get(state, "Start sniping"))
        self.button.setToolTip("Click to cancel starting" if state == "Starting" else "")
