"""Faster snipes: check share links with the Roblox login.

Measured live on Roblox 0.750:
- apis.roblox.com resolves a share link in ~0.25 s; Roblox starts a direct link's join ~0.3 s sooner than a share link.
- (4.13.0) A second Roblox waiting at the home screen was removed: Roblox's link helper starts slower with two Roblox
  running, so it joined in 5.4-6.3 s against 4.7-4.8 s for one Roblox leaving its game while the helper starts.
"""
import base64
import ctypes
import json
import logging
import os
import re
import threading
import time

import requests

RESOLVE_URL = "https://apis.roblox.com/sharelinks/v1/resolve-link"
COOKIE_FILE = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "LocalStorage", "RobloxCookies.dat")
SHARE_CODE = re.compile(r"share_links\?code=([0-9a-fA-F]+)&type=Server", re.I)


# ---------- Roblox login: share link -> direct server link ----------

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_decrypt(data):
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def read_roblox_login(path=COOKIE_FILE, decrypt=None):
    """The .ROBLOSECURITY value Roblox saved on this PC (Windows-encrypted for this user), or None. Never logged."""
    try:
        with open(path, encoding="utf-8") as f:
            data = base64.b64decode(json.load(f)["CookiesData"])
        text = (decrypt or _dpapi_decrypt)(data).decode("utf-8", "ignore")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    m = re.search(r"\.ROBLOSECURITY\t([^;\s]+)", text) or re.search(r"\.ROBLOSECURITY=([^;\s]+)", text)
    return m.group(1) if m else None


def direct_link(info):
    """roblox://experiences/start?placeId=..&linkCode=.. for a resolved, valid server link, else None."""
    if not isinstance(info, dict):
        return None
    data = info.get("privateServerInviteData") or info
    place, code = data.get("placeId"), data.get("linkCode")
    if data.get("status") != "Valid" or not isinstance(place, int) or not place or not code:
        return None
    if not re.fullmatch(r"[0-9A-Za-z]+", str(code)):
        return None
    return f"roblox://experiences/start?placeId={place}&linkCode={code}"


class LinkChecker:
    """Asks Roblox what a share link points to, using the Roblox login saved on this PC. Only apis.roblox.com sees it."""

    TIMEOUT = 2.0

    SLOTS = 2  # two warm connections: a snipe never waits behind the keep-warm check on the other one

    def __init__(self, read_login=read_roblox_login, session_factory=requests.Session):
        self._read_login, self._session_factory = read_login, session_factory
        self._slots = [{"session": None, "login": None, "lock": threading.Lock()} for _ in range(self.SLOTS)]

    def _ready_session(self, slot):
        login = self._read_login()
        if not login:
            return None
        if slot["session"] is None or login != slot["login"]:  # signed into another account: start over
            slot["session"], slot["login"] = self._session_factory(), login
            slot["session"].cookies.set(".ROBLOSECURITY", login, domain=".roblox.com")
        return slot["session"]

    def resolve(self, code, slot=None):
        """The resolve answer (dict) or None. A first call also fetches Roblox's anti-forgery token (one extra trip).
        Uses whichever connection is free (or the given slot, for keeping one warm)."""
        if slot is None:
            slot = next((x for x in self._slots if not x["lock"].locked()), self._slots[0])
        with slot["lock"]:
            try:
                s = self._ready_session(slot)
                if s is None:
                    return None
                for _ in range(2):
                    r = s.post(RESOLVE_URL, json={"linkId": code, "linkType": "Server"}, timeout=self.TIMEOUT)
                    if r.status_code == 403 and r.headers.get("x-csrf-token"):
                        s.headers["x-csrf-token"] = r.headers["x-csrf-token"]
                        continue
                    return r.json() if r.status_code == 200 else None
            except (requests.RequestException, ValueError):
                return None
        return None

    KEEP_WARM_SECONDS = 45  # a cold check took 1.0 s, a warm one 0.27 s: idle connections get closed

    def warm_up(self):
        """Fetch the anti-forgery token ahead of the first snipe, then keep the connection open while sniping
        (until stop_warm), so a snipe's check is one quick trip instead of a new connection plus the token."""
        self.stop_warm()  # one keep-warm loop at a time
        self._stop_warm = threading.Event()
        stop = self._stop_warm

        def keep():
            while True:
                for slot in self._slots:
                    self.resolve("0", slot)
                if stop.wait(self.KEEP_WARM_SECONDS):
                    return
        threading.Thread(target=keep, daemon=True, name="LinkCheckWarm").start()

    def stop_warm(self):
        if getattr(self, "_stop_warm", None):
            self._stop_warm.set()

    def start(self, uri):
        """Begin checking `uri` in the background; returns a LinkLookup (or None for a link that isn't a share link)."""
        m = SHARE_CODE.search(uri or "")
        return LinkLookup(self, m.group(1)) if m else None


class LinkLookup:
    def __init__(self, checker, code):
        self.started, self.finished, self.info, self.done = time.time(), None, None, threading.Event()
        threading.Thread(target=self._run, args=(checker, code), daemon=True, name="LinkCheck").start()

    def _run(self, checker, code):
        try:
            self.info = checker.resolve(code)
        finally:
            self.finished = time.time()  # for the "Snipe timing" log line
            self.done.set()

    def status(self):
        data = self.info.get("privateServerInviteData") or self.info if isinstance(self.info, dict) else None
        return data.get("status") if isinstance(data, dict) else None

    def uri_now(self):
        """The direct link if Roblox already answered; never waits (a snipe is never held back by the check)."""
        return direct_link(self.info) if self.done.is_set() else None
