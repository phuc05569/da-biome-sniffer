"""Keywords: biome list on the left (switch + keyword count), the selected biome on the right:
pause time, alert switches, keyword chips + add field, and its blacklist. "Global" holds the global blacklist.

Only the UI is new: every change goes through the controller (main window), which uses the existing keyword
tables and save path, so keywords.json and detection behave exactly as before.
"""
import math
import random
import re
import time

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QConicalGradient, QImage, QIntValidator, QLinearGradient, QPainter, QPainterPath, QPen,
                         QRadialGradient)
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QInputDialog, QListWidget, QListWidgetItem, QMessageBox,
                             QScrollArea, QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Button, Card, Chip, FlowLayout, Label, SettingRow, TextField, tabular

GLOBAL = "Global"


class ChipBox(QWidget):
    """Removable chips + an add field. Emits added(text) / removed(text)."""
    added = pyqtSignal(str)
    removed = pyqtSignal(str)

    def __init__(self, placeholder):
        super().__init__()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(T.SPACE["s"])
        self.chips = QWidget()
        self.flow = FlowLayout(self.chips, spacing=T.SPACE["s"])
        col.addWidget(self.chips)
        self.empty = Label("None yet.", "caption", "secondary")
        col.addWidget(self.empty)
        add_row = QHBoxLayout()
        self.field = TextField(placeholder)
        self.field.setMaximumWidth(T.px(320))
        self.field.returnPressed.connect(self._add)
        add_btn = Button("Add", "secondary")
        add_btn.clicked.connect(self._add)
        add_row.addWidget(self.field)
        add_row.addWidget(add_btn)
        add_row.addStretch()
        col.addLayout(add_row)

    def set_items(self, items):
        while self.flow.count():
            item = self.flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text in items:
            chip = Chip(text)
            chip.removed.connect(self.removed.emit)
            self.flow.addWidget(chip)
        self.empty.setVisible(not items)
        self.chips.updateGeometry()

    def _add(self):
        text = self.field.text().strip()
        if text:
            self.added.emit(text)
            self.field.clear()


class ColorWheel(QWidget):
    """A round hue/saturation wheel: click or drag to pick. Brightness is set apart (the bar under it)."""
    picked = pyqtSignal()

    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.hue, self.sat, self.val = 0.0, 1.0, 1.0
        self._image = None

    def color(self):
        return QColor.fromHsvF(self.hue, self.sat, self.val)

    def set_color(self, rgb):
        h, s, v, _ = QColor(*rgb).getHsvF()
        self.hue, self.sat, self.val = max(0.0, h), s, v  # grey has no hue (-1)
        self.update()

    def _radius(self):
        return self.width() / 2 - 8  # room for the handle at the rim

    def _wheel(self):
        dpr = self.devicePixelRatioF()
        if self._image is None or self._image.devicePixelRatio() != dpr:
            side = round(self.width() * dpr)
            img = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c, r = self.width() / 2, self._radius()
            centre = QPointF(c, c)
            hues = QConicalGradient(centre, 0)
            for i in range(25):
                hues.setColorAt(i / 24, QColor.fromHsvF((i % 24) / 24, 1, 1))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(hues)
            p.drawEllipse(centre, r, r)
            white = QRadialGradient(centre, r)
            for stop, alpha in ((0, 255), (0.25, 200), (0.6, 70), (1, 0)):  # eased: more room for soft pastels
                white.setColorAt(stop, QColor(255, 255, 255, alpha))
            p.setBrush(white)
            p.drawEllipse(centre, r, r)
            p.end()
            self._image = img
        return self._image

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawImage(0, 0, self._wheel())
        c, r = self.width() / 2, self._radius()
        p.setPen(Qt.PenStyle.NoPen)
        if self.val < 1:  # darker colours: the whole wheel dims with the brightness bar
            p.setBrush(QColor(0, 0, 0, round(255 * (1 - self.val))))
            p.drawEllipse(QPointF(c, c), r, r)
        angle = self.hue * 2 * math.pi  # QConicalGradient runs counter-clockwise from 3 o'clock
        at = QPointF(c + math.cos(angle) * self.sat * r, c - math.sin(angle) * self.sat * r)
        paint_handle(p, at, self.color())

    def _pick(self, pos):
        c, r = self.width() / 2, self._radius()
        dx, dy = pos.x() - c, c - pos.y()
        self.hue = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
        self.sat = min(1.0, math.hypot(dx, dy) / r)
        self.update()
        self.picked.emit()

    def mousePressEvent(self, event):
        self._pick(event.position())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event.position())


def paint_handle(p, at, color, radius=7.0):
    """A picker handle: the colour inside a flat white ring (no shadow)."""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255))
    p.drawEllipse(at, radius + 2.5, radius + 2.5)
    p.setBrush(color)
    p.drawEllipse(at, radius, radius)
    p.restore()


class BrightnessBar(QWidget):
    """A rounded bar from black to the picked colour: click or drag to set how bright it is."""
    moved = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Brightness")
        self.value, self.hue, self.sat = 1.0, 0.0, 1.0
        self.low = 0.25  # darker than this the dot can't be seen on the dark theme

    def _span(self):
        return 9.0, self.width() - 9.0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right = self._span()
        track = QRectF(left - 5, self.height() / 2 - 3.5, right - left + 10, 7)
        ramp = QLinearGradient(track.topLeft(), track.topRight())
        ramp.setColorAt(0, QColor.fromHsvF(self.hue, self.sat, self.low))
        ramp.setColorAt(1, QColor.fromHsvF(self.hue, self.sat, 1.0))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(ramp)
        p.drawRoundedRect(track, 3.5, 3.5)
        x = left + (right - left) * (self.value - self.low) / (1 - self.low)
        paint_handle(p, QPointF(x, self.height() / 2), QColor.fromHsvF(self.hue, self.sat, self.value), 4.5)

    def _set(self, x):
        left, right = self._span()
        t = min(1.0, max(0.0, (x - left) / (right - left)))
        self.value = self.low + (1 - self.low) * t
        self.update()
        self.moved.emit(self.value)

    def mousePressEvent(self, event):
        self._set(event.position().x())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set(event.position().x())


class Swatch(QWidget):
    """A round preset colour; click to use it."""
    chosen = pyqtSignal(object)

    def __init__(self, rgb, tip):
        super().__init__()
        self.rgb = tuple(rgb)
        self._hover = False
        self.setFixedSize(19, 19)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        self.chosen.emit(self.rgb)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QRectF(self.rect()).center()
        r = 7.0 if self._hover else 6.0
        p.setPen(QPen(QColor(255, 255, 255, 60 if self._hover else 30), 1))
        p.setBrush(QColor(*self.rgb))
        p.drawEllipse(centre, r, r)


class ColorPopup(QWidget):
    """Pops up under a biome's dot: a preview, a colour wheel, a brightness bar, preset colours, Reset and Done.
    Changes show live; the colour is saved when the popup closes."""
    changed = pyqtSignal(object)   # (r, g, b) while you pick
    finished = pyqtSignal(object)  # (r, g, b), or None for Reset

    PRESETS = ("Glitched", "Dreamspace", "Cyberspace", "Singularity", "Radiant Forest", "Lost Forest", "Star Fall",
               "Hell", "Heaven", "Null")

    def __init__(self, name, rgb, default):
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._result, self._default = tuple(rgb), tuple(default)
        self._burst = name in RARE_BIOMES
        box = QVBoxLayout(self)
        pad = T.SPACE["l"]
        box.setContentsMargins(pad, pad, pad, pad)
        box.setSpacing(T.SPACE["m"])

        head = QHBoxLayout()
        head.setSpacing(T.SPACE["s"])
        self.preview = QWidget()
        self.preview.setFixedSize(26, 22)
        self.preview.paintEvent = self._paint_preview
        head.addWidget(self.preview)
        head.addWidget(Label(name, "body", weight=T.WEIGHT_STRONG), 1)
        self.code = Label("", "caption", "secondary")
        self.code.setFont(tabular(self.code.font()))
        head.addWidget(self.code)
        box.addLayout(head)

        self.wheel = ColorWheel(T.px(184))
        box.addWidget(self.wheel, 0, Qt.AlignmentFlag.AlignHCenter)
        self.bright = BrightnessBar()
        box.addWidget(self.bright)

        swatches = QHBoxLayout()
        swatches.setSpacing(2)
        for biome in self.PRESETS:
            sw = Swatch(T.default_biome_color(biome), biome)
            sw.chosen.connect(self._use)
            swatches.addWidget(sw)
        swatches.addStretch()
        box.addLayout(swatches)

        foot = QHBoxLayout()
        foot.setSpacing(T.SPACE["s"])
        reset = Button("Reset", "subtle")
        reset.setToolTip("Back to the biome's own colour")
        reset.clicked.connect(self._reset)
        foot.addWidget(reset)
        foot.addStretch()
        done = Button("Done", "primary")
        done.clicked.connect(self.close)
        foot.addWidget(done)
        box.addLayout(foot)

        self.wheel.set_color(self._result)
        self.wheel.val = max(self.bright.low, self.wheel.val)
        self.wheel.picked.connect(self._live)
        self.bright.moved.connect(self._brightness)
        self._sync()

    def _sync(self):
        self.bright.hue, self.bright.sat, self.bright.value = self.wheel.hue, self.wheel.sat, self.wheel.val
        self.bright.update()
        self.preview.update()
        self.code.setText(self.wheel.color().name().upper())

    def _brightness(self, value):
        self.wheel.val = value
        self.wheel.update()
        self._live()

    def _use(self, rgb):
        self.wheel.set_color(rgb)
        self.wheel.val = max(self.bright.low, self.wheel.val)
        self._live()

    def _live(self):
        c = self.wheel.color()
        self._result = (c.red(), c.green(), c.blue())
        self._sync()
        self.changed.emit(self._result)

    def _paint_preview(self, event):
        p = QPainter(self.preview)
        paint_star(p, QRectF(self.preview.rect()).center(), self._result or self._default, 9, burst=self._burst)
        p.end()

    def _reset(self):
        self._result = None
        self.close()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        from ui.components import desktop_blur
        if desktop_blur(self):
            self.update()

    def closeEvent(self, event):
        self.finished.emit(self._result)
        super().closeEvent(event)

    def paintEvent(self, event):
        c = T.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        frosted = bool(self.property("_desktop_blur"))
        radius = T.RADIUS_PANEL  # Windows rounds a blurred window at 8 px: match it
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*c["layer_alt"], 125 if frosted else 236))  # frosted glass: the desktop shows, blurred
        p.drawRoundedRect(rect, radius, radius)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(*c["border_strong"]), 1))
        p.drawRoundedRect(rect, radius, radius)


def star_color(color):
    """The star's colour: its hue at the one even glow brightness every light uses (T.glow_color)."""
    return QColor(*T.glow_color(color))


CHOSEN_SPIN = 100.0  # degrees a second the chosen biome's star turns: just a little slower than hovered
HOVER_SPIN = 120.0  # hovered: the fastest, colours to match
FLOW_PER_DEGREE = 2.0 / 40.0  # colours flow 1x at rest, +1x for every 20°/s the star turns
BOOST_TIME = 0.7  # seconds to change speed (chosen, or back down from hovered), on an S-curve
SETTLE_TURN = 180  # let go: the star slows down over about half a turn, landing upright
SETTLE_MAX = 5.0  # seconds, at most (a star that had barely started turning)
RARE_BIOMES = ("Glitched", "Dreamspace", "Cyberspace", "Singularity", "Radiant Forest")  # their star bursts


def paint_star(p, centre, color, arm, shine=1.0, burst=False):
    """A glowing star like a lens flare: needle-thin, see-through rays that fade toward their tips (the side ones a
    little longer), a white-hot core and a soft glow of its own colour that follows the rays (no round halo). burst: four shorter rays between them too
    (the rare biomes), an eight-ray starburst. No rings, no 3D shading."""
    c = star_color(color)

    def tint(f, alpha):  # the colour toward white by f, see-through by alpha
        q = QColor(round(c.red() + (255 - c.red()) * f), round(c.green() + (255 - c.green()) * f),
                   round(c.blue() + (255 - c.blue()) * f))
        q.setAlphaF(max(0.0, min(1.0, alpha * shine)))
        return q
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    def ray(angle, length, width):
        rad = math.radians(angle)
        dx, dy = math.cos(rad), math.sin(rad)
        tip = QPointF(centre.x() + dx * length, centre.y() + dy * length)
        side = QPointF(-dy * width, dx * width)
        path = QPainterPath(centre + side)
        path.quadTo(centre + side * 0.15 + QPointF(dx, dy) * length * 0.3, tip)  # curves in: a needle, not a wedge
        path.quadTo(centre - side * 0.15 + QPointF(dx, dy) * length * 0.3, centre - side)
        path.closeSubpath()
        return path
    rays = [(a, 1.12 if a in (0, 180) else 1.0) for a in (0, 90, 180, 270)]
    if burst:
        rays += [(a, 0.62) for a in (45, 135, 225, 315)]
    # the glow hugs the rays: wide, faint copies of them, fattest near the middle and thinning out to the tips
    for reach, width, alpha in ((0.95, 0.13, 0.07), (0.72, 0.2, 0.07), (0.5, 0.3, 0.08), (0.32, 0.42, 0.09)):
        p.setBrush(tint(0.0, alpha))
        for angle, length in rays:
            p.drawPath(ray(angle, arm * length * reach, arm * width))
    for reach, width, whiten, alpha in ((1.0, 0.035, 0.05, 0.36), (0.7, 0.045, 0.22, 0.5), (0.42, 0.055, 0.45, 0.6)):
        p.setBrush(tint(whiten, alpha))  # stacked: the rays fade out toward their tips
        for angle, length in rays:
            p.drawPath(ray(angle, arm * length * reach, max(0.75, arm * width)))  # never thinner than the screen shows
    core = QRadialGradient(centre, arm * 0.17)
    core.setColorAt(0, tint(0.6, 0.6))  # gently brighter than the rays, not a white dot
    core.setColorAt(0.4, tint(0.3, 0.3))
    core.setColorAt(1, tint(0.0, 0.0))
    p.setBrush(core)
    p.drawEllipse(centre, arm * 0.17, arm * 0.17)  # a small white-hot core: the middle stays slim and see-through
    p.restore()


class BiomeDot(QWidget):
    """The biome's colour as a small light. Hover shows a ring; click opens the colour wheel."""
    clicked = pyqtSignal()

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.color = T.biome_color(name)
        self._hover = False
        self.spin = 0.0  # degrees: the chosen biome's star turns with its colours
        self.setFixedSize(T.px(36), T.px(30))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Change colour")

    def set_color(self, rgb):
        self.color = tuple(rgb)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._hover = False
            self.clicked.emit()
        event.accept()  # the row isn't selected by a click on the dot

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # hover: the star grows a little and shines brighter (no ring around it)
        centre = QRectF(self.rect()).center()
        if self.spin:
            p.translate(centre)
            p.rotate(self.spin % 360)
            p.translate(-centre)
        paint_star(p, centre, self.color, T.px(14 if self._hover else 13),
                   1.0 if self._hover else 0.85, burst=self.name in RARE_BIOMES)


class TitleStar(QWidget):
    """The chosen biome's star, left of its name on the right."""

    def __init__(self):
        super().__init__()
        self.name = None
        self.setFixedSize(T.px(26), T.px(26))

    def set_biome(self, name, color=None):
        self.name = name
        self.color = color or (T.biome_color(name) if name else None)
        self.setVisible(name is not None)
        self.update()

    def paintEvent(self, event):
        if self.name:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint_star(p, QRectF(self.rect()).center(), self.color, T.px(12),
                       burst=self.name in RARE_BIOMES)


_PALETTES = {}  # (art path, biome colour) -> its colours, worked out once


def biome_palette(path, color):
    """A biome's colours: the main colours of its art (white, grey and near-black left out, so its emblem and its
    text don't count), else shades of its own colour. Darkest first."""
    key = (path, tuple(color))
    if key in _PALETTES:
        return _PALETTES[key]
    found = []
    art = QImage(path) if path else QImage()
    if not art.isNull():
        small = art.scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        for y in range(small.height()):
            for x in range(small.width()):
                c = small.pixelColor(x, y)
                if c.alpha() > 200 and c.hsvSaturationF() > 0.3 and c.valueF() > 0.18:
                    found.append(c)
    if len(found) >= 8:
        found.sort(key=lambda c: (c.hsvHueF(), c.valueF()))
        size = len(found) // 4
        groups = [found[i * size:(i + 1) * size] for i in range(4)]
        colors = [tuple(round(sum(getattr(c, k)() for c in g) / len(g)) for k in ("red", "green", "blue"))
                  for g in groups if g]
    else:
        colors = color_palette(color)
    colors.sort(key=lambda c: sum(c))
    bright = QColor(*colors[-1]).lighter(150)  # one bright wisp, so the clouds stand apart as they move
    colors.append((bright.red(), bright.green(), bright.blue()))
    _PALETTES[key] = colors
    return colors


def color_palette(color):
    """Four colours made from one: its neighbours on the colour wheel at different brightness, so even one picked
    colour gives clouds that read apart. A grey (no hue) gives greys of different brightness."""
    h, sat, v, _ = QColor(*color).getHsvF()
    if h < 0 or sat < 0.12:
        shades = [QColor.fromHsvF(0, 0, max(0.2, min(1.0, v * f))) for f in (0.45, 0.7, 1.0, 1.25)]
    else:
        shades = [QColor.fromHsvF((h + dh) % 1.0, min(1.0, max(0.35, sat * fs)), min(1.0, max(0.3, v * fv)))
                  for dh, fs, fv in ((-0.05, 1.0, 0.55), (0.0, 1.0, 0.8), (0.04, 0.85, 1.0), (0.08, 0.7, 1.1))]
    return [(c.red(), c.green(), c.blue()) for c in shades]


_NEBULAE = {}  # (colours, seed) -> its nebula texture, made once


def nebula(colors, seed, w=96, h=16, curve=1.5):
    """A nebula made from the biome's colours: soft, wispy clouds with see-through gaps (layered noise, bent by
    more noise so it streaks and curls instead of making round blobs). It repeats left to right without a seam
    and is stored twice side by side, so it can drift forever."""
    key = (tuple(colors), seed, curve)
    if key in _NEBULAE:
        return _NEBULAE[key]
    rnd = random.Random(seed)

    def layer(cell):
        cols, rows = max(1, w // cell), h // cell + 2
        grid = [[rnd.random() for _ in range(cols)] for _ in range(rows)]

        def at(x, y):
            fx, fy = x / cell, y / cell
            x0, y0 = int(math.floor(fx)), int(math.floor(fy))
            tx, ty = fx - x0, fy - y0
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)  # smooth, no grid lines
            r0, r1 = grid[y0 % rows], grid[(y0 + 1) % rows]
            a, b = r0[x0 % cols], r0[(x0 + 1) % cols]
            c, d = r1[x0 % cols], r1[(x0 + 1) % cols]
            return (a + (b - a) * tx) * (1 - ty) + (c + (d - c) * tx) * ty
        return at
    octaves = [(layer(cell), weight) for cell, weight in ((24, 0.55), (12, 0.27), (6, 0.13), (3, 0.05))]
    warp_x, warp_y = layer(32), layer(16)
    values = []
    for y in range(h):
        for x in range(w):
            wx = x + 14 * (warp_x(x, y) - 0.5)  # bend the clouds into streaks and curls
            wy = y + 5 * (warp_y(x, y) - 0.5)
            values.append(sum(fn(wx % w, wy) * weight for fn, weight in octaves))
    lo, hi = min(values), max(values)
    stops = [QColor(*c) for c in colors]
    img = QImage(w * 2, h, QImage.Format.Format_ARGB32_Premultiplied)
    for i, v in enumerate(values):
        n = ((v - lo) / ((hi - lo) or 1)) ** curve  # wisps: most of it faint, a few bright streaks (lower curve: more)
        pos = n * (len(stops) - 1)
        j = min(len(stops) - 2, int(pos))
        f = pos - j
        a, b = stops[j], stops[j + 1]
        alpha = max(0.0, min(1.0, (n - 0.12) / 0.7))
        c = QColor(round(a.red() + (b.red() - a.red()) * f), round(a.green() + (b.green() - a.green()) * f),
                   round(a.blue() + (b.blue() - a.blue()) * f), round(235 * alpha))
        x, y = i % w, i // w
        img.setPixelColor(x, y, c)
        img.setPixelColor(x + w, y, c)
    _NEBULAE[key] = img, img.mirrored(False, True)  # the second layer is the same nebula upside down
    return _NEBULAE[key]


def paint_galaxy(p, rect, colors, seed, t, curve=1.5):
    """The biome's nebula drifting slowly, in two layers going opposite ways at different speeds, so its wisps
    pass over each other and the shapes keep changing, softly, without anything round moving around."""
    tex, flipped = nebula(colors, seed, curve=curve)
    w, h = tex.width() / 2, tex.height()
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    view = w * 0.6  # how much of the nebula shows across the row
    p.drawImage(rect, tex, QRectF((t * 0.9 + seed) % w, 0, view, h))
    p.setOpacity(p.opacity() * 0.55)
    p.drawImage(rect, flipped, QRectF((w - (t * 0.5 + seed * 2) % w) % w, 0, view, h))
    p.restore()
    p.fillRect(rect, QColor(0, 0, 0, 40))  # so the white text stays readable


def smoothstep(x):
    return x * x * (3 - 2 * x)


def advance_row(row, dt, now):
    """One frame of a row's motion. Hovered: its star spins fast (HOVER_SPIN) and its colours flow to match; chosen:
    CHOSEN_SPIN. Speed changes run on an S-curve. Let go of both: the star keeps its speed and brakes along a smooth
    curve over about half a turn, the colours slowing with it, and it comes to rest upright (a multiple of 90°)."""
    dot = row.dot
    target = HOVER_SPIN if row.hovered else CHOSEN_SPIN if row.selected else 0.0
    if target:
        row.settle = None
        if row.ramp is None or row.ramp[1] != target:
            row.ramp = (row.speed, target, now)
        start, end, t0 = row.ramp
        if end == HOVER_SPIN and end > start:  # hover: full speed at once, no wind-up
            row.speed = end
        else:
            row.speed = start + (end - start) * smoothstep(min(1.0, (now - t0) / BOOST_TIME))
        dot.spin += row.speed * dt
    else:
        row.ramp = None
        if row.settle is None and (row.speed > 0 or dot.spin % 90):
            end = round((dot.spin + SETTLE_TURN) / 90) * 90  # about half a turn on, upright
            distance = end - dot.spin
            length = min(SETTLE_MAX, 3 * distance / row.speed) if row.speed > 0 else SETTLE_MAX
            row.settle = (dot.spin, distance, row.speed, now, length)
        if row.settle:
            start, distance, v0, t0, length = row.settle
            u = min(1.0, (now - t0) / length)
            # Hermite curve: leaves at the speed it had, arrives with none, never turns back
            dot.spin = start + v0 * length * (u ** 3 - 2 * u * u + u) + distance * (3 * u * u - 2 * u ** 3)
            row.speed = (v0 * length * (3 * u * u - 4 * u + 1) + distance * (6 * u - 6 * u * u)) / length
            if u >= 1:
                dot.spin, row.settle, row.speed = (start + distance) % 360, None, 0.0
    row.clock += dt * (1 + FLOW_PER_DEGREE * max(0.0, row.speed))


class BiomeRow(QWidget):
    """Left list row: name, keyword count and (not for Global) the on/off switch, over the biome's own art (or a
    flat tint of its colour when it has none)."""

    art = None  # set by the page: the biome's picture (its colours are used, not the picture), or None
    clock = 0.0  # set by the page's animation timer

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        radius = T.RADIUS_PANEL - 2
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if self.dot is None:  # Global: a plain fill when chosen (the list itself paints no selection)
            if self.selected:
                p.fillPath(path, QColor(*T.colors()["pressed"]))
            return
        p.setClipPath(path)
        p.setOpacity(0.95 if self.selected else 0.55)  # the chosen biome is near-solid: you see which is picked
        # a colour you picked makes its own clouds; the biome's own colour uses its art's colours
        art = self.art if tuple(self.dot.color) == tuple(T.default_biome_color(self.dot.name)) else None
        own = tuple(self.dot.color) == tuple(T.default_biome_color(self.dot.name))
        palette = biome_palette(art, self.dot.color)
        if own and self.dot.name in T.BIOME_PALETTES:
            fixed = T.BIOME_PALETTES[self.dot.name]
            glow = QColor(*fixed[-1]).lighter(140)  # its bright wisp
            palette = fixed + [(glow.red(), glow.green(), glow.blue())]
        curve = 0.85 if own and self.dot.name in T.BIOME_MORE_COLOUR else 1.5  # its other colours show more often
        if own and self.dot.name in T.BIOME_PALETTES:
            curve = 1.1  # its icon's black shows between the blue and pink
        if self.selected:  # filled in behind its clouds, so the chosen one stands out from the see-through rest
            p.fillPath(path, QColor(*palette[0]).darker(150))
        paint_galaxy(p, rect, palette, sum(map(ord, self.dot.name)) % 97, self.clock, curve)
        p.setOpacity(1.0)
        p.setClipping(False)

    selected = False
    hovered = False
    speed = 0.0  # degrees a second the star is turning now
    ramp = None  # a speed change in progress: (from, to, started)
    settle = None  # the star braking to rest: (from, distance, starting speed, started, seconds)

    def enterEvent(self, event):
        self.hovered = True
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        super().leaveEvent(event)

    def __init__(self, name, count, enabled, switch):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(T.SPACE["m"], 0, T.SPACE["m"], 0)
        row.setSpacing(T.SPACE["m"])
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.switch = switch
        if switch is not None:
            switch.setChecked(enabled)
            row.addWidget(switch)
        self.dot = None
        if switch is not None:  # Global has no biome colour
            self.dot = BiomeDot(name)
            row.addWidget(self.dot)
            row.addSpacing(-T.SPACE["xs"])  # the dot's glow is its own margin
        self.name = Label(name, "body")
        row.addWidget(self.name, 1)
        self.count = Label(str(count), "caption", "secondary")
        row.addWidget(self.count)


class KeywordsPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.current = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, 0)
        outer.setSpacing(T.SPACE["l"])
        head = QHBoxLayout()
        head.addWidget(Label("Keywords", "title"), 1)
        self.tester_btn = Button("Test a message", "secondary")
        if hasattr(self.c, "open_keyword_tester"):
            self.tester_btn.clicked.connect(self.c.open_keyword_tester)
        else:
            self.tester_btn.hide()
        self.quick_join_btn = Button("Quick join", "secondary")
        if hasattr(self.c, "open_quick_join"):
            self.quick_join_btn.clicked.connect(self.c.open_quick_join)
        else:
            self.quick_join_btn.hide()
        export_btn = Button("Export", "subtle")
        export_btn.clicked.connect(self.c.export_keywords)
        import_btn = Button("Import", "subtle")
        import_btn.clicked.connect(lambda: (self.c.import_keywords(), self.reload()))
        from ui.components import equal_width
        equal_width(self.quick_join_btn, self.tester_btn)
        for b in (self.quick_join_btn, self.tester_btn, export_btn, import_btn):
            head.addWidget(b)
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(T.SPACE["xl"])
        left = QVBoxLayout()
        left.setSpacing(T.SPACE["s"])
        left.setContentsMargins(0, 0, 0, T.SPACE["m"])
        self.list = QListWidget()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.currentRowChanged.connect(self._select_row)
        list_card = Card((T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"]))
        list_card.setFixedWidth(T.px(260))
        list_card.body.addWidget(self.list)
        left.addWidget(list_card, 1)
        add_cat = Button("+ Add category", "subtle")
        add_cat.clicked.connect(self._add_category)
        left.addWidget(add_cat, 0, Qt.AlignmentFlag.AlignLeft)
        body.addLayout(left)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        detail = QWidget()
        detail.setStyleSheet("background: transparent;")
        self.d = QVBoxLayout(detail)
        self.d.setContentsMargins(0, 0, T.SPACE["l"], T.PAGE_MARGIN)
        self.d.setSpacing(0)
        title_row = QHBoxLayout()
        title_row.setSpacing(T.SPACE["xs"])
        self.title_star = TitleStar()
        title_row.addWidget(self.title_star)
        self.title = Label("", "subtitle")
        title_row.addWidget(self.title, 1)
        self.delete_btn = Button("Delete category", "destructive")
        self.delete_btn.clicked.connect(self._delete_category)
        title_row.addWidget(self.delete_btn)
        self.d.addLayout(title_row)
        self.subtitle = Label("", "caption", "secondary")
        self.subtitle.setWordWrap(True)
        self.d.addWidget(self.subtitle)
        self.d.addSpacing(T.SPACE["l"])
        self.settings_card = Card((T.SPACE["l"], 0, T.SPACE["l"], 0))
        self.d.addWidget(self.settings_card)
        self.pause = TextField("seconds")
        self.pause.setFixedWidth(T.px(90))
        self.pause.setValidator(QIntValidator(0, 86400))
        self.pause.editingFinished.connect(lambda: self.current and self.c.kw_set_pause(self.current, self.pause.text()))
        self.pause_row = SettingRow("Pause after joining", "Seconds the sniper rests after joining this biome "
                                    "(when “Pause after a snipe” is on).", self._suffix(self.pause, "s"))
        self.pause_row.hide()  # after a snipe the sniper stays paused until Resume: no per-biome pause time
        self.notify_sw = self.c.new_switch()
        self.sound_sw = self.c.new_switch()
        self.notify_sw.toggled.connect(lambda on: self.current and self.c.kw_set_alert(self.current, "notify", on))
        self.sound_sw.toggled.connect(lambda on: self.current and self.c.kw_set_alert(self.current, "sound", on))
        alerts = QWidget()
        alerts_row = QHBoxLayout(alerts)
        alerts_row.setContentsMargins(0, 0, 0, 0)
        alerts_row.setSpacing(T.SPACE["s"])
        for label, sw in (("Notification", self.notify_sw), ("Sound", self.sound_sw)):
            alerts_row.addWidget(Label(label, "body", "secondary"))
            alerts_row.addWidget(sw)
            alerts_row.addSpacing(T.SPACE["m"])
        self.alerts_row = SettingRow("Alerts", "For this biome only. Do Not Disturb and quiet hours still apply.", alerts)
        self.alerts_row.divider = False
        self.settings_card.body.addWidget(self.alerts_row)

        self.d.addSpacing(T.SPACE["m"])
        self.kw_card = Card((T.SPACE["l"], T.SPACE["l"], T.SPACE["l"], T.SPACE["l"]))
        self.d.addWidget(self.kw_card)
        self.kw_title = Label("Keywords", "emphasis", weight=T.WEIGHT_STRONG)
        self.kw_card.body.addWidget(self.kw_title)
        self.kw_hint = Label("A keyword matches the start of a word: “sing” matches singularity, not using.",
                             "caption", "secondary")
        self.kw_hint.setWordWrap(True)
        self.kw_card.body.addWidget(self.kw_hint)
        self.kw_card.body.addSpacing(T.SPACE["m"])
        self.keywords = ChipBox("Add a keyword")
        self.keywords.added.connect(lambda t: self._change("end_words" if self.current == GLOBAL else "keywords", t, True))
        self.keywords.removed.connect(lambda t: self._change("end_words" if self.current == GLOBAL else "keywords", t, False))
        self.kw_card.body.addWidget(self.keywords)

        self.d.addSpacing(T.SPACE["m"])
        self.bl_card = Card((T.SPACE["l"], T.SPACE["l"], T.SPACE["l"], T.SPACE["l"]))
        self.d.addWidget(self.bl_card)
        self.bl_title = Label("Blacklist", "emphasis", weight=T.WEIGHT_STRONG)
        self.bl_card.body.addWidget(self.bl_title)
        self.bl_hint = Label("A message with one of these words is not sniped for this biome.", "caption", "secondary")
        self.bl_hint.setWordWrap(True)
        self.bl_card.body.addWidget(self.bl_hint)
        self.bl_card.body.addSpacing(T.SPACE["m"])
        self.blacklist = ChipBox("Add a blocked word")
        self.blacklist.added.connect(lambda t: self._change("blacklist", t, True))
        self.blacklist.removed.connect(lambda t: self._change("blacklist", t, False))
        self.bl_card.body.addWidget(self.blacklist)

        self.d.addSpacing(T.SPACE["xl"])
        self.regex_title = QWidget()  # title + eye; the eye shows or hides the whole pattern section
        title_line = QHBoxLayout(self.regex_title)
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(T.SPACE["s"])
        self.regex_label = Label("RegEx pattern (optional)", "emphasis", weight=T.WEIGHT_STRONG)
        title_line.addWidget(self.regex_label)
        self.regex_state = Label("", "caption", "secondary")
        title_line.addWidget(self.regex_state)
        title_line.addStretch(1)
        self.d.addWidget(self.regex_title)
        regex_row = QHBoxLayout()
        self.regex = TextField("No pattern")
        self.regex_save = Button("Save pattern", "secondary")
        self.regex_save.clicked.connect(self._save_regex)
        regex_row.addWidget(self.regex, 1)
        regex_row.addWidget(self.regex_save)
        self.regex_box = QWidget()
        self.regex_box.setLayout(regex_row)
        regex_row.setContentsMargins(0, T.SPACE["s"], 0, 0)
        self.d.addWidget(self.regex_box)
        from ui.components import RevealButton
        self.regex_eye = RevealButton(self.regex_box, "Show or hide the RegEx section", kind="subtle")  # hidden to start
        title_line.addWidget(self.regex_eye)
        # off: only the eye is left (no title either); on: the title and the pattern
        self.regex_eye.clicked.connect(self._regex_eye_changed)
        self._regex_eye_changed()
        self.d.addStretch()
        area.setWidget(detail)
        body.addWidget(area, 1)
        outer.addLayout(body, 1)
        self.setProperty("_ds", True)
        self.restyle()
        self.reload()
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(16)  # 60 frames a second, only while Keywords is on screen and the app in use
        self._motion_timer.timeout.connect(self._move_art)
        self._motion_timer.start()
        self._clock_start = time.monotonic()

    def _move_art(self):
        """Moves every biome row's colours one frame on (60 a second), only while Keywords is on screen and the app is
        the one in use. The motion runs on its own clock, so a pause doesn't make anything jump when it resumes.
        Reduced animations: they stay still."""
        window = self.window()
        if not self.isVisible() or window.isMinimized() or not window.isActiveWindow():
            self._last_tick = None  # paused to save power (another app in front, minimized): resumes where it was
            return
        still = getattr(self.c, "kw_row_motion", lambda: "flow")() == "still"
        if still and getattr(self, "_still_drawn", False):
            return
        self._still_drawn = still
        now = time.monotonic()
        last = getattr(self, "_last_tick", None) or now
        step = 0.0 if still else min(0.2, now - last)
        self._last_tick = now
        self._anim_time = getattr(self, "_anim_time", 0.0) + step
        for i in range(self.list.count()):
            row = self.list.itemWidget(self.list.item(i))
            if row is not None and row.dot is not None:
                if still:
                    row.clock, row.speed, row.ramp, row.settle, row.dot.spin = 0.0, 0.0, None, None, 0.0
                else:
                    advance_row(row, step, self._anim_time)
                row.update()
                row.dot.update()

    @staticmethod
    def _suffix(widget, text):
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T.SPACE["s"])
        row.addWidget(widget)
        row.addWidget(Label(text, "body", "secondary"))
        return box

    # ---------- data ----------
    def reload(self, keep=True):
        cats = self.c.kw_categories()
        selected = self.current if keep else None
        self.list.blockSignals(True)
        self.list.clear()
        self._names = []
        for cat in cats:
            switch = None
            if cat["name"] != GLOBAL:
                switch = self.c.new_switch()
                switch.setChecked(cat["enabled"])
                switch.toggled.connect(lambda on, n=cat["name"]: self.c.kw_set_enabled(n, on))
            row = BiomeRow(cat["name"], cat["count"], cat["enabled"], switch)
            if switch is not None and hasattr(self.c, "kw_biome_image"):
                row.art = self.c.kw_biome_image(cat["name"])
            if row.dot is not None:
                row.dot.clicked.connect(lambda d=row.dot: self._pick_color(d))
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, T.px(40)))  # every row the same height, content centred in it
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
            self._names.append(cat["name"])
        self.list.blockSignals(False)
        index = self._names.index(selected) if selected in self._names else (1 if len(self._names) > 1 else 0)
        self.list.setCurrentRow(index)
        self._select_row(index)

    def _select_row(self, row):
        if not (0 <= row < len(self._names)):
            return
        name = self._names[row]
        self.current = name
        for i in range(self.list.count()):
            w = self.list.itemWidget(self.list.item(i))
            if w is not None and w.selected != (i == row):
                w.selected = i == row
                w.update()
        data = self.c.kw_data()
        is_global = name == GLOBAL
        custom = name in data.get("custom_categories", [])
        self.title.setText("Global blacklist" if is_global else name)
        self.title_star.set_biome(None if is_global else name)
        self.subtitle.setText("Blocks a message for every biome." if is_global
                              else ("Your own category." if custom else "Built-in biome."))
        self.delete_btn.setVisible(custom)
        self.settings_card.setVisible(not is_global)
        # Global: the keywords card holds the end words instead ("gone", "ended"... mean the biome is over)
        self.kw_title.setText("End words" if is_global else "Keywords")
        self.kw_hint.setText("A message saying one of these (as a whole word) is not joined: the biome is over. "
                             "\u201cEnds in 5 min\u201d and \u201ctill the end\u201d still count as live." if is_global else
                             "A keyword matches the start of a word: \u201csing\u201d matches singularity, not using.")
        self.bl_title.setText("Blocked words" if is_global else "Blacklist")
        if not is_global:
            self.pause.setText(str(self.c.kw_pause(name)))
            alerts = self.c.kw_alerts(name)
            for sw, key in ((self.notify_sw, "notify"), (self.sound_sw, "sound")):
                sw.blockSignals(True)
                sw.setChecked(alerts.get(key, True))
                sw.blockSignals(False)
            self.keywords.set_items(data["keywords"].get(name, []))
        else:
            self.keywords.set_items(self.c.kw_end_words())
        self.blacklist.set_items(data["blacklist"].get(name, []))
        advanced = not is_global  # RegEx patterns are always available (the Advanced mode switch was removed)
        self.regex_title.setVisible(advanced)
        self.regex_box.setVisible(advanced and self.regex_eye.shown)
        if advanced:
            pattern = (data.get("regex", {}).get(name) or {}).get("pattern", "")
            self.regex.setText(pattern)
            self.regex_state.setText("· on" if pattern else "")

    def _regex_eye_changed(self):
        for w in (self.regex_label, self.regex_state):
            w.setVisible(self.regex_eye.shown)

    def _change(self, kind, word, add):
        if self.current:
            self._changing = True  # this page refreshes itself; skip the reload the save would trigger
            try:
                self.c.kw_change(self.current, kind, word, add)
            finally:
                self._changing = False
            self._refresh_counts()
            self._select_row(self._names.index(self.current))

    def _refresh_counts(self):
        counts = {c["name"]: c["count"] for c in self.c.kw_categories()}
        for i, name in enumerate(self._names):
            row = self.list.itemWidget(self.list.item(i))
            if row is not None and name in counts:
                row.count.setText(str(counts[name]))

    def _save_regex(self):
        pattern = self.regex.text().strip()
        if pattern:
            try:
                re.compile(pattern)
            except re.error as e:
                QMessageBox.warning(self, "RegEx pattern", f"That pattern isn't valid: {e}")
                return
        self.c.kw_set_regex(self.current, pattern)
        self.regex_state.setText("· on" if pattern else "")

    def _pick_color(self, dot):
        dot._hover = False  # no ring around the light while you pick (the popup takes the mouse, so no leave event)
        dot.update()
        popup = ColorPopup(dot.name, dot.color, T.default_biome_color(dot.name))
        popup.changed.connect(dot.set_color)
        popup.changed.connect(lambda rgb, d=dot: d.parent().update())  # its row's tint (rows without art)
        popup.changed.connect(lambda rgb, d=dot: self.title_star.name == d.name and self.title_star.set_biome(d.name, rgb))
        popup.finished.connect(lambda rgb, d=dot: self._color_picked(d, rgb))
        popup.adjustSize()
        at = dot.mapToGlobal(QPoint(0, dot.height() + T.SPACE["xs"]))
        screen = (dot.screen() or QApplication.primaryScreen()).availableGeometry()
        at.setX(max(screen.left(), min(at.x() - T.SPACE["m"], screen.right() - popup.width())))
        if at.y() + popup.height() > screen.bottom():  # no room below: open above the dot
            at.setY(dot.mapToGlobal(QPoint(0, 0)).y() - popup.height() - T.SPACE["xs"])
        popup.move(at)
        popup.show()
        self._color_popup = popup

    def _color_picked(self, dot, rgb):
        self._color_popup = None
        if hasattr(self.c, "kw_set_color"):
            self.c.kw_set_color(dot.name, rgb)
        dot.set_color(T.biome_color(dot.name))
        if self.title_star.name == dot.name:
            self.title_star.set_biome(dot.name)

    def _add_category(self):
        name, ok = QInputDialog.getText(self, "Add category", "Category name:")
        name = (name or "").strip()
        if ok and name:
            if name in self._names:
                QMessageBox.information(self, "Add category", f"“{name}” already exists.")
                return
            self.c.add_custom_category(name)
            self.current = name
            self.reload()

    def _delete_category(self):
        name = self.current
        if QMessageBox.question(self, "Delete category", f"Delete “{name}” with its keywords and blacklist? "
                                "This can't be undone.") == QMessageBox.StandardButton.Yes:
            self.c.remove_custom_category(name)
            self.current = None
            self.reload(keep=False)

    def restyle(self):
        c = T.colors()
        T.style(self.list, f"QListWidget {{ background: transparent; border: none; outline: none; }}"
                           f"QListWidget::item {{ padding: 0; margin: 1px 0; border: none; border-radius: {T.RADIUS_PANEL - 2}px; }}"
                           f"QListWidget::item:hover {{ background: {T.rgb(c['hover'])}; }}"
                           f"QListWidget::item:selected {{ background: transparent; }}")  # rows paint it, edge to edge
