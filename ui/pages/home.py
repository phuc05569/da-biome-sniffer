"""Home: what you act on, in three blocks.

  setup card      "Finish setting up": the one-time steps still to do, with a button for each (gone when all done)
  hero card       state dot + "Sniping / Paused 4:12 / Stopped", details, Start/Stop; the health of Discord, the
                  snipe bot, Roblox and the account; Do Not Disturb
  stat tiles      snipes today · joined % · average join · fastest join
  recent snipes   the last join's biome check (true / bait), last 5 (time · biome · poster · result), Open history
  quick actions   Quick join · Test a message · Open Roblox

The page asks its controller (the main window) for data, so it never imports main.py. It refreshes once a
second only while it is visible, plus right away when asked (refresh()).
"""
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF, QPainterPath
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QSizePolicy,
                             QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Banner, Button, Card, Divider, EmptyState, Label, StatTile, StatusDot, equal_width, paint_status_dot


class StepMark(QLabel):
    """A step's circle: its number while to do, a tick in the accent colour once done."""

    def __init__(self, number, done):
        super().__init__()
        size = T.px(22)
        self.setFixedSize(size, size)
        c = T.colors()
        pix = QPixmap(size * 2, size * 2)
        pix.setDevicePixelRatio(2)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if done:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*c["accent"]))
            p.drawEllipse(0, 0, size, size)
            pen = QPen(QColor(*c["on_accent"]), max(1.6, size / 11))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline(QPolygonF([QPointF(size * 0.29, size * 0.52), QPointF(size * 0.44, size * 0.67),
                                      QPointF(size * 0.72, size * 0.36)]))
        else:
            p.setPen(QPen(QColor(*c["text_secondary"]), 1.4))  # readable over a picture background too
            p.setBrush(QColor(*c["layer"]))
            p.drawEllipse(QRectF(0.6, 0.6, size - 1.2, size - 1.2))
            font = p.font()
            font.setPixelSize(T.px(11))
            font.setBold(True)
            glyph = QPainterPath()  # centre the digit's own outline: the font's line box sits it high
            glyph.addText(0, 0, font, str(number))
            box = glyph.boundingRect()
            optical = -box.width() * 0.04 if str(number) == "1" else 0.0  # a 1's flag pulls its box left: a small nudge
            glyph.translate(size / 2 - box.center().x() + optical, size / 2 - box.center().y())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*c["text"]))
            p.drawPath(glyph)
        p.end()
        self.setPixmap(pix)


class SetupCard(Card):
    """Home's "Finish setting up": the one-time steps, in order, with progress. The next step's button is the primary
    one. Hidden once every step is done (Settings -> Diagnostics keeps the full checklist)."""

    def __init__(self):
        super().__init__((T.SPACE["xl"], T.SPACE["l"], T.SPACE["xl"], T.SPACE["l"]), T.SPACE["s"])
        head = QHBoxLayout()
        head.addWidget(Label("Finish setting up", "emphasis", weight=T.WEIGHT_STRONG), 1)
        self.count = Label("", "caption", "secondary")
        head.addWidget(self.count)
        self.body.addLayout(head)
        hint = Label("A few one-time steps and the app is ready to snipe.", "caption", "secondary")
        self.body.addWidget(hint)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(T.px(4))
        self.body.addSpacing(T.SPACE["xs"])
        self.body.addWidget(self.bar)
        self.body.addSpacing(T.SPACE["xs"])
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.body.addLayout(self.rows)
        self._key = None

    def set_steps(self, steps):
        key = tuple((s["name"], bool(s["ok"]), s.get("detail")) for s in steps) + (T.colors()["accent"],)
        if key == self._key:
            return
        self._key = key
        done = sum(1 for s in steps if s["ok"])
        self.setVisible(done < len(steps))
        self.count.setText(f"{done} of {len(steps)} done")
        c = T.colors()
        self.bar.setRange(0, max(1, len(steps)))
        self.bar.setValue(done)
        T.style(self.bar, f"QProgressBar {{ background: {T.rgb(c['border'])}; border: none; border-radius: {T.px(2)}px; }}"
                          f"QProgressBar::chunk {{ background: {T.rgb(c['accent'])}; border-radius: {T.px(2)}px; }}")
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        first_todo = next((s for s in steps if not s["ok"]), None)
        for number, step in enumerate(steps, 1):
            row = QWidget()
            r = QHBoxLayout(row)
            r.setContentsMargins(0, T.SPACE["s"], 0, T.SPACE["s"])
            r.setSpacing(T.SPACE["m"])
            r.addWidget(StepMark(number, step["ok"]), 0, Qt.AlignmentFlag.AlignVCenter)
            text = QVBoxLayout()
            text.setSpacing(0)
            title = Label(step.get("step") or step["name"], "body", "secondary" if step["ok"] else "primary",
                          weight=None if step["ok"] else T.WEIGHT_STRONG)
            text.addWidget(title)
            if not step["ok"] and step.get("detail"):
                text.addWidget(Label(step["detail"], "caption", "secondary"))
            r.addLayout(text, 1)
            if step["ok"]:
                r.addWidget(Label("Done", "caption", "secondary"))
            elif step.get("fix"):
                button = Button(step["fix_text"], "primary" if step is first_todo else "secondary")
                button.clicked.connect(step["fix"])
                r.addWidget(button)
            self.rows.addWidget(row)


class BiomeLight(QWidget):
    """A small glowing light in the biome's colour (recent snipes)."""

    def __init__(self):
        super().__init__()
        self.color = None
        self.setFixedSize(T.px(14), T.px(14))

    def set_color(self, rgb):
        self.color = tuple(rgb)
        self.update()

    def paintEvent(self, event):
        if self.color:
            p = QPainter(self)
            paint_status_dot(p, QRectF(self.rect()).center(), self.color, core=T.px(2.6))


class SnipeRow(QWidget):
    clicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, T.SPACE["s"], 0, T.SPACE["s"])
        grid.setHorizontalSpacing(T.SPACE["l"])
        self.time = Label("", "body", "secondary")
        self.biome = Label("", "body", weight=T.WEIGHT_STRONG)
        self.light = BiomeLight()
        biome_cell = QWidget()  # the light, close to the name (like "● Joined")
        cell = QHBoxLayout(biome_cell)
        cell.setContentsMargins(0, 0, 0, 0)
        cell.setSpacing(T.SPACE["s"])
        cell.addWidget(self.light)
        cell.addWidget(self.biome, 1)
        self.poster = Label("", "body", "secondary")
        self.result = StatusDot("", "idle")
        # Every row is its own grid, so columns must not depend on the text: the biome light and the result dot
        # each get their own fixed column, so all the green lights line up and all the red ones do too.
        center = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        cells = ((self.time, 0, 0, left), (self.light, 0, T.px(14), center), (biome_cell, 1, 0, None),
                 (self.poster, 1, 0, left), (self.result.dot, 0, T.px(14), center),
                 (self.result.label, 0, T.px(150), left))
        for col, (w, stretch, minimum, align) in enumerate(cells):
            grid.addWidget(w, 0, col, *([align] if align else []))
            grid.setColumnStretch(col, stretch)
            if minimum:
                grid.setColumnMinimumWidth(col, minimum)
        for w in (biome_cell, self.biome, self.poster):
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set(self, snipe):
        self.time.setText(snipe["time"])
        self.biome.setText(snipe["biome"])
        self.light.set_color(T.biome_color(snipe["biome"]))
        self.poster.setText(snipe["poster"])
        joined = snipe.get("joined")
        if joined is True:
            self.result.set(f"Joined{' in ' + format(snipe['join_seconds'], '.1f') + ' s' if snipe.get('join_seconds') else ''}", "success")
        elif joined is False:
            self.result.set("Not joined", "error")
        else:
            self.result.set("—", "idle")

    def mouseReleaseEvent(self, event):
        self.clicked.emit()


class HomePage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        col = QVBoxLayout(body)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(0)
        area.setWidget(body)
        outer.addWidget(area)

        self.banners = QVBoxLayout()
        self.banners.setSpacing(T.SPACE["s"])
        col.addLayout(self.banners)

        self.setup = SetupCard()  # the first thing a new user sees; gone once set up
        col.addWidget(self.setup)
        self.setup_gap = QWidget()
        self.setup_gap.setFixedHeight(T.SPACE["m"])
        col.addWidget(self.setup_gap)

        # hero: state + Start/Stop, then the health of each part and Do Not Disturb
        hero = Card((T.SPACE["xl"], T.SPACE["l"], T.SPACE["xl"], T.SPACE["l"]))
        top = QHBoxLayout()
        top.setSpacing(T.SPACE["l"])
        from ui.components import LiveDot
        self.state_dot = LiveDot("idle", core=T.px(5))  # pulses while sniping or starting
        top.addWidget(self.state_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.state = Label("Stopped", "title", weight=T.WEIGHT_BOLD)
        self.detail = Label("", "body", "secondary")
        text.addWidget(self.state)
        text.addWidget(self.detail)
        top.addLayout(text, 1)
        self.toggle = Button("Start sniping", "primary", large=True)
        self.toggle.setMinimumWidth(T.px(160))
        self.toggle.clicked.connect(lambda: (self.c.toggle_sniping(), QTimer.singleShot(150, self.refresh)))
        top.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        hero.body.addLayout(top)
        hero.body.addSpacing(T.SPACE["l"])
        hero.body.addWidget(Divider())
        hero.body.addSpacing(T.SPACE["m"])
        health = QHBoxLayout()
        health.setSpacing(T.SPACE["xl"])
        self.health = {name: StatusDot(name, "idle") for name in ("Discord", "Bot", "Roblox", "Account")}
        for dot in self.health.values():
            health.addWidget(dot)
        health.addStretch()
        self.dnd = self.c.new_switch()  # the app's own switch control
        self.dnd.setChecked(bool(self.c.config.get("dnd")))
        self.dnd.toggled.connect(self.c.set_dnd)
        dnd_label = Label("Do Not Disturb", "body")
        dnd_label.setToolTip("Hides notifications and mutes the sound; sniping continues.")
        health.addWidget(dnd_label)
        health.addWidget(self.dnd)
        hero.body.addLayout(health)
        col.addWidget(hero)

        # today in numbers
        col.addSpacing(T.SPACE["m"])
        tiles = QHBoxLayout()
        tiles.setSpacing(T.SPACE["m"])
        self.tiles = {key: StatTile(caption) for key, caption in (("today", "Snipes today"), ("joined", "Joined"),
                                                                    ("avg", "Average join"), ("best", "Fastest join"))}
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)
        col.addLayout(tiles)

        # recent snipes
        col.addSpacing(T.SPACE["m"])
        recent = Card((T.SPACE["xl"], T.SPACE["l"], T.SPACE["xl"], T.SPACE["m"]))
        heading = QHBoxLayout()
        heading.addWidget(Label("Recent snipes", "emphasis", weight=T.WEIGHT_STRONG), 1)
        all_btn = Button("Open history", "subtle")
        all_btn.clicked.connect(self.c.show_history)
        heading.addWidget(all_btn)
        recent.body.addLayout(heading)
        recent.body.addSpacing(T.SPACE["xs"])
        self.rows = []
        for _ in range(5):
            row = SnipeRow()
            row.clicked.connect(self.c.show_history)
            self.rows.append(row)
            recent.body.addWidget(row)
        self.empty = EmptyState("No snipes yet. They show up here the moment the sniper catches one.")
        recent.body.addWidget(self.empty)
        self.today = Label("", "caption", "secondary")  # kept for the summary line (also read by tests)
        self.today.hide()
        recent.body.addWidget(self.today)
        col.addWidget(recent)

        col.addSpacing(T.SPACE["l"])
        actions = QHBoxLayout()
        actions.setSpacing(T.SPACE["s"])
        self.open_roblox = Button("Open Roblox", "secondary")
        self.open_roblox.clicked.connect(self.c.open_roblox)
        self.test_msg = Button("Test a message", "secondary")
        self.test_msg.clicked.connect(self.c.open_keyword_tester)
        self.quick_join = Button("Quick join", "secondary")  # one main action per screen: Start sniping
        self.quick_join.clicked.connect(self.c.open_quick_join)
        actions.addWidget(self.quick_join)
        actions.addWidget(self.test_msg)
        actions.addWidget(self.open_roblox)
        equal_width(self.quick_join, self.test_msg, self.open_roblox)
        actions.addStretch()
        col.addLayout(actions)
        col.addStretch()

        self.timer = QTimer(self)  # runs only while Home is visible (showEvent / hideEvent)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def refresh(self):
        s = self.c.home_status()
        self._paint_state_dot(s["state"])
        stats = s.get("stats") or {}
        n, joined = stats.get("today", 0), stats.get("joined", 0)
        self.tiles["today"].set(str(n), "since midnight")
        self.tiles["joined"].set(f"{round(100 * joined / n)}%" if n else "—", f"{joined} of {n}" if n else "no snipes yet")
        self.tiles["avg"].set(f"{stats['avg_join']:.1f} s" if stats.get("avg_join") else "—", "detected → in server")
        self.tiles["best"].set(f"{stats['best_join']:.1f} s" if stats.get("best_join") else "—", "today")
        self.state.setText(s["state"])
        self.detail.setText(s["detail"])
        self.toggle.setText(s["button"])
        for name, (text, level) in s["health"].items():
            self.health[name].set(text, level)
        if self.dnd.isChecked() != bool(self.c.config.get("dnd")):
            self.dnd.blockSignals(True)
            self.dnd.setChecked(bool(self.c.config.get("dnd")))
            self.dnd.blockSignals(False)
        recent = s["recent"]
        for row, snipe in zip(self.rows, recent + [None] * 5):
            row.setVisible(snipe is not None)
            if snipe:
                row.set(snipe)
        self.empty.setVisible(not recent)
        self.today.setText(s["today"])  # the stat tiles show these numbers; the line stays hidden
        self._sync_banners(s.get("problems", []))
        self.setup.set_steps(s.get("setup", []))
        self.setup_gap.setVisible(self.setup.isVisible())

    def _paint_state_dot(self, state):
        level = ("success" if state.startswith("Sniping") else "warning" if state.startswith(("Paused", "Starting"))
                 else "idle")
        if self.state_dot.state != level:
            self.state_dot.set_state(level)

    def _sync_banners(self, problems):
        current = getattr(self, "_banner_texts", None)
        texts = [p["text"] for p in problems]
        if texts == current:
            return
        self._banner_texts = texts
        while self.banners.count():
            item = self.banners.takeAt(0)
            if item.widget():
                item.widget().hide()  # gone at once, not drawn under the new banners until it's deleted
                item.widget().deleteLater()
        for p in problems:
            banner = Banner(p["text"], p.get("kind", "warning"), p.get("action", ""),
                            secondary_text=p.get("secondary", ""))
            if p.get("on_action"):
                banner.action.connect(p["on_action"])
            if p.get("on_secondary"):
                banner.secondary.connect(p["on_secondary"])
            self.banners.addWidget(banner)
        if problems:
            self.banners.addSpacing(T.SPACE["l"])

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(1000)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
