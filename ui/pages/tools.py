"""Test a message (dry run) and Quick join (joins a pasted server link without posting)."""
from PyQt6.QtCore import QTimer, QUrl, Qt
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QProgressBar,
                             QTextBrowser, QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Banner, Button, Card, Label, StatusDot, TextField


class MessageTesterDialog(QDialog):
    """Paste a Discord message: shows whether it would be sniped and why (same decision code as real sniping)."""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.c = controller
        self.setWindowTitle("Test a message")
        self.setMinimumWidth(T.px(560))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        col.addWidget(Label("Test a message", "subtitle"))
        hint = Label("Paste a message as it was posted in Discord. Nothing is joined or posted: this only shows "
                     "what the sniper would decide.", "caption", "secondary")
        hint.setWordWrap(True)
        col.addWidget(hint)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("e.g. glitch https://www.roblox.com/share?code=…&type=Server")
        self.text.setMinimumHeight(T.px(110))
        col.addWidget(self.text)
        row = QHBoxLayout()
        test = Button("Test", "primary")
        test.clicked.connect(self.run)
        row.addWidget(test)
        row.addStretch()
        close = Button("Close", "secondary")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        col.addLayout(row)
        self.result = StatusDot("", "idle")
        self.result.hide()  # appears with the first result (no stray dot before that)
        col.addWidget(self.result)
        self.details = Label("", "body", "secondary")
        self.details.setWordWrap(True)
        col.addWidget(self.details)
        c = T.colors()
        T.style(self.text, f"QPlainTextEdit {{ background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])};"
                           f" border: 1px solid {T.rgb(c['border'])}; border-radius: {T.RADIUS_CONTROL}px; padding: 6px;"
                           f" font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px; }}")

    def run(self):
        explanation = self.c.explain_message(self.text.toPlainText())
        self.result.set(explanation["headline"], explanation["kind"])
        self.result.show()
        self.details.setText("\n".join(explanation["details"]))


class QuickJoinDialog(QDialog):
    """Paste any text: as soon as it holds a Roblox server link, it joins like a snipe (no keyword needed, no post)."""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.c = controller
        self.joined = False
        self.setWindowTitle("Quick join")
        self.setMinimumWidth(T.px(520))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        col.addWidget(Label("Quick join", "subtitle"))
        hint = Label("Paste a message or a link. As soon as it contains a Roblox server link, Roblox joins it like a "
                     "snipe. No keyword needed, nothing is posted.", "caption", "secondary")
        hint.setWordWrap(True)
        col.addWidget(hint)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste here (Ctrl+V)")
        self.text.setMinimumHeight(T.px(90))
        self.text.textChanged.connect(self._check)
        col.addWidget(self.text)
        self.status = Label("", "caption", "secondary")
        col.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        close = Button("Close", "secondary")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        col.addLayout(row)
        self.text.setFocus()

    def _check(self):
        text = self.text.toPlainText()
        if self.joined or not text.strip():
            return
        if self.c.check_test_link(text):
            self.status.setText("No Roblox server link in that text yet.")
            return
        self.joined = True  # one paste, one join
        self.c.test_join(text, title="Quick join")
        self.accept()


# The same snippet as USER_GUIDE.md ("Getting your Discord token"). Run in the browser console on discord.com, it copies
# the logged-in account's token to the clipboard. It only reads the page; nothing is sent anywhere.
TOKEN_SNIPPET = "window.webpackChunkdiscord_app.push([\n    [Symbol()],\n    {},\n    req => {\n        if (!req.c) return;\n        for (let m of Object.values(req.c)) {\n            try {\n                if (!m.exports || m.exports === window) continue;\n                if (m.exports?.getToken) return copy(m.exports.getToken());\n                for (let ex in m.exports) {\n                    if (m.exports?.[ex]?.getToken && m.exports[ex][Symbol.toStringTag] !== 'IntlMessagesProxy') return copy(m.exports[ex].getToken());\n                }\n            } catch {}\n        }\n    },\n]);\n\nwindow.webpackChunkdiscord_app.pop();\nconsole.log('%cSuccess!', 'font-size: 50px');\nconsole.log(`%cYour token has been copied to your clipboard!`, 'font-size: 16px');\n"


class TokenGuideDialog(QDialog):
    """How to get your Discord token: three numbered steps, the snippet with a Copy button, and a safety note."""

    STEPS = (
        ("Open Discord in your browser",
         "Log in at discord.com/app (in the browser, not the Discord app), press F12 and open the Console tab."),
        ("Paste the snippet and press Enter",
         "Copy it with the button below. When the console says Success!, your token is on your clipboard."),
        ("Paste it into the app",
         "In Settings \u2192 Discord, paste it into Discord token. It saves by itself and is checked right away."),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Get your Discord token")
        self.setMinimumWidth(T.px(580))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"] - 2)  # compact: fits a 768 px-tall laptop screen with room to spare
        col.addWidget(Label("Get your Discord token", "subtitle", weight=T.WEIGHT_BOLD))
        intro = Label("The sniper reads the channels you watch with your own Discord login. This takes about a minute.",
                      "body", "secondary")
        intro.setWordWrap(True)
        col.addWidget(intro)
        for number, (title, text) in enumerate(self.STEPS, 1):
            col.addWidget(self._step(number, title, text))
        code_card = Card((T.SPACE["m"], T.SPACE["m"], T.SPACE["m"], T.SPACE["m"]), T.SPACE["s"])
        head = QHBoxLayout()
        head.addWidget(Label("Snippet", "caption", "secondary", weight=T.WEIGHT_STRONG), 1)
        self.copy_btn = Button("Copy snippet", "primary")
        self.copy_btn.clicked.connect(self.copy_snippet)
        head.addWidget(self.copy_btn)
        code_card.body.addLayout(head)
        self.code = QPlainTextEdit(TOKEN_SNIPPET)
        self.code.setReadOnly(True)
        self.code.setFixedHeight(T.px(96))
        mono = QFont("Cascadia Mono")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPixelSize(T.px(11))
        self.code.setFont(mono)
        c = T.colors()
        T.style(self.code, f"QPlainTextEdit {{ background: {T.rgb(c['base'])}; color: {T.rgb(c['text_secondary'])};"
                           f" border: 1px solid {T.rgb(c['border'])}; border-radius: {T.RADIUS_CONTROL}px; padding: 6px; }}")
        code_card.body.addWidget(self.code)
        col.addWidget(code_card)
        col.addWidget(Banner("Your token works like your password: never share it or paste it anywhere else. It stays on "
                             "this PC. Logging out of Discord or changing your password makes it stop working.", "warning"))
        buttons = QHBoxLayout()
        open_btn = Button("Open Discord in browser", "secondary")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://discord.com/app")))
        buttons.addWidget(open_btn)
        buttons.addStretch()
        done = Button("Done", "secondary")
        done.clicked.connect(self.accept)
        buttons.addWidget(done)
        col.addLayout(buttons)

    @staticmethod
    def _step(number, title, text):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.SPACE["m"])
        badge = QLabel(str(number))
        size = T.px(24)
        badge.setFixedSize(size, size)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c = T.colors()
        T.style(badge, f"QLabel {{ background: {T.rgb(c['accent'], 50)}; color: {T.rgb(c['text'])}; border-radius: {size // 2}px;"
                       f" font-family: '{T.font_family(12)}'; font-size: {T.px(12)}px; font-weight: 700; }}")
        lay.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(Label(title, "body", weight=T.WEIGHT_STRONG))
        detail = Label(text, "caption", "secondary")
        detail.setWordWrap(True)
        texts.addWidget(detail)
        lay.addLayout(texts, 1)
        return row

    def showEvent(self, event):
        super().showEvent(event)
        # wrapped lines (steps, the safety note) only know their height once the width is set: grow to fit them,
        # so the snippet box is never squeezed
        needed = self.layout().totalHeightForWidth(self.width())
        if needed > self.height():
            self.resize(self.width(), needed)

    def copy_snippet(self):
        QApplication.clipboard().setText(TOKEN_SNIPPET)
        self.copy_btn.setText("Copied")
        QTimer.singleShot(1800, lambda: self.copy_btn.setText("Copy snippet"))


def _app_header(title, caption):
    """Logo tile + title + one caption line: the top of the update and What's new panels."""
    import os
    import sys
    from PyQt6.QtGui import QPainter, QPainterPath, QPixmap
    from PyQt6.QtCore import QRectF
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(T.SPACE["m"])
    size = T.px(44)
    from ui.splash import smooth_logo
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(getattr(sys, "_MEIPASS", root), "app_logo.png")
    if not os.path.exists(path):
        path = os.path.join(root, "builder", "app_logo.png")
    from PyQt6.QtWidgets import QApplication
    screen = QApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0
    logo = QPixmap.fromImage(smooth_logo(path, round(size * dpr)))  # shrunk in steps: sharp, not pixelated
    if not logo.isNull():
        logo.setDevicePixelRatio(dpr)
        tile = QPixmap(round(size * dpr), round(size * dpr))
        tile.setDevicePixelRatio(dpr)
        tile.fill(Qt.GlobalColor.transparent)
        p = QPainter(tile)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, size, size), size * 0.25, size * 0.25)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, logo)
        p.end()
        icon = QLabel()
        icon.setPixmap(tile)
        icon.setFixedSize(size, size)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
    text = QVBoxLayout()
    text.setSpacing(T.px(2))
    text.addWidget(Label(title, "subtitle"))
    sub = Label(caption, "caption", "secondary")
    sub.setWordWrap(True)
    text.addWidget(sub)
    row.addLayout(text, 1)
    return box


def _seconds_text(seconds):
    if seconds < 1:
        return "almost done"
    if seconds < 60:
        return f"about {int(seconds) + 1} s left"
    return f"about {int(seconds // 60) + 1} min left"


class UpdateDialog(QDialog):
    """Shown when the app opens and a newer version is out: downloads it with progress, then the app restarts into it.
    'Start without updating' always works; the update is offered again next time."""

    def __init__(self, version, size, current=None):
        super().__init__()
        import time
        self._clock = time.monotonic
        self._started = None
        self._speed = 0.0
        self.cancelled = False
        self.setWindowTitle("Updating Da Biome Sniffer")  # same as the header: the panel adds no second title
        self.setFixedWidth(T.px(460))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(0)
        col.addWidget(_app_header("Updating Da Biome Sniffer",
                                  f"{current} \u2192 {version}" if current else f"Version {version}"))
        col.addSpacing(T.SPACE["xl"])
        from ui.components import ProgressLine, tabular
        self.size = size
        head = QHBoxLayout()
        self.phase = Label("Downloading update", "body", weight=T.WEIGHT_STRONG)
        self.pct = Label("0%", "body", "secondary", weight=T.WEIGHT_STRONG)
        self.pct.setFont(tabular(self.pct.font()))
        head.addWidget(self.phase)
        head.addStretch()
        head.addWidget(self.pct)
        col.addLayout(head)
        col.addSpacing(T.SPACE["s"])
        self.bar = ProgressLine(T.px(4))
        col.addWidget(self.bar)
        col.addSpacing(T.SPACE["s"])
        stats = QHBoxLayout()
        self.status = Label(f"0.0 of {size / 1e6:.1f} MB", "caption", "secondary")
        self.eta = Label("Connecting\u2026", "caption", "secondary")
        for lbl in (self.status, self.eta):
            lbl.setFont(tabular(lbl.font()))
        stats.addWidget(self.status)
        stats.addStretch()
        stats.addWidget(self.eta)
        col.addLayout(stats)
        col.addSpacing(T.SPACE["l"])
        hint = Label("The new version opens by itself when it's ready. Your settings, keywords and history stay "
                     "as they are.", "caption", "secondary")
        hint.setWordWrap(True)
        col.addWidget(hint)
        col.addSpacing(T.SPACE["l"])
        row = QHBoxLayout()
        row.addStretch()
        skip = Button("Start without updating", "secondary")
        skip.setToolTip("Opens this version now. The update is offered again next time.")
        skip.clicked.connect(self._skip)
        row.addWidget(skip)
        col.addLayout(row)

    def set_progress(self, done, total):
        now = self._clock()
        if self._started is None and done > 0:
            self._started = (now, done)
        fraction = done / total if total else 0.0
        self.bar.set_fraction(fraction)
        self.pct.setText(f"{int(fraction * 100)}%")
        self.status.setText(f"{done / 1e6:.1f} of {total / 1e6:.1f} MB")

        if self._started and now - self._started[0] >= 0.5:
            speed = (done - self._started[1]) / (now - self._started[0])
            self._speed = speed if not self._speed else self._speed * 0.8 + speed * 0.2  # smoothed: no jumpy numbers
            if self._speed > 0:
                self.eta.setText(f"{self._speed / 1e6:.1f} MB/s \u00b7 {_seconds_text((total - done) / self._speed)}")

    def showEvent(self, event):  # fades in while rising 10 px, 0.24 s ease-out
        super().showEvent(event)
        if getattr(self, "_appeared", False):
            return
        self._appeared = True
        from PyQt6.QtCore import QEasingCurve, QVariantAnimation
        end = self.pos()
        self._fade(0.0)
        anim = QVariantAnimation(self)
        anim.setDuration(240)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(v):
            self._fade(v)
            self.move(end.x(), end.y() + round((1 - v) * T.px(10)))
        anim.valueChanged.connect(step)
        anim.finished.connect(self._frost)  # fully in: drawn as normal again, on frosted glass like the opening card
        anim.start()
        self._anim = anim

    def _frost(self):
        self.setGraphicsEffect(None)
        if self.property("_panel_host") is None:  # no app window behind it (at opening): blur the desktop
            from ui.components import desktop_blur
            desktop_blur(self)
        self.update()

    def _fade(self, opacity):
        """Fades what the panel draws, not the window: changing a see-through window's opacity on Windows left the
        whole panel invisible (only its outline showed, 4.13.0-4.13.4)."""
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        effect = self.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
        effect.setOpacity(opacity)

    def fade_out_then(self, done):
        """Fade out with a slight drop (0.22 s), then call done (e.g. accept). The blur goes first: it can't fade."""
        from PyQt6.QtCore import QEasingCurve, QVariantAnimation
        if self.property("_desktop_blur"):
            from ui.components import blur_off
            blur_off(int(self.winId()))
            self.setProperty("_desktop_blur", False)
            self.update()
        start = self.pos()
        anim = QVariantAnimation(self)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(v):
            self._fade(1 - v)
            self.move(start.x(), start.y() + round(v * T.px(6)))
        anim.valueChanged.connect(step)
        anim.finished.connect(done)
        anim.start()
        self._anim = anim

    SETTLE_MS, HOLD_MS = 120, 750  # same as the opening card: at 100 % before "Update ready" shows; how long it rests before fading

    def done_downloading(self, version, then=None):
        """The finished state, in order: the bar glides to 100 %, then "Update ready" and what happens next, a rest,
        then `then` (the fade out)."""
        self.bar.set_fraction(1.0)
        self.status.setText(f"{self.size / 1e6:.1f} of {self.size / 1e6:.1f} MB")
        self.finished_download = True
        for b in self.findChildren(QWidget):
            if b.metaObject().className() == "Button" or type(b).__name__ == "Button":
                b.setEnabled(False)  # nothing to skip any more

        def ready():
            self.phase.setText("Update downloaded")
            self.eta.setText(f"Restarting into {version}\u2026")
            self._slide_in("Ready")
            if then:
                QTimer.singleShot(self.HOLD_MS, then)

        def landed():
            if self.bar.fraction < 0.995:
                QTimer.singleShot(16, landed)
                return
            self.bar.fraction = 1.0  # the last half percent, so the landing doesn't drag
            self.bar.update()
            self.pct.setText("100%")
            QTimer.singleShot(self.SETTLE_MS, ready)
        landed()

    def _slide_in(self, word, ms=280, slide=9):
        """`word` slides up into the percent's place as "100%" slides up and out (the same move as the opening card)."""
        from PyQt6.QtCore import QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, QPoint
        from PyQt6.QtWidgets import QGraphicsOpacityEffect, QLabel  # noqa: F811
        old = self.pct
        new = QLabel(word, old.parentWidget())
        size = T.TYPE["body"]  # the percent's size, in the accent colour (as on the opening card)
        T.style(new, f"QLabel {{ font-family: '{T.font_family(size)}'; font-size: {T.px(size)}px;"
                     f" font-weight: {T.WEIGHT_STRONG}; color: {T.rgb(T.colors()['accent'])}; background: transparent; }}")
        geo = old.geometry()
        width = max(geo.width(), new.sizeHint().width())
        geo.setLeft(geo.right() - width + 1)  # right edges line up
        new.setGeometry(geo.translated(0, slide))
        new.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        new.show()
        group = QParallelAnimationGroup(self)
        for label, start, end, fade in ((old, old.pos(), old.pos() - QPoint(0, slide), (1.0, 0.0)),
                                        (new, new.pos(), new.pos() - QPoint(0, slide), (0.0, 1.0))):
            effect = QGraphicsOpacityEffect(label)
            label.setGraphicsEffect(effect)
            for target, prop, a, b in ((label, b"pos", start, end), (effect, b"opacity", *fade)):
                anim = QPropertyAnimation(target, prop, group)
                anim.setDuration(ms)
                anim.setStartValue(a)
                anim.setEndValue(b)
                anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                group.addAnimation(anim)
        self._swap = group  # kept alive while it runs
        group.start()

    def _skip(self):
        self.fade_out_then(self.reject)

    def reject(self):  # Esc too: start this version
        if getattr(self, "finished_download", False):
            return  # downloaded: it's restarting into the new version, nothing to cancel
        self.cancelled = True
        super().reject()

    def closeEvent(self, event):
        if getattr(self, "finished_download", False):
            event.ignore()
            return
        self.cancelled = True
        super().closeEvent(event)


class WhatsNewDialog(QDialog):
    """Shown once, the first time a new version opens: what changed, in the release notes' own words."""

    def __init__(self, parent, version, notes_markdown):
        super().__init__(parent)
        self.setWindowTitle(f"What's new in {version}")
        self.setMinimumWidth(T.px(580))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        col.addWidget(Label(f"What's new in {version}", "subtitle"))
        hint = Label("You're on the newest version. Here's what changed.", "caption", "secondary")
        col.addWidget(hint)
        c = T.colors()
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        text.document().setDefaultStyleSheet(  # calm headings and lists inside the panel
            f"h2 {{ font-size: {T.px(15)}px; font-weight: 600; margin-top: {T.px(10)}px; margin-bottom: {T.px(4)}px; }}"
            f"ul {{ margin-left: 0px; -qt-list-indent: 1; }} li {{ margin-bottom: {T.px(4)}px; }}")
        text.document().setIndentWidth(T.px(14))
        import re
        text.setMarkdown(re.sub(r"^#{1,3} (.+)$", r"**\1**", notes_markdown, flags=re.M))  # section names, not big titles
        text.setMinimumHeight(T.px(300))
        text.setMaximumHeight(T.px(420))
        T.style(text, f"QTextBrowser {{ background: transparent; border: none; color: {T.rgb(c['text'])};"
                      f" font-size: {T.px(13)}px; }}")
        col.addWidget(text)
        row = QHBoxLayout()
        row.addStretch()
        ok = Button("Got it", "primary")
        ok.clicked.connect(self.accept)
        ok.setDefault(True)
        row.addWidget(ok)
        col.addLayout(row)
