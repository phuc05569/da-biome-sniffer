"""The opening card. It draws itself on its own thread into a native layered window (~60 fps), because the app's
main thread is busy for seconds building the window and anything Qt draws there would freeze. Painting into a
QImage off the main thread is supported by Qt; the window is plain Win32 (UpdateLayeredWindow), so no Qt widget
is touched outside the main thread.

The bar is honest but smooth: each opening step sets a target, the bar eases toward it, and while a step takes long
it keeps creeping toward the next step (never past it), so it never looks stuck.
"""
import ctypes
import math
import os
import sys
import threading
import time
from ctypes import wintypes

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPainterPath, QPen

from ui.components import ease_out

W, H, M = 400, 176, 28  # card size and margin, logical px
LOGO = 44
ACCENT = (167, 139, 250)
APPEAR, LEAVE, TEXT_FADE = 0.24, 0.22, 0.18  # seconds: fade/rise in, fade/drop out, status line cross-fade
RISE, DROP = 10, 6  # px the card rises from when it appears, and drops by as it leaves
SWAP, SLIDE = 0.28, 9  # "100%" -> "Ready": seconds, and how far (px) each word slides
CREEP_GAP = 0.22  # while a step runs, the bar creeps at most this far past it (fake, but never past the next step)


def smooth_logo(path, size_px):
    """The logo shrunk in steps (halving, then a final smooth pass): one big jump from 512 px looks pixelated."""
    img = QImage(path)
    if img.isNull():
        return img
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    while img.width() >= size_px * 2:
        img = img.scaled(img.width() // 2, img.height() // 2, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return img.scaled(size_px, size_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _font(family, px, weight=QFont.Weight.Normal, spacing=0.0, tabular=False):
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if tabular:
        f.setFeature(QFont.Tag("tnum"), 1)  # same-width digits: the % doesn't wobble
    return f


class Splash:
    def __init__(self, version, logo_path, font_path=None, dpr=1.0, center=(0, 0), blurred=True):
        self.version, self.dpr = version, dpr
        self.text, self.progress = "", 0.0  # progress: the target the steps have reached (0-1)
        self.done_text, self._done_at = "", None  # the word that slides up in place of "100%" at the end
        self.prev_text, self._text_at = "", 0.0  # the line being faded out, and when the new one came
        self._born = None  # first frame on screen
        self._leaving_at = None  # when it started to leave
        self.shown = 0.0  # what the bar shows now
        self._step_at = time.monotonic()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.family = "Segoe UI"
        if font_path and os.path.exists(font_path):
            fid = QFontDatabase.addApplicationFont(font_path)
            if fid != -1:
                self.family = QFontDatabase.applicationFontFamilies(fid)[0]
        self.logo = smooth_logo(logo_path, round(LOGO * dpr))
        text_path = os.path.join(os.path.dirname(logo_path), "terva-text-light.png")
        self.name = QImage(text_path).scaledToHeight(round(13 * dpr), Qt.TransformationMode.SmoothTransformation)
        if not self.name.isNull():
            self.name.setDevicePixelRatio(dpr)
        if not self.logo.isNull():
            self.logo.setDevicePixelRatio(dpr)
        self.blurred = blurred
        self.wpx, self.hpx = round(W * dpr), round(H * dpr)
        self.pos = (center[0] - self.wpx // 2, center[1] - self.hpx // 2)
        self._static = self._paint_static()
        self.thread = None
        self.frames = 0  # frames drawn (the opening log reports the rate)

    # ---------- state (main thread) ----------
    def set(self, text, progress=None):
        with self._lock:
            if text != self.text:
                self.prev_text, self._text_at = self.text, time.monotonic()
            self.text = text
            if progress is not None and progress > self.progress:  # never goes backwards
                self.progress = progress
                self._step_at = time.monotonic()

    def goal(self, now=None):
        """Where the bar heads now: the step reached, creeping toward the next one the longer this step takes."""
        if self.progress >= 1.0:
            return 1.0
        waited = (now or time.monotonic()) - self._step_at
        return min(0.99, self.progress + CREEP_GAP * (1 - math.exp(-waited / 2.5)))

    def advance(self, dt):
        """One animation step: ease toward the goal (fast at first, softly landing)."""
        target = self.goal()
        tau = 0.07 if self.progress >= 1.0 else 0.18  # the last glide to 100 % is quick: the app is ready
        self.shown = min(1.0, max(self.shown, self.shown + (target - self.shown) * (1 - math.exp(-dt / tau))))
        return self.shown

    # ---------- drawing (any thread: QImage only) ----------
    def _paint_static(self):
        img = QImage(self.wpx, self.hpx, QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(self.dpr)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        card = QPainterPath()
        card.addRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 8, 8)  # 8: Windows 11 rounds the blurred window at 8 px
        p.fillPath(card, QColor(21, 19, 29, 205 if self.blurred else 255))
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.drawPath(card)
        if not self.logo.isNull():  # the bare mark, centred in its square (no tile behind it)
            dpr = self.logo.devicePixelRatio() or 1.0
            w, h = self.logo.width() / dpr, self.logo.height() / dpr
            p.drawImage(QRectF(M + (LOGO - w) / 2, M + (LOGO - h) / 2, w, h), self.logo)
        left = M + LOGO + 14
        p.setPen(QColor(246, 244, 250))
        if not self.name.isNull():  # TERVA in the logo's lettering
            d = self.name.devicePixelRatio() or 1.0
            w, h = self.name.width() / d, self.name.height() / d
            p.drawImage(QRectF(left, M + (24 - h) / 2, w, h), self.name)
        p.setPen(QColor(146, 141, 164))
        p.setFont(_font(self.family, 12))
        p.drawText(QRectF(left, M + 24, W - left - M, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"Version {self.version}")
        p.end()
        return img

    def frame(self):
        from ui.components import paint_progress
        img = self._static.copy()
        img.setDevicePixelRatio(self.dpr)
        p = QPainter(img)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        now = time.monotonic()
        with self._lock:
            text, prev, shown = self.text, self.prev_text, self.shown
            mix = ease_out((now - self._text_at) / TEXT_FADE) if prev else 1.0
            done = ease_out((now - self._done_at) / SWAP) if self._done_at else 0.0
        bar_y = H - M - 3
        line = QRectF(M, bar_y - 10 - 18, W - 2 * M, 18)
        p.setFont(_font(self.family, 12, QFont.Weight.Medium))
        if mix < 1.0:  # the old line fades up and out as the new one fades in from below
            p.setOpacity(1 - mix)
            p.setPen(QColor(214, 210, 226))
            p.drawText(line.translated(0, -4 * mix), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, prev)
        p.setOpacity(mix * (1 - done))  # the status line bows out as "Ready" takes over
        p.setPen(QColor(214, 210, 226))
        p.drawText(line.translated(0, 4 * (1 - mix)), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        p.setOpacity(1 - done)  # "100%" slides up and out ...
        p.setPen(QColor(146, 141, 164))
        p.setFont(_font(self.family, 12, QFont.Weight.Medium, tabular=True))
        p.drawText(line.translated(0, -SLIDE * done), right, f"{int(shown * 100)}%")
        if done:  # ... as the done word slides up into its place
            p.setOpacity(done)
            p.setPen(QColor(*ACCENT).lighter(125))
            p.setFont(_font(self.family, 12, QFont.Weight.DemiBold))
            p.drawText(line.translated(0, SLIDE * (1 - done)), right, self.done_text)
        p.setOpacity(1.0)
        paint_progress(p, QRectF(M, bar_y, W - 2 * M, 3), shown, ACCENT)
        p.end()
        return img

    # ---------- the native window (its own thread) ----------
    def start(self):
        if sys.platform != "win32":
            return
        self._interval = sys.getswitchinterval()
        sys.setswitchinterval(0.001)  # Python hands its lock over every 1 ms (not 5): the card gets its turns in time
        ctypes.windll.winmm.timeBeginPeriod(1)  # 1 ms timer: Windows otherwise rounds those waits up to ~15.6 ms
        self.thread = threading.Thread(target=self._run, daemon=True, name="Splash")
        self.thread.start()

    SETTLE = 0.12  # seconds at 100 % before the line changes, so the eye sees the bar land first
    HOLD = 0.75  # seconds "Ready" rests on the full bar before the card fades

    def finish(self, timeout=0.6, done_text="Ready"):
        """Bar climbs to 100 % (on the line it had), then the line turns to done_text, rests, and the card fades out
        (timeout 0: no landing, e.g. when the update panel takes over)."""
        if timeout:
            self.set(self.text, 1.0)
        end = time.monotonic() + timeout
        while self.thread and self.thread.is_alive() and self.shown < 0.995 and time.monotonic() < end:
            time.sleep(0.01)
        if timeout and self.thread and self.thread.is_alive():
            self.shown = 1.0  # the last half percent, so it reads 100 %
            time.sleep(self.SETTLE)
            self.done_text, self._done_at = done_text, time.monotonic()
            time.sleep(self.HOLD)
        self._leaving_at = time.monotonic()  # the drawing thread fades it out, then ends
        if self.thread:
            self.thread.join(LEAVE + 1.0)
        self._stop.set()
        if self.thread:
            sys.setswitchinterval(getattr(self, "_interval", 0.005))
            ctypes.windll.winmm.timeEndPeriod(1)

    def _run(self):
        try:
            self._loop()
        except Exception:
            pass  # a card that can't draw must never stop the app from opening

    def _loop(self):
        u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
        u32.DefWindowProcW.restype = ctypes.c_ssize_t
        u32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        u32.CreateWindowExW.restype = wintypes.HWND
        g32.CreateDIBSection.restype = wintypes.HBITMAP
        g32.CreateCompatibleDC.restype = wintypes.HDC
        g32.SelectObject.restype = wintypes.HGDIOBJ
        u32.GetDC.restype = wintypes.HDC
        P = ctypes.POINTER
        g32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
        g32.CreateDIBSection.argtypes = (wintypes.HDC, ctypes.c_void_p, wintypes.UINT, P(ctypes.c_void_p),
                                         wintypes.HANDLE, wintypes.DWORD)
        g32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
        g32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
        g32.DeleteDC.argtypes = (wintypes.HDC,)
        u32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
        u32.UpdateLayeredWindow.argtypes = (wintypes.HWND, wintypes.HDC, P(wintypes.POINT), P(wintypes.SIZE),
                                            wintypes.HDC, P(wintypes.POINT), wintypes.COLORREF, ctypes.c_void_p,
                                            wintypes.DWORD)
        u32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        u32.DestroyWindow.argtypes = (wintypes.HWND,)
        u32.PeekMessageW.argtypes = (P(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
        u32.TranslateMessage.argtypes = (P(wintypes.MSG),)
        u32.DispatchMessageW.argtypes = (P(wintypes.MSG),)
        u32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                        wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
        u32.UnregisterClassW.argtypes = (wintypes.LPCWSTR, wintypes.HINSTANCE)
        ctypes.windll.kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]
        name = f"TervaSplash{os.getpid()}"
        wc = WNDCLASSW(lpfnWndProc=ctypes.cast(u32.DefWindowProcW, ctypes.c_void_p).value,
                       hInstance=ctypes.windll.kernel32.GetModuleHandleW(None), lpszClassName=name)
        u32.RegisterClassW(ctypes.byref(wc))
        ex = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000  # LAYERED, TOPMOST, TOOLWINDOW, NOACTIVATE
        hwnd = u32.CreateWindowExW(ex, name, "TERVA", 0x80000000, self.pos[0], self.pos[1],  # WS_POPUP
                                   self.wpx, self.hpx, None, None, wc.hInstance, None)
        if not hwnd:
            return
        from ui.components import blur_behind, blur_off
        blur_on = False  # switched on once it has faded in, off before it fades out (a blur can't fade)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte),
                        ("format", ctypes.c_byte)]
        screen = u32.GetDC(None)
        mem = g32.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), self.wpx, -self.hpx, 1, 32, 0)  # top-down BGRA
        dib = g32.CreateDIBSection(mem, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        old = g32.SelectObject(mem, dib)
        size = wintypes.SIZE(self.wpx, self.hpx)
        src = wintypes.POINT(0, 0)
        dst = wintypes.POINT(*self.pos)
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, per-pixel alpha
        msg = wintypes.MSG()
        shown_window = False
        last = time.monotonic()
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                with self._lock:
                    self.advance(now - last)
                last = now
                if self._born is None:
                    self._born = now
                appear = ease_out((now - self._born) / APPEAR)
                leave = ease_out((now - self._leaving_at) / LEAVE) if self._leaving_at else 0.0
                if self.blurred and not blur_on and appear >= 1 and not self._leaving_at:
                    blur_on = blur_behind(hwnd)
                elif blur_on and self._leaving_at:
                    blur_off(hwnd)
                    blur_on = False
                blend.alpha = round(255 * appear * (1 - leave))
                dst.y = self.pos[1] + round(((1 - appear) * RISE + leave * DROP) * self.dpr)
                self.frames += 1
                img = self.frame()  # premultiplied ARGB32 = the BGRA layout a layered window wants
                ctypes.memmove(bits, int(img.constBits()), self.wpx * self.hpx * 4)
                u32.UpdateLayeredWindow(hwnd, screen, ctypes.byref(dst), ctypes.byref(size), mem, ctypes.byref(src),
                                        0, ctypes.byref(blend), 2)  # ULW_ALPHA
                if not shown_window:
                    u32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
                    shown_window = True
                while u32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, 1):
                    u32.TranslateMessage(ctypes.byref(msg))
                    u32.DispatchMessageW(ctypes.byref(msg))
                if leave >= 1:
                    break  # faded out
                time.sleep(max(0.0, 1 / 60 - (time.monotonic() - now)))
        finally:
            u32.DestroyWindow(hwnd)
            g32.SelectObject(mem, old)
            g32.DeleteObject(dib)
            g32.DeleteDC(mem)
            u32.ReleaseDC(None, screen)
            u32.UnregisterClassW(name, wc.hInstance)
