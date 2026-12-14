"""The app's own notifications: small cards at the top-right of the monitor Roblox is on, above other windows.

- Click-through, never take focus, no taskbar button (tested above windowed and fullscreen Roblox).
- Stay on top without polling: re-asserted when a card shows/updates and, only while a card is visible, when Windows
  reports a focus change or a new window appearing (one SetWindowPos per event, never a loop).
- At most MAX_VISIBLE cards; more wait in a queue. A card with the same key is updated in place.
- Skipped while Windows is locked (the lock screen is a separate desktop no app can draw on).
- Thread-safe: notify() may be called from any thread; drawing happens on the UI thread.
"""
import ctypes
import logging
import platform
import time

from PyQt6.QtCore import (QEasingCurve, QObject, QPoint, QPropertyAnimation, QRectF, QTimer, Qt, pyqtSignal)
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from ui import theme as T

WIDTH, MARGIN, GAP, MAX_VISIBLE = 340, 16, 8, 3
FADE_IN_MS, FADE_OUT_MS, SLIDE_PX = 180, 200, 24
KIND_COLOR = {"snipe": "accent", "success": "success", "warning": "warning", "error": "error", "status": None}
DEFAULT_NOTIF_TRANSPARENCY = 50  # higher = more see-through; 50 % is the default the user chose
DEFAULT_NOTIF_BLUR = 0           # 0 = no frost; 1-100 deepens the Acrylic frost smoothly
BLUR_ALPHA_RANGE = (189, 110)   # 0 % -> 189 (today's glass), 100 % -> 110 (floor so text stays readable)
SOLID_ALPHA_RANGE = (248, 150)  # 0 % -> 248 (today's no-blur fill), 100 % -> 150 (more opaque without blur)


def notif_transparency(config):
    """Notification card transparency, 0-100 (0 = default look, 100 = most see-through while staying readable)."""
    try:
        return min(100, max(0, int((config or {}).get("notif_transparency", DEFAULT_NOTIF_TRANSPARENCY))))
    except (TypeError, ValueError):
        return DEFAULT_NOTIF_TRANSPARENCY


def notif_blur(config):
    """Notification card backdrop blur, 0-100 (0 = off, 1-50 = standard blur, 51-100 = heavier frost)."""
    try:
        return min(100, max(0, int((config or {}).get("notif_blur", DEFAULT_NOTIF_BLUR))))
    except (TypeError, ValueError):
        return DEFAULT_NOTIF_BLUR


def card_alpha(transparency, blurred=False, blur=0):
    """Background fill alpha (0-255) from transparency (0-100) and blur level. The fill also slides from the
    solid look to the glass look over blur 0..25, so going 0 % -> 1 % blur is a small step, not a jump."""
    t = min(100, max(0, int(transparency)))
    blur = max(0, min(100, int(blur)))
    f = min(1.0, blur / 25.0)
    hi = SOLID_ALPHA_RANGE[0] + (BLUR_ALPHA_RANGE[0] - SOLID_ALPHA_RANGE[0]) * f
    lo = SOLID_ALPHA_RANGE[1] + (BLUR_ALPHA_RANGE[1] - SOLID_ALPHA_RANGE[1]) * f
    return round(hi - (hi - lo) * (t / 100))


# ---------------- rules: Do Not Disturb > quiet hours > per-biome ----------------
def in_quiet_hours(start, end, now=None):
    """start/end "HH:MM"; a range like 23:00-08:00 wraps past midnight."""
    try:
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
    except (AttributeError, ValueError):
        return False
    t = now or time.localtime()
    minutes, a, b = t.tm_hour * 60 + t.tm_min, sh * 60 + sm, eh * 60 + em
    if a == b:
        return False
    return a <= minutes < b if a < b else minutes >= a or minutes < b


USER_STARTED_KEYS = ("rejoin:", "test-join")  # Rejoin and Quick join cards (you start them); shown even while paused
SOUND_KINDS = {"snipe", "warning", "error"}  # snipes + problems (silent: started/stopped/paused/joined result)


def alert_policy(config, kind, biome=None, now=None):
    """(show_notification, play_sound) for an event, from the user's settings.
    Order: 1) Do Not Disturb hides and mutes everything, 2) quiet hours mute (still shown), 3) per-biome switches."""
    if config.get("dnd"):
        return False, False
    show = bool(config.get("toast_notifications", True))  # the Notifications on/off switch
    sound = kind in SOUND_KINDS and (kind != "snipe" or config.get("snipe_sound", True))
    if config.get("quiet_hours_enabled") and in_quiet_hours(config.get("quiet_start", "23:00"),
                                                            config.get("quiet_end", "08:00"), now):
        sound = False
    if biome:
        per = (config.get("biome_alerts") or {}).get(biome, {})
        show = show and per.get("notify", True)
        sound = sound and per.get("sound", True)
    return show, sound


# ---------------- Windows helpers ----------------
def windows_locked():
    """True while the lock screen / secure desktop is up."""
    if platform.system() != "Windows":
        return False
    user32 = ctypes.windll.user32
    desk = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not desk:
        return True
    try:
        return not user32.SwitchDesktop(desk)  # fails only when another desktop (lock/UAC) has input
    finally:
        user32.CloseDesktop(desk)


_INSTALLED_GUARDS = set()  # every guard whose hooks are in Windows: its callback must stay alive until uninstall


class _TopmostGuard:
    """WinEvent hooks (foreground changes, windows appearing) that re-assert our cards on top, only while any is visible."""
    EVENT_SYSTEM_FOREGROUND, EVENT_OBJECT_SHOW = 0x0003, 0x8002

    def __init__(self, reassert):
        self._reassert = reassert
        self._hooks = []
        self._proc = None

    def install(self):
        if self._hooks or platform.system() != "Windows":
            return
        import ctypes.wintypes as wt
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        proto = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)

        def on_event(hook, event, hwnd, obj, child, thread, t):
            if event == self.EVENT_OBJECT_SHOW and obj != 0:  # only whole windows, not carets/tooltips parts
                return
            self._reassert()
        self._proc = proto(on_event)
        user32.SetWinEventHook.restype = wt.HANDLE
        for event in (self.EVENT_SYSTEM_FOREGROUND, self.EVENT_OBJECT_SHOW):
            hook = user32.SetWinEventHook(event, event, None, self._proc, 0, 0, 0)  # out of context: runs on our thread
            if hook:
                self._hooks.append(hook)
        self._user32 = user32
        if self._hooks:
            # Windows calls self._proc on our thread for every window that appears. A notifier that was dropped
            # with a card still up left its callback freed: the next window shown anywhere crashed the process
            # (illegal instruction). Keep the guard alive until its hooks are out.
            _INSTALLED_GUARDS.add(self)

    def uninstall(self):
        for hook in self._hooks:
            self._user32.UnhookWinEvent(hook)
        self._hooks = []
        _INSTALLED_GUARDS.discard(self)


def _raise_topmost(widget):
    if platform.system() != "Windows":
        widget.raise_()
        return
    ctypes.windll.user32.SetWindowPos(int(widget.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # TOPMOST, no move/size/activate


# ---------------- the card ----------------
class NotificationCard(QWidget):
    def __init__(self, kind, title, text, icon_path=None, offscreen=False, config=None):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if offscreen:
            self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)  # tests: real widgets, nothing on your screen
        self.kind, self.title, self.text = kind, title, text
        self.config = config
        self.icon = QPixmap(str(icon_path)) if icon_path else None  # Path or str
        self.key, self.sticky, self.leaving, self._settled = None, False, False, False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self._resize()

    def fill_alpha(self):
        blurred = bool(self.property("_desktop_blur"))
        return card_alpha(notif_transparency(self.config), blurred,
                          notif_blur(self.config) if blurred else 0)

    def set_content(self, kind, title, text):
        self.kind, self.title, self.text = kind, title, text
        self._resize()
        self.update()

    def _fonts(self):
        title = QFont(T.font_family(14))
        title.setPixelSize(14)
        title.setWeight(QFont.Weight(T.WEIGHT_STRONG))
        body = QFont(T.font_family(12))
        body.setPixelSize(13)
        return title, body

    def _text_left(self):
        return 20 + (40 if self.icon is not None and not self.icon.isNull() else 0)

    def _resize(self):
        title_font, body_font = self._fonts()
        width = WIDTH - self._text_left() - 16
        body_h = QFontMetrics(body_font).boundingRect(0, 0, width, 200, Qt.TextFlag.TextWordWrap, self.text).height() if self.text else 0
        self.setFixedSize(WIDTH, max(56, 14 + 20 + (4 + body_h if self.text else 0) + 14))

    def paintEvent(self, event):
        c = T.colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, T.RADIUS_PANEL, T.RADIUS_PANEL)
        # blurred: see-through over desktop blur; no blur (blur=0, offscreen, old Windows): more opaque fill
        p.fillPath(path, QColor(*c["layer"], self.fill_alpha()))
        p.setPen(QPen(QColor(*c["border_strong"]), 1))
        p.drawPath(path)
        bar = KIND_COLOR.get(self.kind)
        bar_color = QColor(*(c[bar] if bar else c["text_secondary"]))
        if getattr(self, "biome", None) and self.kind in ("snipe", "success"):  # failures keep their red/amber edge
            bar_color = QColor(*T.biome_color(self.biome))
        p.save()  # a straight colour edge down the left side, clipped by the rounded border
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, 4, self.height()), bar_color)
        p.restore()
        x = 20
        if self.icon is not None and not self.icon.isNull():
            p.drawPixmap(x, (self.height() - 32) // 2, self.icon.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio,
                                                                        Qt.TransformationMode.SmoothTransformation))
            x += 40
        title_font, body_font = self._fonts()
        p.setFont(title_font)
        p.setPen(QColor(*c["text"]))
        p.drawText(QRectF(x, 14, WIDTH - x - 16, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(title_font).elidedText(self.title, Qt.TextElideMode.ElideRight, WIDTH - x - 16))
        if self.text:
            p.setFont(body_font)
            p.setPen(QColor(*c["text_secondary"]))
            p.drawText(QRectF(x, 38, WIDTH - x - 16, self.height() - 48), Qt.TextFlag.TextWordWrap, self.text)


# ---------------- the manager ----------------
class Notifier(QObject):
    """notify(kind, title, text, key=None, sticky=False, biome=None, icon=None, duration=None, sound=True). Thread-safe.
    Cards are click-through (they never take a click), so there is no close button: dismiss(key) removes one."""
    _request = pyqtSignal(dict)

    def __init__(self, config, play_sound, reduce_motion=lambda: False, roblox_hwnd=lambda: None, offscreen=False):
        super().__init__()
        self.config = config
        self.play_sound = play_sound
        self.reduce_motion = reduce_motion
        self.roblox_hwnd = roblox_hwnd
        self.offscreen = offscreen
        self.default_icon = None  # shown on cards without their own icon (e.g. a biome with no picture)
        self.paused = lambda: False  # set by the app: while the sniper is paused, nothing plays and no snipe cards
        self.cards, self.queue = [], []
        self._guard = _TopmostGuard(self.reassert)
        self._request.connect(self._handle, Qt.ConnectionType.QueuedConnection)

    # any thread
    def notify(self, kind, title, text="", key=None, sticky=False, biome=None, icon=None, duration=None, sound=True):
        """duration: seconds on screen (default: the Show for setting); sound=False: never plays, whatever the settings."""
        self._request.emit(dict(kind=kind, title=title, text=text, key=key, sticky=sticky, biome=biome, icon=icon,
                                duration=duration, sound=sound))

    def finish(self, key, kind, title, text="", sticky=False):
        """Update a card already there (e.g. a snipe's join result; never a new card or a sound) and let it time out
        normally, or keep it up with sticky=True."""
        self._request.emit(dict(kind=kind, title=title, text=text, key=key, sticky=sticky, finish=True))

    def dismiss(self, key):
        """Remove the card with this key now (on screen: it fades out; still queued: it never shows)."""
        self._request.emit(dict(key=key, dismiss=True))

    # UI thread
    def _handle(self, r):
        # An exception escaping a Qt slot makes PyQt abort the whole app: a notification must never do that.
        try:
            self._handle_request(r)
        except Exception as e:
            logging.error(f"Notification failed ({type(e).__name__}: {e})")

    def _handle_request(self, r):
        # A card with the same key, on screen or still waiting in the queue, is updated: never a second copy.
        # One already fading out is gone: an update after dismiss() can't bring it back.
        existing = next((c for c in self.cards + self.queue if c.key and c.key == r["key"] and not c.leaving), None)
        if r.get("dismiss"):
            if existing in self.queue:
                self.queue.remove(existing)
                existing.deleteLater()
            elif existing is not None:
                self._dismiss(existing)
            return
        if r.get("finish") or existing is not None:
            card = existing
            if card is None:
                return
            card.set_content(r["kind"], r["title"], r["text"])
            card.sticky = r["sticky"]
            if card in self.cards:
                self._layout(animate=True)
                self._arm(card)
                _raise_topmost(card)
            return
        show, sound = alert_policy(self.config, r["kind"], r.get("biome"))
        if self.paused():
            sound = False
            if r["kind"] == "snipe" and not str(r.get("key") or "").startswith(USER_STARTED_KEYS):
                return  # paused: no new snipe cards (Rejoin and Quick join, which you start yourself, still show)
        if sound and r.get("sound", True):
            self.play_sound()
        if not show or windows_locked():
            return
        card = NotificationCard(r["kind"], r["title"], r["text"], r.get("icon") or self.default_icon,
                                offscreen=self.offscreen, config=self.config)
        card.key, card.sticky, card.duration = r["key"], r["sticky"], r.get("duration")
        card.biome = r.get("biome")  # snipe cards wear the biome's colour on their edge
        card.timer.timeout.connect(lambda c=card: self._dismiss(c))
        if len(self.cards) >= MAX_VISIBLE:
            self.queue.append(card)
            return
        self._show(card)

    def _duration_ms(self):
        try:
            return max(1, int(self.config.get("notif_duration", 8))) * 1000
        except (TypeError, ValueError):
            return 5000

    def _arm(self, card):
        card.timer.stop()
        if not card.sticky:
            card.timer.start(int(card.duration * 1000) if getattr(card, "duration", None) else self._duration_ms())

    def _screen(self):
        hwnd = self.roblox_hwnd()
        if hwnd and platform.system() == "Windows":
            try:
                import win32gui
                l, t, r, b = win32gui.GetWindowRect(hwnd)
                cx, cy = (l + r) // 2, (t + b) // 2
                for screen in QGuiApplication.screens():
                    g, dpr = screen.geometry(), screen.devicePixelRatio()
                    if g.x() <= cx < g.x() + g.width() * dpr and g.y() <= cy < g.y() + g.height() * dpr:
                        return screen  # the monitor Roblox is on
            except Exception:
                pass
        return QGuiApplication.primaryScreen()

    def _roblox_title_bar_bottom(self, screen):
        """Where Roblox's game picture starts (below its title bar), in Qt's units, or None."""
        hwnd = self.roblox_hwnd()
        if not hwnd or platform.system() != "Windows":
            return None
        try:
            import win32gui
            _, top = win32gui.ClientToScreen(hwnd, (0, 0))
        except Exception:
            return None
        g = screen.geometry()
        return g.y() + (top - g.y()) / screen.devicePixelRatio()

    def _slot_pos(self, index, screen):
        area = screen.availableGeometry()
        top = area.top()
        bar = self._roblox_title_bar_bottom(screen)
        if bar is not None and top < bar <= top + 80:  # maximized Roblox: keep its minimize/close buttons clear
            top = int(bar)
        y = top + MARGIN + sum(c.height() + GAP for c in self.cards[:index])
        return QPoint(area.right() - WIDTH - MARGIN + 1, y)

    def _apply_blur(self, card):
        from ui.components import desktop_blur
        if card.leaving:
            return
        before = bool(card.property("_desktop_blur"))
        after = bool(desktop_blur(card, level=notif_blur(self.config)))
        if after or before:
            card.update()

    def refresh_appearance(self, blur=False):
        """Repaint visible cards (transparency change) and optionally re-apply desktop blur at the new level."""
        for card in list(self.cards):
            if card.leaving:
                continue
            if blur and getattr(card, "_settled", False):
                self._apply_blur(card)
            else:
                card.update()

    def _show(self, card):
        if not self.cards:
            self._guard.install()
        self.cards.insert(0, card)  # newest on top; the others slide down
        screen = self._screen()
        card.setScreen(screen) if hasattr(card, "setScreen") else None
        target = self._slot_pos(0, screen)
        def frost():  # blur only once it's fully in: a blur can't fade, so it would pop in ahead of the card
            card._settled = True
            self._apply_blur(card)
        if self.reduce_motion():
            card.move(target)
            card.setWindowOpacity(1.0)
            card.show()
            frost()
        else:
            card.move(target + QPoint(SLIDE_PX, 0))
            card.setWindowOpacity(0.0)
            card.show()
            self._animate(card, b"pos", target, FADE_IN_MS)
            self._animate(card, b"windowOpacity", 1.0, FADE_IN_MS, frost)
        _raise_topmost(card)
        self._layout(animate=True, skip=card)
        self._arm(card)

    def _animate(self, card, prop, end, ms, done=None):
        anim = QPropertyAnimation(card, prop, card)
        anim.setDuration(ms)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        if done:
            anim.finished.connect(done)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _layout(self, animate=False, skip=None):
        if not self.cards:
            return
        screen = self._screen()
        for i, card in enumerate(self.cards):
            if card is skip or card.leaving:
                continue
            target = self._slot_pos(i, screen)
            if card.pos() != target:
                if animate and not self.reduce_motion():
                    self._animate(card, b"pos", target, FADE_IN_MS)
                else:
                    card.move(target)

    def _dismiss(self, card):
        if card.leaving or card not in self.cards:
            return
        card.leaving = True

        def gone():
            if card in self.cards:
                self.cards.remove(card)
            card.hide()
            card.deleteLater()  # later, not now: this runs inside the card's own animation
            if self.queue:
                self._show(self.queue.pop(0))
            elif not self.cards:
                self._guard.uninstall()  # nothing visible: no hooks, zero cost
            self._layout(animate=True)
        if card.property("_desktop_blur"):  # the blur goes first, then the card fades
            from ui.components import blur_off
            blur_off(int(card.winId()))
            card.setProperty("_desktop_blur", False)
            card.update()
        if self.reduce_motion():
            gone()
        else:
            self._animate(card, b"windowOpacity", 0.0, FADE_OUT_MS, gone)

    def reassert(self):
        for card in self.cards:
            _raise_topmost(card)

    def clear(self):
        for card in list(self.cards) + self.queue:
            card.timer.stop()
            card.hide()
            card.deleteLater()
        self.cards, self.queue = [], []
        self._guard.uninstall()
