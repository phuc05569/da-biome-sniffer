import sys
import os
import ctypes
import json
import configparser
import heapq
import re
import time
import math
import unicodedata
import hashlib
import html
import random
import requests
import app_updates
from app_updates import check_for_update, download_update
import roblox_speed
import discord_presence
import urllib.request
from urllib.parse import urlparse, parse_qs
import tempfile
import logging
from pathlib import Path
from PyQt6.QtWidgets import (QSplashScreen, 
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QListWidget, QListWidgetItem, QLineEdit, QCheckBox, QComboBox,
    QTabWidget, QTextEdit, QScrollArea, QFrame, QSizePolicy,
    QAbstractItemView, QFormLayout, QGroupBox, QDialog, QTreeWidget, 
    QTreeWidgetItem, QHeaderView, QProgressBar, QMessageBox, QTableWidget, 
    QTableWidgetItem, QDialogButtonBox, QHBoxLayout, QVBoxLayout, 
    QDialog, QPushButton, QLabel, QLineEdit, QWidget, QHeaderView, QFileDialog,
    QFontComboBox, QSlider, QSystemTrayIcon, QMenu, QSizeGrip, QToolTip, QGraphicsOpacityEffect, QAbstractScrollArea, QScrollBar, QTableView, QColorDialog, QFileDialog, QTimeEdit,
    QGraphicsScene, QGraphicsPixmapItem, QGraphicsBlurEffect
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot, QTimer, QSize, QStandardPaths, QRect, QPoint, QEvent, QRectF, QByteArray, QPointF, QVariantAnimation, QObject, QEasingCurve, QTime
from PyQt6.QtGui import QIcon, QPixmap, QFont, QPalette, QColor, QFontDatabase, QPainter, QBrush, QPen, QLinearGradient, QPainterPath, QColor, QRegion, QTransform, QIntValidator, QRadialGradient, QImage, QFontMetricsF, QPolygonF, QConicalGradient
from ui import theme as DS  # design system: tokens + restyling (ui/theme.py)
from ui.sound import SoundPlayer
from ui.notify import (Notifier, in_quiet_hours, notif_transparency as _notif_transparency,
                       notif_blur as _notif_blur)
import ui.components as _components
from ui.components import (plural, Button as DSButton, Card, DISCORD_SVG, Label as DSLabel, NavButton, FlowLayout, ToggleChip, button_css,
                           field_css, keycap_css, scrollbar_css, table_css, themed, DialogStyler, PanelDrag, SmoothScroll, popup_css, JumpSlider,
                           SidebarStatus)
from ui.pages.home import HomePage
from ui.pages.keywords import KeywordsPage
from ui.pages.history import HistoryPage
from ui.pages.servers import ServersPage
from ui.pages.accounts import AccountsPage
from ui.pages.tools import MessageTesterDialog, QuickJoinDialog, TokenGuideDialog, UpdateDialog, WhatsNewDialog
from ui.pages.diagnostics import DiagnosticsSection
from ui.pages.settings import Section, SettingsPage
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
import webbrowser
import psutil
import discord
import disnake  # the snipe bot; discord (discord.py-self) above is the user-account sniper
# the bot never uses voice: skip disnake's "dave.py / PyNaCl is not installed, voice will NOT be supported" warning
disnake.VoiceClient.warn_nacl = disnake.VoiceClient.warn_dave = False
import aiohttp
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from datetime import datetime, timedelta, timezone
import platform
import subprocess
import threading
import pyautogui
from pynput import keyboard as pynput_keyboard
from pynput.keyboard import Controller as KeyboardController
from queue import Queue
import shutil
import concurrent.futures
import getpass
import base64
import gc

if platform.system() == "Windows":
    import win32gui
    import win32con
    import win32process
    import winreg
    import ctypes
    import ctypes.wintypes
    ctypes.windll.user32.SetProcessDPIAware()

if platform.system() == "Windows" and getattr(sys, "frozen", False):
    # The EXE unpacks into a temp folder and adds it to the DLL search path. Programs we start (Roblox, the
    # browser, PowerShell) inherit that and load VCRUNTIME140.dll from it, so the folder can't be deleted
    # and Windows shows "Failed to remove temporary directory". Start them with the normal search path.
    import contextlib

    @contextlib.contextmanager
    def _plain_dll_search():
        kernel32 = ctypes.windll.kernel32
        kernel32.SetDllDirectoryW(None)
        try:
            yield
        finally:
            kernel32.SetDllDirectoryW(sys._MEIPASS)

    def _wrap_launcher(func):
        def launch(*args, **kwargs):
            with _plain_dll_search():
                return func(*args, **kwargs)
        return launch

    subprocess.Popen._execute_child = _wrap_launcher(subprocess.Popen._execute_child)  # also covers subprocess.run
    os.startfile = _wrap_launcher(os.startfile)  # also covers webbrowser.open and roblox:// links

def _running_as_admin():
    try:
        return platform.system() == "Windows" and bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


RUNNING_AS_ADMIN = _running_as_admin()  # the EXE always asks for admin (builder/sniper.spec: uac_admin)


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("lpReserved", ctypes.c_wchar_p), ("lpDesktop", ctypes.c_wchar_p),
                ("lpTitle", ctypes.c_wchar_p), ("dwX", ctypes.c_ulong), ("dwY", ctypes.c_ulong), ("dwXSize", ctypes.c_ulong),
                ("dwYSize", ctypes.c_ulong), ("dwXCountChars", ctypes.c_ulong), ("dwYCountChars", ctypes.c_ulong),
                ("dwFillAttribute", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong), ("wShowWindow", ctypes.c_ushort),
                ("cbReserved2", ctypes.c_ushort), ("lpReserved2", ctypes.c_void_p), ("hStdInput", ctypes.c_void_p),
                ("hStdOutput", ctypes.c_void_p), ("hStdError", ctypes.c_void_p)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p), ("dwProcessId", ctypes.c_ulong),
                ("dwThreadId", ctypes.c_ulong)]


def _start_with_shell_token(args, wait=None, hidden=False, high=False):
    """Starts a program with Explorer's (your normal) rights. Returns its pid, or None if Windows refused.
    wait=seconds: waits for it and returns ("exit", code) instead (("exit", None) if it ran past the time)."""
    k32, a32, u32 = ctypes.windll.kernel32, ctypes.windll.advapi32, ctypes.windll.user32
    for fn, types_ in ((k32.OpenProcess, [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]),
                       (a32.OpenProcessToken, [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]),
                       (a32.DuplicateTokenEx, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                               ctypes.POINTER(ctypes.c_void_p)]),
                       (k32.CloseHandle, [ctypes.c_void_p])):
        fn.argtypes = types_
    k32.OpenProcess.restype = ctypes.c_void_p
    a32.CreateProcessWithTokenW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                            ctypes.c_ulong, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p,
                                            ctypes.c_void_p]
    shell_pid = ctypes.c_ulong()
    u32.GetWindowThreadProcessId(u32.GetShellWindow(), ctypes.byref(shell_pid))
    if not shell_pid.value:
        return None
    proc = k32.OpenProcess(0x1000, False, shell_pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    token, primary = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if not proc or not a32.OpenProcessToken(proc, 0x0002, ctypes.byref(token)):  # TOKEN_DUPLICATE
            return None
        # TOKEN_QUERY | TOKEN_DUPLICATE | TOKEN_ASSIGN_PRIMARY | TOKEN_ADJUST_DEFAULT | TOKEN_ADJUST_SESSIONID
        if not a32.DuplicateTokenEx(token, 0x018B, None, 2, 1, ctypes.byref(primary)):  # SecurityImpersonation, TokenPrimary
            return None
        si, pi = _StartupInfo(), _ProcessInfo()
        si.cb = ctypes.sizeof(si)
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in args]))
        cmd = ctypes.cast(cmd, ctypes.c_wchar_p)
        flags = 0x00000400 | (0x08000000 if hidden else 0) | (0x80 if high else 0)  # CREATE_UNICODE_ENVIRONMENT
        # (| CREATE_NO_WINDOW) (| HIGH_PRIORITY_CLASS: from its very first instruction)
        ok = a32.CreateProcessWithTokenW(primary, 0, None, cmd, flags, None,
                                         os.path.dirname(str(args[0])) or None, ctypes.byref(si), ctypes.byref(pi))
        if not ok:
            return None
        k32.CloseHandle(pi.hThread)
        try:
            if wait is None:
                return pi.dwProcessId
            k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
            if k32.WaitForSingleObject(pi.hProcess, int(wait * 1000)) != 0:
                return ("exit", None)
            code = ctypes.c_ulong()
            k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
            return ("exit", code.value)
        finally:
            k32.CloseHandle(pi.hProcess)
    finally:
        for h in (primary.value, token.value, proc):
            if h:
                k32.CloseHandle(h)


def start_as_user(args, high=False):
    """Starts a program (Roblox, its link helper...) as you, never with this app's admin rights. Returns the pid.
    high: high CPU priority from the start (the link helper's ~3 s start-up is CPU-bound)."""
    if RUNNING_AS_ADMIN:
        try:
            pid = _start_with_shell_token(args, high=high)
        except Exception as e:
            pid = None
            logging.warning(f"Couldn't start {os.path.basename(str(args[0]))} with normal rights ({type(e).__name__})")
        if pid:
            return pid
        logging.warning(f"Windows refused to start {os.path.basename(str(args[0]))} with normal rights; started it as admin")
    flags = {"creationflags": 0x80} if high and platform.system() == "Windows" else {}
    return getattr(subprocess.Popen([str(a) for a in args], **flags), "pid", None)


if platform.system() == "Windows":
    _plain_startfile = os.startfile

    def _startfile_as_user(target, *args, **kwargs):
        # Links, roblox:// and folders open through Explorer as you (a browser must never run with admin rights).
        if RUNNING_AS_ADMIN and not args and not kwargs and _start_with_shell_token(
                [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe"), str(target)]):
            return None
        return _plain_startfile(target, *args, **kwargs)
    os.startfile = _startfile_as_user  # also covers webbrowser.open

if platform.system() == "Darwin":
    import Quartz  # type: ignore

def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

STARTING_LABEL = "Initializing\u2026"  # the Start button while connecting; pressing it cancels
APP_NAME = "sol-sniper"
APP_LOGO = resource_path("app_logo.png")  # bundled by builder/sniper.spec; APP_NAME: the single-instance channel name
BASE_DIR = Path(os.getcwd())
# v4.1.3 starts fresh: its settings, keywords, servers, history and saved accounts live in their own folder, so the new
# defaults apply. The old "sol-sniper" folder is left as it was (nothing is read from or deleted in it).
SETTINGS_FOLDER = "terva"
OLD_SETTINGS_FOLDER = "da-biome-sniffer"  # before the TERVA name: copied over once, then left as it was
SETTINGS_DIR = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)) / SETTINGS_FOLDER
IN_TESTS = "qttest" in str(SETTINGS_DIR).lower()  # tests run in Qt test mode: never touch real apps


def move_old_settings(new_dir=SETTINGS_DIR):
    """First start as TERVA: bring settings, keywords, servers, history and accounts over from the old folder."""
    old_dir = new_dir.parent / OLD_SETTINGS_FOLDER
    if new_dir.exists() or not old_dir.is_dir():
        return False
    try:
        shutil.copytree(old_dir, new_dir, ignore=shutil.ignore_patterns("second-roblox"))
        return True
    except OSError:
        return False


move_old_settings()
SETTINGS_DIR.mkdir(parents=True, exist_ok=True)

# Called with the result of the biome check after each join (see MainWindow._watch_biome): the UI, the
# notification and the bot add themselves here. Kept empty in main.py so those parts stay separate.
BIOME_RESULT_CALLBACKS = []

def send_to_existing_instance(args):
    socket = QLocalSocket()
    socket.connectToServer(APP_NAME)
    if socket.waitForConnected(500):
        data = json.dumps({"argv": args}).encode("utf-8")
        socket.write(data)
        socket.flush()
        socket.waitForBytesWritten(500)
        socket.disconnectFromServer()
        return True
    return False

KEYWORDS_FILE = SETTINGS_DIR / "keywords.json"
SERVERS_FILE = SETTINGS_DIR / "servers.json"
CONFIG_FILE = SETTINGS_DIR / "sniper_config.ini"
SETTINGS_FILE = SETTINGS_DIR / "settings.json"
PRESENCE_PAUSED_FILE = SETTINGS_DIR / "presence_paused"  # exists while sniping is paused (for the presence helper)
PRESENCE_PUBLIC_FILE = SETTINGS_DIR / "presence_public.txt"  # public servers TERVA joined: Discord's Join button
DATA_FILE = SETTINGS_DIR / "currentKeyword.json"
LOGS_DIR = SETTINGS_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
log_filename = None  # this session's log file, named by setup_logging()
ACCOUNTS_DIR = SETTINGS_DIR / "accounts"
ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)

ROBLOX_COOKIES_PATH = Path(os.path.expanduser("~/AppData/Local/Roblox/LocalStorage/RobloxCookies.dat"))
ROBLOX_APPSTORAGE_PATH = Path(os.path.expanduser("~/AppData/Local/Roblox/LocalStorage/appStorage.json"))


# DISCORD_SVG lives in ui/components.py (the sidebar uses it too)
ROBLOX_SVG = b"""<?xml version="1.0" encoding="utf-8"?>
<svg version="1.1"
id="svg10" inkscape:version="0.92.3 (2405546, 2018-03-11)" sodipodi:docname="Roblox_2017_O_Icon_final_-_Red.svg" xmlns:cc="http://creativecommons.org/ns#" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" xmlns:svg="http://www.w3.org/2000/svg"
xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" x="0px" y="0px" viewBox="0 0 302.7 302.7"
style="enable-background:new 0 0 302.7 302.7;" xml:space="preserve">
<style type="text/css">
.st0{fill:#FFFFFF;}
</style>
<sodipodi:namedview  bordercolor="#666666" borderopacity="1" gridtolerance="10" guidetolerance="10" id="namedview12" inkscape:current-layer="svg10" inkscape:cx="151.36" inkscape:cy="151.36" inkscape:pageopacity="0" inkscape:pageshadow="2" inkscape:window-height="1017" inkscape:window-maximized="1" inkscape:window-width="1920" inkscape:window-x="-8" inkscape:window-y="-8" inkscape:zoom="2.6030655" objecttolerance="10" pagecolor="#ffffff" showgrid="false">
</sodipodi:namedview>
<path id="path20" inkscape:connector-curvature="0" class="st0" d="M120.5,271.7c-110.9-28.6-120-31-119.9-31.5
C0.7,239.6,62.1,0.5,62.2,0.4c0,0,54,13.8,119.9,30.8s120,30.8,120.1,30.8c0.2,0,0.2,0.4,0.1,0.9c-0.2,1.5-61.5,239.3-61.7,239.5
C240.6,302.5,186.5,288.7,120.5,271.7z M174.9,158c3.2-12.6,5.9-23.1,6-23.4c0.1-0.5-2.3-1.2-23.2-6.6c-12.8-3.3-23.5-5.9-23.6-5.8
c-0.3,0.3-12.1,46.6-12,46.7c0.2,0.2,46.7,12.2,46.8,12.1C168.9,180.9,171.6,170.6,174.9,158L174.9,158z"/>
</svg>
"""
GITHUB_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50" fill="#fff" viewBox="0 0 16 16">
    <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.22 2.2.82a7.65 7.65 0 0 1 2-.27c.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.19 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z"/>
</svg>"""
WEBSITE_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-globe-americas" viewBox="0 0 16 16">
  <path d="M8 0a8 8 0 1 0 0 16A8 8 0 0 0 8 0M2.04 4.326c.325 1.329 2.532 2.54 3.717 3.19.48.263.793.434.743.484q-.121.12-.242.234c-.416.396-.787.749-.758 1.266.035.634.618.824 1.214 1.017.577.188 1.168.38 1.286.983.082.417-.075.988-.22 1.52-.215.782-.406 1.48.22 1.48 1.5-.5 3.798-3.186 4-5 .138-1.243-2-2-3.5-2.5-.478-.16-.755.081-.99.284-.172.15-.322.279-.51.216-.445-.148-2.5-2-1.5-2.5.78-.39.952-.171 1.227.182.078.099.163.208.273.318.609.304.662-.132.723-.633.039-.322.081-.671.277-.867.434-.434 1.265-.791 2.028-1.12.712-.306 1.365-.587 1.579-.88A7 7 0 1 1 2.04 4.327Z"/>
</svg>"""
EDIT_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-pencil-square" viewBox="0 0 16 16">
  <path d="M15.502 1.94a.5.5 0 0 1 0 .706L14.459 3.69l-2-2L13.502.646a.5.5 0 0 1 .707 0l1.293 1.293zm-1.75 2.456-2-2L4.939 9.21a.5.5 0 0 0-.121.196l-.805 2.414a.25.25 0 0 0 .316.316l2.414-.805a.5.5 0 0 0 .196-.12l6.813-6.814z"/>
  <path fill-rule="evenodd" d="M1 13.5A1.5 1.5 0 0 0 2.5 15h11a1.5 1.5 0 0 0 1.5-1.5v-6a.5.5 0 0 0-1 0v6a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5v-11a.5.5 0 0 1 .5-.5H9a.5.5 0 0 0 0-1H2.5A1.5 1.5 0 0 0 1 2.5z"/>
</svg>"""
EYE_OPEN_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-eye-fill" viewBox="0 0 16 16">
  <path d="M10.5 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0"/>
  <path d="M0 8s3-5.5 8-5.5S16 8 16 8s-3 5.5-8 5.5S0 8 0 8m8 3.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7"/>
</svg>"""
EYE_CLOSED_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" class="bi bi-eye-slash-fill" viewBox="0 0 16 16">
  <path d="m10.79 12.912-1.614-1.615a3.5 3.5 0 0 1-4.474-4.474l-2.06-2.06C.938 6.278 0 8 0 8s3 5.5 8 5.5a7 7 0 0 0 2.79-.588M5.21 3.088A7 7 0 0 1 8 2.5c5 0 8 5.5 8 5.5s-.939 1.721-2.641 3.238l-2.062-2.062a3.5 3.5 0 0 0-4.474-4.474z"/>
  <path d="M5.525 7.646a2.5 2.5 0 0 0 2.829 2.829zm4.95.708-2.829-2.83a2.5 2.5 0 0 1 2.829 2.829zm3.171 6-12-12 .708-.708 12 12z"/>
</svg>"""


PRIVATE_SERVER_PATTERN = re.compile(r'https://www\.roblox\.com/games/(\d+)/.+\?privateserverlinkcode=([\w-]+)', re.IGNORECASE)
SHARE_CODE_PATTERN = re.compile(r'https?://(?:www\.)?roblox\.com/share(?:-links)?\?code=([a-z0-9_-]+)', re.IGNORECASE)
DEEPLINK_PATTERN = re.compile(r'https://www\.roblox\.com/games/start\?placeid=(\d+)(?:&launchdata=([^&]+))?', re.IGNORECASE)
URL_PATTERN = re.compile(r'(?:(?:https?|roblox)://[^\s<>"]+|www\.[^\s<>"]+\.[^\s<>"]+|(?:ro\.pro|ropro\.io|join-rbx\.vexsys\.site)/[^\s<>"]+)', re.IGNORECASE)
ROPRO_PATTERN = re.compile(r'https?://(?:www\.)?(?:ro\.pro|ropro\.io)/(?:join/)?([a-zA-Z0-9]+)', re.IGNORECASE)
REDIRECT_GAME_PATTERN = re.compile(r'launchdata=(\d+)/([a-f0-9\-]+)', re.IGNORECASE)
JOIN_RBX_PUBLIC_PATTERN = re.compile(r'https?://join-rbx\.vexsys\.site/public\?placeid=(\d+)&gameinstanceid=([A-Za-z0-9\-]+)', re.IGNORECASE)
JOIN_RBX_PRIVATE_SHARE_PATTERN = re.compile(r'https?://join-rbx\.vexsys\.site/private\?share_code=([A-Za-z0-9]+)', re.IGNORECASE)
JOIN_RBX_PRIVATE_SERVER_PATTERN = re.compile(r'https?://join-rbx\.vexsys\.site/private\?placeid=(\d+)&link_code=([A-Za-z0-9\-]+)', re.IGNORECASE)

CURRENT_VERSION = "0.4.3"
IS_BETA_VERSION = False
BETA_VERSION = "7.1"
IS_PRE_RELEASE = False
LOCKED_PRE_RELEASE = False
PRE_RELEASE_VERSION = 0
# raw version strings use the following format: 3.0.0-beta7-pre4, 3.0.0-beta7 or 3.0.0 depending on the version and whether its a pre release or not
# ^ also only used for version control
RAW_VERSION_STR = f"{CURRENT_VERSION}-beta{BETA_VERSION}-pre{PRE_RELEASE_VERSION}" if IS_BETA_VERSION and IS_PRE_RELEASE else (f"{CURRENT_VERSION}-beta{BETA_VERSION}" if IS_BETA_VERSION else CURRENT_VERSION)

SOL_SNIPER_SERVER_ID = "1271189425459826699"
def _bundled_json(name):
    # Shipped inside the EXE (builder/sniper.spec), so nothing is fetched from GitHub.
    try:
        with open(resource_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []

SNIPERMEOW_CHANNELS = _bundled_json("snipermeow_channels.json")

GLOBALMEOW_CHANNELS = _bundled_json("globalmeow_channels.json")


CONFIG_DATA = {
    "token": "",
    "glitchsniping": True,
    "dreamsniping": True,
    "cybersniping": True,
    "singularitysniping": True,
    "jestersniping": False,
    "voidcoinsniping": False,
    "minimize_other_windows": True,
    "auto_pause_sniper": True,
    "auto_resume_after_snipe": True,
    "snipe_ropro_links": True,
    "snipe_joinrbx_links": True,
    "snipe_roseal_links": True,
    "snipe_fishstrap_links": True,
    "ignore_messages_that_respond": False,
    "pause_duration": '120',
    "pause_duration_glitched": '120',
    "pause_duration_dreamspace": '120',
    "pause_duration_cyberspace": '120',
    "pause_duration_singularity": '120',
    "pause_duration_jester": '120',
    "pause_duration_void_coin": '120',
    "rinsniping": False,
    "pause_duration_rin": '120',
    "customcat_Lost_Forest": True,
    "customcat_Radiant_Forest": True,
    "pause_duration_lost_forest": '120',
    "pause_duration_radiant_forest": '120',
    "override_protocol_enabled": False,
    "override_protocol_path": "",
    "override_protocol_type": "",
    "override_protocol_version": "",
    "open_roblox": '-',
    "open_roblox_toggle": False,
    "stop_sniper": '[',
    "stop_sniper_toggle": False,
    "toggle_sniper": 'f4',
    "toggle_sniper_toggle": False,
    "loading_asset_skipper": 'f5',
    "loading_asset_skipper_toggle": False,
    "main_menu_skipper": 'f6',
    "main_menu_skipper_toggle": False,
    "toast_notifications": True,
    "stillbackground": False,
    "reduce_animations": False,
    "snipe_sound": True,  # play a sound when a snipe is found
    "notif_volume": 60,  # notification sound volume (%)
    "notif_duration": 8,  # seconds a notification stays on screen
    "notif_transparency": 0,  # notification card transparency (%) — 0 = default look, 100 = most see-through readable
    "notif_blur": 50,  # notification card backdrop blur (%) — 0 = off, 1-50 = standard blur, 51-100 = heavier frost
    "discord_presence": True,  # show "Playing TERVA" with your Sol's RNG biome on your Discord profile
    "dnd": False,  # Do Not Disturb: no notifications, no sound (sniping continues)
    "quiet_hours_enabled": False,  # quiet hours: notifications stay, sound is muted
    "quiet_start": "23:00",
    "quiet_end": "08:00",
    "biome_alerts": {},  # per biome: {"notify": bool, "sound": bool}
    "close_behavior": "",
    "account_order": [],  # saved accounts in your order (user ids)
    "account_notes": {},  # user id -> short note
    "snipe_account_id": "",  # several Roblox open: the account whose window takes the snipes (Accounts)
    "start_minimized": True,  # with Start with Windows: open in the tray
    "window_geometry": "",  # last window size/position (restored only if that spot is still on a screen)  # X button: "" = ask once, "tray" = keep sniping in the tray, "quit"
    "ui_appearance": 'Onyx',  # Onyx (black, the default) / Dark / Ash / Cozy / Light / Sync with Windows
    "ui_accent": 'Custom',  # one of ACCENTS, or "Custom"
    "ui_custom_accent": "#a77cf2",  # the colour picked with the rainbow circle
    "ui_gradient": False,  # gradients everywhere (background, glass, buttons); off = flat
    "ui_stars": False,  # stars and shooting stars on the background
    "ui_custom_wallpapers": [],  # pictures added with Custom (copies kept in the settings folder)
    "ui_wallpaper": "builtin:Violet Bloom",  # your own picture behind the panels (empty = the galaxy)  # Miscellaneous: turns off the moving galaxy and sliding effects
    "semi_transparent_background": True,
    "gradient_theme": True,
    "advanced_mode": True,  # no switch any more (4.13.0): RegEx patterns and a custom Roblox path are always available
    "dismissed_notices": {
        "handout_channel_warning": False,
        "handout_channel_warning_launch": False,
        "missing_maincord_warning": False,
        "locked_pre_release_warning": False
    },
    "auto_join_roblox": True,
    "auto_update": True,  # when the app opens, update to the newest release on GitHub first
    "roblox_login_links": True,  # check share links with the Roblox login saved on this PC (direct link: ~0.3 s faster)
    "auto_pick_roblox_version": True,
    "roblox_version_picked": False,  # you chose the Roblox version yourself (Settings or the setup card)
    "ui_font_family": 'Inter',  # one of UI_FONT_FAMILIES (bundled, Open Font License)
    "ui_font_size": 10,
    "ui_transparency": 63,
    "ui_blur": 10,  # how frosted the glass panels are over a picture (0 = sharp)
    "bait_strikes": {},  # Discord user ID -> strikes from your Strike as Bait votes
    "real_votes": {},  # Discord user ID -> how often you marked their snipes as real
    "blacklisted_discord_users": [],  # their messages are ignored by the sniper  # None = not set yet: follows the old Semi-Transparent setting
}

config = configparser.ConfigParser()
url_pattern = re.compile(r'https?://[^\s]+')
game_pattern = r"https:\/\/www\.roblox\.com\/games\/(\d+)\/[^?]+\?privateServerLinkCode=(\d+)"
share_pattern = r"https:\/\/www\.roblox\.com\/share(?:-links)?\?code=([a-f0-9]+)&type=([A-Za-z]+)"
timer_running = False
sniper_active = False
sniper_paused = False
pause_end_time = None
loading_asset_skipper_active = False
main_menu_skipper_active = False
restart_roblox_on_next_snipe = False

blockedUsers = []
processing_hotkey_assignment = False

executor = ThreadPoolExecutor(max_workers=4)
config_lock = Lock()

class UsernameFilter(logging.Filter):
    def __init__(self):
        super().__init__()
        self.username = getpass.getuser()
        self.username_lower = self.username.lower()
        self.username_capitalized = self.username.capitalize()
        self.username_upper = self.username.upper()
    
    def filter(self, record):
        if hasattr(record, 'msg') and isinstance(record.msg, str):
            original_msg = record.msg
            record.msg = original_msg.replace(self.username, '*' * len(self.username))
            record.msg = record.msg.replace(self.username_lower, '*' * len(self.username))
            record.msg = record.msg.replace(self.username_capitalized, '*' * len(self.username))
            record.msg = record.msg.replace(self.username_upper, '*' * len(self.username))
            
            pattern = re.compile(r'(\\Users\\|/Users/|\\user\\|/user/)' + re.escape(self.username) + r'(\\|/|$)')
            record.msg = pattern.sub(r'\1' + '*' * len(self.username) + r'\2', record.msg)
            pattern_lower = re.compile(r'(\\Users\\|/Users/|\\user\\|/user/)' + re.escape(self.username_lower) + r'(\\|/|$)')
            record.msg = pattern_lower.sub(r'\1' + '*' * len(self.username) + r'\2', record.msg)
        
        return True

def sanitize_text(text):
    if not isinstance(text, str):
        return text
    
    username = getpass.getuser()
    username_lower = username.lower()
    username_capitalized = username.capitalize()
    username_upper = username.upper()
    
    # replace all case variations of the username
    result = text.replace(username, '*' * len(username))
    result = result.replace(username_lower, '*' * len(username))
    result = result.replace(username_capitalized, '*' * len(username))
    result = result.replace(username_upper, '*' * len(username))
    
    # handle path patterns like C:\Users\username\ or /Users/username/
    pattern = re.compile(r'(\\Users\\|/Users/|\\user\\|/user/)' + re.escape(username) + r'(\\|/|$)')
    result = pattern.sub(r'\1' + '*' * len(username) + r'\2', result)
    pattern_lower = re.compile(r'(\\Users\\|/Users/|\\user\\|/user/)' + re.escape(username_lower) + r'(\\|/|$)')
    result = pattern_lower.sub(r'\1' + '*' * len(username) + r'\2', result)
    
    return result

class LogSignalEmitter(QThread):
    log_signal = pyqtSignal(str, str, str)
    
    def __init__(self):
        super().__init__()
        self.queue = Queue()
    
    def run(self):
        while True:
            try:
                timestamp, level, message = self.queue.get(timeout=0.1)
                self.log_signal.emit(timestamp, level, message)
            except:
                pass

log_emitter = LogSignalEmitter()

class GUILoggingHandler(logging.Handler):
    def emit(self, record):
        try:
            timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
            level = record.levelname
            message = record.getMessage()
            message = sanitize_text(message)
            log_emitter.queue.put((timestamp, level, message))
        except Exception:
            self.handleError(record)

def cleanup_old_logs():
    log_files = sorted(LOGS_DIR.glob("*.log"), key=os.path.getmtime, reverse=True)
    for log_file in log_files[6:]:
        try:
            log_file.unlink()
        except Exception as e:
            logging.error(f"Failed to delete old log file {log_file}: {e}")

def setup_logging():
    global log_filename
    log_filename = datetime.now().strftime("%m-%d-%Y %H-%M-%S.log")
    
    logging.root.handlers.clear()
    
    logging.basicConfig(
        level=logging.INFO,
        format=f'%(asctime)s - V{CURRENT_VERSION} - %(levelname)s - %(message)s',  # every line names the app version
        handlers=[
            logging.FileHandler(str(LOGS_DIR / log_filename), encoding="utf-8"),
            logging.StreamHandler(),
            GUILoggingHandler()
        ]
    )
    
    username_filter = UsernameFilter()
    for handler in logging.root.handlers:
        handler.addFilter(username_filter)
    install_crash_logging()
    cleanup_old_logs()


def install_crash_logging():
    """Every unexpected error, on any thread, goes into the log with its full traceback (bug reports need it)."""
    import traceback

    def on_error(kind, exc_type, exc, tb):
        logging.error(f"Unexpected error ({kind}): " + "".join(traceback.format_exception(exc_type, exc, tb)).rstrip())

    previous = sys.excepthook

    def main_hook(exc_type, exc, tb):
        on_error("main thread", exc_type, exc, tb)
        previous(exc_type, exc, tb)
    sys.excepthook = main_hook
    threading.excepthook = lambda a: on_error(f"thread {getattr(a.thread, 'name', '?')}", a.exc_type, a.exc_value,
                                              a.exc_traceback)


CLOCK_OFFSET = None  # this PC's clock minus Discord's, in seconds (measured at start; the log's snipe ages use it)


def measure_clock_offset():
    global CLOCK_OFFSET
    try:
        import email.utils
        asked = time.time()
        r = requests.head("https://discord.com/api/v9/gateway", timeout=5)
        now = (asked + time.time()) / 2
        CLOCK_OFFSET = now - email.utils.parsedate_to_datetime(r.headers["Date"]).timestamp() - 0.5  # Date: whole s
    except Exception as e:
        logging.info(f"Clock check: couldn't reach Discord ({type(e).__name__})")
    return CLOCK_OFFSET


KNOWN_ROBLOX_TOOLS = ("bloxstrap", "fishstrap", "froststrap", "voidstrap", "lunastrap", "potassium", "solara", "wave",
                      "xeno", "velocity", "swift", "awp", "synapse", "seliware", "zenith", "codex", "delta", "macsploit",
                      "krnl", "fluxus", "multiroblox", "roblox account manager")


def running_roblox_tools():
    """Names (only) of Roblox-related programs that are open: launchers and tools that change how Roblox runs."""
    found = set()
    for p in psutil.process_iter(["name"]):
        name = (p.info.get("name") or "")
        if any(name.lower().startswith(t) for t in KNOWN_ROBLOX_TOOLS):
            found.add(name)
    return sorted(found)




RETIRED_SERVERS = ("1369649706468376707",)  # 4.13.1: links only come from maincord's 2 channels
REMOVED_SETTINGS = ("webhook_url", "webhook_ping_id", "webhook_ping_type", "bot_token", "bot_channel_id", "ws_token",
                    "hide_from_board", "only_join_sols_links", "roblox_helper_login", "bloxlink_key",
                    "close_roblox_before_joining", "leave_game_before_joining", "fast_join")

PAGES = ("Home", "History", "Keywords", "Servers", "Accounts", "Settings", "About")  # sidebar order = page index
DESIGN_VERSION = 3
DESIGN_MIGRATIONS = (  # (design version, setting, old default, new default)
    (2, "ui_font_family", "DM Sans", "Segoe UI Variable"),
    (2, "ui_wallpaper", "builtin:Twilight Lake", "solid"),
    (3, "ui_font_family", "Segoe UI Variable", "Inter"),
)

def migrate_design_settings(loaded):
    """Redesigns (v2, v3): a setting still on the old default gets the new default; anything you picked yourself stays.
    The settings file is copied to settings.json.bak first. Each step runs once."""
    version = loaded.get("design_version", 1)
    if version >= DESIGN_VERSION:
        return
    try:
        shutil.copy2(SETTINGS_FILE, SETTINGS_FILE.with_suffix(".json.bak"))
    except OSError as e:
        logging.warning(f"Couldn't back up settings before the redesign migration ({type(e).__name__})")
    for step, key, old, new in DESIGN_MIGRATIONS:
        if step > version and loaded.get(key, old) == old and CONFIG_DATA.get(key, old) == old:
            CONFIG_DATA[key] = new
            loaded = dict(loaded, **{key: new})  # a later step sees this step's result
    CONFIG_DATA["design_version"] = DESIGN_VERSION
    logging.info("Settings moved to the redesign defaults (your own choices kept)")

CONFIG_RESET_VERSION = "4.9.0"  # opening this version (or newer) once resets setups to the shipped defaults
# Never shipped as a default, and kept when an update resets someone's setup (builder/make_defaults.py has the same list)
PERSONAL_SETTINGS = {"token", "sniper_account_id", "bait_strikes", "blacklisted_discord_users", "account_notes",
                     "account_order", "snipe_account_id", "window_geometry", "dismissed_notices", "ui_custom_wallpapers", "real_votes",
                     "last_seen_version", "override_protocol_enabled", "override_protocol_path", "override_protocol_type",
                     "override_protocol_version", "config_reset_version"}


def _shipped(name):
    """A defaults file bundled with the app (defaults/<name>), or None."""
    for base in (resource_path("defaults"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "defaults")):
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return path
    return None


def apply_shipped_defaults():
    """New installs start with the shipped setup. Existing setups from before CONFIG_RESET_VERSION are reset to it once
    (the big 4.9 update): old files are kept in a before-<version> folder first; the token, Roblox accounts, chosen
    Roblox version and history are kept as they are."""
    settings_path = _shipped("settings.json")
    if not settings_path:
        return
    old = {}
    if SETTINGS_FILE.exists():
        try:
            old = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("config_reset_version") == CONFIG_RESET_VERSION:
            return  # already on this setup: the user's own changes since then stay
        backup = SETTINGS_DIR / f"before-{CONFIG_RESET_VERSION}"
        backup.mkdir(exist_ok=True)
        for f in (SETTINGS_FILE, KEYWORDS_FILE, SERVERS_FILE):
            if f.exists():
                shutil.copy2(f, backup / f.name)
        logging.info(f"Big update: your old settings, keywords and servers were saved in {backup.name} and reset")
    try:
        with open(settings_path, encoding="utf-8") as f:
            fresh = {k: v for k, v in json.load(f).items() if k not in PERSONAL_SETTINGS}
        fresh.update({k: v for k, v in old.items() if k in PERSONAL_SETTINGS})
        fresh["config_reset_version"] = CONFIG_RESET_VERSION
        SETTINGS_FILE.write_text(json.dumps(fresh, indent=4), encoding="utf-8")
        for target in (KEYWORDS_FILE, SERVERS_FILE):
            shipped = _shipped(target.name)
            if shipped:
                shutil.copy2(shipped, target)
    except (OSError, ValueError) as e:
        logging.error(f"Couldn't apply the default setup ({type(e).__name__})")


def saved_roblox_version_name():
    kind = CONFIG_DATA.get("override_protocol_type")
    path = CONFIG_DATA.get("override_protocol_path") or ""
    return ("Roblox for Windows (Microsoft Store)" if kind == "store" else Path(path).stem.title()
            if kind == "bootstrapper" else f"Web Version ({CONFIG_DATA.get('override_protocol_version', '')})")


def roblox_version_picked():
    """You picked the Roblox version yourself (one saved automatically doesn't count): the setup card keeps offering
    the choice until then, so you know you can pick."""
    return bool(CONFIG_DATA.get("roblox_version_picked")) and roblox_version_chosen()


def roblox_version_chosen():
    """A Roblox version (web Roblox, a bootstrapper or the Store app) is saved and still installed (snipes can join)."""
    path = CONFIG_DATA.get("override_protocol_path")
    if not (CONFIG_DATA.get("override_protocol_enabled") and path):
        return False
    if CONFIG_DATA.get("override_protocol_type") == "store":  # saved as the app's package name, not a file
        return (Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / path).is_dir()
    return os.path.exists(path)


SETUP_AGAIN = "4.13.1"  # bump to ask every user for their Discord token and Roblox version again


def load_settings():
    global CONFIG_DATA
    apply_shipped_defaults()
    
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                loaded_data = json.load(f)
                CONFIG_DATA.update(loaded_data)
                for key in REMOVED_SETTINGS:  # gone features; dropped so the next save removes them from the file
                    CONFIG_DATA.pop(key, None)
                CONFIG_DATA["gradient_theme"] = True  # the Gradient Theme switch was removed: everyone gets the gradient look
                CONFIG_DATA["advanced_mode"] = True  # 4.13.0: the switch is gone; RegEx and a custom Roblox path are always there
                migrate_design_settings(loaded_data)
                if loaded_data.get("setup_again") != SETUP_AGAIN:
                    # 4.13.1: everyone adds their Discord token and picks their Roblox version once more, on the new
                    # setup steps (asked for by the owner). Nothing else is touched.
                    CONFIG_DATA["token"] = ""
                    CONFIG_DATA.update(override_protocol_enabled=False, override_protocol_path="",
                                       override_protocol_type="", override_protocol_version="", setup_again=SETUP_AGAIN,
                                       roblox_links_checked=False)
                    logging.info("New version: asking for the Discord token and the Roblox version again")
                    save_settings()
            logging.info("Settings loaded from settings.json")
        except Exception as e:
            logging.error(f"Failed to load settings.json: {e}")
    elif CONFIG_FILE.exists():
        if prompt_import_legacy_settings():
            convert_legacy_settings()
        else:
            save_settings()
    else:
        save_settings()
    if CONFIG_DATA.get("setup_again") != SETUP_AGAIN:  # new installs and imports start with the current setup
        CONFIG_DATA["setup_again"], CONFIG_DATA["roblox_links_checked"] = SETUP_AGAIN, True

    if KEYWORDS_FILE.exists():
        try:
            with open(KEYWORDS_FILE, 'r', encoding='utf-8') as f:
                keywords_data = json.load(f)
                custom_categories = keywords_data.get("custom_categories", [])
                for category in custom_categories:
                    setting_name = f"customcat_{category.replace(' ', '_')}"
                    if setting_name not in CONFIG_DATA:
                        CONFIG_DATA[setting_name] = False
        except:
            pass
    
    if platform.system() != "Windows":
        CONFIG_DATA["override_protocol_enabled"] = False
        CONFIG_DATA["override_protocol_path"] = ""
        CONFIG_DATA["override_protocol_type"] = ""
        CONFIG_DATA["override_protocol_version"] = ""

def prompt_import_legacy_settings():
    msg = QMessageBox()
    msg.setWindowTitle("Import Legacy Settings")
    msg.setText("Legacy settings file found. Would you like to import your settings from the old system?")
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    msg.setIcon(QMessageBox.Icon.Question)
    return msg.exec() == QMessageBox.StandardButton.Yes

def convert_legacy_settings():
    global CONFIG_DATA
    try:
        config_legacy = configparser.ConfigParser()
        config_legacy.read(CONFIG_FILE)
        
        if 'sniping' in config_legacy:
            CONFIG_DATA['token'] = config_legacy['sniping'].get('token', '')
            CONFIG_DATA['glitchsniping'] = config_legacy['sniping'].get('glitchsniping', 'False') == 'True'
            CONFIG_DATA['dreamsniping'] = config_legacy['sniping'].get('dreamsniping', 'False') == 'True'
            CONFIG_DATA['cybersniping'] = config_legacy['sniping'].get('cybersniping', 'False') == 'True'
            CONFIG_DATA['jestersniping'] = config_legacy['sniping'].get('jestersniping', 'False') == 'True'
            CONFIG_DATA['voidcoinsniping'] = config_legacy['sniping'].get('voidCoinsniping', 'False') == 'True'
            CONFIG_DATA['minimize_other_windows'] = config_legacy['sniping'].get('minimize_other_windows', 'False') == 'True'
            CONFIG_DATA['auto_pause_sniper'] = config_legacy['sniping'].get('auto_pause_sniper', 'True') == 'True'
            CONFIG_DATA['snipe_ropro_links'] = config_legacy['sniping'].get('snipe_ropro_links', 'True') == 'True'
            CONFIG_DATA['pause_duration'] = int(config_legacy['sniping'].get('pause_duration', 120))
            
            if platform.system() == "Windows":
                CONFIG_DATA['override_protocol_enabled'] = config_legacy['sniping'].get('override_protocol_enabled', 'False') == 'True'
                CONFIG_DATA['override_protocol_path'] = config_legacy['sniping'].get('override_protocol_path', '')
                CONFIG_DATA['override_protocol_type'] = config_legacy['sniping'].get('override_protocol_type', '')
            
            custom_categories = []
            for key in config_legacy['sniping']:
                if key.startswith('customcat_'):
                    if config_legacy['sniping'].get(key) in ['True', 'False']:
                        category_name = key.replace('customcat_', '').replace('_', ' ')
                        is_enabled = config_legacy['sniping'].get(key) == 'True'
                        custom_categories.append(category_name)
                        CONFIG_DATA[key] = is_enabled
        
        if 'Hotkeys' in config_legacy:
            CONFIG_DATA['open_roblox_toggle'] = config_legacy['Hotkeys'].get('open_roblox_toggle', 'True') == 'True'
            CONFIG_DATA['open_roblox'] = config_legacy['Hotkeys'].get('open_roblox', '-')
            CONFIG_DATA['stop_sniper_toggle'] = config_legacy['Hotkeys'].get('stop_sniper_toggle', 'True') == 'True'
            CONFIG_DATA['stop_sniper'] = config_legacy['Hotkeys'].get('stop_sniper', '[')
            CONFIG_DATA['toggle_sniper_toggle'] = config_legacy['Hotkeys'].get('toggle_sniper_toggle', 'True') == 'True'
            CONFIG_DATA['toggle_sniper'] = config_legacy['Hotkeys'].get('toggle_sniper', 'f4')
            CONFIG_DATA['loading_asset_skipper_toggle'] = config_legacy['Hotkeys'].get('loading_asset_skipper_toggle', 'False') == 'True'
            CONFIG_DATA['loading_asset_skipper'] = config_legacy['Hotkeys'].get('loading_asset_skipper', 'f5')
            CONFIG_DATA['main_menu_skipper_toggle'] = config_legacy['Hotkeys'].get('main_menu_skipper_toggle', 'False') == 'True'
            CONFIG_DATA['main_menu_skipper'] = config_legacy['Hotkeys'].get('main_menu_skipper', 'f6')
        
        if 'Settings' in config_legacy:
            CONFIG_DATA['toast_notifications'] = config_legacy['Settings'].get('toast_notifications', 'True') == 'True'
            CONFIG_DATA['stillbackground'] = config_legacy['Settings'].get('stillbackground', 'False') == 'True'
            CONFIG_DATA['semi_transparent_background'] = config_legacy['Settings'].get('semi_transparent_background', 'False') == 'True'
            CONFIG_DATA['gradient_theme'] = config_legacy['Settings'].get('gradient_theme', 'False') == 'True'
            CONFIG_DATA['advanced_mode'] = config_legacy['Settings'].get('advanced_mode', 'False') == 'True'
        
        save_settings()
        logging.info("Successfully migrated legacy settings and saved them to settings.json")
    except Exception as e:
        logging.error(f"Failed to convert legacy settings: {e}")

def save_settings():
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(CONFIG_DATA, f, indent=4)
        logging.info("Settings saved to settings.json")
    except Exception as e:
        logging.error(f"Failed to save settings: {e}")

def get_config(key, default=None):
    return CONFIG_DATA.get(key, default)

# Default keywords for new installs (Ervi's tuned list).
DEFAULT_KEYWORDS_DATA = {
    "keywords": {
        "Glitched": [
            "glitch",
            "glig",
            "404",
            "4o4",
            "glitched",
            "gli"
        ],
        "Dreamspace": [
            "dream",
            "dreamspace"
        ],
        "Cyberspace": [
            "cyber",
            "cyberspace"
        ],
        "Singularity": [
            "singul",
            "singularity",
            "singu",
            "sing"
        ],
        "Jester": [
            "jest",
            "obi"
        ],
        "Void Coin": [
            "void",
            "viod"
        ],
        "Rin": [
            "rin"
        ],
        "Lost Forest": [
            "lost",
            "lost forest",
            "lost florest"
        ],
        "Radiant Forest": [
            "radiant",
            "radient",
            "radiant forest",
            "radiant florest"
        ]
    },
    "blacklist": {
        "Global": [
            "pls",
            "hope",
            "summon"
        ],
        "Glitched": [],
        "Dreamspace": [],
        "Cyberspace": [],
        "Singularity": [
            "starfall",
            "star fall"
        ],
        "Jester": [],
        "Void Coin": [],
        "Rin": []
    },
    "regex": {
        "Glitched": {
            "pattern": "\\bg.{0,2}l.{0,2}(?:i.{0,2}t|t.{0,2}i).{0,2}c.{0,2}h[ed]*(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Dreamspace": {
            "pattern": "d.{0,2}r.{0,2}e{1,3}.{0,2}a.{0,2}m.{0,4}(?:space|scape|spce|scpae|s.?p.?a.?c.?e)(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Cyberspace": {
            "pattern": "c.{0,2}y.{0,2}b{1,3}.{0,2}e.{0,2}r.{0,4}(?:space|scape|spce|scpae|s.?p.?a.?c.?e)(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Singularity": {
            "pattern": "s.{0,2}i.{0,2}n.{0,2}g.{0,2}u.{0,2}l.{0,2}a.{0,2}r.{0,2}i.{0,2}t.{0,2}y(?:\\s*biome)?(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Jester": {
            "pattern": "j.{0,2}e.{0,2}s.{0,2}t.{0,2}e.{0,2}r(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Void Coin": {
            "pattern": "v.{0,2}o.{0,2}i.{0,2}d.{0,2}c.{0,2}o.{0,2}i.{0,2}n(?=\\W|$)",
            "flags": [
                "i"
            ]
        },
        "Lost Forest": {
            "pattern": "\\blost\\b(?:\\W+\\w+){0,2}?\\W+fore?st",
            "flags": [
                "i"
            ]
        }
    },
    "end_words": [
        "gone",
        "ended",
        "end",
        "over",
        "dead",
        "off",
        "rip",
        "done"
    ],
    "custom_categories": [
        "Lost Forest",
        "Radiant Forest"
    ]
}

DEFAULT_END_WORDS = DEFAULT_KEYWORDS_DATA["end_words"]
# "ends in 5 min", "till the end", "over here": the biome is still on, so these don't count as ended.
_LIVE_END_PHRASE = re.compile(r"\b(?:ends?|ending|over)\s+(?:in|at|soon|around|by)\b|\b(?:till?|until|before|to)\s+(?:the\s+)?end\b"
                              r"|\bover\s+(?:here|there)\b")


def says_ended(text, words):
    """True when the message says the biome is over ("gone", "ended"...): whole words only, live phrases ignored."""
    text = _LIVE_END_PHRASE.sub(" ", text or "")
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])", text) for w in words if w.strip())


# Priority and display order: the first matching biome wins. Biomes not listed (your own) come after, in their order.
BIOME_ORDER = ("Glitched", "Dreamspace", "Cyberspace", "Singularity", "Radiant Forest", "Lost Forest", "Star Fall",
               "Starfall", "Hell", "Jester", "Void Coin", "Rin")


def in_biome_order(names):
    return sorted(names, key=lambda n: BIOME_ORDER.index(n) if n in BIOME_ORDER else len(BIOME_ORDER))

def default_keywords_data():
    return json.loads(json.dumps(DEFAULT_KEYWORDS_DATA))  # fresh copy

DEFAULT_FONT_SIZE = 10
UI_FONT_SCALE = 1.0  # set once at startup from ui_font_size; a new size applies after restart

def _type_step(px):
    # One type scale: titles 16, body 14, then 13 / 12 / 11 (the old styles used 15-22px all over).
    return 16.0 if px >= 17 else 14.0 if px >= 15 else px

def scale_font_sizes(css, scale):
    # Every widget's stylesheet hard-codes "font-size: Npx", so the chosen size scales those.
    if not css:
        return css
    return re.sub(r'font-size:\s*(\d+(?:\.\d+)?)px',
                  lambda m: f"font-size: {max(6, round(_type_step(float(m.group(1))) * scale))}px", css)

_original_set_style_sheet = QWidget.setStyleSheet

_CSS_COLOR = r'(#[0-9a-fA-F]{6}(?![0-9a-fA-F])|#[0-9a-fA-F]{3}(?![0-9a-fA-F])|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*(?:,\s*[\d.]+\s*)?\))'

def _neutral_grey(color):
    # Grey level (0-255) of a visible neutral dark grey, else None (pink, white, black, transparent stay as they are).
    if color.startswith('#'):
        h = color[1:] if len(color) == 7 else ''.join(ch * 2 for ch in color[1:])
        r, g, b, a = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0
    else:
        nums = [float(n) for n in re.findall(r'[\d.]+', color)]
        r, g, b = nums[:3]
        a = nums[3] if len(nums) > 3 else 1.0
        a = a / 255 if a > 1 else a
    if a < 0.15 or max(r, g, b) - min(r, g, b) > 10:
        return None
    v = (r + g + b) / 3
    return v if 18 <= v <= 100 else None

def glass_css(css):
    # The old flat dark greys become glass: fill depth follows the menu opacity, borders become light rims.
    if not css:
        return css
    op = (100 - ui_transparency()) / 100
    t = theme()
    glass, deep = t["glass"], _mix(t["glass"], (0, 0, 0), 0.0 if t["light"] else 0.15)
    edge = (0, 0, 0) if t["light"] else t["tint"]

    def fill(m):
        v = _neutral_grey(m.group(2))
        if v is None:
            return m.group(0)
        if v <= 40:
            color = f"rgba({deep[0]}, {deep[1]}, {deep[2]}, {round(255 * (0.10 + 0.50 * op))})"  # deep glass (bars, wells)
        elif v <= 52:
            color = f"rgba({glass[0]}, {glass[1]}, {glass[2]}, {round(255 * (0.12 + 0.42 * op))})"  # inputs and lists
        else:  # see-through secondary buttons
            color = f"rgba({edge[0]}, {edge[1]}, {edge[2]}, {round(255 * min(0.30, 0.07 + (v - 52) / 320) * (0.6 if t['light'] else 1))})"
        return m.group(1) + color

    def rim(m):
        v = _neutral_grey(m.group(2))
        strength = min(0.34, 0.12 + max(0, v - 40) / 400) * (0.6 if t["light"] else 1) if v is not None else 0
        return m.group(0) if v is None else m.group(1) + f"rgba({edge[0]}, {edge[1]}, {edge[2]}, {round(255 * strength)})"

    css = re.sub(r'(background(?:-color)?\s*:\s*)' + _CSS_COLOR, fill, css)
    return re.sub(r'((?:border(?:-(?:top|bottom|left|right))?(?:-color)?|gridline-color)\s*:[^;{}]*?)' + _CSS_COLOR, rim, css)

def _set_scaled_style_sheet(widget, css):
    if widget.property("_ds"):  # design-system widget (ui/): its CSS already comes from the theme tokens
        _original_set_style_sheet(widget, css)
        return
    widget.setProperty("_base_css", css or "")  # unscaled original, so the size can be changed again later
    themed_css = full_css(scale_font_sizes(css, UI_FONT_SCALE))
    if themed_css != widget.styleSheet():  # unchanged (e.g. "transparent" scroll areas): no costly re-polish
        _original_set_style_sheet(widget, themed_css)

QWidget.setStyleSheet = _set_scaled_style_sheet

def refresh_ui_fonts():
    # Apply the chosen font and size right away: styled widgets only pick up a new font when re-styled.
    global UI_FONT_SCALE
    UI_FONT_SCALE = ui_font_size() / DEFAULT_FONT_SIZE
    app = QApplication.instance()
    apply_ui_font(app)
    for widget in app.allWidgets():
        base_css = widget.property("_base_css")
        # old widgets re-coloured for the theme; the old pre-redesign pages that are never shown are skipped
        if base_css is not None and not widget.property("_ds") and (widget.window().isVisible() or widget.isWindow()):
            widget.setStyleSheet(base_css)
    DS.restyle_all(app)
    rescale_fixed_sizes(app, ui_metric_scale())
    for widget in app.topLevelWidgets():
        if hasattr(widget, "_sync_nav_pill") and hasattr(widget, "nav_pill"):
            QTimer.singleShot(0, lambda w=widget: w._sync_nav_pill(False))

def ui_font_size():
    try:
        return min(24, max(7, int(CONFIG_DATA.get("ui_font_size", DEFAULT_FONT_SIZE))))
    except (TypeError, ValueError):
        return DEFAULT_FONT_SIZE

# The 6 UI fonts shipped inside the EXE (builder/fonts, Open Font License), so every PC shows them the same.
UI_FONT_FAMILIES = ("Inter", "Segoe UI Variable", "DM Sans", "Geist", "Plus Jakarta Sans", "Manrope", "Outfit",
                    "Cascadia Mono", "Consolas")  # the last two are Windows' own monospace fonts (tiling look)

def load_bundled_fonts():
    folder = resource_path("fonts")
    if not os.path.isdir(folder):
        return
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(".ttf") and QFontDatabase.addApplicationFont(os.path.join(folder, name)) == -1:
            logging.error(f"Could not load bundled font {name}")

class FontPicker(QComboBox):
    """Font dropdown limited to the bundled UI fonts, each shown in its own typeface."""
    currentFontChanged = pyqtSignal(QFont)

    def __init__(self, saved_family, parent=None):
        super().__init__(parent)
        families = list(UI_FONT_FAMILIES)
        if saved_family and saved_family not in families:
            families.append(saved_family)  # a font saved before the redesign stays selectable until you change it
        for family in families:
            self.addItem(family)
            self.setItemData(self.count() - 1, QFont(family, 11), Qt.ItemDataRole.FontRole)
        self.setCurrentFont(QFont(saved_family or UI_FONT_FAMILIES[0]))
        self.currentIndexChanged.connect(lambda _: self.currentFontChanged.emit(self.currentFont()))

    def currentFont(self):
        return QFont(self.currentText())

    def setCurrentFont(self, font):
        index = self.findText(font.family())
        self.setCurrentIndex(index if index >= 0 else 0)

def apply_ui_font(app):
    font = app.font()
    family = CONFIG_DATA.get("ui_font_family")
    if family == "Segoe UI Variable":
        family = DS.font_family(14)  # its "Text" optical size (Segoe UI on Windows 10)
    if family:
        font.setFamily(family)
    font.setPointSize(ui_font_size())
    app.setFont(font)

PING_ID_PATTERN = re.compile(r'^\d{15,21}$')

# Built-in shared feed: every user's snipes go to this channel and ping this role (hidden from the UI).
BUILTIN_CHANNEL_ID = "1578016268546613309"
BUILTIN_PING_ROLE_ID = "1578017812792746115"

def builtin_bot_user_id():
    """The snipe bot's own Discord user id, so the sniper never snipes the bot's own posts (e.g. its edit alerts)."""
    try:
        part = builtin_bot_token().split(".")[0]
        return base64.b64decode(part + "=" * (-len(part) % 4)).decode("ascii") or None
    except (ValueError, UnicodeDecodeError):
        return None


def builtin_bot_token():
    # shortcut: the token ships inside the EXE (builder/bot_token.txt) and anyone who unpacks the EXE can read it;
    # if it leaks, reset it in the Developer Portal and rebuild. Upgrade: run the bot only on the owner's PC.
    try:
        return Path(resource_path("bot_token.txt")).read_text(encoding="utf-8").strip()
    except OSError:
        return ""

OWN_BOT_ID = builtin_bot_user_id()

# (emoji, embed color) per category; custom categories fall back to "default".
WEBHOOK_STYLES = {
    "Glitched": ("👾", 0x3ddc84),
    "Dreamspace": ("🌸", 0xff69b4),
    "Cyberspace": ("💻", 0x2f6bff),
    "Singularity": ("🪐", 0xf07c00),
    "Jester": ("🎭", 0x8e24aa),
    "Void Coin": ("🪙", 0x6a1b9a),
    "Rin": ("🦊", 0xff6ec7),
    "default": ("🔔", 0x8a4caf),
}

def _webhook_ping(ping=None):
    # Returns (content, allowed_mentions) for (ping_id, ping_type), default the saved settings; no ping if unset/invalid.
    ping_id, ping_type = ping or (BUILTIN_PING_ROLE_ID, "Role")
    ping_id = str(ping_id or "").strip()
    if not PING_ID_PATTERN.match(ping_id):
        return "", {"parse": []}
    if ping_type == "User":
        return f"<@{ping_id}>", {"parse": [], "users": [ping_id]}
    return f"<@&{ping_id}>", {"parse": [], "roles": [ping_id]}

BIOME_ICONS_DIR = SETTINGS_DIR / "biome_icons"
BIOME_ICONS_DIR.mkdir(parents=True, exist_ok=True)

def _biome_icon_path(category):
    # e.g. biome_icons/singularity.png, biome_icons/void_coin.png: your own folder first, then the icons built into the app
    if not category:
        return None
    name = f"{str(category).lower().replace(' ', '_')}.png"
    for path in (BIOME_ICONS_DIR / name, Path(resource_path("biome_icons")) / name):
        if path.is_file():
            return path
    return None

HOSTED_ICONS = "https://raw.githubusercontent.com/phuc05569/terva/biome-icons/"


def hosted_icon_url(path):
    """The GitHub link of a built-in biome icon (the biome-icons branch holds builder/biome_icons), else None:
    your own icons in the biome_icons folder are uploaded with the post instead."""
    if not path:
        return None
    path = Path(path)
    return HOSTED_ICONS + path.name if path.parent == Path(resource_path("biome_icons")) else None

def _no_backticks(text):
    return str(text or "").replace("`", "ˋ")  # keeps code formatting from breaking

def build_snipe_embed(category, keyword, join_url=None, original_text="", author_name=None,
                      author_icon=None, jump_url=None, message_id=None, created_at=None, thumbnail_url=None):
    emoji, color = WEBHOOK_STYLES.get(category, WEBHOOK_STYLES["default"])
    created_at = created_at or datetime.now().astimezone()
    lines = [f"### {emoji} {str(category or 'Unknown').upper()} Detected — <t:{int(created_at.timestamp())}:R>"]
    if join_url and join_url.startswith(("https://", "http://")):
        lines.append(f"> ### [🔗 Click to Join Server 🔗]({join_url})")
    fields = [{"name": "🔎 Keyword", "value": f"`{_no_backticks(keyword or 'Unknown')[:1000]}`", "inline": True}]
    if jump_url:
        fields.append({"name": "📌 Original Message Link", "value": jump_url, "inline": True})
    if original_text:
        fields.append({"name": "📝 Original Message", "value": f"```\n{_no_backticks(original_text)[:1000]}\n```", "inline": False})
    embed = {"description": "\n".join(lines), "color": color, "fields": fields,
             "timestamp": created_at.isoformat()}
    if author_name:
        embed["author"] = {"name": author_name[:256], **({"icon_url": author_icon} if author_icon else {})}
    if thumbnail_url:
        embed["thumbnail"] = {"url": thumbnail_url}
    if message_id:
        embed["footer"] = {"text": f"ID: {message_id}"}
    return embed

def send_snipe_alert(category, keyword, join_url=None, original_text="", message=None, embeds=None,
                       guild_id=None, channel_id=None, message_id=None):
    # Returns the remembered snipe (used for edit/delete alerts and Real/Bait votes), even without a webhook.
    author_name = author_icon = created_at = author_id = author_username = None
    jump_url = f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}" if guild_id and channel_id and message_id else None
    if message is not None:
        try:
            author = message.author
            author_id, author_username = author.id, author.name
            author_name = f"{author.display_name} (@{author.name})" if author.display_name != author.name else f"@{author.name}"
            author_icon = str(author.display_avatar.url)
            created_at = message.created_at
            jump_url = message.jump_url
        except Exception as e:
            logging.warning(f"Snipe webhook: could not read message details ({type(e).__name__})")
    # Remember the poster's own text (not embed text) so a later edit can be compared with it.
    raw_content = getattr(message, "content", None) if message is not None else None
    info = remember_snipe(message_id, category, raw_content if raw_content is not None else original_text,
                          jump_url, author_id, author_username)
    if info is not None:
        info["join_url"] = join_url  # History: Rejoin and Copy link
    if not SNIPE_BOT.is_ready():
        return info
    # Thumbnail: your icon in biome_icons/ (or the built-in one), else the source message's own embed thumbnail.
    icon_path = _biome_icon_path(category)
    thumbnail_url = None if icon_path else next((e.get("thumbnail", {}).get("url") for e in (embeds or [])
                                                 if isinstance(e, dict) and e.get("thumbnail", {}).get("url")), None)
    embed = build_snipe_embed(category, keyword, join_url, original_text, author_name, author_icon,
                              jump_url, message_id, created_at, thumbnail_url)
    if author_id:  # how often this poster's snipes were voted real or bait, to judge the new one
        embed = vote_fields(embed, message_id, str(author_id))

    def remember_bot_message(message_id, error):
        if info and message_id:
            info["bot_message_id"] = message_id  # edit/delete alerts reply to this
            info.setdefault("t_posted", time.time())  # History timeline: when the bot posted it
            save_snipe_history()
            previous = duplicate_of
            if previous:
                post_alert_reply(info, build_duplicate_embed(previous), "Duplicate URL alert",
                                 once_key=alert_key("Duplicate", info))
    duplicate_of = earlier_post_by_someone_else(join_url, info.get("author_id"), info.get("message_id")) if info else None
    if info:
        info["keyword"], info["duplicate"] = keyword, bool(duplicate_of)
        save_snipe_history()
    SNIPE_BOT.post(embed, image_path=icon_path, vote_snipe_id=info["message_id"] if info else None,
                   label="Snipe", on_sent=remember_bot_message,
                   once_key=alert_key("", info) if info else None)
    return info

_notification_sound = None

def notification_sound():
    """The app's one notification sound (assets/notify.mp3, the supplied file unchanged), loaded on first use."""
    global _notification_sound
    if _notification_sound is None:
        path = resource_path("notify.mp3")
        if not os.path.isfile(path):  # running from source: the file lives in assets/
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "notify.mp3")
        _notification_sound = SoundPlayer(path, CONFIG_DATA.get("notif_volume", 60))
    return _notification_sound

def play_alert_sound():
    """Your notification sound where Windows would ding (a warning or error pop-up); silent in DND or quiet hours."""
    if CONFIG_DATA.get("dnd") or (CONFIG_DATA.get("quiet_hours_enabled")
                                   and in_quiet_hours(CONFIG_DATA.get("quiet_start"), CONFIG_DATA.get("quiet_end"))):
        return
    notification_sound().play()

_components.ALERT_SOUND = play_alert_sound

def play_snipe_sound():
    # The notification sound when a snipe is found (Miscellaneous -> Sound on Snipe). Never blocks the caller.
    if not CONFIG_DATA.get("snipe_sound", True):
        return
    notification_sound().play()

# Recent snipes by source message ID, for edit/delete alerts and Real/Bait votes (last 200, kept across restarts).
SNIPE_HISTORY = {}
SNIPE_HISTORY_LIMIT = 1000  # ~1 KB each; raising it never deletes anything
SNIPE_HISTORY_FILE = SETTINGS_DIR / "snipe_history.json"
SNIPE_HISTORY_VERSION = [0]  # bumped on every change, so the History page knows when to refresh

def save_snipe_history():
    SNIPE_HISTORY_VERSION[0] += 1
    try:
        data = [dict(info, detected_at=info["detected_at"].isoformat(), voted=sorted(info.get("voted", set())))
                for info in SNIPE_HISTORY.values()]
        SNIPE_HISTORY_FILE.write_text(json.dumps(data), encoding="utf-8")
    except Exception as e:
        logging.warning(f"Couldn't save snipe history ({type(e).__name__})")

HISTORY_CSV_COLUMNS = ("time", "biome", "keyword", "poster", "joined", "join_seconds", "vote", "duplicate",
                       "fallback_restart", "message_link", "server_link")

def write_history_csv(path, rows):
    import csv
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel reads the accents right
        out = csv.writer(f)
        out.writerow(HISTORY_CSV_COLUMNS)
        for r in rows:
            out.writerow([r["detected_at"].astimezone().strftime("%Y-%m-%d %H:%M:%S"), r.get("biome") or "",
                          r.get("keyword") or "", r.get("poster") or "",
                          "" if r.get("joined") is None else ("yes" if r["joined"] else "no"),
                          r.get("join_seconds") or "", r.get("vote") or "", "yes" if r.get("duplicate") else "",
                          "yes" if r.get("fallback") else "", r.get("jump_url") or "", r.get("join_url") or ""])

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"  # old (before admin): Windows won't start admin apps from here
AUTOSTART_NAME = "DaBiomeSniffer"
AUTOSTART_TASK = "Da Biome Sniffer"  # kept: the existing Start with Windows task


def _run_hidden(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=20,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _old_run_value():
    if platform.system() != "Windows":
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            return winreg.QueryValueEx(key, AUTOSTART_NAME)[0]
    except OSError:
        return None


def _remove_old_run_value():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, AUTOSTART_NAME)
    except OSError:
        pass


def _autostart_value():
    """The command Start with Windows runs (the scheduled task's), or None."""
    if platform.system() != "Windows":
        return None
    try:
        out = _run_hidden(["schtasks", "/Query", "/TN", AUTOSTART_TASK, "/XML"])
    except Exception:
        return None
    if out.returncode != 0:
        return None
    command = re.search(r"<Command>(.*?)</Command>", out.stdout or "", re.S)
    arguments = re.search(r"<Arguments>(.*?)</Arguments>", out.stdout or "", re.S)
    return (command.group(1) if command else "") + (" " + arguments.group(1) if arguments else "")


def autostart_enabled():
    return _autostart_value() is not None


def autostart_points_elsewhere():
    value = _autostart_value()
    return bool(value) and os.path.normcase(sys.executable) not in os.path.normcase(value)


def _ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def set_autostart(enabled, minimized=True):
    """A Task Scheduler task that starts the app with admin rights when you sign in (no UAC prompt at sign-in).
    Made in one PowerShell call, no file on disk (a file in Temp could be swapped before Task Scheduler reads it)."""
    if platform.system() != "Windows":
        return False
    if not enabled:
        _run_hidden(["schtasks", "/Delete", "/TN", AUTOSTART_TASK, "/F"])
        _remove_old_run_value()
        return True
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
    script = "; ".join([
        f"$a = New-ScheduledTaskAction -Execute {_ps_quote(sys.executable)}"
        + (" -Argument '--minimized'" if minimized else ""),
        f"$t = New-ScheduledTaskTrigger -AtLogOn -User {_ps_quote(user)}",
        f"$p = New-ScheduledTaskPrincipal -UserId {_ps_quote(user)} -LogonType Interactive -RunLevel Highest",
        "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew",
        f"Register-ScheduledTask -TaskName {_ps_quote(AUTOSTART_TASK)} -Action $a -Trigger $t -Principal $p "
        "-Settings $s -Force | Out-Null",
    ])
    result = _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
    made = _autostart_value()
    if result.returncode != 0 or not made or os.path.normcase(sys.executable) not in os.path.normcase(made):
        logging.error("Start with Windows: Task Scheduler refused the task")
        return False
    _remove_old_run_value()  # only now: the new task exists and points at this app
    return True


UPDATED_FROM = []  # set when this copy was started by the updater: [old version's EXE path]


APP_LOCK_NAME = "Local\\da-biome-sniffer-app"
APP_LOCK = None  # held while the app runs: a second copy sees it and just brings this one to the front


def another_copy_running():
    """True when another copy of the app is open. The local-server check alone let a second copy start (on Windows
    two copies can both listen), and two copies meant two second-Roblox locks and two snipers."""
    global APP_LOCK
    if platform.system() != "Windows":
        return False
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    APP_LOCK = k.CreateMutexW(None, False, APP_LOCK_NAME)
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


ROBLOX_ONE_COPY_NAME = "Local\\ROBLOX_singletonEvent"
def multi_instance_tool_running():
    """True when something other than this app has taken Roblox's one-copy name (MultiBloxy, ROROROblox, a
    launcher's multi-instance option...). Only reads the name, never touches Roblox or the tool. It means the
    fast hand-off *may* not reach the open Roblox (it still did on a PC with Froststrap's option), so
    snipes only change after a hand-off really missed (MainWindow._handoff_missed)."""
    if platform.system() != "Windows":
        return False
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x00100000, False, ROBLOX_ONE_COPY_NAME)  # SYNCHRONIZE: just checks it exists as a mutex
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
    return bool(h)


def handoff_record_pid(exe_path):
    """Which Roblox a link handed over with this install's copy goes to: Roblox keeps a small shared record per install
    (Local\\<exe path, \\ and / as _>.shm, that Roblox's pid at byte 8; found by ROROROblox, seen on 0.748-0.750).
    Read-only. None when there is no record or it can't be read."""
    if platform.system() != "Windows" or not exe_path:
        return None
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenFileMappingW.restype = ctypes.c_void_p
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_size_t]
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    for path in dict.fromkeys((exe_path, exe_path.lower())):
        h = k.OpenFileMappingW(0x0004, False, "Local\\" + path.replace("\\", "_").replace("/", "_") + ".shm")
        if not h:
            continue
        try:
            view = k.MapViewOfFile(h, 0x0004, 0, 0, 16)
            if not view:
                return None
            try:
                return ctypes.c_int32.from_address(view + 8).value
            finally:
                k.UnmapViewOfFile(view)
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    return None


def roblox_ticket(login):
    """A one-time sign-in ticket from auth.roblox.com (the login never leaves roblox.com)."""
    s = requests.Session()
    s.cookies.set(".ROBLOSECURITY", login, domain=".roblox.com")
    headers = {"Referer": "https://www.roblox.com/", "Origin": "https://www.roblox.com", "Content-Type": "application/json"}
    for _ in range(2):
        r = s.post("https://auth.roblox.com/v1/authentication-ticket", headers=headers, data="{}", timeout=8)
        if r.status_code == 403 and r.headers.get("x-csrf-token"):
            headers["x-csrf-token"] = r.headers["x-csrf-token"]
            continue
        break
    ticket = r.headers.get("rbx-authentication-ticket")
    if not ticket:
        raise RuntimeError(f"no Roblox ticket (HTTP {r.status_code})")
    return ticket


def place_launcher_url(uri, tracker):
    """Roblox's PlaceLauncher address for a roblox:// join link (the form a roblox-player: launch needs), or None."""
    base = f"https://assetgame.roblox.com/game/PlaceLauncher.ashx?browserTrackerId={tracker}"
    q = {k.lower(): v[0] for k, v in parse_qs(urlparse(uri.replace("roblox://", "roblox://x/?", 1)
                                                        if "?" not in uri else uri).query).items()}
    if not q:
        q = {k.lower(): v for k, v in re.findall(r"(\w+)=([^&]+)", uri)}
    place = q.get("placeid")
    if not (place or "").isdigit():
        return None
    if q.get("linkcode"):
        return f"{base}&request=RequestPrivateGame&placeId={place}&linkCode={q['linkcode']}"
    if q.get("gameinstanceid"):
        return f"{base}&request=RequestGameJob&placeId={place}&gameId={q['gameinstanceid']}"
    return f"{base}&request=RequestGame&placeId={place}&isPlayTogetherGame=false"


def roblox_play_uri(login, uri):
    """roblox-player: link that starts a Roblox of its own straight into the server of `uri` (a direct
    roblox:// link: placeId with linkCode or gameInstanceId), or None when the link can't be turned into one."""
    tracker = random.randint(10**11, 10**12)
    place = place_launcher_url(uri, tracker)
    if not place:
        return None
    from urllib.parse import quote
    return (f"roblox-player:1+launchmode:play+gameinfo:{roblox_ticket(login)}+launchtime:{int(time.time() * 1000)}"
            f"+placelauncherurl:{quote(place, safe='')}+browsertrackerid:{tracker}+robloxLocale:en_us+gameLocale:en_us")


def hand_over_to_running_copy(args, seconds=10.0):
    """Bring the open copy to the front (it may still be building its window, so keep trying for a while)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if send_to_existing_instance(args):
            return True
        time.sleep(0.25)
    return False


def finish_update_from_argv():
    """Started by the updater ("--after-update <pid> <old exe>"): wait for the old copy to close, then delete it.
    Only an EXE in this same folder named like this app is ever deleted."""
    if "--after-restart" in sys.argv:  # Restart now: wait for the old copy to close (it holds the one-copy lock)
        i = sys.argv.index("--after-restart")
        pid, sys.argv[i:i + 2] = sys.argv[i + 1:i + 2], []
        try:
            psutil.Process(int(pid[0])).wait(timeout=15)
        except (psutil.Error, ValueError, IndexError):
            pass
    if "--after-update" not in sys.argv:
        return
    i = sys.argv.index("--after-update")
    args, sys.argv[i:i + 3] = sys.argv[i + 1:i + 3], []
    if len(args) != 2:
        return
    try:
        psutil.Process(int(args[0])).wait(timeout=15)
    except (psutil.Error, ValueError):
        pass
    old = os.path.abspath(args[1])
    same_folder = os.path.normcase(os.path.dirname(old)) == os.path.normcase(os.path.dirname(sys.executable))
    if (same_folder and os.path.normcase(old) != os.path.normcase(sys.executable)
            and re.fullmatch(r"TERVA V[\d.]+\.exe", os.path.basename(old))):
        for _ in range(20):
            try:
                os.remove(old)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.5)
    UPDATED_FROM.append(old)


def whats_new_markdown(since=None):
    """The release notes from just after version `since` (the one you updated from) up to this one, without the title
    line; each earlier version under its own title. With no `since`: everything since the big 4.9.0 update."""
    for path in (resource_path("RELEASE_NOTES.md"), os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                 "RELEASE_NOTES.md")):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            break
        except OSError:
            continue
    else:
        return ""
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    def as_tuple(v):
        return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])
    seen = as_tuple(since) if since and as_tuple(since) else None
    out = []
    for line in lines:
        if line.startswith("## Also includes"):
            version = line.removeprefix("## Also includes").strip()
            if (as_tuple(version) <= seen) if seen else (as_tuple(version) < as_tuple(CONFIG_RESET_VERSION)):
                break
            out.append(f"# {version}")
            continue
        out.append(line)
    return "\n".join(out).strip()


SPLASH = None  # the opening card (ui/splash.py), shown from the first moment Qt is up until the window appears


def splash(text=None, progress=None, land=True):
    """The opening card: a new status line (and how far opening has got, 0-1), or closed with no text. The window takes
    ~7 s to build, and without this people thought the app hadn't opened and opened it again. It animates on its own
    thread, so the bar moves smoothly while this thread is busy."""
    global SPLASH
    app = QApplication.instance()
    if app is None:
        return
    if not text:
        if SPLASH is not None:
            SPLASH.finish() if land else SPLASH.finish(0)
            SPLASH = None
        return
    if SPLASH is None:
        from ui.splash import Splash
        screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        centre = screen.geometry().center() if screen else QPoint(0, 0)
        here = os.path.dirname(os.path.abspath(__file__))
        logo = resource_path("terva-mark-light.png")  # the bare mark: the loading card is always dark
        if not os.path.exists(logo):
            logo = os.path.join(here, "assets", "brand", "terva-mark-light.png")
        font = resource_path(os.path.join("fonts", "Inter.ttf"))
        if not os.path.exists(font):
            font = os.path.join(here, "builder", "fonts", "Inter.ttf")
        SPLASH = Splash(CURRENT_VERSION, logo, font, dpr, (round(centre.x() * dpr), round(centre.y() * dpr)),
                        blurred=platform.system() == "Windows")
        SPLASH.start()
    SPLASH.set(text, progress)


SILENT_CHECK = 1.0  # seconds the update check may run with nothing on screen; slower, and the loading card shows


def start_update_check():
    """Asks GitHub for a newer version on a thread, first thing at opening, so there's one card: the update panel
    when there's an update, the loading card when there isn't. None when this copy doesn't update itself."""
    if not getattr(sys, "frozen", False) or platform.system() != "Windows" or UPDATED_FROM:
        return None
    check = {"done": threading.Event(), "update": None, "at": time.monotonic()}

    def work():
        try:
            check["update"] = check_for_update(CURRENT_VERSION, timeout=app_updates.OPEN_CHECK_TIMEOUT)
        except Exception as e:
            check["error"] = type(e).__name__
        check["done"].set()
    threading.Thread(target=work, daemon=True, name="UpdateCheck").start()
    return check


def fresh_app_env():
    """Environment for starting another copy of this EXE. PyInstaller otherwise lets the new copy reuse this copy's
    unpacked files, which are deleted as this one closes: the new copy then opens without its theme and its
    certificates (so update downloads fail)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def update_on_open(check=None):
    """Opening the app is when it updates (never while it runs). Returns True when the new version was started and
    this copy must quit. Offline or GitHub slow: starts as it is after at most a few seconds."""
    if check is None:
        return False  # no check ran: the loading card is already up
    if not CONFIG_DATA.get("auto_update", True):
        splash("Starting\u2026", 0.3)
        return False
    if not check["done"].wait(max(0.0, SILENT_CHECK - (time.monotonic() - check["at"]))):
        splash("Checking for updates\u2026", 0.2)  # slow internet: show the app is opening rather than nothing
        check["done"].wait(app_updates.OPEN_CHECK_TIMEOUT + 1)
    update = check["update"]
    if check.get("error"):
        logging.info(f"Update check unavailable ({check['error']})")
    if not update or not update.get("download_url"):
        splash("Starting\u2026", 0.3)
        return False
    logging.info(f"Updating to {update['version']}")
    splash(land=False)  # only if the check was slow: the update panel takes over (no jump to 100 % first)
    dialog = UpdateDialog(update["version"], update["size"], current=CURRENT_VERSION)
    state = {"done": 0, "path": None}

    def work():
        state["path"] = download_update(update, os.path.dirname(sys.executable),
                                        progress=lambda done, total: state.__setitem__("done", done),
                                        cancelled=lambda: dialog.cancelled)
    worker = threading.Thread(target=work, daemon=True, name="AppUpdate")
    worker.start()
    timer = QTimer()
    def tick():
        dialog.set_progress(state["done"], update["size"])
        if worker.is_alive():
            return
        timer.stop()
        if state["path"]:  # rest at 100 % with "Update ready" for a moment, then restart into it
            dialog.done_downloading(update["version"], then=lambda: dialog.fade_out_then(dialog.accept))
        else:
            dialog.accept()
    timer.timeout.connect(tick)
    timer.start(100)
    dialog.exec()
    timer.stop()
    worker.join(timeout=5)
    if dialog.cancelled or not state["path"]:
        logging.info("Update skipped" if dialog.cancelled else "Update download failed; starting this version")
        return False
    keep = [a for a in sys.argv[1:] if a == "--minimized"]
    subprocess.Popen([state["path"], "--after-update", str(os.getpid()), sys.executable, *keep], env=fresh_app_env())
    logging.info(f"Started version {update['version']}; closing this one")
    return True


def migrate_old_autostart():
    """Before 4.6 the app started from the Run list; an admin app can't, so move it to Task Scheduler once."""
    old = _old_run_value()
    if old and RUNNING_AS_ADMIN and getattr(sys, "frozen", False):
        if set_autostart(True, minimized="--minimized" in old):
            logging.info("Start with Windows moved to Task Scheduler (needed for admin rights)")


PRIVATE_SETTINGS = ("token", "sniper_account_id", "bait_strikes", "real_votes", "blacklisted_users", "account_notes",
                    "ui_custom_wallpapers", "window_geometry")
TOKEN_LIKE = re.compile(r"[A-Za-z0-9_-]{24,28}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}|mfa\.[A-Za-z0-9_-]{60,}")
WEBHOOK_LIKE = re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\S+")


LINK_CODE = re.compile(r"((?:code|privateServerLinkCode|linkCode|accessCode)=)[0-9A-Za-z-]+")


def hide_link_codes(text):
    """Private-server and share link codes let anyone into that server: never in a shared file."""
    return LINK_CODE.sub(r"\1<hidden>", text)


def redact(text):
    """Remove anything token- or webhook-shaped from text that may be shared."""
    return WEBHOOK_LIKE.sub("[webhook removed]", TOKEN_LIKE.sub("[token removed]", text))


BACKUP_FORMAT = 1
BACKUP_FILES = ("keywords.json", "servers.json", "snipe_history.json")


def write_backup(path):
    """One zip: settings (without the token and private ids), keywords, servers, history, account list metadata.
    Never the Discord token or Roblox login cookies."""
    import zipfile
    settings = {k: v for k, v in CONFIG_DATA.items() if k not in ("token", "sniper_account_id")}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"app": "TERVA", "format": BACKUP_FORMAT,
                                                "created": datetime.now().astimezone().isoformat()}))
        z.writestr("settings.json", json.dumps(settings, indent=2))
        for name in BACKUP_FILES:
            if (SETTINGS_DIR / name).exists():
                z.write(SETTINGS_DIR / name, name)
        if ACCOUNTS_DIR.exists():
            for account_dir in ACCOUNTS_DIR.iterdir():
                if (account_dir / "data.json").exists():  # names only: the login cookie file is never copied
                    z.write(account_dir / "data.json", f"accounts/{account_dir.name}/data.json")


def read_backup(path):
    """Validate a backup. Returns ({file name: parsed json}, summary) or raises ValueError with a readable reason."""
    import zipfile
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        raise ValueError("That file isn't a TERVA backup (not a zip file).")
    with z:
        names = set(z.namelist())
        if "manifest.json" not in names:
            raise ValueError("That file isn't a TERVA backup (no manifest).")
        try:
            manifest = json.loads(z.read("manifest.json"))
            data = {n: json.loads(z.read(n)) for n in ("settings.json",) + BACKUP_FILES if n in names}
        except ValueError:
            raise ValueError("The backup is damaged (a file inside can't be read).")
        if manifest.get("app") != "TERVA" or manifest.get("format") != BACKUP_FORMAT:
            raise ValueError("That backup is from a different app or version.")
        checks = {"settings.json": dict, "keywords.json": dict, "servers.json": list, "snipe_history.json": list}
        for name, kind in checks.items():
            if name in data and not isinstance(data[name], kind):
                raise ValueError(f"The backup's {name} has the wrong shape.")
        data["_accounts"] = {n.split("/")[1]: json.loads(z.read(n)) for n in names
                             if n.startswith("accounts/") and n.endswith("/data.json")}
    from ui.components import plural
    summary = (f"{plural(len(data.get('servers.json', [])), 'server')}, "
               f"{plural(sum(len(v) for v in data.get('keywords.json', {}).get('keywords', {}).values()), 'keyword')}, "
               f"{plural(len(data.get('snipe_history.json', [])), 'snipe')}, created {manifest.get('created', '?')[:16].replace('T', ' ')}")
    return data, summary


def load_snipe_history():
    try:
        for info in json.loads(SNIPE_HISTORY_FILE.read_text(encoding="utf-8"))[-SNIPE_HISTORY_LIMIT:]:
            info["detected_at"] = datetime.fromisoformat(info["detected_at"])
            info["voted"] = set(info.get("voted") or [])
            SNIPE_HISTORY[info["message_id"]] = info
    except FileNotFoundError:
        pass
    except Exception as e:
        logging.warning(f"Couldn't read snipe history ({type(e).__name__})")

def remember_snipe(message_id, category, content, jump_url, author_id, author_username, now=None):
    if not message_id:
        return None
    info = {"message_id": str(message_id), "category": category, "content": content or "", "jump_url": jump_url,
            "author_id": str(author_id) if author_id else None, "author_username": author_username,
            "detected_at": now or datetime.now().astimezone()}
    SNIPE_HISTORY[info["message_id"]] = info
    while len(SNIPE_HISTORY) > SNIPE_HISTORY_LIMIT:
        SNIPE_HISTORY.pop(next(iter(SNIPE_HISTORY)))
    save_snipe_history()
    return info

def _detected_user(info):
    if not info.get("author_id"):
        return "Unknown"
    return f"<@{info['author_id']}>" + (f" (@{info['author_username']})" if info.get("author_username") else "")

def build_edit_embed(info, new_content, now=None):
    now = now or datetime.now().astimezone()
    fields = [
        {"name": "📝 Old Message", "value": f"```\n{_no_backticks(info['content'])[:1000]}\n```", "inline": False},
        {"name": "🆕 New Message", "value": f"```\n{_no_backticks(new_content)[:1000]}\n```", "inline": False},
    ]
    if info.get("jump_url"):
        fields.append({"name": "🔗 Message Link", "value": f"[Jump to edited message]({info['jump_url']})", "inline": False})
    fields += [{"name": "👤 Detected User", "value": _detected_user(info), "inline": True},
               {"name": "⏱️ Original Detection", "value": f"<t:{int(info['detected_at'].timestamp())}:R>", "inline": True}]
    return {"description": f"### ✏️ Message Edited — <t:{int(now.timestamp())}:R>\n> ### The user edited their original message",
            "color": 0xf5a623, "fields": fields, "footer": {"text": "User edited their message after detection"},
            "timestamp": now.isoformat()}

def build_delete_embed(info, now=None):
    now = now or datetime.now().astimezone()
    fields = []
    if info.get("jump_url"):
        fields.append({"name": "🗂️ Deleted Message", "value": f"[Jump to original location]({info['jump_url']})", "inline": False})
    fields += [{"name": "👤 Detected User", "value": _detected_user(info), "inline": True},
               {"name": "⏱️ Detection Time", "value": f"<t:{int(info['detected_at'].timestamp())}:R>", "inline": True}]
    return {"description": f"### 🗑️ Message Deleted — <t:{int(now.timestamp())}:R>\n> ### The user deleted their original message",
            "color": 0xe53935, "fields": fields, "footer": {"text": "Message was removed after detection"},
            "timestamp": now.isoformat()}

VOTER_ROLE_ID = 1578017812792746115  # only members with this role can vote and blacklist
DATA_THREAD_NAME = "bot data"  # a private thread in the snipe channel: members can't see it, the bot can
DATA_PREFIX = "dbs-data "


class SharedVotes:
    """Everyone's votes and the blacklist, kept as small data messages in the bot's private thread. Every app reads
    them all and adds new ones (never edits), so all apps agree and two apps can't overwrite each other."""

    def __init__(self):
        self.lock = threading.Lock()
        self.votes = {}     # snipe id -> {voter id: (verdict, time)}; one vote per person, the latest counts
        self.poster = {}    # snipe id -> poster's Discord id
        self.first = {}     # snipe id -> (verdict, time) of the first vote: the poster's record counts it once
        self.blacklist = {}  # Discord id -> (blacklisted?, time); the latest change counts
        self.seen = set()

    def apply(self, event, message_id=None):
        with self.lock:
            if message_id is not None:
                if message_id in self.seen:
                    return
                self.seen.add(message_id)
            t = float(event.get("t") or 0)
            if event.get("type") == "vote" and event.get("verdict") in ("real", "bait", "none"):
                snipe, voter = str(event["snipe"]), str(event["voter"])
                verdict = None if event["verdict"] == "none" else event["verdict"]  # "none": the vote was taken back
                self.poster[snipe] = str(event["poster"])
                previous = self.votes.setdefault(snipe, {}).get(voter)
                if previous is None or t >= previous[1]:
                    self.votes[snipe][voter] = (verdict, t)
                if verdict is None:  # the first vote may be the one taken back: the earliest one left counts
                    left = [v for v in self.votes[snipe].values() if v[0]]
                    if left:
                        self.first[snipe] = min(left, key=lambda v: v[1])
                    else:
                        self.first.pop(snipe, None)
                else:
                    first = self.first.get(snipe)
                    if first is None or t < first[1]:
                        self.first[snipe] = (verdict, t)
                info = SNIPE_HISTORY.get(snipe)
                if info is not None:  # History page: this snipe's verdict
                    info["voted"] = (set(info.get("voted") or ()) - {"real", "bait"}) | (
                        {self.first[snipe][0]} if snipe in self.first else set())
            elif event.get("type") == "blacklist":
                target = str(event["target"])
                previous = self.blacklist.get(target)
                if previous is None or t >= previous[1]:
                    self.blacklist[target] = (bool(event.get("on")), t)

    def tally(self, snipe):
        with self.lock:
            verdicts = [v for v, _ in self.votes.get(str(snipe), {}).values()]
        return verdicts.count("real"), verdicts.count("bait")

    def voters(self, snipe):
        """{"real": [voter ids], "bait": [voter ids]}, each in the order they voted."""
        with self.lock:
            votes = sorted(self.votes.get(str(snipe), {}).items(), key=lambda kv: kv[1][1])
        return {v: [voter for voter, (verdict, _) in votes if verdict == v] for v in ("real", "bait")}

    def choice(self, snipe, voter):
        with self.lock:
            vote = self.votes.get(str(snipe), {}).get(str(voter))
        return vote[0] if vote else None

    def record(self, user_id):
        user_id = str(user_id)
        with self.lock:
            verdicts = [self.first[s][0] for s, p in self.poster.items() if p == user_id and s in self.first]
        return verdicts.count("real"), verdicts.count("bait")

    def blacklisted(self, user_id):
        """True/False when the shared blacklist has decided, None when it never mentioned this person."""
        with self.lock:
            state = self.blacklist.get(str(user_id))
        return None if state is None else state[0]


SHARED_VOTES = SharedVotes()


def poster_record(user_id):
    """(snipes of this poster voted real, voted bait): each snipe counts once, by its first vote, from everyone's
    votes; plus votes made in this app before 4.7 (kept on this PC)."""
    real, bait = SHARED_VOTES.record(user_id)
    user_id = str(user_id)
    return (real + int((CONFIG_DATA.get("real_votes") or {}).get(user_id, 0)),
            bait + int((CONFIG_DATA.get("bait_strikes") or {}).get(user_id, 0)))


def is_blacklisted_user(user_id):
    shared = SHARED_VOTES.blacklisted(user_id)  # the shared blacklist decides; your older local list fills in
    return shared if shared is not None else str(user_id) in set(CONFIG_DATA.get("blacklisted_discord_users") or [])


def has_voter_role(member):
    return any(getattr(role, "id", None) == VOTER_ROLE_ID for role in (getattr(member, "roles", None) or ()))


def vote_fields(embed, snipe_id, poster_id):
    """The snipe post's embed with its votes (who confirmed it real / reported it as bait, with counts) and the
    poster's record brought up to date. The Votes field is replaced each time, so later votes never add lines."""
    voters = SHARED_VOTES.voters(snipe_id)

    def who(ids):  # mentions in an embed show names without pinging anyone
        return ", ".join(f"<@{i}>" for i in ids[:5]) + (f" +{len(ids) - 5} more" if len(ids) > 5 else "")
    lines = [f"{icon} {text} by {who(voters[v])}"
             for v, icon, text in (("real", "✅", "Confirmed real"), ("bait", "❌", "Bait, reported")) if voters[v]]
    fields = [f for f in (embed.get("fields") or []) if f.get("name") not in ("🗳️ Votes", "📊 Poster's record")]
    if lines:
        fields.append({"name": "🗳️ Votes", "value": "\n".join(lines), "inline": False})
    if poster_id:
        r, b = poster_record(poster_id)
        fields.append({"name": "📊 Poster's record", "value": f"✅ {r} real · ❌ {b} bait" if r or b else "No votes yet",
                       "inline": True})
    return dict(embed, fields=fields)


def _allowed_mentions(ping=None):
    # Only ever pings the configured role/user, never @everyone or anyone named in the text.
    _, mentions = _webhook_ping(ping)
    return disnake.AllowedMentions(everyone=False, replied_user=False,
                                   roles=[disnake.Object(int(i)) for i in mentions.get("roles", [])],
                                   users=[disnake.Object(int(i)) for i in mentions.get("users", [])])

VOTE_BUTTONS = (("real", "Mark as Real", "✅", "success"),
                ("bait", "Strike as Bait", "❌", "danger"),
                ("blacklist", "Blacklist User", "⛔", "secondary"))

UNBLACKLIST_BUTTON = ("unblacklist", "Unblacklist User", "↩️", "primary")
VOTE_LABELS = {v: label for v, label, _, _ in VOTE_BUTTONS + (UNBLACKLIST_BUTTON,)}


def vote_buttons(snipe_id, poster=None, blacklisted=False):
    # custom_id "dbs2:<verdict>:<source message id>:<poster id>": which snipe and whose. Several people (with the
    # voter role) can vote, so the buttons always stay usable. While the poster is blacklisted the third button is
    # "Unblacklist User" (and back again after).
    buttons = VOTE_BUTTONS[:2] + ((UNBLACKLIST_BUTTON,) if blacklisted else VOTE_BUTTONS[2:])
    return [disnake.ui.Button(style=getattr(disnake.ButtonStyle, style), label=label, emoji=emoji,
                              custom_id=f"dbs2:{verdict}:{snipe_id}:{poster or ''}")
            for verdict, label, emoji, style in buttons]


def asking_buttons(verdict, snipe_id, poster, post_id, blacklisted=False, undo=False):
    """The post's buttons with the clicked one turned into "Are you sure?": pressing it again confirms."""
    buttons = vote_buttons(snipe_id, poster, blacklisted)
    for i, b in enumerate(buttons):
        if b.custom_id.split(":")[1] == verdict:
            buttons[i] = disnake.ui.Button(style=b.style, emoji=b.emoji,
                                           label="Are you sure? (take back your vote)" if undo else "Are you sure?",
                                           custom_id=f"dbsc:{verdict}:{snipe_id}:{poster or ''}:{post_id}")
    return buttons


def confirm_button(verdict, snipe_id, poster, post_id):
    return [disnake.ui.Button(style=disnake.ButtonStyle.danger if verdict in ("bait", "blacklist") else disnake.ButtonStyle.success,
                              label=f"Confirm: {VOTE_LABELS.get(verdict, verdict)}",
                              custom_id=f"dbsc:{verdict}:{snipe_id}:{poster or ''}:{post_id}")]


VERDICTS = {"real", "bait", "blacklist", "unblacklist"}


def parse_vote_click(custom_id):
    """(verdict, snipe id, poster id or None, post id or None, confirmed?) for our buttons, else None.
    "dbs2:" = a vote button, "dbsc:" = its Confirm button, "dbs:" = posts from before 4.7 (no poster in the button)."""
    parts = str(custom_id or "").split(":")
    if len(parts) < 3 or parts[1] not in VERDICTS or not parts[2]:
        return None
    if parts[0] == "dbs2" and len(parts) == 4:
        return parts[1], parts[2], parts[3] or None, None, False
    if parts[0] == "dbsc" and len(parts) == 5 and parts[4].isdigit():
        return parts[1], parts[2], parts[3] or None, int(parts[4]), True
    if parts[0] == "dbs" and len(parts) in (3, 4):
        return parts[1], parts[2], None, None, False
    return None


def alert_key(kind, info, extra=""):
    # Footer text that marks one alert, so every app sharing the bot posts it only once.
    digest = hashlib.sha1(extra.encode("utf-8")).hexdigest()[:8] if extra else ""
    label = f"{kind} {digest}".strip()
    return f"{label} · ID: {info['message_id']}" if label else f"ID: {info['message_id']}"

def footer_with_key(footer_text, key):
    # Keeps the alert's own footer text and appends the marker after " | ".
    return key if not footer_text or footer_text == key else f"{footer_text} | {key}"

def footer_has_key(footer_text, key):
    return bool(footer_text) and (footer_text == key or footer_text.endswith(f" | {key}"))

class SnipeBot:
    """Your own Discord bot, run inside the app: posts snipes with vote buttons and replies with alerts/votes."""

    def __init__(self):
        self.client = None
        self.loop = None
        self.channel_id = None
        self.status_callback = lambda text: None
        self.pending = []  # (time queued, post() arguments) while offline
        self.data_thread = None  # the private "bot data" thread holding everyone's votes
        self._pending_lock = threading.Lock()

    PENDING_MAX_AGE = 120  # seconds; older snipes are stale by the time the bot is back

    def _flush_pending(self):
        with self._pending_lock:
            waiting, self.pending = self.pending, []
        fresh = [(args, kwargs) for queued_at, args, kwargs in waiting if time.time() - queued_at <= self.PENDING_MAX_AGE]
        if waiting:
            logging.info(f"Snipe bot back online: posting {len(fresh)} waiting message(s), dropping {len(waiting) - len(fresh)} stale")
        for args, kwargs in fresh:
            self.post(*args, **kwargs)

    def is_ready(self):
        return bool(self.client and self.loop and self.client.is_ready())

    # What the bot needs in the snipe channel, as (attribute, what it's for).
    REQUIRED_PERMISSIONS = (("view_channel", "See the snipe channel"), ("send_messages", "Post snipes"),
                            ("embed_links", "Post snipe cards (embeds)"), ("attach_files", "Attach biome icons"),
                            ("read_message_history", "Read history (stops double posts between apps)"),
                            ("create_private_threads", "Keep the vote data in a private thread"),
                            ("send_messages_in_threads", "Save votes in that thread"))
    permissions = None  # last check: [(label, ok)], None = not checked yet

    async def _permissions(self):
        channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
        perms = channel.permissions_for(channel.guild.me)
        result = [(label, bool(getattr(perms, attr, False))) for attr, label in self.REQUIRED_PERMISSIONS]
        role = channel.guild.get_role(int(BUILTIN_PING_ROLE_ID)) if BUILTIN_PING_ROLE_ID else None
        result.append(("Ping the snipe role (role mentionable, or Mention @everyone)",
                       bool(role is not None and (role.mentionable or perms.mention_everyone))))
        return result

    def check_permissions(self, timeout=8):
        """Run the check on the bot's own loop. Returns [(label, ok)], or None when the bot isn't online."""
        if not self.is_ready():
            return None
        self.permissions = asyncio.run_coroutine_threadsafe(self._permissions(), self.loop).result(timeout)
        return self.permissions

    def start(self, token, channel_id):
        self.stop()
        token, channel_id = str(token or "").strip(), str(channel_id or "").strip()
        if not token or not PING_ID_PATTERN.match(channel_id):
            self.status_callback("Bot: couldn't connect (no bot token in this build)")
            return
        self.channel_id = int(channel_id)
        loop = asyncio.new_event_loop()
        client = disnake.Client(intents=disnake.Intents(guilds=True, guild_messages=True), loop=loop)
        self.client, self.loop = client, loop

        @client.event
        async def on_ready():
            self.status_callback(f"Bot: online as {client.user}")
            logging.info("Snipe bot online")
            self._flush_pending()
            try:
                await self._open_data_thread()
            except Exception as e:
                logging.warning(f"Snipe bot: couldn't open the vote data thread ({type(e).__name__})")
            try:
                self.permissions = await self._permissions()  # checked once each time the bot comes online
                missing = [label for label, ok in self.permissions if not ok]
                if missing:
                    logging.warning(f"Snipe bot is missing permissions: {', '.join(missing)}")
            except Exception as e:
                logging.warning(f"Snipe bot permission check failed ({type(e).__name__})")

        @client.event
        async def on_button_click(inter):
            await self._on_button_click(inter)

        @client.event
        async def on_message(message):  # votes saved by other people's apps, the moment they arrive
            if self.data_thread and message.channel.id == self.data_thread.id:
                self._read_data_message(message)

        def run():
            asyncio.set_event_loop(loop)
            self.status_callback("Bot: connecting...")
            try:
                loop.run_until_complete(client.start(token))
            except disnake.LoginFailure:
                self.status_callback("Bot: the bot token is invalid")
                logging.error("Snipe bot login failed: invalid token")
            except Exception as e:
                self.status_callback("Bot: offline (error, see Logs)")
                logging.error(f"Snipe bot stopped: {type(e).__name__}")
            finally:
                if self.client is client:
                    self.status_callback("Bot: offline")
        threading.Thread(target=run, daemon=True, name="snipe-bot").start()

    def stop(self):
        client, loop = self.client, self.loop
        self.client = self.loop = None
        if client and loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(client.close(), loop)

    def post(self, embed, image_path=None, vote_snipe_id=None, reply_to=None, ping=None, label="Message", on_sent=None,
             once_key=None):
        # Thread-safe: schedules the send on the bot's loop. on_sent(message_id or None, error or None) runs when done.
        # once_key: footer text; if a recent bot post already has it (another user's app sent it), nothing is posted
        # and on_sent gets that post's ID.
        if not self.is_ready():
            if once_key and self.client is not None:  # a snipe or alert: wait for the bot to reconnect
                with self._pending_lock:
                    self.pending.append((time.time(), (embed,), dict(image_path=image_path, vote_snipe_id=vote_snipe_id,
                                         reply_to=reply_to, ping=ping, label=label, on_sent=on_sent, once_key=once_key)))
                logging.warning(f"{label} waiting: the snipe bot is offline, it will be posted when it reconnects")
                return None
            logging.warning(f"{label} not sent: the snipe bot is offline")
            if on_sent:
                on_sent(None, "the bot is offline")
            return None
        future = asyncio.run_coroutine_threadsafe(
            self._send(embed, image_path, vote_snipe_id, reply_to, ping, once_key), self.loop)

        def done(f):
            message_id, error = None, None
            try:
                message_id = f.result()
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                logging.warning(f"{label} not sent: {error}")
            if on_sent:
                on_sent(message_id, error)
        future.add_done_callback(done)
        return future

    async def _already_posted(self, channel, once_key):
        # The id of a recent post of ours with this footer, else None. Needs Read Message History; posts if unreadable.
        try:
            async for old in channel.history(limit=40):
                if old.author.id == self.client.user.id and any(e.footer and footer_has_key(e.footer.text, once_key) for e in old.embeds):
                    return old.id
        except Exception as e:
            logging.warning(f"Snipe bot couldn't check for an earlier post ({type(e).__name__}), posting anyway")
        return None

    async def _send(self, embed, image_path, vote_snipe_id, reply_to, ping, once_key=None):
        channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
        if once_key:
            # Everyone's app sees the same messages: skip if another app already posted it. If two post at the
            # same instant, the check after sending removes the newer one, so no waiting is needed here.
            existing = await self._already_posted(channel, once_key)
            if existing:
                return existing
            embed = dict(embed, footer={"text": footer_with_key(embed.get("footer", {}).get("text"), once_key)})
        content, _ = _webhook_ping(ping)
        files = []
        hosted = hosted_icon_url(image_path)
        if hosted:  # a built-in icon: a link, so no app version's edit can make Discord show it big above the card
            embed = dict(embed, thumbnail={"url": hosted})
        elif image_path:
            # Your own icon: upload it with the message and point the thumbnail at it.
            embed = dict(embed, thumbnail={"url": "attachment://biome.png"})
            files = [disnake.File(str(image_path), filename="biome.png")]
        reference = (disnake.MessageReference(message_id=int(reply_to), channel_id=channel.id, fail_if_not_exists=False)
                     if reply_to else None)
        message = await channel.send(content=content or None, embed=disnake.Embed.from_dict(embed), files=files,
                                     components=vote_buttons(vote_snipe_id, poster=(SNIPE_HISTORY.get(str(vote_snipe_id)) or {}).get("author_id"))
                                     if vote_snipe_id else None,
                                     allowed_mentions=_allowed_mentions(ping), reference=reference)
        if once_key:
            # Two apps can still post at the same instant. Both then keep the OLDEST post and delete their own
            # newer one, so exactly one is left whatever the timing.
            oldest = await self._oldest_post(channel, once_key)
            if oldest and oldest < message.id:
                try:
                    await message.delete()
                    logging.info("Snipe bot: another app posted the same alert at the same moment, kept theirs")
                    return oldest
                except Exception as e:
                    logging.warning(f"Snipe bot couldn't remove a double post ({type(e).__name__})")
        return message.id

    async def _oldest_post(self, channel, once_key):
        try:
            ids = [old.id async for old in channel.history(limit=40)
                   if old.author.id == self.client.user.id and any(e.footer and footer_has_key(e.footer.text, once_key) for e in old.embeds)]
            return min(ids) if ids else None
        except Exception:
            return None

    # ---------- shared vote data ----------
    def _read_data_message(self, message):
        if message.author.id != self.client.user.id or not (message.content or "").startswith(DATA_PREFIX):
            return
        try:
            SHARED_VOTES.apply(json.loads(message.content[len(DATA_PREFIX):]), message.id)
        except (ValueError, KeyError, TypeError):
            pass

    async def _open_data_thread(self):
        """Find the private "bot data" thread in the snipe channel (make it the first time) and read every vote."""
        channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
        threads = [t for t in await channel.guild.active_threads() if t.parent_id == channel.id and t.name == DATA_THREAD_NAME]
        async for t in channel.archived_threads(private=True, joined=True, limit=50):
            if t.name == DATA_THREAD_NAME:
                threads.append(t)
        if not threads:
            threads = [await channel.create_thread(name=DATA_THREAD_NAME, type=disnake.ChannelType.private_thread,
                                                   auto_archive_duration=10080, invitable=False)]
            logging.info("Snipe bot: made the private vote data thread")
        threads.sort(key=lambda t: t.id)
        for thread in threads:  # two apps starting at once may each have made one: read both, write to the oldest
            async for message in thread.history(limit=None, oldest_first=True):
                self._read_data_message(message)
        self.data_thread = threads[0]

    async def _save_event(self, event):
        event = dict(event, t=time.time())
        if self.data_thread is None:
            await self._open_data_thread()
        message = await self.data_thread.send(DATA_PREFIX + json.dumps(event, separators=(",", ":")))
        SHARED_VOTES.apply(event, message.id)

    ASKING_SECONDS = 15  # an "Are you sure?" nobody presses goes back to the normal button

    def _revert_asking_later(self, post_id, snipe_id, poster_id):
        async def later():
            await asyncio.sleep(self.ASKING_SECONDS)
            try:
                channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
                message = await channel.fetch_message(int(post_id))
                if any(str(getattr(c, "custom_id", "")).startswith("dbsc:")
                       for row in message.components for c in getattr(row, "children", [])):
                    await self._refresh_post(post_id, snipe_id, poster_id)
            except Exception as e:
                logging.info(f"Snipe bot: couldn't put back the buttons on post {post_id} ({type(e).__name__})")
        task = asyncio.ensure_future(later())
        self._asking_tasks = getattr(self, "_asking_tasks", set())
        self._asking_tasks.add(task)
        task.add_done_callback(self._asking_tasks.discard)

    async def _refresh_post(self, post_id, snipe_id, poster_id):
        """Bring the snipe post's vote total, record and Blacklist/Unblacklist button up to date."""
        channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
        message = await channel.fetch_message(int(post_id))
        embed = vote_fields(self._embed_of(message), snipe_id, poster_id) if message.embeds else None
        await message.edit(embed=disnake.Embed.from_dict(embed) if embed else None,
                           components=vote_buttons(snipe_id, poster_id, is_blacklisted_user(poster_id)))

    CHECK_LINE = "Checked in game: "

    @staticmethod
    def _embed_of(message):
        """The post's card, ready to edit. Its icon must keep pointing at the uploaded file: with the plain CDN url
        Discord shows the file again, big, above the card (seen on every edited post)."""
        embed = message.embeds[0].to_dict()
        if any(getattr(a, "filename", None) == "biome.png" for a in getattr(message, "attachments", None) or []):
            embed["thumbnail"] = {"url": "attachment://biome.png"}
        return embed

    async def _add_check_line(self, post_id, line):
        """Put the biome check on the snipe post (last line of its card; a newer check replaces an older one, e.g.
        from another user's app). Buttons, votes and the icon stay as they are."""
        channel = self.client.get_channel(self.channel_id) or await self.client.fetch_channel(self.channel_id)
        message = await channel.fetch_message(int(post_id))
        if not message.embeds:
            return
        embed = self._embed_of(message)
        lines = [l for l in (embed.get("description") or "").split("\n") if not l.startswith(self.CHECK_LINE)]
        embed["description"] = "\n".join(lines + [line])
        await message.edit(embed=disnake.Embed.from_dict(embed))

    def note_biome_check(self, post_id, line):
        """Thread-safe: edit the snipe post with the biome check. A failure is logged once; nothing new is posted."""
        if not post_id or not self.is_ready():
            logging.info("Snipe bot: biome check not added to the snipe post (" + ("no post" if not post_id else "bot offline") + ")")
            return None
        future = asyncio.run_coroutine_threadsafe(self._add_check_line(post_id, line), self.loop)

        def done(f):
            try:
                f.result()
                logging.info(f"Snipe bot: added the biome check to snipe post {post_id}")
            except Exception as e:
                why = ("the post was deleted" if isinstance(e, disnake.NotFound) else
                       "no permission to edit it" if isinstance(e, disnake.Forbidden) else type(e).__name__)
                logging.warning(f"Snipe bot couldn't add the biome check to snipe post {post_id} ({why})")
        future.add_done_callback(done)
        return future

    @staticmethod
    async def _reply(inter, text, components=None, edit=False):
        """Answer the click privately. Every app gets the click; only the first answer goes through, and only that
        app goes on to save anything. Returns False for the apps that lost.
        edit: the click came from the private "Are you sure?" message; that message is changed, nothing new is sent.
        text None: acknowledge the click silently (no message at all, not even a private one)."""
        try:
            if text is None:
                await inter.response.defer()  # a button click: a "deferred update", nothing is posted
            elif edit:
                await inter.response.edit_message(content=text, components=[])
            else:
                await inter.response.send_message(text, ephemeral=True, **({"components": components} if components else {}))
            return True
        except Exception:
            return False

    async def _on_button_click(self, inter):
        parsed = parse_vote_click(inter.component.custom_id)
        if not parsed:
            return
        verdict, snipe_id, poster, post_id, confirmed = parsed
        post_id = post_id or inter.message.id  # a click on the snipe post itself: that post is the one to edit
        if snipe_id == "test":
            await self._reply(inter, "✅ The vote buttons work! (This was a test message.)")
            return
        if not has_voter_role(inter.author):
            await self._reply(inter, f"Only members with the <@&{VOTER_ROLE_ID}> role can vote or blacklist.")
            return
        poster = poster or (SNIPE_HISTORY.get(snipe_id) or {}).get("author_id")
        if not poster:
            await self._reply(inter, "The poster of this snipe is unknown, so the vote can't be counted.")
            return
        voter = str(inter.author.id)
        is_vote = verdict in ("real", "bait")
        undo = is_vote and SHARED_VOTES.choice(snipe_id, voter) == verdict  # the same button again: take it back
        if verdict == "blacklist" and is_blacklisted_user(poster):
            await self._reply(inter, "They're already blacklisted.")
            return
        if verdict == "unblacklist" and not is_blacklisted_user(poster):
            await self._reply(inter, "They aren't blacklisted.")
            return
        on_post = inter.message.id == post_id  # False: Confirm on an older private "Are you sure?" message
        if not confirmed:
            # Every button asks first, on the button itself: the post's button reads "Are you sure?" until pressed again
            try:
                await inter.response.edit_message(components=asking_buttons(
                    verdict, snipe_id, poster, post_id, is_blacklisted_user(poster), undo))
            except Exception:
                return  # another app answered first
            self._revert_asking_later(post_id, snipe_id, str(poster))
            return
        if not await self._reply(inter, None if on_post else
                                 {"real": "✅ Counted: real.", "bait": "❌ Counted: bait.",
                                  "blacklist": f"⛔ <@{poster}> is blacklisted for everyone.",
                                  "unblacklist": f"↩️ <@{poster}> is no longer blacklisted."}[verdict],
                                 edit=True):
            return  # another app answered first and saves it
        if undo:
            await self._save_event({"type": "vote", "snipe": snipe_id, "poster": str(poster), "voter": voter,
                                    "verdict": "none"})
            save_snipe_history()
            logging.info(f"Vote on snipe {snipe_id}: {verdict} taken back")
            verdict = "none"
            is_vote = False  # nothing more to save below
        if verdict == "none":
            pass
        elif is_vote:
            if snipe_id not in SNIPE_HISTORY:
                # e.g. an older version dropped the entry when the poster deleted their message: keep the vote anyway
                remember_snipe(snipe_id, None, "", None, poster, None)
                logging.info("Vote for a snipe that isn't in History (its post was deleted?): recorded the vote alone")
            await self._save_event({"type": "vote", "snipe": snipe_id, "poster": str(poster), "voter": voter,
                                    "verdict": verdict})
            save_snipe_history()  # the History entry's "voted" field, set by the vote above
        else:
            await self._save_event({"type": "blacklist", "target": str(poster), "by": voter, "on": verdict == "blacklist"})
        logging.info(f"Vote on snipe {snipe_id}: {verdict}")
        # The vote shows on the snipe post itself (edited in place). If that fails nothing new is posted: the voter
        # sees the vote land (or not) on the post, and the vote is saved.
        try:
            await self._refresh_post(post_id, snipe_id, str(poster))
            logging.info(f"Snipe bot: edited snipe post {post_id} with the vote")
        except Exception as e:
            why = ("the post was deleted" if isinstance(e, disnake.NotFound) else
                   "no permission to edit it" if isinstance(e, disnake.Forbidden) else type(e).__name__)
            logging.warning(f"Snipe bot couldn't edit snipe post {post_id} with the vote ({why}); the vote is saved, "
                            "nothing else posted")

SNIPE_BOT = SnipeBot()
load_snipe_history()
logging.getLogger("disnake").setLevel(logging.WARNING)  # keep the gateway chatter out of the Logs tab

def parse_join_link(url):
    # ("share", code) or ("private", (place_id, link_code)) from a Roblox join link, else None.
    url = url or ""
    m = re.search(r"roblox\.com/share(?:-links)?\?code=([a-f0-9]+)", url, re.I)
    if m:
        return "share", m.group(1)
    m = re.search(r"roblox\.com/games/(\d+)/[^?]*\?privateServerLinkCode=([\w-]+)", url, re.I)
    if m:
        return "private", (m.group(1), m.group(2))
    return None

DUPLICATE_WINDOW_SECONDS = 30 * 60
RECENT_LINKS = {}  # link key -> list of {time, author_id, author_name, message_id, jump_url, content}

def link_key(url):
    parsed = parse_join_link(url)
    if not parsed:
        return None
    return f"share:{parsed[1].lower()}" if parsed[0] == "share" else f"ps:{parsed[1][0]}:{parsed[1][1].lower()}"

def remember_link_post(url, author_id, author_name, message_id, jump_url, content, now=None):
    key = link_key(url)
    if not key:
        return
    now = now or time.time()
    posts = [p for p in RECENT_LINKS.get(key, []) if now - p["time"] <= DUPLICATE_WINDOW_SECONDS]
    posts.append({"time": now, "author_id": str(author_id), "author_name": author_name, "message_id": str(message_id),
                  "jump_url": jump_url, "content": content or ""})
    RECENT_LINKS[key] = posts[-20:]
    if len(RECENT_LINKS) > 2000:  # forget links nobody reposted
        for stale in [k for k, v in RECENT_LINKS.items() if now - v[-1]["time"] > DUPLICATE_WINDOW_SECONDS]:
            RECENT_LINKS.pop(stale, None)

def earlier_post_by_someone_else(url, author_id, message_id, now=None):
    now = now or time.time()
    for post in reversed(RECENT_LINKS.get(link_key(url) or "", [])):
        if (post["author_id"] != str(author_id) and post["message_id"] != str(message_id)
                and now - post["time"] <= DUPLICATE_WINDOW_SECONDS):
            return post
    return None

def build_duplicate_embed(previous, now=None):
    now = now or datetime.now().astimezone()
    who = f"<@{previous['author_id']}>" + (f" (@{previous['author_name']})" if previous.get("author_name") else "")
    jump = f" • [Jump to Message]({previous['jump_url']})" if previous.get("jump_url") else ""
    return {"description": f"### ⚠️ Duplicate Private Server URL — <t:{int(now.timestamp())}:R>\n"
                           "> ### This private server URL has been posted recently by a different user.",
            "color": 0xf97316,
            "fields": [{"name": "🗂️ Previous Post", "value": f"👤 {who} • ⏱️ <t:{int(previous['time'])}:R>{jump}", "inline": False},
                       {"name": "📝 Previous Message Content",
                        "value": f"```\n{_no_backticks(previous['content'])[:1000]}\n```", "inline": False}],
            "footer": {"text": "Duplicate URL Detection"}, "timestamp": now.isoformat()}

def post_alert_reply(info, embed, label, once_key=None):
    # Edit/delete alerts reply to the bot's snipe message when we know it; once_key keeps them to one post.
    SNIPE_BOT.post(embed, reply_to=info.get("bot_message_id"), label=label, once_key=once_key, ping=("", "Role"))  # no ping

class _RobloxUserResponse:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data

def fetch_roblox_user(user_id):
    # Same shape the Accounts tab expects, straight from Roblox (no outside server).
    user = requests.get(f"https://users.roblox.com/v1/users/{int(user_id)}", timeout=10).json()
    thumbs = requests.get("https://thumbnails.roblox.com/v1/users/avatar-headshot",
                          params={"userIds": int(user_id), "size": "150x150", "format": "Png"}, timeout=10).json()
    headshot = ((thumbs.get("data") or [{}])[0]).get("imageUrl", "")
    return _RobloxUserResponse({"success": bool(user.get("name")), "user": user, "thumbnails": {"headshotUrl": headshot}})

def get_pause_duration_for_category(category):
    if category:
        category_key = category.lower().replace(' ', '_')
        return CONFIG_DATA.get(f"pause_duration_{category_key}", 120)
    return CONFIG_DATA.get("pause_duration", 120)

def set_config(key, value):
    CONFIG_DATA[key] = value
    save_settings()

def get_installed_roblox_versions():
    versions = []
    
    if platform.system() == 'Darwin':
        roblox_app_path = Path(os.path.expanduser("~/Applications/Roblox.app/Contents/MacOS/Roblox"))
        if roblox_app_path.exists():
            versions.append({
                "name": "Roblox (macOS)",
                "path": str(roblox_app_path),
                "type": "macOS",
                "icon": str(get_app_icon(roblox_app_path))
            })
        
        app_path = Path("/Applications/Roblox.app/Contents/MacOS/Roblox")
        if app_path.exists():
            versions.append({
                "name": "Roblox (System)",
                "path": str(app_path),
                "type": "macOS",
                "icon": str(get_app_icon(app_path))
            })
        
        return versions
    
    if platform.system() != 'Windows':
        return versions

    # Version selection is the user's choice. Only enumerate locally installed builds; do not
    # query Roblox's latest-version service or label any installed client as outdated.
    web_candidates = []
    seen_paths = set()
    roots = (Path(os.path.expanduser("~/AppData/Local/Roblox/Versions")),
             Path(r"C:\Program Files (x86)\Roblox\Versions"))
    for root in roots:
        try:
            for version_dir in root.iterdir():
                exe_path = version_dir / "RobloxPlayerBeta.exe"
                key = os.path.normcase(str(exe_path))
                if exe_path.is_file() and key not in seen_paths:
                    seen_paths.add(key)
                    web_candidates.append((exe_path.stat().st_mtime, exe_path, version_dir.name))
        except OSError:
            continue
    web_candidates.sort(key=lambda item: item[0], reverse=True)
    for index, (_, exe_path, version_name) in enumerate(web_candidates):
        installed_label = "Newest installed " if index == 0 else ""
        versions.append({
            "name": f"{installed_label}Web Version ({version_name.removeprefix('version-')})",
            "path": str(exe_path),
            "type": "legacy",
            "icon": str(get_app_icon(exe_path)),
            "version": version_name
        })
    
    bootstrappers = [
        {
            "name": "Bloxstrap",
            "paths": [
                Path(os.path.expanduser("~/AppData/Local/Bloxstrap/Bloxstrap.exe"))
            ]
        },
        {
            "name": "Fishstrap",
            "paths": [
                Path(os.path.expanduser("~/AppData/Local/Fishstrap/Fishstrap.exe"))
            ]
        },
        {
            "name": "Froststrap",
            "paths": [
                Path(os.path.expanduser("~/AppData/Local/Froststrap/Froststrap.exe")),
                Path(os.path.expanduser("~/AppData/Roaming/Froststrap/Froststrap.exe"))
            ]
        }
    ]
    
    for bootstrapper in bootstrappers:
        for bootstrapper_path in bootstrapper["paths"]:
            if bootstrapper_path.exists():
                versions.append({
                    "name": bootstrapper["name"],
                    "path": str(bootstrapper_path),
                    "type": "bootstrapper",
                    "icon": str(get_app_icon(bootstrapper_path)),
                    "version": "N/A"
                })
                break

    # Microsoft Store Roblox is an app package, not a Player executable. Keep it last so Web remains the
    # safe default selection in the picker; the package folder check also avoids offering an absent app.
    store_family = "ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr"
    store_package = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / store_family
    if store_package.is_dir():
        versions.append({
            "name": "Roblox for Windows (Microsoft Store)",
            "path": store_family,
            "type": "store",
            "icon": resource_path("windows_store.png"),
            "version": "Store"
        })
    
    return versions

def get_app_icon(exe_path):
    exe_path_lower = str(exe_path).lower()
    
    if "roblox.app" in exe_path_lower or "macos" in exe_path_lower or "local\\roblox" in exe_path_lower or "program files" in exe_path_lower:
        return resource_path("roblox.png")
    elif "windowsapps" in exe_path_lower:
        return resource_path("windows_store.png")
    elif "local\\bloxstrap" in exe_path_lower or "bloxstrap" in exe_path_lower:
        return resource_path("bloxstrap.png")
    elif "local\\fishstrap" in exe_path_lower or "fishstrap" in exe_path_lower:
        return resource_path("fishstrap.png")
    # Froststrap and other launchers: their own icon (Froststrap 2 ships current\AppIcon.ico), never ours
    folder = Path(str(exe_path)).parent
    for icon in (folder / "current" / "AppIcon.ico", folder / "AppIcon.ico"):
        if icon.exists():
            return str(icon)
    return resource_path("roblox.png")

def override_roblox_protocol(roblox_path, roblox_type, roblox_version):
    try:
        if platform.system() == "Darwin":
            plist_path = Path(os.path.expanduser("~/Library/Preferences/com.apple.LaunchServices.plist"))
            logging.info(f"macOS protocol override - would register {roblox_path}")
            return True
        
        key_path = r"SOFTWARE\Classes\roblox"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL: Roblox Protocol")
        
        icon_key_path = rf"{key_path}\DefaultIcon"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, icon_key_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, roblox_path)
        
        command_key_path = rf"{key_path}\shell\open\command"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, command_key_path) as key:
            if roblox_type == "bootstrapper":
                cmd = f'"{roblox_path}" -player "%1"'
            else:
                cmd = f'"{roblox_path}" "%1"'
            
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, cmd)
        
        return True
    except Exception as e:
        logging.error(f"Failed to override Roblox protocol: {e}")
        return False

def is_roblox_protocol_overridden():
    try:
        if platform.system() == "Darwin":
            return False
        
        key_path = r"SOFTWARE\Classes\roblox\shell\open\command"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "")
            return True
    except Exception:
        return False

def get_roblox_protocol_target():
    try:
        if platform.system() == "Darwin":
            return None
        
        key_path = r"SOFTWARE\Classes\roblox\shell\open\command"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "")
            return value
    except Exception:
        return None

def restore_roblox_protocol():
    try:
        if platform.system() == "Darwin":
            return True
        
        key_path = r"SOFTWARE\Classes\roblox"
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\shell\open\command")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\shell\open")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\shell")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\DefaultIcon")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
        
        return True
    except Exception as e:
        logging.error(f"Failed to restore Roblox protocol: {e}")
        return False

def roblox_link_command():
    """What Windows runs for a roblox:// link (your own setting first, then the machine's), or None."""
    if platform.system() != "Windows":
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Classes\roblox\shell\open\command") as key:
                return winreg.QueryValueEx(key, "")[0]
        except OSError:
            continue
    return None


def roblox_links_broken():
    """True when roblox:// links point to a program that's gone (e.g. an uninstalled Froststrap) and an installed
    Roblox Player could take them instead. Clicking Join on a website or a snipe would then do nothing."""
    if platform.system() != "Windows" or not newest_installed_player():
        return False
    command = roblox_link_command()
    exe = re.search(r'"([^"]+\.exe)"', command or "")
    return not command or (exe is not None and not os.path.exists(exe.group(1)))


def fix_roblox_links():
    """Point roblox:// and roblox-player: links at the newest installed Roblox Player (as Roblox's installer does).
    Links that already open an installed program (Froststrap, Bloxstrap, Roblox) are left alone."""
    if not roblox_links_broken():
        return True
    newest = newest_installed_player()
    if not newest:
        return False
    exe = newest[0]
    try:
        for scheme in ("roblox", "roblox-player"):
            base = rf"SOFTWARE\Classes\{scheme}"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"URL: {scheme} Protocol")
                winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\DefaultIcon") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, exe)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\shell\open\command") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" %1')
        logging.info(f"Roblox links fixed: they open {newest[1]} again")
        return True
    except OSError as e:
        logging.error(f"Couldn't fix Roblox links ({type(e).__name__})")
        return False


def newest_installed_player():
    """(path, version) of the most recently installed Roblox Player (RobloxPlayerBeta.exe), or None."""
    found = []
    # Bootstrappers keep their own Roblox copy; Froststrap's is in Roaming AppData.
    roots = [Path(os.path.expanduser(f"~/AppData/{where}/Versions")) for where in
             ("Local/Roblox", "Local/Bloxstrap", "Local/Fishstrap", "Local/Froststrap", "Roaming/Froststrap")]
    for root in roots + [Path(r"C:\Program Files (x86)\Roblox\Versions")]:
        try:
            for version_dir in root.iterdir():
                exe = version_dir / "RobloxPlayerBeta.exe"
                if exe.is_file():
                    found.append((exe.stat().st_mtime, str(exe), version_dir.name))
        except OSError:
            continue
    if not found:
        return None
    _, path, version = max(found)
    return path, version

def keep_protocol_override():
    """Keeps the chosen Roblox version on roblox:// links without the user doing anything: re-applies it when Roblox
    (an update, a reinstall) reset the link, and moves to the newest Roblox Player when the chosen one was updated away.
    Returns "off", "applied", "kept" or "missing"."""
    if platform.system() != "Windows" or not CONFIG_DATA.get("override_protocol_enabled") or not CONFIG_DATA.get("override_protocol_path"):
        return "off"
    path = CONFIG_DATA["override_protocol_path"]
    kind = CONFIG_DATA.get("override_protocol_type") or "legacy"
    version = CONFIG_DATA.get("override_protocol_version", "")
    if kind == "store":  # Store apps are activated by package family, not the roblox:// EXE handler.
        return "off"
    if not os.path.isfile(path):
        newest = newest_installed_player() if kind == "legacy" else None
        if newest is None:
            return "missing"
        path, version = newest
        CONFIG_DATA.update(override_protocol_path=path, override_protocol_version=version)
        save_settings()
        logging.info(f"Protocol override: Roblox updated, now using {version}")
    target = (get_roblox_protocol_target() or "").replace('"', "").lower()
    if path.lower() in target:
        return "kept"
    if override_roblox_protocol(path, kind, version):
        logging.info("Protocol override re-applied (Roblox had reset roblox:// links)")
        return "applied"
    return "missing"

class RobloxVersionDialog(QDialog):
    def __init__(self, parent=None, allow_custom=False):
        super().__init__(parent)
        self.setWindowTitle("Choose Roblox version")
        self.setFixedSize(550, 400)
        self.selected_version = None
        self.allow_custom = allow_custom
        
        layout = QVBoxLayout(self)
        
        title = QLabel("Choose the Roblox client used for snipes")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #e0e0e0; margin-bottom: 10px;")
        layout.addWidget(title)
        
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 6px;
            }
            QListWidget::item {
                padding: 10px;
                border-bottom: 1px solid #3a3a3a;
            }
            QListWidget::item:selected {
                background-color: #e8739f;
                color: white;
            }
        """)
        layout.addWidget(self.list_widget)
        
        self.no_versions_label = QLabel("No supported Roblox versions found.\n\nYou can:\n1. Specify an executable manually\n2. Download the official Roblox app from ")
        self.no_versions_label.setStyleSheet("font-size: 14px; color: #ff5555; padding: 20px; text-align: center;")
        self.no_versions_label.setWordWrap(True)
        self.no_versions_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.no_versions_label.hide()
        layout.addWidget(self.no_versions_label)
        
        self.download_link = ClickableLabel("https://roblox.com/download", "https://roblox.com/download")
        self.download_link.setStyleSheet("font-size: 14px; color: #e8739f; text-decoration: underline;")
        self.download_link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.download_link.hide()
        layout.addWidget(self.download_link)
        
        if self.allow_custom:
            self.custom_btn = QPushButton("Not in the list? Pick Roblox or your launcher yourself…")
            self.custom_btn.setToolTip("Choose the program file (.exe) of Roblox or a launcher like Bloxstrap")
            self.custom_btn.setFixedHeight(35)
            self.custom_btn.setStyleSheet("""
                QPushButton {
                    background-color: #b04e86;
                    color: white;
                    font-weight: 500;
                    font-size: 14px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #c25e96;
                }
            """)
            self.custom_btn.clicked.connect(self.browse_custom_executable)
            layout.addWidget(self.custom_btn)
        
        button_layout = QHBoxLayout()
        self.assign_btn = QPushButton("Select")
        self.assign_btn.setFixedHeight(35)
        self.assign_btn.setStyleSheet("""
            QPushButton {
                background-color: #e8739f;
                color: white;
                font-weight: 500;
                font-size: 14px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
            QPushButton:disabled {
                background-color: #9e5675;
            }
        """)
        self.assign_btn.clicked.connect(self.accept)
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedHeight(35)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff5555;
                color: white;
                font-weight: 500;
                font-size: 14px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #ff6666;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        
        button_layout.addWidget(self.assign_btn)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)
        
        self.load_roblox_versions()
    
    def load_roblox_versions(self):
        versions = get_installed_roblox_versions()
        
        if not versions:
            self.list_widget.hide()
            self.no_versions_label.show()
            self.download_link.show()
            if hasattr(self, 'custom_btn'):
                self.custom_btn.setEnabled(True)
            self.assign_btn.setEnabled(False)
        else:
            self.no_versions_label.hide()
            self.download_link.hide()
            self.list_widget.show()
            
            for version in versions:
                item = QListWidgetItem(" " + version["name"])
                item.setData(Qt.ItemDataRole.UserRole, version)
                
                try:
                    pixmap = QPixmap(version["icon"])  # bundled icon file
                    if not pixmap.isNull():
                        item.setIcon(QIcon(pixmap))
                except Exception as e:
                    logging.warning(f"Failed to load icon for {version['name']}: {e}")
                
                self.list_widget.addItem(item)
            
            self.list_widget.setCurrentRow(0)
            self.assign_btn.setEnabled(True)
            if hasattr(self, 'custom_btn'):
                self.custom_btn.setEnabled(True)
    
    def browse_custom_executable(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Pick Roblox or your launcher (its .exe file)",
            "",
            "Programs (*.exe);;All files (*)"
        )
        
        if file_path and Path(file_path).exists():
            custom_version = {
                "name": f"Custom: {Path(file_path).name}",
                "path": file_path,
                "type": "custom",
                "icon": file_path
            }
            
            item = QListWidgetItem(custom_version["name"])
            item.setData(Qt.ItemDataRole.UserRole, custom_version)
            
            try:
                icon = QIcon(file_path)
                item.setIcon(icon)
            except:
                pass
            
            if self.list_widget.isHidden():
                self.list_widget.show()
                self.no_versions_label.hide()
                self.download_link.hide()
            
            self.list_widget.addItem(item)
            self.list_widget.setCurrentRow(self.list_widget.count() - 1)
            self.assign_btn.setEnabled(True)
    
    def get_selected_version(self):
        items = self.list_widget.selectedItems()
        if items:
            return items[0].data(Qt.ItemDataRole.UserRole)
        return None

class SnakeGame(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("_keep_style", True)  # the game keeps its own look (the app-wide dialog style skips it)
        self.setWindowTitle("sneaky snake")
        self.grid_size = 48
        self.grid_width = 15
        footer_height = 70
        self.grid_height = 12
        self.game_width = self.grid_width * self.grid_size
        self.game_height = self.grid_height * self.grid_size
        self.setFixedSize(self.game_width, self.game_height + footer_height)
        self.snake = [(self.grid_width // 2, self.grid_height // 2)]
        self.directions = [(1, 0)]
        self.foods = []
        self.score = 0
        self.game_over = False
        self.pending_direction = (1, 0)
        self.last_direction = (1, 0)

        self.fruit_images = {}
        for name in ("glitched", "dreamspace", "cyberspace"):  # biome icons as the fruit
            img_path = _biome_icon_path(name)
            if img_path:
                self.fruit_images[name] = QPixmap(str(img_path)).scaled(self.grid_size, self.grid_size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

        seg_path = Path(resource_path("app_logo.png"))
        self.snake_segment = QPixmap(str(seg_path)).scaled(self.grid_size, self.grid_size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation) if seg_path.exists() else None

        for _ in range(5):
            self.foods.append(self.generate_food())

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_game)
        self.timer.start(33)

        self.animating = False
        self.anim_progress = 1.0
        self.anim_duration = 0.13
        self.anim_start_time = None
        self.anim_from = None
        self.anim_to = None
        self.anim_direction = None
        self.anim_tail_from = None
        self.anim_tail_to = None
        self.anim_snake_positions = []

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.score_label = QLabel(f"Score: {self.score}")
        self.score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.score_label.setFixedHeight(40)
        self.score_label.setStyleSheet("font-size: 18px; font-weight: bold; background-color: #252525; border-top: 2px solid #e8739f;")

        self.instructions = QLabel("Use WASD or Arrow Keys • Press R to restart")
        self.instructions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.instructions.setFixedHeight(30)
        self.instructions.setStyleSheet("font-size: 13px; color: #888; background-color: #252525;")

        layout.addStretch()
        layout.addWidget(self.score_label)
        layout.addWidget(self.instructions)
        self.setLayout(layout)

        self.game_area_y = 0

        self.game_over_label = QLabel("GAME OVER!\nPress R to restart")
        self.game_over_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.game_over_label.setStyleSheet("font-size: 32px; font-weight: bold; color: #ff5555; background-color: rgba(0,0,0,0.8); border: 3px solid #ff5555; border-radius: 10px; padding: 16px;")
        self.game_over_label.setFixedSize(520, 140)
        self.game_over_label.setParent(self)
        self.game_over_label.hide()

    def generate_food(self):
        while True:
            food_pos = (random.randint(0, self.grid_width - 1), random.randint(0, self.grid_height - 1))
            if all(food_pos != f[0] for f in self.foods) and food_pos not in self.snake:
                fruit_key = random.choice(list(self.fruit_images.keys())) if self.fruit_images else None
                fruit_pixmap = self.fruit_images.get(fruit_key) if fruit_key else None
                return (food_pos, fruit_key, fruit_pixmap)

    def keyPressEvent(self, event):
        if self.game_over:
            if event.key() in [Qt.Key.Key_R, Qt.Key.Key_Space]:
                self.restart_game()
            return

        key = event.key()
        current_direction = self.pending_direction
        snake_len = len(self.snake)

        requested_direction = None
        if key in [Qt.Key.Key_W, Qt.Key.Key_Up]:
            requested_direction = (0, -1)
        elif key in [Qt.Key.Key_S, Qt.Key.Key_Down]:
            requested_direction = (0, 1)
        elif key in [Qt.Key.Key_A, Qt.Key.Key_Left]:
            requested_direction = (-1, 0)
        elif key in [Qt.Key.Key_D, Qt.Key.Key_Right]:
            requested_direction = (1, 0)

        if requested_direction and (requested_direction != tuple(-x for x in current_direction) or snake_len == 1):
            if self.animating:
                progress = self.anim_progress
                if progress >= 0.7:
                    self.anim_progress = 1.0
                    self.animating = False
                    self.snake.insert(0, self.anim_to)
                    food_eaten = False
                    for i, (food_pos, _, _) in enumerate(self.foods):
                        if self.anim_to == food_pos:
                            self.score += 1
                            self.foods.pop(i)
                            self.foods.append(self.generate_food())
                            food_eaten = True
                            self.score_label.setText(f"Score: {self.score}")
                            break
                    if not food_eaten:
                        self.snake.pop()
                        self.directions.pop()
                    self.directions.insert(0, self.anim_direction)
                    self.last_direction = self.anim_direction
                    self.update()
                    self.pending_direction = requested_direction
                    self.update_game()
                    return
            self.pending_direction = requested_direction

    def update_game(self):
        if self.game_over:
            return

        if self.animating:
            elapsed = time.time() - self.anim_start_time
            self.anim_progress = min(elapsed / self.anim_duration, 1.0)
            if self.anim_progress >= 1.0:
                self.animating = False
                self.anim_progress = 1.0
                self.snake.insert(0, self.anim_to)
                food_eaten = False
                for i, (food_pos, _, _) in enumerate(self.foods):
                    if self.anim_to == food_pos:
                        self.score += 1
                        self.foods.pop(i)
                        self.foods.append(self.generate_food())
                        food_eaten = True
                        self.score_label.setText(f"Score: {self.score}")
                        break
                if not food_eaten:
                    self.snake.pop()
                    self.directions.pop()
                self.directions.insert(0, self.anim_direction)
                self.last_direction = self.anim_direction
            self.update()
            return

        self.directions.insert(0, self.pending_direction)
        if len(self.directions) > len(self.snake):
            self.directions.pop()

        head_x, head_y = self.snake[0]
        new_head = (head_x + self.directions[0][0], head_y + self.directions[0][1])

        if (new_head[0] < 0 or new_head[0] >= self.grid_width or
            new_head[1] < 0 or new_head[1] >= self.grid_height or
            new_head in self.snake):
            self.end_game()
            return

        self.anim_snake_positions = [tuple(seg) for seg in self.snake]
        self.animating = True
        self.anim_progress = 0.0
        self.anim_start_time = time.time()
        self.anim_from = self.snake[0]
        self.anim_to = new_head
        self.anim_direction = self.directions[0]
        self.last_direction = self.anim_direction
        self.update()

    def end_game(self):
        self.game_over = True
        self.timer.stop()
        x = (self.width() - self.game_over_label.width()) // 2
        y = self.game_area_y + (self.game_height // 2) - (self.game_over_label.height() // 2)
        self.game_over_label.move(x, y)
        self.game_over_label.show()
        self.game_over_label.raise_()

    def restart_game(self):
        self.snake = [(self.grid_width // 2, self.grid_height // 2)]
        self.directions = [(1, 0)]
        self.pending_direction = (1, 0)
        self.last_direction = (1, 0)
        self.foods = []
        for _ in range(5):
            self.foods.append(self.generate_food())
        self.score = 0
        self.game_over = False
        self.game_over_label.hide()
        self.timer.start(33)
        self.animating = False
        self.anim_progress = 1.0
        self.update()
        self.score_label.setText(f"Score: {self.score}")

    def get_rotation_angle(self, direction):
        if direction == (1, 0): return 0
        if direction == (0, 1): return 90
        if direction == (-1, 0): return 180
        if direction == (0, -1): return 270
        return 0

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        game_area_y = self.game_area_y
        painter.fillRect(0, game_area_y, self.game_width, self.game_height, QBrush(QColor(20, 20, 20)))

        painter.setPen(QColor(40, 40, 40))
        for x in range(0, self.game_width, self.grid_size):
            painter.drawLine(x, game_area_y, x, game_area_y + self.game_height)
        for y in range(game_area_y, game_area_y + self.game_height, self.grid_size):
            painter.drawLine(0, y, self.game_width, y)

        if self.animating and self.snake_segment:
            fx, fy = self.anim_from
            tx, ty = self.anim_to
            dx = tx - fx
            dy = ty - fy
            interp_x = fx + dx * self.anim_progress
            interp_y = fy + dy * self.anim_progress
            rect_x = int(interp_x * self.grid_size)
            rect_y = int(interp_y * self.grid_size + game_area_y)
            angle = self.get_rotation_angle(self.anim_direction)
            transform = QTransform()
            transform.translate(rect_x + self.grid_size // 2, rect_y + self.grid_size // 2)
            transform.rotate(angle)
            transform.translate(-self.grid_size // 2, -self.grid_size // 2)
            painter.save()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 0), 6))
            painter.drawRect(rect_x, rect_y, self.grid_size, self.grid_size)
            painter.restore()
            rotated_pixmap = self.snake_segment.transformed(transform, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(rect_x, rect_y, rotated_pixmap)

            for i in range(1, len(self.anim_snake_positions)):
                fx, fy = self.anim_snake_positions[i]
                tx, ty = self.anim_snake_positions[i - 1]
                interp_x = fx + (tx - fx) * self.anim_progress
                interp_y = fy + (ty - fy) * self.anim_progress
                rect_x = int(interp_x * self.grid_size)
                rect_y = int(interp_y * self.grid_size + game_area_y)
                direction = self.directions[i] if i < len(self.directions) else self.directions[-1]
                angle = self.get_rotation_angle(direction)
                transform = QTransform()
                transform.translate(rect_x + self.grid_size // 2, rect_y + self.grid_size // 2)
                transform.rotate(angle)
                transform.translate(-self.grid_size // 2, -self.grid_size // 2)
                rotated_pixmap = self.snake_segment.transformed(transform, Qt.TransformationMode.SmoothTransformation)
                if i == len(self.anim_snake_positions) - 1:
                    painter.save()
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor(232, 115, 159), 4))
                    painter.drawRect(rect_x, rect_y, self.grid_size, self.grid_size)
                    painter.restore()
                painter.drawPixmap(rect_x, rect_y, rotated_pixmap)
        else:
            for i, (x, y) in enumerate(self.snake):
                rect_x = int(x * self.grid_size)
                rect_y = int(y * self.grid_size + game_area_y)
                if self.snake_segment:
                    direction = self.directions[i] if i < len(self.directions) else self.directions[-1]
                    angle = self.get_rotation_angle(direction)
                    transform = QTransform()
                    transform.translate(rect_x + self.grid_size // 2, rect_y + self.grid_size // 2)
                    transform.rotate(angle)
                    transform.translate(-self.grid_size // 2, -self.grid_size // 2)
                    rotated_pixmap = self.snake_segment.transformed(transform, Qt.TransformationMode.SmoothTransformation)
                    if i == 0:
                        painter.save()
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.setPen(QPen(QColor(255, 255, 0), 6))
                        painter.drawRect(rect_x, rect_y, self.grid_size, self.grid_size)
                        painter.restore()
                    if i == len(self.snake) - 1:
                        painter.save()
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.setPen(QPen(QColor(232, 115, 159), 4))
                        painter.drawRect(rect_x, rect_y, self.grid_size, self.grid_size)
                        painter.restore()
                    painter.drawPixmap(rect_x, rect_y, rotated_pixmap)
                else:
                    painter.setBrush(QBrush(QColor(255, 255, 0) if i == 0 else QColor(176, 78, 134)))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawRect(rect_x, rect_y, self.grid_size, self.grid_size)

        for food_pos, fruit_key, fruit_pixmap in self.foods:
            food_x, food_y = food_pos
            rect_x = int(food_x * self.grid_size)
            rect_y = int(food_y * self.grid_size + game_area_y)
            if fruit_pixmap:
                painter.drawPixmap(rect_x, rect_y, fruit_pixmap)
            else:
                painter.setBrush(QBrush(QColor(255, 100, 100)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(rect_x, rect_y, self.grid_size, self.grid_size)

        painter.setPen(QColor(232, 115, 159))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(0, game_area_y, self.game_width, self.game_height)
        painter.end()

    def closeEvent(self, event):
        self.timer.stop()
        event.accept()

ROBLOX_PROCESS_NAMES = ("RobloxPlayerBeta.exe", "Windows10Universal.exe")
# ...\WindowsApps\<Name>_<Version>_<Arch>_<ResourceId>_<PublisherId>\... -> package family "<Name>_<PublisherId>"
STORE_PACKAGE_PATTERN = re.compile(r'\\WindowsApps\\([A-Za-z0-9.]+)_[^\\_]+_[^\\_]*_[^\\_]*_([A-Za-z0-9]+)\\', re.I)

def store_roblox_family(exe_path):
    match = STORE_PACKAGE_PATTERN.search(exe_path or "")
    if match and "roblox" in match.group(1).lower():
        return f"{match.group(1)}_{match.group(2)}"
    return None

def roblox_process_kind(name, exe_path):
    # "store" (Microsoft Store Roblox), "player" (Roblox Player / Bloxstrap / Fishstrap / Froststrap), or None.
    if name not in ROBLOX_PROCESS_NAMES:
        return None
    if store_roblox_family(exe_path):
        return "store"
    return "player" if name == "RobloxPlayerBeta.exe" else None  # other UWP apps also run as Windows10Universal.exe

def pick_store_roblox(processes):
    # Returns the Store package family when the Microsoft Store Roblox is the only Roblox open, else None.
    store_family, player_open = None, False
    for name, exe_path in processes:
        kind = roblox_process_kind(name, exe_path)
        if kind == "store":
            store_family = store_roblox_family(exe_path)
        elif kind == "player":
            player_open = True
    return store_family if store_family and not player_open else None

ROBLOX_LOGS_DIR = Path(os.path.expandvars(r"%LOCALAPPDATA%\Roblox\logs"))
# The Microsoft Store Roblox writes its logs inside its app package; without it every Store join looked failed.
ROBLOX_STORE_LOGS_DIR = Path(os.path.expandvars(r"%LOCALAPPDATA%\Packages\ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr\LocalState\logs"))
ROBLOX_LOG_DIRS = (ROBLOX_LOGS_DIR, ROBLOX_STORE_LOGS_DIR)
ROBLOX_LOG_TIME = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+)Z")
ROBLOX_LOG_TAIL = 2_000_000  # bytes; Player logs are usually well under this


def latest_roblox_log():
    try:
        logs = [p for folder in ROBLOX_LOG_DIRS for p in folder.glob("*Player_*_last.log") if "CrashHandler" not in p.name]
        return max(logs, key=lambda p: p.stat().st_mtime) if logs else None
    except OSError:
        return None


def _roblox_line_time(line):
    m = ROBLOX_LOG_TIME.match(line)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1)[:26], "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


ROBLOX_STATE_MARKERS = ("was already registered by Lua", "! Joining game", "Client:Disconnect", "BloxstrapRPC")


def _roblox_log_lines(path, tail=ROBLOX_LOG_TAIL, only=None):
    """(unix time, line) for every timestamped line in the last `tail` bytes of a Roblox log."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - tail))
            text = f.read().decode("utf-8", errors="ignore")
    except OSError:
        return [], 0
    rows = []
    for line in text.splitlines():
        if only and not any(marker in line for marker in only):
            continue  # only parse the lines the caller cares about
        t = _roblox_line_time(line)
        if t is not None:
            rows.append((t, line))
    return rows, size


_LOG_STATE_MARKERS = re.compile(
    rb"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+)Z[^\n]*?(! Joining game[^\n]*|Client:Disconnect|leaveUGCGameInternal|BloxstrapRPC|was already registered by Lua)",
    re.M)
TELEPORT_DISCONNECT_SECONDS = 10.0  # measured: the old server's disconnect comes 1.5 s after a teleport's join
_log_states = {}  # log path -> what was found so far and how far the file was read
_log_states_lock = threading.Lock()


def roblox_log_state(path):
    """Where the open Roblox is, from its log: {"ready": app loaded, "in_game": in a server, "left_at": last leave
    time, "joined_at": last join time, "sols_loading": in Sol's RNG but still on its loading screen}.

    The whole log counts, however long Roblox has been open (a join hours ago is still the current game): each file
    is read once, then only the part Roblox added since (a pattern search over the bytes, fast even for big logs)."""
    key = str(path)
    with _log_states_lock:
        st = _log_states.get(key)
        try:
            info = os.stat(path)
            size, mtime = info.st_size, info.st_mtime_ns
            with open(path, "rb") as f:
                head = f.read(64)  # the first line identifies the file: a rewritten file starts over
                f.seek(max(0, size - 64))
                tail = f.read(64)  # and the last bytes: a same-size rewrite within one clock tick still differs here
        except OSError:
            size, mtime, head, tail = 0, 0, b"", b""
        rewritten = st is not None and size == st["offset"] and (mtime != st["mtime"] or tail != st.get("tail"))
        if st is None or size < st["offset"] or st["head"] != head or rewritten:  # new file, or started over
            st = _log_states[key] = {"offset": 0, "ready": False, "joined_at": None, "left_at": None,
                                     "sols": False, "sols_loaded": False, "head": head, "mtime": mtime}
        st["mtime"] = mtime
        st["tail"] = tail
        if size > st["offset"]:
            try:
                with open(path, "rb") as f:
                    f.seek(st["offset"])
                    data = f.read(size - st["offset"])
            except OSError:
                data = b""
            end = data.rfind(b"\n") + 1  # only whole lines; a line still being written is read next time
            for m in _LOG_STATE_MARKERS.finditer(data, 0, end):
                text = m.group(2)
                if text.startswith(b"was already"):  # the app (home screen) has loaded
                    st["ready"] = True
                    continue
                t = _roblox_line_time(m.group(1).decode("ascii", "ignore") + "Z")
                if text.startswith(b"! Joining game"):
                    st["joined_at"] = t
                    job = re.match(rb"! Joining game '([0-9a-fA-F-]+)'", text)
                    st["job_id"] = job.group(1).decode().lower() if job else None  # the server you're in
                    st["sols"] = f"place {SOLS_RNG_PLACE_ID} ".encode() in text
                    st["sols_loaded"] = False
                elif text == b"leaveUGCGameInternal":  # you left the game (back to the home screen)
                    st["left_at"] = t
                elif text == b"Client:Disconnect":
                    # A teleport (Sol's auto-rejoin, a server hop) logs the new join, then the old connection's
                    # disconnect ~1.5 s later: that isn't leaving. Much later it's a kick or a lost connection.
                    if st["joined_at"] is None or t is None or t - st["joined_at"] > TELEPORT_DISCONNECT_SECONDS:
                        st["left_at"] = t
                else:  # Sol's RNG writes its status here once it has loaded (5-9 s after joining)
                    st["sols_loaded"] = True
            st["offset"] += end
        joined_at, left_at = st["joined_at"], st["left_at"]
        in_game = joined_at is not None and (left_at is None or joined_at > left_at)
        return {"ready": st["ready"], "in_game": in_game, "left_at": left_at, "joined_at": joined_at,
                "job_id": st.get("job_id") if in_game else None,
                "sols_loading": in_game and st["sols"] and not st["sols_loaded"]}


SOLS_RNG_PLACE_ID = "15532962292"

# The short-lived Roblox the app starts to carry a link to the open Roblox. It hands the link over and quits a few
# seconds later; until then it must not count as a second Roblox (that would look like multi-instance).
ROBLOX_LINK_HELPERS = set()


def link_kind(uri):
    uri = str(uri or "")
    return ("share link" if "share_links" in uri or "/share?" in uri else
            "private server link" if "privateServerLinkCode" in uri or "linkCode" in uri else
            "public server link" if "gameInstanceId" in uri or "jobId" in uri.lower() else
            "game link" if uri else "none")


def stage_seconds(stage, t, base):
    """Seconds from base to a stage, for display. Roblox stamps its log lines up to ~0.5 s behind this PC's clock (the
    join code accepts them up to LOG_CLOCK_SLACK early), so a stage read from its log never shows as negative."""
    return max(0.0, t - base) if stage in ("left", "received", "joined") else t - base


def log_snipe_summary(info, stages, detected, joined_at):
    """One line per snipe with everything needed to see where it went wrong (no link codes, no usernames)."""
    try:
        message_age = None
        if info.get("message_id"):
            posted = ((int(info["message_id"]) >> 22) + 1420070400000) / 1000
            message_age = detected - posted - (CLOCK_OFFSET or 0)
        ids = re.findall(r"/channels/(\d+|@me)/(\d+)", str(info.get("jump_url") or ""))
        steps = " · ".join(f"{k} {stage_seconds(k, v, detected):.2f} s" for k, v in sorted(
            ((k, v) for k, v in stages.items() if isinstance(v, (int, float)) and k != "detected"), key=lambda kv: kv[1]))
        logging.info(
            f"Snipe summary: {info.get('category')} (keyword '{info.get('keyword')}') · message {info.get('message_id')}"
            + (f" in server {ids[0][0]} channel {ids[0][1]}" if ids else "")
            + (f" · seen {message_age:.2f} s after it was posted" if message_age is not None else "")
            + f" · {link_kind(info.get('join_uri'))} · ways: {', '.join(stages.get('ways') or []) or 'normal'}"
            + f" · {steps or 'no steps'} · "
            + (f"JOIN REQUEST in {joined_at - detected:.2f} s" if joined_at else "NOT JOINED")
            + (" · fallback used" if stages.get("fallback") else ""))
    except Exception as e:
        logging.warning(f"Couldn't write the snipe summary ({type(e).__name__})")


def remove_second_roblox_folder():
    """4.13.0 removed the second Roblox (measured slower than one Roblox: 5.4-6.3 s against 4.7-4.8 s). Delete its
    folder of linked Roblox files, but only while no Roblox runs from it (it's retried on the next start)."""
    root = os.path.join(os.environ.get("LOCALAPPDATA", ""), "da-biome-sniffer", "second-roblox")
    if not os.path.isdir(root):
        return
    for p in psutil.process_iter(["exe"]):
        exe = p.info.get("exe") or ""
        if os.path.normcase(exe).startswith(os.path.normcase(root)):
            return
    shutil.rmtree(root, ignore_errors=True)
    logging.info("Removed the old second-Roblox folder")


# ---- 4.19.0: the link handed to the open Roblox directly ----
# Roblox's helper (a second RobloxPlayerBeta.exe given the link) spends 3.4-5 s starting before it hands the link over,
# and that was the whole wait for a snipe taken at the home screen. The helper hands the link to the open Roblox as one
# Windows message, and the app now sends that message itself (Roblox took it 10 ms after the send,
# against 2.4-4.2 s through the helper). The helper is still started whenever the app can't: no key yet, or Roblox
# didn't take the message. Roblox 0.750, found by catching real hand-offs (docs/experiments/handoff_proto.py):
#   - the open Roblox keeps a shared record per install (handoff_record_pid reads it): its window at byte 0, its pid
#     at byte 8, and a number the sender writes at byte 16 (Roblox only logs it);
#   - the message is WM_COPYDATA to that window with wParam = the open Roblox's own pid. Its data is
#     [one header byte][the link, each character XORed with a key byte at its position][a zero byte], and its id is
#     the id Roblox registers for the window message "RobloxDeeplink". Anything else is answered "request is invalid";
#   - the key belongs to the open Roblox's process (another pid, another key) and is written nowhere readable, so the
#     app learns it: one real helper run whose delivery the app catches instead. For those seconds the record's window
#     is the app's own, its pid stays the open Roblox's, so the key the helper encodes with is the open Roblox's.
#     The helper must get a well-formed link for that run: given a bad link, it starts a full Roblox.
HANDOFF_MESSAGE_NAME = "RobloxDeeplink"
HANDOFF_PROBE = "roblox://navigation/" + ("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ" * 6)[:220]
HANDOFF_PROBE_LENGTH = len(HANDOFF_PROBE) + 2  # header + link + zero: no snipe link is this long, so it tells the probe apart
HANDOFF_READY_SECONDS = 15  # measured: a new Roblox takes links ~10 s after it starts
HANDOFF_TRY_SECONDS = 3  # its key is tried from this age on (its record must name it and its window must be up)
HANDOFF_LEARN_SECONDS = 12  # the key run gets this long (measured 4.8-5.5 s)
HANDOFF_KEYS = {}  # pid of the open Roblox -> {"key", "header", "id", "window"}: what its link message is made of
HANDOFF_STATE = {"learning": None, "refused": set(), "failures": {}, "last_way": None, "last_pid": None, "watch": False}
HANDOFF_SINK = {"caught": None, "forward": None, "forward_pid": None}  # what the key run's window receives
HANDOFF_LOCK = threading.Lock()
_handoff_windows = None


class _HandoffWindows:
    """The Windows calls the hand-off needs, each with its types. Without them 64-bit handles come back cut to
    32 bits (window creation then faulted), and the window class must outlive the window: freed early, the window
    called freed memory and the app crashed with it."""

    LRESULT = ctypes.c_ssize_t

    class COPYDATA(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_ssize_t), ("cbData", ctypes.c_uint32), ("lpData", ctypes.c_void_p)]

    def __init__(self):
        import ctypes.wintypes as wt
        self.wt = wt
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        L, P = self.LRESULT, ctypes.c_void_p
        self.WNDPROC = ctypes.WINFUNCTYPE(L, P, ctypes.c_uint, L, L)
        self.ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        self.WNDCLASS = type("_HandoffWndClass", (ctypes.Structure,), {"_fields_": [
            ("style", wt.UINT), ("lpfnWndProc", self.WNDPROC), ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int), ("hInstance", P), ("hIcon", P), ("hCursor", P), ("hbrBackground", P),
            ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]})
        for lib, name, restype, argtypes in (
                (u, "EnumWindows", wt.BOOL, [self.ENUMPROC, L]),
                (u, "DefWindowProcW", L, [P, ctypes.c_uint, ctypes.c_size_t, L]),
                (u, "CreateWindowExW", P, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, P, P, P, P]),
                (u, "RegisterClassW", wt.WORD, [ctypes.POINTER(self.WNDCLASS)]),
                (u, "PeekMessageW", wt.BOOL, [ctypes.POINTER(wt.MSG), P, wt.UINT, wt.UINT, wt.UINT]),
                (u, "TranslateMessage", wt.BOOL, [ctypes.POINTER(wt.MSG)]),
                (u, "DispatchMessageW", L, [ctypes.POINTER(wt.MSG)]),
                (u, "SendMessageTimeoutW", L, [P, ctypes.c_uint, ctypes.c_size_t, L, wt.UINT, wt.DWORD,
                                              ctypes.POINTER(ctypes.c_size_t)]),
                (u, "RegisterWindowMessageW", wt.UINT, [wt.LPCWSTR]),
                (u, "GetWindowThreadProcessId", wt.DWORD, [P, ctypes.POINTER(wt.DWORD)]),
                (u, "GetClassNameW", ctypes.c_int, [P, wt.LPWSTR, ctypes.c_int]),
                (u, "IsWindowVisible", wt.BOOL, [P]),
                (u, "DestroyWindow", wt.BOOL, [P]),
                (u, "ChangeWindowMessageFilterEx", wt.BOOL, [P, wt.UINT, wt.DWORD, P]),
                (k, "OpenFileMappingW", P, [wt.DWORD, wt.BOOL, wt.LPCWSTR]),
                (k, "GetLastError", wt.DWORD, []),
                (k, "MapViewOfFile", P, [P, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]),
                (k, "UnmapViewOfFile", wt.BOOL, [P]),
                (k, "CloseHandle", wt.BOOL, [P]),
                (k, "GetModuleHandleW", P, [wt.LPCWSTR])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, argtypes
            setattr(self, name, fn)
        self.u, self.k = u, k
        self._messages = []  # link messages last sent, see send()
        self._class = None  # the window class and its procedure callback, kept for the process's life (see sink())

    def main_window(self, pid=None):
        """Roblox's main window (class WINDOWSCLIENT, the one its record names): the visible one of this pid, or the
        only one there is. None when there isn't exactly one."""
        found = []

        @self.ENUMPROC
        def each(window, _):
            owner = self.wt.DWORD()
            self.GetWindowThreadProcessId(window, ctypes.byref(owner))
            name = ctypes.create_unicode_buffer(64)
            self.GetClassNameW(window, name, 64)
            if name.value == "WINDOWSCLIENT" and self.IsWindowVisible(window) and (pid is None or owner.value == pid):
                found.append(window)
            return True

        self.u.EnumWindows(each, 0)
        return found[0] if len(found) == 1 else None

    def record(self, exe):
        """Roblox's shared hand-off record for this install, opened for writing: (handle, view), or None."""
        h = self.OpenFileMappingW(0x0006, False, handoff_record_name(exe))
        if not h:
            return None
        view = self.MapViewOfFile(h, 0x0006, 0, 0, 0)
        if not view:
            self.k.CloseHandle(h)
            return None
        return h, view

    def read(self, record, offset, size):
        return ctypes.string_at(record[1] + offset, size)

    def write(self, record, offset, data):
        ctypes.memmove(record[1] + offset, data, len(data))

    def close(self, record):
        self.UnmapViewOfFile(record[1])
        self.k.CloseHandle(record[0])

    def sink(self, procedure):
        """A message-only window of the calling thread: it receives, it's never shown."""
        if self._class is None:
            # Registered once; the class keeps this callback for the process's life. The callback object must be
            # kept too: ctypes frees its code once the object is gone, and the next message to a window of the class
            # then crashes the app (a second key run after the first, 0xC0000096 in the window procedure).
            wc, callback = self.WNDCLASS(), self.WNDPROC(procedure)
            wc.lpfnWndProc, wc.lpszClassName, wc.hInstance = callback, "SnifferHandoffSink", self.GetModuleHandleW(None)
            if not self.RegisterClassW(ctypes.byref(wc)):
                raise OSError(self.k.GetLastError(), "couldn't register the hand-off window class")
            self._class = wc, callback
        window = self.CreateWindowExW(0, "SnifferHandoffSink", "", 0, 0, 0, 0, 0, ctypes.c_void_p(-3), None,
                                      ctypes.c_void_p(self._class[0].hInstance), None)
        if not window:
            raise OSError(self.k.GetLastError(), "couldn't create the hand-off window")
        # The app may run as administrator, the helper never does (it's started as you): Windows keeps a program with
        # normal rights from sending to a window of an admin program. The key run needs exactly that message.
        if not self.ChangeWindowMessageFilterEx(window, 0x004A, 1, None):  # WM_COPYDATA, MSGFLT_ALLOW
            logging.warning(f"Fast Join: the key-run window may not take the helper's message ({self.k.GetLastError()})")
        return window

    def dismiss(self, window):
        """The key run's window, gone (its message exemption ends with it)."""
        self.DestroyWindow(window)

    def pump(self):
        """Answer whatever was sent to this thread's windows (a window is served only by the thread that made it)."""
        message = self.wt.MSG()
        while self.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            self.TranslateMessage(ctypes.byref(message))
            self.DispatchMessageW(ctypes.byref(message))

    def send(self, window, pid, message_id, message, milliseconds):
        """The link message itself, in the form Windows passes between programs (id, length, data). False when
        Roblox didn't answer in time (nothing reaches it then)."""
        buffer = ctypes.create_string_buffer(message)
        data = self.COPYDATA(message_id, len(message), ctypes.cast(buffer, ctypes.c_void_p).value)
        del self._messages[:-3]  # Roblox may still be reading one after a send that timed out
        self._messages += [buffer, data]
        return bool(self.SendMessageTimeoutW(window, 0x004A, pid, ctypes.addressof(data), 0x0002, milliseconds,
                                             ctypes.byref(ctypes.c_size_t())))

    def forward(self, window, pid, address, milliseconds):
        """A link message another program is handing over right now, passed on unchanged (valid only during that)."""
        return bool(self.SendMessageTimeoutW(window, 0x004A, pid, address, 0x0002, milliseconds,
                                             ctypes.byref(ctypes.c_size_t())))


def handoff_record_name(exe, suffix=".shm"):
    """Roblox names the record and its mutex after the program's path, with \\ and / as _ (as handoff_record_pid)."""
    return "Local\\" + str(exe).replace("\\", "_").replace("/", "_") + suffix


def handoff_windows():
    """The typed Windows calls, made once. None off Windows, and in tests (they never touch real apps)."""
    global _handoff_windows
    if _handoff_windows is None and platform.system() == "Windows" and not IN_TESTS:
        _handoff_windows = _HandoffWindows()
    return _handoff_windows


def roblox_handoff_repair(exe, pid):
    """Roblox's record must name the open Roblox (its window and pid) for a link to reach it. Roblox writes it when it
    starts, but a Roblox that started from a bad link, or a multi-instance tool, can leave it naming a Roblox that has
    closed: every link then starts a cold Roblox. With one Roblox open the right values are known, so put them back.
    Returns its window, or None (none open, its window isn't up yet, no record)."""
    api = handoff_windows()
    if not api or pid is None:
        return None
    try:
        window = api.main_window(pid)
        record = api.record(exe) if window else None
        if not record:
            return None
        try:
            right = window.to_bytes(8, "little") + int(pid).to_bytes(4, "little")
            if api.read(record, 0, 12) != right:
                api.write(record, 0, right)
                logging.info("Fast Join: Roblox's link hand-off record named another Roblox; pointed it at the open one")
        finally:
            api.close(record)
        return window
    except Exception as e:
        logging.warning(f"Couldn't check Roblox's link hand-off record ({type(e).__name__})")
        return None


def _handoff_sink_procedure(window, message, wparam, lparam):
    """The key run's window: keeps the probe's message, and passes on anything else a helper hands over meanwhile
    (a snipe that came during the key run) unchanged."""
    api = _handoff_windows
    if message != 0x004A or not api:
        return api.DefWindowProcW(window, message, wparam, lparam) if api else 0
    try:
        data = api.COPYDATA.from_address(lparam)
        if data.lpData and data.cbData == HANDOFF_PROBE_LENGTH and HANDOFF_SINK["caught"] is None:
            HANDOFF_SINK["caught"] = (data.dwData, ctypes.string_at(data.lpData, data.cbData))
        elif HANDOFF_SINK["forward"]:
            api.forward(HANDOFF_SINK["forward"], HANDOFF_SINK["forward_pid"], lparam, 2000)
            logging.info("Fast Join: a link came during the hand-off key run; passed it to the open Roblox")
    except Exception as e:
        logging.warning(f"Couldn't take a link message in the hand-off key run ({type(e).__name__})")
    return 1  # taken


def roblox_handoff_learn(exe, pid, counts=True):
    """Learn the open Roblox's link key with one real helper run whose delivery the app catches. Runs on its own
    thread: a window is served only by the thread that made it. Roblox is never touched but by the record, which is
    put back as soon as the probe arrives."""
    api = handoff_windows()
    if not api:
        return None
    with HANDOFF_LOCK:
        if (HANDOFF_STATE["learning"] is not None or pid in HANDOFF_KEYS
                or HANDOFF_STATE["failures"].get(pid, 0) >= 2):
            return None
        HANDOFF_STATE["learning"] = pid
    record, redirected, helper, sink = None, False, None, None
    started = time.time()
    try:
        record = api.record(exe)
        saved = api.read(record, 0, 12) if record else None
        if not saved or int.from_bytes(saved[8:12], "little") != pid:
            logging.info("Fast Join: Roblox's link hand-off record doesn't name the open Roblox yet; its key is learned later")
            return None
        window = api.main_window(pid)
        HANDOFF_SINK.update(caught=None, forward=window, forward_pid=pid)
        sink = api.sink(_handoff_sink_procedure)
        helper = start_as_user(roblox_uri_command(exe, HANDOFF_PROBE), high=True)  # as you, never with admin rights
        ROBLOX_LINK_HELPERS.add(helper)
        api.write(record, 0, sink.to_bytes(8, "little"))  # window: ours. pid: the open Roblox's, so the key is its key
        redirected = True
        while HANDOFF_SINK["caught"] is None and time.time() - started < HANDOFF_LEARN_SECONDS:
            api.pump()
            time.sleep(0.0005)
        if redirected:
            api.write(record, 0, saved)  # the open Roblox's own window again
            redirected = False
        # the helper that brought the probe may still hand over a second link: pass it on too
        until = time.time() + 1.0  # one second: a link the helper hands over just after the probe still reaches Roblox
        while time.time() < until:
            api.pump()
            time.sleep(0.001)
        while time.time() - started < HANDOFF_LEARN_SECONDS + 4 and helper and psutil.pid_exists(helper):
            api.pump()  # the helper is still talking to the window: it gets its answers and quits
            time.sleep(0.001)
        caught = HANDOFF_SINK["caught"]
        if not caught:
            if counts:
                HANDOFF_STATE["failures"][pid] = HANDOFF_STATE["failures"].get(pid, 0) + 1
            logging.info(f"Fast Join: the key run didn't hand its link over ({time.time() - started:.1f} s"
                         f"{'' if counts else ', Roblox still starting'}); snipes use the usual helper for now")
            return None
        message_id, data = caught
        HANDOFF_KEYS[pid] = {"key": bytes(c ^ ch for c, ch in zip(data[1:-1], HANDOFF_PROBE.encode())),
                             "header": data[0], "id": message_id, "window": window}
        HANDOFF_STATE["refused"].discard(pid)  # learned again after Roblox refused the app's message: tried once more
        logging.info(f"Fast Join: the open Roblox's link key is learned ({time.time() - started:.1f} s); its links are "
                     "handed over directly from now on")
        return HANDOFF_KEYS[pid]
    except Exception as e:
        logging.warning(f"Couldn't learn the open Roblox's link key ({type(e).__name__})")
        return None
    finally:
        try:
            if redirected:
                api.write(record, 0, saved)
            if record:
                api.write(record, 16, b"\0\0\0\0")  # the number the key run wrote: no Roblox read it
                api.close(record)
        except Exception as e:
            logging.warning(f"Couldn't put back Roblox's link hand-off record ({type(e).__name__})")
        HANDOFF_SINK["forward"] = None
        if sink:
            try:
                api.dismiss(sink)
            except Exception as e:
                logging.warning(f"Couldn't close the key run's window ({type(e).__name__})")
        with HANDOFF_LOCK:
            HANDOFF_STATE["learning"] = None


def roblox_handoff_ready(pid):
    """The open Roblox's key is known, and it hasn't refused the app's own link message since."""
    return pid is not None and pid in HANDOFF_KEYS and pid not in HANDOFF_STATE["refused"]


def roblox_handoff_failed(pid=None):
    """The open Roblox didn't take the app's own link message (a Roblox update changed the hand-off?): forget its key.
    A second failure for the same Roblox ends the direct way for it; the helper is used as before."""
    pid = HANDOFF_STATE["last_pid"] if pid is None else pid
    if pid is None:
        return
    HANDOFF_KEYS.pop(pid, None)
    HANDOFF_STATE["refused"].add(pid)
    failures = HANDOFF_STATE["failures"][pid] = HANDOFF_STATE["failures"].get(pid, 0) + 1
    HANDOFF_STATE["last_way"] = None
    logging.warning("Fast Join: the open Roblox didn't take the link directly "
                    + ("twice: the usual helper is used for this Roblox from now on" if failures >= 2
                       else "once: its key is learned again, snipes use the helper until then"))


def roblox_handoff_deliver(exe, uri, direct=True, adjustment=1):
    """Hand the link to the open Roblox with the app's own message. False when it can't (no key for it yet, Roblox
    refused): the helper is started as before."""
    api = handoff_windows()
    if not api or not direct:
        return False
    try:
        players = open_roblox_players()
        pid = getattr(players[0], "pid", None) if len(players) == 1 else None
        key = HANDOFF_KEYS.get(pid)
        if not key or pid in HANDOFF_STATE["refused"]:
            return False
        if len(str(uri)) > len(key["key"]):
            logging.info("Fast Join: this link is longer than the key learned for the open Roblox; using the helper")
            return False
        window = roblox_handoff_repair(exe, pid)
        if not window:
            return False
        link = str(uri).encode("utf-8")
        message = bytes([key["header"]]) + bytes(c ^ k for c, k in zip(link, key["key"])) + b"\0"
        asked = time.time()
        record = api.record(exe)
        try:
            if record:
                # the number its helper writes (240-323); Roblox logs it ("remote warm start adjustment") on every
                # link. What it does with it is unknown, so the app writes 1 as it always did; `adjustment` exists
                # for the A/B test in docs/experiments/warm_start_ab.py. Roblox's mutex for the record is never
                # taken: held during a send it stopped Roblox's own window, and its hang watchdog closed Roblox.
                api.write(record, 16, int(adjustment).to_bytes(4, "little"))
        finally:
            if record:
                api.close(record)
        sent = api.send(window, pid, key["id"], message, 1000)
        HANDOFF_STATE.update(last_way="direct" if sent else None, last_pid=pid)
        if not sent:
            logging.info("Fast Join: the open Roblox didn't answer the link message "
                         f"({(time.time() - asked) * 1000:.0f} ms); using the helper")
        return sent
    except Exception as e:
        logging.warning(f"Couldn't hand the link to the open Roblox directly ({type(e).__name__})")
        return False


def handoff_targets(players):
    """The Roblox the links must reach: the only one open, or with several open (multi-instance) the account picked
    on Accounts ("Snipe with"), else the one logged into Roblox's saved login. [] when it can't be told apart."""
    if len(players) <= 1:
        return list(players)
    chosen = str(CONFIG_DATA.get("snipe_account_id") or "")
    if not chosen:
        try:
            with open(ROBLOX_APPSTORAGE_PATH, "r", encoding="utf-8") as fh:
                chosen = str(json.load(fh).get("UserId", "") or "")
        except (OSError, ValueError):
            chosen = ""
    if not chosen:
        return []
    known = [p for p in players if roblox_log_of(p) is not None and roblox_log_user_id(roblox_log_of(p))]
    if not known:
        # No window has joined a game yet this session (Roblox writes the account into its log at a join), so none
        # can be told apart: take the one that's been open longest. With one saved login they're the same account.
        return [min(players, key=lambda p: getattr(p, "create_time", lambda: 0)())]
    return [p for p in known if roblox_log_user_id(roblox_log_of(p)) == chosen]


def roblox_handoff_watch():
    """While sniping: keep the hand-off ready for the Roblox that's open (its record names it, its key is learned), so
    the first snipe after Roblox starts or restarts is a fast one too."""
    while HANDOFF_STATE["watch"]:
        try:
            players = open_roblox_players()
            several = len(players) > 1
            players = handoff_targets(players)
            if several and HANDOFF_STATE.get("several") is not True:
                HANDOFF_STATE["several"] = True  # said once
                logging.info("Fast Join: several Roblox are open (multi-instance): only the snipe account's one gets "
                             "the links and learns the link key" + ("" if players else "; it isn't among them"))
            elif not several:
                HANDOFF_STATE["several"] = False
            if players:
                player = players[0]
                pid, exe = getattr(player, "pid", None), roblox_executable_of(player)
                if HANDOFF_STATE.get("seen") != pid:  # said for every Roblox that's open while sniping, once
                    HANDOFF_STATE["seen"] = pid
                    logging.info("Fast Join: watching the open Roblox: "
                                 + (roblox_handoff_status() if handoff_windows() else f"Roblox pid {pid}"))
                if not roblox_open_for(player, HANDOFF_READY_SECONDS):
                    # it may be ready sooner (its record names it, its window is up): tried, but a miss isn't held
                    # against a Roblox that young
                    young = True
                else:
                    young = False
                if not roblox_open_for(player, HANDOFF_TRY_SECONDS):
                    why = f"it started under {HANDOFF_TRY_SECONDS:.0f} s ago"
                elif not exe:
                    why = "its program isn't known"
                elif HANDOFF_STATE["learning"] is not None or roblox_handoff_ready(pid):
                    why = None
                elif HANDOFF_STATE["failures"].get(pid, 0) >= 2:
                    why = "it refused the app's own link message twice"
                elif not roblox_handoff_repair(exe, pid):
                    why = f"its link record or window isn't there yet{' (still starting)' if young else ''}"
                else:
                    why = None
                    threading.Thread(target=roblox_handoff_learn, args=(exe, pid, not young), daemon=True,
                                     name="HandoffKey").start()
                if why and HANDOFF_STATE.get("waiting") != (pid, why):  # said once per Roblox and reason
                    HANDOFF_STATE["waiting"] = (pid, why)
                    logging.info(f"Fast Join: the open Roblox's link key isn't learned yet: {why}")
        except Exception as e:
            logging.warning(f"Hand-off watch stopped for a moment ({type(e).__name__})")
        for _ in range(10):  # still answers to Stop within half a second
            if not HANDOFF_STATE["watch"]:
                break
            time.sleep(0.05)


def roblox_handoff_status():
    """One short line for the log: the Roblox that's open, where it is, and whether its link key is known."""
    try:
        players = open_roblox_players()
        if len(players) != 1:
            return f"Roblox open: {len(players)} (links go by Roblox's helper, or Roblox starts straight into the server)"
        pid = getattr(players[0], "pid", None)
        exe = roblox_executable_of(players[0])
        state = roblox_log_state(roblox_log_of(players[0])) if roblox_log_of(players[0]) else None
        where = "state unknown" if not state else "in a game" if state["in_game"] else \
            "at its home screen" if state["ready"] or roblox_open_for(players[0], MainWindow.HOME_READY_SECONDS) \
            else "still starting"
        if HANDOFF_STATE["failures"].get(pid, 0) >= 2:
            key = "refused the app's own link message twice: helper used"
        elif pid in HANDOFF_STATE["refused"]:
            key = "refused once: learned again"
        elif roblox_handoff_ready(pid):
            key = f"known ({len(HANDOFF_KEYS[pid]['key'])} bytes)"
        else:
            key = "not yet (snipes use the usual helper until it's learned)"
        return (f"Roblox open: 1 (pid {pid}, {where}, started {time.time() - players[0].create_time():.0f} s ago, "
                f"{roblox_source(exe) or '?'}), link key: {key}, "
                f"record names it: {'yes' if handoff_record_pid(exe) == pid else 'no' if exe else '?'}")
    except Exception as e:
        return f"Roblox state unknown ({type(e).__name__})"


def roblox_handoff_prepare(say=True):
    """The watch that keeps the link hand-off ready: it runs for as long as the app is open, whether sniping is
    started or not (a snipe, Quick join or Test join all need the key, and learning it needs neither). Started once;
    later calls only say how the hand-off stands."""
    if not handoff_windows():
        return
    alive = HANDOFF_STATE.get("thread") is not None and HANDOFF_STATE["thread"].is_alive()
    HANDOFF_STATE["watch"] = True
    if say:
        logging.info(f"Fast Join: {roblox_handoff_status()}")
    if not alive:
        HANDOFF_STATE["thread"] = threading.Thread(target=roblox_handoff_watch, daemon=True, name="HandoffWatch")
        HANDOFF_STATE["thread"].start()


def send_link_to_open_roblox(executable, uri, direct=True):
    """Hand the link to the open Roblox: with the app's own message when its key is known (10 ms), else with Roblox's
    helper (a second RobloxPlayerBeta.exe given the link; it needs 3-5 s to start). direct False: a link that must not
    reach Roblox before it has started leaving its game goes by the helper, which is slow enough on its own."""
    asked = time.time()
    if direct and roblox_handoff_deliver(str(executable), uri):
        logging.info(f"Fast Join: handed the link to the open Roblox directly ({(time.time() - asked) * 1000:.0f} ms)")
        return
    HANDOFF_STATE["last_way"] = "helper"
    # The helper spends ~2-5 s starting (Roblox's own start-up, CPU-heavy): high priority gets it ahead of the open
    # Roblox windows from its first instruction.
    pid = start_as_user(roblox_uri_command(executable, uri), high=True)
    ROBLOX_LINK_HELPERS.add(pid)
    try:  # where the hand-off time goes: Windows starting the helper (antivirus scans happen here) vs. the helper itself
        started = psutil.Process(pid).create_time() if pid else None
    except (psutil.Error, OSError):
        started = None
    logging.info(f"Link helper: start call took {time.time() - asked:.2f} s"
                 + (f", process created {started - asked:+.2f} s after asking" if started else ""))


def player_flag(executable):
    """How a bootstrapper is told to start Roblox Player. Froststrap 2 (a rewrite with a new command line) takes
    "--player" and rejects Bloxstrap's "-player"; Bloxstrap, Fishstrap and Froststrap 1 take "-player"."""
    exe = Path(str(executable))
    if exe.name.lower() == "froststrap.exe" and (exe.parent / "Update.exe").exists() and (exe.parent / "current").is_dir():
        return "--player"  # Froststrap 2 is installed with its own updater next to it
    return "-player"


def roblox_uri_command(executable, uri):
    """Build a launch command for the selected target; bootstrapper selections must go through the bootstrapper."""
    selected = CONFIG_DATA.get("override_protocol_path", "")
    kind = CONFIG_DATA.get("override_protocol_type", "")
    is_selected_bootstrapper = (
        CONFIG_DATA.get("override_protocol_enabled") and kind == "bootstrapper" and selected and
        os.path.normcase(os.path.normpath(str(selected))) == os.path.normcase(os.path.normpath(str(executable)))
    )
    if not is_selected_bootstrapper:
        return [str(executable), str(uri)]
    if player_flag(executable) == "--player":
        return [str(executable), str(uri)]  # Froststrap 2 reads a roblox:// link given first as a Player launch
    return [str(executable), "-player", str(uri)]


def open_roblox_players():
    """The Roblox Player processes that are real Roblox windows (not our link helpers)."""
    players = [p for p in psutil.process_iter(["name", "exe"]) if (p.info.get("name") or "") == "RobloxPlayerBeta.exe"]
    ROBLOX_LINK_HELPERS.intersection_update(getattr(p, "pid", None) for p in players)  # forget helpers that have quit
    api = handoff_windows() if ROBLOX_LINK_HELPERS else None
    if api:  # a helper whose link reached no open Roblox becomes a real Roblox: it has Roblox's own window
        ROBLOX_LINK_HELPERS.difference_update([pid for pid in ROBLOX_LINK_HELPERS if api.main_window(pid)])
    return [p for p in players if getattr(p, "pid", None) not in ROBLOX_LINK_HELPERS or getattr(p, "pid", None) is None]


def roblox_open_for(proc, seconds):
    """True when this Roblox has been running at least `seconds` (Roblox 0.750 takes links ~10 s after it starts)."""
    try:
        return time.time() - proc.create_time() >= seconds
    except (psutil.Error, OSError, AttributeError, TypeError):
        return False


def roblox_executable_of(proc):
    """The exact Player executable for a running client, including bootstrapper-managed installs."""
    try:
        executable = proc.exe()
    except (psutil.Error, OSError, AttributeError):
        executable = getattr(proc, "info", {}).get("exe")
    if executable and os.path.isfile(executable) and os.path.basename(executable).lower() == "robloxplayerbeta.exe":
        return executable
    return None


ROBLOX_SOURCES = (("froststrap", "Froststrap"), ("fishstrap", "Fishstrap"), ("bloxstrap", "Bloxstrap"),
                  ("windowsapps", "Microsoft Store"), ("\\roblox\\versions", "Roblox Player"))


def roblox_source(path):
    """Which Roblox a path belongs to: Roblox Player (from roblox.com), Bloxstrap, Fishstrap, Froststrap, Microsoft
    Store, or None. Several open Roblox should all come from one of these, never a mix."""
    low = os.path.normcase(str(path or "")).replace("/", "\\")
    for key, name in ROBLOX_SOURCES:
        if key in low:
            return name
    return None


# Bootstrapper settings worth seeing in a bug report (nothing private: no cookies, no account data).
BOOTSTRAPPER_KEYS = ("ConfirmLaunches", "MultiInstanceLaunching", "Channel", "PlayerChannel", "UpdateRoblox",
                     "BackgroundUpdatesEnabled", "PlayerVersionOverrideEnabled", "ForceRobloxReinstallation",
                     "UseFastFlagManager", "EnableBetterMatchmaking", "SelectedRegion", "AllowCookieAccess")


def bootstrapper_lines(local=None, roaming=None):
    """One log line per installed Bloxstrap / Fishstrap / Froststrap: version, where its Roblox is, and the
    settings that change how snipes start. "Confirm launches" on means it asks before closing an open Roblox,
    which stops a snipe until someone clicks."""
    local = Path(local or os.environ.get("LOCALAPPDATA", ""))
    roaming = Path(roaming or os.environ.get("APPDATA", ""))
    lines = []
    for name in ("Bloxstrap", "Fishstrap", "Froststrap"):
        exe = next((d / f"{name}.exe" for d in (local / name, roaming / name) if (d / f"{name}.exe").exists()), None)
        if not exe:
            continue
        version = "?"
        sq = exe.parent / "current" / "sq.version"  # Froststrap 2 installs with its own updater
        try:
            if sq.exists():
                version = re.search(r"<version>([^<]+)</version>", sq.read_text(encoding="utf-8", errors="replace")).group(1)
        except (OSError, AttributeError):
            pass
        data_dirs = [d for d in (roaming / name, local / name) if d.is_dir()]
        settings_file = next((d / "Settings.json" for d in data_dirs if (d / "Settings.json").exists()), None)
        settings, note = {}, "Settings.json not made yet (its defaults: Confirm launches on)"
        if settings_file:
            try:
                raw = json.loads(settings_file.read_text(encoding="utf-8-sig"))
                settings = {k: raw[k] for k in BOOTSTRAPPER_KEYS if k in raw}
                note = "settings " + json.dumps(settings, sort_keys=True, default=str)
            except (OSError, ValueError) as e:
                note = f"Settings.json unreadable ({type(e).__name__})"
        builds = sorted(p.name for d in data_dirs for p in (d / "Versions").glob("version-*")
                        if (p / "RobloxPlayerBeta.exe").exists()) if data_dirs else []
        confirm = settings.get("ConfirmLaunches", True)
        lines.append(f"{name} {version} at {exe.parent.name}\\{exe.name} · Player argument {player_flag(exe)} · "
                     f"Roblox builds {', '.join(builds) or 'none'} · {note}"
                     + (" · WARNING: Confirm launches is on, a snipe through it while Roblox is open waits for a click"
                        if confirm else ""))
    return lines


# Bootstrapper settings that stop a snipe with a pop-up waiting for a click, and the value that doesn't.
# ConfirmLaunches: "Roblox is already open, close it?" (Cancel by default) when a snipe starts Roblox.
# ChannelChangeMode: "Roblox changed channel, switch?" before launching (Froststrap: Automatic = 0).
SNIPE_BLOCKING = {"ConfirmLaunches": False}
CHANNEL_AUTOMATIC = {"Froststrap": ("ChannelChangeMode", "Automatic", 0)}


def fix_bootstrapper_settings(local=None, roaming=None):
    """Turn off the bootstrapper settings that block snipes with a pop-up. Returns what couldn't be changed, as
    instructions for the user. The first change keeps a copy of their file (Settings.json.before-sniffer)."""
    local = Path(local or os.environ.get("LOCALAPPDATA", ""))
    roaming = Path(roaming or os.environ.get("APPDATA", ""))
    todo = []
    for name in ("Bloxstrap", "Fishstrap", "Froststrap"):
        if not any((d / name / f"{name}.exe").exists() for d in (local, roaming)):
            continue
        settings_file = next((d / name / "Settings.json" for d in (roaming, local) if (d / name / "Settings.json").exists()), None)
        if not settings_file:
            todo.append(f"{name}: open {name}, go to its Bootstrapper settings and turn off \"Confirm launches\" "
                        "(it would stop snipes with a pop-up)")
            continue
        try:
            text = settings_file.read_text(encoding="utf-8-sig")
            data = json.loads(text)
            changed = [k for k, v in SNIPE_BLOCKING.items() if data.get(k, True) != v]
            for k in changed:
                data[k] = SNIPE_BLOCKING[k]
            key, word, number = CHANNEL_AUTOMATIC.get(name, (None, None, None))
            if key and key in data and data[key] not in (word, number):
                data[key] = word if isinstance(data[key], str) else number  # keep the file's own format
                changed.append(key)
            if changed:
                backup = settings_file.with_name("Settings.json.before-sniffer")
                if not backup.exists():
                    backup.write_text(text, encoding="utf-8")
                tmp = settings_file.with_name("Settings.json.sniffer-tmp")
                tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
                os.replace(tmp, settings_file)
                logging.info(f"{name}: turned off what blocks snipes ({', '.join(changed)})")
        except (OSError, ValueError) as e:
            logging.warning(f"{name}: couldn't change its settings ({type(e).__name__})")
            todo.append(f"{name}: turn off \"Confirm launches\" in its Bootstrapper settings (it would stop snipes "
                        "with a pop-up)")
    return todo


LEAVE_EVENTS = (("leave", "leaveUGCGameInternal"), ("disconnect", "Client:Disconnect"),
                ("link accepted", "receiving deeplink"), ("join", "! Joining game"))


def roblox_leave_events(path, since):
    """Roblox's own times for one leave and join, from its log (read once, never waits): when it started leaving,
    closed the server connection, finished cleaning up the old game (the second Client:Disconnect), accepted the
    link and asked to join. Measures where an in-game snipe's time goes (see docs/leave-latency-investigation.md)."""
    found = {}
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 524_288))
            lines = f.read().split(b"\n")[1:]
    except OSError:
        return found
    for raw in lines:
        line = raw.decode("utf-8", errors="ignore")
        for name, needle in LEAVE_EVENTS:
            if needle in line:
                t = _roblox_line_time(line)
                if t is None or t < since:
                    continue
                if name == "disconnect":
                    name = "cleaned up" if "connection closed" in found else "connection closed"
                if name not in found:
                    found[name] = t
    return found


def wait_for_roblox_log(path, needle, since, timeout):
    """Time of the first log line containing `needle` (or any of a tuple of them) written at or after `since`,
    or None after `timeout` s."""
    deadline = time.time() + timeout
    keys = [n.encode("utf-8") for n in (needle if isinstance(needle, tuple) else (needle,))]
    try:
        f = open(path, "rb")
    except OSError:
        return None
    with f:  # read what's there (last 256 KB), then only the new lines Roblox adds, every 20 ms
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 262_144))
        pending, first = b"", True
        while True:
            pending += f.read()
            lines = pending.split(b"\n")
            pending = lines.pop()  # a line Roblox is still writing
            if first:
                lines, first = lines[1:], False  # the first may be cut in half by the seek
            for raw in lines:
                if any(key in raw for key in keys):
                    t = _roblox_line_time(raw.decode("utf-8", errors="ignore"))
                    if t is not None and t >= since:
                        return t
            if time.time() >= deadline:
                return None
            time.sleep(0.02)


_log_of_cache = {}  # (pid, start time) -> the log that Roblox process writes (it never changes while it runs)


def roblox_log_of(proc):
    """The log file a running Roblox Player is writing (Roblox keeps it open), or None.
    Asking Windows for a process's open files takes ~0.3 s, so the answer is kept per process."""
    try:
        key = (proc.pid, proc.create_time())
    except (psutil.Error, OSError, AttributeError):
        key = None
    cached = _log_of_cache.get(key) if key else None
    if cached is not None and cached.exists():
        return cached
    try:
        for f in proc.open_files():
            name = os.path.basename(f.path)
            if "_Player_" in name and name.endswith("_last.log") and "CrashHandler" not in name:
                if key:
                    if len(_log_of_cache) > 32:
                        _log_of_cache.clear()
                    _log_of_cache[key] = Path(f.path)
                return Path(f.path)
    except (psutil.Error, OSError, AttributeError):
        pass
    return None


_log_user_cache = {}  # log path -> (bytes read so far, last user id found)
_LOG_USER_ID = re.compile(rb"\buserid:(\d+)")


def roblox_log_user_id(path):
    """The Roblox account a Player instance is logged into, from its log (written each time it joins a game).
    The whole log counts (a join hours ago is still the account), read once and then only what Roblox added."""
    key = str(path)
    offset, user_id = _log_user_cache.get(key, (0, None))
    try:
        size = os.path.getsize(path)
        if size < offset:  # a new log under the same name: start over
            offset, user_id = 0, None
        if size > offset:
            with open(path, "rb") as f:
                f.seek(offset)
                data = f.read(size - offset)
            end = data.rfind(b"\n") + 1  # whole lines only
            found = _LOG_USER_ID.findall(data, 0, end)
            if found:
                user_id = found[-1].decode()
            offset += end
    except OSError:
        return user_id
    _log_user_cache[key] = (offset, user_id)
    return user_id


# Windows low-level input hooks: while a snipe drives Roblox (bring it to the front, Esc -> L -> Enter, hand over
# the link), the user's own key presses and mouse clicks are held back so they can't break it. The mouse still
# moves and scrolls freely.
# Input the app sends itself is marked "injected" by Windows and still goes through. Key-ups and button-ups are
# never blocked (blocking them would leave keys stuck down). Ctrl+Alt+Del can't be blocked by any app.
SHIELD_KEY_DOWNS = {0x0100, 0x0104}  # WM_KEYDOWN, WM_SYSKEYDOWN
SHIELD_MOUSE_BLOCKED = {0x0201, 0x0204, 0x0207, 0x020B}  # left, right, middle and side button downs (not moves/wheel)


def shield_blocks(kind, message, flags):
    """Whether the shield swallows one input event (kind "key" or "mouse")."""
    if kind == "key":
        return message in SHIELD_KEY_DOWNS and not flags & 0x10  # LLKHF_INJECTED
    return message in SHIELD_MOUSE_BLOCKED and not flags & 0x01  # LLMHF_INJECTED


class InputShield:
    MAX_SECONDS = 8.0  # hard limit, whatever happens

    def __init__(self):
        self._until = 0.0
        self._thread = None
        self._lock = threading.Lock()

    @property
    def active(self):
        return time.time() < self._until

    def hold(self, seconds):
        if platform.system() != "Windows":
            return
        with self._lock:
            self._until = time.time() + min(seconds, self.MAX_SECONDS)
            if self._thread is None:  # the hook thread clears this itself, under the same lock, when it stops
                ready = threading.Event()
                self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True, name="InputShield")
                self._thread.start()
                ready.wait(0.5)  # hooks are in place before the app starts pressing keys

    def release(self):
        self._until = 0.0

    def _run(self, ready):
        try:
            self._hook_loop(ready)
        finally:
            ready.set()
            with self._lock:  # also after an error: a later hold() must be able to start a new thread
                if self._thread is threading.current_thread():
                    self._thread = None

    def _hook_loop(self, ready):
        import ctypes.wintypes as wt
        user32 = ctypes.WinDLL("user32", use_last_error=True)  # own instance: don't change other libraries' argtypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
        user32.MsgWaitForMultipleObjects.argtypes = [wt.DWORD, ctypes.c_void_p, wt.BOOL, wt.DWORD, wt.DWORD]
        kernel32.GetModuleHandleW.restype = wt.HMODULE

        def make(kind, flags_offset):
            def proc(code, message, lparam):
                if code == 0 and self.active:
                    flags = ctypes.c_uint32.from_address(lparam + flags_offset).value
                    if shield_blocks(kind, message, flags):
                        return 1
                return user32.CallNextHookEx(None, code, message, lparam)
            return HOOKPROC(proc)
        key_proc, mouse_proc = make("key", 8), make("mouse", 12)  # flags offsets in KBDLLHOOKSTRUCT / MSLLHOOKSTRUCT
        module = kernel32.GetModuleHandleW(None)
        hooks = [user32.SetWindowsHookExW(13, key_proc, module, 0), user32.SetWindowsHookExW(14, mouse_proc, module, 0)]
        ready.set()
        if not all(hooks):
            logging.warning("Input shield: Windows refused the input hooks")
        try:
            msg = wt.MSG()
            while True:
                if not self.active:
                    with self._lock:  # a hold() arriving now either sees this thread still running or starts a new one
                        if not self.active:
                            self._thread = None
                            break
                user32.MsgWaitForMultipleObjects(0, None, False, 15, 0x04FF)  # QS_ALLINPUT
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE; runs the hook callbacks
                    pass
        finally:
            for hook in hooks:
                if hook:
                    user32.UnhookWindowsHookEx(hook)


INPUT_SHIELD = InputShield()
LINK_CHECKER = roblox_speed.LinkChecker()


def open_roblox_log():
    """The log the open Roblox writes (asked from the process itself); the newest log file only as a fallback.
    (A helper Roblox that carries a link writes its own small log, which can briefly be the newest file.)"""
    players = open_roblox_players() if platform.system() == "Windows" else []
    if len(players) == 1:
        log = roblox_log_of(players[0])
        if log is not None:
            return log
    return latest_roblox_log()


def running_processes():
    for proc in psutil.process_iter(['name', 'exe']):
        try:
            yield proc.info.get('name') or "", proc.info.get('exe') or ""
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

STORE_LAUNCH_SCRIPT = r"""
param($family, $uri)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.System.Launcher, Windows.System, ContentType = WindowsRuntime]
$options = [Windows.System.LauncherOptions, Windows.System, ContentType = WindowsRuntime]::new()
$options.TargetApplicationPackageFamilyName = $family
$operation = [Windows.System.Launcher]::LaunchUriAsync([Uri]$uri, $options)
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$task = $asTask.MakeGenericMethod([bool]).Invoke($null, @($operation))
if ($task.Wait(10000) -and $task.Result) { exit 0 } else { exit 1 }
"""

def launch_uri_in_store_app(family, uri):
    # Opens the roblox:// link in that specific Store app instead of the default (Player) handler.
    if not re.fullmatch(r"[A-Za-z0-9._]+", family or "") or not re.fullmatch(r"[A-Za-z0-9+.-]+://[^'\s]*", uri or ""):
        return False
    command = "& {" + STORE_LAUNCH_SCRIPT + "} '" + family + "' '" + uri + "'"
    args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    if RUNNING_AS_ADMIN:  # a Store app is activated as you, like any normal launch
        try:
            done = _start_with_shell_token([shutil.which("powershell") or "powershell.exe"] + args[1:], wait=20, hidden=True)
        except Exception as e:
            done = None
            logging.warning(f"Microsoft Store Roblox: couldn't start as you ({type(e).__name__})")
        if done:
            return done[1] == 0
    try:
        result = subprocess.run(args,
                                capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.returncode == 0
    except Exception as e:
        logging.error(f"Microsoft Store Roblox launch error: {type(e).__name__}")
        return False

def ui_transparency():
    # Background transparency in percent (0 = solid, 90 = most see-through).
    value = CONFIG_DATA.get("ui_transparency")
    if value is None:
        return 30 if CONFIG_DATA.get("semi_transparent_background") else 15  # default for new users: 15%
    try:
        return min(100, max(0, int(value)))
    except (TypeError, ValueError):
        return 0

def ui_blur():
    """How frosted the glass panels are over a picture, 0-100 (0 = the picture stays sharp behind them)."""
    try:
        return min(100, max(0, int(CONFIG_DATA.get("ui_blur", 10))))
    except (TypeError, ValueError):
        return 10

def notif_transparency():
    """Notification card transparency in percent, 0-100 (0 = default look, 100 = most see-through while readable)."""
    return _notif_transparency(CONFIG_DATA)

def notif_blur():
    """Notification card backdrop blur in percent, 0-100 (0 = off, 1-50 = standard blur, 51-100 = heavier frost)."""
    return _notif_blur(CONFIG_DATA)

def menu_opacity():
    # The user's menu opacity (0..1), from the UI Transparency slider.
    return (100 - ui_transparency()) / 100



# ---------------- themes: appearance (like Discord's Light/Ash/Dark/Onyx) x accent color x gradient ----------------
APPEARANCES = ("Dark", "Ash", "Onyx", "Cozy", "Light", "Sync with Windows")
ACCENTS = {  # name: (accent, deeper partner used for gradients)
    "Sakura": ("#e8739f", "#b04e86"),
    "Lavender": ("#9b7bea", "#6d55c9"),
    "Ocean": ("#4f9cf0", "#2f6fd0"),
    "Aurora": ("#3fc7a0", "#1f9a86"),
    "Ember": ("#f08a4b", "#d0573a"),
    "Gold": ("#e0b44c", "#b8862a"),
    "Graphite": ("#9aa3b5", "#6b7385"),
    "Cozy": ("#caa9e0", "#91b1f0"),  # lavender + soft blue, like the Cozytile bar
}
DEFAULT_APPEARANCE, DEFAULT_ACCENT = "Onyx", "Sakura"
_theme_cache = {}

def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))

def _hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))

def _luminance(rgb):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def accent_pair(accent_name):
    # (accent, deeper partner) as RGB; a custom colour gets its partner by darkening it.
    if accent_name == "Custom":
        try:
            custom = _hex_rgb(QColor(CONFIG_DATA.get("ui_custom_accent") or "#e8739f").name())
        except Exception:
            custom = _hex_rgb("#e8739f")
        return custom, _mix(custom, (0, 0, 0), 0.25)
    return tuple(_hex_rgb(c) for c in ACCENTS.get(accent_name, ACCENTS[DEFAULT_ACCENT]))

def resolved_appearance():
    mode = CONFIG_DATA.get("ui_appearance", DEFAULT_APPEARANCE)
    if mode not in APPEARANCES:
        mode = DEFAULT_APPEARANCE
    if mode == "Sync with Windows":
        app = QApplication.instance()
        try:
            return "Light" if app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Light else "Dark"
        except Exception:
            return "Dark"
    return mode

def theme():
    # Colour tokens for the current appearance + accent; everything painted or styled reads from here.
    accent_name = CONFIG_DATA.get("ui_accent", DEFAULT_ACCENT)
    if accent_name not in ACCENTS and accent_name != "Custom":
        accent_name = DEFAULT_ACCENT
    return theme_for(resolved_appearance(), accent_name, bool(CONFIG_DATA.get("ui_gradient", True)))

def theme_for(mode, accent_name, gradient):
    # Tokens for any combination (the theme picker previews themes without switching to them).
    custom = CONFIG_DATA.get("ui_custom_accent") if accent_name == "Custom" else None
    key = (mode, accent_name, gradient, custom)
    if key in _theme_cache:
        return _theme_cache[key]
    a, a2 = accent_pair(accent_name)
    white, black = (255, 255, 255), (0, 0, 0)
    t = {"key": key, "mode": mode, "light": mode == "Light", "gradient": key[2], "accent": a, "accent2": a2,
         "accent_hover": _mix(a, white, 0.16), "accent2_hover": _mix(a2, white, 0.14),
         "accent_pressed": _mix(a, black, 0.12), "accent_disabled": _mix(a, (110, 110, 120), 0.55),
         "accent2_disabled": _mix(a2, (80, 80, 90), 0.55), "soft": _mix(a, white, 0.4)}
    # text on a solid accent: whichever of white / near-black reads better (gold and teal need dark text)
    # white needs ~2.8:1 against the accent (bold button text); Sakura/Ocean/Lavender keep white, the rest get dark text
    t["on_accent"] = white if 1.05 / (_luminance(a) + 0.05) >= 2.8 else (24, 22, 28)
    if mode == "Dark":
        t.update(base=(_mix((10, 8, 14), a2, 0.10), _mix((20, 14, 26), a2, 0.16), _mix((12, 9, 18), a2, 0.12)),
                 nebula=0.72, stars=1.0, glass=_mix((20, 12, 24), a2, 0.10), popover=_mix((26, 20, 32), a2, 0.12),
                 ink=_mix(white, a, 0.05), tint=_mix(white, a, 0.22), control_off=_mix((50, 42, 58), a2, 0.16))
    elif mode == "Ash":
        t.update(base=((40, 42, 48), (50, 52, 59), (42, 44, 51)), nebula=0.25, stars=0.5, glass=(46, 48, 54),
                 popover=(54, 56, 63), ink=(236, 237, 241), tint=_mix((214, 216, 224), a, 0.12), control_off=(80, 83, 92))
    elif mode == "Onyx":
        t.update(base=((2, 2, 4), (8, 8, 11), (4, 4, 6)), nebula=0.22, stars=0.85, glass=(13, 13, 16),
                 popover=(22, 22, 26), ink=(232, 232, 236), tint=_mix((206, 208, 216), a, 0.12), control_off=(54, 54, 62))
    elif mode == "Cozy":  # Cozytile colours: #1E2128 / #282738 background, #353446 panels, #ABB2BF text
        t.update(base=((30, 33, 40), (40, 39, 56), (30, 33, 40)), nebula=0.3, stars=0.7, glass=(53, 52, 70),
                 popover=(40, 39, 56), ink=(171, 178, 191), tint=_mix((171, 178, 191), a, 0.25), control_off=(75, 72, 98))
    else:  # Light
        t.update(base=(_mix((246, 245, 249), a, 0.05), _mix((236, 233, 242), a, 0.09), _mix((248, 247, 250), a, 0.04)),
                 nebula=0.32, stars=0.0, glass=white, popover=(252, 251, 253), ink=(28, 24, 34),
                 tint=_mix((68, 62, 78), a2, 0.25), control_off=(204, 201, 210))
    t["status"] = ({"#55ff55": "#1a7f37", "#4caf50": "#1a7f37", "#ff5555": "#cf222e", "#ff9800": "#9a6700", "#f57736": "#bc4c00"}
                   if t["light"] else
                   {"#55ff55": "#3fb950", "#4caf50": "#3fb950", "#ff5555": "#f85149", "#ff9800": "#d29922", "#f57736": "#f0883e"})
    _theme_cache[key] = t
    return t

def qcolor(rgb, alpha=255):
    return QColor(rgb[0], rgb[1], rgb[2], int(alpha))

# The app's styles were written in Sakura pink; each theme swaps these for its own colours.
SAKURA_ROLES = {"#e8739f": "accent", "#b04e86": "accent2", "#f28db3": "accent_hover", "#c25e96": "accent2_hover",
                "#cf5f8a": "accent_pressed", "#9e5675": "accent_disabled", "#943f72": "accent2_disabled",
                "#7e3561": "accent2_disabled", "#f6a5c8": "soft", "#5a3a4c": "accent2_disabled"}
_THEME_COLOR = re.compile(r'#[0-9a-fA-F]{6}(?![0-9a-fA-F])|#[0-9a-fA-F]{3}(?![0-9a-fA-F])'
                          r'|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*(?:,\s*[\d.]+\s*)?\)|(?<![-\w])white(?![-\w])')
_GRADIENT = re.compile(r'qlineargradient\([^)]*?stop:\s*0\s+(#[0-9a-fA-F]{6})[^)]*\)')

def _parse_color(token):
    if token == "white":
        return (255, 255, 255), None
    if token.startswith("#"):
        h = token[1:] if len(token) == 7 else "".join(ch * 2 for ch in token[1:])
        return _hex_rgb(h), None
    nums = [float(n) for n in re.findall(r'[\d.]+', token)]
    return tuple(int(n) for n in nums[:3]), (nums[3] if len(nums) > 3 else None)

def _fmt_color(rgb, alpha):
    if alpha is None:
        return "#%02x%02x%02x" % rgb
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {round(alpha * 255) if alpha <= 1 else int(alpha)})"

def _map_color(token, t):
    rgb, alpha = _parse_color(token)
    low = _fmt_color(rgb, None)
    if low in SAKURA_ROLES:
        return _fmt_color(t[SAKURA_ROLES[low]], alpha)
    if low in t["status"]:
        return _fmt_color(_hex_rgb(t["status"][low]), alpha)
    r, g, b = rgb
    if (r, g, b) == (232, 115, 159):
        return _fmt_color(t["accent"], alpha)
    if (r, g, b) == (176, 78, 134):
        return _fmt_color(t["accent2"], alpha)
    if r >= 200 and g >= 150 and b >= 170 and r - g >= 8 and b - g >= 4:  # pink-tinted whites: rims, captions, soft text
        return _fmt_color(t["tint"] if alpha is not None else t["ink"], alpha)
    if max(rgb) < 70 and r - g >= 8 and b - g >= 8:  # pink-tinted dark surfaces: menus, dialogs, tooltips
        return _fmt_color(t["popover"], alpha)
    return token

def _neutral_text(rgb):
    return max(rgb) - min(rgb) <= 12

def theme_css(css):
    # Recolour a stylesheet for the current theme: accent family, status colours, light-mode text, gradient switch.
    if not css:
        return css
    t = theme()
    accent_hexes = {_fmt_color(t[k], None) for k in ("accent", "accent2", "accent_hover", "accent2_hover",
                                                     "accent_pressed", "accent_disabled", "accent2_disabled")}

    def block(selector, decls):
        decls = _THEME_COLOR.sub(lambda m: _map_color(m.group(0), t), decls)
        if "QSlider::handle" not in selector:  # slider handles stay round
            decls = re.sub(r'((?:border(?:-top|-bottom)?(?:-left|-right)?-radius)\s*:\s*)(\d+)px',
                           lambda m: f"{m.group(1)}{min(int(m.group(2)), 6)}px", decls)  # tiling look: corners at most 6px
        if "QHeaderView::section" in selector:  # rounded header cells left notches between columns
            decls = re.sub(r'border(?:-top|-bottom)?(?:-left|-right)?-radius\s*:\s*[^;]+;?', '', decls)
        if not t["gradient"]:
            decls = _GRADIENT.sub(lambda m: m.group(1), decls)  # Gradient switch off: every gradient becomes flat
        bg = re.search(r'background(?:-color)?\s*:\s*([^;]+)', decls)
        on_accent = bool(bg) and ("qlineargradient" in bg.group(1) or any(h in bg.group(1).lower() for h in accent_hexes))

        def text(m):
            rgb, alpha = _parse_color(m.group(2))
            if not _neutral_text(rgb):
                return m.group(0)
            if on_accent and max(rgb) >= 200:
                return m.group(1) + _fmt_color(t["on_accent"], alpha)
            if t["light"] and not on_accent and max(rgb) >= 128:  # only light text needs darkening (already-dark ink stays)
                v = max(20, min(125, 255 - max(rgb)))
                return m.group(1) + _fmt_color((v, v, v + 4), alpha)
            return m.group(0)
        return re.sub(r'((?<![-\w])color\s*:\s*)(' + _THEME_COLOR.pattern + r')', text, decls)

    if "{" not in css:
        return block("", css)
    return re.sub(r'([^{}]*)\{([^{}]*)\}', lambda m: m.group(1) + "{" + block(m.group(1), m.group(2)) + "}", css)

def full_css(css):
    return glass_css(theme_css(css))

# The design system reads the theme from here (ui/ never imports main.py).
DS.connect(theme=lambda: theme(), font_scale=lambda: UI_FONT_SCALE,
           raw_set_style_sheet=_original_set_style_sheet, appearance=lambda: resolved_appearance(),
           family=lambda: CONFIG_DATA.get("ui_font_family") or "Inter",
           surface_alpha=lambda: 1.0 if solid_ui() else menu_opacity(),  # 0 % solid ... 100 % fully clear
           biome_colors=lambda: CONFIG_DATA.get("biome_colors") or {})  # colours picked on Keywords

def ink_svg(svg_bytes):
    """A white icon recoloured to the theme's text colour, so it stays visible on the Light theme too."""
    color = "#%02x%02x%02x" % DS.colors()["text"]
    return re.sub(rb'#(?:fff|FFF|ffffff|FFFFFF)(?![0-9a-fA-F])', color.encode(), svg_bytes)

def solid_ui():
    """The default flat look (no wallpaper/galaxy): panels are drawn as plain surfaces from the design tokens."""
    return (CONFIG_DATA.get("ui_wallpaper") or "") == "solid"

def apply_theme():
    # Re-colour the whole app for the chosen appearance / accent / gradient, without a restart.
    app = QApplication.instance()
    if app is None:
        return
    c = DS.colors()  # neutral design-system surfaces for everything that falls back to the palette
    ink, base = qcolor(c["text"]), qcolor(c["layer"])
    pal = QPalette()
    for role, color in ((QPalette.ColorRole.Window, base), (QPalette.ColorRole.WindowText, ink),
                        (QPalette.ColorRole.Base, qcolor(c["layer_alt"])), (QPalette.ColorRole.AlternateBase, base),
                        (QPalette.ColorRole.Text, ink), (QPalette.ColorRole.Button, qcolor(c["layer_alt"])),
                        (QPalette.ColorRole.ButtonText, ink), (QPalette.ColorRole.ToolTipBase, qcolor(c["layer_alt"])),
                        (QPalette.ColorRole.ToolTipText, ink), (QPalette.ColorRole.Highlight, qcolor(c["accent"])),
                        (QPalette.ColorRole.HighlightedText, qcolor(c["on_accent"])), (QPalette.ColorRole.Link, qcolor(c["accent_text"])),
                        (QPalette.ColorRole.PlaceholderText, qcolor(c["text_secondary"]))):
        pal.setColor(role, color)
    app.setPalette(pal)
    if not getattr(app, "_base_sheet_set", False):
        # The app-wide sheet is set once: re-setting it re-polishes every widget (over 1 s per theme change). The
        # few theme-coloured popups (menus, dropdown lists, tooltips, dialogs) are styled when they open instead.
        app.setStyleSheet(full_css(kit_css()) + popup_css())
        app._base_sheet_set = True
    if not getattr(app, "_dialog_styler", None):
        app._dialog_styler = DialogStyler(app)
        app.installEventFilter(app._dialog_styler)
        app._smooth_scroll = SmoothScroll(app)
        app.installEventFilter(app._smooth_scroll)
        if platform.system() == "Windows":
            app._panel_drag = PanelDrag()
            app.installNativeEventFilter(app._panel_drag)
    _glass_cache.clear()
    refresh_ui_fonts()
    for widget in app.allWidgets():
        widget.update()

def reduce_animations():
    return bool(CONFIG_DATA.get("reduce_animations", False))

def _smootherstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * x * (x * (x * 6 - 15) + 10)

GLASS_TINT = (30, 11, 27)
# Shared glass presets: (fill depth as a share of menu opacity, rim strength)
GLASS_PRESETS = {
    "pane": (0.50, 0.16),
    "card": (0.72, 0.15),  # solid-ish panels (tiling look); the UI Transparency slider still fades them
    "raised": (0.62, 0.24),
    "popover": (0.94, 0.22),
    "toast": (0.96, 0.26),
}
PANEL_RADIUS = 6  # tiling look: small, consistent corners
_glass_cache = {}

def paint_glass(painter, rect, preset="card", radius=12, accent_wash=False):
    # Glass is redrawn every galaxy frame, so each look is rendered once into an image and reused.
    rect = QRectF(rect)
    dpr = painter.device().devicePixelRatioF() if painter.device() is not None else 1.0
    key = (round(rect.width()), round(rect.height()), preset, radius, ui_transparency(), dpr, theme()["key"])
    cached = _glass_cache.get(key)
    if cached is None:
        if len(_glass_cache) > 96:
            _glass_cache.clear()
        cached = QPixmap(max(1, round(rect.width() * dpr)), max(1, round(rect.height() * dpr)))
        cached.setDevicePixelRatio(dpr)
        cached.fill(Qt.GlobalColor.transparent)
        p = QPainter(cached)
        _paint_glass_now(p, QRectF(0, 0, rect.width(), rect.height()), preset, radius, accent_wash)
        p.end()
        _glass_cache[key] = cached
    painter.drawPixmap(rect.topLeft(), cached)

def _paint_glass_now(painter, rect, preset, radius, accent_wash):
    # No real backdrop blur: translucent fill + thin light rim, with the galaxy showing through (no noise texture).
    depth, rim = GLASS_PRESETS[preset]
    op = menu_opacity()
    rect = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    t = theme()
    r, g, b = t["glass"]
    alpha = depth * op
    edge = (0, 0, 0) if t["light"] else t["tint"]
    rim *= 0.7 if t["light"] else 1
    if t["gradient"]:
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fill.setColorAt(0, QColor(min(255, r + 10), min(255, g + 8), min(255, b + 10), round(255 * min(1.0, alpha * 1.08))))
        fill.setColorAt(1, QColor(r, g, b, round(255 * alpha * 0.9)))
        painter.fillPath(path, fill)
        rim_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        rim_grad.setColorAt(0, qcolor(edge, 255 * min(1.0, rim * 2.0)))
        rim_grad.setColorAt(0.5, qcolor(edge, 255 * rim * 0.55))
        rim_grad.setColorAt(1, qcolor(edge, 255 * rim * 1.1))
        painter.setPen(QPen(QBrush(rim_grad), 1))
    else:  # flat glass and an even edge
        painter.fillPath(path, QColor(r, g, b, round(255 * alpha)))
        painter.setPen(QPen(qcolor(edge, 255 * rim), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.restore()

class GalaxyBackground(QWidget):
    """Pink galaxy behind the window: base gradient, drifting nebulae, independently drifting twinkling stars,
    a few haloed stars and occasional shooting stars. Each frame is drawn once (soft layers at quarter size)
    and reused for every repaint until the clock moves."""
    FPS = 30  # stars drift slowly at sub-pixel positions, so evenly paced 30 fps is smooth
    IDLE_FPS = 12  # while another window (e.g. Roblox) is focused, to leave CPU for the game
    NEBULA_SCALE = 4  # nebulae are soft, so they are drawn at 1/4 size and smoothly scaled up
    NEBULAE = (  # colour, alpha, radius (share of the window), drift cycle (s), phase
        ((232, 115, 159), 95, 0.62, 35.0, 0.0),
        ((150, 62, 160), 85, 0.70, 41.0, 2.1),
        ((255, 150, 200), 60, 0.48, 47.0, 4.2),
    )
    TINTS = ((255, 238, 247), (255, 214, 234), (236, 216, 255))

    def __init__(self, parent=None, animated=True):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.animated = animated
        self.backplate = None  # the content-area widget (a flat panel in the solid look)
        self.acrylic_panels = []  # (widget, surface token, inset) drawn as frosted glass over a picture or the galaxy
        self.round_window = False  # main window: cut smooth (anti-aliased) rounded corners with a light rim
        self.corner_radius = 10
        self._corner_mask = None
        self.rnd = random.Random()
        # every star has its own depth, drift direction and speed, sway and twinkle rhythm
        self.stars = []
        for _ in range(170):
            depth = self.rnd.random()
            angle = math.radians(200 + self.rnd.uniform(-70, 70))
            speed = 3 + 13 * depth
            self.stars.append((
                self.rnd.uniform(0, 4000), self.rnd.uniform(0, 4000),        # start position
                math.cos(angle) * speed, -math.sin(angle) * speed,           # drift velocity (px/s)
                0.5 + 1.5 * depth * depth,                                    # radius
                80 + 165 * depth,                                             # brightness
                self.rnd.uniform(0.6, 2.4), self.rnd.uniform(0, 6.283),       # twinkle speed, phase
                self.rnd.uniform(1.5, 5.0), self.rnd.uniform(0.15, 0.5),      # sway size (px), sway speed
                self.rnd.randrange(3), 0.04 + 0.3 * depth))                   # tint (theme colour index), window parallax
        self.bright = [(self.rnd.uniform(0, 4000), self.rnd.uniform(0, 4000), self.rnd.uniform(-3, 3),
                        self.rnd.uniform(-2, 2), self.rnd.uniform(0, 6.283)) for _ in range(5)]
        self.t = 12.0  # animation clock (s); only advances while animating, so pausing freezes it
        self.shot = None
        self.next_shot = self.t + self.rnd.uniform(2, 5)
        self.window_pos = QPointF(0, 0)
        self._frame = None
        self._frame_key = None
        self._last_tick = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)  # even frame pacing (coarse timers stutter on Windows)
        self.timer.timeout.connect(self._tick)
        self.sync_animation()

    def is_static(self):
        # Nothing moves on a solid colour, a picture, or a flat galaxy without stars: no need to redraw 30x a second.
        choice = CONFIG_DATA.get("ui_wallpaper") or ""
        if choice == "solid" or self._wallpaper() is not None:
            return True
        return not theme()["gradient"] and not CONFIG_DATA.get("ui_stars", True)

    def sync_animation(self):
        # Still Background (or a background where nothing moves) stops the clock; Reduce Animations covers UI motion.
        if self.animated and not self.is_static():
            if not self.timer.isActive():
                self._last_tick = time.monotonic()
                self.timer.start(1000 // self.FPS)
        else:
            self.timer.stop()
            self.shot = None
            self.update()

    def _tick(self):
        now = time.monotonic()
        dt, self._last_tick = min(0.1, now - self._last_tick), now
        win = self.window()
        if win is None or win.isMinimized() or not win.isVisible():
            return  # minimized or in the tray: everything pauses
        if self.is_static():  # switched to a still background: stop redrawing until something moves again
            self.timer.stop()
            self.update()
            return
        interval = 1000 // (self.FPS if win.isActiveWindow() else self.IDLE_FPS)
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        self.t += dt
        if self.shot and self.t - self.shot[2] > 1.0:
            self.shot = None
        if self.shot is None and self.t >= self.next_shot:
            self.shot = (self.rnd.uniform(0.4, 1.0) * self.width(), self.rnd.uniform(0.0, 0.4) * self.height(), self.t)
            self.next_shot = self.t + self.rnd.uniform(4, 9)
        self.update()

    def set_performance_mode(self, low_performance=True):
        return

    def _plate_rect(self):
        w = self.backplate
        if w is None or not w.isVisible():
            return None
        return QRect(w.mapTo(self.window(), QPoint(0, 0)) - self.mapTo(self.window(), QPoint(0, 0)), w.size())

    def _galaxy_frame(self):
        # The galaxy at full strength for the current clock; rebuilt only when the clock, size or window moved.
        dpr = self.devicePixelRatioF()
        key = (self.t, self.width(), self.height(), dpr, self.window_pos.x(), self.window_pos.y(), self.shot, theme()["key"],
               CONFIG_DATA.get("ui_stars", True), CONFIG_DATA.get("ui_wallpaper", ""))
        if self._frame is not None and key == self._frame_key:
            return self._frame
        if self._frame is None or self._frame.deviceIndependentSize().toSize() != self.size() or self._frame.devicePixelRatio() != dpr:
            self._frame = QImage(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)),
                                 QImage.Format.Format_ARGB32_Premultiplied)
            self._frame.setDevicePixelRatio(dpr)
        p = QPainter(self._frame)
        self._paint_soft_layers(p)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_stars(p)
        p.end()
        self._frame_key = key
        return self._frame

    def _wallpaper(self):
        # Your picture, scaled to cover the window (cached per size), or None.
        path = wallpaper_path(CONFIG_DATA.get("ui_wallpaper") or "")
        dpr = self.devicePixelRatioF()
        key = (path, self.width(), self.height(), dpr)
        if getattr(self, "_wallpaper_key", None) != key:
            self._wallpaper_key, self._wallpaper_img = key, None
            image = QImage(path) if path and os.path.isfile(path) else QImage()
            if not image.isNull():
                # scaled to the screen's real pixels (at 125-150 % Windows scaling the logical size looked blurry)
                w, h = max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr))
                scaled = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                x, y = (scaled.width() - w) // 2, (scaled.height() - h) // 2
                self._wallpaper_img = scaled.copy(x, y, w, h)
                self._wallpaper_img.setDevicePixelRatio(dpr)
        return self._wallpaper_img

    def _paint_soft_layers(self, p):
        # Base gradient + nebulae, drawn small and scaled up smoothly (they are blurry anyway).
        w, h, t = self.width(), self.height(), self.t
        if (CONFIG_DATA.get("ui_wallpaper") or "") == "solid":  # the default: one calm neutral colour
            p.fillRect(QRectF(0, 0, w, h), qcolor(DS.colors()["base"]))
            return
        wallpaper = self._wallpaper()
        if wallpaper is not None:
            p.drawImage(0, 0, wallpaper)
            p.fillRect(QRectF(0, 0, w, h), qcolor(theme()["base"][1], 70))  # light dim so panels read on any picture
            return
        sw, sh = max(1, w // self.NEBULA_SCALE), max(1, h // self.NEBULA_SCALE)
        small = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
        sp = QPainter(small)
        sp.setRenderHint(QPainter.RenderHint.Antialiasing)
        th = theme()
        if not th["gradient"]:  # flat background: one colour, no glow clouds
            sp.fillRect(small.rect(), qcolor(th["base"][1]))
            sp.end()
            p.fillRect(QRectF(0, 0, w, h), qcolor(th["base"][1]))
            return
        base = QLinearGradient(0, 0, sw, sh)
        base.setColorAt(0, qcolor(th["base"][0]))
        base.setColorAt(0.55, qcolor(th["base"][1]))
        base.setColorAt(1, qcolor(th["base"][2]))
        sp.fillRect(small.rect(), base)
        sp.setPen(Qt.PenStyle.NoPen)
        span = max(sw, sh)
        clouds = (th["accent"], th["accent2"], th["soft"])
        for i, (_, a, size, cycle, phase) in enumerate(self.NEBULAE):
            r, g, b = clouds[i]
            a = a * th["nebula"]
            angle = 2 * math.pi * t / cycle + phase
            center = QPointF(sw * (0.5 + 0.32 * math.cos(angle)), sh * (0.5 + 0.28 * math.sin(angle * 0.8 + phase)))
            radius = span * size
            breathe = 0.8 + 0.2 * math.sin(t * 0.5 + phase)  # clouds slowly brighten and fade
            cloud = QRadialGradient(center, radius)
            cloud.setColorAt(0, QColor(r, g, b, round(a * breathe)))
            cloud.setColorAt(0.45, QColor(r, g, b, round(a * breathe / 3)))
            cloud.setColorAt(1, QColor(r, g, b, 0))
            sp.setBrush(QBrush(cloud))
            sp.drawEllipse(center, radius, radius)
        sp.end()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, w, h), small)

    def _paint_stars(self, p):
        w, h, t = self.width(), self.height(), self.t
        fw, fh = w + 20, h + 20  # stars wrap around just outside the edges
        wx, wy = self.window_pos.x(), self.window_pos.y()
        p.setPen(Qt.PenStyle.NoPen)
        sin = math.sin
        th = theme()
        star_tints = ((th["tint"], th["accent2"], th["accent"]) if th["light"]
                      else ((255, 240, 248), _mix((255, 255, 255), th["accent"], 0.25), _mix((255, 255, 255), th["accent2"], 0.2)))
        star_scale = th["stars"]
        if star_scale <= 0 or not CONFIG_DATA.get("ui_stars", True) or self._wallpaper() is not None:
            return  # Light theme, or the Stars switch is off
        for x0, y0, vx, vy, radius, light, tw_speed, tw_phase, sway, sway_speed, tint_index, parallax in self.stars:
            x = (x0 + vx * t + sway * sin(t * sway_speed + tw_phase) - wx * parallax) % fw - 10
            y = (y0 + vy * t + sway * sin(t * sway_speed * 0.8 + tw_phase * 1.7) - wy * parallax) % fh - 10
            alpha = star_scale * light * (0.45 + 0.55 * (0.5 + 0.5 * sin(t * tw_speed + tw_phase)))
            p.setBrush(qcolor(star_tints[tint_index], alpha))
            p.drawEllipse(QPointF(x, y), radius, radius)
        for x0, y0, vx, vy, phase in self.bright:
            center = QPointF((x0 + vx * t - wx * 0.2) % fw - 10, (y0 + vy * t - wy * 0.2) % fh - 10)
            pulse = 0.65 + 0.35 * sin(t * 1.1 + phase)
            if th["gradient"]:  # a soft halo only; the old cross-shaped glints were decoration
                halo = QRadialGradient(center, 12)
                halo.setColorAt(0, qcolor(star_tints[1], 120 * pulse * star_scale))
                halo.setColorAt(1, qcolor(star_tints[1], 0))
                p.setBrush(QBrush(halo))
                p.drawEllipse(center, 12, 12)
            p.setBrush(qcolor(star_tints[0], 230 * star_scale))
            p.drawEllipse(center, 1.5, 1.5)
        if self.shot:
            sx, sy, start = self.shot
            k = (t - start) / 0.9
            if 0 <= k <= 1:
                head = QPointF(sx - 430 * k * 0.87, sy + 430 * k * 0.5)
                tail = QPointF(head.x() + 140 * 0.87, head.y() - 140 * 0.5)
                fade = math.sin(math.pi * k)
                if th["gradient"]:
                    streak = QLinearGradient(head, tail)
                    streak.setColorAt(0, qcolor(star_tints[0], 235 * fade * star_scale))
                    streak.setColorAt(1, qcolor(star_tints[1], 0))
                    brush = QBrush(streak)
                else:
                    brush = QBrush(qcolor(star_tints[0], 160 * fade * star_scale))
                p.setPen(QPen(brush, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(head, tail)

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawImage(0, 0, self._galaxy_frame())  # the window colour, your picture or the galaxy
        plate = self._plate_rect()
        if solid_ui():
            c = DS.colors()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(qcolor(c["border"]), 1))
            if plate is not None:  # the content panel: one flat surface with a hairline border
                p.setBrush(qcolor(c["layer"]))
                p.drawRoundedRect(QRectF(plate).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
            for widget in getattr(self, "solid_panels", []):  # small panels of their own (the sniping panel)
                rect = self._rect_of(widget)
                if rect is not None:
                    p.setBrush(qcolor(c["layer"]))
                    p.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        else:  # on a picture or the galaxy: the bar, the sidebar and the content panel are frosted glass
            for widget, tone, inset, opacity in self.acrylic_panels:
                rect = self._rect_of(widget)
                if rect is not None:
                    self._paint_acrylic(p, QRectF(rect).adjusted(*inset), tone, opacity())
        if self.round_window:
            self._round_corners(p)
        p.end()

    def _rect_of(self, widget):
        if widget is None or not widget.isVisible():
            return None
        return QRect(widget.mapTo(self.window(), QPoint(0, 0)) - self.mapTo(self.window(), QPoint(0, 0)), widget.size())

    BLUR_RADII = (6, 14, 28, 48)  # px at half resolution (x2 on screen); 0 = the sharp picture itself

    def _blur_levels(self):
        """[sharp picture, then 4 ever softer blurs], made once per picture and window size (cached)."""
        picture = self._wallpaper()
        if picture is None:
            return None  # the moving galaxy is not blurred every frame: its panels are tinted only
        if getattr(self, "_blur_key", None) != self._wallpaper_key:
            half = picture.scaled(max(1, picture.width() // 2), max(1, picture.height() // 2),
                                  Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            half.setDevicePixelRatio(1)
            levels = [picture]
            for radius in self.BLUR_RADII:
                # padded with the picture's own edges: a blur fades to transparent at the border otherwise
                pad = radius * 2
                padded = QImage(half.width() + 2 * pad, half.height() + 2 * pad, QImage.Format.Format_ARGB32_Premultiplied)
                pp = QPainter(padded)
                pp.drawImage(QRectF(padded.rect()), half)
                pp.drawImage(pad, pad, half)
                pp.end()
                scene = QGraphicsScene()
                item = QGraphicsPixmapItem(QPixmap.fromImage(padded))
                effect = QGraphicsBlurEffect()
                effect.setBlurRadius(radius)
                effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
                item.setGraphicsEffect(effect)
                scene.addItem(item)
                out = QImage(half.size(), QImage.Format.Format_ARGB32_Premultiplied)
                out.fill(Qt.GlobalColor.transparent)
                painter = QPainter(out)
                scene.render(painter, QRectF(out.rect()), QRectF(pad, pad, half.width(), half.height()))
                painter.end()
                levels.append(out)  # drawn stretched over the whole window (smoothly), see _paint_frost
            self._blur_cache, self._blur_key = levels, self._wallpaper_key
        return self._blur_cache

    def _paint_frost(self, p):
        """What shows through a frosted panel: the picture, blurred as much as the Blur slider says. The slider
        mixes between ready-made blur levels, so moving it is instant (0 = the sharp picture, full resolution)."""
        levels = self._blur_levels()
        if levels is None:
            return
        amount = max(0.0, min(1.0, ui_blur() / 100)) * (len(levels) - 1)
        low = int(amount)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        whole = QRectF(0, 0, self.width(), self.height())  # every level covers the whole window
        p.drawImage(whole, levels[low])
        if low + 1 < len(levels) and amount > low:
            p.setOpacity(amount - low)
            p.drawImage(whole, levels[low + 1])
            p.setOpacity(1.0)

    def _paint_acrylic(self, p, rect, tone, opacity):
        # blurred picture + the theme's surface colour on top (the transparency slider sets how much shows through)
        c = DS.colors()
        path = QPainterPath()
        path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(path)
        self._paint_frost(p)
        p.fillPath(path, qcolor(c[tone], 255 * opacity))  # 0 % transparency = solid, 100 % = fully clear
        p.restore()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(0, 0, 0, 26) if c["light"] else QColor(255, 255, 255, 28), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    def _round_corners(self, p):
        dpr = self.devicePixelRatioF()
        if self._corner_mask is None or self._corner_mask.deviceIndependentSize().toSize() != self.size():
            mask = QImage(round(self.width() * dpr), round(self.height() * dpr), QImage.Format.Format_ARGB32_Premultiplied)
            mask.setDevicePixelRatio(dpr)
            mask.fill(Qt.GlobalColor.transparent)
            mp = QPainter(mask)
            mp.setRenderHint(QPainter.RenderHint.Antialiasing)
            mp.setPen(Qt.PenStyle.NoPen)
            mp.setBrush(QColor(0, 0, 0))
            mp.drawRoundedRect(QRectF(self.rect()), self.corner_radius, self.corner_radius)
            mp.end()
            self._corner_mask = mask
        p.save()
        p.setClipping(False)
        p.setOpacity(1.0)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)  # keep only the rounded shape
        p.drawImage(0, 0, self._corner_mask)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(qcolor((0, 0, 0) if theme()["light"] else theme()["tint"], 46), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.corner_radius, self.corner_radius)
        p.restore()

class StarryBackground(GalaxyBackground):
    def __init__(self, parent=None):
        super().__init__(parent, animated=True)

class StarryBackgroundStill(GalaxyBackground):
    def __init__(self, parent=None):
        super().__init__(parent, animated=False)

class GradientFrame(QFrame):
    """A glass card (the shared "card" preset); the Gradient Theme setting adds a soft pink wash."""
    def __init__(self, parent=None, preset="card", flat_when_solid=False):
        super().__init__(parent)
        self.preset = preset
        self.flat_when_solid = flat_when_solid  # the sidebar sits straight on the window colour in the solid look
        self.setStyleSheet("background: transparent; border-radius: 12px;")

    def paintEvent(self, event):
        if self.flat_when_solid:  # the window background paints this panel (flat, or frosted over a picture)
            return
        if getattr(self, "ds_card", False):  # drawn like the design system's Card (About's profile card)
            c = DS.colors()
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), DS.RADIUS_PANEL + 2, DS.RADIUS_PANEL + 2)
            p.fillPath(path, qcolor(c["card"], 255 * max(0.0, min(1.0, DS.surface_alpha()))))
            p.setPen(QPen(qcolor(c["border"]), 1))
            p.drawPath(path)
            p.end()
            return
        painter = QPainter(self)
        paint_glass(painter, self.rect(), self.preset, PANEL_RADIUS)
        painter.end()

class HairlineRule(QWidget):
    """A 1px rule that fades out to the right."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)

    def paintEvent(self, event):
        painter = QPainter(self)
        edge = (0, 0, 0) if theme()["light"] else theme()["tint"]
        if theme()["gradient"]:
            fade = QLinearGradient(0, 0, self.width(), 0)
            fade.setColorAt(0, qcolor(edge, 70))
            fade.setColorAt(1, qcolor(edge, 0))
            painter.fillRect(self.rect(), fade)
        else:
            painter.fillRect(self.rect(), qcolor(edge, 40))
        painter.end()

PROPER_WORDS = ("RegEx", "Roblox", "Discord", "Sol's RNG")

def sentence_case(text):
    # "Base Categories" -> "Base categories"; names like Roblox or RegEx keep their capitals.
    text = str(text)
    out = text[:1].upper() + text[1:].lower()
    for word in PROPER_WORDS:
        out = re.sub(re.escape(word), word, out, flags=re.IGNORECASE)
    return out

class SectionHeader(QWidget):
    """Section header: a sentence-case title, optional subtitle, then a fading hairline rule."""
    def __init__(self, text, subtitle="", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.label = QLabel(sentence_case(text))
        self.label.setStyleSheet("font-size: 17px; font-weight: 600; color: #f6e7ef;")
        row.addWidget(self.label)
        row.addStretch()
        layout.addLayout(row)
        self.row = row
        if subtitle:
            sub = QLabel(subtitle)
            sub.setWordWrap(True)
            sub.setStyleSheet("font-size: 12px; color: rgba(246, 231, 239, 150);")
            layout.addWidget(sub)
        layout.addWidget(HairlineRule())

    def setText(self, text):
        self.label.setText(sentence_case(text))

    def text(self):
        return self.label.text()

class InfoBadge(QWidget):
    """Small soft "i" glyph; hovering it shows the setting's explanation."""
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.info = text
        self._hover = False
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.setToolTip(html.escape(text).replace("\n", "<br>"))

    def enterEvent(self, event):
        self._hover = True
        self.update()
        GlassTooltip.instance().show_text(self.mapToGlobal(QPoint(self.width(), self.height() // 2)), self.toolTip(), self)  # at once
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 16, self.height() / 16)  # follows the font size
        p.setPen(Qt.PenStyle.NoPen)
        th = theme()
        p.setBrush(qcolor(th["accent"], 150 if self._hover else 62))
        p.drawEllipse(QRectF(0.5, 0.5, 15, 15))
        p.setBrush(qcolor(th["on_accent"] if self._hover else th["ink"], 255 if self._hover else 215))
        p.drawEllipse(QPointF(8, 4.9), 1.25, 1.25)
        p.drawRoundedRect(QRectF(7.05, 7.0, 1.9, 5.4), 0.95, 0.95)
        p.end()

def _layout_holding(layout, widget):
    # The layout (searched recursively) that directly holds widget, and its index there.
    index = layout.indexOf(widget)
    if index >= 0:
        return layout, index
    for i in range(layout.count()):
        child = layout.itemAt(i).layout()
        if child is not None:
            found = _layout_holding(child, widget)
            if found:
                return found
    return None

def _row_for_badge(item):
    # The horizontal row a badge can join: a row layout, a row widget, or a section header.
    if item is None:
        return None
    if isinstance(item.layout(), QHBoxLayout):
        return item.layout()
    w = item.widget()
    if isinstance(w, SectionHeader):
        return w.row
    if w is not None and isinstance(w.layout(), QHBoxLayout):
        return w.layout()
    return None

def fold_descriptions_into_info(root):
    # Long grey help texts under settings become an "i" badge on the row above them (hover to read).
    folded = 0
    for label in root.findChildren(QLabel):
        css = label.property("_base_css") or ""
        text = label.text()
        if (len(text) < 40 or "background" in css or "border" in css
                or not re.search(r"font-size:\s*1[0-3]px", css) or label.parentWidget() is None
                or label.parentWidget().layout() is None):
            continue
        found = _layout_holding(label.parentWidget().layout(), label)
        if not found or found[1] == 0:
            continue
        layout, index = found
        # nearest row above it (a status line or blank form label can sit between the text and its row)
        row = next((r for r in (_row_for_badge(layout.itemAt(i)) for i in range(index - 1, max(-1, index - 5), -1)) if r), None)
        if row is None:
            continue
        last = row.itemAt(row.count() - 1) if row.count() else None
        at = row.count() - 1 if last is not None and last.spacerItem() is not None else row.count()
        row.insertWidget(at, InfoBadge(text), 0, Qt.AlignmentFlag.AlignVCenter)
        label.hide()
        folded += 1
    return folded

class ThemePreviewCard(QPushButton):
    """Clickable miniature of the app in one appearance, drawn in your accent colour."""
    BASE_W, BASE_H = 112, 96

    def __init__(self, appearance, parent=None):
        super().__init__(parent)
        self.appearance = appearance
        self._hover = False
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedSize(self.BASE_W, self.BASE_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(appearance)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    @staticmethod
    def _paint_mini(p, box, t, s):
        x, y, w, h = box.x(), box.y(), box.width(), box.height()
        if t["gradient"]:
            bg = QLinearGradient(box.topLeft(), box.bottomRight())
            for stop, color in zip((0, 0.55, 1), t["base"]):
                bg.setColorAt(stop, qcolor(color))
            p.fillRect(box, bg)
            cloud = QRadialGradient(QPointF(x + 0.78 * w, y + 0.25 * h), 0.6 * w)
            cloud.setColorAt(0, qcolor(t["accent"], 110 * t["nebula"]))
            cloud.setColorAt(1, qcolor(t["accent"], 0))
            p.fillRect(box, cloud)
        else:
            p.fillRect(box, qcolor(t["base"][1]))
        glass_alpha = 200 if t["light"] else 130
        edge = (0, 0, 0) if t["light"] else t["tint"]
        p.setPen(QPen(qcolor(edge, 50), 1))
        p.setBrush(qcolor(t["glass"], glass_alpha))
        side = QRectF(x + 0.06 * w, y + 0.1 * h, 0.24 * w, 0.8 * h)
        card = QRectF(x + 0.36 * w, y + 0.1 * h, 0.58 * w, 0.8 * h)
        p.drawRoundedRect(side, 3 * s, 3 * s)
        p.drawRoundedRect(card, 3 * s, 3 * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(t["accent"], 150))
        p.drawRoundedRect(QRectF(side.x() + 2 * s, side.y() + 0.1 * h, side.width() - 4 * s, 0.1 * h), 2 * s, 2 * s)
        p.setBrush(qcolor(t["ink"], 70))
        for row in (0.36, 0.48, 0.6):
            p.drawRoundedRect(QRectF(side.x() + 3 * s, y + row * h, side.width() * 0.6, 2 * s), s, s)
        p.setBrush(qcolor(t["ink"], 170))
        p.drawRoundedRect(QRectF(card.x() + 4 * s, y + 0.18 * h, card.width() * 0.45, 3 * s), s, s)
        for row, on in ((0.36, True), (0.52, False)):
            pill = QRectF(card.x() + 4 * s, y + row * h, 0.12 * w, 0.09 * h)
            p.setBrush(qcolor(t["accent"] if on else t["control_off"]))
            p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
            p.setBrush(qcolor(t["ink"], 80))
            p.drawRoundedRect(QRectF(pill.right() + 3 * s, pill.center().y() - s, card.width() * 0.4, 2 * s), s, s)
        button = QRectF(card.x() + 4 * s, y + 0.72 * h, card.width() - 8 * s, 0.11 * h)
        if t["gradient"]:
            fill = QLinearGradient(button.topLeft(), button.topRight())
            fill.setColorAt(0, qcolor(t["accent"]))
            fill.setColorAt(1, qcolor(t["accent2"]))
            p.setBrush(QBrush(fill))
        else:
            p.setBrush(qcolor(t["accent"]))
        p.drawRoundedRect(button, 2 * s, 2 * s)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width() / self.BASE_W
        accent, gradient = theme()["key"][1], theme()["key"][2]
        label_h = round(QFontMetricsF(self.font()).height()) + 4  # the name needs its full line height (descenders: Onyx, Sync)
        box = QRectF(3 * s, 3 * s, self.width() - 6 * s, self.height() - 6 * s - label_h)
        clip = QPainterPath()
        clip.addRoundedRect(box, 8 * s, 8 * s)
        p.save()
        p.setClipPath(clip)
        if self.appearance == "Sync with Windows":  # half dark, half light
            self._paint_mini(p, box, theme_for("Dark", accent, gradient), s)
            half = QPainterPath()
            half.addPolygon(QPolygonF([QPointF(box.center().x() + 0.15 * box.width(), box.top()), box.topRight(),
                                       box.bottomRight(), QPointF(box.center().x() - 0.15 * box.width(), box.bottom())]))
            p.setClipPath(half, Qt.ClipOperation.IntersectClip)
            self._paint_mini(p, box, theme_for("Light", accent, gradient), s)
        else:
            self._paint_mini(p, box, theme_for(self.appearance, accent, gradient), s)
        p.restore()
        current = theme()
        if self.isChecked():
            p.setPen(QPen(qcolor(current["accent"]), 2 * s))
        else:
            edge = (0, 0, 0) if current["light"] else current["tint"]
            p.setPen(QPen(qcolor(edge, 140 if self._hover else 60), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(-1.5 * s, -1.5 * s, 1.5 * s, 1.5 * s), 9 * s, 9 * s)
        font = p.font()
        font.setWeight(QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(qcolor(current["ink"], 255 if self.isChecked() else 190))
        label = "Sync" if self.appearance == "Sync with Windows" else self.appearance
        p.drawText(QRectF(0, box.bottom() + 2, self.width(), self.height() - box.bottom() - 2), Qt.AlignmentFlag.AlignCenter, label)
        p.end()

class AccentSwatch(QPushButton):
    """Clickable accent colour circle; the selected one gets a ring."""
    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.accent_name = name
        self._hover = False
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(name)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QRectF(self.rect()).center()
        r = self.width() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENTS[self.accent_name][0]))
        p.drawEllipse(c, r * 0.62, r * 0.62)
        current = theme()
        if self.isChecked() or self._hover:
            p.setPen(QPen(qcolor(current["ink"], 230 if self.isChecked() else 110), 2 if self.isChecked() else 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, r * 0.86, r * 0.86)
        p.end()

class CustomColorSwatch(AccentSwatch):
    """Rainbow circle that opens a colour picker; shows your custom colour in the middle once picked."""
    def __init__(self, parent=None):
        super().__init__("Custom", parent)
        self.setToolTip("Custom color")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QRectF(self.rect()).center()
        r = self.width() / 2
        ring = QConicalGradient(c, 90)
        for i, hue in enumerate(range(0, 361, 60)):
            ring.setColorAt(i / 6, QColor.fromHsv(hue % 360, 200, 240))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(ring))
        p.drawEllipse(c, r * 0.62, r * 0.62)
        p.setBrush(QColor(CONFIG_DATA.get("ui_custom_accent") or "#e8739f"))
        p.drawEllipse(c, r * 0.32, r * 0.32)
        current = theme()
        if self.isChecked() or self._hover:
            p.setPen(QPen(qcolor(current["ink"], 230 if self.isChecked() else 110), 2 if self.isChecked() else 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, r * 0.86, r * 0.86)
        p.end()

class NavPill(QWidget):
    """One reused glass pill behind the current sidebar row; it keeps its shape and slides up or down to the new row."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.top = self.bottom = 0.0
        self.source = self.target = (0.0, 0.0)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(280)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self._step)
        self.hide()

    def move_to(self, rect, animate=True):
        self.target = (float(rect.top()), float(rect.bottom() + 1))
        if not self.isVisible() or not animate or reduce_animations():
            self.anim.stop()
            self._apply(*self.target)
            self.show()
            self.lower()
            return
        self.source = (self.top, self.bottom)
        self.anim.stop()
        self.anim.start()

    def _step(self, k):
        e = _smootherstep(float(k))
        self._apply(self.source[0] + (self.target[0] - self.source[0]) * e,
                    self.source[1] + (self.target[1] - self.source[1]) * e)

    def _apply(self, top, bottom):
        self.top, self.bottom = top, bottom
        self.setGeometry(0, int(round(top)), self.parentWidget().width(), max(2, int(round(bottom - top))))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        c = DS.colors()
        if solid_ui():  # clean look: a quiet neutral pill and a short accent marker
            p.fillPath(path, qcolor(DS._mix(c["base"], c["text"], 0.09)))
        else:  # over frosted glass: a light neutral highlight
            p.fillPath(path, qcolor(c["text"], 26))
        p.setPen(Qt.PenStyle.NoPen)
        if r.height() > 16:
            p.setBrush(qcolor(c["accent"]))
            p.drawRoundedRect(QRectF(r.left() + 1, r.top() + 9, 3, r.height() - 18), 1.5, 1.5)
        p.end()

class StatusPill(QLabel):
    """Sniper state as tinted glass in the state's colour, with a readable name ("Running", "Stopped", ...)."""
    def setText(self, text):
        super().setText(str(text).removeprefix("Status: "))

    def setStyleSheet(self, css):
        match = re.search(r'(?<![-\w])color:\s*(#[0-9a-fA-F]{6})', css or "")
        c = QColor(match.group(1) if match else "#e0e0e0")
        rgb = f"{c.red()}, {c.green()}, {c.blue()}"
        super().setStyleSheet(f"font-size: 13px; font-weight: 600; color: {c.name()}; background-color: rgba({rgb}, 40); "
                              f"border: 1px solid rgba({rgb}, 115); border-radius: 13px; padding: 4px 14px;")

SECONDARY_BUTTON_CSS = """
    QPushButton { background-color: rgba(255, 196, 228, 30); color: white; border: 1px solid rgba(255, 200, 230, 70);
                  border-radius: 8px; font-weight: 500; font-size: 14px; padding: 6px 14px; }
    QPushButton:hover { background-color: rgba(255, 196, 228, 55); }
    QPushButton:pressed { background-color: rgba(255, 196, 228, 75); }
    QPushButton:disabled { background-color: rgba(255, 196, 228, 14); color: #888888; }
"""
# Only the main action of a section is solid colour; everything else is a quiet glass button.
SECONDARY_BUTTON_TEXTS = {"Select Version", "Restore Protocol", "Refresh", "Export", "Import", "Assign", "Reconnect Bot",
                          "Send Test Message", "Clear Logs", "Export Logs", "Open Logs"}

def apply_button_hierarchy(root):
    for button in root.findChildren(QPushButton):
        if button.property("_ds"):
            continue  # design-system buttons already have their kind
        if button.text().strip() in SECONDARY_BUTTON_TEXTS:
            button.setStyleSheet(SECONDARY_BUTTON_CSS)

class RunButton(QPushButton):
    """The one primary run button: solid accent while idle (Start/Resume), solid red danger while running (Stop)."""
    DANGER = """
        QPushButton { background-color: #e5484d; color: white; border: none; border-radius: 10px; font-weight: 600; font-size: 16px; padding: 12px; }
        QPushButton:hover { background-color: #f2555a; }
        QPushButton:disabled { background-color: #8a3a44; color: #ead0d5; }
    """

    def setText(self, text):
        super().setText(text)
        self.setStyleSheet(self.DANGER if str(text).startswith("Stop") else primary_button_css(16))

def primary_button_css(font_px=14):
    if CONFIG_DATA.get("gradient_theme", True):
        fill, hover, off = ("qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8739f, stop:1 #b04e86)",
                            "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f28db3, stop:1 #c25e96)",
                            "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9e5675, stop:1 #943f72)")
    else:
        fill, hover, off = "#e8739f", "#f28db3", "#9e5675"
    return f"""
        QPushButton {{ background: {fill}; color: white; border: none; border-radius: 10px; font-weight: 600; font-size: {font_px}px; padding: 12px; }}
        QPushButton:hover {{ background: {hover}; }}
        QPushButton:disabled {{ background: {off}; color: #ead0d5; }}
    """

class CornerArcGrip(QSizeGrip):
    """Resize handle: a thin curved line just outside the content pane's rounded bottom-right corner (hover/drag states)."""
    SIZE = 30
    PANE_GAP, PANE_RADIUS, ARC_GAP = 20, 12, 5  # window margin around the pane, the pane's corner radius, arc offset

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setToolTip("Drag to resize")
        self._hover = self._drag = False

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self._drag = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        alpha = 245 if self._drag else 200 if self._hover else 120
        p.setPen(QPen(qcolor(theme()["soft"] if not theme()["light"] else theme()["accent2"], alpha), 2.2 if self._drag else 1.6,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx = self.width() - self.PANE_GAP - self.PANE_RADIUS  # the pane corner's centre, in grip coordinates
        cy = self.height() - self.PANE_GAP - self.PANE_RADIUS
        r = self.PANE_RADIUS + self.ARC_GAP
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 280 * 16, 70 * 16)
        p.end()

def brand_file(name):
    """A file from assets/brand (bundled next to the EXE's other files)."""
    path = resource_path(name)
    return path if os.path.exists(path) else os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "brand", name)


class BrandText(QLabel):
    """The name TERVA in the logo's lettering (only where the name stands alone), dark on the Light theme."""

    def __init__(self, height):
        super().__init__()
        self._height = height
        self.setProperty("_ds", True)
        self.restyle()

    def restyle(self):
        name = "terva-text-dark.png" if DS.colors()["light"] else "terva-text-light.png"
        dpr = self.devicePixelRatioF() or 1.0
        pix = QPixmap(brand_file(name)).scaledToHeight(round(self._height * dpr), Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(dpr)
        self.setPixmap(pix)
        self.setFixedSize(round(pix.width() / dpr), round(pix.height() / dpr))
        self.setAccessibleName("TERVA")


def rounded_square_pixmap(path, size, radius):
    source = QPixmap(str(path))
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    if source.isNull():
        return out
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, size, size, radius, radius)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
    painter.end()
    return out

def _ui_image(name, draw, w, h):
    # Renders a small UI image (and its @2x copy) with QPainter, so no image plugin is needed.
    folder = SETTINGS_DIR / "ui"
    folder.mkdir(exist_ok=True)
    for scale, suffix in ((1, ""), (2, "@2x")):
        image = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(scale, scale)
        draw(p)
        p.end()
        image.save(str(folder / f"{name}{suffix}.png"))
    return (folder / f"{name}.png").as_posix()

def _chevron(p):
    p.setPen(QPen(QColor(150, 146, 160), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(2.5, 4.5), QPointF(6, 8), QPointF(9.5, 4.5)])

_kit_css_cache = []

def kit_css():
    # Shared component kit: switches, dropdowns, popover glass (menus, dialogs, dropdown lists) and toast glass (tooltips).
    if _kit_css_cache:
        return _kit_css_cache[0]
    css = """
        QToolTip { background-color: rgb(36, 15, 33); color: #f6e9f0; border: 1px solid rgba(255, 200, 230, 95); border-radius: 8px; padding: 6px 9px; }
        QMenu { background-color: rgb(30, 12, 27); color: #f3e4ec; border: 1px solid rgba(255, 200, 230, 70); border-radius: 10px; padding: 6px; }
        QMenu::item { padding: 6px 18px; border-radius: 6px; background: transparent; }
        QMenu::item:selected { background-color: rgba(232, 115, 159, 150); }
        QMenu::separator { height: 1px; background: rgba(255, 200, 230, 40); margin: 4px 8px; }
        QMessageBox, QInputDialog { background-color: rgb(26, 10, 23); }
        QMessageBox QLabel { color: #f3e4ec; }
        QMessageBox QPushButton, QInputDialog QPushButton { background-color: rgba(255, 196, 228, 30); color: white; border: 1px solid rgba(255, 200, 230, 70); border-radius: 8px; padding: 6px 16px; min-width: 72px; }
        QMessageBox QPushButton:hover, QInputDialog QPushButton:hover { background-color: rgba(255, 196, 228, 55); }
        QMessageBox QPushButton:default { background-color: #e8739f; border: none; }
        QComboBox { color: #f6a5c8; }
        QComboBox::drop-down { border: none; width: 26px; background: transparent; }
        QComboBox QAbstractItemView { background-color: rgb(30, 12, 27); color: #f3e4ec; border: 1px solid rgba(255, 200, 230, 70); border-radius: 8px; padding: 4px; selection-background-color: #e8739f; outline: 0; }
    """
    try:
        images = {
            "chevron": _ui_image("chevron", _chevron, 12, 12),
        }
        css += f"""
            QComboBox::down-arrow {{ image: url("{images['chevron']}"); width: 12px; height: 12px; }}
        """
    except Exception as e:
        logging.error(f"UI images unavailable, using the plain dropdown arrow: {type(e).__name__}")
    _kit_css_cache.append(css)
    return css

def ui_metric_scale():
    # How much bigger (or smaller) the chosen font is than the default design (DM Sans 10 pt): fixed sizes follow it.
    app = QApplication.instance()
    if app is None:
        return 1.0
    base = QFontMetricsF(QFont(UI_FONT_FAMILIES[0], DEFAULT_FONT_SIZE)).height()
    return min(1.8, max(0.8, QFontMetricsF(app.font()).height() / base)) if base else 1.0

def rescale_fixed_sizes(app, scale):
    # Widgets given a fixed width/height (buttons, inputs, rows) grow with the font, so text never clips or misaligns.
    for w in app.allWidgets():
        if w.isWindow() or isinstance(w, (QSizeGrip, NavPill, HairlineRule, QScrollBar)):
            continue
        if w.property("_ds"):  # design-system widgets size themselves from the tokens (DS.px) in restyle()
            continue
        base = w.property("_base_fixed")
        if base is None:
            if isinstance(w, QLabel) and w.pixmap() is not None and not w.pixmap().isNull():
                base = (0, 0)  # images keep their size
            else:
                fw = w.minimumWidth() if w.minimumWidth() == w.maximumWidth() and w.minimumWidth() > 2 else 0
                fh = w.minimumHeight() if w.minimumHeight() == w.maximumHeight() and w.minimumHeight() > 2 else 0
                base = (fw, fh)
            w.setProperty("_base_fixed", base)
        fw, fh = base
        if fw:
            width = round(fw * scale)
            if isinstance(w, QPushButton) and w.text():  # wide fonts (monospace) must never clip a button's text
                width = max(width, w.fontMetrics().horizontalAdvance(w.text()) + 32)
            w.setFixedWidth(width)
        if fh:
            w.setFixedHeight(round(fh * scale))
        if isinstance(w, SwitchCheckBox):
            w.updateGeometry()
        if isinstance(w, QTableView):  # table rows grow with the font too
            header = w.verticalHeader()
            if w.property("_base_row_h") is None:
                w.setProperty("_base_row_h", header.defaultSectionSize())
            header.setDefaultSectionSize(round(w.property("_base_row_h") * scale))

def apply_ui_effects():
    # Native fades/slides for dropdowns, menus and tooltips; off with Reduce Animations.
    on = not reduce_animations()
    for effect in (Qt.UIEffect.UI_AnimateCombo, Qt.UIEffect.UI_AnimateMenu, Qt.UIEffect.UI_FadeMenu):
        QApplication.setEffectEnabled(effect, on)

def tidy_spacing(root):
    # One spacing scale everywhere: pages 28/24, between cards 18, inside cards 24/20 with 10 between rows,
    # 12 between a switch and its label.
    def layouts(layout):
        yield layout
        for i in range(layout.count()):
            child = layout.itemAt(i).layout()
            if child is not None:
                yield from layouts(child)
    for w in [root] + root.findChildren(QWidget):
        lay = w.layout()
        if lay is None:
            continue
        parent = w.parentWidget()
        if isinstance(w, GradientFrame) and w.preset == "card":
            lay.setContentsMargins(24, 20, 24, 22)
            lay.setSpacing(10)
        elif parent is not None and isinstance(parent.parentWidget(), QScrollArea) and lay.contentsMargins().left() >= 20:
            lay.setContentsMargins(28, 24, 28, 28)
            lay.setSpacing(18)
        for sub_layout in layouts(lay):
            if isinstance(sub_layout, QFormLayout):
                sub_layout.setVerticalSpacing(12)
                sub_layout.setHorizontalSpacing(16)
            elif (isinstance(sub_layout, QHBoxLayout) and sub_layout.count()
                  and isinstance(sub_layout.itemAt(0).widget(), QCheckBox)):
                sub_layout.setSpacing(12)

class SwitchCheckBox(QCheckBox):
    """Every checkbox is drawn as a switch whose knob slides over (jumps with Reduce Animations)."""
    TRACK_W, TRACK_H = 40, 22

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pos = 1.0 if self.isChecked() else 0.0
        self._hover = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._slide)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _set_pos(self, value):
        self._pos = float(value)
        self.update()

    def setChecked(self, on):
        super().setChecked(on)
        if self.signalsBlocked():  # set quietly (no toggled signal): still move the knob
            self._anim.stop()
            self._set_pos(1.0 if on else 0.0)

    def _slide(self, on):
        target = 1.0 if on else 0.0
        self._anim.stop()
        if reduce_animations() or not self.isVisible():
            self._set_pos(target)
            return
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def _track(self):
        s = ui_metric_scale()
        return self.TRACK_W * s, self.TRACK_H * s

    def sizeHint(self):
        tw, th = self._track()
        text_w = self.fontMetrics().horizontalAdvance(self.text()) + 10 if self.text() else 0
        return QSize(round(tw + text_w), max(round(th), self.fontMetrics().height()))

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tw, th = self._track()
        track = QRectF(0.5, (self.height() - th) / 2 + 0.5, tw - 1, th - 1)
        # Windows 11-style switch from the design tokens: off = outlined track and grey knob (visible on every
        # theme), on = accent track and a contrasting knob. Disabled: the same, faded.
        c = DS.colors()
        if not self.isEnabled():
            p.setOpacity(0.4)
        off_edge = qcolor(c["text_secondary"])
        p.setPen(QPen(off_edge, 1.2))
        p.setBrush(qcolor(c["hover"] if self._hover else c["layer_alt"]))
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        if self._pos > 0:
            base_opacity = p.opacity()
            p.setOpacity(base_opacity * self._pos)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(c["accent_hover"] if self._hover else c["accent"]))
            p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
            p.setOpacity(base_opacity)
        r = track.height() / 2 - (3 if self._pos > 0.5 else 4)
        cx = track.left() + track.height() / 2 + (track.width() - track.height()) * self._pos
        cy = track.center().y()
        p.setPen(Qt.PenStyle.NoPen)
        knob_off, knob_on = qcolor(c["text_secondary"]), qcolor(c["on_accent"])
        p.setBrush(knob_on if self._pos > 0.5 else knob_off)
        p.drawEllipse(QPointF(cx, cy), r, r)
        if self.text():
            p.setOpacity(0.45 if not self.isEnabled() else 1.0)
            p.setPen(self.palette().color(QPalette.ColorRole.WindowText))
            p.drawText(QRectF(tw + 10, 0, self.width() - tw - 10, self.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        p.end()

QCheckBox = SwitchCheckBox  # every QCheckBox() made from here on is a switch

class TitleButton(QPushButton):
    """Minimize / close: a thin vector glyph; a soft glass circle (red for close) fades in on hover."""
    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._hover = 0.0
        self.setFixedSize(40, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Minimize to tray" if kind == "minimize" else "Close")
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.valueChanged.connect(lambda v: (setattr(self, "_hover", float(v)), self.update()))

    def _fade(self, to):
        self._anim.stop()
        if reduce_animations():
            self._hover = to
            self.update()
            return
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(to)
        self._anim.start()

    def enterEvent(self, event):
        self._fade(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._fade(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QRectF(self.rect()).center()
        s = self.height() / 32
        tokens = DS.colors()
        if self._hover > 0:
            fill = QColor(196, 43, 28, round(255 * self._hover)) if self.kind == "close" else qcolor(tokens["hover"], 255 * self._hover)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 3, 0, -3), 6, 6)  # kept off the window's border lines
        glyph = (255, 255, 255) if self.kind == "close" and self._hover > 0.5 else tokens["text"]
        p.setPen(QPen(qcolor(glyph, 200 + round(55 * self._hover)), 1.2 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.kind == "close":
            d = 4.5 * s
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
        else:
            p.drawLine(QPointF(c.x() - 5 * s, c.y()), QPointF(c.x() + 5 * s, c.y()))
        p.end()

class GlassTooltip(QWidget):
    """Hover text in a rounded glass box (native tooltips have square corners); fades in."""
    _instance = None

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = GlassTooltip()
        return cls._instance

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 10)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)  # one short line sits in the middle of its box
        layout.addWidget(self.label)
        self.owner = None
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(150)
        self._fade.valueChanged.connect(lambda v: self.setWindowOpacity(float(v)))
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_text(self, global_pos, text, owner):
        self.owner = owner
        # coloured from the current theme every time (it is created once and outlives theme switches)
        DS.style(self.label, f"color: {DS.rgb(DS.colors()['text'])}; font-family: '{DS.font_family(13)}';"
                             f" font-size: {DS.px(13)}px; background: transparent;")
        self.label.setText(text)
        self.label.ensurePolished()  # measure with the tooltip's own font (it measured the old one and wrapped short tips)
        plain = re.sub(r"<[^>]+>", "", text.replace("<br>", "\n"))
        longest = max((self.label.fontMetrics().horizontalAdvance(line) for line in plain.split("\n")), default=0)
        self.label.setFixedWidth(min(round(340 * ui_metric_scale()), longest + 4))
        self.adjustSize()
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(global_pos.x() + 14, area.right() - self.width() - 4)
        y = global_pos.y() + 20
        if y + self.height() > area.bottom():
            y = global_pos.y() - self.height() - 10
        if isinstance(owner, QWidget) and owner.width() <= DS.px(64):  # a small control (a star, an icon button):
            top = owner.mapToGlobal(QPoint(0, 0))                     # centred right under it, not off to one side
            x = min(top.x() + (owner.width() - self.width()) // 2, area.right() - self.width() - 4)
            y = top.y() + owner.height() + 6
            if y + self.height() > area.bottom():
                y = top.y() - self.height() - 6
        self.move(max(area.left() + 4, x), y)
        if not self.isVisible():
            self._fade.stop()
            if reduce_animations():
                self.setWindowOpacity(1.0)
            else:
                self.setWindowOpacity(0.0)
                self._fade.setStartValue(0.0)
                self._fade.setEndValue(1.0)
                self._fade.start()
        self.show()
        self.raise_()
        self._hide_timer.start(12000)

    def hide_for(self, owner):
        if owner is self.owner:
            self.hide()
            self.owner = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        c = DS.colors()
        p.setPen(QPen(qcolor(c["border_strong"]), 1))
        p.setBrush(qcolor(c["layer_alt"], 250))
        p.drawRoundedRect(box, 8, 8)
        p.end()

class GlassTooltipFilter(QObject):
    """Shows a widget's tooltip in the GlassTooltip instead of the square native one."""
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.ToolTip and isinstance(obj, QWidget) and obj.toolTip():
            GlassTooltip.instance().show_text(event.globalPos(), obj.toolTip(), obj)
            return True
        if kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide, QEvent.Type.Wheel):
            if GlassTooltip._instance is not None:
                GlassTooltip._instance.hide_for(obj)
        return False

_tooltip_filter = []
_original_set_tool_tip = QWidget.setToolTip

def _set_glass_tool_tip(widget, text):
    _original_set_tool_tip(widget, text)
    if QApplication.instance() is not None:
        if not _tooltip_filter:
            _tooltip_filter.append(GlassTooltipFilter())
        widget.removeEventFilter(_tooltip_filter[0])
        widget.installEventFilter(_tooltip_filter[0])

QWidget.setToolTip = _set_glass_tool_tip

class SmoothScroller(QObject):
    """Mouse-wheel scrolling glides to its target instead of jumping (plain scrolling with Reduce Animations)."""
    def __init__(self, parent):
        super().__init__(parent)
        self.anims = {}

    def install(self, root):
        # App-wide, so scroll areas and controls created later (rebuilt lists, dialogs) behave the same.
        app = QApplication.instance()
        if app is not None and not getattr(app, "_smooth_scroller", None):
            app._smooth_scroller = self
            app.installEventFilter(self)

    @staticmethod
    def _outer_area(widget):
        area = widget.parentWidget() if widget is not None else None
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parentWidget()
        return area

    def _scroll_chain(self, area, dy):
        """Scroll the innermost area that can still move this way; at its end the wheel passes to the area around it
        (a list, table or picture strip inside a page no longer swallows the wheel)."""
        while area is not None:
            if self._glide(area, dy):
                return True
            bar = area.verticalScrollBar()
            if reduce_animations() and bar is not None and bar.maximum() > bar.minimum():
                before = bar.value()
                bar.setValue(before - round(dy / 120 * 96))
                if bar.value() != before:
                    return True
            area = self._outer_area(area)
        return True  # nothing can scroll this way: the wheel is used up instead of changing a control

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Wheel or not isinstance(obj, QWidget):
            return False
        dy = event.angleDelta().y()
        if dy == 0 or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False  # sideways wheels and Shift/Ctrl+wheel keep their usual meaning
        # Dropdowns, sliders and time fields only take the wheel once clicked; otherwise the page scrolls.
        if isinstance(obj, (QComboBox, QSlider, QTimeEdit)) and not obj.hasFocus():
            return self._scroll_chain(self._outer_area(obj), dy)
        area = obj.parentWidget()
        if isinstance(area, QAbstractScrollArea) and area.viewport() is obj and obj.window() is self.parent().window():
            return self._scroll_chain(area, dy)
        return False

    def _glide(self, area, dy):
        if reduce_animations():
            return False
        bar = area.verticalScrollBar()
        if dy == 0 or bar is None or bar.maximum() <= bar.minimum():
            return False
        anim = self.anims.get(id(bar))
        start = bar.value()
        current_target = anim.endValue() if anim is not None and anim.state() == QVariantAnimation.State.Running else start
        target = max(bar.minimum(), min(bar.maximum(), round(current_target - dy / 120 * 96)))
        if target == start and (anim is None or anim.state() != QVariantAnimation.State.Running):
            return False  # already at the edge: let an outer scroll area take the wheel
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(260)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda v, b=bar: b.setValue(int(v)))
            self.anims[id(bar)] = anim
        anim.stop()
        anim.setStartValue(start)
        anim.setEndValue(target)
        anim.start()
        return True

# Wallpaper themes shipped in the EXE: picture, base appearance, accent colour. "" = the galaxy.
WALLPAPER_THEMES = {
    "Twilight Lake": ("twilight_lake.jpg", "Dark", "#b58cf0"),
    "Gargantua": ("gargantua.jpg", "Onyx", "#e3a56f"),
    "Lily Night": ("lily_night.jpg", "Cozy", "#8c8cf5"),
    "Violet Bloom": ("violet_bloom.jpg", "Dark", "#a77cf2"),
}
BUILTIN_WALLPAPERS = {name: theme[0] for name, theme in WALLPAPER_THEMES.items()}

def wallpaper_path(choice):
    # A setting is "solid", "builtin:<name>", a file path, or "" (galaxy).
    if choice == "solid":
        return ""
    if choice.startswith("builtin:"):
        return resource_path(os.path.join("wallpapers", BUILTIN_WALLPAPERS.get(choice[8:], "")))
    return choice

class WallpaperThumb(QPushButton):
    """Clickable wallpaper preview ("" = the galaxy); custom ones have a delete (x) button top-right."""
    delete_requested = pyqtSignal(str)

    def __init__(self, label, choice, parent=None, deletable=False):
        super().__init__(parent)
        self.choice = choice
        self.deletable = deletable
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedSize(116, 84)
        self.setToolTip(label)
        self.label = label
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")
        path = wallpaper_path(choice) if choice else ""
        image = QImage(path) if path else QImage()  # Solid and Galaxy have no picture file
        self.thumb = None if image.isNull() else image.scaled(192, 108, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                               Qt.TransformationMode.SmoothTransformation)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        th = theme()
        s = self.width() / 116
        box = QRectF(3 * s, 3 * s, self.width() - 6 * s, self.height() - 24 * s)
        clip = QPainterPath()
        clip.addRoundedRect(box, 5 * s, 5 * s)
        p.save()
        p.setClipPath(clip)
        if self.thumb is not None:
            p.drawImage(box, self.thumb, QRectF(0, 0, self.thumb.width(), self.thumb.height()))
        elif self.choice == "solid":  # exactly what you get: one flat neutral colour
            p.fillRect(box, qcolor(DS.colors()["base"]))
        else:  # galaxy: base colour, accent glow, a few stars
            p.fillRect(box, qcolor(th["base"][1]))
            glow = QRadialGradient(box.center(), box.width() * 0.6)
            glow.setColorAt(0, qcolor(th["accent"], 90))
            glow.setColorAt(1, qcolor(th["accent"], 0))
            p.fillRect(box, glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 200))
            for fx, fy in ((0.2, 0.3), (0.7, 0.2), (0.5, 0.7), (0.85, 0.6), (0.3, 0.8)):
                p.drawEllipse(QPointF(box.x() + fx * box.width(), box.y() + fy * box.height()), 1.2, 1.2)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qcolor(th["accent"]), 2 * s) if self.isChecked() else QPen(qcolor(th["tint"], 60), 1))
        p.drawRoundedRect(box.adjusted(-1.5 * s, -1.5 * s, 1.5 * s, 1.5 * s), 6 * s, 6 * s)
        p.setPen(qcolor(th["ink"], 255 if self.isChecked() else 180))
        p.drawText(QRectF(0, box.bottom() + 3 * s, self.width(), 16 * s), Qt.AlignmentFlag.AlignCenter, self.label)
        if self.deletable:
            x = self._delete_rect()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(229, 72, 77, 235) if self.underMouse() else QColor(20, 18, 26, 200))
            p.drawEllipse(x)
            p.setPen(QPen(QColor(255, 255, 255), 1.4 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            d = x.width() * 0.22
            c = x.center()
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
        p.end()

    def _delete_rect(self):
        s = self.width() / 116
        return QRectF(self.width() - 22 * s, 6 * s, 16 * s, 16 * s)

    def mousePressEvent(self, event):
        if self.deletable and self._delete_rect().contains(event.position()):
            self.delete_requested.emit(self.choice)
            event.accept()
            return
        super().mousePressEvent(event)

class WallpaperStrip(QWidget):
    """The wallpaper thumbnails, wrapping onto new lines like the theme cards (a sideways strip hid the last ones
    behind the card's edge with no sign there were more)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.row = FlowLayout(self, spacing=8)
        self.row.setContentsMargins(0, 0, 0, 0)

    def viewport(self):  # the old scroll area's surface: the whole widget now
        return self

    def set_thumbs(self, thumbs):
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for thumb in thumbs:
            self.row.addWidget(thumb)
        self.updateGeometry()


class PageDot(QPushButton):
    """A workspace-style dot in the status bar: one per page, the current one filled with the accent."""
    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.index = index
        self.setFixedSize(14, 14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self.current = False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        th = theme()
        c = QRectF(self.rect()).center()
        r = self.width() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(th["accent"]) if self.current else qcolor(th["ink"], 150 if self.underMouse() else 70))
        p.drawEllipse(c, r * (0.5 if self.current else 0.36), r * (0.5 if self.current else 0.36))
        p.end()

class ModernTitleBar(QWidget):
    def refresh_bar(self):
        # Sniper state and clock, centred on the window (every second, and on page changes).
        window = self.parent
        state = window.sniper_state() if hasattr(window, "sniper_state") else "Stopped"
        c = DS.colors()
        dot = c["success"] if state == "Sniping" else c["warning"] if state.startswith(("Paused", "Starting")) \
            else c["text_secondary"]
        clock = datetime.now().strftime("%I:%M %p").lstrip("0")
        if getattr(self, "_live_dot", None) is None:  # the same status light as the rest of the app (pulses while sniping)
            from ui.components import LiveDot
            self._live_dot = LiveDot("idle", self.center_label)
        level = "success" if state == "Sniping" else "warning" if state.startswith(("Paused", "Starting")) else "idle"
        if self._live_dot.state != level:
            self._live_dot.set_state(level)
        self.center_label.setText(f"{state}<span style='color:{DS.rgb(c['text_secondary'])}'>"
                                  f"&nbsp;&nbsp;·&nbsp;&nbsp;{clock}</span>")
        lead = DS.px(8)  # the light sits in the pill's left padding
        css = (f"QLabel {{ font-family: '{DS.font_family(12)}'; font-size: {DS.px(12)}px; font-weight: 600;"
               f" color: {DS.rgb(c['text'])}; background: {DS.rgb(c['layer'])};"
               f" border: 1px solid {DS.rgb(c['border'])}; border-radius: {DS.px(13)}px;"
               f" padding: 0 {DS.px(12)}px 0 {lead + self._live_dot.width() + DS.px(4)}px; min-height: {DS.px(26)}px; }}")
        if css != getattr(self, "_pill_css", None):  # this runs every second: restyle only when the theme changed
            self._pill_css = css
            DS.style(self.center_label, css)
        self._place_center_label()

    def _place_center_label(self):
        self.center_label.adjustSize()
        dot = getattr(self, "_live_dot", None)
        if dot is not None:
            dot.move(DS.px(8), (self.center_label.height() - dot.height()) // 2)
        self.center_label.move((self.width() - self.center_label.width()) // 2,
                               (self.height() - self.center_label.height()) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "is_main_window", False):
            self._place_center_label()

    def paintEvent(self, event):
        if not getattr(self, "is_main_window", False):
            return super().paintEvent(event)
        # the main window's bar is painted by the window background (window colour, or frosted glass over a picture)

    def __init__(self, parent, is_main_window=False):
        super().__init__(parent)
        self.parent = parent
        self.setFixedHeight(60)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        
        logo = QLabel()
        logo_pixmap = QPixmap(APP_LOGO)
        rounded = QPixmap(30, 30)
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, 30, 30, 8, 8)
        painter.setClipPath(path)
        scaled = logo_pixmap.scaled(30, 30, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(0, 0, scaled)
        painter.end()
        logo.setPixmap(rounded)
        logo.setStyleSheet("background-color: transparent;")
        logo.setCursor(Qt.CursorShape.ArrowCursor)
        logo.mousePressEvent = lambda event: self.parent.open_snake_game()
        layout.addWidget(logo)

        beta_version_text = f" [BETA {BETA_VERSION}]" if IS_BETA_VERSION else ""
        pre_release_text = f" [PRE-RELEASE {PRE_RELEASE_VERSION}]" if IS_PRE_RELEASE else "" 
        self.title = QLabel(f"TERVA V{CURRENT_VERSION}{beta_version_text}{pre_release_text}")
        self.title.setStyleSheet("font-size: 17px; font-weight: 600; color: #e0e0e0; background-color: transparent; margin-left: 4px;")
        layout.addWidget(self.title)
        if is_main_window:  # the sidebar header already shows the icon and name
            logo.hide()
            self.title.hide()
        
        self.is_main_window = is_main_window
        if is_main_window:
            layout.setContentsMargins(8, 0, 16, 0)  # buttons 16 px in: the close button's red stays off the rounded border
            layout.setSpacing(10)
            self.page_dots = []
            for index in range(0):  # page dots removed in the redesign: the sidebar shows where you are
                dot = PageDot(index)
                dot.clicked.connect(lambda _, i=index: self.parent.tab_widget.setCurrentIndex(i))
                self.page_dots.append(dot)
                layout.addWidget(dot)
            self.center_label = QLabel(self)  # outside the layout: centred on the whole bar, not between the buttons
            self.center_label.setTextFormat(Qt.TextFormat.RichText)
            self.center_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addStretch()
        if is_main_window:
            self._bar_timer = QTimer(self)
            self._bar_timer.timeout.connect(self.refresh_bar)
            self._bar_timer.start(1000)

        self.min_btn = TitleButton("minimize")
        self.min_btn.clicked.connect(getattr(self.parent, "minimize_to_tray", self.parent.showMinimized))
        self.close_btn = TitleButton("close")
        self.close_btn.clicked.connect(self.parent.close)

        layout.addStretch()
        layout.addWidget(self.min_btn)
        layout.addSpacing(2)
        layout.addWidget(self.close_btn)
        self.setStyleSheet("background-color: transparent;" if is_main_window else "background-color: #1a1a1a;")

class KeywordDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyword Selection")
        self.resize(600, 500)
        
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Keyword List", "Status"])
        self.tree.setColumnWidth(0, 300)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.tree)
        
        button_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add List")
        self.remove_btn = QPushButton("Remove List")
        self.save_btn = QPushButton("Save")
        button_layout.addWidget(self.add_btn)
        button_layout.addWidget(self.remove_btn)
        button_layout.addStretch()
        button_layout.addWidget(self.save_btn)
        layout.addLayout(button_layout)
        
        self.add_btn.clicked.connect(self.add_keyword_list)
        self.remove_btn.clicked.connect(self.remove_keyword_list)
        self.save_btn.clicked.connect(self.save_keywords)
        self.load_keywords()
        
        self.setStyleSheet("""
            QTreeWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 4px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 4px;
                border: none;
            }
        """)
    
    def load_keywords(self):
        self.tree.clear()
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        keywords = data
                    else:
                        keywords = data.get("keywords", [])
                    
                    for kw in keywords:
                        item = QTreeWidgetItem(self.tree)
                        item.setText(0, kw['name'])
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            except:
                pass
        else:
            with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                json.dump({"keywords": [], "custom_categories": []}, f)

    def add_keyword_list(self):
        item = QTreeWidgetItem(self.tree)
        item.setText(0, "New Keyword List")
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        self.tree.addTopLevelItem(item)
    
    def remove_keyword_list(self):
        item = self.tree.currentItem()
        if item:
            index = self.tree.indexOfTopLevelItem(item)
            self.tree.takeTopLevelItem(index)
    
    def save_keywords(self):
        keywords = []
        custom_categories = []
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            keyword_name = item.text(0)
            keywords.append({
                "name": keyword_name,
                "ids": []
            })
            if keyword_name not in ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]:
                custom_categories.append(keyword_name)
        
        existing_data = {}
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                    existing_data = json.load(f)
                    if isinstance(existing_data, dict) and "custom_categories" in existing_data:
                        existing_cats = existing_data.get("custom_categories", [])
                        custom_categories = list(set(custom_categories + existing_cats))
            except:
                pass
        
        data_to_save = {
            "keywords": keywords,
            "custom_categories": custom_categories
        }
        
        with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
            json.dump(data_to_save, f, indent=4)
        self.accept()

class HeaderWithPlus(QHeaderView):
    def __init__(self, orientation, parent, plus_callback):
        super().__init__(orientation, parent)
        self.plus_callback = plus_callback
        self.setSectionsClickable(True)
        self._plus_rects = {}
        self.setDefaultSectionSize(int(self.defaultSectionSize() * 1.75))

    def paintSection(self, painter, rect, logicalIndex):
        super().paintSection(painter, rect, logicalIndex)
        btn_size = 18
        x = rect.right() - btn_size - 6
        y = rect.center().y() - btn_size // 2
        plus_rect = QRect(x, y, btn_size, btn_size)
        self._plus_rects[logicalIndex] = plus_rect

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#e8739f")))
        painter.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        painter.drawText(plus_rect, Qt.AlignmentFlag.AlignCenter, "+")
        painter.restore()

    def mousePressEvent(self, event):
        for col, rect in self._plus_rects.items():
            if rect.contains(event.pos()):
                self.plus_callback(col)
                return
        super().mousePressEvent(event)

    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(int(size.height()))
        return size

class AddKeywordDialog(QDialog):
    def __init__(self, category, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Add Keyword to {category}")
        self.setModal(True)
        self.resize(300, 120)
        layout = QVBoxLayout(self)
        self.label = QLabel(f"Enter keyword for {category}:")
        layout.addWidget(self.label)
        self.input = QLineEdit()
        layout.addWidget(self.input)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)
    def get_keyword(self):
        return self.input.text().strip()

class KeywordExportDialog(QDialog):
    def __init__(self, parent=None, keywords_data=None):
        super().__init__(parent)
        self.setWindowTitle("Export Keywords & Blacklists")
        self.setModal(True)
        self.resize(650, 550)
        self.keywords_data = keywords_data or {}
        self.category_checks = {}
        self.advanced_mode = CONFIG_DATA.get("advanced_mode", False)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel("Select items to export:")
        title.setStyleSheet("font-size: 14px; font-weight: bold; color: #e0e0e0;")
        layout.addWidget(title)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Item"])
        self.tree.setColumnCount(1)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setStyleSheet("""
            QTreeWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                outline: none;
            }
            QHeaderView {
                background-color: #3c3c3c;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 8px;
                border: none;
            }
            QTreeWidget::item {
                height: 28px;
                padding: 4px;
                border-bottom: 1px solid #3a3a3a;
            }
        """)

        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = self.keywords_data.get("custom_categories", [])
        all_categories = base_categories + custom_categories

        blacklist_base = ["Global"] + base_categories
        blacklist_categories = blacklist_base + custom_categories

        for category in all_categories:
            cat_item = QTreeWidgetItem()
            cat_check = QCheckBox()
            cat_check.setChecked(True)
            cat_check.setStyleSheet("color: #e0e0e0;")
            self.tree.addTopLevelItem(cat_item)
            self.tree.setItemWidget(cat_item, 0, self.create_category_widget(category, cat_check))

            self.category_checks[category] = {"check": cat_check, "keywords": {}, "blacklist": {}, "regex": None}

            keywords = self.keywords_data.get("keywords", {}).get(category, [])
            if keywords:
                kw_item = QTreeWidgetItem(cat_item)
                kw_item.setExpanded(False)
                kw_check = QCheckBox()
                kw_check.setChecked(True)
                kw_check.setStyleSheet("color: #e0e0e0;")
                self.tree.setItemWidget(kw_item, 0, self.create_check_widget("Keywords", kw_check))
                self.category_checks[category]["keywords_check"] = kw_check
                cat_item.addChild(kw_item)

                for kw in keywords:
                    kw_child_item = QTreeWidgetItem(kw_item)
                    kw_check = QCheckBox()
                    kw_check.setChecked(True)
                    kw_check.setStyleSheet("color: #e0e0e0;")
                    self.tree.setItemWidget(kw_child_item, 0, self.create_keyword_widget(kw, kw_check))
                    self.category_checks[category]["keywords"][kw] = kw_check
                    kw_item.addChild(kw_child_item)

            blacklist = self.keywords_data.get("blacklist", {}).get(category, [])
            if blacklist:
                bl_item = QTreeWidgetItem(cat_item)
                bl_item.setExpanded(False)
                bl_check = QCheckBox()
                bl_check.setChecked(True)
                bl_check.setStyleSheet("color: #e0e0e0;")
                self.tree.setItemWidget(bl_item, 0, self.create_check_widget("Blacklist", bl_check))
                self.category_checks[category]["blacklist_check"] = bl_check
                cat_item.addChild(bl_item)

                for bl in blacklist:
                    bl_child_item = QTreeWidgetItem(bl_item)
                    bl_check = QCheckBox()
                    bl_check.setChecked(True)
                    bl_check.setStyleSheet("color: #e0e0e0;")
                    self.tree.setItemWidget(bl_child_item, 0, self.create_keyword_widget(bl, bl_check))
                    self.category_checks[category]["blacklist"][bl] = bl_check
                    bl_item.addChild(bl_child_item)

            if self.advanced_mode:
                regex_data = self.keywords_data.get("regex", {}).get(category)
                if regex_data:
                    regex_item = QTreeWidgetItem(cat_item)
                    regex_item.setExpanded(False)
                    regex_check = QCheckBox()
                    regex_check.setChecked(True)
                    regex_check.setStyleSheet("color: #e0e0e0;")
                    self.tree.setItemWidget(regex_item, 0, self.create_check_widget("Regex", regex_check))
                    self.category_checks[category]["regex"] = regex_check
                    cat_item.addChild(regex_item)

        for category in blacklist_categories:
            if category in self.category_checks:
                continue
            cat_item = QTreeWidgetItem()
            cat_check = QCheckBox()
            cat_check.setChecked(True)
            cat_check.setStyleSheet("color: #e0e0e0;")
            self.tree.addTopLevelItem(cat_item)
            self.tree.setItemWidget(cat_item, 0, self.create_category_widget(category, cat_check))

            self.category_checks[category] = {"check": cat_check, "keywords": {}, "blacklist": {}, "regex": None}

            blacklist = self.keywords_data.get("blacklist", {}).get(category, [])
            if blacklist:
                bl_item = QTreeWidgetItem(cat_item)
                bl_item.setExpanded(False)
                bl_check = QCheckBox()
                bl_check.setChecked(True)
                bl_check.setStyleSheet("color: #e0e0e0;")
                self.tree.setItemWidget(bl_item, 0, self.create_check_widget("Blacklist", bl_check))
                self.category_checks[category]["blacklist_check"] = bl_check
                cat_item.addChild(bl_item)

                for bl in blacklist:
                    bl_child_item = QTreeWidgetItem(bl_item)
                    bl_check = QCheckBox()
                    bl_check.setChecked(True)
                    bl_check.setStyleSheet("color: #e0e0e0;")
                    self.tree.setItemWidget(bl_child_item, 0, self.create_keyword_widget(bl, bl_check))
                    self.category_checks[category]["blacklist"][bl] = bl_check
                    bl_item.addChild(bl_child_item)

        self.tree.expandAll()
        self.tree.collapseAll()
        for i in range(self.tree.topLevelItemCount()):
            self.tree.expandItem(self.tree.topLevelItem(i))

        layout.addWidget(self.tree)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        button_stylesheet = """
            QPushButton {
                background-color: #e8739f;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                padding: 6px 20px;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
        """
        if CONFIG_DATA.get("gradient_theme", True):
            button_stylesheet = """
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 6px 20px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """

        for btn in buttons.buttons():
            btn.setStyleSheet(button_stylesheet)

        layout.addWidget(buttons)

    def create_category_widget(self, category, checkbox):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(checkbox)
        label = QLabel(category)
        label.setStyleSheet("color: #e0e0e0; font-weight: bold;")
        layout.addWidget(label)
        layout.addStretch()
        return widget

    def create_check_widget(self, label, checkbox):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(20, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(checkbox)
        label_widget = QLabel(label)
        label_widget.setStyleSheet("color: #e0e0e0;")
        layout.addWidget(label_widget)
        layout.addStretch()
        return widget

    def create_keyword_widget(self, keyword, checkbox):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(40, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(checkbox)
        label = QLabel(keyword)
        label.setStyleSheet("color: #e0e0e0;")
        layout.addWidget(label)
        layout.addStretch()
        return widget

    def get_selected_data(self):
        selection = {"keywords": {}, "blacklist": {}, "regex": {}, "custom_categories": []}

        for category, checks in self.category_checks.items():
            if not checks["check"].isChecked():
                continue

            if category in self.keywords_data.get("custom_categories", []):
                selection["custom_categories"].append(category)

            if "keywords_check" in checks and checks["keywords_check"].isChecked():
                selected_keywords = [kw for kw, check in checks["keywords"].items() if check.isChecked()]
                if selected_keywords:
                    selection["keywords"][category] = selected_keywords

            if "blacklist_check" in checks and checks["blacklist_check"].isChecked():
                selected_blacklist = [bl for bl, check in checks["blacklist"].items() if check.isChecked()]
                if selected_blacklist:
                    selection["blacklist"][category] = selected_blacklist

            if self.advanced_mode and checks["regex"] and checks["regex"].isChecked():
                regex_data = self.keywords_data.get("regex", {}).get(category)
                if regex_data:
                    selection["regex"][category] = regex_data

        return selection

class ServerExportDialog(QDialog):
    def __init__(self, parent=None, servers_data=None):
        super().__init__(parent)
        self.setWindowTitle("Export Servers")
        self.setModal(True)
        self.resize(600, 500)
        self.servers_data = servers_data if isinstance(servers_data, list) else servers_data.get("servers", []) if servers_data else []
        self.server_checks = {}
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel("Select servers and channels to export:")
        title.setStyleSheet("font-size: 14px; font-weight: bold; color: #e0e0e0;")
        layout.addWidget(title)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Server"])
        self.tree.setColumnCount(1)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setStyleSheet("""
            QTreeWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                outline: none;
            }
            QHeaderView {
                background-color: #3c3c3c;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 8px;
                border: none;
            }
            QTreeWidget::item {
                height: 28px;
                padding: 4px;
                border-bottom: 1px solid #3a3a3a;
            }
        """)
        
        if len(self.servers_data) == 0:
            no_servers = QTreeWidgetItem(["No servers available"])
            no_servers.setFlags(no_servers.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.tree.addTopLevelItem(no_servers)
        else:
            for server in self.servers_data:
                server_id = server.get('id')
                server_name = server.get('name', 'Unknown')
                
                srv_item = QTreeWidgetItem()
                srv_check = QCheckBox()
                srv_check.setChecked(True)
                srv_check.setStyleSheet("color: #e0e0e0;")
                self.tree.addTopLevelItem(srv_item)
                self.tree.setItemWidget(srv_item, 0, self.create_server_widget(server_name, srv_check))
                
                self.server_checks[server_id] = {"check": srv_check, "channels": {}}
                
                channels = server.get('channels', [])
                if channels:
                    for channel in channels:
                        channel_id = channel.get('id')
                        channel_name = channel.get('name', 'Unknown')
                        
                        ch_item = QTreeWidgetItem(srv_item)
                        ch_check = QCheckBox()
                        ch_check.setChecked(True)
                        ch_check.setStyleSheet("color: #e0e0e0;")
                        self.tree.setItemWidget(ch_item, 0, self.create_channel_widget(channel_name, ch_check))
                        self.server_checks[server_id]["channels"][channel_id] = ch_check
                        srv_item.addChild(ch_item)

        self.tree.expandAll()
        layout.addWidget(self.tree)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        
        button_stylesheet = """
            QPushButton {
                background-color: #e8739f;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                padding: 6px 20px;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
        """
        
        if CONFIG_DATA.get("gradient_theme", True):
            button_stylesheet = """
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 6px 20px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """
        
        for btn in buttons.buttons():
            btn.setStyleSheet(button_stylesheet)
        
        layout.addWidget(buttons)

    def create_server_widget(self, name, checkbox):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(checkbox)
        label = QLabel(name)
        label.setStyleSheet("color: #e0e0e0; font-weight: bold;")
        layout.addWidget(label)
        layout.addStretch()
        return widget

    def create_channel_widget(self, name, checkbox):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(40, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(checkbox)
        label = QLabel(name)
        label.setStyleSheet("color: #e0e0e0;")
        layout.addWidget(label)
        layout.addStretch()
        return widget

    def get_selected_servers(self):
        selection = {}
        
        for server_id, checks in self.server_checks.items():
            srv_check = checks["check"]
            if srv_check.isChecked():
                selected_channels = [ch_id for ch_id, check in checks["channels"].items() if check.isChecked()]
                selection[server_id] = selected_channels
        
        return selection

class ClickableLabel(QLabel):
    def __init__(self, text, url, parent=None):
        super().__init__(text, parent)
        self.url = url
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            webbrowser.open(self.url)
        super().mousePressEvent(event)






class RobloxInstallDialog(QDialog):
    update_signal = pyqtSignal(str)
    finish_signal = pyqtSignal(bool)
    
    def __init__(self, parent=None, latest_version=""):
        super().__init__(parent)
        self.setWindowTitle("Installing Roblox")
        self.setFixedSize(500, 375)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        
        self.latest_version = latest_version
        self.installation_canceled = False
        self.drag_position = None
        
        self.setup_ui()
        self.apply_rounded_corners()
        
        self.update_signal.connect(self.do_update_history)
        self.finish_signal.connect(self.do_finish)
        
        QTimer.singleShot(100, self.start_installation)
        
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint()
            event.accept()
            
    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and self.drag_position is not None:
            delta = event.globalPosition().toPoint() - self.drag_position
            self.move(self.pos() + delta)
            self.drag_position = event.globalPosition().toPoint()
            event.accept()
            
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = None
            event.accept()
        
    def apply_rounded_corners(self):
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 20, 20)
        region = QRegion(path.toFillPolygon().toPolygon())
        self.setMask(region)
        
    def setup_ui(self):
        if CONFIG_DATA["stillbackground"]:
            self.bg_widget = StarryBackgroundStill(self)
        else:
            self.bg_widget = StarryBackground(self)
        self.bg_widget.setGeometry(0, 0, self.width(), int(self.height() * 1.25))
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        title_bar = ModernTitleBar(self)
        title_bar.title.setText("Installing Roblox")
        title_bar.min_btn.hide()
        layout.addWidget(title_bar)
        
        content_frame = GradientFrame()
        content_frame.setStyleSheet("border-radius: 12px;")
        content_layout = QVBoxLayout(content_frame)
        content_layout.setContentsMargins(20, 20, 20, 20)
        content_layout.setSpacing(15)
        
        self.status_label = QLabel(f"Installing Roblox version {self.latest_version.replace('version-', '')}...")
        self.status_label.setStyleSheet("font-size: 18px; color: #e0e0e0;")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        content_layout.addWidget(self.status_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #2d2d2d;
                border: 1px solid #444;
                border-radius: 6px;
                text-align: center;
                color: white;
                height: 24px;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                border-radius: 4px;
                margin: 1px;
            }
        """)
        content_layout.addWidget(self.progress_bar)
        
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(5)
        self.history_labels = []
        for i in range(3):
            label = QLabel("")
            label.setStyleSheet(f"font-size: {12 - i * 2}px; color: {'#e0e0e0' if i == 0 else '#888888'};")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            self.history_labels.append(label)
            self.history_layout.addWidget(label)
        
        content_layout.addLayout(self.history_layout)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setFixedHeight(35)
        if CONFIG_DATA["gradient_theme"]:
            self.cancel_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #ff5555, stop:1 #ff5555);
                    color: white;
                    font-weight: 500;
                    font-size: 14px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #ff6666, stop:1 #ff6666);
                }
            """)
        else:
            self.cancel_btn.setStyleSheet("""
                QPushButton {
                    background-color: #ff5555;
                    color: white;
                    font-weight: 500;
                    font-size: 14px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #ff6666;
                }
            """)
        self.cancel_btn.clicked.connect(self.cancel_installation)
        content_layout.addWidget(self.cancel_btn)
        
        layout.addWidget(content_frame)
        
    def do_update_history(self, message):
        for i in range(2, 0, -1):
            self.history_labels[i].setText(self.history_labels[i-1].text())
            self.history_labels[i].setStyleSheet(f"font-size: {12 - i * 2}px; color: #888888;")
        self.history_labels[0].setText(message)
        self.history_labels[0].setStyleSheet("font-size: 12px; color: #e0e0e0;")
        
    def update_history(self, message):
        self.update_signal.emit(message)
        
    def do_finish(self, success):
        if success:
            self.accept()
        else:
            self.reject()
        
    def start_installation(self):
        def install_thread():
            try:
                self.update_history("Downloading Roblox installer...")
                
                installer_url = "https://www.roblox.com/download/client?os=win"
                temp_dir = tempfile.gettempdir()
                installer_path = os.path.join(temp_dir, "RobloxPlayerLauncher.exe")
                
                if os.path.exists(installer_path):
                    os.remove(installer_path)
                
                urllib.request.urlretrieve(installer_url, installer_path)
                self.update_history("Download complete, launching installer...")
                
                # As you, never as admin: the file sits in Temp, which any program you run could replace.
                start_as_user([installer_path, "--silent", "--no-launch"])
                self.update_history("Installer launched, waiting for completion...")
                
                start_time = time.time()
                timeout_seconds = 300
                
                while time.time() - start_time < timeout_seconds:
                    if self.installation_canceled:
                        self.update_history("Installation canceled by user")
                        self.finish_signal.emit(False)
                        return
                    
                    if self.is_roblox_installed():
                        self.update_history("Installation completed successfully!")
                        self.finish_signal.emit(True)
                        return
                    
                    time.sleep(2)
                
                self.update_history("Installation timeout - please install manually")
                self.finish_signal.emit(False)
                
            except Exception as e:
                logging.error(f"Installation error: {e}")
                self.update_history(f"Installation failed: {str(e)}")
                self.finish_signal.emit(False)
        
        thread = threading.Thread(target=install_thread, daemon=True)
        thread.start()
    
    def is_roblox_installed(self):
        try:
            common_paths = [
                os.path.expanduser(f"~/AppData/Local/Roblox/Versions/{self.latest_version}"),
                rf"C:\Program Files (x86)\Roblox\Versions\{self.latest_version}",
            ]
            
            for version_path in common_paths:
                exe_path = os.path.join(version_path, "RobloxPlayerBeta.exe")
                if os.path.exists(exe_path):
                    return True
            
            bootstrapper_paths = [
                os.path.expanduser("~/AppData/Local/Bloxstrap/Versions"),
                os.path.expanduser("~/AppData/Local/Fishstrap/Versions"),
                os.path.expanduser("~/AppData/Local/Froststrap/Versions"),
                os.path.expanduser("~/AppData/Roaming/Froststrap/Versions"),
            ]
            
            for bootstrapper_path in bootstrapper_paths:
                if os.path.exists(bootstrapper_path):
                    for item in os.listdir(bootstrapper_path):
                        if item == self.latest_version:
                            exe_check = os.path.join(bootstrapper_path, item, "RobloxPlayerBeta.exe")
                            if os.path.exists(exe_check):
                                return True
            
            return False
        except Exception:
            return False
    
    def cancel_installation(self):
        self.installation_canceled = True
        for proc in psutil.process_iter(['name', 'pid']):
            try:
                proc_name = proc.info['name'].lower()
                if 'robloxplayerlauncher' in proc_name:
                    proc.kill()
            except:
                pass
        self.close()

class URLCache:
    def __init__(self, ttl_seconds: int = 60):
        self.cache = {}
        self.ttl = ttl_seconds
    
    def get(self, key: str):
        if key in self.cache:
            timestamp, value = self.cache[key]
            if time.time() - timestamp < self.ttl:
                return value
            del self.cache[key]
        return None
    
    def set(self, key: str, value: str):
        self.cache[key] = (time.time(), value)
    
    def clear(self):
        now = time.time()
        expired = [k for k, (t, _) in self.cache.items() if now - t >= self.ttl]
        for k in expired:
            del self.cache[k]


# ---------------- seeing through disguised letters ----------------
# Cyrillic/Greek lookalikes and small capitals -> Latin (NFKC alone doesn't map these).
_LOOKALIKES = {
    "а": "a", "в": "b", "е": "e", "ё": "e", "г": "r", "һ": "h", "і": "i", "ї": "i", "ј": "j", "к": "k", "м": "m",
    "н": "h", "о": "o", "р": "p", "с": "c", "ѕ": "s", "т": "t", "у": "y", "х": "x", "ԁ": "d", "ԛ": "q", "ԝ": "w",
    "ɡ": "g", "ı": "i", "ӏ": "l",
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u",
    "χ": "x", "γ": "y", "ω": "w",
    "ᴀ": "a", "ʙ": "b", "ᴄ": "c", "ᴅ": "d", "ᴇ": "e", "ꜰ": "f", "ɢ": "g", "ʜ": "h", "ɪ": "i", "ᴊ": "j", "ᴋ": "k",
    "ʟ": "l", "ᴍ": "m", "ɴ": "n", "ᴏ": "o", "ᴘ": "p", "ǫ": "q", "ʀ": "r", "ꜱ": "s", "ᴛ": "t", "ᴜ": "u", "ᴠ": "v",
    "ᴡ": "w", "ʏ": "y", "ᴢ": "z",
}
_LOOKALIKES.update({k.upper(): v for k, v in _LOOKALIKES.items() if k.upper() != k})
_LOOKALIKE_TABLE = str.maketrans(_LOOKALIKES)
_EMOJI_LETTER_RANGES = (0x1F1E6, 0x1F130, 0x1F150, 0x1F170)  # 🇦 regional, 🄰 squared, 🅐 circled, 🅰 negative squared
_LEET_TABLE = str.maketrans({"3": "e", "1": "i", "4": "a", "0": "o", "5": "s", "$": "s", "7": "t", "@": "a"})

def normalize_disguises(text):
    # 𝐒𝐓𝐀𝐑 / ｓｔａｒ (NFKC), ѕingulаrity (lookalikes), ᴊᴇsᴛᴇʀ (small caps), 🇯🇪🇸🇹🇪🇷 / 🅹🅴🆂🆃🅴🆁 (emoji letters),
    # j̷e̷s̷t̷e̷r̷ / jéstér (marks) -> plain letters.
    text = unicodedata.normalize("NFKC", text).translate(_LOOKALIKE_TABLE)
    out = []
    for ch in text:
        code = ord(ch)
        for start in _EMOJI_LETTER_RANGES:
            if start <= code < start + 26:
                ch = chr(ord("a") + code - start)
                break
        out.append(ch)
    text = unicodedata.normalize("NFKD", "".join(out))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")

def collapse_repeats(text):
    # "jeeesterrr" -> "jester"
    return re.sub(r"([a-z])\1+", r"\1", text)

def join_spelled_letters(text):
    # "l.o.s.t", "r-a-d-i-a-n-t", "l_o_s_t" -> "lost", "radiant": single letters split by symbols become one word
    return re.sub(r"(?<![a-z0-9])(?:[a-z0-9][^a-z0-9\s]{1,3}){2,}[a-z0-9](?![a-z0-9])",
                  lambda m: re.sub(r"[^a-z0-9]", "", m.group(0)), text)

def within_one_edit(a, b):
    # True when a and b differ by at most one inserted, deleted or changed letter, or two swapped letters
    # ("raidant" for "radiant").
    if len(a) == len(b) and len(a) > 1:
        diff = [k for k in range(len(a)) if a[k] != b[k]]
        if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
            return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] != b[j]:
            edits += 1
            if edits > 1:
                return False
            if len(a) == len(b):
                i += 1
            j += 1
        else:
            i += 1
            j += 1
    return edits + (len(b) - j) <= 1

# The game's own biome announcement lines: people paste these instead of the biome name to dodge keyword snipers.
BIOME_PHRASES = {
    "Singularity": ("the world around you distorts and stretches",),
}

_word_start_cache = {}

SHORT_KEYWORD = 6  # keywords shorter than this must be a whole word

def keyword_at_word_start(keyword, text, whole_word_if_short=False):
    # "singul" matches "singularity" but not "using"; "gli" not "english".
    # whole_word_if_short: short keywords must be the whole word ("sing" not "single", "rin" not "ring").
    strict = whole_word_if_short and len(re.sub(r"[^a-z0-9]", "", keyword)) < SHORT_KEYWORD
    key = (keyword, strict)
    pattern = _word_start_cache.get(key)
    if pattern is None:
        pattern = _word_start_cache[key] = re.compile(r'(?<![a-z0-9])' + re.escape(keyword) + (r'(?![a-z0-9])' if strict else ''))
    return pattern.search(text) is not None

class KeywordMatcher:
    def __init__(self, keywords_file):
        self.keywords_file = keywords_file
        self.categories_to_check = []
        self.keyword_map = {}
        self.regex_map = {}
        self.squeezed_regex_map = {}
        self.blacklist_map = {}
        self._load_keywords()
    
    def _load_keywords(self):
        try:
            with open(self.keywords_file, 'r') as f:
                data = json.load(f)
        except:
            data = {"keywords": {}, "blacklist": {}, "regex": {}, "custom_categories": []}
        
        for category, keywords in data.get("keywords", {}).items():
            self.keyword_map[category] = set(kw.lower() for kw in keywords)
        
        for category, keywords in data.get("blacklist", {}).items():
            self.blacklist_map[category] = set(kw.lower() for kw in keywords)
        self.end_words = list(data.get("end_words", DEFAULT_END_WORDS))
        
        for category, regex_data in data.get("regex", {}).items():
            pattern = regex_data.get("pattern", "")
            flags_list = regex_data.get("flags", [])
            flags = 0
            if "i" in flags_list:
                flags |= re.IGNORECASE
            if "m" in flags_list:
                flags |= re.MULTILINE
            try:
                self.regex_map[category] = (re.compile(pattern, flags), flags_list)
                # for squeezed text ("jesteratthehouse") word-boundary checks can't apply
                loose = re.sub(r"\(\?[=!][^)]*\)", "", pattern).replace("\\b", "")
                self.squeezed_regex_map[category] = re.compile(loose, flags)
            except re.error:
                pass
    
    def update_categories(self, config_data):
        self.categories_to_check = []
        
        category_map = {
            "glitchsniping": "Glitched",
            "dreamsniping": "Dreamspace", 
            "cybersniping": "Cyberspace",
            "singularitysniping": "Singularity",
            "jestersniping": "Jester",
            "voidcoinsniping": "Void Coin",
            "rinsniping": "Rin"
        }
        
        for config_key, category in category_map.items():
            if config_data.get(config_key, False):
                self.categories_to_check.append(category)
        
        for custom_cat in self.keyword_map.keys():
            if custom_cat not in category_map.values():
                setting_name = f"customcat_{custom_cat.replace(' ', '_')}"
                if config_data.get(setting_name, False):
                    self.categories_to_check.append(custom_cat)
        self.categories_to_check = in_biome_order(self.categories_to_check)
    
    def check_keywords(self, content_lower, skip=()):
        categories = [c for c in self.categories_to_check if c not in skip]
        for category in categories:
            keywords = self.keyword_map.get(category)
            if keywords:
                for kw in keywords:
                    if keyword_at_word_start(kw, content_lower, whole_word_if_short=True):
                        return True, category, kw

            if category in self.regex_map:
                pattern, _ = self.regex_map[category]
                if pattern.search(content_lower):
                    return True, category, "regex_match"

            for phrase in BIOME_PHRASES.get(category, ()):
                if phrase in content_lower:
                    return True, category, phrase

        # Odd spacing / symbols between letters: squeeze them out and look for longer keywords (5+ letters,
        # so short ones like "sing" or "gli" can't match across word boundaries).
        squeezed = re.sub(r'[^a-z0-9]', '', content_lower)
        for category in categories:
            if category in self.squeezed_regex_map and self.squeezed_regex_map[category].search(squeezed):
                return True, category, "regex_match"  # e.g. "J  e - s ~ t  e  r" squeezes to "jester"
            for kw in self.keyword_map.get(category) or ():
                bare = re.sub(r'[^a-z0-9]', '', kw)
                if len(bare) >= SHORT_KEYWORD and bare in squeezed:
                    return True, category, kw

        # One-letter typos in long names only (singularty, dreamspce): words and word pairs vs keywords of 7+ letters.
        words = re.findall(r"[a-z]+", content_lower)
        candidates = words + [a + b for a, b in zip(words, words[1:])]
        for category in categories:
            for kw in self.keyword_map.get(category) or ():
                bare = re.sub(r"[^a-z]", "", kw)
                if len(bare) >= 7 and any(within_one_edit(word, bare) for word in candidates):
                    return True, category, kw
        return False, None, None
    
    def check_blacklist(self, content_lower, matched_category = None) -> bool:
        if "Global" in self.blacklist_map:
            for kw in self.blacklist_map["Global"]:
                if keyword_at_word_start(kw, content_lower):
                    return True

        if matched_category and matched_category in self.blacklist_map:
            for kw in self.blacklist_map[matched_category]:
                if keyword_at_word_start(kw, content_lower):
                    return True
        
        return False
    
    def reload(self):
        # Start clean: a removed category or keyword must not keep matching until the next restart.
        self.keyword_map, self.regex_map, self.squeezed_regex_map, self.blacklist_map = {}, {}, {}, {}
        self._load_keywords()


# Merchants and items, not biomes: Roblox's biome line can't confirm or disprove them.
NOT_BIOME_CATEGORIES = {"Jester", "Void Coin", "Rin"}


def biome_verdict(matcher, category, biome):
    """("true" | "bait" | "unknown", the name to show) for the biome Roblox shows vs the snipe's category.
    Roblox's text ("STARFALL", "LOST FOREST") is matched to a category with the same keywords as Discord messages;
    text no category matches (NORMAL, the Japanese-named biomes...) is shown as it is."""
    if not biome:
        return "unknown", None
    found = matcher.check_keywords(biome.lower())[1]
    shown = found or biome
    if not category or category in NOT_BIOME_CATEGORIES:
        return "unknown", shown
    return ("true" if found == category else "bait"), shown


class URLExtractor:
    CHAR_TRANSLATION = str.maketrans({
        '[': ' ', ']': ' ', '(': ' ', ')': ' ', '{': ' ', '}': ' ',
        '`': ' ', '~': ' ', '|': ' ', '\n': ' ', '\r': ' ', '\t': ' '
    })
    # Discord ```ansi``` colour codes ("\x1b[2;33m", or "[2;33m" when the escape character is lost)
    ANSI_PATTERN = re.compile(r'\x1b\[[0-9;]*[A-Za-z]|\[[0-9]+(?:;[0-9]+)*m')
    CONTROL_CHARS_PATTERN = re.compile(r'[\x00-\x1F\x7F-\x9F]')
    UNICODE_PATTERN = re.compile(r'[\u2000-\uFFFF]')
    
    URL_PATTERN = re.compile(
        r'(?:(?:https?|roblox)://[^\s<>"]+|www\.[^\s<>"]+\.[^\s<>"]+|(?:ro\.pro|ropro\.io|join-rbx\.vexsys\.site|roseal\.live|fishstrap\.app)/[^\s<>"]+)',
        re.IGNORECASE
    )
    PRIVATE_SERVER_PATTERN = re.compile(
        r'roblox\.com/games/(\d+)/[^?]+\?(?:private[_-]?server[_-]?link[_-]?code)=([\w-]+)',
        re.IGNORECASE
    )
    SHARE_CODE_PATTERN = re.compile(r'roblox\.com/share(?:-links)?\?code=([a-z0-9_-]+)', re.IGNORECASE)
    DEEPLINK_PATTERN = re.compile(r'roblox\.com/games/start\?placeId=(\d+)', re.IGNORECASE)
    REDIRECT_GAME_PATTERN = re.compile(r'launchData=(\d+)/([a-f0-9\-]+)', re.IGNORECASE)
    ROPRO_PATTERN = re.compile(r'(?:ro\.pro|ropro\.io)/(?:join/)?([a-zA-Z0-9]+)', re.IGNORECASE)
    JOIN_RBX_PUBLIC_PATTERN = re.compile(r'join-rbx\.vexsys\.site/public\?placeid=(\d+)&gameinstanceid=([A-Za-z0-9\-]+)', re.IGNORECASE)
    JOIN_RBX_PRIVATE_SHARE_PATTERN = re.compile(r'join-rbx\.vexsys\.site/private\?share_code=([A-Za-z0-9]+)', re.IGNORECASE)
    JOIN_RBX_PRIVATE_SERVER_PATTERN = re.compile(r'join-rbx\.vexsys\.site/private\?placeid=(\d+)&link_code=([A-Za-z0-9\-]+)', re.IGNORECASE)
    ROSEAL_PATTERN = re.compile(r'roseal\.live/join\?placeId=(\d+)&gameInstanceId=([A-Za-z0-9\-]+)', re.IGNORECASE)
    FISHSTRAP_PATTERN = re.compile(r'fishstrap\.app/v1/joingame\?placeId=(\d+)&gameInstanceId=([A-Za-z0-9\-]+)', re.IGNORECASE)
    
    @staticmethod
    def clean_content(content: str, joined: bool = False) -> str:
        # joined=True removes colour codes without leaving a gap, so "J[..]e[..]s[..]t" reads "jest".
        content = normalize_disguises(content)  # fancy fonts, lookalikes, small caps, emoji letters, marks
        content = URLExtractor.ANSI_PATTERN.sub('' if joined else ' ', content)
        # line breaks and tabs become spaces BEFORE control characters are removed: a link on one line and
        # "lost forest" on the next were glued into "...type=Serverlost forest", losing the keyword
        content = re.sub(r"[\r\n\t]+", " ", content)
        content = URLExtractor.CONTROL_CHARS_PATTERN.sub('', content)
        content = URLExtractor.UNICODE_PATTERN.sub('', content)
        content = content.translate(URLExtractor.CHAR_TRANSLATION)
        return content.lower()
    
    @staticmethod
    def keyword_texts(content: str) -> list:
        # The texts keywords are checked against (all without links): as written, colour codes joined,
        # and each of those with leetspeak read as letters (j3st3r) and stretched letters collapsed (jeeester).
        texts = []
        for joined in (False, True):
            base = join_spelled_letters(URLExtractor.text_without_links(URLExtractor.clean_content(content, joined=joined)))
            for text in (base, base.translate(_LEET_TABLE), collapse_repeats(base), collapse_repeats(base.translate(_LEET_TABLE))):
                if text not in texts:
                    texts.append(text)
        return texts

    @staticmethod
    def text_without_links(content: str) -> str:
        # What keywords are checked against: link codes like "...404..." must never count as a keyword.
        return re.sub(r'\s+', ' ', URLExtractor.URL_PATTERN.sub(' ', content)).strip()

    @staticmethod
    def extract_urls(content: str) -> list:
        return URLExtractor.URL_PATTERN.findall(content)
    
    @staticmethod
    def parse_private_server(url: str):
        match = URLExtractor.PRIVATE_SERVER_PATTERN.search(url)
        if match:
            return match.group(1), match.group(2)
        return None
    
    @staticmethod
    def parse_share_code(url: str):
        share_link = URLExtractor.parse_share_link(url)
        return share_link[0] if share_link else None

    @staticmethod
    def parse_share_link(url: str):
        """(code, type) for supported Roblox share links; legacy links without type are server invites."""
        try:
            if "://" not in url:
                url = "https://" + url
            parsed = urlparse(url)
            if parsed.netloc.lower() not in ("roblox.com", "www.roblox.com") or parsed.path.lower().rstrip("/") not in ("/share", "/share-links"):
                return None
            query = parse_qs(parsed.query)
            code = query.get("code", [""])[0].rstrip(")]}>.,!?;")
            link_type = query.get("type", ["Server"])[0].rstrip(")]}>.,!?;")
        except (TypeError, ValueError):
            return None
        if not re.fullmatch(r"[A-Za-z0-9_-]+", code):
            return None
        supported_types = {"server": "Server", "experienceinvite": "ExperienceInvite"}
        normalized_type = supported_types.get(link_type.lower())
        return (code, normalized_type) if normalized_type else None
    
    @staticmethod
    def parse_deeplink(url: str):
        match = URLExtractor.DEEPLINK_PATTERN.search(url)
        if match:
            place_id = match.group(1)
            launch_match = URLExtractor.REDIRECT_GAME_PATTERN.search(url)
            if launch_match:
                return place_id, f"{launch_match.group(1)}/{launch_match.group(2)}"
            return place_id, None
        return None
    
    @staticmethod
    def parse_ropro(url: str):
        match = URLExtractor.ROPRO_PATTERN.search(url)
        if match:
            return match.group(1)
        return None
    
    @staticmethod
    def parse_joinrbx_public(url: str):
        match = URLExtractor.JOIN_RBX_PUBLIC_PATTERN.search(url)
        if match:
            return match.group(1), match.group(2)
        return None
    
    @staticmethod
    def parse_joinrbx_share(url: str):
        match = URLExtractor.JOIN_RBX_PRIVATE_SHARE_PATTERN.search(url)
        if match:
            return match.group(1)
        return None
    
    @staticmethod
    def parse_joinrbx_private(url: str):
        match = URLExtractor.JOIN_RBX_PRIVATE_SERVER_PATTERN.search(url)
        if match:
            return match.group(1), match.group(2)
        return None
    
    @staticmethod
    def parse_roseal(url: str):
        match = URLExtractor.ROSEAL_PATTERN.search(url)
        if match:
            return match.group(1), match.group(2)
        return None

    @staticmethod
    def parse_fishstrap(url: str):
        match = URLExtractor.FISHSTRAP_PATTERN.search(url)
        if match:
            return match.group(1), match.group(2)
        return None


class InputNoticeDialog(QDialog):
    def __init__(self, parent=None, title="", message="", placeholder="", accept_text="Submit", cancel_text="Cancel"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(500)  # height fits the content (a fixed 300 px left a big gap above the message)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        self.message_label = QLabel(message)
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet("font-size: 13px; color: #e0e0e0;")
        layout.addWidget(self.message_label)
        
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText(placeholder)
        self.input_field.setStyleSheet("""
            QLineEdit {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 4px;
                padding: 8px;
                font-size: 13px;
            }
        """)
        layout.addWidget(self.input_field)
        
        button_box = QDialogButtonBox()
        accept_btn = button_box.addButton(accept_text, QDialogButtonBox.ButtonRole.AcceptRole)
        cancel_btn = button_box.addButton(cancel_text, QDialogButtonBox.ButtonRole.RejectRole)
        accept_btn.setStyleSheet("background-color: #e8739f; color: white; border-radius: 4px; padding: 6px 12px;")
        cancel_btn.setStyleSheet("background-color: #ff5555; color: white; border-radius: 4px; padding: 6px 12px;")
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
    
    def get_value(self):
        return self.input_field.text().strip()
    
    @staticmethod
    def get_input(parent, title, message, placeholder="", accept_text="Submit", cancel_text="Cancel"):
        dialog = InputNoticeDialog(parent, title, message, placeholder, accept_text, cancel_text)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.get_value()
        return None

class MainWindow(QMainWindow):
    _pressed_keys = set()
    _key_listener = None
    webhook_test_result_signal = pyqtSignal(bool, str)
    bot_status_signal = pyqtSignal(str)  # from the bot thread to the Miscellaneous status line
    ui_call = pyqtSignal(object)  # run a function on the UI thread (Qt widgets and timers only work there)

    def __init__(self):
        super().__init__()

    def initialize_ui(self):
        logging.info("Initializing MainWindow")
        beta_version_text = f" [BETA {BETA_VERSION}]" if IS_BETA_VERSION else ""
        pre_release_text = f" [PRE-RELEASE {PRE_RELEASE_VERSION}]" if IS_PRE_RELEASE else ""
        self.setWindowTitle(f"TERVA V{CURRENT_VERSION}{beta_version_text}{pre_release_text}")  # the full version (strip('.0') turned 3.10.0 into 3.1)
        # resizable (drag the bottom-right corner); narrower than 1080 crams the pages, but never larger than the screen
        # (e.g. 1366x768 at 150% scaling is only 910x512 for the app)
        screen = QApplication.primaryScreen().availableGeometry() if QApplication.primaryScreen() else None
        self.setMinimumSize(min(1080, screen.width()) if screen else 1080, min(720, screen.height()) if screen else 720)
        self.resize(1245, 720)  # the owner's own window size as the default
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._current_toast_thread = None
        self._toast_cancel_flag = False
        self.custom_category_checkboxes = {}
        self.init_key_listener()
        self.notifier = Notifier(CONFIG_DATA, play_sound=lambda: notification_sound().play(), reduce_motion=reduce_animations,
                                 roblox_hwnd=lambda: self._roblox_window() if platform.system() == "Windows" else None)
        self.notifier.paused = lambda: sniper_paused  # paused: silent, and no new snipe cards
        self.notifier.default_icon = _biome_icon_path("_default")  # the app's compass icon on every card without a biome picture
        BIOME_RESULT_CALLBACKS.append(self._on_biome_result)  # true / bait after each join (see _watch_biome)
        self.presence = discord_presence.Presence(  # Discord status; Discord clears it by itself when the app closes
            lambda: str(latest_roblox_log() or "") or None, lambda: bool(CONFIG_DATA.get("discord_presence", True)),
            paused=lambda: sniper_paused, version=CURRENT_VERSION)
        if not IN_TESTS:  # tests never talk to the real Discord
            self._start_presence()
        self.url_cache = URLCache(ttl_seconds=60)
        self.keyword_matcher = KeywordMatcher(KEYWORDS_FILE)
        self.RAW_VERSION_STR = RAW_VERSION_STR

        if platform.system() == 'Darwin':
            self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
            font = self.font()
            font.setPointSize(font.pointSize() + 1)
            self.setFont(font)

        self.default_keywords = default_keywords_data()
        self.default_servers = [
            {
                "name": "maincord",
                "id": "1186570213077041233",
                "channels": [
                    {
                        "name": "biomes",
                        "id": "1282542323590496277"
                    }
                ]
            }
        ]
        
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.central_widget.setStyleSheet("""
            QWidget {
                border-radius: 12px;
            }
        """)
        
        if CONFIG_DATA["stillbackground"] == False:
            self.bg_widget = StarryBackground(self.central_widget)
        elif CONFIG_DATA["stillbackground"] == True:
            self.bg_widget = StarryBackgroundStill(self.central_widget)
        self.bg_widget.setGeometry(0, 0, self.width(), self.height())

        self.drag_start_position = None
        self.initial_window_pos = None
        self.central_widget.setMouseTracking(True)

        main_layout = QVBoxLayout(self.central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        self.title_bar = ModernTitleBar(self, True)
        self.title_bar.setFixedHeight(48)
        self.title_bar.layout().insertWidget(0, self._brand_block())  # brand left, status pill centre, buttons right
        main_layout.addWidget(self.title_bar)

        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(8, 0, 8, 8)
        content_layout.setSpacing(8)

        self.sidebar = GradientFrame(preset="pane", flat_when_solid=True)
        self.sidebar.setFixedWidth(216)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(4, 4, 4, 8)
        sidebar_layout.setSpacing(0)

        # Compact 32px rows under small group captions; one glass pill slides behind the current row.
        nav = QWidget()
        self.nav_pill = NavPill(nav)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)
        self.nav_buttons = {}
        nav_layout.addSpacing(12)
        for index, text in enumerate(PAGES):
            self.nav_buttons[index] = self.create_sidebar_btn(text)
            nav_layout.addWidget(self.nav_buttons[index])
        nav_layout.addStretch()
        nav_scroll = QScrollArea()  # scrolls only when the window is too short for every row
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_scroll.setWidget(nav)
        sidebar_layout.addWidget(nav_scroll, 1)
        self.sidebar_status = SidebarStatus()  # state + Start/Stop, reachable from every page
        self.sidebar_status.toggle.connect(lambda: (self.toggle_sniping(), QTimer.singleShot(150, self._sync_sidebar_status)))
        self._sidebar_timer = QTimer(self)
        self._sidebar_timer.timeout.connect(self._sync_sidebar_status)
        self._sidebar_timer.start(1000)

        self.tab_widget = QTabWidget()
        self.tab_widget.setDocumentMode(True)
        self.tab_widget.setTabBarAutoHide(False)
        self.tab_widget.tabBar().setVisible(False)
        # The pane glass and its backplate are painted by the galaxy background behind it.
        themed(self.tab_widget, lambda: "QTabWidget::pane { border: none; background: transparent; }" + scrollbar_css())
        self.bg_widget.backplate = self.tab_widget
        self.bg_widget.acrylic_panels = [(self.title_bar, "base", (8, 6, -8, -6), menu_opacity),
                                         (self.sidebar, "base", (0, 0, 0, 0), menu_opacity),
                                         (self.sidebar_status, "base", (0, 0, 0, 0), menu_opacity),
                                         (self.tab_widget, "layer", (0, 0, 0, 0), menu_opacity)]
        self.bg_widget.solid_panels = [self.sidebar_status]
        self.bg_widget.round_window = True
        self.tab_widget.currentChanged.connect(lambda _: self._sync_nav_pill(True))
        self.tab_widget.currentChanged.connect(self._animate_page_in)
        self.tab_widget.currentChanged.connect(lambda _: self.title_bar.refresh_bar())
        
        self.sniper_tab = self.create_sniper_tab()
        self.accounts_tab = self.create_accounts_tab()
        self.keywords_tab = self.create_keywords_tab()
        self.servers_tab = self.create_servers_tab()
        self.settings_tab = self.create_settings_tab()
        self.logs_tab = self.create_logs_tab()
        self.credits_tab = self.create_credits_tab()
        self.history_tab = self.create_history_tab()
        
        self.config = CONFIG_DATA  # the Home page reads settings through its controller (this window)
        for page in (self.sniper_tab, self.settings_tab, self.logs_tab, self.credits_tab):
            fold_descriptions_into_info(page)  # old help texts -> "i" badges, before their controls move
        self.settings_page = self._build_settings_page()
        self.home_page = HomePage(self)
        self.keywords_page = KeywordsPage(self)
        self.history_page = HistoryPage(self)
        self.channel_activity = getattr(self, "channel_activity", {})  # channel id -> last message time (watched channels)
        self.servers_page = ServersPage(self)
        self.accounts_page = AccountsPage(self)
        self._history_timer.stop()  # the old History page is replaced (its table stays only as a fallback)
        self.about_page = self._build_about_page()
        for page, name in ((self.home_page, "Home"), (self.history_page, "History"), (self.keywords_page, "Keywords"),
                           (self.servers_page, "Servers"), (self.accounts_page, "Accounts"),
                           (self.settings_page, "Settings"), (self.about_page, "About")):
            self.tab_widget.addTab(page, name)
        self.stillbackground_cb.toggled.connect(self._on_still_background)

        left_column = QVBoxLayout()  # the sidebar, then the sniping panel cut off below it (same 8 px gap as elsewhere)
        left_column.setContentsMargins(0, 0, 0, 0)
        left_column.setSpacing(8)
        left_column.addWidget(self.sidebar, 1)
        self.sidebar_status.setFixedWidth(self.sidebar.width())
        left_column.addWidget(self.sidebar_status)
        content_layout.addLayout(left_column)
        content_layout.addWidget(self.tab_widget)
        main_layout.addLayout(content_layout)
        # After the pages are attached, so these reach every page (not just the sidebar).
        for page in (self.sidebar, self.logs_tab):
            tidy_spacing(page)  # old pages only: the redesigned ones use the design-system spacing
        apply_button_hierarchy(self.tab_widget)
        self.smooth_scroller = SmoothScroller(self)
        self.smooth_scroller.install(self.central_widget)
        
        self.setup_connections()
        # No window-wide style sheet any more: every visible part is styled by the design system (ui/), and the old
        # sheet made each theme change re-match ~800 widgets against hundreds of old rules (1.6 s per change).
        self.load_keywords_data()
        self.refresh_custom_categories()
        self._setup_autosave()
        self._setup_tray()
        self.bot_status_signal.connect(self.bot_status_label.setText)
        self.ui_call.connect(lambda fn: fn(), Qt.ConnectionType.QueuedConnection)
        SNIPE_BOT.status_callback = self.bot_status_signal.emit
        SNIPE_BOT.start(builtin_bot_token(), BUILTIN_CHANNEL_ID)
        self.size_grip = CornerArcGrip(self)  # the window is frameless, so it needs its own resize handle
        self._place_size_grip()
        QTimer.singleShot(0, lambda: self._sync_nav_pill(False))

        self.is_processing = False
        self.pause_timer = QTimer(self)
        self.pause_timer.timeout.connect(self.check_pause_status)
        self.pause_timer.start(1000)
        self.hotkey_monitor_running = False
        self.keyboard = KeyboardController()
        if not hasattr(self, 'hotkey_thread') or not self.hotkey_thread:
            self.hotkey_monitor_running = True
            self.hotkey_thread = threading.Thread(
                target=self.start_hotkey_monitor,
                daemon=True
            )
            self.hotkey_thread.start()
        self.url_cache = {}
        self.resolution_cache = {}
        self.last_process_time = 0
        self.process_lock = asyncio.Lock()
        logging.info("MainWindow initialized")
        if platform.system() == "Windows" and not IN_TESTS:  # tests never touch real apps
            roblox_handoff_prepare()  # the open Roblox's link key is learned now, before any snipe or Quick join

        self._setup_shortcuts()
        self.restore_override_version()  # Settings shows the saved Roblox version from the start
        self._protocol_timer = QTimer(self)  # keeps the chosen Roblox version on roblox:// links (cheap registry read)
        self._protocol_timer.timeout.connect(self._keep_protocol)
        self._protocol_timer.start(60000)
        QTimer.singleShot(3000, self._keep_protocol)
        QTimer.singleShot(4000, self.check_token_async)  # a token changed while the app was closed shows up right away
        self._restore_geometry()
        self._log_warm_timer = QTimer(self)
        self._log_warm_timer.timeout.connect(lambda: threading.Thread(target=self._warm_log_state, daemon=True).start())
        self._log_warm_timer.start(15000)
        QTimer.singleShot(500, self.perform_startup_checks)


    def perform_startup_checks(self):
        self.check_maincord_server_exists()
        self.check_handout_channel_on_launch()
        self.check_locked_pre_release()
        self.check_app_update_async()
        threading.Thread(target=remove_second_roblox_folder, daemon=True, name="SecondRobloxCleanUp").start()
        screens = ", ".join(f"{sc.size().width()}x{sc.size().height()} at {round(sc.devicePixelRatio() * 100)}%"
                            for sc in QApplication.screens())  # read here: Qt screens belong to this thread
        threading.Thread(target=self.log_environment, args=(screens,), daemon=True, name="LogEnvironment").start()

    def check_app_update_async(self):
        """Check the app's GitHub releases off the UI thread; never checks or changes Roblox."""
        def check():
            try:
                update = check_for_update(CURRENT_VERSION)
            except Exception as exc:
                logging.info("App update check unavailable (%s)", type(exc).__name__)
                return
            if update:
                self.run_on_ui(lambda: self._show_app_update(update))

        threading.Thread(target=check, daemon=True, name="AppUpdateCheck").start()
        if not getattr(self, "_update_timer", None):
            self._update_timer = QTimer(self)
            self._update_timer.timeout.connect(self.check_app_update_async)
            self._update_timer.start(6 * 3600 * 1000)

    def show_whats_new_if_new(self):
        """Once per version, the first time it opens with its window showing. Not on a first install (nothing changed
        for a new user): that's a missing last version and no settings yet."""
        last = CONFIG_DATA.get("last_seen_version")
        if last == CURRENT_VERSION or not self.isVisible():
            return
        existing_user = bool(last) or bool(UPDATED_FROM) or bool(CONFIG_DATA.get("token"))
        CONFIG_DATA["last_seen_version"] = CURRENT_VERSION
        save_settings()
        notes = whats_new_markdown(since=last)  # everything since the version you had
        if existing_user and notes:
            WhatsNewDialog(self, CURRENT_VERSION, notes).exec()

    def _show_app_update(self, update):
        if not isinstance(update, dict):
            return
        self._app_update_info = update
        if getattr(self, "_update_notified", None) != update.get("version"):  # once per version, even in the tray
            self._update_notified = update.get("version")
            ready = CONFIG_DATA.get("auto_update", True) and getattr(sys, "frozen", False)
            self.notifier.notify("info", f"TERVA {update['version']} is ready" if ready else
                                 f"TERVA {update['version']} is out",
                                 "Restart the app to update" if ready else "See Home for the release",
                                 key="app-update")
        page = getattr(self, "home_page", None)
        if page is not None:
            page.refresh()




    def check_locked_pre_release(self):
        try:
            if not LOCKED_PRE_RELEASE:
                return
        
            self.show_dismissible_notice(
                "Locked Pre-Release",
                "This is a locked pre-release\n"
                "If you are caught distributing this pre-release, you will have your priviledges revoked.\n"
                "Please refrain from sharing/distributing unreleased versions of TERVA unless you are told you may.",
                "locked_pre_release_warning"
            )
        except Exception as e:
            logging.error(f"Error checking if locked pre-release: {e}")

    def check_maincord_server_exists(self):
        try:
            if not SERVERS_FILE.exists():
                return
            
            with open(SERVERS_FILE, 'r', encoding='utf-8') as f:
                servers = json.load(f)
            
            maincord_exists = False
            for server in servers:
                if server.get('id') == "1186570213077041233":
                    maincord_exists = True
                    break
            
            if not maincord_exists:
                self.show_dismissible_notice(
                    "Maincord Server Missing",
                    "Maincord Server Not Found\n\n"
                    "The maincord server (ID: 1186570213077041233) is missing from your servers list.\n\n"
                    "This server is where most private servers are posted. Without it, you will miss many snipes.\n\n"
                    "Would you like to add the maincord server back?\n\n"
                    "• Name: maincord\n"
                    "• ID: 1186570213077041233\n"
                    "• Channel: biomes (1282542323590496277)",
                    "missing_maincord_warning"
                )
                
                if self.show_missing_maincord_add_dialog():
                    self.add_missing_maincord_server()
        
        except Exception as e:
            logging.error(f"Error checking maincord server: {e}")

    def show_missing_maincord_add_dialog(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Add Maincord Server?")
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setText("Would you like to add the maincord server back?")
        msg.setInformativeText(
            "This will add the maincord server with its default channels:\n\n"
            "• Server Name: maincord\n"
            "• Server ID: 1186570213077041233\n"
            "• Channel: biomes (1282542323590496277)"
        )
        
        add_btn = msg.addButton("Add Maincord", QMessageBox.ButtonRole.AcceptRole)
        later_btn = msg.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        
        msg.exec()
        return msg.clickedButton() == add_btn

    def add_missing_maincord_server(self):
        maincord_server = {
            "name": "maincord",
            "id": "1186570213077041233",
            "enabled": True,
            "channels": [
                {
                    "name": "biomes",
                    "id": "1282542323590496277"
                }
            ]
        }
        
        if not SERVERS_FILE.exists():
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            servers = [maincord_server]
        else:
            with open(SERVERS_FILE, "r", encoding="utf-8") as f:
                servers = json.load(f)
            
            for server in servers:
                if server.get("id") == "1186570213077041233":
                    logging.info("Maincord server already exists")
                    return
            
            servers.append(maincord_server)
        
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        
        self.load_servers()
        logging.info("Added missing maincord server back")

    def check_handout_channel_on_launch(self):
        try:
            if not SERVERS_FILE.exists():
                return
            
            with open(SERVERS_FILE, 'r', encoding='utf-8') as f:
                servers = json.load(f)
            
            for server in servers:
                if server.get('id') == "1186570213077041233":
                    for channel in server.get('channels', []):
                        if channel.get('id') == "1282554696032194593":
                            proceed_clicked = self.show_dismissible_notice(
                                "Others Channel Detected",
                                "WARNING: Others Channel Detected\n\n"
                                "You currently have the others channel (ID: 1282554696032194593) enabled in the maincord server.\n\n"
                                "Only handout servers are posted in this channel. Sniping here may cause:\n"
                                "• A ton of false detections\n"
                                "• Wasted snipes on \"LF\" servers\n"
                                "• Unnecessary pauses and cooldowns\n\n"
                                "It is highly recommended to disable this channel for optimal sniping.",
                                "handout_channel_warning_launch"
                            )
                            if not proceed_clicked:
                                return

                            # if proceed_clicked, then remove others channel from maincord server and save settings
                            server['channels'].remove(channel)
                            with open(SERVERS_FILE, "w", encoding="utf-8") as f:
                                json.dump(servers, f, indent=4)
        except Exception as e:
            logging.error(f"Error checking handout channel: {e}")

    def check_new_roblox_version_on_launch(self):
        try:
            if platform.system() != 'Windows':
                return
            
            response = requests.get("https://clientsettingscdn.roblox.com/v2/client-version/WindowsPlayer", timeout=5)
            if response.status_code != 200:
                return
            
            data = response.json()
            latest_version = data.get("clientVersionUpload", "")
            
            if not latest_version:
                return
            
            current_version = None
            is_version_installed = self.is_roblox_version_installed(latest_version)
            
            if hasattr(self, 'selected_override_version') and self.selected_override_version:
                current_version = self.selected_override_version.get("version") != "N/A"
            
            if not current_version and is_roblox_protocol_overridden():
                target = get_roblox_protocol_target()
                if target:
                    match = re.search(r'versions[\\/]([^\\/]+)[\\/]', target.lower())
                    if match:
                        current_version = match.group(1)
            
            if current_version and current_version != latest_version:
                self.show_roblox_version_outdated_notice(latest_version, current_version, is_version_installed)
            elif not current_version:
                self.show_roblox_version_outdated_notice(latest_version, None, is_version_installed)
                
        except Exception as e:
            logging.error(f"Error checking Roblox version: {e}")

    def is_roblox_version_installed(self, version):
        try:
            logging.info(f"Checking if Roblox version {version} is installed...")
            common_paths = [
                os.path.expanduser(f"~/AppData/Local/Roblox/Versions/{version}"),
                rf"C:\Program Files (x86)\Roblox\Versions\{version}",
            ]
            
            for version_path in common_paths:
                exe_path = os.path.join(version_path, "RobloxPlayerBeta.exe")
                if os.path.exists(exe_path):
                    return True
            
            bootstrapper_paths = [
                os.path.expanduser("~/AppData/Local/Bloxstrap/Versions"),
                os.path.expanduser("~/AppData/Local/Fishstrap/Versions"),
                os.path.expanduser("~/AppData/Local/Froststrap/Versions"),
                os.path.expanduser("~/AppData/Roaming/Froststrap/Versions"),
            ]
            
            for bootstrapper_path in bootstrapper_paths:
                if os.path.exists(bootstrapper_path):
                    for item in os.listdir(bootstrapper_path):
                        if item == version:
                            exe_check = os.path.join(bootstrapper_path, item, "RobloxPlayerBeta.exe")
                            if os.path.exists(exe_check):
                                return True
            
            return False
        except Exception as e:
            logging.error(f"Error checking if Roblox version is installed: {e}")
            return False

    def show_roblox_version_outdated_notice(self, latest_version, current_version, is_version_installed):
        dismissed_notices = CONFIG_DATA.get("dismissed_notices", {})
        if dismissed_notices.get("roblox_version_outdated", False):
            return
        
        msg = QMessageBox(self)
        msg.setWindowTitle("Roblox Protocol Outdated")
        msg.setIcon(QMessageBox.Icon.Warning)
        
        if current_version:
            message = (
                f"Your Roblox protocol is pointing to an outdated version of Roblox.\n\n"
                f"Current version: {current_version.replace('version-', '')}\n"
                f"Latest version{'' if is_version_installed else ' (not installed)'}: {latest_version.replace('version-', '')}\n\n"
                f"Using an outdated version will cause:\n"
                f"• Inability to join private servers\n"
                f"• Compatibility issues with the sniper\n"
                f"• Missing out on snipes due to version mismatches\n\n"
                f"What would you like to do?"
            )
            install_btn_text = "Update Roblox"
        else:
            message = (
                f"No Roblox protocol override is currently set.\n\n"
                f"The latest Roblox version is: {latest_version.replace('version-', '')}\n\n"
                f"Setting up protocol override ensures you always join with the correct Roblox version.\n"
                f"This helps prevent:\n"
                f"• Inability to join private servers\n"
                f"• Compatibility issues with the sniper\n"
                f"• Missing out on snipes due to version mismatches\n\n"
                f"What would you like to do?"
            )
            install_btn_text = "Install Roblox"
        
        msg.setText(message)
        
        override_btn = msg.addButton("Override Protocol Now", QMessageBox.ButtonRole.AcceptRole)
        install_btn = msg.addButton(install_btn_text, QMessageBox.ButtonRole.ActionRole)
        later_btn = msg.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        dont_show_checkbox = QCheckBox("Don't show this again")
        msg.setCheckBox(dont_show_checkbox)
        msg.setDefaultButton(install_btn)
        
        msg.exec()
        
        if dont_show_checkbox.isChecked():
            if "dismissed_notices" not in CONFIG_DATA:
                CONFIG_DATA["dismissed_notices"] = {}
            CONFIG_DATA["dismissed_notices"]["roblox_version_outdated"] = True
            self.save_settings()
        
        clicked_button = msg.clickedButton()
        
        if clicked_button == install_btn:
            self.start_roblox_installation(latest_version)
            
        elif clicked_button == override_btn:
            self.show_roblox_version_selection_for_override(latest_version)

    def start_roblox_installation(self, latest_version):
        dialog = RobloxInstallDialog(self, latest_version=latest_version)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            result = QMessageBox.information(
                self,
                "Installation Complete",
                f"Roblox version {latest_version.replace('version-', '')} has been installed successfully!\n\n"
                f"Would you like to override the protocol to use this version now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            
            if result == QMessageBox.StandardButton.Yes:
                self.find_and_override_new_version(latest_version)
        else:
            if hasattr(dialog, 'installation_canceled') and not dialog.installation_canceled:
                QMessageBox.warning(
                    self,
                    "Installation Failed",
                    f"Failed to install Roblox version {latest_version.replace('version-', '')}.\n\n"
                    f"Please manually install Roblox from https://www.roblox.com/download\n\n"
                    f"Then click 'Override Protocol Now' to set up the protocol."
                )

    def find_and_override_new_version(self, target_version):
        versions = get_installed_roblox_versions()
        
        for version in versions:
            if version.get("version") == target_version:
                self.selected_override_version = version
                CONFIG_DATA["roblox_version_picked"] = True  # you said yes to this version
                self.override_version_label.setText(version["name"])
                
                success = override_roblox_protocol(
                    version["path"],
                    version["type"],
                    version.get("version", "")
                )
                
                if success:
                    self.update_protocol_status()
                    QMessageBox.information(
                        self,
                        "Success",
                        f"Roblox protocol has been overridden to use:\n{version['name']}\n\nVersion: {version.get('version', 'Unknown').replace('version-', '')}"
                    )
                else:
                    QMessageBox.warning(
                        self,
                        "Override Failed",
                        "Failed to override Roblox protocol. Please try running as administrator."
                    )
                return
        
        QMessageBox.warning(
            self,
            "Version Not Found",
            f"Could not find the newly installed version {target_version.replace('version-', '')}.\n\nPlease manually override the protocol using the 'Select Version' button."
        )

    def show_roblox_version_selection_for_override(self, recommended_version):
        dialog = RobloxVersionDialog(self, allow_custom=CONFIG_DATA["advanced_mode"])
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected_version = dialog.get_selected_version()
            if selected_version:
                if selected_version.get("version") != recommended_version:
                    is_installed = self.is_roblox_version_installed(selected_version.get("version", ""))
                    
                    warning_msg = f"You selected version: {selected_version.get('version')}\n\n"
                    warning_msg += f"The recommended latest version is: {recommended_version}\n\n"
                    
                    if not is_installed:
                        warning_msg += f"WARNING: The selected version is not installed!\n\n"
                    
                    warning_msg += f"Using an outdated or uninstalled version will cause issues.\n\n"
                    warning_msg += f"Are you sure you want to use this version?"
                    
                    confirm = QMessageBox.question(
                        self,
                        "Version Mismatch",
                        warning_msg,
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No
                    )
                    if confirm != QMessageBox.StandardButton.Yes:
                        return
                
                self.selected_override_version = selected_version
                CONFIG_DATA["roblox_version_picked"] = True
                self.override_version_label.setText(selected_version["name"])
                
                success = override_roblox_protocol(
                    self.selected_override_version["path"],
                    self.selected_override_version["type"],
                    self.selected_override_version.get("version", "")
                )
                
                if success:
                    self.update_protocol_status()
                    QMessageBox.information(
                        self,
                        "Success",
                        f"Roblox protocol has been overridden to use:\n{selected_version['name']}\n\nVersion: {selected_version.get('version', 'Unknown').replace('version-', '')}"
                    )
                else:
                    QMessageBox.warning(
                        self,
                        "Override Failed",
                        "Failed to override Roblox protocol. Please try running as administrator."
                    )











    def open_snake_game(self):
        try:
            self.snake_game = SnakeGame(self)
            self.snake_game.exec()
        except Exception as e:
            logging.error(f"Error opening snake game: {e}")
            QMessageBox.warning(self, "Error", "Could not open snake game.")

    def mousePressEvent(self, event):
        # Only the top bar and the sidebar move the window (a native move there; a double-click on loose text
        # elsewhere must not turn into a window drag or a maximize).
        pos = event.position().toPoint()
        grips = [w for w in (getattr(self, "title_bar", None), getattr(self, "sidebar", None)) if w is not None]
        on_grip = any(QRect(w.mapTo(self, QPoint(0, 0)), w.size()).contains(pos) for w in grips)
        if event.button() == Qt.MouseButton.LeftButton and on_grip:
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():  # Windows moves the window itself: smooth, no lag
                event.accept()
                return
            self.drag_start_position = event.globalPosition().toPoint()  # fallback: move it ourselves
            self.initial_window_pos = self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and getattr(self, 'drag_start_position', None) is not None:
            delta = event.globalPosition().toPoint() - self.drag_start_position
            self.move(self.initial_window_pos + delta)  # moveEvent below updates the stars
            event.accept()

    def mouseReleaseEvent(self, event):
        self.drag_start_position = None
        super().mouseReleaseEvent(event)

    def moveEvent(self, event):
        super().moveEvent(event)
        # Moving never repaints: with a wallpaper and blur a full repaint takes ~25 ms, and doing one per move step made
        # dragging stutter (~35 fps). The background stays fixed to the window, so nothing needs redrawing.
        if getattr(self, "_geometry_timer", None):
            self._geometry_timer.start()  # remember the window position (saved once it stops moving)

    # ---------- Home / tray controller ----------
    def new_switch(self):
        return QCheckBox()  # the app's SwitchCheckBox (QCheckBox is replaced with it in this module)

    def set_dnd(self, on):
        CONFIG_DATA["dnd"] = bool(on)
        save_settings()
        for widget in (getattr(self, "dnd_cb", None),):
            if widget is not None and widget.isChecked() != bool(on):
                widget.blockSignals(True); widget.setChecked(bool(on)); widget.blockSignals(False)
        if getattr(self, "tray_dnd", None):
            self.tray_dnd.setChecked(bool(on))
        if getattr(self, "home_page", None):
            self.home_page.refresh()

    def show_history(self):
        self.tab_widget.setCurrentWidget(self.history_page)

    # ---------- connection notices: one "disconnected" after 10 s of trying, one "back" when it returns ----------
    DISCONNECT_NOTICE_SECONDS = 10

    def discord_disconnected(self):
        if not sniper_active or getattr(self, "_disconnected_at", None):
            return
        self._disconnected_at = time.time()
        QTimer.singleShot(self.DISCONNECT_NOTICE_SECONDS * 1000, self._disconnect_notice)

    def _disconnect_notice(self):
        if getattr(self, "_disconnected_at", None) and sniper_active and not getattr(self, "_disconnect_notified", False):
            self._disconnect_notified = True
            self.notifier.notify("warning", "Discord disconnected", "Reconnecting\u2026 sniping resumes by itself",
                                 key="discord-connection", sticky=True)
            if getattr(self, "home_page", None):
                self.home_page.refresh()

    def discord_reconnected(self):
        was_notified = getattr(self, "_disconnect_notified", False)
        self._disconnected_at, self._disconnect_notified = None, False
        if was_notified:
            self.notifier.finish("discord-connection", "success", "Discord is back", "Sniping again")
        if getattr(self, "home_page", None):
            self.home_page.refresh()

    # ---------- Diagnostics ----------
    def fix_roblox_links_now(self):
        self._setup_cache = None
        was_broken = roblox_links_broken()
        if fix_roblox_links():
            CONFIG_DATA["roblox_links_checked"] = True
            save_settings()
            if was_broken:
                self.notifier.notify("success", "Roblox links fixed", "They open Roblox again", key="roblox-links")
            else:
                self.notifier.notify("success", "Roblox links work", "They already open Roblox, nothing to change",
                                     key="roblox-links")
        else:
            QMessageBox.warning(self, "Fix Roblox links", "Couldn't fix them. Reinstall Roblox from roblox.com/download, "
                                "then try again.")
        for page in (getattr(self, "home_page", None), getattr(self, "diagnostics", None)):
            refresh = getattr(page, "refresh", None) or getattr(page, "refresh_checklist", None)
            if refresh:
                refresh()

    SETUP_CACHE_SECONDS = 5.0  # Home refreshes every second; the checks read the registry and folders

    def setup_steps(self, fresh=False):
        """The steps a user sets up once (token, servers, biomes, Roblox version, Roblox links), for Home's "Finish
        setting up" card (not "Install Roblox": everyone who gets this app has Roblox; Diagnostics still checks it). Live health (bot online, permissions) isn't here: the status row and banners show that."""
        cached = getattr(self, "_setup_cache", None)
        if fresh or not cached or time.time() - cached[0] > self.SETUP_CACHE_SECONDS:
            self._setup_cache = cached = (time.time(), [c for c in self.setup_checklist() if c.get("setup")])
        return cached[1]

    def restart_app(self):
        """Close and open the app again (an update ready to install is applied as it opens)."""
        if not getattr(sys, "frozen", False):
            return
        server = getattr(self, "local_server", None)
        if server is not None:
            server.close()  # or the new copy would just hand over to this one and exit
        subprocess.Popen([sys.executable, "--after-restart", str(os.getpid())], env=fresh_app_env())
        logging.info("Restarting the app")
        self.quit_app()

    def setup_checklist(self):
        token = bool(CONFIG_DATA.get("token"))
        servers = [s for s in self.servers_list() if s.get("enabled", True) and s.get("channels")]
        biomes = [c for c in self.kw_categories() if c["name"] != "Global" and c["enabled"] and c["count"]]
        exe = self.find_roblox_executable()
        perms = SNIPE_BOT.permissions
        missing = [label for label, ok in (perms or []) if not ok]
        go = self.tab_widget.setCurrentWidget
        return [
            {"name": "Discord token", "step": "Add your Discord token", "setup": True,
             "ok": token and not getattr(self, "token_invalid", False),
             "detail": "Not valid" if getattr(self, "token_invalid", False) else ("Added" if token else "Missing"),
             "fix_text": "Add token", "fix": lambda: self.open_settings("Discord")},
            {"name": "Servers", "step": "Pick the servers to watch", "setup": True, "ok": bool(servers), "detail": f"{len(servers)} with channels" if servers else "None with channels",
             "fix_text": "Open Servers", "fix": lambda: go(self.servers_page)},
            {"name": "Keywords", "step": "Turn on the biomes you want", "setup": True, "ok": bool(biomes), "detail": f"{plural(len(biomes), 'biome')} on" if biomes else "No biome is on",
             "fix_text": "Open Keywords", "fix": lambda: go(self.keywords_page)},
            {"name": "Roblox", "step": "Install Roblox", "ok": bool(exe and os.path.exists(exe)), "detail": "Roblox Player found" if exe else "Not found",
             "fix_text": "Get Roblox", "fix": lambda: self.open_url("https://www.roblox.com/download")},
            {"name": "Roblox version", "step": "Choose your Roblox version", "setup": True,
             "ok": roblox_version_picked(),
             "detail": (CONFIG_DATA.get("override_protocol_version") or saved_roblox_version_name()) if roblox_version_picked()
                       else (f"Now picked for you: {saved_roblox_version_name()}" if CONFIG_DATA.get("override_protocol_enabled")
                             and CONFIG_DATA.get("override_protocol_path") else "Pick the Roblox (or launcher) snipes open with"),
             "fix_text": "Choose", "fix": self.select_override_version},
            {"name": "Roblox links", "step": "Fix Roblox links", "setup": True,
             "ok": not roblox_links_broken() and CONFIG_DATA.get("roblox_links_checked", True),
             "detail": ("Point to a removed program" if roblox_links_broken() else
                        "Open Roblox" if CONFIG_DATA.get("roblox_links_checked", True) else "Press Fix once after updating"),
             "fix_text": "Fix", "fix": self.fix_roblox_links_now},
            {"name": "Snipe bot", "ok": SNIPE_BOT.is_ready(), "detail": "Online" if SNIPE_BOT.is_ready() else "Offline",
             "fix_text": "Reconnect", "fix": self.connect_snipe_bot},
            {"name": "Bot permissions", "ok": perms is not None and not missing, "level": "warning" if perms is None else "error",
             "detail": "Not checked yet" if perms is None else ("All present" if not missing else f"Missing: {missing[0]}"),
             "fix_text": "Check", "fix": lambda: (self.open_settings("Discord"), self.run_bot_permission_check())},
        ]

    def performance_summary(self):
        proc = psutil.Process()
        cpu = proc.cpu_percent(None) / max(1, psutil.cpu_count() or 1)
        ram = proc.memory_info().rss / (1024 * 1024)
        parts = [f"App CPU {cpu:.1f}%", f"memory {ram:.0f} MB"]
        client = self._discord() if hasattr(self, "_discord") else None
        latency = getattr(client, "latency", None) if client else None
        parts.append(f"Discord latency {latency * 1000:.0f} ms" if isinstance(latency, float) and latency == latency
                     else "Discord not connected")
        snipes = sorted(SNIPE_HISTORY.values(), key=lambda i: i["detected_at"], reverse=True)
        if snipes:
            age = (datetime.now().astimezone() - snipes[0]["detected_at"].astimezone()).total_seconds()
            parts.append(f"last snipe {int(age // 60)} min ago")
            joins = [i["join_seconds"] for i in snipes[:20] if i.get("join_seconds")]
            if joins:
                parts.append(f"last join {joins[0]:.1f} s, average of recent joins {sum(joins) / len(joins):.1f} s")
        return " \u00b7 ".join(parts)

    def log_environment(self, screens="?"):
        """One block at the top of every log: everything a bug report needs, without asking (nothing private)."""
        try:
            vm = psutil.virtual_memory()
            roblox = open_roblox_players()
            folders = sorted({os.path.basename(os.path.dirname(os.path.dirname(roblox_executable_of(p) or "")))
                              for p in roblox} - {""})
            chosen = ("automatic (open Roblox)" if not CONFIG_DATA.get("override_protocol_enabled") else
                      f"{CONFIG_DATA.get('override_protocol_type') or 'player'}: "
                      f"{os.path.basename(str(CONFIG_DATA.get('override_protocol_path') or '?'))}")
            biomes = [c["name"] for c in self.kw_categories() if c["name"] != "Global" and c["enabled"]]
            servers = [x for x in self.servers_list() if x.get("enabled", True)]
            offset = measure_clock_offset()
            settings = {k: v for k, v in CONFIG_DATA.items() if k not in PRIVATE_SETTINGS
                        and not isinstance(v, (dict, list)) and not k.startswith(("ui_", "pause_duration"))}
            lines = [
                f"App: {CURRENT_VERSION} · {os.path.basename(sys.executable) if getattr(sys, 'frozen', False) else 'source'}"
                f" · admin={RUNNING_AS_ADMIN}" + (f" · updated from {os.path.basename(UPDATED_FROM[0])}" if UPDATED_FROM else ""),
                f"Windows: {platform.platform()} · {psutil.cpu_count(logical=True)} CPU threads · RAM "
                f"{vm.total / 2**30:.1f} GB ({vm.available / 2**30:.1f} GB free) · screens {screens}",
                f"Clock: this PC is {offset:+.1f} s from Discord" if offset is not None else "Clock: unknown",
                f"Roblox: {len(roblox)} open (from {', '.join(folders) or '-'}) · version used: {chosen} · "
                f"Roblox links {'broken' if roblox_links_broken() else 'ok'}",
                f"Roblox tools open: {', '.join(running_roblox_tools()) or 'none'}",
                *(f"Bootstrapper: {l}" for l in bootstrapper_lines()),
                f"Multi-instance tool holding Roblox's one-copy rule: {'yes' if multi_instance_tool_running() else 'no'}",
                "Open Roblox from: " + (", ".join(sorted({roblox_source(roblox_executable_of(p)) or "?" for p in roblox}))
                                        or "-"),
                f"Sniping: {len(biomes)} biomes on ({', '.join(biomes)}) · {len(servers)} servers, "
                f"{sum(len(x.get('channels') or []) for x in servers)} channels · Discord token "
                f"{'set' if CONFIG_DATA.get('token') else 'missing'}",
                "Settings: " + json.dumps(settings, sort_keys=True, default=str),
            ]
            logging.info("Environment (for bug reports)\n    " + "\n    ".join(redact(l) for l in lines))
        except Exception as e:
            logging.warning(f"Couldn't write the environment summary ({type(e).__name__}: {e})")

    def diagnostics_report(self):
        lines = [f"TERVA {CURRENT_VERSION}" + (f" beta {BETA_VERSION}" if IS_BETA_VERSION else ""),
                 f"Windows {platform.version()} \u00b7 Python {platform.python_version()} \u00b7 frozen={getattr(sys, 'frozen', False)}",
                 f"State: {self.home_status()['state']} \u00b7 " + " \u00b7 ".join(t for t, _ in self.home_status()["health"].values()
                                                                               if t not in (self._account_name(),)),
                 "Checklist: " + ", ".join(f"{c['name']}={'ok' if c['ok'] else c['detail']}" for c in self.setup_checklist()),
                 "Performance: " + self.performance_summary(),
                 *(f"Bootstrapper: {l}" for l in bootstrapper_lines()),
                 f"Multi-instance tool: {'yes' if multi_instance_tool_running() else 'no'} \u00b7 hand-off "
                 f"{'missed this session (snipes start Roblox directly)' if getattr(self, '_handoff_missed', False) else 'ok'}",
                 "Settings: " + json.dumps({k: v for k, v in CONFIG_DATA.items() if k not in PRIVATE_SETTINGS
                                            and not isinstance(v, (dict, list))}, sort_keys=True)]
        errors = []
        try:
            log_file = max(LOGS_DIR.glob("*.log"), key=lambda p: p.stat().st_mtime)
            errors = [l for l in log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                      if " - ERROR - " in l or " - WARNING - " in l][-15:]
        except (OSError, ValueError):
            pass
        lines.append("Recent warnings/errors:" + ("\n" + "\n".join(errors) if errors else " none"))
        return redact("\n".join(lines))

    BUG_REPORT_LOGS = 3  # this session's log and the two before it

    def write_bug_report(self, path):
        """One zip to attach to a bug report: the diagnostics report and the recent logs. Tokens, webhooks and
        private-server link codes are removed; your Windows username is already masked in every log."""
        import zipfile
        logs = sorted(LOGS_DIR.glob("*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:self.BUG_REPORT_LOGS]
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("diagnostics.txt", self.diagnostics_report())
            for log in logs:
                z.writestr(f"logs/{log.name}", hide_link_codes(redact(log.read_text(encoding="utf-8", errors="ignore"))))
            # Recent snipes without who posted them or what they said: timings, joins and in-game checks only
            snipes = [{k: v for k, v in i.items() if k not in self.BUG_REPORT_PRIVATE_SNIPE_KEYS}
                      for i in list(SNIPE_HISTORY.values())[-30:]]
            z.writestr("recent_snipes.json", json.dumps(snipes, indent=1, default=str))
            if KEYWORDS_FILE.is_file():
                z.writestr("keywords.json", KEYWORDS_FILE.read_text(encoding="utf-8", errors="ignore"))
            # Roblox's own logs, only the lines about joining, leaving, links and crashes (no account details)
            try:
                rlogs = sorted(ROBLOX_LOGS_DIR.glob("*_Player_*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:3]
            except OSError:
                rlogs = []
            for rlog in rlogs:
                lines = [l for l in rlog.read_text(encoding="utf-8", errors="ignore").splitlines()
                         if self.BUG_REPORT_ROBLOX_LINES.search(l)]
                z.writestr(f"roblox/{rlog.name}", hide_link_codes(redact("\n".join(lines[-3000:]))))
        return len(logs)

    BUG_REPORT_PRIVATE_SNIPE_KEYS = {"content", "author_id", "author_username", "jump_url", "message_id",
                                     "bot_message_id", "link", "uri", "join_url"}
    BUG_REPORT_ROBLOX_LINES = re.compile(
        r"receiving deeplink|stop: begin|leaveUGCGameInternal|launchUGCGameInternal|returnToLuaApp|Joining game|"
        r"doTeleport|Teleported|finishTeleport|NetworkClient|MegaReplicator|Client:Disconnect|GameJoinLoadTime|"
        r"hoverText|In Main Menu|RBXCRASH|crash|ResizeBuffers|Error|disconnect", re.I)

    def export_bug_report(self):
        default = Path(os.path.expanduser("~/Desktop")) / f"TERVA bug report {datetime.now():%Y-%m-%d %H-%M}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Export bug report", str(default), "Zip files (*.zip)")
        if not path:
            return
        try:
            count = self.write_bug_report(path)
        except OSError as e:
            self.show_toast("Couldn't save the bug report", str(e), kind="error")
            return
        logging.info(f"Bug report exported ({count} logs)")
        self.show_toast("Bug report saved", f"{os.path.basename(path)} \u00b7 attach it to your report")

    def copy_diagnostics_report(self):
        QApplication.clipboard().setText(self.diagnostics_report())
        self.show_toast("Diagnostics report copied", "Paste it where you were asked for it")

    def backup_export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Back up", f"terva-backup-{datetime.now():%Y-%m-%d}.zip",
                                              "Backup (*.zip)")
        if path:
            save_settings()
            write_backup(path)
            self.show_toast("Backup saved", os.path.basename(path))

    def backup_restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore", "", "Backup (*.zip)")
        if not path:
            return
        try:
            data, summary = read_backup(path)
        except ValueError as e:
            QMessageBox.warning(self, "Restore", str(e))
            return
        if QMessageBox.question(self, "Restore", f"Replace your current settings, keywords, servers and history with this "
                                f"backup?\n\n{summary}\n\nYour Discord token and Roblox logins stay as they are. A copy of "
                                "the current files is kept (\u2026.before-restore).") != QMessageBox.StandardButton.Yes:
            return
        self.apply_backup(data)
        if QMessageBox.question(self, "Restore", "Restored. Quit now and start the app again to load everything?") \
                == QMessageBox.StandardButton.Yes:
            self.quit_app()

    def apply_backup(self, data):
        for name in ("settings.json",) + BACKUP_FILES:
            target = SETTINGS_DIR / name
            if target.exists():
                shutil.copy2(target, target.with_name(name + ".before-restore"))
        settings = dict(data.get("settings.json", {}))
        for private in ("token", "sniper_account_id"):  # never in a backup: keep this PC's own
            settings.pop(private, None)
            if CONFIG_DATA.get(private):
                settings[private] = CONFIG_DATA[private]
        SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        for name in BACKUP_FILES:
            if name in data:
                (SETTINGS_DIR / name).write_text(json.dumps(data[name], indent=2), encoding="utf-8")
        logging.info("Backup restored")

    def _on_autostart_toggled(self, *_):
        CONFIG_DATA["start_minimized"] = self.start_min_cb.isChecked()
        save_settings()
        if getattr(sys, "frozen", False):
            try:
                if not set_autostart(self.autostart_cb.isChecked(), self.start_min_cb.isChecked()):
                    self.show_toast("Couldn't change Start with Windows", "Task Scheduler refused it", kind="error")
            except OSError as e:
                self.show_toast("Couldn't change Start with Windows", type(e).__name__, kind="error")

    # ---------- keyboard shortcuts and window position ----------
    def _setup_shortcuts(self):
        from PyQt6.QtGui import QShortcut, QKeySequence
        self._shortcuts = []
        for i in range(len(PAGES)):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda i=i: self.tab_widget.setCurrentIndex(i))
            self._shortcuts.append(sc)
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(keys), self)
            sc.activated.connect(self.toggle_sniping)
            self._shortcuts.append(sc)
        sc = QShortcut(QKeySequence("Ctrl+F"), self)
        sc.activated.connect(self._search_shortcut)
        self._shortcuts.append(sc)

    def _search_shortcut(self):
        page = self.tab_widget.currentWidget()
        if page is self.history_page:
            self.history_page.focus_search()
        elif page is self.settings_page and self.settings_page.current() == "Logs":
            self.logs_search.setFocus()
            self.logs_search.selectAll()
        elif page is self.settings_page:  # elsewhere in Settings: search the settings
            self.settings_page.search.setFocus()
            self.settings_page.search.selectAll()
        else:  # anywhere else: History's search
            self.tab_widget.setCurrentWidget(self.history_page)
            self.history_page.focus_search()

    def _warm_log_state(self):
        try:
            log = open_roblox_log() if platform.system() == "Windows" else None
            if log is not None:
                roblox_log_state(log)  # reads only what Roblox added since last time
        except Exception:
            pass

    def _restore_geometry(self):
        saved = CONFIG_DATA.get("window_geometry") or ""
        if saved:
            self.restoreGeometry(QByteArray.fromBase64(saved.encode("ascii")))
        center = self.frameGeometry().center()
        if not any(screen.availableGeometry().contains(center) for screen in QApplication.screens()):
            area = QApplication.primaryScreen().availableGeometry()  # its monitor is gone: centre on the main one
            self.move(area.center() - self.rect().center())
        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(800)
        self._geometry_timer.timeout.connect(self._save_geometry)

    def _save_geometry(self):
        if self.isVisible() and not self.isMinimized():
            CONFIG_DATA["window_geometry"] = bytes(self.saveGeometry().toBase64()).decode("ascii")
            save_settings()

    # ---------- test tools ----------
    def open_keyword_tester(self):
        MessageTesterDialog(self, self).exec()

    def open_quick_join(self):
        QuickJoinDialog(self, self).exec()

    def explain_message(self, text):
        """Why a message would or wouldn't be sniped, using the same decision code as real sniping."""
        if not text.strip():
            return {"headline": "Paste a message first", "kind": "idle", "details": []}
        d = self.classify_message(text)
        details = []
        if d["result"] == "no_link":
            return {"headline": "Not sniped: no server link found", "kind": "error",
                    "details": ["A snipe needs a Roblox private-server or share link (plus RoPro, JoinRBX, RoSeal or "
                                "FishStrap links when those are switched on in Settings \u2192 Sniping)."]}
        if d["result"] == "no_keyword":
            everything = dict(CONFIG_DATA)  # would it match if every biome were on?
            for key in list(everything):
                if key.endswith("sniping") or key.startswith("customcat_"):
                    everything[key] = True
            probe = KeywordMatcher(KEYWORDS_FILE)
            probe.update_categories(everything)
            for text_variant in URLExtractor.keyword_texts(text):
                ok, category, keyword = probe.check_keywords(text_variant)
                if ok:
                    return {"headline": f"Not sniped: matches {category} (\u201c{keyword}\u201d), but {category} is switched off",
                            "kind": "warning", "details": ["Switch it on in Keywords."]}
            return {"headline": "Not sniped: no keyword matched", "kind": "error",
                    "details": ["No enabled biome has a keyword at the start of a word in this message. "
                                "Add one in Keywords (misspellings and disguised letters are handled automatically)."]}
        if d["result"] == "blacklisted":
            for text_variant in URLExtractor.keyword_texts(d["content"]):
                for where in ("Global", d["category"]):
                    word = next((w for w in self.keyword_matcher.blacklist_map.get(where, ())
                                 if keyword_at_word_start(w, text_variant)), None)
                    if word:
                        scope = "global blacklist" if where == "Global" else f"{where} blacklist"
                        return {"headline": f"Blocked: \u201c{word}\u201d is on the {scope}", "kind": "warning",
                                "details": [f"It matched {d['category']} (\u201c{d['keyword']}\u201d), but the blacklist wins."]}
            return {"headline": "Blocked by a blacklist word", "kind": "warning", "details": []}
        link = d["urls"][0]
        host = re.sub(r"^https?://(www\.)?", "", link).split("/")[0]
        details.append(f"Link: {host}")
        if CONFIG_DATA.get("auto_join_roblox", True):
            players = open_roblox_players() if platform.system() == "Windows" else []
            details.append("It would join with the open Roblox (fast join)." if len(players) == 1 else
                           "It would start Roblox and join." if not players else
                           "Several Robloxes are open: it would use the account chosen in Accounts.")
        else:
            details.append("Auto join is off: it would notify and post it, without joining.")
        details.append("Replies and blacklisted posters are checked when a real message arrives.")
        return {"headline": f"Would snipe {d['category']} (keyword \u201c{d['keyword']}\u201d)", "kind": "success",
                "details": details}

    def check_test_link(self, link):
        if not URLExtractor.extract_urls(URLExtractor.clean_content(link)):
            return "Paste a Roblox private-server or share link."
        return ""

    def test_join(self, link, title="Test join"):
        urls = URLExtractor.extract_urls(URLExtractor.clean_content(link))

        def run():
            uri, _, _ = asyncio.run(self.uri_for_urls(urls))
            if not uri:
                self.notifier.notify("error", title, "That link type isn't supported (or its switch is off).")
                return
            started = time.time()
            self._join_trace = {"detected": started}
            self.notifier.notify("snipe", title, "Joining\u2026", key="test-join", sticky=True)
            self.launch_game(uri)
            self._watch_join(started, "test-join", title, None)
        threading.Thread(target=run, daemon=True, name="TestJoin").start()

    # ---------- bot permission check ----------
    @staticmethod
    def describe_permissions(result):
        if result is None:
            return "The bot isn't online yet, so it can't be checked."
        return "\n".join(("\u2713 " if ok else "\u2717 Missing: ") + label for label, ok in result)

    def run_bot_permission_check(self):
        self.perm_check_btn.setEnabled(False)
        self.perm_results.setText("Checking\u2026")

        def work():
            try:
                result = SNIPE_BOT.check_permissions()
            except Exception as e:
                result = None
                logging.warning(f"Permission check failed ({type(e).__name__})")

            def show():
                self.perm_check_btn.setEnabled(True)
                self.perm_results.setText(self.describe_permissions(result))
                if getattr(self, "home_page", None):
                    self.home_page.refresh()
            self.run_on_ui(show)
        threading.Thread(target=work, daemon=True, name="BotPermissions").start()

    # ---------- Accounts page controller (switch/remove reuse the existing, tested account code) ----------
    def accounts_list(self):
        accounts = []
        notes = CONFIG_DATA.get("account_notes") or {}
        if ACCOUNTS_DIR.exists():
            for account_dir in ACCOUNTS_DIR.iterdir():
                data_file = account_dir / "data.json"
                if not (account_dir.is_dir() and (account_dir / "RobloxCookies.dat").exists() and data_file.exists()):
                    continue
                try:
                    data = json.loads(data_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                headshot = account_dir / "headshot.png"
                accounts.append({"user_id": account_dir.name, "username": data.get("username", "Unknown"),
                                 "display_name": data.get("display_name", ""), "note": notes.get(account_dir.name, ""),
                                 "headshot_path": str(headshot) if headshot.exists() else ""})
        order = {uid: i for i, uid in enumerate(CONFIG_DATA.get("account_order") or [])}
        return sorted(accounts, key=lambda a: (order.get(a["user_id"], len(order)), a["username"].lower()))

    def current_account_id(self):
        return self.get_current_roblox_account_from_storage()

    def current_account_name(self):
        return self._account_name()

    def _account_row(self, user_id):
        self.load_saved_accounts_table()
        for row in range(self.accounts_table.rowCount()):
            item = self.accounts_table.item(row, 1)
            if item and item.text() == user_id:
                return row
        return -1

    def account_switch(self, user_id):
        self.switch_account_by_row(self._account_row(user_id))
        if hasattr(self, "accounts_page"):
            self.accounts_page.refresh()

    def account_remove(self, user_id):
        self.remove_account_by_row(self._account_row(user_id))

    def account_save_current(self):
        self.add_current_account()

    def account_switch_pending(self):
        return bool(restart_roblox_on_next_snipe)

    def account_cancel_switch(self):
        self.cancel_pending_restart("")

    def account_set_order(self, user_ids):
        CONFIG_DATA["account_order"] = list(user_ids)
        save_settings()

    def account_set_note(self, user_id, text):
        notes = dict(CONFIG_DATA.get("account_notes") or {})
        if text:
            notes[user_id] = text[:40]
        else:
            notes.pop(user_id, None)
        CONFIG_DATA["account_notes"] = notes
        save_settings()

    def roblox_windows(self):
        """Open Roblox windows with their account (from that window's own log, never guessed) and state."""
        if platform.system() != "Windows":
            return []
        names = {a["user_id"]: a["username"] for a in self.accounts_list()}
        windows = []
        for proc in open_roblox_players():
            log = roblox_log_of(proc)
            user_id = roblox_log_user_id(log) if log else None
            account = names.get(user_id) or (f"User {user_id}" if user_id else "Unknown")
            state = "Unknown"
            if log:
                st = roblox_log_state(log)
                state = ("Loading" if st["sols_loading"] else "In game" if st["in_game"]
                         else "Home screen" if st["ready"] else "Starting")
            windows.append({"pid": proc.pid, "account": account, "state": state, "user_id": user_id,
                            "source": roblox_source(roblox_executable_of(proc))})
        return windows

    def snipe_account(self):
        """The account picked on Accounts to take the snipes when several Roblox are open, or None."""
        return str(CONFIG_DATA.get("snipe_account_id") or "") or None

    def set_snipe_account(self, user_id):
        CONFIG_DATA["snipe_account_id"] = str(user_id) if user_id else ""
        save_settings()
        if getattr(self, "home_page", None):
            self.run_on_ui(self.home_page.refresh)  # the status row's Account light follows the pick at once

    # ---------- Servers page controller ----------
    def servers_list(self):
        try:
            return json.loads(SERVERS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _write_servers(self, servers):
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        self.load_servers()  # the running sniper notices the file change by itself

    def server_set_enabled(self, server_id, on):
        self.toggle_server_enabled(server_id, Qt.CheckState.Checked.value if on else 0)

    def server_add(self, name, server_id):
        self.add_server(name, server_id)

    def server_remove(self, server_id):
        self.remove_server(server_id)

    def server_save(self, server):
        servers = self.servers_list()
        servers = [server if s["id"] == server["id"] else s for s in servers]
        self._write_servers(servers)

    def _discord(self):
        client = getattr(self, "discord_client", None)
        return client if sniper_active and client is not None and getattr(client, "is_ready", lambda: False)() else None

    def channel_name(self, channel_id):
        client = self._discord()
        channel = client.get_channel(int(channel_id)) if client else None
        return getattr(channel, "name", None)

    def server_add_channel_from_link(self, server_id, channel_id):
        servers = self.servers_list()
        name = self.channel_name(channel_id) or "channel"
        server = next((s for s in servers if s["id"] == server_id), None)
        if server is None:
            client = self._discord()
            guild = client.get_guild(int(server_id)) if client else None
            server = {"name": getattr(guild, "name", None) or f"Server {server_id[-4:]}", "id": server_id,
                      "channels": [], "enabled": True}
            servers.append(server)
            note = f"Added the server \u201c{server['name']}\u201d with #{name}."
        else:
            note = f"Added #{name} to \u201c{server.get('name')}\u201d."
        if any(ch["id"] == channel_id for ch in server.get("channels", [])):
            return f"#{name} is already watched in \u201c{server.get('name')}\u201d."
        server.setdefault("channels", []).append({"name": name, "id": channel_id})
        self._write_servers(servers)
        return note

    def channel_activity_age(self, channel_id):
        t = self.channel_activity.get(str(channel_id))
        return None if t is None else max(0.0, time.time() - t)

    def channel_status(self, server_id, channel_id):
        return self.servers_page.access.get((server_id, channel_id)) if hasattr(self, "servers_page") else None

    def check_channel_access(self):
        """{(server_id, channel_id): (label, level)} for every listed channel, using your Discord login's view.
        None when the sniper isn't connected (nothing to check with)."""
        client = self._discord()
        if client is None:
            return None
        result = {}
        for server in self.servers_list():
            guild = client.get_guild(int(server["id"])) if str(server["id"]).isdigit() else None
            for ch in server.get("channels", []):
                key = (server["id"], ch["id"])
                if guild is None:
                    result[key] = ("You're not in this server", "error")
                    continue
                channel = client.get_channel(int(ch["id"])) if str(ch["id"]).isdigit() else None
                if channel is None:
                    result[key] = ("Channel not found or hidden", "error")
                    continue
                me = getattr(guild, "me", None)
                try:
                    perms = channel.permissions_for(me) if me is not None else None
                except Exception:
                    perms = None
                if perms is not None and not perms.view_channel:
                    result[key] = ("No permission to read", "error")
                else:
                    result[key] = ("Readable", "success")
        return result

    # ---------- History page controller ----------
    def history_version(self):
        return SNIPE_HISTORY_VERSION[0]

    def history_items(self):
        rows = []
        for info in sorted(SNIPE_HISTORY.values(), key=lambda i: i["detected_at"], reverse=True):
            voted = info.get("voted") or set()
            rows.append({"message_id": info["message_id"], "detected_at": info["detected_at"],
                         "biome": info.get("category"), "keyword": info.get("keyword"),
                         "poster": f"@{info['author_username']}" if info.get("author_username") else "",
                         "joined": info["joined"] if "joined" in info else None, "join_seconds": info.get("join_seconds"),
                         "vote": "Blacklisted" if "blacklist" in voted else "Real" if "real" in voted
                         else "Bait" if "bait" in voted else "",
                         "duplicate": bool(info.get("duplicate")), "jump_url": info.get("jump_url"),
                         "join_url": info.get("join_url"), "join_uri": info.get("join_uri"),
                         "timeline": info.get("timeline") or {}, "fallback": bool(info.get("fallback")),
                         "server_id": info.get("server_id"), "deleted": bool(info.get("deleted")),
                         "biome_check": info.get("biome_check")})
        return rows

    def clear_history(self):
        self._clear_snipe_history()

    def open_url(self, url):
        webbrowser.open(url)

    def copy_text(self, text):
        QApplication.clipboard().setText(text)
        self.show_toast("Copied", text[:60])

    def rejoin(self, message_id):
        info = SNIPE_HISTORY.get(message_id)
        if not info or not info.get("join_uri"):
            return
        key, biome = f"rejoin:{message_id}", info.get("category") or "Rejoin"
        self.notifier.notify("snipe", biome, "Rejoining\u2026", key=key, sticky=True, biome=info.get("category"))

        def run():
            started = time.time()
            self._join_trace = {"detected": started}
            self.launch_game(info["join_uri"])
            self._watch_join(started, key, biome, None)  # "Join request in X s" or "the server link may no longer work"
        threading.Thread(target=run, daemon=True, name="Rejoin").start()

    def export_history_csv(self, all_items, shown):
        rows = all_items
        if len(shown) != len(all_items):
            box = QMessageBox(self)
            box.setWindowTitle("Export history")
            box.setText(f"Export the {plural(len(shown), 'snipe')} that match your filters, or all {len(all_items)}?")
            filtered = box.addButton(f"Filtered ({len(shown)})", QMessageBox.ButtonRole.AcceptRole)
            box.addButton(f"All ({len(all_items)})", QMessageBox.ButtonRole.AcceptRole)
            cancel = box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() == cancel:
                return
            rows = shown if box.clickedButton() == filtered else all_items
        path, _ = QFileDialog.getSaveFileName(self, "Export history", "snipe_history.csv", "CSV files (*.csv)")
        if path:
            write_history_csv(path, rows)
            self.show_toast("History exported", os.path.basename(path))

    def open_settings(self, section):
        self.tab_widget.setCurrentWidget(self.settings_page)
        self.settings_page.show_section(section)

    def open_roblox(self):
        """Opens the Roblox version you chose in Settings (Microsoft Store, Bloxstrap / Fishstrap / Froststrap with
        their settings and mods, or a Roblox Player); with none chosen, the one Roblox links open."""
        selected = getattr(self, "selected_override_version", None) if CONFIG_DATA.get("override_protocol_enabled") else None
        path = (selected or {}).get("path") or ""
        try:
            if selected and selected.get("type") == "store":
                def store():
                    if not launch_uri_in_store_app(path, "roblox://"):
                        self.run_on_ui(lambda: self.show_toast("Couldn't open Roblox", "Check the Microsoft Store Roblox",
                                                               kind="error"))
                threading.Thread(target=store, daemon=True).start()  # takes a few seconds: not on the UI thread
                return
            if selected and os.path.exists(path):
                bootstrapper = (selected.get("type") == "bootstrapper"
                                or any(b in path.lower() for b in ("bloxstrap", "fishstrap", "froststrap")))
                # a bootstrapper starts Roblox itself ("-player"), so its settings and mods apply
                start_as_user([path, player_flag(path)] if bootstrapper else [path])
                return
        except Exception as e:
            self.show_toast("Couldn't open Roblox", type(e).__name__, kind="error")
            return
        executable = self.find_roblox_executable()
        try:
            if executable and os.path.exists(executable):
                start_as_user([executable])
            else:
                os.startfile("roblox://")
        except Exception as e:
            self.show_toast("Couldn't open Roblox", type(e).__name__, kind="error")

    def pause_minutes(self, minutes):
        if sniper_active and not sniper_paused:
            self.temporarily_pause_sniper(int(minutes * 60))

    def _sniping_counts(self):
        # the same count as Keywords and the setup checklist (old *_sniping settings only knew the built-in biomes)
        biomes = sum(1 for c in self.kw_categories() if c["name"] != "Global" and c["enabled"] and c["count"])
        try:
            servers = sum(1 for s in json.loads(SERVERS_FILE.read_text(encoding="utf-8")) if s.get("enabled", True))
        except (OSError, ValueError):
            servers = 0
        return biomes, servers

    def _roblox_health(self):
        # Home asks every second; listing processes and reading the log costs ~15 ms, so the answer is kept for 2 s
        cached = getattr(self, "_health_cache", None)
        if cached and time.monotonic() - cached[0] < 2.0:
            return cached[1]
        result = self._roblox_health_now()
        self._health_cache = (time.monotonic(), result)
        return result

    def _roblox_health_now(self):
        players = open_roblox_players() if platform.system() == "Windows" else []
        if not players:
            return "Roblox closed", "idle"
        if len(players) > 1:
            return f"{len(players)} Robloxes open", "info"
        log = roblox_log_of(players[0]) or latest_roblox_log()
        state = roblox_log_state(log) if log else None
        if state is None:
            return "Roblox open", "info"
        if state["sols_loading"]:
            return "Roblox loading", "warning"
        if state["in_game"]:
            return "Roblox in game", "success"
        return ("Roblox on home screen", "success") if state["ready"] else ("Roblox starting", "warning")

    def _account_health(self):
        """(name, dot) for the status row's Account light: green once an account is picked on Accounts ("Snipe
        with"), which is also the window multi-instance snipes go to; grey before that."""
        picked = self.snipe_account()
        return self._account_name(), "success" if picked else "idle"

    def _account_name(self):
        try:
            data = json.loads(ROBLOX_APPSTORAGE_PATH.read_text(encoding="utf-8"))
            return data.get("Username") or "Unknown account"
        except (OSError, ValueError):
            return "No Roblox account"

    def home_status(self):
        biomes, servers = self._sniping_counts()
        token = bool(CONFIG_DATA.get("token"))
        client = getattr(self, "discord_client", None)
        if sniper_paused and pause_end_time:
            left = max(0, int((pause_end_time - datetime.now()).total_seconds()))
            state, detail, button = "Paused", f"Resumes in {left // 60}:{left % 60:02d}", "Resume"
        elif sniper_paused:
            state, detail, button = "Paused", "Until you resume", "Resume"
        elif sniper_active:
            state, detail, button = "Sniping", f"{plural(biomes, 'biome')} \u00b7 {plural(servers, 'server')}", "Stop sniping"
        elif self.sniper_starting():
            state, detail, button = "Starting", "Connecting to Discord\u2026 (click the button to cancel)", STARTING_LABEL
        else:
            state, detail, button = ("Stopped", f"{plural(biomes, 'biome')} \u00b7 {plural(servers, 'server')} ready",
                                     "Start sniping")
        if not token:
            discord = ("Discord: no token", "error")
        elif getattr(self, "token_invalid", False):
            discord = ("Discord: token not valid", "error")
        elif sniper_active and getattr(self, "_disconnected_at", None):
            discord = ("Discord reconnecting\u2026", "warning")
        elif sniper_active and client is not None and getattr(client, "is_ready", lambda: False)():
            discord = ("Discord connected", "success")
        elif sniper_active:
            discord = ("Discord connecting\u2026", "warning")
        else:
            discord = ("Discord off", "idle")
        bot = ("Bot online", "success") if SNIPE_BOT.is_ready() else ("Bot offline", "warning")
        # runs every second: pick the 5 newest without sorting everything, and compare times without converting each one
        snipes = list(SNIPE_HISTORY.values())
        newest = heapq.nlargest(5, snipes, key=lambda i: i["detected_at"])
        recent = [{"time": i["detected_at"].astimezone().strftime("%H:%M"), "biome": i.get("category") or "?",
                   "poster": f"@{i['author_username']}" if i.get("author_username") else "",
                   "joined": i.get("joined") if "joined" in i else None, "join_seconds": i.get("join_seconds")}
                  for i in newest]
        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        todays = [i for i in snipes if i["detected_at"] >= midnight]
        times = [i["join_seconds"] for i in todays if i.get("join_seconds")]
        today_line = (f"Today: {plural(len(todays), 'snipe')} \u00b7 {sum(1 for i in todays if i.get('joined'))} joined"
                      + (f" \u00b7 average join {sum(times) / len(times):.1f} s" if times else "")) if todays else ""
        problems = []
        update = getattr(self, "_app_update_info", None)
        if update and CONFIG_DATA.get("auto_update", True) and getattr(sys, "frozen", False):
            problems.append({"text": f"Version {update['version']} is ready. Restart to update (a few seconds).",
                             "kind": "info",
                             "action": "Restart now", "on_action": self.restart_app,
                             "secondary": "What's new", "on_secondary": lambda: self.open_url(update["url"])})
        elif update:
            problems.append({"text": f"TERVA {update['version']} is available.", "kind": "info",
                             "action": "View release", "on_action": lambda: self.open_url(update["url"])})
        if getattr(self, "token_invalid", False):
            problems.append({"text": "Your Discord token isn't valid any more (it changes when you log out or change your "
                                     "password).", "kind": "error", "action": "Open Discord settings",
                             "on_action": lambda: self.open_settings("Discord"),
                             "secondary": "How to get a new one", "on_secondary": self.open_token_guide})
        if sniper_active and getattr(self, "_disconnect_notified", False):
            problems.append({"text": "Discord is disconnected. Reconnecting by itself\u2026", "kind": "warning"})
        if sniper_active and not SNIPE_BOT.is_ready():
            problems.append({"text": "The snipe bot is offline: snipes wait and are posted when it's back.", "kind": "warning",
                             "action": "Reconnect bot", "on_action": self.connect_snipe_bot})
        mismatch = self.version_mismatch()
        if mismatch:
            opened, chosen, match = mismatch
            text = (f"Roblox is open from {opened}, but snipes are set to {chosen}. Snipes join with the open "
                    f"{opened} Roblox, so the two are never mixed.")
            entry = {"text": text, "kind": "info",
                     "secondary": f"Keep {chosen}",
                     "on_secondary": lambda pair=(opened, chosen): setattr(self, "_mismatch_dismissed", pair)}
            if match:
                entry.update(action=f"Use {opened}", on_action=lambda v=match: self.use_roblox_version(v))
            problems.append(entry)
        missing = [label for label, ok in (SNIPE_BOT.permissions or []) if not ok]
        if missing:
            problems.append({"text": f"The snipe bot is missing a permission in the snipe channel: {missing[0]}"
                             + (f" (+{len(missing) - 1} more)" if len(missing) > 1 else ""), "kind": "warning",
                             "action": "Open Discord settings", "on_action": lambda: self.open_settings("Discord")})
        return {"state": state, "detail": detail, "button": button, "can_pause": sniper_active and not sniper_paused,
                "health": {"Discord": discord, "Bot": bot, "Roblox": self._roblox_health(), "Account": self._account_health()},
                "recent": recent, "today": today_line, "problems": problems, "setup": self.setup_steps(),
                "biome_check": getattr(self, "_biome_status", None),  # (text, dot) after a join, see _on_biome_result
                "stats": {"today": len(todays), "joined": sum(1 for i in todays if i.get("joined")),
                          "avg_join": (sum(times) / len(times)) if times else None, "best_join": min(times) if times else None}}

    def version_mismatch(self):
        """Roblox is open from one place (e.g. Froststrap) while Settings has another chosen (e.g. Roblox Player).
        Returns (open source, chosen source, the installed version matching the open one or None), else None."""
        if platform.system() != "Windows" or not CONFIG_DATA.get("override_protocol_enabled"):
            return None
        chosen = roblox_source(CONFIG_DATA.get("override_protocol_path"))
        opened = {roblox_source(roblox_executable_of(p)) for p in open_roblox_players()} - {None}
        if not chosen or len(opened) != 1 or chosen in opened:
            return None
        opened = opened.pop()
        if self._mismatch_dismissed == (opened, chosen):
            return None
        cached = getattr(self, "_versions_cache", (0, []))
        if time.time() - cached[0] > 30:  # listing installed versions reads folders: not every second
            cached = (time.time(), get_installed_roblox_versions())
            self._versions_cache = cached
        match = next((v for v in cached[1] if roblox_source(v["path"]) == opened), None)
        return opened, chosen, match

    _mismatch_dismissed = None

    def use_roblox_version(self, version):
        """Choose this Roblox version for snipes, as picking it in Settings does."""
        self.selected_override_version = version
        if hasattr(self, "override_version_label"):
            self.override_version_label.setText(version["name"])
        CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=version["path"], roblox_version_picked=True,
                           override_protocol_type=version["type"], override_protocol_version=version.get("version", ""))
        save_settings()
        keep_protocol_override()
        if hasattr(self, "protocol_status_label"):
            self.update_protocol_status()
        logging.info(f"Roblox version switched to {version['name']} from the Home notice")
        self.show_toast("Roblox version changed", f"Snipes now use {version['name']}", kind="success")

    def sniper_state(self):
        """The one sniper state every status shows (title bar, sidebar, tray, Home): Paused / Sniping / Starting /
        Stopped, from the sniper itself rather than a label's text."""
        if sniper_paused:
            if pause_end_time:
                left = max(0, int((pause_end_time - datetime.now()).total_seconds()))
                return f"Paused \u00b7 {left // 60}:{left % 60:02d}"
            return "Paused"
        if sniper_active:
            return "Sniping"
        return "Starting" if self.sniper_starting() else "Stopped"

    def sniper_starting(self):
        """Start was pressed and Discord isn't connected yet (the button says Initializing; pressing it cancels).
        Stays true until the window has shown "Running", so a cancel pressed as Discord connects still cancels."""
        return bool(getattr(self, "_starting", False))

    def _tray_state(self):
        if sniper_paused:
            return "Paused", (210, 153, 34)
        if sniper_active:
            return "Sniping", (63, 185, 80)
        return "Stopped", (140, 140, 150)

    def _refresh_tray(self):
        if not getattr(self, "tray_icon", None):
            return
        label, color = self._tray_state()
        if getattr(self, "_tray_label", None) != label:
            self._tray_label = label
            icon = self._tray_icons.get(label)
            if icon is None:  # the app icon with a small state dot, made once per state
                pix = QPixmap(APP_LOGO).scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                p = QPainter(pix)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(QPen(QColor(20, 20, 24), 4))
                p.setBrush(QColor(*color))
                p.drawEllipse(38, 38, 24, 24)
                p.end()
                icon = self._tray_icons[label] = QIcon(pix)
            self.tray_icon.setIcon(icon)
            self.tray_icon.setToolTip(f"TERVA \u00b7 {label}")
        self.tray_status.setText(label)
        self.tray_toggle.setText("Resume" if sniper_paused else "Stop sniping" if sniper_active
                                 else STARTING_LABEL if self.sniper_starting() else "Start sniping")
        self.tray_dnd.setChecked(bool(CONFIG_DATA.get("dnd")))

    # ---------- Keywords page controller (uses the existing tables, settings and save path) ----------
    BASE_BIOMES = ("Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin")

    def _biome_widgets(self, name):
        base = {"Glitched": ("glitch_cb", "glitch_duration"), "Dreamspace": ("dream_cb", "dream_duration"),
                "Cyberspace": ("cyber_cb", "cyber_duration"), "Singularity": ("singularity_cb", "singularity_duration"),
                "Jester": ("jester_cb", "jester_duration"), "Void Coin": ("void_cb", "void_duration"),
                "Rin": ("rin_cb", "rin_duration")}
        if name in base:
            cb, dur = base[name]
            return getattr(self, cb, None), getattr(self, dur, None)
        return (getattr(self, "custom_category_checkboxes", {}).get(name),
                getattr(self, "custom_category_durations", {}).get(name))

    def kw_data(self):
        return self.get_current_keyword_data()

    def kw_categories(self):
        data = self.get_current_keyword_data()
        cats = [{"name": "Global", "enabled": True, "count": len(data["blacklist"].get("Global", []))}]
        for name in in_biome_order(list(self.BASE_BIOMES) + list(data.get("custom_categories", []))):
            cb, _ = self._biome_widgets(name)
            enabled = cb.isChecked() if cb is not None else bool(CONFIG_DATA.get(f"customcat_{name.replace(' ', '_')}"))
            cats.append({"name": name, "enabled": enabled, "count": len(data["keywords"].get(name, []))})
        return cats

    def kw_set_enabled(self, name, on):
        cb, _ = self._biome_widgets(name)
        if cb is not None:
            cb.setChecked(bool(on))  # the switch's own wiring saves it, as before
        else:
            self.update_custom_category_setting(name, Qt.CheckState.Checked.value if on else 0)
        if getattr(self, "_autosave_timer", None):
            self._autosave_timer.start()

    def kw_pause(self, name):
        _, dur = self._biome_widgets(name)
        if dur is not None and dur.text().strip():
            return dur.text().strip()
        return CONFIG_DATA.get(f"pause_duration_{name.lower().replace(' ', '_')}", 120)

    def kw_set_pause(self, name, seconds):
        seconds = str(seconds).strip() or "0"
        _, dur = self._biome_widgets(name)
        if dur is not None:
            dur.setText(seconds)
        CONFIG_DATA[f"pause_duration_{name.lower().replace(' ', '_')}"] = seconds
        self.save_settings()

    def kw_alerts(self, name):
        return dict({"notify": True, "sound": True}, **(CONFIG_DATA.get("biome_alerts") or {}).get(name, {}))

    def kw_set_alert(self, name, key, on):
        alerts = dict(CONFIG_DATA.get("biome_alerts") or {})
        alerts[name] = dict(self.kw_alerts(name), **{key: bool(on)})
        CONFIG_DATA["biome_alerts"] = alerts
        save_settings()

    def kw_row_motion(self):
        """Keywords' biome rows: their colours float ("flow"), or stay still when animations are reduced."""
        return "still" if reduce_animations() else "flow"

    def kw_biome_image(self, name):
        """The picture behind the biome's row on Keywords: its scenery from the Sol's RNG Biome Infographic
        (biome_art/), else its icon (your biome_icons folder first, then the built-in one), or None."""
        art = Path(resource_path("biome_art")) / f"{str(name).lower().replace(' ', '_')}.png"
        path = art if art.is_file() else _biome_icon_path(name)
        return str(path) if path else None

    def kw_set_color(self, name, rgb):
        """Your own colour for a biome (None: back to its own). Used everywhere the biome's colour shows."""
        colors = dict(CONFIG_DATA.get("biome_colors") or {})
        if rgb is None:
            colors.pop(name, None)
        else:
            colors[name] = [int(v) for v in rgb[:3]]
        CONFIG_DATA["biome_colors"] = colors
        save_settings()
        if getattr(self, "home_page", None):
            self.home_page.refresh()
        if getattr(self, "history_page", None):
            self.history_page.refresh(force=True)  # its biome dots

    def kw_end_words(self):
        return list(self.get_current_keyword_data().get("end_words", DEFAULT_END_WORDS))

    def kw_change(self, name, kind, word, add):
        data = self.get_current_keyword_data()
        if kind == "end_words":  # one list for all biomes, kept in keywords.json next to the rest
            words = self.kw_end_words()
            if add and word not in words:
                words.append(word)
            elif not add and word in words:
                words.remove(word)
            else:
                return
            data["end_words"] = words
            with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
            self.keyword_matcher.reload()
            return
        words = list(data[kind].get(name, []))
        if add and word not in words:
            words.append(word)
        elif not add and word in words:
            words.remove(word)
        else:
            return
        data[kind][name] = words
        self.rebuild_tables_from_data(data)  # writes keywords.json and reloads the matcher, as before

    def kw_set_regex(self, name, pattern):
        data = self.get_current_keyword_data()
        regex = dict(data.get("regex", {}))
        if pattern:
            regex[name] = {"pattern": pattern, "flags": (regex.get(name) or {}).get("flags", ["i"])}
        else:
            regex.pop(name, None)
        data["regex"] = regex
        with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:  # first, so a removed pattern isn't read back
            json.dump(data, f, indent=4)
        self.rebuild_tables_from_data(data)

    # ---------- Settings page ----------
    def _build_settings_page(self):
        page = SettingsPage()

        def hbox(*widgets, spacing=8):
            box = QWidget()
            lay = QHBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(spacing)
            for w in widgets:
                lay.addWidget(w) if isinstance(w, QWidget) else lay.addSpacing(w)
            return box

        # Sniping
        s = Section("Sniping")
        s.row("Auto join", "Join the server the moment a snipe is found. Off: only notify and post it.", self.auto_join_roblox_cb)
        s.row("Pick the Roblox version automatically", "If the Microsoft Store Roblox is the only Roblox open, snipes join with it.",
              self.auto_pick_roblox_cb)
        s.row("Bring Roblox to the front", "After joining, Roblox comes in front of whatever you're using. Nothing is minimized.",
              self.minimize_other_windows_cb)
        s.row("Pause after a snipe", "After joining a server, sniping stays paused until you press Resume.",
              self.auto_pause_sniper_cb)
        s.row("Ignore replies", "Skips messages that reply to another message.", self.ignore_messages_that_respond_cb)
        test_message_btn = DSButton("Test a message", "secondary")
        test_message_btn.clicked.connect(self.open_keyword_tester)
        s.row("Test a message", "Shows what the sniper would decide for pasted Discord text. It never joins or posts.",
              test_message_btn)
        s.heading("FASTER SNIPES")
        s.row("Check links with your Roblox login",
              "Roblox tells the app where a snipe's link goes, so Roblox can skip that step: about 0.3 s faster. "
              "Uses the Roblox login saved on this PC. It only goes to Roblox, and is never saved or shown.",
              self.roblox_login_links_cb)
        s.heading("LINK TYPES")
        for title, cb in (("RoPro links", self.snipe_ropro_links_cb), ("JoinRBX links", self.snipe_joinrbx_links_cb),
                          ("RoSeal links", self.snipe_roseal_links_cb), ("FishStrap links", self.snipe_fishstrap_links_cb)):
            s.row(title, "", cb)
        page.add("Sniping", s)

        # Appearance
        a = Section("Appearance")
        cards = QWidget()
        flow = FlowLayout(cards, spacing=DS.SPACE["s"])
        for card in self.theme_cards:  # a bit smaller, so all six fit on one line in the default window
            card.setProperty("_base_fixed", (86, 90))  # tall enough for the name's descenders (Onyx, Sync)
            card.setFixedSize(round(86 * ui_metric_scale()), round(90 * ui_metric_scale()))
            flow.addWidget(card)
        a.block("Theme", "", cards)
        self.appearance_combo.setParent(a)
        self.appearance_combo.hide()
        self.accent_combo.setParent(a)
        self.accent_combo.hide()
        swatches = hbox(*self.accent_swatches, spacing=6)
        swatches.layout().addStretch()  # left-aligned, not spread across the page
        a.block("Accent color", "Used only for main buttons, selection and focus.", swatches)
        custom_btn = next((b for b in self.wallpaper_strip.parentWidget().findChildren(QPushButton) if b.text() == "Custom"), None)
        a.row("Background", "Solid is calm and uses no CPU. Pictures get a dark layer so text stays readable.",
              custom_btn if custom_btn else None)
        self.wallpaper_strip.setMinimumWidth(0)  # wraps onto new lines instead of widening the page
        a.under(self.wallpaper_strip)
        a.row("Gradient", "Soft two-tone gradients on the background and main buttons.", self.gradient_cb)
        self.stars_row = a.row("Stars", "Twinkling stars on the galaxy background.", self.stars_cb)
        self.stars_row.setVisible((CONFIG_DATA.get("ui_wallpaper") or "") == "")  # only the galaxy has stars
        self.still_row = a.row("Still background", "Freezes the moving galaxy (uses less CPU).", self.stillbackground_cb)
        self.still_row.setVisible((CONFIG_DATA.get("ui_wallpaper") or "") == "")
        a.row("Reduce animations", "Turns off page fades, sliding switches, smooth scrolling and notification motion.",
              self.reduce_animations_cb)
        self.transparency_slider.setFixedWidth(DS.px(200))
        self.transparency_slider.setStyleSheet("")  # the Settings page styles sliders from the theme tokens
        a.row("Transparency", "How see-through the top bar, sidebar, main panel and cards are over a picture or the "
              "galaxy (100 % = fully clear).", hbox(self.transparency_slider, self.transparency_value))
        self.blur_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.blur_slider.setRange(0, 100)
        self.blur_slider.setValue(ui_blur())
        self.blur_slider.setFixedWidth(DS.px(200))
        self.blur_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.blur_value = DSLabel(f"{ui_blur()}%", "body", "secondary")
        self.blur_value.setFixedWidth(DS.px(44))
        self.blur_slider.valueChanged.connect(self._on_blur_changed)
        self.blur_slider.sliderReleased.connect(save_settings)
        a.row("Blur", "How frosted the glass is over a picture. 0 keeps the picture sharp; the picture itself is never "
              "made smaller.", hbox(self.blur_slider, self.blur_value))
        a.row("Font and size", "Inter is the default; Segoe UI Variable is the Windows 11 font.", hbox(self.font_combo, self.font_size_combo))
        page.add("Appearance", a)

        # Notifications
        n = Section("Notifications")
        n.row("Notifications", "Small cards at the top-right of the monitor Roblox is on. Clicks pass through them.",
              self.notify_cb)
        n.row("Sound for snipes", "Snipes and problems play your notification sound.", self.snipe_sound_cb)
        self.volume_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(CONFIG_DATA.get("notif_volume", 60)))
        self.volume_slider.setFixedWidth(DS.px(200))
        self.volume_value = DSLabel(f"{self.volume_slider.value()}%", "body", "secondary")
        self.volume_value.setFixedWidth(DS.px(44))
        volume_test = DSButton("Play", "secondary")
        volume_test.clicked.connect(lambda: notification_sound().play())
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        n.row("Volume", "", hbox(self.volume_slider, self.volume_value, volume_test))
        self.notif_duration_combo = QComboBox()
        self.notif_duration_combo.addItems(["3 s", "5 s", "8 s", "10 s"])
        self.notif_duration_combo.setCurrentText(f"{CONFIG_DATA.get('notif_duration', 8)} s")
        self.notif_duration_combo.currentTextChanged.connect(
            lambda t: (CONFIG_DATA.__setitem__("notif_duration", int(t.split()[0])), save_settings()))
        n.row("Show for", "Snipe notifications stay until the join result is known.", self.notif_duration_combo)
        self.notif_transparency_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.notif_transparency_slider.setRange(0, 100)
        self.notif_transparency_slider.setValue(notif_transparency())
        self.notif_transparency_slider.setFixedWidth(DS.px(200))
        self.notif_transparency_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notif_transparency_value = DSLabel(f"{self.notif_transparency_slider.value()}%", "body", "secondary")
        self.notif_transparency_value.setFixedWidth(DS.px(44))
        self.notif_preview_btn = DSButton("Preview", "secondary")
        self.notif_preview_btn.clicked.connect(self._preview_notification)
        self.notif_transparency_slider.valueChanged.connect(self._on_notif_transparency_changed)
        self.notif_transparency_slider.sliderReleased.connect(save_settings)
        n.row("Transparency", "How see-through notification cards are (0 % = default, 100 % = most see-through while "
              "staying readable). Affects only notification cards.",
              hbox(self.notif_transparency_slider, self.notif_transparency_value, self.notif_preview_btn))
        self.notif_blur_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.notif_blur_slider.setRange(0, 100)
        self.notif_blur_slider.setValue(notif_blur())
        self.notif_blur_slider.setFixedWidth(DS.px(200))
        self.notif_blur_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notif_blur_value = DSLabel(f"{self.notif_blur_slider.value()}%", "body", "secondary")
        self.notif_blur_value.setFixedWidth(DS.px(44))
        self.notif_blur_slider.valueChanged.connect(self._on_notif_blur_changed)
        self.notif_blur_slider.sliderReleased.connect(save_settings)
        n.row("Blur", "How frosted notification cards are over your screen (0 % = off, 1–50 % = standard blur, "
              "above 50 % = heavier frost). Affects only notification cards.",
              hbox(self.notif_blur_slider, self.notif_blur_value))
        self.dnd_cb = QCheckBox()
        self.dnd_cb.setChecked(bool(CONFIG_DATA.get("dnd")))
        self.dnd_cb.toggled.connect(self.set_dnd)
        n.row("Do Not Disturb", "Hides notifications and mutes the sound. Sniping continues.", self.dnd_cb)
        self.quiet_cb = QCheckBox()
        self.quiet_cb.setChecked(bool(CONFIG_DATA.get("quiet_hours_enabled")))
        self.quiet_start = QTimeEdit(QTime.fromString(CONFIG_DATA.get("quiet_start", "23:00"), "HH:mm"))
        self.quiet_end = QTimeEdit(QTime.fromString(CONFIG_DATA.get("quiet_end", "08:00"), "HH:mm"))
        for edit in (self.quiet_start, self.quiet_end):
            edit.setDisplayFormat("HH:mm")
            edit.timeChanged.connect(self._on_quiet_hours_changed)
        self.quiet_cb.toggled.connect(self._on_quiet_hours_changed)
        n.row("Quiet hours", "Notifications still appear, without sound.",
              hbox(self.quiet_start, DSLabel("to", "body", "secondary"), self.quiet_end, 12, self.quiet_cb))
        page.add("Notifications", n)

        # Hotkeys (the existing rows, moved as they are)
        h = Section("Hotkeys")
        for n in range(1, 6):  # Assign buttons in the design-system look (the old ones stay behind, unused)
            old = getattr(self, f"hk{n}_assign_btn")
            old.hide()
            new = DSButton("Assign", "secondary")
            new.setMinimumWidth(DS.px(96))
            new.clicked.connect(lambda _, n=n: self.start_key_assignment(n))
            setattr(self, f"hk{n}_assign_btn", new)
            self._style_keycap(getattr(self, f"hk{n}_display"))
        themed(self.pause_duration_input, lambda: field_css())
        self.pause_duration_input.setFixedSize(DS.px(64), DS.px(DS.CONTROL_HEIGHT))
        h.heading("1-TAP HOTKEYS")
        h.row("Join a random server", "Joins a random Sol's RNG server.", hbox(self.hk1_display, self.hk1_assign_btn, 12, self.hk1_cb))
        h.row("Pause sniper", "Pauses sniping for the time set here (seconds).",
              hbox(self.pause_duration_input, DSLabel("s", "body", "secondary"), 12, self.hk2_display, self.hk2_assign_btn, 12, self.hk2_cb))
        h.row("Toggle sniper", "Starts or stops sniping; resumes it if it's paused.",
              hbox(self.hk3_display, self.hk3_assign_btn, 12, self.hk3_cb))
        h.heading("HOLD HOTKEYS")
        h.row("Skip loading screens", "Works while the key is held and Roblox is in front.",
              hbox(self.hk4_display, self.hk4_assign_btn, 12, self.hk4_cb))
        h.row("Skip the Play button", "Works while the key is held and Roblox is in front.",
              hbox(self.hk5_display, self.hk5_assign_btn, 12, self.hk5_cb))
        page.add("Hotkeys", h)

        # Discord
        d = Section("Discord")
        self.token_input.setMinimumWidth(DS.px(280))
        themed(self.token_input, lambda: field_css())
        self.token_input.setFixedHeight(DS.px(DS.CONTROL_HEIGHT))
        eye = DS.px(DS.CONTROL_HEIGHT)
        self.token_eye_btn.setFixedSize(eye, eye)
        themed(self.token_eye_btn, lambda: button_css("secondary") + "QPushButton { padding: 0; }")
        self.token_eye_svg.setFixedSize(16, 16)
        self.token_eye_svg.move((eye - 16) // 2, (eye - 16) // 2)
        self.token_eye_btn.setToolTip("Show or hide the token")
        for button in (self.bot_connect_btn, self.webhook_test_btn):
            button.setMinimumSize(0, 0)
            button.setMaximumSize(16777215, 16777215)
            themed(button, lambda: button_css("secondary"))
        self.webhook_test_btn.setText("Send test message")
        themed(self.bot_status_label, lambda: f"color: {DS.rgb(DS.colors()['text_secondary'])}; font-size: {DS.px(13)}px;"
               f" font-family: '{DS.font_family(13)}'; background: transparent;")
        token_row = d.row("Discord token", "Your Discord login, used only to read the channels you watch. It never leaves "
                          "this PC.", hbox(self.token_input, self.token_eye_btn))
        self.token_guide_btn = DSButton("How do I get my token?", "subtle")
        self.token_guide_btn.setProperty("link", True)
        self.token_guide_btn.restyle()
        self.token_guide_btn.clicked.connect(self.open_token_guide)
        guide_line = QHBoxLayout()  # a link-style button under the description, left-aligned with it
        guide_line.setContentsMargins(0, DS.SPACE["xs"], 0, 0)
        guide_line.addWidget(self.token_guide_btn)
        guide_line.addStretch()
        token_row.layout().itemAt(0).layout().addLayout(guide_line)
        self.bot_connect_btn.setText("Reconnect")
        d.row("Snipe bot", "Posts every snipe to the shared snipe channel.",
              hbox(self.bot_status_label, 12, self.bot_connect_btn, self.webhook_test_btn))
        self.perm_check_btn = DSButton("Check permissions", "secondary")
        self.perm_check_btn.clicked.connect(self.run_bot_permission_check)
        perm_row = d.row("Bot permissions", "What the bot needs in the snipe channel.", self.perm_check_btn)
        self.perm_results = DSLabel("Not checked yet.", "caption", "secondary")
        self.perm_results.setWordWrap(True)
        self.perm_results.setTextFormat(Qt.TextFormat.PlainText)
        perm_row.layout().itemAt(0).layout().addWidget(self.perm_results)  # under the row's description
        self.presence_cb = QCheckBox()
        self.presence_cb.setChecked(bool(CONFIG_DATA.get("discord_presence", True)))
        self.presence_cb.toggled.connect(
            lambda on: (CONFIG_DATA.__setitem__("discord_presence", bool(on)), save_settings()))
        d.row("Discord Rich Presence", "Shows on your Discord profile while you play Sol's RNG: your biome, the game's status line, and a Join "
              "button for public servers. Turn off Bloxstrap's or Froststrap's Discord status to avoid two.",
              self.presence_cb)
        page.add("Discord", d)

        # Miscellaneous
        m = Section("Miscellaneous")
        self.close_behavior_combo = QComboBox()
        self.close_behavior_combo.addItems(["Ask", "Keep sniping in the tray", "Quit"])
        self.close_behavior_combo.setCurrentIndex(("", "tray", "quit").index(CONFIG_DATA.get("close_behavior", "") or ""))
        self.close_behavior_combo.currentIndexChanged.connect(
            lambda i: (CONFIG_DATA.__setitem__("close_behavior", ("", "tray", "quit")[i]), save_settings()))
        m.row("When you close the window", "", self.close_behavior_combo)
        self.autostart_cb = QCheckBox()
        autostart_command = _autostart_value()  # one Task Scheduler query for both checks below
        self.autostart_cb.setChecked(autostart_command is not None)
        self.autostart_cb.setEnabled(getattr(sys, "frozen", False))
        self.autostart_cb.toggled.connect(self._on_autostart_toggled)
        stale = bool(autostart_command) and os.path.normcase(sys.executable) not in os.path.normcase(autostart_command)
        self.autostart_row = m.row("Start with Windows",
                                   ("It points to an older copy of the app: switch it off and on to fix it." if stale else
                                    "Opens the app when you sign in to Windows, ready to snipe.") if getattr(sys, "frozen", False)
                                   else "Available in the app's EXE.", self.autostart_cb)
        self.start_min_cb = QCheckBox()
        self.start_min_cb.setChecked(bool(CONFIG_DATA.get("start_minimized", True)))
        self.start_min_cb.toggled.connect(self._on_autostart_toggled)
        m.row("Start minimized to the tray", "With Start with Windows: no window, just the tray icon.", self.start_min_cb)
        self.auto_update_cb = QCheckBox()
        self.auto_update_cb.setChecked(bool(CONFIG_DATA.get("auto_update", True)))
        self.auto_update_cb.toggled.connect(lambda on: (CONFIG_DATA.__setitem__("auto_update", on), save_settings()))
        m.row("Update when the app opens",
              f"Version {CURRENT_VERSION}. When a newer version is out, the app updates itself as it opens, then "
              "starts the new version. It never updates while it's running.", self.auto_update_cb)
        page.add("Miscellaneous", m)

        # Logs: the existing page, with a search box
        logs = Section("Logs", scroll=False)
        themed(self.logs_search, lambda: field_css())
        self.logs_search.setMinimumWidth(DS.px(160))
        self.logs_search.setMaximumWidth(16777215)
        toolbar = QHBoxLayout()  # search + actions on one line, level filters under it (fits narrow windows)
        toolbar.setSpacing(DS.SPACE["s"])
        toolbar.addWidget(self.logs_search, 1)
        for text, action in (("Clear view", self.clear_logs),):  # watch-only: sending logs is Diagnostics -> Export bug report
            button = DSButton(text, "secondary")
            button.clicked.connect(action)
            toolbar.addWidget(button)
        logs.layout_.addLayout(toolbar)
        logs.layout_.addSpacing(DS.SPACE["s"])
        levels = QHBoxLayout()
        levels.setSpacing(DS.SPACE["s"])
        levels.addWidget(DSLabel("Show", "caption", "secondary"))
        for text, box in (("Info", self.info_checkbox), ("Warnings", self.warning_checkbox), ("Errors", self.error_checkbox)):
            chip = ToggleChip(text, box.isChecked())
            chip.toggled.connect(box.setChecked)  # the hidden level checkbox drives the existing filter
            levels.addWidget(chip)
        levels.addStretch()
        levels.addWidget(DSLabel("To send logs for help: Diagnostics \u2192 Export bug report", "caption", "secondary"))
        logs.layout_.addLayout(levels)
        logs.layout_.addSpacing(DS.SPACE["m"])
        themed(self.logs_table, table_css)
        self.logs_table.setAlternatingRowColors(False)
        self.logs_table.verticalHeader().setDefaultSectionSize(DS.px(30))
        # glide by pixels (it jumped 3 rows a notch), slower and longer than pages: logs are read line by line
        self.logs_table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.logs_table.setProperty("smooth_step", 60)
        self.logs_table.setProperty("smooth_ms", 380)
        self.logs_table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        logs_card = Card((DS.SPACE["s"], DS.SPACE["xs"], DS.SPACE["s"], DS.SPACE["s"]))
        logs_card.body.addWidget(self.logs_table)
        logs.widget(logs_card, 1)
        page.add("Logs", logs)

        # Advanced
        adv = Section("Advanced")
        adv.heading("ROBLOX VERSION")
        themed(self.override_version_label, lambda: field_css("QLabel"))
        self.override_version_label.setMinimumHeight(DS.px(DS.CONTROL_HEIGHT))
        self.override_version_label.setMinimumWidth(DS.px(200))
        self.override_version_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        for button, kind in ((self.select_override_btn, "secondary"), (self.override_btn, "primary"), (self.restore_btn, "secondary")):
            button.setMinimumSize(0, 0)
            button.setMaximumSize(16777215, 16777215)
            themed(button, lambda kind=kind: button_css(kind))
        self.select_override_btn.setText("Change\u2026")
        self.restore_btn.setText("Turn off")
        self.override_btn.hide()  # choosing a version applies it; the app keeps it applied after Roblox updates
        version_row = adv.row("Roblox version", "Choose the client used for snipes: Web Roblox, an installed bootstrapper "
                              "such as Froststrap, or the Microsoft Store app. The Store choice is used only by this app.",
                              hbox(self.override_version_label, self.select_override_btn))
        adv.row("Turn off", "Clear the selected client and restore the normal roblox:// handler.", self.restore_btn)
        themed(self.protocol_status_label, lambda: f"color: {DS.rgb(DS.colors()['text_secondary'])}; font-size: {DS.px(13)}px;"
               f" font-family: '{DS.font_family(13)}'; background: transparent; margin-top: 4px;")
        self.not_supported_note_label.setText("Store Roblox launches directly. Saved-account switching is not supported for the Store app.")
        themed(self.not_supported_note_label, lambda: f"color: {DS.rgb(DS.colors()['text_secondary'])}; font-size: {DS.px(12)}px;"
               f" font-family: '{DS.font_family(12)}'; background: transparent;")
        self.not_supported_note_label.setWordWrap(True)
        version_text = version_row.layout().itemAt(0).layout()  # status and note sit under the row's description
        version_text.addWidget(self.protocol_status_label)
        version_text.addWidget(self.not_supported_note_label)
        page.add("Advanced", adv)
        self.diagnostics = page.add("Diagnostics", DiagnosticsSection(self))
        return page

    def _style_keycap(self, label, listening=False):
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        themed(label, lambda: keycap_css(listening))

    def _on_volume_changed(self, value):
        CONFIG_DATA["notif_volume"] = int(value)
        self.volume_value.setText(f"{value}%")
        notification_sound().set_volume(value)  # scaled once here; playing later costs nothing
        if getattr(self, "_autosave_timer", None):
            self._autosave_timer.start()

    def _on_notif_transparency_changed(self, value):
        value = int(value)
        CONFIG_DATA["notif_transparency"] = value
        self.notif_transparency_value.setText(f"{value}%")
        if getattr(self, "notifier", None):
            self.notifier.refresh_appearance(blur=False)
        if not self.notif_transparency_slider.isSliderDown():
            save_settings()

    def _on_notif_blur_changed(self, value):
        value = int(value)
        CONFIG_DATA["notif_blur"] = value
        self.notif_blur_value.setText(f"{value}%")
        if getattr(self, "notifier", None):
            self.notifier.refresh_appearance(blur=True)
        if not self.notif_blur_slider.isSliderDown():
            save_settings()

    def _preview_notification(self):
        if getattr(self, "notifier", None):
            self.notifier.notify("status", "Notification preview",
                                 f"Transparency {notif_transparency()}% \u00b7 Blur {notif_blur()}%",
                                 key="notif-preview", sound=False)

    def _on_quiet_hours_changed(self, *_):
        CONFIG_DATA["quiet_hours_enabled"] = self.quiet_cb.isChecked()
        CONFIG_DATA["quiet_start"] = self.quiet_start.time().toString("HH:mm")
        CONFIG_DATA["quiet_end"] = self.quiet_end.time().toString("HH:mm")
        save_settings()

    def _build_about_page(self):
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(DS.PAGE_MARGIN, DS.PAGE_MARGIN, DS.PAGE_MARGIN, 0)
        col.setSpacing(DS.SPACE["xs"])
        col.addWidget(BrandText(DS.px(20)))
        col.addSpacing(DS.SPACE["s"])
        beta = f" \u00b7 beta {BETA_VERSION}" if IS_BETA_VERSION else ""
        col.addWidget(DSLabel(f"Version {CURRENT_VERSION}{beta}", "body", "secondary"))
        col.addSpacing(DS.SPACE["l"])
        col.addWidget(self.credits_tab, 1)
        # the credits come from the old page: its containers are made see-through (the main panel shows behind them)
        for area in self.credits_tab.findChildren(QScrollArea):
            DS.style(area, "QScrollArea { background: transparent; border: none; }")
            area.viewport().setAutoFillBackground(False)
            if area.widget() is not None:
                DS.style(area.widget(), "background: transparent;")
        DS.style(self.credits_tab, "background: transparent;")
        # the profile card: one design-system card (the old glass frame + inner grey box looked like two layers)
        for frame in self.credits_tab.findChildren(QFrame):
            if isinstance(frame, GradientFrame):
                frame.ds_card = True
            elif type(frame) is QFrame:
                DS.style(frame, "QFrame { background: transparent; border: none; }")
        return page

    def _start_presence(self):
        """Discord ignores programs running as admin: then a small copy of TERVA with normal rights shows the status."""
        if not RUNNING_AS_ADMIN:
            self.presence.start()
            return

        def mirror_pause():  # the helper is another process: it sees the pause through a file
            try:
                if sniper_paused:
                    PRESENCE_PAUSED_FILE.touch()
                else:
                    PRESENCE_PAUSED_FILE.unlink(missing_ok=True)
            except OSError:
                pass
        mirror_pause()
        self._presence_pause_timer = QTimer(self)
        self._presence_pause_timer.timeout.connect(mirror_pause)
        self._presence_pause_timer.start(2000)
        try:
            PRESENCE_PUBLIC_FILE.write_text("", encoding="utf-8")  # public servers from earlier runs are gone
        except OSError:
            pass
        me = [sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)])
        cmd = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "cmd.exe")
        # RunAsInvoker: start without the admin prompt the EXE normally asks for
        if not _start_with_shell_token([cmd, "/c", "set", "__COMPAT_LAYER=RunAsInvoker&&"] + me
                                       + ["--presence", str(os.getpid())], hidden=True):
            logging.info("Discord status: couldn't start it with normal rights")

    def quit_app(self):
        self._really_quit = True
        self.close()

    def _ask_close_behavior(self):
        """Asks every time (the default); with "Remember my choice" ticked, the answer is kept (Settings can undo it).
        Returns (behavior, remember)."""
        box = QMessageBox(self)
        box.setWindowTitle("Close TERVA")
        box.setText("Keep sniping in the system tray, or quit the app?")
        tray = box.addButton("Keep sniping in tray", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Quit", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(tray)
        remember = QCheckBox("Remember my choice (change it in Settings \u2192 Miscellaneous)")
        box.setCheckBox(remember)
        box.exec()
        return ("tray" if box.clickedButton() == tray else "quit"), remember.isChecked()

    def closeEvent(self, event):
        if not getattr(self, "_really_quit", False) and getattr(self, "tray_icon", None):
            behavior = CONFIG_DATA.get("close_behavior") or ""
            if not behavior:  # "Ask" (the default): ask every time unless "Remember my choice" is ticked
                behavior, remember = self._ask_close_behavior()
                if remember:
                    CONFIG_DATA["close_behavior"] = behavior
                    if hasattr(self, "close_behavior_combo"):
                        self.close_behavior_combo.setCurrentIndex(("", "tray", "quit").index(behavior))
                    save_settings()
            if behavior == "tray":
                event.ignore()
                self.minimize_to_tray()
                return
        logging.info("Application closing - performing cleanup")
        if getattr(self, "_autosave_timer", None) and self._autosave_timer.isActive():
            self._autosave_timer.stop()
            self.save_settings()  # don't lose a change made just before closing
        SNIPE_BOT.stop()

        gc.collect()
        gc.collect()
        
        if hasattr(self, 'local_server'):
            self.local_server.close()
            QLocalServer.removeServer(APP_NAME)
        
        logging.info("Cleanup completed")
        event.accept()
        if getattr(self, "tray_icon", None):
            self.tray_icon.hide()  # no leftover icon in the tray
            QApplication.instance().quit()

    def handle_hotkeys(self):
        if processing_hotkey_assignment:
            return
        
        try:
            if CONFIG_DATA["open_roblox_toggle"]:
                try:
                    if self.is_key_pressed(CONFIG_DATA["open_roblox"]):
                        logging.info(f"Hotkey pressed: open_roblox_key={CONFIG_DATA['open_roblox']}")
                        self.launch_game(f"roblox://placeID=15532962292")
                        time.sleep(0.5)
                except:
                    pass

            # sniper_active: a pause taken while stopped outlived Stop and left the next Start silently paused
            if CONFIG_DATA["stop_sniper_toggle"] and sniper_active and not sniper_paused:
                try:
                    if self.is_key_pressed(CONFIG_DATA["stop_sniper"]):
                        logging.info(f"Hotkey pressed: stop_sniper_key={CONFIG_DATA['stop_sniper']}")
                        # a manual pause waits for Resume
                        self.run_on_ui(lambda: self.temporarily_pause_sniper(None, reason="pause hotkey"))
                        time.sleep(0.5)
                except:
                    pass

            if CONFIG_DATA["toggle_sniper_toggle"]:
                try:
                    if self.is_key_pressed(CONFIG_DATA["toggle_sniper"]):
                        logging.info(f"Hotkey pressed: toggle_sniper_key={CONFIG_DATA['toggle_sniper']}")
                        self.run_on_ui(self.toggle_sniping)
                        time.sleep(0.5)
                except:
                    pass
            
        except Exception as e:
            logging.error(f"Error in handle_hotkeys: {e}")
        
        self.handle_skipper_hotkeys()

    def is_key_pressed(self, key_string):
        try:
            if not MainWindow._pressed_keys:
                return False
                
            if '+' not in key_string:
                key = key_string.lower().strip()
                
                special_keys = {
                    'f1': 'f1', 'f2': 'f2', 'f3': 'f3', 'f4': 'f4',
                    'f5': 'f5', 'f6': 'f6', 'f7': 'f7', 'f8': 'f8',
                    'f9': 'f9', 'f10': 'f10', 'f11': 'f11', 'f12': 'f12',
                    'space': 'space', 'enter': 'enter', 'esc': 'esc',
                    'tab': 'tab', 'backspace': 'backspace', 'delete': 'delete',
                    'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right',
                    '[': '[', ']': ']', '\\': '\\', ';': ';', "'": "'",
                    ',': ',', '.': '.', '/': '/', '`': '`', '-': '-', '=': '='
                }
                
                if key in special_keys:
                    return special_keys[key] in MainWindow._pressed_keys
                elif len(key) == 1:
                    return key in MainWindow._pressed_keys
                return False
            
            parts = key_string.lower().split('+')
            
            for part in parts[:-1]:
                if part == 'ctrl':
                    if not ('ctrl' in MainWindow._pressed_keys or 
                        'ctrlleft' in MainWindow._pressed_keys or 
                        'ctrlright' in MainWindow._pressed_keys):
                        return False
                elif part == 'shift':
                    if not ('shift' in MainWindow._pressed_keys or 
                        'shiftleft' in MainWindow._pressed_keys or 
                        'shiftright' in MainWindow._pressed_keys):
                        return False
                elif part == 'alt':
                    if not ('alt' in MainWindow._pressed_keys or 
                        'altleft' in MainWindow._pressed_keys or 
                        'altright' in MainWindow._pressed_keys):
                        return False
                elif part in ['win', 'windows', 'meta']:
                    if not ('win' in MainWindow._pressed_keys or 
                        'winleft' in MainWindow._pressed_keys or 
                        'winright' in MainWindow._pressed_keys or 
                        'cmd' in MainWindow._pressed_keys):
                        return False
                else:
                    return False
            
            main_key = parts[-1]
            special_keys = {
                'f1': 'f1', 'f2': 'f2', 'f3': 'f3', 'f4': 'f4',
                'f5': 'f5', 'f6': 'f6', 'f7': 'f7', 'f8': 'f8',
                'f9': 'f9', 'f10': 'f10', 'f11': 'f11', 'f12': 'f12',
                'space': 'space', 'enter': 'enter', 'esc': 'esc',
                'tab': 'tab', 'backspace': 'backspace', 'delete': 'delete',
                'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right',
            }
            
            if main_key in special_keys:
                return special_keys[main_key] in MainWindow._pressed_keys
            elif len(main_key) == 1:
                return main_key in MainWindow._pressed_keys
            
            return False
            
        except Exception as e:
            logging.error(f"Error checking key press for {key_string}: {e}")
            return False

    def is_roblox_focused(self):
        current_time = time.time()
        if hasattr(self, '_last_focus_check') and (current_time - self._last_focus_check) < 0.5:
            return getattr(self, '_cached_focus_result', True)
        
        self._last_focus_check = current_time
        
        try:
            if platform.system() == 'Windows':
                hwnd = win32gui.GetForegroundWindow()
                if hwnd:
                    window_title = win32gui.GetWindowText(hwnd)
                    if window_title.strip() == 'Roblox':  # Roblox's own window; a browser tab "Roblox - ..." doesn't count
                        self._cached_focus_result = True
                        return True
                    
                    try:
                        _, pid = win32process.GetWindowThreadProcessId(hwnd)
                        process = psutil.Process(pid)
                        process_name = process.name().lower()
                        if 'roblox' in process_name or 'RobloxPlayerBeta' in process_name:
                            self._cached_focus_result = True
                            return True
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                
                self._cached_focus_result = False
                return False
                
            elif platform.system() == 'Darwin':  # macOS
                script = '''
                tell application "System Events"
                    set frontApp to name of first application process whose frontmost is true
                    return frontApp
                end tell
                '''
                
                try:
                    result = subprocess.run(
                        ['osascript', '-e', script], 
                        capture_output=True, 
                        text=True, 
                        timeout=0.2
                    )
                    if result.returncode == 0:
                        front_app = result.stdout.strip().lower()
                        if 'roblox' in front_app:
                            self._cached_focus_result = True
                            return True
                except subprocess.TimeoutExpired:
                    return getattr(self, '_cached_focus_result', True)
                except Exception:
                    pass
                
                try:
                    front_app_pid = Quartz.CGWindowListCopyWindowInfo(
                        Quartz.kCGWindowListOptionOnScreenOnly, 
                        Quartz.kCGNullWindowID
                    )
                    if front_app_pid:
                        for window in front_app_pid:
                            if window.get('kCGWindowLayer', 0) == 0:
                                owner_pid = window.get('kCGWindowOwnerPID')
                                if owner_pid:
                                    try:
                                        proc = psutil.Process(owner_pid)
                                        proc_name = proc.name().lower()
                                        if 'roblox' in proc_name:
                                            self._cached_focus_result = True
                                            return True
                                    except:
                                        pass
                                break
                except ImportError:
                    pass  # pyobjc not installed
                
                self._cached_focus_result = False
                return False
                
            else:  # Linux or other (fucking losers lmao, get a real OS)
                logging.error(f"Feature not supported on {platform.system()}")
                return False
                
        except Exception as e:
            # if any error occurs, default to True to not block hotkey functionality
            logging.debug(f"Error checking Roblox focus: {e}")
            self._cached_focus_result = True
            return True

    def handle_skipper_hotkeys(self):
        global loading_asset_skipper_active, main_menu_skipper_active
        
        try:
            if not self.is_roblox_focused():
                return

            if CONFIG_DATA["loading_asset_skipper_toggle"]:
                if self.is_key_pressed(CONFIG_DATA["loading_asset_skipper"]):
                    if not loading_asset_skipper_active:
                        loading_asset_skipper_active = True
                        threading.Thread(target=self.execute_loading_asset_skipper, daemon=True).start()
                else:
                    loading_asset_skipper_active = False

            if CONFIG_DATA["main_menu_skipper_toggle"]:
                if self.is_key_pressed(CONFIG_DATA["main_menu_skipper"]):
                    if not main_menu_skipper_active:
                        main_menu_skipper_active = True
                        threading.Thread(target=self.execute_main_menu_skipper, daemon=True).start()
                else:
                    main_menu_skipper_active = False
        except Exception as e:
            logging.error(f"Error in handle_skipper_hotkeys: {e}")

    def execute_loading_asset_skipper(self):
        logging.info("Loading Asset Skipper activated")
        global loading_asset_skipper_active
        
        if platform.system() == 'Windows':
            try:
                while loading_asset_skipper_active:
                    try:
                        # backslash (ui nav toggle keybind)
                        self.keyboard.press('\\')
                        self.keyboard.release('\\')
                        time.sleep(0.05)
                        
                        # enter
                        self.keyboard.press(pynput_keyboard.Key.enter)
                        self.keyboard.release(pynput_keyboard.Key.enter)
                        time.sleep(0.05)
                        
                    except Exception as e:
                        logging.error(f"Error in Loading Asset Skipper: {e}")
                        break
            except Exception as e:
                logging.error(f"Error initializing Loading Asset Skipper: {e}")
                while loading_asset_skipper_active:
                    try:
                        pyautogui.press('esc')
                        time.sleep(0.05)
                        pyautogui.press('\\')
                        time.sleep(0.05)
                        pyautogui.press('enter')
                        time.sleep(0.05)
                    except Exception as e:
                        logging.error(f"Error in Loading Asset Skipper (fallback): {e}")
                        break
        
        elif platform.system() == 'Darwin':  # macOS
            try:
                while loading_asset_skipper_active:
                    try:
                        # backslash (ui nav toggle keybind)
                        self.keyboard.press('\\')
                        self.keyboard.release('\\')
                        time.sleep(0.05)
                        
                        # enter
                        self.keyboard.press(pynput_keyboard.Key.enter)
                        self.keyboard.release(pynput_keyboard.Key.enter)
                        time.sleep(0.05)
                        
                    except Exception as e:
                        logging.error(f"Error in Loading Asset Skipper (macOS): {e}")
                        break
            except Exception as e:
                logging.error(f"Error initializing Loading Asset Skipper (macOS): {e}")
                while loading_asset_skipper_active:
                    try:
                        pyautogui.press('esc')
                        time.sleep(0.05)
                        pyautogui.press('\\')
                        time.sleep(0.05)
                        pyautogui.press('enter')
                        time.sleep(0.05)
                    except Exception as e:
                        logging.error(f"Error in Loading Asset Skipper (macOS fallback): {e}")
                        break
        
        else:  # Linux or other (fucking losers lmao, get a real OS)
            logging.error(f"Loading Asset Skipper not supported on {platform.system()}")
        
        logging.info("Loading Asset Skipper deactivated")

    def execute_main_menu_skipper(self):
        logging.info("Main Menu Skipper activated")
        global main_menu_skipper_active
        
        if platform.system() == 'Windows':
            try:
                while main_menu_skipper_active:
                    try:
                        # backslash (ui nav toggle keybind)
                        self.keyboard.press('\\')
                        self.keyboard.release('\\')
                        time.sleep(0.05)
                        
                        # down arrow
                        self.keyboard.press(pynput_keyboard.Key.down)
                        self.keyboard.release(pynput_keyboard.Key.down)
                        time.sleep(0.05)
                        
                        # enter
                        self.keyboard.press(pynput_keyboard.Key.enter)
                        self.keyboard.release(pynput_keyboard.Key.enter)
                        time.sleep(0.05)
                        
                    except Exception as e:
                        logging.error(f"Error in Main Menu Skipper: {e}")
                        break
            except Exception as e:
                logging.error(f"Error initializing Main Menu Skipper: {e}")
                while main_menu_skipper_active:
                    try:
                        pyautogui.press('esc')
                        time.sleep(0.05)
                        pyautogui.press('\\')
                        time.sleep(0.05)
                        pyautogui.press('down')
                        time.sleep(0.05)
                        pyautogui.press('enter')
                        time.sleep(0.05)
                    except Exception as e:
                        logging.error(f"Error in Main Menu Skipper (fallback): {e}")
                        break
        
        elif platform.system() == 'Darwin':  # macOS
            try:
                while main_menu_skipper_active:
                    try:
                        # backslash (ui nav toggle keybind)
                        self.keyboard.press('\\')
                        self.keyboard.release('\\')
                        time.sleep(0.05)
                        
                        # down arrow
                        self.keyboard.press(pynput_keyboard.Key.down)
                        self.keyboard.release(pynput_keyboard.Key.down)
                        time.sleep(0.05)
                        
                        # enter
                        self.keyboard.press(pynput_keyboard.Key.enter)
                        self.keyboard.release(pynput_keyboard.Key.enter)
                        time.sleep(0.05)
                        
                    except Exception as e:
                        logging.error(f"Error in Main Menu Skipper (macOS): {e}")
                        break
            except Exception as e:
                logging.error(f"Error initializing Main Menu Skipper (macOS): {e}")
                while main_menu_skipper_active:
                    try:
                        pyautogui.press('esc')
                        time.sleep(0.05)
                        pyautogui.press('\\')
                        time.sleep(0.05)
                        pyautogui.press('down')
                        time.sleep(0.05)
                        pyautogui.press('enter')
                        time.sleep(0.05)
                    except Exception as e:
                        logging.error(f"Error in Main Menu Skipper (macOS fallback): {e}")
                        break
        
        else:  # Linux or other (fucking losers lmao, get a real OS)
            logging.error(f"Main Menu Skipper not supported on {platform.system()}")
        
        main_menu_skipper_active = False
        logging.info("Main Menu Skipper deactivated")

    def init_key_listener(self):
        def on_press(key):
            try:
                if hasattr(key, 'char') and key.char:
                    MainWindow._pressed_keys.add(key.char.lower())
                else:
                    key_name = str(key).replace('Key.', '').lower()
                    # map common modifier names since pynput is quirky like that
                    if key_name == 'ctrl_l' or key_name == 'ctrl_r':
                        key_name = 'ctrl'
                    elif key_name == 'alt_l' or key_name == 'alt_r':
                        key_name = 'alt'
                    elif key_name == 'shift_l' or key_name == 'shift_r':
                        key_name = 'shift'
                    elif key_name == 'cmd' or key_name == 'cmd_l' or key_name == 'cmd_r':
                        key_name = 'win'
                    MainWindow._pressed_keys.add(key_name)
            except Exception as e:
                logging.error(f"Error in on_press: {e}")
        
        def on_release(key):
            try:
                if hasattr(key, 'char') and key.char:
                    MainWindow._pressed_keys.discard(key.char.lower())
                else:
                    key_name = str(key).replace('Key.', '').lower()
                    # map common modifier names since pynput is quirky like that
                    if key_name == 'ctrl_l' or key_name == 'ctrl_r':
                        key_name = 'ctrl'
                    elif key_name == 'alt_l' or key_name == 'alt_r':
                        key_name = 'alt'
                    elif key_name == 'shift_l' or key_name == 'shift_r':
                        key_name = 'shift'
                    elif key_name == 'cmd' or key_name == 'cmd_l' or key_name == 'cmd_r':
                        key_name = 'win'
                    MainWindow._pressed_keys.discard(key_name)
            except Exception as e:
                logging.error(f"Error in on_release: {e}")
        
        if MainWindow._key_listener is None:
            MainWindow._key_listener = pynput_keyboard.Listener(on_press=on_press, on_release=on_release)
            MainWindow._key_listener.daemon = True
            MainWindow._key_listener.start()

    def start_hotkey_monitor(self):
        logging.info("Starting hotkey monitor thread")
        self.hotkey_monitor_running = True
        
        while self.hotkey_monitor_running:
            try:
                self.handle_hotkeys()
                time.sleep(0.05)
            except Exception as e:
                logging.error(f"Hotkey monitor error: {e}")
                time.sleep(0.1)

    def find_roblox_executable(self):
        if CONFIG_DATA.get("override_protocol_enabled", False) and getattr(self, 'selected_override_version', None):
            exe_path = self.selected_override_version["path"]
            exe_type = self.selected_override_version.get("type", "")
            exe_version = self.selected_override_version.get("version", "")
            
            if os.path.exists(exe_path):
                if (exe_type == "bootstrapper" or "bloxstrap" in exe_path.lower()
                        or "fishstrap" in exe_path.lower() or "froststrap" in exe_path.lower()):
                    logging.info(f"Override is a bootstrapper: {exe_path}")
                    
                    bootstrapper_dir = os.path.dirname(exe_path)
                    versions_path = os.path.join(bootstrapper_dir, "Versions")
                    
                    if os.path.exists(versions_path):
                        versions = []
                        for item in os.listdir(versions_path):
                            item_path = os.path.join(versions_path, item)
                            if os.path.isdir(item_path):
                                exe_check = os.path.join(item_path, "RobloxPlayerBeta.exe")
                                if os.path.exists(exe_check):
                                    versions.append((os.path.getmtime(exe_check), item, exe_check))
                        
                        if versions:
                            versions.sort(reverse=True)
                            actual_exe = versions[0][2]
                            logging.info(f"Found actual Roblox executable from bootstrapper: {actual_exe}")
                            return actual_exe
                        else:
                            logging.warning(f"No RobloxPlayerBeta.exe found in {versions_path}")
                    else:
                        logging.debug(f"No Versions folder next to the bootstrapper ({versions_path}); Froststrap 2 keeps it in Roaming")
                
                if getattr(self, "_logged_override_exe", None) != exe_path:  # asked every few seconds: log it once
                    self._logged_override_exe = exe_path
                    logging.info(f"Using override executable directly: {exe_path}")
                return exe_path
        
        try:
            key_path = r"SOFTWARE\Classes\roblox\shell\open\command"
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, key_path) as key:
                    value, _ = winreg.QueryValueEx(key, "")
                    match = re.search(r'"([^"]+\.exe)"', value)
                    if match:
                        exe_path = match.group(1)
                        if os.path.exists(exe_path):
                            if '-player' in value.lower():
                                bootstrapper_dir = os.path.dirname(exe_path)
                                versions_path = os.path.join(bootstrapper_dir, "Versions")
                                if os.path.exists(versions_path):
                                    versions = []
                                    for item in os.listdir(versions_path):
                                        item_path = os.path.join(versions_path, item)
                                        if os.path.isdir(item_path):
                                            exe_check = os.path.join(item_path, "RobloxPlayerBeta.exe")
                                            if os.path.exists(exe_check):
                                                versions.append((os.path.getmtime(exe_check), item, exe_check))
                                    
                                    if versions:
                                        versions.sort(reverse=True)
                                        logging.info(f"Found bootstrapper version: {versions[0][1]}")
                                        return versions[0][2]
                            return exe_path
            except FileNotFoundError:
                pass
            
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                value, _ = winreg.QueryValueEx(key, "")
                match = re.search(r'"([^"]+\.exe)"', value)
                if match:
                    exe_path = match.group(1)
                    if os.path.exists(exe_path):
                        if '-player' in value.lower():
                            bootstrapper_dir = os.path.dirname(exe_path)
                            versions_path = os.path.join(bootstrapper_dir, "Versions")
                            if os.path.exists(versions_path):
                                versions = []
                                for item in os.listdir(versions_path):
                                    item_path = os.path.join(versions_path, item)
                                    if os.path.isdir(item_path):
                                        exe_check = os.path.join(item_path, "RobloxPlayerBeta.exe")
                                        if os.path.exists(exe_check):
                                            versions.append((os.path.getmtime(exe_check), item, exe_check))
                                
                                if versions:
                                    versions.sort(reverse=True)
                                    return versions[0][2]
                        return exe_path
        except Exception as e:
            logging.error(f"Error finding Roblox from protocol: {e}")
        
        common_paths = [
            os.path.expanduser("~/AppData/Local/Roblox/Versions"),
            r"C:\Program Files (x86)\Roblox\Versions",
            os.path.expanduser("~/AppData/Local/Bloxstrap/Versions"),
            os.path.expanduser("~/AppData/Local/Fishstrap/Versions"),
            os.path.expanduser("~/AppData/Local/Froststrap/Versions"),
            os.path.expanduser("~/AppData/Roaming/Froststrap/Versions"),
        ]
        
        for versions_path in common_paths:
            if os.path.exists(versions_path):
                versions = []
                for item in os.listdir(versions_path):
                    item_path = os.path.join(versions_path, item)
                    if os.path.isdir(item_path):
                        exe_check = os.path.join(item_path, "RobloxPlayerBeta.exe")
                        if os.path.exists(exe_check):
                            versions.append((os.path.getmtime(exe_check), item, exe_check))
                
                if versions:
                    versions.sort(reverse=True)
                    logging.info(f"Found Roblox version: {versions[0][1]} at {versions[0][2]}")
                    return versions[0][2]
        
        return None

    def roblox_executable_for_client(self, proc=None):
        """Choose the selected launch target, or keep a running client on its own build."""
        selected = self.find_roblox_executable()
        if CONFIG_DATA.get("override_protocol_enabled") and getattr(self, "selected_override_version", None):
            if self.selected_override_version.get("type") == "bootstrapper":
                # Preserve Froststrap/Bloxstrap/Fishstrap as the executable. Resolving this to its managed
                # RobloxPlayerBeta.exe bypasses the selected launcher and its settings/update handling.
                return self.selected_override_version["path"]
            # The open Roblox came from somewhere else (e.g. Froststrap while roblox.com is chosen): stay with it,
            # never mix two kinds of Roblox
            running = roblox_executable_of(proc) if proc is not None else None
            if running and roblox_source(running) != roblox_source(selected):
                logging.info(f"Using the open Roblox's own copy ({roblox_source(running)}), not the chosen {roblox_source(selected)}")
                return running
            return selected
        return roblox_executable_of(proc) or selected

    def _keep_protocol(self):
        try:
            if keep_protocol_override() == "applied":
                if getattr(self, "selected_override_version", None):  # joins look up the version Roblox moved to
                    self.selected_override_version = dict(self.selected_override_version,
                                                          path=CONFIG_DATA["override_protocol_path"],
                                                          version=CONFIG_DATA.get("override_protocol_version", ""))
                if hasattr(self, "protocol_status_label"):
                    self.run_on_ui(self.update_protocol_status)  # may run on a join's worker thread
        except Exception as e:
            logging.warning(f"Protocol override check failed ({type(e).__name__})")

    def launch_game(self, uri):
        global restart_roblox_on_next_snipe
        logging.info(f"Launching game with URI: {uri}")
        # Ask Roblox (with its saved login) where the share link points, while the join gets going: the answer
        # (~0.25 s) usually arrives before the link is handed over and then a direct link is sent instead.
        self._link_lookup = LINK_CHECKER.start(uri) if CONFIG_DATA.get("roblox_login_links", True) else None
        if platform.system() == 'Windows':
            self._keep_protocol()  # a Roblox update may have reset roblox:// since the last check
            if not IN_TESTS:
                fix_bootstrapper_settings()  # its settings file may have appeared since Start (cheap: one small read)
        
        if platform.system() == 'Windows':
            try:
                selected = getattr(self, "selected_override_version", None) if CONFIG_DATA.get("override_protocol_enabled") else None
                selected_store = selected.get("path") if selected and selected.get("type") == "store" else None
                # Explicit selection wins. Auto-pick only applies when the user has not selected a launcher.
                if selected_store:
                    if launch_uri_in_store_app(selected_store, uri):
                        logging.info("Launched with the selected Microsoft Store Roblox")
                    else:
                        logging.error("Selected Microsoft Store Roblox could not be activated")
                        self.run_on_ui(lambda: self.show_toast("Roblox could not open", "Check the Microsoft Store Roblox installation", kind="error"))
                    return
                # One process scan before the leave keys, not three: an open Roblox Player already makes
                # pick_store_roblox answer None, so its full scan only runs when no Player is open, and fast_join
                # gets this list instead of scanning again.
                players = open_roblox_players()
                store_family = (pick_store_roblox(running_processes())
                                if not selected and CONFIG_DATA.get("auto_pick_roblox_version", True)
                                and not any(roblox_process_kind((getattr(p, "info", None) or {}).get("name") or "",
                                                                (getattr(p, "info", None) or {}).get("exe")) == "player"
                                            for p in players) else None)
                if store_family:
                    players = []
                else:
                    if len(players) > 1:
                        self.multi_instance_join(uri, players)  # keeps the other accounts' Roblox open
                        return
                    if players and not restart_roblox_on_next_snipe and self.fast_join(uri, players):
                        return  # joined with the open Roblox (home screen, or left the game first)
                # Fresh start: no Roblox open, it's still starting up, a switched account needs a restart,
                # or the Microsoft Store Roblox (which is restarted with the link).
                restart_roblox_on_next_snipe = False
                if store_family or players:
                    self.kill_roblox_process()

                if store_family:
                    if launch_uri_in_store_app(store_family, uri):
                        logging.info("Launched with Microsoft Store Roblox (it was the only Roblox open)")
                        return
                    logging.warning("Microsoft Store Roblox launch failed, using the normal Roblox launcher")

                executable = self.roblox_executable_for_client(players[0]) if players else self.roblox_executable_for_client()
                
                if executable and os.path.exists(executable):
                    start_as_user(roblox_uri_command(executable, uri))
                    logging.info(f"Launched Roblox with direct execution")
                else:
                    os.startfile(uri)
                    logging.info("Launched Roblox with URI execution")
            except Exception as e:
                logging.error(f"Error launching: {e}")
                try:
                    os.startfile(uri)
                except:
                    pass
        elif platform.system() == 'Darwin':
            self.kill_roblox_process()
            subprocess.Popen(['open', uri])
        else:
            try:
                subprocess.Popen(["xdg-open", uri])
            except:
                pass

    async def is_roblox_running(self):
        for proc in psutil.process_iter(['name', 'exe']):
            try:
                if platform.system() == 'Windows':
                    if 'RobloxPlayer' in proc.info['name'] or roblox_process_kind(proc.info['name'], proc.info.get('exe')):
                        return True, proc
                elif platform.system() == 'Darwin':
                    if 'roblox' in proc.info['name'].lower():
                        return True, proc
            except:
                continue
        return False, None
    
    async def get_roblox_version(self):
        logging.info("Checking Roblox version")
        for proc in psutil.process_iter(['name', 'pid', 'exe']):
            try:
                if platform.system() == 'Windows':
                    kind = roblox_process_kind(proc.info['name'], proc.info.get('exe'))
                    if kind == "player":
                        logging.info("Detected Roblox Player Beta version")
                        return "RobloxPlayerBeta", proc
                    elif kind == "store":
                        logging.info("Detected Microsoft Store version")
                        return "Windows10Universal", proc
                elif platform.system() == 'Darwin':
                    process_name = proc.info['name'].lower()
                    if 'roblox' in process_name:
                        logging.info("Detected Roblox process on macOS")
                        return "RobloxMac", proc
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            await asyncio.sleep(0)
        logging.info("Roblox process not found")
        return None, None

    async def get_log_directory(self, roblox_version):
        if platform.system() == 'Darwin':
            log_dir = Path(os.path.expanduser("~/Library/Logs/Roblox"))
            if log_dir.exists():
                logging.info(f"Using log directory: {log_dir}")
                return log_dir
            else:
                log_dir = Path(os.path.expanduser("~/Library/Application Support/Roblox/logs"))
                if log_dir.exists():
                    return log_dir
                logging.warning(f"Log directory not found: {log_dir}")
                return None
        elif roblox_version == "Windows10Universal":
            log_dir = Path(os.path.expanduser("~/AppData/Local/Packages/ROBLOXCorporation.ROBLOX_55nm5eh3cm0pr/LocalState/logs"))
        else:
            log_dir = Path(os.path.expanduser("~/AppData/Local/Roblox/logs"))
        
        if log_dir.exists():
            logging.info(f"Using log directory: {log_dir}")
            return log_dir
        else:
            logging.warning(f"Log directory not found: {log_dir}")
            return None

    async def find_latest_log_file(self, log_dir):
        try:
            log_files = list(log_dir.glob("*.log"))
            if not log_files:
                logging.warning("No log files found")
                return None, 0
            
            latest_file = None
            latest_time = 0
            
            for log_file in log_files:
                if "studio" in log_file.name.lower():
                    continue
                    
                try:
                    file_time = os.path.getmtime(log_file)
                    if file_time > latest_time:
                        latest_time = file_time
                        latest_file = log_file
                except OSError:
                    continue
            
            if latest_file:
                logging.info(f"Latest log file: {latest_file} (modified: {latest_time})")
                return latest_file, latest_time
            else:
                logging.warning("No suitable log files found")
                return None, 0
                
        except Exception as e:
            logging.error(f"Error finding latest log file: {e}")
            return None, 0

    async def verify_biome_match(self, expected_category, detected_keyword):
        if not expected_category or expected_category not in ["GLITCHED", "DREAMSPACE", "CYBERSPACE", "SINGULARITY"]:
            return True
        
        logging.info(f"Verifying biome match for category: {expected_category}")
        
        await asyncio.sleep(8)
        
        current_biome = await self.get_current_biome()
        if not current_biome:
            logging.warning("Could not determine current biome")
            return True
        
        current_biome_upper = current_biome.strip().upper()
        expected_biome = expected_category
        
        logging.info(f"Expected: {expected_biome}, Got: {current_biome_upper}")
        
        if current_biome_upper != expected_biome:
            logging.info(f"Biome mismatch! Expected {expected_biome}, got {current_biome_upper}. Closing Roblox.")
            await asyncio.get_event_loop().run_in_executor(executor, self.kill_roblox_process)
            self.show_toast("Bait detected", f"Expected {expected_biome}, got {current_biome_upper} \u00b7 Roblox closed", kind="warning")
            return False
        
        logging.info("Biome verification successful")
        return True

    async def get_current_biome(self):
        logging.info("Getting current biome from Roblox logs")

        roblox_version, _ = await self.get_roblox_version()
        if not roblox_version:
            logging.warning("Cannot determine Roblox version")
            return None

        log_dir = await self.get_log_directory(roblox_version)
        if not log_dir:
            logging.warning("Log directory not available")
            return None

        for attempt in range(30):
            latest_file, latest_time = await self.find_latest_log_file(log_dir)
            if not latest_file:
                await asyncio.sleep(2)
                continue

            try:
                with open(latest_file, 'r', encoding='utf-8', errors='ignore') as log_file:
                    logs = log_file.readlines()

                for line in reversed(logs[-200:]):
                    if 'BloxstrapRPC' in line and 'SetRichPresence' in line and 'Sol\'s RNG' in line:
                        if '"largeImage":{"hoverText":"' in line:
                            biome = line.split('"largeImage":{"hoverText":"')[1].split('"')[0].strip()
                            logging.info(f"Biome found: {biome}")
                            return biome
                        else:
                            logging.info("RichPresence line found but no biome info yet")
            except Exception as e:
                logging.error(f"Error reading log file on attempt {attempt + 1}: {e}")

            await asyncio.sleep(2)

        logging.warning("Biome detection timeout after 30 attempts")
        return None

    async def resolve_share_code(self, share_code):
        # Share links are never sent to any outside server (it would see who snipes): Roblox opens them directly,
        # so only the "Only join Sol's RNG servers" check can't verify them.
        return None, None

    async def resolve_ropro_link(self, ropro_url):
        if ropro_url in self.resolution_cache:
            cache_time, result = self.resolution_cache[ropro_url]
            if time.time() - cache_time < 300:
                return result
        try:
            if 'ro.pro' in ropro_url:
                final_url = ropro_url
            elif 'ropro.io' in ropro_url:
                if '/join/' not in ropro_url:
                    match = re.search(r'ropro\.io/([a-zA-Z0-9]+)', ropro_url)
                    if match:
                        code = match.group(1)
                        final_url = f"https://ropro.io/join/{code}"
                    else:
                        final_url = ropro_url
                else:
                    final_url = ropro_url
            else:
                return None
            
            async with aiohttp.ClientSession() as session:
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9',
                    'Accept-Language': 'en-US,en;q=0.5',
                }
                async with session.get(final_url, headers=headers, allow_redirects=True, timeout=10) as response:
                    if response.status == 200:
                        html = await response.text()
                        patterns = [
                            r'window\.location\.replace\("(roblox://experiences/start\?[^"]+)"\)',
                            r'window\.location\.replace\("(roblox://placeID=[^"]+)"\)',
                            r'window\.location\.replace\("(robloxmobile://placeID=[^"]+)"\)',
                            r'(roblox://[^"\s]+)'
                        ]
                        for pattern in patterns:
                            match = re.search(pattern, html)
                            if match:
                                deeplink = match.group(1).replace('robloxmobile://', 'roblox://')
                                self.resolution_cache[ropro_url] = (time.time(), deeplink)
                                return deeplink
                    return None
        except Exception as e:
            logging.error(f"Error resolving ropro link: {e}")
            return None

    def extract_game_id_from_uri(self, uri):
        match = re.search(r'place(?:I|i)d[=:](\d+)', uri)
        if match:
            return match.group(1)
        match = re.search(r'placeId=(\d+)', uri)
        if match:
            return match.group(1)
        return None

    async def build_uri(self, url):
        if url in self.url_cache:
            cache_time, uri = self.url_cache[url]
            if time.time() - cache_time < 60:
                return uri
        
        uri = None
        if match := re.search(r'roblox\.com/games/(\d+)/[^?]+\?(?:private[_-]?server[_-]?link[_-]?code)=([\w-]+)', url, re.IGNORECASE):
            game_id, private_code = match.groups()
            uri = f"roblox://placeId={game_id}&linkCode={private_code}"
        elif share_link := URLExtractor.parse_share_link(url):
            share_code, share_type = share_link
            if share_type == "Server":
                resolved_game_id, _ = await self.resolve_share_code(share_code)
            uri = f"roblox://navigation/share_links?code={share_code}&type={share_type}"
        elif match := re.search(r'roblox\.com/games/start\?placeId=(\d+)&launchData=(\d+)/([a-f0-9\-]+)', url):
            place_id, redirect_place_id, game_instance_id = match.groups()
            uri = f"roblox://experiences/start?placeId={redirect_place_id}&gameInstanceId={game_instance_id}"
        elif match := re.search(r'roblox\.com/games/start\?placeId=(\d+)', url):
            place_id = match.group(1)
            uri = f"roblox://placeId={place_id}"
        elif match := re.search(r'roblox://placeId=(\d+)', url):
            uri = url
        elif match := re.search(r'join-rbx\.vexsys\.site/public\?placeid=(\d+)&gameinstanceid=([A-Za-z0-9\-]+)', url, re.IGNORECASE):
            place_id, game_instance_id = match.groups()
            uri = f"roblox://experiences/start?placeId={place_id}&gameInstanceId={game_instance_id}"
        elif match := re.search(r'join-rbx\.vexsys\.site/private\?share_code=([A-Za-z0-9]+)', url, re.IGNORECASE):
            share_code = match.group(1)
            uri = f"roblox://navigation/share_links?code={share_code}&type=Server"
        elif match := re.search(r'join-rbx\.vexsys\.site/private\?placeid=(\d+)&link_code=([A-Za-z0-9\-]+)', url, re.IGNORECASE):
            place_id, link_code = match.groups()
            uri = f"roblox://placeId={place_id}&linkCode={link_code}"
        elif match := re.search(r'roseal\.live/join\?placeId=(\d+)&gameInstanceId=([A-Za-z0-9\-]+)', url, re.IGNORECASE):
            place_id, game_instance_id = match.groups()
            uri = f"roblox://experiences/start?placeId={place_id}&gameInstanceId={game_instance_id}"
        elif match := re.search(r'(?:ro\.pro|ropro\.io)/(?:join/)?([a-zA-Z0-9]+)', url, re.IGNORECASE):
            if CONFIG_DATA["snipe_ropro_links"]:
                full_url = f"https://ropro.io/join/{match.group(1)}" if 'ropro.io' in url else f"https://ro.pro/{match.group(1)}"
                uri = await self.resolve_ropro_link(full_url)
        
        if uri:
            self.url_cache[url] = (time.time(), uri)
        return uri

    def classify_message(self, content, embeds=None):
        """The sniping decision for one message (used by real sniping and by the Keyword tester / dry run).
        result: "snipe", "no_link", "no_keyword" or "blacklisted"; plus the urls, category and keyword found."""
        if embeds and isinstance(embeds, list):
            embed_parts = []
            for embed in embeds:
                if isinstance(embed, dict):
                    if embed.get("title"):
                        embed_parts.append(embed["title"])
                    if embed.get("description"):
                        embed_parts.append(embed["description"])
                    if embed.get("fields"):
                        for field in embed["fields"]:
                            if field.get("value"):
                                embed_parts.append(field["value"])
            if embed_parts:
                content = f"{content} {' '.join(embed_parts)}" if content else ' '.join(embed_parts)
        out = {"content": content, "urls": [], "category": None, "keyword": None, "result": "no_link"}
        clean_content = URLExtractor.clean_content(content)
        urls = URLExtractor.extract_urls(clean_content)
        if not urls:
            return out
        out["urls"] = urls
        self.keyword_matcher.update_categories(CONFIG_DATA)
        keyword_texts = URLExtractor.keyword_texts(content)
        # A biome excluded by its own blacklist lets the next biome in the message have a go: "STARFALL ... USE
        # SINGULARITY" is a Starfall post (Singularity excludes star words), not a message to throw away.
        skipped = []
        while True:
            allowed, matched_category, detected_keyword = False, None, None
            for keyword_text in keyword_texts:
                allowed, matched_category, detected_keyword = self.keyword_matcher.check_keywords(keyword_text, skipped)
                if allowed:
                    break
            if not allowed:
                out["result"] = "blacklisted" if skipped else "no_keyword"
                return out
            out.update(category=matched_category, keyword=detected_keyword)
            if any(self.keyword_matcher.check_blacklist(text) for text in keyword_texts):  # Global: never snipe
                out["result"] = "blacklisted"
                return out
            if not any(self.keyword_matcher.check_blacklist(text, matched_category) for text in keyword_texts):
                break
            skipped.append(matched_category)
        if any(says_ended(text, getattr(self.keyword_matcher, "end_words", DEFAULT_END_WORDS)) for text in keyword_texts):
            out["result"] = "ended"  # "lost forest (ended": the biome is over, nothing to join
            return out
        out["result"] = "snipe"
        return out

    async def uri_for_urls(self, urls):
        """(roblox uri, game id, the link used) for the first supported link, as sniping uses it."""
        url = None
        uri = None
        game_id = None
        
        for url in urls:
            result = URLExtractor.parse_private_server(url)
            if result:
                game_id, private_code = result
                uri = f"roblox://placeId={game_id}&linkCode={private_code}"
                break
            
            share_link = URLExtractor.parse_share_link(url)
            if share_link:
                share_code, share_type = share_link
                if share_type == "Server":
                    resolved_game_id, _ = await self.resolve_share_code(share_code)
                else:
                    resolved_game_id = None
                if resolved_game_id:
                    game_id = resolved_game_id
                uri = f"roblox://navigation/share_links?code={share_code}&type={share_type}"
                break
            
            result = URLExtractor.parse_joinrbx_public(url) if CONFIG_DATA["snipe_joinrbx_links"] else None
            if result:
                place_id, game_instance_id = result
                uri = f"roblox://experiences/start?placeId={place_id}&gameInstanceId={game_instance_id}"
                game_id = place_id
                break
            
            result = URLExtractor.parse_joinrbx_private(url) if CONFIG_DATA["snipe_joinrbx_links"] else None
            if result:
                place_id, link_code = result
                uri = f"roblox://placeId={place_id}&linkCode={link_code}"
                game_id = place_id
                break
            
            share_code = URLExtractor.parse_joinrbx_share(url) if CONFIG_DATA["snipe_joinrbx_links"] else None
            if share_code:
                uri = f"roblox://navigation/share_links?code={share_code}&type=Server"
                game_id = None
                break
            
            result = URLExtractor.parse_roseal(url) if CONFIG_DATA["snipe_roseal_links"] else None
            if result:
                place_id, game_instance_id = result
                uri = f"roblox://experiences/start?placeId={place_id}&gameInstanceId={game_instance_id}"
                game_id = place_id
                break

            result = URLExtractor.parse_fishstrap(url) if CONFIG_DATA["snipe_fishstrap_links"] else None
            if result:
                place_id, game_instance_id = result
                uri = f"roblox://experiences/start?placeId={place_id}&gameInstanceId={game_instance_id}"
                game_id = place_id
                break
            
            result = URLExtractor.parse_deeplink(url)
            if result:
                place_id, launch_data = result
                uri = f"roblox://placeId={place_id}"
                if launch_data:
                    uri += f"&launchData={launch_data}"
                game_id = place_id
                break
            
            ropro_code = URLExtractor.parse_ropro(url) if CONFIG_DATA["snipe_ropro_links"] else None
            if ropro_code and CONFIG_DATA.get("snipe_ropro_links", True):
                full_url = f"https://ropro.io/join/{ropro_code}" if 'ropro.io' in url else f"https://ro.pro/{ropro_code}"
                uri = await self.resolve_ropro_link(full_url)
                if uri:
                    game_id = self.extract_game_id_from_uri(uri)
                    break
        return uri, game_id, url

    async def process_server_link(self, content, embeds=None, discord_user_id=None, discord_channel_id=None, discord_server_id=None, discord_message_id=None, avatar_url=None, message=None):
        loop = asyncio.get_running_loop()
        if getattr(self, "_process_lock_loop", None) is not loop:  # each Start runs a new loop; a lock is tied to one
            self.process_lock, self._process_lock_loop = asyncio.Lock(), loop
        global sniper_paused
        async with self.process_lock:
            if self.is_processing or not sniper_active:
                return {"success": False, "matched_category": None}
            if getattr(self, "_pending_join", None) and not sniper_paused:
                logging.info("Skipping another snipe while the previous join waits for Roblox to leave its current game")
                return {"success": False, "matched_category": None}
            
            self.is_processing = True
            matched_category = None
            detected_keyword = None
            
            try:
                if not content and not embeds:
                    self.is_processing = False
                    return {"success": False, "matched_category": None}
                
                decision = self.classify_message(content, embeds)
                content = decision["content"]
                if sniper_paused:  # checked after reading it, so a snipe skipped while paused is in the log
                    if decision["result"] == "snipe":
                        logging.info(f"Skipping message {discord_message_id} ({decision['category']}): the sniper is "
                                     f"paused ({getattr(self, '_pause_reason', 'paused')}); not joined")
                    return {"success": False, "matched_category": None}
                logging.info(f"Processing message {discord_message_id} in channel {discord_channel_id}: {content}")
                if decision["result"] != "snipe":
                    self.is_processing = False
                    if decision["result"] == "blacklisted":
                        logging.info(f"Skipping message {discord_message_id} with blacklisted keywords")
                    elif decision["result"] == "ended":
                        logging.info(f"Skipping message {discord_message_id}: it says {decision['category']} has ended")
                    elif decision["result"] == "no_keyword":
                        logging.info(f"Skipping message {discord_message_id}: no keyword of a biome you snipe")
                    return {"success": False, "matched_category": None}
                urls, matched_category, detected_keyword = decision["urls"], decision["category"], decision["keyword"]

                uri, game_id, url = await self.uri_for_urls(urls)

                if not uri:
                    self.is_processing = False
                    logging.info(f"Skipping message {discord_message_id} ({matched_category}): its link can't be "
                                 "joined (unsupported, or that link type is off)")
                    return {"success": False, "matched_category": None}

                auto_join = CONFIG_DATA.get("auto_join_roblox", True)
                last = getattr(self, "_last_join", None)
                if (auto_join and last and last[0] == uri and time.time() - last[1] < self.SAME_SERVER_SECONDS
                        and self._still_in_that_server(await asyncio.get_running_loop().run_in_executor(executor, self._in_game_now), last)):
                    # e.g. the same server reposted as Radiant Forest: you're already there, leaving would only lose time
                    logging.info(f"Already in this server ({matched_category}); not rejoining")
                    self.notifier.notify("status", matched_category or "Snipe", "Already in this server \u00b7 not rejoined",
                                         biome=matched_category, icon=_biome_icon_path(matched_category) if matched_category else None)
                    self.is_processing = False
                    return {"success": False, "matched_category": matched_category}
                target_job = re.search(r"gameInstanceId=([0-9a-fA-F-]+)", uri)
                if (auto_join and target_job and target_job.group(1).lower()
                        == await asyncio.get_running_loop().run_in_executor(executor, self._current_job_id)):
                    # the link names a server and it's the one you're in (however you got there): stay
                    logging.info(f"Already in this server ({matched_category}); not rejoining")
                    self.notifier.notify("status", matched_category or "Snipe", "You're already in this server",
                                         biome=matched_category, icon=_biome_icon_path(matched_category) if matched_category else None)
                    self.is_processing = False
                    return {"success": False, "matched_category": matched_category}
                if sniper_paused or not sniper_active:  # paused or stopped while the link was being looked up
                    logging.info(f"Skipping message {discord_message_id} ({matched_category}): the sniper was "
                                 + (f"paused ({getattr(self, '_pause_reason', 'paused')})" if sniper_paused else "stopped")
                                 + " while its link was checked; not joined")
                    return {"success": False, "matched_category": matched_category}
                roblox_running = False
                loop = asyncio.get_event_loop()
                # Start joining first (on its own thread), then post and play the sound while it runs:
                # the post doesn't wait for Roblox at all.
                detected = time.time()
                snipe_key = f"snipe:{discord_message_id or detected}"
                biome_name = matched_category or "Snipe"
                # filled in by fast join, read by the join watcher; "card": the joining card, taken by the link
                # hand-off (Quick join, Test join and Rejoin start their own trace without one)
                trace = self._join_trace = {"detected": detected, "card": (snipe_key, biome_name)}
                joining = loop.run_in_executor(executor, self.launch_game, uri) if auto_join else None
                self.notifier.notify("snipe", biome_name, "Joining\u2026" if auto_join else "Auto join is off \u00b7 not joined",
                                     key=snipe_key, sticky=auto_join, biome=matched_category,
                                     icon=_biome_icon_path(matched_category) if matched_category else None)
                snipe_info = send_snipe_alert(matched_category, detected_keyword, join_url=url, original_text=content,
                                                message=message, embeds=embeds, guild_id=discord_server_id,
                                                channel_id=discord_channel_id, message_id=discord_message_id)
                if auto_join:
                    await joining

                    if (not trace.get("pending_until_exit") and CONFIG_DATA.get("minimize_other_windows", False)
                            and platform.system() == "Windows"):
                        # Bring Roblox in front of whatever you're using; nothing else is minimized.
                        threading.Thread(target=self._bring_roblox_to_front, daemon=True, name="RobloxFront").start()

                    roblox_running, _ = await self.is_roblox_running()
                    launcher = getattr(self, "selected_override_version", None) or {}
                    slow = CONFIG_DATA.get("override_protocol_enabled", False) and (
                        launcher.get("type") == "bootstrapper" or "strap" in str(launcher.get("path", "")).lower())
                    # Bloxstrap / Fishstrap / Froststrap check for updates before opening Roblox: give them 30 s, not 4.5 s
                    for _ in range(100 if slow else 15):
                        if roblox_running:
                            break
                        await asyncio.sleep(0.3)
                        roblox_running, _ = await self.is_roblox_running()

                    if trace.get("pending_until_exit"):
                        pending = {
                            "uri": uri, "key": snipe_key, "biome": biome_name, "info": snipe_info,
                            "trace": trace, "detected": detected,
                            "executable": trace.get("pending_executable"),
                            "log": trace.get("pending_log"),
                            "wait_for_exit": trace.get("pending_wait_for_exit", True),
                        }
                        self._pending_join = pending
                        waiting_text = ("Waiting for you to leave the current game · Roblox will stay open"
                                        if pending["wait_for_exit"] else "Waiting for Roblox to finish starting")
                        self.notifier.notify("snipe", biome_name,
                                             waiting_text,
                                             key=snipe_key, sticky=True, biome=matched_category,
                                             icon=_biome_icon_path(matched_category) if matched_category else None)
                        threading.Thread(target=self._wait_for_pending_join, args=(pending,), daemon=True,
                                         name="PendingFastJoin").start()
                        roblox_running = False
                    elif not roblox_running:
                        logging.error("Roblox process did not start (the snipe is still posted by the bot)")
                        self.notifier.finish(snipe_key, "error", biome_name, "Roblox didn't start")
                    elif trace.get("leave_failed"):
                        roblox_running = False  # still in your old game: no pause, no "joined"
                        self.notifier.finish(snipe_key, "error", biome_name, "Couldn't leave your game \u00b7 Rejoin it from History")
                    else:
                        self._last_join = (uri, time.time(), None)  # the join's log time is added once it's seen
                        logging.info(f"Successfully sniped {matched_category}, keyword: {detected_keyword}")
                        threading.Thread(target=self._watch_join, args=(detected, snipe_key, biome_name, snipe_info, trace),
                                         daemon=True, name="JoinWatch").start()
                else:
                    logging.info(f"Detected {matched_category}, keyword: {detected_keyword} (auto join off, not joining)")
                if isinstance(snipe_info, dict):
                    snipe_info["join_uri"] = uri  # Rejoin uses exactly what the snipe used
                    public = re.search(r"gameInstanceId=([0-9a-fA-F-]+)", uri or "")
                    if public:  # a public server: Discord may show a Join button for it (never for private links)
                        self.presence.public_jobs.add(public.group(1).lower())
                        try:  # the presence helper (separate process) reads this list
                            with open(PRESENCE_PUBLIC_FILE, "a", encoding="utf-8") as f:
                                f.write(public.group(1).lower() + "\n")
                        except OSError:
                            pass
                if isinstance(snipe_info, dict):  # for the History page
                    snipe_info["joined"] = bool(auto_join and roblox_running)
                    save_snipe_history()

                # Pausing only matters after actually joining; with auto join off keep watching for other biomes.
                if auto_join and roblox_running and CONFIG_DATA.get("auto_pause_sniper", True):
                    # Paused now, not when the UI gets to it: a snipe already queued behind this one must see it.
                    sniper_paused = True
                    self._pause_reason = f"after sniping {biome_name}"
                    self.run_on_ui(lambda: self.temporarily_pause_sniper(None, reason=f"after sniping {biome_name}"))
                
                return {"success": True, "matched_category": matched_category}
                
            except Exception as e:
                logging.error(f"Error in process_server_link: {e}")
                return {"success": False, "matched_category": None}
            finally:
                self.is_processing = False

    def _wait_for_pending_join(self, pending):
        """Wait for a verified exit from the current game, then hand off this target without killing Roblox."""
        global sniper_paused
        uri = pending["uri"]
        executable = pending.get("executable")
        log = Path(pending["log"]) if pending.get("log") else None
        trace = pending["trace"]
        dispatched, handoff_at = False, None

        def usable_launcher(players=()):
            candidate = executable
            if not candidate or not os.path.exists(candidate):
                try:
                    candidate = self.roblox_executable_for_client(players[0] if players else None)
                except Exception:
                    candidate = None
            return candidate if candidate and os.path.exists(candidate) else None

        try:
            while not getattr(self, "_really_quit", False):
                if not sniper_active:  # Stop sniping cancels the waiting join too
                    logging.info("Fast Join: sniping stopped; the waiting snipe is cancelled")
                    self.notifier.finish(pending["key"], "warning", pending["biome"], "Cancelled · sniping stopped")
                    return
                if sniper_paused:  # so does a pause: it would otherwise join whenever you left your game
                    logging.info(f"Fast Join: the sniper was paused ({getattr(self, '_pause_reason', 'paused')}); "
                                 "the waiting snipe is cancelled")
                    self.notifier.finish(pending["key"], "warning", pending["biome"], "Cancelled · sniper paused")
                    return
                if time.time() - pending["detected"] > self.SAME_SERVER_SECONDS:
                    # Even the longest biome is over by now: joining would land in a stale server, and while this
                    # waits every newer snipe is skipped.
                    logging.info("Fast Join: the waiting snipe expired (you stayed in your game)")
                    self.notifier.finish(pending["key"], "warning", pending["biome"],
                                         "Expired · you stayed in your game, so it wasn't joined")
                    return
                players = open_roblox_players()
                if not players:
                    launcher = usable_launcher()
                    if not launcher:
                        logging.error("Fast Join: Roblox exited, but the selected Roblox launcher is unavailable")
                        self.notifier.finish(pending["key"], "error", pending["biome"],
                                             "Roblox closed · selected launcher unavailable")
                        return
                    executable = launcher
                    start_as_user(roblox_uri_command(executable, uri))
                    dispatched = True
                    break

                current_log = roblox_log_of(players[0]) or log or latest_roblox_log()
                if current_log:
                    log = current_log
                    state = roblox_log_state(log)
                    if (state["ready"] or roblox_open_for(players[0], MainWindow.HOME_READY_SECONDS)) and not state["in_game"]:
                        launcher = usable_launcher(players)
                        if not launcher:
                            logging.error("Fast Join: Roblox is ready, but the selected launcher is unavailable")
                            self.notifier.finish(pending["key"], "error", pending["biome"],
                                                 "Roblox ready · selected launcher unavailable")
                            return
                        executable = launcher
                        left_at = state.get("left_at")
                        trace.pop("pending_until_exit", None)
                        trace["left"] = left_at if left_at else time.time()
                        handoff_at = time.time()
                        if CONFIG_DATA.get("minimize_other_windows", False):
                            threading.Thread(target=self._bring_roblox_to_front, daemon=True,
                                             name="PendingRobloxFront").start()
                        logging.info("Fast Join: Roblox left the previous game; sending the waiting snipe now")
                        send_link_to_open_roblox(executable, uri)
                        threading.Thread(target=self._check_fast_join,
                                         args=(log, handoff_at, executable, uri, left_at), daemon=True,
                                         name="PendingFastJoinCheck").start()
                        dispatched = True
                        break
                time.sleep(0.25)  # low-cost state polling; the log/process signals decide when to continue

            if not dispatched:
                return  # app is shutting down; don't leave a hook or process behind

            watch_started = time.time()
            trace["watch_started"] = watch_started
            self._last_join = (uri, pending["detected"], None)
            self.notifier.notify("snipe", pending["biome"], "Roblox is ready · joining the waiting snipe",
                                 key=pending["key"], sticky=True, biome=pending["biome"])
            if handoff_at:  # the link went to the open Roblox (a fresh start's 10-12 s would look like a queue)
                self._start_joining_card(trace, log, handoff_at)
            joined = self._watch_join(pending["detected"], pending["key"], pending["biome"], pending["info"], trace)
            if joined and CONFIG_DATA.get("auto_pause_sniper", True):
                sniper_paused = True  # now, before _pending_join is cleared and the next snipe can get through
                self._pause_reason = f"after sniping {pending['biome']}"
                self.run_on_ui(lambda: self.temporarily_pause_sniper(None, reason=f"after sniping {pending['biome']}"))
        except Exception as e:
            logging.error(f"Fast Join: waiting join failed ({type(e).__name__})")
            self.notifier.finish(pending["key"], "error", pending["biome"], "Waiting join failed · check Logs")
        finally:
            if getattr(self, "_pending_join", None) is pending:
                self._pending_join = None

    def create_redirect_deeplink(self, redirect_place_id, game_instance_id):
        return f"roblox://experiences/start?placeId={redirect_place_id}&gameInstanceId={game_instance_id}"

    def _bring_roblox_to_front(self, wait=15.0):
        """After a join: once Roblox has a window (a fresh start takes a few seconds), put it in front."""
        deadline = time.time() + wait
        while time.time() < deadline:
            if self._roblox_window():
                self.focus_roblox_window()
                return
            time.sleep(0.25)

    FAST_JOIN_FOCUS_SETTLE = 0.25  # a window that just came forward ignores the first keys
    LEAVE_SIGNS = ("leaveUGCGameInternal", "Client:Disconnect")  # the first is logged ~80 ms before the second
    SAME_SERVER_SECONDS = 15 * 60  # the longest biome (Radiant Forest) lasts 15 min
    FAST_JOIN_DELIVER_TIMEOUT = 5.0  # measured 1.7 - 2.6 s for the open Roblox to receive the link
    FAST_JOIN_ACCEPT_TIMEOUT = 1.5  # measured 0.26 s from receiving the link to starting the join
    # In a game with the link key known: no Esc -> L -> Enter, the link goes at once. Measured:
    # slower. Given a link in a running game Roblox first stops the game and waits two 2-second timeouts before it
    # joins (4.3 and 5.5 s after the snipe); after the menu leave it joins at once (2.4 s). Off until a faster
    # leave is found.
    # Off: a link sent during a game makes Roblox stop it the blocking way (3-4 s before the new join), so
    # instant leave joined in 4.3-5.5 s against 2.1-4.7 s with the menu keys.
    IN_GAME_LINK_FIRST = False  # True: always; False: never; "ab": alternate in-game snipes (live test)
    FAST_JOIN_JOIN_TIMEOUT = 8.0  # measured 0.9 - 4.1 s from receiving the link to the join request
    FAST_JOIN_RESENDS = 2  # a link Roblox really dropped (no join followed it) is sent again
    FAST_JOIN_TEARDOWN_TIMEOUT = 6.0  # measured 1.1 - 4.3 s from leaving to Roblox removing the old server
    # Measured 0.26 - 0.29 s from a taken link to the start of its join, but 0.69 s when Roblox finished leaving the old
    # server just after the link arrived: at 0.6 s that link was wrongly resent and the resend
    # restarted the join (4.8 s -> 9.0 s). A dropped link never starts a join, so waiting longer costs only real drops.
    FAST_JOIN_DROP_CHECK = 1.2
    FAST_JOIN_LOADING_SECONDS = 20.0  # measured: Sol's RNG finishes loading 5 - 9 s after the join
    # the timed keys did NOT leave on Sol's loading screen (both tries missed, 9 s snipe), so wait for the load.
    WAIT_FOR_SOLS_LOADING = True

    def fast_join(self, uri, players=None):
        """Join with the Roblox that's already open (no restart). Returns False to use the normal launch instead.
        players: launch_game's own open_roblox_players() from a moment ago (saves a process scan before Esc)."""
        players = open_roblox_players() if players is None else players
        if len(players) > 1:
            picked = self._multi_instance_fast_player(players)
            if picked is None:
                return False  # multi-instance: the chosen account's Roblox can't take the link directly
            players = [picked]  # fast-join the chosen account's Roblox and keep the others open
        elif not players:
            return False  # nothing open: the normal launch is already the fastest
        # Some multi-instance tools can't be seen, so the Roblox that missed a link is remembered by its pid too.
        if (getattr(self, "_handoff_missed", False)
                and (multi_instance_tool_running() or getattr(players[0], "pid", 0) == getattr(self, "_missed_pid", None))
                and self._direct_join(uri, players[0])):
            return True
        # Use the running client's own build for the helper and restart fallback. The registry handler may point
        # at standard Roblox while the open client came from Froststrap (or another bootstrapper/version).
        executable = self.roblox_executable_for_client(players[0])
        log = roblox_log_of(players[0]) or latest_roblox_log()  # the open Roblox's own log
        if not executable or not os.path.exists(executable) or log is None:
            return self._defer_join_until_roblox_ready(uri, executable, log, wait_for_exit=True,
                                                       reason="Roblox state could not be verified")
        state = roblox_log_state(log)
        if not state["ready"] and not roblox_open_for(players[0], self.HOME_READY_SECONDS):
            return self._defer_join_until_roblox_ready(uri, executable, log, wait_for_exit=False,
                                                       reason="Roblox is still starting")
        if state["sols_loading"] and not self.WAIT_FOR_SOLS_LOADING:
            logging.info("Fast Join: Sol's RNG is still loading; leaving through the menu now")
        elif state["sols_loading"]:
            # Old behaviour: wait for Sol's loading screen, but only as long as a load takes.
            # Without the cap a game that never logs its status line (a full-server queue, a slow load) kept the
            # snipe waiting for you to leave by hand.
            deadline = (state["joined_at"] or time.time()) + self.FAST_JOIN_LOADING_SECONDS
            while state["sols_loading"] and time.time() < deadline:
                time.sleep(0.25)
                state = roblox_log_state(log)
            if state["sols_loading"]:
                logging.info("Fast Join: Sol's RNG never said it finished loading; leaving the game anyway")
        started = time.time()
        INPUT_SHIELD.hold(InputShield.MAX_SECONDS)  # released as soon as Roblox has taken the link
        try:
            # Handing a link to the open Roblox doesn't start a new one, so skip the bootstrapper: Froststrap took
            # ~1 s to start before its helper even began and can't resolve the share link early.
            # Its copy of Roblox (same build as the open window) hands the link over directly.
            handoff = roblox_executable_of(players[0]) or executable
            self._players_before_join = {getattr(p, "pid", None) for p in players}
            open_pid = getattr(players[0], "pid", None)
            self._handoff_pid = open_pid  # the Roblox the link must reach with the app's own message (4.19.0)
            self._job_before_join = state.get("job_id")  # the server it's in now, for the log (and the after-join watch)
            # Roblox's record must name the open Roblox, or its helper hands the link to a Roblox that has closed
            # (and a new, cold Roblox starts). With one Roblox open the right entry is known.
            roblox_handoff_repair(handoff, open_pid)
            target = handoff_record_pid(handoff)
            several = multi_instance_tool_running()
            if (several and target is not None and open_pid is not None and target != open_pid
                    and not psutil.pid_exists(target)):  # a second Roblox can only start when several are allowed
                # Roblox would hand the link to another (often already closed) Roblox, not the open one: the link
                # would start a Roblox of its own (10-20 s) or be lost. Start straight into the server instead.
                logging.info(f"Fast Join: Roblox's hand-off record names a Roblox that has closed ({target}), not the open "
                             f"one ({open_pid}); starting Roblox straight into the server")
                self._handoff_missed = True
                INPUT_SHIELD.release()
                if self._direct_join(uri, players[0]):
                    return True
                INPUT_SHIELD.hold(InputShield.MAX_SECONDS)
            if (target is None and (HANDOFF_KEYS or getattr(self, "_handoff_missed", False)) and roblox_executable_of(players[0])
                    and roblox_open_for(players[0], HANDOFF_READY_SECONDS)):
                # The record worked for another Roblox this session, or a link already missed: this Roblox has none (a
                # multi-instance tool), so a helper would become a second, cold Roblox (seen: 16 s, two left open).
                logging.info(f"Fast Join: the open Roblox ({open_pid}) has no link hand-off record; starting Roblox "
                             "straight into the server")
                self._note_handoff_missed(open_pid)
                INPUT_SHIELD.release()
                if self._direct_join(uri, players[0]):
                    return True
                INPUT_SHIELD.hold(InputShield.MAX_SECONDS)
            if handoff != executable:
                logging.info(f"Fast Join: handing the link over with the open Roblox's copy ({roblox_source(handoff) or '?'}) "
                             f"instead of the selected one ({roblox_source(executable) or '?'})")
            return self._fast_join_steps(uri, handoff, log, state, started)
        except BaseException:
            INPUT_SHIELD.release()  # never leave the user's input held back after an error
            raise

    def _multi_instance_fast_player(self, players):
        """Several Roblox open: the one to fast-join (the snipe account's, else the logged-in one), but only when its
        link key is already learned and it isn't in a game that must be left with keys aimed at another window.
        None: use multi_instance_join (kill + restart) as before. Each snipe re-picks, so a stale window is never
        kept: _leave_hwnd is reset here every time."""
        targets = handoff_targets(players)
        player = targets[0] if targets else None
        pid = getattr(player, "pid", None)
        self._leave_hwnd = None  # reset before every join: press_leave_game_keys re-derives it below
        if player is None or pid is None:
            return None
        hwnd = self._window_of_pid(pid)
        if hwnd is None:
            return None
        self._leave_hwnd = hwnd  # leave keys, focus and checks aim at this Roblox, not the first window found
        if not roblox_handoff_ready(pid):
            logging.info("Fast Join: several Roblox are open; the snipe account's one hasn't had its link key "
                         "learned yet, so this snipe joins the usual multi-instance way")
            self._leave_hwnd = None
            return None
        logging.info(f"Fast Join: several Roblox are open; joining with the snipe account's one (pid {pid}) and "
                     "keeping the others")
        return player

    def _window_of_pid(self, pid):
        found = []

        def check(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "Roblox":
                try:
                    found_pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                    if found_pid == pid and psutil.Process(found_pid).name() == "RobloxPlayerBeta.exe":
                        found.append(hwnd)
                except (psutil.Error, OSError):
                    pass
        win32gui.EnumWindows(check, None)
        return found[0] if found else None

    def warn_multi_instance(self):
        """At Start sniping: a multi-instance tool can make snipes slow. Its stale hand-off record (pointing at a Roblox
        that has closed) can't be fixed by the app (only Roblox writes it; changing it would be editing Roblox's
        memory), so the user is told the one fix that works."""
        try:
            if not multi_instance_tool_running():
                return
            stale = [p for p in open_roblox_players()
                     if (lambda t: t is not None and t != p.pid and not psutil.pid_exists(t))(
                         handoff_record_pid(roblox_executable_of(p)))]
        except Exception as e:
            logging.warning(f"Couldn't check for a multi-instance tool ({type(e).__name__})")
            return
        if stale:
            logging.warning("Multi-instance tool running and Roblox's link hand-off points at a closed Roblox: snipes "
                            "will be slow until every Roblox is closed once")
            self.show_toast("Snipes will be slow right now",
                            "A multi-instance tool left Roblox's link hand-off broken. Close every Roblox once, then "
                            "open one again", kind="warning")
        else:
            logging.info("Multi-instance tool running; Roblox's link hand-off is fine")
            self.show_toast("Multi-instance tool detected",
                            "Snipes stay fast while you keep one Roblox open. Closing a Roblox while another is open "
                            "can make them slow", kind="status")

    def _note_handoff_missed(self, pid):
        """Links don't reach this Roblox: later snipes start directly, and the user is told the fix (once)."""
        self._missed_pid = pid
        if getattr(self, "_handoff_missed", False):
            return
        self._handoff_missed = True
        self.run_on_ui(lambda: self.show_toast(
            "Joins are slow with multi-instance", "Close your multi-instance tool and every Roblox, then open one "
            "Roblox. Snipes then join through it again, without starting a new one", kind="warning"))

    SECOND_ROBLOX_WAIT = 15  # seconds a helper that missed gets to show its window (a cold Roblox needs ~10)

    def _second_roblox_after_miss(self):
        """The Roblox a missed link opened, or None when its helper just quit."""
        before, end = getattr(self, "_players_before_join", set()), time.time() + self.SECOND_ROBLOX_WAIT
        while True:
            new = [p for p in open_roblox_players() if getattr(p, "pid", None) not in before]
            if new or not ROBLOX_LINK_HELPERS or time.time() >= end:
                return new[0] if new else None
            time.sleep(0.5)

    DIRECT_JOIN_WAIT = 90  # seconds the new Roblox gets to join before the old one is left alone

    def _direct_join(self, uri, old):
        """On a PC where the hand-off doesn't reach the open Roblox (a multi-instance tool), start a Roblox straight
        into the server (one-time ticket, as ROROROblox does) without leaving the game first, then close the old
        one once the new one is joining, so one Roblox is left, like a normal snipe. False: use the normal way."""
        started = time.time()
        try:
            direct = uri
            if "share_links" in uri:  # a share link has no server in it: ask Roblox for the direct link
                lookup = LINK_CHECKER.start(uri)
                if lookup:
                    lookup.done.wait(3)
                    direct = roblox_speed.direct_link(lookup.info) or ""
            login = roblox_speed.read_roblox_login()
            play = roblox_play_uri(login, direct) if login and direct else None
            if not play:
                logging.info("Direct join: this link can't be started directly; using the normal way")
                return False
            exe = roblox_executable_of(old) or self.find_roblox_executable()
            start_as_user([exe, play])
        except Exception as e:
            logging.warning(f"Direct join failed ({type(e).__name__}); using the normal way")
            return False
        logging.info(f"Direct join: started a Roblox straight into the server ({time.time() - started:.2f} s; the "
                     "hand-off doesn't reach the open Roblox on this PC)")
        self._note_join_way("direct start")
        threading.Thread(target=self._close_old_after_join, args=(old, started), daemon=True, name="DirectJoin").start()
        return True

    def _close_old_after_join(self, old, started, new_pid=None):
        """Close the old Roblox once the new one is joining. new_pid: only that one counts as the new one."""
        end = started + self.DIRECT_JOIN_WAIT
        while time.time() < end:
            for p in open_roblox_players():
                pid = getattr(p, "pid", None)
                if pid == getattr(old, "pid", None) or (new_pid is not None and pid != new_pid):
                    continue
                log = roblox_log_of(p)
                if log and wait_for_roblox_log(log, "! Joining game", started, 0):
                    logging.info(f"Direct join: the new Roblox is joining ({time.time() - started:.1f} s); closing the old one")
                    try:
                        old.terminate()
                    except Exception as e:
                        logging.warning(f"Direct join: couldn't close the old Roblox ({type(e).__name__})")
                    return
            time.sleep(0.5)
        logging.warning("Direct join: the new Roblox didn't join within 90 s; both are left open")

    def _note_join_way(self, way):
        """How this join was sped up, shown on its card ("Join request in 2.8 s · second Roblox · checked link")."""
        trace = getattr(self, "_join_trace", None)
        if isinstance(trace, dict) and way not in trace.setdefault("ways", []):
            trace["ways"].append(way)

    def _fast_uri(self, uri):
        """The direct server link when the login check answers within LINK_CHECK_WAIT, else the share link."""
        lookup = getattr(self, "_link_lookup", None)
        if lookup is None:
            return uri
        # Roblox spends ~2.9 s turning a share link into a server after it gets it; the app's own lookup
        # answers in ~0.25 s, so a short wait for it is worth it. Capped, so a slow answer costs at most this.
        lookup.done.wait(max(0.0, self.LINK_CHECK_WAIT - (time.time() - lookup.started)))
        direct = lookup.uri_now()
        if direct:
            self._note_join_way("checked link")
            logging.info(f"Link check: direct server link used ({time.time() - lookup.started:.2f} s after the snipe)")
            return direct
        logging.info("Link check: " + (f"Roblox says the link is {lookup.status() or 'unknown'}; joining anyway"
                                       if lookup.done.is_set() else "no answer yet; using the share link"))
        return uri

    LINK_CHECK_WAIT = 0.4  # longest the hand-off waits for the app's own link lookup
    HOME_READY_SECONDS = 15.0  # measured: a new Roblox takes links ~10 s after it starts

    def _defer_join_until_roblox_ready(self, uri, executable, log, wait_for_exit, reason):
        """Keep the current client alive and queue this target until Roblox can safely accept the next join."""
        trace = getattr(self, "_join_trace", None)
        if not isinstance(trace, dict):
            return False
        trace.update(pending_until_exit=True, pending_wait_for_exit=bool(wait_for_exit),
                     pending_executable=executable, pending_log=str(log) if log else None, pending_uri=uri)
        INPUT_SHIELD.release()
        logging.warning(f"Fast Join: {reason}; keeping Roblox open and waiting for it to leave the current game")
        return True

    def _game_state(self):
        """Log state of the open Roblox, or None (none open, or several: multi-instance)."""
        players = open_roblox_players()
        if len(players) == 1:
            log = roblox_log_of(players[0]) or latest_roblox_log()
            return roblox_log_state(log) if log else None
        return None

    def _in_game_now(self):
        """When the open Roblox joined the server it's in now (its log time), or None when it's not in a server."""
        try:
            state = self._game_state()
            return state["joined_at"] if state and state["in_game"] else None
        except Exception:
            return None

    def _current_job_id(self):
        """The id of the server the open Roblox is in (from its log), or None."""
        try:
            state = self._game_state()
            return state["job_id"] if state else None
        except Exception:
            return None

    @staticmethod
    def _still_in_that_server(joined_at, last):
        # In a server, and it's the one the snipe joined: a later join (you switched servers yourself) doesn't count.
        if not joined_at:
            return False
        return last[2] is None or abs(joined_at - last[2]) < 1.0

    LEAVE_TRY_SECONDS = 20.0  # keeps trying to leave for this long; Roblox is never closed for it
    LEAVE_CONFIRM_SECONDS = 4.0  # measured: Roblox leaves 1.1 - 2.7 s after Enter
    HANDOFF_WAIT_SECONDS = 2.0  # in a game: longest the link waits for Roblox's log to say it's leaving (measured 0.6-1.4 s)
    LOG_CLOCK_SLACK = 1.0  # Roblox's log lines are stamped up to ~0.5 s behind this PC's clock
    # Measured live: Roblox's menu fades in for ~0.9 s and an L at 0.4 s was missed; the prompt is up 0.16 s after L.
    MENU_OPEN_SECONDS = 0.55  # 0.7 s always worked, one L at 0.4 s was missed; the backup L covers a miss
    LEAVE_BACKUP_SECONDS = 0.15  # after Enter, how long Roblox gets to start leaving before the backup L
    PROMPT_OPEN_SECONDS = 0.2  # Enter after L (the prompt is up 0.16 s after L; Roblox left 0.13 s after Enter)
    # Timed keys again: one L at 0.7 s started the leave 0.77-0.81 s after Esc (3 of 3), while L tapped
    # every 50 ms from 0.15 s started it 1.04-1.08 s after Esc (5 of 5): taps during the menu's fade-in hold it up.
    LEAVE_TAP_KEYS = False  # tapped keys (see press_leave_game_keys) instead of the fixed waits above
    LEAVE_L_FIRST_SECONDS = 0.15  # first L this long after Esc (the menu used to get 0.7 s; an L at 0.4 s was once missed)
    LEAVE_L_EVERY_SECONDS = 0.05
    LEAVE_L_UNTIL_SECONDS = 1.2
    LEAVE_ENTER_FIRST_SECONDS = 0.12  # first Enter this long after the first L (the prompt came 0.16 s after L)
    LEAVE_ENTER_EVERY_SECONDS = 0.05
    LEAVE_ENTER_UNTIL_SECONDS = 0.6

    QUEUE_WATCH_SECONDS = 20 * 60

    def _log_queue_wait(self, log, accepted, first):
        """Roblox's queue ("Waiting for an available server", "position in line") isn't in its log, only the moment it
        finally joins: log how long the wait was, so a slow snipe shows it was the full server, not the app."""
        joined, end = None, time.time() + self.QUEUE_WATCH_SECONDS
        while time.time() < end:
            joined = wait_for_roblox_log(log, "! Joining game", accepted, 5)
            if joined or not sniper_active:
                break
        if not joined and not sniper_active:
            logging.info(f"Fast Join: sniping stopped after {time.time() - accepted:.0f} s in Roblox's queue; "
                         "join cancelled (no longer watched)")
            return
        if joined:
            logging.info(f"Fast Join: got into the server after waiting {joined - accepted:.0f} s in Roblox's queue "
                         f"(the server was full; {stage_seconds('joined', joined, first):.0f} s after the link was sent)")
        else:
            logging.info(f"Fast Join: not in the server after {self.QUEUE_WATCH_SECONDS // 60} min (still in Roblox's "
                         "queue, or the join was cancelled)")

    def _log_leave_timing(self, log, base):
        """One line with every step of the leave, in seconds after the link was sent: the app's key presses and
        Roblox's own events (no behaviour change; it shows how much of the menu wait is slack)."""
        try:
            keys = [(k, t) for k, t in self._leave_keys if t >= base - 2]
            events = roblox_leave_events(log, base - 2)
            if not keys and "leave" not in events:
                return  # joined from the home screen: nothing was left
            parts = [f"{k} {t - base:+.2f}" for k, t in keys]
            # the link's own steps can't come before it was sent: an earlier stamp is Roblox's clock lag (+0.00)
            parts += [f"{name} {(max(0.0, t - base) if name in ('link accepted', 'join') else t - base):+.2f}"
                      for name, t in sorted(events.items(), key=lambda kv: kv[1])]
            logging.info("Leave timing (s after the link was sent): " + " · ".join(parts))
        except Exception as e:
            logging.warning(f"Couldn't write the leave timing ({type(e).__name__})")

    def _log_snipe_timing(self, log, handed, received, joined, left_at=None):
        """One line per join: every stage in ms after the message was seen ("-": that stage didn't happen). All marks
        are wall-clock (time.time()) because Roblox's log stamps are; those can lag this PC's clock by up to ~0.5 s,
        so the link's own steps are shown no earlier than the hand-off (as in the Leave timing line)."""
        try:
            trace = getattr(self, "_join_trace", None)
            detected = trace.get("detected") if isinstance(trace, dict) else None
            if not detected:
                return
            lookup = getattr(self, "_link_lookup", None)
            if lookup is not None and lookup.started < detected - 1:
                lookup = None  # an earlier snipe's lookup
            keys = [t for k, t in self._leave_keys if k != "Front" and t >= detected]
            leaving = roblox_leave_events(log, detected - self.LOG_CLOCK_SLACK).get("leave") or left_at
            stages = (("lookup start", lookup and lookup.started), ("lookup done", lookup and lookup.finished),
                      ("first leave key", min(keys, default=None)), ("Roblox leaving", leaving),
                      ("link handed", handed), ("Roblox link received", received and max(received, handed)),
                      ("join request", joined and max(joined, handed)))
            logging.info("Snipe timing (ms after the message was seen): " + " · ".join(
                f"{name} {(t - detected) * 1000:.0f}" if t else f"{name} -" for name, t in stages))
        except Exception as e:
            logging.warning(f"Couldn't write the snipe timing ({type(e).__name__})")

    def _leave_game(self, log, started):
        self._leave_keys = []
        """Leaves through Roblox's own menu, in rounds of Esc -> L -> Enter with the measured menu timing, until
        Roblox's log says it left (or LEAVE_TRY_SECONDS). Works at any window size: it never looks at the screen.
        From the game one round leaves; with the menu or the prompt already open, or the chat box focused, the first
        round puts Roblox back in the game and the second leaves (Enter is never pressed into a focused chat box,
        because Esc comes first). Returns when it left, or None."""
        deadline = time.time() + self.LEAVE_TRY_SECONDS
        rounds = 0
        while time.time() < deadline:
            left_at = wait_for_roblox_log(log, self.LEAVE_SIGNS, started, 0)
            if left_at is not None:
                return left_at
            INPUT_SHIELD.hold(InputShield.MAX_SECONDS)  # keep your input held back while it keeps trying
            if not self.focus_roblox_window() or not self.press_leave_game_keys(log, started):
                time.sleep(0.1)
                continue
            rounds += 1
            left_at = wait_for_roblox_log(log, self.LEAVE_SIGNS, started,
                                          time.time() - started + self.LEAVE_CONFIRM_SECONDS)
            if left_at is not None:
                return left_at
            logging.info(f"Fast Join: not left after round {rounds} of Esc -> L -> Enter, trying again")
        logging.warning(f"Fast Join: Roblox didn't leave after {rounds} rounds in {self.LEAVE_TRY_SECONDS:.0f} s")
        return wait_for_roblox_log(log, self.LEAVE_SIGNS, started, 0)

    def _link_first_this_time(self):
        """True or False from IN_GAME_LINK_FIRST; "ab" alternates from one in-game snipe to the next (live test)."""
        if self.IN_GAME_LINK_FIRST != "ab":
            return bool(self.IN_GAME_LINK_FIRST)
        self._link_first_count = getattr(self, "_link_first_count", 0) + 1
        first = self._link_first_count % 2 == 1
        logging.info("Fast Join: link-first test, in-game snipe %d: this one uses %s", self._link_first_count,
                     "the link alone (instant leave)" if first else "the leave keys")
        return first

    def _fast_join_steps(self, uri, executable, log, state, started):
        # Leave at once, alongside the link lookup and the helper: Esc used to wait ~0.25 s for the link lookup
        # (Esc +0.55 s after the start). Roblox's link helper spends ~2-4 s starting up, longer than
        # leaving takes, so all of it runs at once. A link that arrives before Roblox has left is resent by
        # _check_fast_join.
        leaving = {}
        leaver = None
        if state["in_game"] and self._link_first_this_time() and roblox_handoff_ready(getattr(self, "_handoff_pid", None)):
            # No leave keys. Given a link while it's in a server, Roblox leaves and joins in one step (its log:
            # "receiving deeplink", then at once "leaveUGCGameInternal"; measured: 2.0 s from link to join).
            # The keys took ~1.3 s before the link could even go, and a link handed over during that leave once
            # made Roblox jump back to the server it had left. Only one link is sent, and only while nothing else
            # is going on: a second link in the middle of Roblox's own change once ended in a crash.
            logging.info("Fast Join: in a game, the key is known: the link goes at once and Roblox leaves by itself")
        elif state["in_game"] and state.get("sols_loading") and roblox_handoff_ready(getattr(self, "_handoff_pid", None)):
            # Sol's loading screen: the Esc menu doesn't open there, so the leave keys do nothing:
            # Roblox ignored them for 2 s and the slow helper had to go). The link works: Roblox stops loading and
            # leaves by itself (its log: "App NoReload receiving deeplink" -> "leaveUGCGameInternal"). Watched by
            # _after_join_check: if it ever lands back in the old server, the warning shows and no second link goes.
            logging.info("Fast Join: Sol's RNG is still loading (its Esc menu doesn't open there): the link goes at "
                         "once and Roblox stops loading by itself")
        elif state["in_game"]:
            # Roblox ignores links while you're in a server: leave to the home screen.
            leaver = threading.Thread(target=lambda: leaving.update(at=self._leave_game(log, started)), daemon=True)
            leaver.start()
        if os.path.basename(str(executable)).lower() == "robloxplayerbeta.exe":
            uri = self._fast_uri(uri)  # a bootstrapper (Froststrap...) reads links itself: it keeps the share link
        direct = True
        if leaver is not None and state["in_game"] and roblox_handoff_ready(getattr(self, "_handoff_pid", None)):
            # The app's own link message would reach Roblox at once, while it's still in the game: it has only ever
            # been given a link once its leave has begun (Roblox keeps a link that arrives during
            # its leave and joins as soon as the old game is gone; a second link meanwhile once ended in a crash).
            # So wait for its log to say it's leaving. The helper needs no such wait: it is slow enough on its own.
            if self._wait_old_server_closed(log, started) is None:
                logging.info("Fast Join: Roblox hasn't started leaving; handing the link over the usual way")
                direct = False
        handed_at = time.time()
        send_link_to_open_roblox(executable, uri, direct=direct)
        left_at = None
        if leaver is not None:
            leaver.join()
            left_at = leaving.get("at")
            if left_at is None and roblox_log_state(log)["in_game"]:
                # Do not replace the client on single-instance devices. Let the user leave it; the queued join
                # continues as soon as the log confirms the old game has ended.
                return self._defer_join_until_roblox_ready(uri, executable, log, wait_for_exit=True,
                                                           reason="Roblox did not leave after the retry window")
            if left_at is None:
                left_at = time.time()  # it did leave (the log just didn't say when): carry on
            logging.info(f"Fast Join: Roblox left the game {left_at - started:.2f} s after the start")
            self._trace("left", left_at)
        logging.info(f"Fast Join: sent the link to the open Roblox ({'while leaving the game, ' if state['in_game'] else ''}"
                     f"{(handed_at - started) * 1000:.0f} ms)")
        self._start_joining_card(getattr(self, "_join_trace", None), log, handed_at)
        threading.Thread(target=self._check_fast_join, args=(log, handed_at, executable, uri, left_at, state["in_game"]), daemon=True).start()
        return True

    # The link goes only once Roblox has closed its connection to the old server (the link
    # arrived 0.04-0.08 s before "Client:Disconnect"; Roblox joined by its teleport route from the old game, landed in
    # the server it had just left, and the second time crashed). Every join by that route went back to the
    # old server, no normal one did.
    OLD_SERVER_CLOSE_SECONDS = 2.5
    # with the link 0.012 s after that line Roblox still took its teleport route and went back (07:37:41);
    # at 0.025 s or more it joined the normal way (5 of 5). So the link waits this long after seeing the line.
    OLD_SERVER_CLOSE_MARGIN = 0.08

    def _wait_old_server_closed(self, log, started):
        """Time (Roblox's clock) of the old server's "Client:Disconnect" after the leave began, or None if Roblox
        didn't begin leaving in time. The link goes once this is seen: a link that reaches Roblox while the old
        server's connection is still open makes it join by its teleport route and land back in that server."""
        leaving = wait_for_roblox_log(log, self.LEAVE_SIGNS, started, self.HANDOFF_WAIT_SECONDS)
        if leaving is None:
            return None
        began = time.time()
        closed = wait_for_roblox_log(log, "Client:Disconnect", leaving - 0.001, self.OLD_SERVER_CLOSE_SECONDS)
        if closed is None:
            logging.warning(f"Fast Join: {self.OLD_SERVER_CLOSE_SECONDS:.1f} s after Roblox began leaving, its log "
                            "still doesn't say the old server's connection is closed; the link goes anyway")
            return leaving
        seen = time.time()
        time.sleep(self.OLD_SERVER_CLOSE_MARGIN)  # the line is logged at the start of the close, not its end
        logging.info(f"Fast Join: Roblox closed the old server's connection {closed - leaving:.2f} s after it began "
                     f"leaving; the link goes now ({(seen - began) * 1000:.0f} ms waited, "
                     f"{(time.time() - seen) * 1000:.0f} ms margin)")
        return closed

    AFTER_JOIN_WATCH_SECONDS = 4.0

    # Biome check after a join. Roblox's log names the current biome in the presence line Sol's RNG writes (no Bloxstrap needed)
    # ("[BloxstrapRPC] ... "largeImage":{"hoverText":"STARFALL""). It is written when the game updates that presence,
    # not on a timer: measured after 11 joins, the first one came 7.5-29.7 s after the join. The first such line
    # after the join is read, logged, and given to every callback in BIOME_RESULT_CALLBACKS as a dict:
    #   biome (Roblox's own text, e.g. "STARFALL", "SAND STORM", "NORMAL"), after (seconds after the join request),
    #   job (server id or None), timeout (True when no line came in time: biome is None then).
    # a stalled server (it accepted the join, then sent nothing for 2.5 min) made the biome line arrive
    # after this timeout, so the check gave up too early. Three minutes covers it.
    BIOME_LINE_SECONDS = 180.0
    BIOME_LINE = re.compile(r'"largeImage":\{"hoverText":"([^"]*)"')
    _biome_watchers = set()

    def _watch_biome(self, log, joined, job):
        """One watcher per join: the first biome line Roblox writes after `joined` (its clock)."""
        if IN_TESTS or log is None or joined is None:
            return

        def run():
            try:
                biome, at = self._first_biome_line(log, joined, self.BIOME_LINE_SECONDS)
                if biome is None:
                    stalled = wait_for_roblox_log(log, ("Connection accepted", "Replicator created"),
                                                  joined - self.LOG_CLOCK_SLACK, 0) is not None
                    logging.info(f"Biome check: no biome line from Roblox in {self.BIOME_LINE_SECONDS:.0f} s after "
                                 f"joining server {job or '?'} "
                                 + ("(the server is slow to send the game: it accepted the join but stalled)"
                                    if stalled else "(the game never wrote its biome line)"))
                else:
                    logging.info(f"Biome check: server {job or '?'} shows {biome} ({at - joined:.1f} s after the "
                                 "join request)")
                result = {"biome": biome, "after": None if at is None else round(at - joined, 1), "job": job,
                          "timeout": biome is None}
                for callback in list(BIOME_RESULT_CALLBACKS):
                    try:
                        callback(result)
                    except Exception as e:
                        logging.warning(f"Biome check: a callback failed ({type(e).__name__})")
            except Exception as e:
                logging.warning(f"Biome check: ended ({type(e).__name__})")
            finally:
                self._biome_watchers.discard(threading.current_thread())

        threading.Thread(target=run, daemon=True, name="biome-check").start()

    def _first_biome_line(self, log, joined, timeout):
        """(biome text, time on Roblox's clock) of the first presence line at or after `joined`, or (None, None).
        Reads only what Roblox writes from now on, so an older line can't be taken for this join's."""
        deadline = time.time() + timeout
        try:
            with open(log, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                pending = b""
                while time.time() < deadline:
                    pending += fh.read()
                    lines = pending.split(b"\n")
                    pending = lines.pop()  # a line Roblox is still writing
                    for raw in lines:
                        if b"BloxstrapRPC" not in raw:
                            continue
                        text = raw.decode("utf-8", "ignore")
                        found = self.BIOME_LINE.search(text)
                        if not found:
                            continue
                        at = _roblox_line_time(text)
                        if at is not None and at >= joined - 0.001:
                            return found.group(1), at
                    time.sleep(0.2)
        except OSError as e:
            logging.warning(f"Biome check: Roblox's log can't be read ({type(e).__name__})")
        return None, None

    def _watch_after_join(self, log, joined, job, before, executable=None, uri=None):
        """A few seconds after the join: does Roblox's log show another '! Joining game'? See _after_join_check."""
        self._watch_biome(log, joined, job)
        if IN_TESTS:  # the tests' log watcher always answers at once
            return
        try:
            self._after_join_check(log, joined, job, before, executable, uri, self.AFTER_JOIN_WATCH_SECONDS)
        except Exception as e:
            logging.debug(f"Fast Join: the after-join watch ended ({type(e).__name__})")

    def _after_join_check(self, log, joined, job, before, executable, uri, timeout):
        """Logs how Roblox joined, and recovers from a jump back.
        6 of 6 times Roblox joined a snipe's server by its teleport route ('doTeleport' in its
        log), it went back to the server it had left 0.1-1.4 s later; 0 of 5 normal joins did. Why Roblox picks that
        route isn't in its log, so the route and the old server's close time are logged to find out. A resend after a
        jump back is off (RESEND_AFTER_JUMP_BACK): it crashed Roblox."""
        teleport = wait_for_roblox_log(log, "doTeleport: url", joined - 2.0, 0)
        removed = wait_for_roblox_log(log, "NetworkClient:Remove", joined - 6.0, 0)
        logging.info("Fast Join: Roblox joined " + ("by its teleport route" if teleport else "the normal way")
                     + (f"; the old server's connection was removed {joined - removed:+.2f} s before the join"
                        if removed is not None and removed <= joined + 0.001 else "; the old server was still closing"))
        again = wait_for_roblox_log(log, "! Joining game", joined + 0.001, timeout)
        if not again:
            return False
        other = self._current_job_id()
        back = bool(other and other == before)
        logging.warning(f"Fast Join: {again - joined:.2f} s after joining server {job or '?'} Roblox changed "
                        f"servers again: {other or '?'}" + (" (the server it had left before this snipe)" if back else ""))
        if back and uri and executable and sniper_active and self.RESEND_AFTER_JUMP_BACK:
            logging.info("Fast Join: sending the snipe's link again to get out of the server Roblox went back to")
            send_link_to_open_roblox(executable, uri)
            return True
        return False

    # Off: both resends crashed Roblox 2-17 s later. A link sent while Roblox is still in the
    # middle of the jump back makes it stop the game the blocking way on top of the double server change.
    RESEND_AFTER_JUMP_BACK = False

    def _check_fast_join(self, log, handed_at, executable, uri, left_at=None, state_in_game=False):
        # Follows Roblox's log: link received -> join started -> join request. A dropped link is sent again;
        # missing confirmation never closes a live client.
        first, last_received = handed_at, 0.0
        by_helper = False  # the link already went by the helper after Roblox refused the app's own message
        try:
            for attempt in range(self.FAST_JOIN_RESENDS + 1):
                # Roblox stamps its lines up to ~0.5 s behind this PC's clock (a direct link was logged
                # 0.3 s "before" it was sent). The helper's 3-4 s start hid that; a direct one doesn't. Never before
                # the last line already taken, so a resent link is still told from the one before.
                received = wait_for_roblox_log(log, "receiving deeplink",
                                               max(handed_at - self.LOG_CLOCK_SLACK, last_received + 0.001),
                                               self.FAST_JOIN_DELIVER_TIMEOUT)
                if received is None and HANDOFF_STATE["last_way"] == "direct" and not by_helper:
                    # Roblox took the app's message but never logged the link (a Roblox update changed the hand-off?):
                    # this link still goes by the helper, and the key is learned again for the next snipe.
                    by_helper = True
                    roblox_handoff_failed()
                    logging.warning("Fast Join: Roblox didn't take the link from the app's own message; handing it "
                                    "over with the helper")
                    handed_at = time.time()
                    send_link_to_open_roblox(executable, uri, direct=False)
                    continue
                if received is None:
                    break  # the open Roblox isn't taking links at all
                last_received = received
                self._trace("received", received)
                if left_at is not None:
                    removed = wait_for_roblox_log(log, "NetworkClient:Remove", left_at, 0)
                    if removed is None or removed > received:
                        # The link came while Roblox was still removing the old server. Measured (Roblox
                        # 0.750, 5 of 5 snipes): Roblox keeps such a link and starts its join 0.4 - 0.7 s after the
                        # removal; an early resend (1.2 s after the link) made it leave the server it had just joined
                        # and join again (+2.5 s). So wait for the removal, then for the join; resend only if none.
                        removed = removed or wait_for_roblox_log(log, "NetworkClient:Remove", left_at,
                                                                 self.FAST_JOIN_TEARDOWN_TIMEOUT)
                        taken = wait_for_roblox_log(log, "launchUGCGame", received, self.FAST_JOIN_DROP_CHECK)
                        if taken is None:
                            if attempt == self.FAST_JOIN_RESENDS or (removed is None and attempt > 0):
                                break
                            handed_at = time.time()
                            send_link_to_open_roblox(executable, uri)
                            logging.info("Fast Join: the link arrived while Roblox was still leaving the old server, "
                                         "sent it again")
                            continue
                # in a game with no leave keys Roblox starts its own leave first: the join start comes ~0.3 s later
                accept_wait = self.FAST_JOIN_ACCEPT_TIMEOUT + (1.5 if left_at is None and state_in_game else 0)
                accepted = wait_for_roblox_log(log, "launchUGCGame", received, accept_wait)
                if accepted is None:
                    if attempt < self.FAST_JOIN_RESENDS:
                        logging.info("Fast Join: Roblox dropped the link, sending it again")
                        handed_at = time.time()
                        send_link_to_open_roblox(executable, uri)
                    continue
                INPUT_SHIELD.release()  # Roblox has the link: the user's input can't break it any more
                joined = wait_for_roblox_log(log, "! Joining game", accepted, self.FAST_JOIN_JOIN_TIMEOUT)
                if joined:
                    job, before = self._current_job_id(), getattr(self, "_job_before_join", None)
                    logging.info(f"Fast Join: link received after {stage_seconds('received', received, first):.2f} s, "
                                 f"join request after {stage_seconds('joined', joined, first):.2f} s"
                                 f"{f' ({attempt} resend)' if attempt else ''}; server {job or '?'}"
                                 + (f" (it left {before})" if before and before != job else ""))
                    self._log_leave_timing(log, first)
                    self._log_snipe_timing(log, first, received, joined, left_at)
                    # once, right after such a join Roblox changed servers again and landed in the one it had
                    # just left. Watched for a few seconds, so the log says when that happens and which servers.
                    threading.Thread(target=self._watch_after_join, args=(log, joined, job, before, executable, uri), daemon=True,
                                     name="AfterJoin").start()
                    return
                # Roblox took the link and is joining, just not in yet: a full server's queue ("Your position in
                # line") or a slow load. Restarting would throw away your place: leave it.
                logging.info("Fast Join: Roblox is joining the server but isn't in yet (full-server queue or slow "
                             "load); leaving it to finish")
                threading.Thread(target=self._log_queue_wait, args=(log, accepted, first), daemon=True,
                                 name="QueueWait").start()
                return
            # Missing log confirmation is not proof that Roblox failed: it may be on a queue/loading screen,
            # or the selected launcher may have handed the link to a different client log. Never kill a live
            # client for that uncertainty. Reopen only if Windows confirms every Roblox process has exited.
            try:
                roblox_alive = any(roblox_process_kind(name, path) for name, path in running_processes())
            except Exception:
                roblox_alive = True  # on a detection error, preserve the client
            if roblox_alive:
                logging.warning("Fast Join: join status wasn't confirmed; leaving Roblox open to finish")
                INPUT_SHIELD.release()  # nothing more is typed into Roblox
                try:
                    new = self._second_roblox_after_miss()
                except Exception:
                    new = None
                if new:  # the open Roblox never got the link: the helper started as a Roblox of its own
                    old = next((p for p in open_roblox_players()
                                if getattr(p, "pid", None) == getattr(self, "_handoff_pid", None)), None)
                    self._note_handoff_missed(getattr(self, "_handoff_pid", None))
                    logging.warning(f"Fast Join: the link opened a second Roblox ({roblox_source(roblox_executable_of(new)) or '?'}) "
                                    "instead of reaching the open one; that join is a full Roblox start (10-20 s). "
                                    "Usually another launcher or a multi-instance tool holds Roblox's one-copy rule. "
                                    "Next snipes start Roblox straight into the server and close the old one")
                    if old is not None:  # it left its game for this snipe: two open Roblox only slow the join
                        self._close_old_after_join(old, handed_at, getattr(new, "pid", None))
            else:
                logging.warning("Fast Join: Roblox exited before join confirmation; launching the selected target")
                start_as_user(roblox_uri_command(executable, uri))
        finally:
            INPUT_SHIELD.release()

    def multi_instance_join(self, uri, players):
        """Several Roblox open: replace only the one logged into the account chosen in the app, keep the others.

        A new Roblox opened next to others becomes its own window (that's how multi-instance works), so the link
        can't be handed to one of them; it starts a new Roblox, which logs into the chosen account."""
        global restart_roblox_on_next_snipe
        logged_in = self.get_current_roblox_account_from_storage()
        picked = self.snipe_account()  # the window picked on Accounts ("Snipe with"), else Roblox's own login
        chosen = picked or logged_in
        original_login = None
        if picked and picked != logged_in:
            # The new Roblox logs into Roblox's saved login: make that the picked account (the other open windows
            # are already logged in and keep their accounts).
            saved = ACCOUNTS_DIR / picked / "RobloxCookies.dat"
            try:
                if saved.exists() and ROBLOX_COOKIES_PATH.exists():
                    original_login = ROBLOX_COOKIES_PATH.read_bytes()  # put back once the new window is logged in
                    shutil.copy2(str(saved), str(ROBLOX_COOKIES_PATH))
                else:
                    logging.warning("Multi-instance: the picked account isn't saved on Accounts; joining with the logged-in one")
                    chosen = logged_in
            except OSError as e:
                logging.warning(f"Multi-instance: couldn't switch to the picked account ({type(e).__name__})")
                chosen = logged_in
        replaced = 0
        executable = self.roblox_executable_for_client()
        selected = []
        if chosen:
            for proc in players:
                log = roblox_log_of(proc)
                if log is not None and roblox_log_user_id(log) == chosen:
                    # Keep the selected account on the same Roblox build it was already using.
                    executable = self.roblox_executable_for_client(proc)
                    selected.append(proc)
        # Never mix: the new Roblox comes from the same place as the open ones (two from Bloxstrap, or two from
        # roblox.com), even if another version is chosen in Settings.
        sources = {roblox_source(roblox_executable_of(p)) for p in players} - {None}
        if len(sources) == 1 and roblox_source(executable) not in sources:
            same = next((roblox_executable_of(p) for p in (selected or players) if roblox_executable_of(p)), None)
            if same:
                logging.info(f"Multi-instance: the open Roblox are from {next(iter(sources))}; the new one is too")
                executable = same
        logging.info(f"Multi-instance: {len(players)} Roblox open from "
                     f"{', '.join(sorted(s or '?' for s in sources)) or '?'}; launching with {roblox_source(executable) or '?'}"
                     f" ({os.path.basename(str(executable or '?'))})")
        if not executable or not os.path.exists(executable):
            os.startfile(uri)
            return
        for proc in selected:
            try:
                proc.kill()
                replaced += 1
            except psutil.Error:
                pass
        restart_roblox_on_next_snipe = False
        start_as_user(roblox_uri_command(executable, uri))
        if original_login is not None:
            threading.Thread(target=self._restore_login_after, args=(original_login, chosen, {p.pid for p in players}),
                             daemon=True, name="RestoreRobloxLogin").start()
        others = len(players) - replaced
        logging.info(f"Multi-instance: joined with the chosen account ({'replaced its Roblox' if replaced else 'it had no Roblox open'}), "
                     f"left {others} other Roblox open")

    def _restore_login_after(self, original, user_id, old_pids, wait=60.0):
        """The picked account's Roblox has started: give Roblox back the login it had, so Roblox opened by hand
        later is still your usual account. Waits until the new window says it's logged in (or `wait` seconds)."""
        deadline = time.time() + wait
        while time.time() < deadline:
            new = [p for p in open_roblox_players() if getattr(p, "pid", None) not in old_pids]
            if any(roblox_log_user_id(roblox_log_of(p) or "") == user_id for p in new if roblox_log_of(p)):
                break
            time.sleep(1.0)
        time.sleep(3.0)  # let it finish reading the login
        try:
            ROBLOX_COOKIES_PATH.write_bytes(original)
            logging.info("Multi-instance: Roblox's usual login is back")
        except OSError as e:
            logging.warning(f"Multi-instance: couldn't put Roblox's usual login back ({type(e).__name__})")

    def restart_and_join(self, executable, uri):
        INPUT_SHIELD.release()  # nothing left to protect: Roblox starts fresh
        self._trace("fallback", True)
        self.kill_roblox_process()  # returns once the old Roblox has really exited
        start_as_user(roblox_uri_command(executable, uri))
        logging.info("Fast Join: Roblox restarted into the server")
        threading.Thread(target=self._ensure_roblox_started, args=(executable, uri), daemon=True,
                         name="RobloxStartCheck").start()
        return True

    def _ensure_roblox_started(self, executable, uri, wait=4.0):
        """Safety net for the restart: if no Roblox is running a few seconds after the launch, launch it once more."""
        deadline = time.time() + wait
        while time.time() < deadline:
            if open_roblox_players():
                return True
            time.sleep(0.25)
        logging.warning("Fast Join: Roblox didn't start after the restart, launching it again")
        try:
            start_as_user(roblox_uri_command(executable, uri))
        except OSError as e:
            logging.error(f"Couldn't launch Roblox again ({type(e).__name__})")
            return False
        return True

    _leave_hwnd = None  # the Roblox window the current join's keys must go to (multi-instance); None: first found

    def _roblox_window(self):
        hwnd = self._leave_hwnd
        if hwnd is not None:
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if (win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "Roblox"
                        and psutil.Process(pid).name() == "RobloxPlayerBeta.exe"):
                    return hwnd
            except (psutil.Error, OSError):
                pass
            self._leave_hwnd = None  # it closed: fall back to the first Roblox window
        found = []

        def check(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "Roblox":
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    if psutil.Process(pid).name() == "RobloxPlayerBeta.exe":
                        found.append(hwnd)
                except (psutil.Error, OSError):
                    pass
        win32gui.EnumWindows(check, None)
        return found[0] if found else None

    def _roblox_in_front(self, hwnd):
        # A minimized Roblox can still be reported as the front window: keys would go nowhere, so it doesn't count.
        return win32gui.GetForegroundWindow() == hwnd and not win32gui.IsIconic(hwnd)

    @staticmethod
    def _set_foreground(hwnd):
        """One try at putting Roblox in front, touching no other window and typing no key. Returns the step that
        worked, or None. Windows refuses for a moment while you're typing in another app (its focus lock), so
        three different ways are tried, each checked."""
        user32 = ctypes.windll.user32
        front = user32.GetForegroundWindow()
        front_thread = user32.GetWindowThreadProcessId(front, None) if front else 0
        own_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        # 1. join the front window's input queue for one call: Windows then lets us hand the focus over
        attached = bool(front_thread and front_thread != own_thread and user32.AttachThreadInput(own_thread, front_thread, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(own_thread, front_thread, False)
        if user32.GetForegroundWindow() == hwnd:
            return "attach"

        # 2. Windows lifts the lock for the app that sent the last input: a 0-pixel mouse move (no key, no click)
        class _MouseInput(ctypes.Structure):
            _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong),
                        ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_void_p)]

        class _Input(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong), ("mi", _MouseInput), ("pad", ctypes.c_byte * 8)]
        move = _Input(type=0, mi=_MouseInput(0, 0, 0, 0x0001, 0, None))  # INPUT_MOUSE, MOUSEEVENTF_MOVE
        user32.SendInput(1, ctypes.byref(move), ctypes.sizeof(_Input))
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() == hwnd:
            return "input"
        # 3. the task-switcher call (what Alt+Tab uses)
        user32.SwitchToThisWindow(hwnd, True)
        return "switch" if user32.GetForegroundWindow() == hwnd else None

    FOCUS_SETTLE_MIN = 0.05  # one or two of Roblox's frames after it has handled the switch

    def _settle_after_focus(self, hwnd):
        """Waits until Roblox has really taken the focus, instead of a fixed FAST_JOIN_FOCUS_SETTLE. A window that just
        came forward ignores keys until its own thread has handled the switch (WM_ACTIVATE / WM_SETFOCUS): an empty
        message sent with SendMessageTimeout returns once those are handled, then a couple of frames let the game read
        its input. Capped at FAST_JOIN_FOCUS_SETTLE, so it is never slower than before."""
        t0 = time.time()
        try:
            result = ctypes.c_size_t()
            ctypes.windll.user32.SendMessageTimeoutW(hwnd, 0x0000, 0, 0, 0x0002,  # WM_NULL, SMTO_ABORTIFHUNG
                                                     int(self.FAST_JOIN_FOCUS_SETTLE * 1000), ctypes.byref(result))
        except Exception:
            pass
        elapsed = time.time() - t0
        time.sleep(max(0.0, min(self.FOCUS_SETTLE_MIN, self.FAST_JOIN_FOCUS_SETTLE - elapsed)))
        if "_leave_keys" in self.__dict__:  # only during a leave (it resets the list)
            self._leave_keys.append(("Front", t0))  # data for the leave timing line: when Roblox came to the front

    FOCUS_TRY_SECONDS = 1.5  # the typing lock ends as soon as the input shield stops your keys (a few ms)

    def focus_roblox_window(self):
        hwnd = self._roblox_window()
        if not hwnd:
            return False
        if self._roblox_in_front(hwnd):
            return True
        deadline = time.time() + self.FOCUS_TRY_SECONDS
        tries = 0
        while time.time() < deadline:
            tries += 1
            try:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)  # only Roblox's own window, and only if minimized
                how = self._set_foreground(hwnd)
            except Exception as e:
                logging.warning(f"Fast Join: couldn't bring Roblox to the front ({type(e).__name__})")
                return False
            for _ in range(4):
                if self._roblox_in_front(hwnd):
                    if tries > 1 or how not in (None, "attach"):
                        logging.info(f"Fast Join: Roblox brought to the front ({how or 'late'}, try {tries})")
                    self._settle_after_focus(hwnd)
                    return True
                time.sleep(0.025)
        logging.warning(f"Fast Join: Windows didn't let Roblox come to the front ({tries} tries)")
        return False

    _leave_keys = []  # (key, time) of the last leave's presses, for the leave timing log line

    # Roblox is leaving (or has the link, which makes it leave by itself): any further key is a stray one.
    LEAVE_DONE_SIGNS = ("leaveUGCGameInternal", "Client:Disconnect", "App NoReload receiving deeplink")

    def press_leave_game_keys(self, log=None, since=None):
        # Esc -> L -> Enter, checking before every key that Roblox is still the front window,
        # so the keys never land in another app (an Enter in Discord would send a message).
        # With Roblox's log, it also stops as soon as Roblox starts leaving: measured, 8 of 10 leaves began
        # 0.04-0.31 s after Esc, and one retry round landed in the next server's join. The menu wait ends early then.
        hwnd = self._roblox_window()
        if not self.LEAVE_TAP_KEYS:
            # A backup L and Enter in the same round: an L that came before the menu had faded in is ignored, and
            # without it that cost the ~4 s wait for the next round. Extra keys are harmless (L does nothing with
            # the prompt up, Enter nothing in the menu), and none goes once Roblox's log says it's leaving.
            for key, pause in ((pynput_keyboard.Key.esc, self.MENU_OPEN_SECONDS), ("l", self.PROMPT_OPEN_SECONDS),
                               (pynput_keyboard.Key.enter, self.LEAVE_BACKUP_SECONDS), ("l", self.PROMPT_OPEN_SECONDS),
                               (pynput_keyboard.Key.enter, 0.0)):
                if not self._leave_key(key, log, since, pause):
                    return False
            return True
        # Tapped, not timed: the menu used to get a fixed 0.7 s and the prompt 0.3 s. Now L is tapped every
        # 50 ms from 0.15 s after Esc and Enter every 50 ms from 0.12 s after the first L, and it all stops the
        # moment Roblox's log says it's leaving: the leave starts at Roblox's real first moment, not an average.
        # Extra taps are harmless: L does nothing on the home screen or with the prompt up, Enter nothing in the menu.
        for key, name, first, every, until in ((pynput_keyboard.Key.esc, "Esc", 0.0, 0.0, 0.0), ("l", "L", self.LEAVE_L_FIRST_SECONDS,
                                                                               self.LEAVE_L_EVERY_SECONDS, self.LEAVE_L_UNTIL_SECONDS),
                                               (pynput_keyboard.Key.enter, "Enter", self.LEAVE_ENTER_FIRST_SECONDS,
                                                self.LEAVE_ENTER_EVERY_SECONDS, self.LEAVE_ENTER_UNTIL_SECONDS)):
            done, taps = self._leave_tap(key, name, hwnd, log, since, first, every, until)
            if done is False:
                return False
            if done:
                return True
            if taps > 1:
                self._leave_keys.append((f"{name} last", time.time()))
        self._log_leave_miss(hwnd, log)
        return True

    def _log_leave_miss(self, hwnd, log):
        """The taps are done and Roblox's log still doesn't say it's leaving (Roblox then took the
        link the slow way and crashed): one line with what was in front and what Roblox last wrote."""
        try:
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            front = user32.GetForegroundWindow()
            title = win32gui.GetWindowText(front) if front else ""
            try:
                _, front_pid = win32process.GetWindowThreadProcessId(front) if front else (0, 0)
                front_name = psutil.Process(front_pid).name() if front_pid else ""
            except (psutil.Error, OSError, ValueError):
                front_name = "?"
            state = (f"Roblox in front: {'yes' if front == hwnd else f'no ({title[:30]!r} / {front_name})'}, "
                     f"minimized: {'yes' if hwnd and win32gui.IsIconic(hwnd) else 'no'}, "
                     f"visible: {'yes' if hwnd and win32gui.IsWindowVisible(hwnd) else 'no'}")
            if hwnd:
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                state += f", size {right - left}x{bottom - top}"
            if log is not None and os.path.exists(log):
                with open(log, "rb") as fh:
                    fh.seek(max(0, os.path.getsize(log) - 60000))
                    lines = fh.read().decode("utf-8", "ignore").splitlines()[-80:]
                shown = []
                pattern = re.compile(r"\[((?:DF|F)Log::[\w:]+)\]\s*(.*)")
                for text in lines:
                    match = pattern.search(text)
                    if match and not re.search(r"http|ticket|token|cookie|security|auth", match.group(2), re.I):
                        shown.append(f"{match.group(1)} {match.group(2)[:60]}")
                state += "; Roblox's last lines: " + (" | ".join(shown[-5:]) if shown else "none read")
            logging.info(f"Fast Join: the leave keys didn't make Roblox leave ({state})")
        except Exception as e:
            logging.info(f"Fast Join: the leave keys didn't make Roblox leave (window state unreadable: {type(e).__name__})")

    def _leave_tap(self, key, name, hwnd, log, since, first, every, until):
        """(left already | True/False/None, taps): taps `key` from `first` on every `every` until `until` seconds
        after the first tap, checking Roblox's log and its window before each. False: Roblox isn't in front."""
        began, taps = time.time(), 0
        limit = 1 + int((until - first) / every) if every and until > first else 1  # taps at most, whatever the clock
        while taps < limit:
            if log is not None:
                if wait_for_roblox_log(log, self.LEAVE_DONE_SIGNS, since, first) is not None:
                    return True, taps
            elif first:
                time.sleep(first)
            if not hwnd or not self._roblox_in_front(hwnd):
                return False, taps
            taps += 1
            if taps == 1:
                self._leave_keys.append((name, time.time()))
            self.keyboard.press(key)
            self.keyboard.release(key)
            if not every or time.time() - began >= until:
                return None, taps
            first = every
        return None, taps  # the tap limit: Roblox didn't leave yet

    def _leave_key(self, key, log, since, pause):
        hwnd = self._roblox_window()
        if log is not None and wait_for_roblox_log(log, self.LEAVE_DONE_SIGNS, since, 0) is not None:
            return True
        if not hwnd or not self._roblox_in_front(hwnd):
            return False
        self._leave_keys.append(("Esc" if key == pynput_keyboard.Key.esc else "Enter" if key == pynput_keyboard.Key.enter
                                 else "L", time.time()))
        self.keyboard.press(key)
        self.keyboard.release(key)
        if pause and log is not None:
            if wait_for_roblox_log(log, self.LEAVE_DONE_SIGNS, since, pause) is not None:
                return True
        else:
            time.sleep(pause)
        return True

    def kill_roblox_process(self):
        logging.info("Killing Roblox process")
        try:
            if platform.system() == 'Windows':
                killed = []
                for proc in psutil.process_iter(['name', 'exe']):
                    # Other Microsoft Store apps also run as Windows10Universal.exe: only Roblox's is closed.
                    if roblox_process_kind(proc.info['name'], proc.info.get('exe')):
                        try:
                            proc.kill()
                            killed.append(proc)
                        except psutil.Error:
                            pass
                # Windows ends a process asynchronously. A Roblox started while the old one is still exiting hands
                # the link to it and quits, so nothing opens: wait until they are really gone (usually ~20-50 ms).
                if killed:
                    _, alive = psutil.wait_procs(killed, timeout=3)
                    if alive:
                        logging.warning(f"{len(alive)} Roblox process(es) still closing after 3 s")
            elif platform.system() == 'Darwin':
                subprocess.run(['pkill', '-f', 'RobloxPlayer'])
                subprocess.run(['pkill', '-f', 'Roblox'])
                subprocess.run(['killall', '-9', 'RobloxPlayer'], capture_output=True)
                subprocess.run(['killall', '-9', 'Roblox'], capture_output=True)
        except Exception as e:
            logging.error(f"Error killing Roblox process: {e}")
    
    def create_sidebar_btn(self, text, icon=None, svg=None, color="#e8739f", url=None):
        # Compact 32px nav row (icon + name); the sliding NavPill behind it marks the current page.
        btn = NavButton(text)
        if url:
            btn.clicked.connect(lambda: webbrowser.open(url))
        return btn

    def hex_to_rgba(self, hex_color):
        hex_color = hex_color.lstrip('#')

        if len(hex_color) == 3:
            hex_color = ''.join([c*2 for c in hex_color])

        if len(hex_color) == 6:
            r = int(hex_color[0:2], 16)
            g = int(hex_color[2:4], 16)
            b = int(hex_color[4:6], 16)
            a = 1.0
        elif len(hex_color) == 8:
            r = int(hex_color[0:2], 16)
            g = int(hex_color[2:4], 16)
            b = int(hex_color[4:6], 16)
            a = int(hex_color[6:8], 16) / 255.0
        else:
            raise ValueError("Invalid hexadecimal color string. Must be 6 or 8 digits.")

        return (r, g, b, a)
    
    def create_sniper_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(30, 30, 30, 30)
        scroll_layout.setSpacing(20)

        base_cat_frame = GradientFrame()
        base_cat_frame.setStyleSheet("border-radius: 12px;")
        base_cat_layout = QVBoxLayout(base_cat_frame)
        base_cat_layout.setContentsMargins(20, 20, 20, 20)

        base_cat_title = SectionHeader("Base Categories")
        base_cat_layout.addWidget(base_cat_title)

        def add_checkbox_row(label_text, checkbox, duration_input=None):
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(3)
            row_layout.addWidget(checkbox)
            label = QLabel(label_text)
            label.setStyleSheet("font-size: 16px; color: #e0e0e0; margin-left: 4px;")
            row_layout.addWidget(label)
            row_layout.addStretch()
            
            if duration_input:
                duration_label = QLabel("Pause:")
                duration_label.setStyleSheet("font-size: 14px; color: #e0e0e0; margin-right: 8px;")
                row_layout.addWidget(duration_label)
                
                duration_input.setFixedWidth(70)
                duration_input.setFixedHeight(30)
                duration_input.setStyleSheet("""
                    QLineEdit {
                        background-color: #2d2d2d;
                        color: #e0e0e0;
                        border: 1px solid #444;
                        border-radius: 4px;
                        padding: 4px 8px;
                        font-size: 12px;
                    }
                """)
                duration_input.setValidator(QIntValidator(1, 9999))
                row_layout.addWidget(duration_input)
                
                seconds_label = QLabel("sec")
                seconds_label.setStyleSheet("font-size: 12px; color: #888888; margin-left: 4px;")
                row_layout.addWidget(seconds_label)
            
            return row_widget

        self.glitch_cb = QCheckBox()
        self.glitch_cb.setChecked(CONFIG_DATA["glitchsniping"])
        self.glitch_duration = QLineEdit()
        self.glitch_duration.setText(str(CONFIG_DATA.get("pause_duration_glitched", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Glitch Sniping", self.glitch_cb, self.glitch_duration))

        self.dream_cb = QCheckBox()
        self.dream_cb.setChecked(CONFIG_DATA["dreamsniping"])
        self.dream_duration = QLineEdit()
        self.dream_duration.setText(str(CONFIG_DATA.get("pause_duration_dreamspace", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Dreamspace Sniping", self.dream_cb, self.dream_duration))

        self.cyber_cb = QCheckBox()
        self.cyber_cb.setChecked(CONFIG_DATA["cybersniping"])
        self.cyber_duration = QLineEdit()
        self.cyber_duration.setText(str(CONFIG_DATA.get("pause_duration_cyberspace", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Cyberspace Sniping", self.cyber_cb, self.cyber_duration))

        self.singularity_cb = QCheckBox()
        self.singularity_cb.setChecked(CONFIG_DATA["singularitysniping"])
        self.singularity_duration = QLineEdit()
        self.singularity_duration.setText(str(CONFIG_DATA.get("pause_duration_singularity", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Singularity Sniping", self.singularity_cb, self.singularity_duration))

        self.jester_cb = QCheckBox()
        self.jester_cb.setChecked(CONFIG_DATA["jestersniping"])
        self.jester_duration = QLineEdit()
        self.jester_duration.setText(str(CONFIG_DATA.get("pause_duration_jester", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Jester Sniping", self.jester_cb, self.jester_duration))

        self.void_cb = QCheckBox()
        self.void_cb.setChecked(CONFIG_DATA["voidcoinsniping"])
        self.void_duration = QLineEdit()
        self.void_duration.setText(str(CONFIG_DATA.get("pause_duration_void_coin", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Void Coin Sniping", self.void_cb, self.void_duration))

        self.rin_cb = QCheckBox()
        self.rin_cb.setChecked(CONFIG_DATA.get("rinsniping", False))
        self.rin_duration = QLineEdit()
        self.rin_duration.setText(str(CONFIG_DATA.get("pause_duration_rin", 120)))
        base_cat_layout.addWidget(add_checkbox_row("Rin Sniping", self.rin_cb, self.rin_duration))

        scroll_layout.addWidget(base_cat_frame)

        custom_categories = []
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, 'r') as f:
                    keywords_data = json.load(f)
                    custom_categories = keywords_data.get("custom_categories", [])
            except:
                pass

        self.custom_category_durations = {}

        if custom_categories:
            custom_cat_frame = GradientFrame()
            custom_cat_frame.setStyleSheet("border-radius: 12px;")
            custom_cat_frame.setObjectName("custom_cat_frame")
            custom_cat_layout = QVBoxLayout(custom_cat_frame)
            custom_cat_layout.setContentsMargins(20, 20, 20, 20)

            custom_cat_title = SectionHeader("Custom Categories")
            custom_cat_layout.addWidget(custom_cat_title)

            custom_cat_label = QLabel("Loading...")
            custom_cat_label.setStyleSheet("font-size: 14px; color: #e0e0e0;")
            custom_cat_layout.addWidget(custom_cat_label)

            self.custom_category_checkboxes = {}

            scroll_layout.addWidget(custom_cat_frame)

        advanced_frame = GradientFrame()
        advanced_frame.setStyleSheet("border-radius: 12px;")
        advanced_layout = QVBoxLayout(advanced_frame)
        advanced_layout.setContentsMargins(20, 20, 20, 20)

        advanced_title = SectionHeader("Advanced Settings")
        advanced_layout.addWidget(advanced_title)

        self.auto_join_roblox_cb = QCheckBox()
        self.auto_join_roblox_cb.setChecked(CONFIG_DATA.get("auto_join_roblox", True))
        advanced_layout.addWidget(add_checkbox_row("Auto Join Snipe", self.auto_join_roblox_cb))

        auto_join_label = QLabel("On: joins the server when a snipe is detected (using the close/leave/minimize/auto pause settings below).\nOff: never opens Roblox, only sends the Snipe Webhook so you can join from its link.\n(If no Snipe Webhook is set, a toast notification is shown instead.)")
        auto_join_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        advanced_layout.addWidget(auto_join_label)

        self.auto_pick_roblox_cb = QCheckBox()
        self.auto_pick_roblox_cb.setChecked(CONFIG_DATA.get("auto_pick_roblox_version", True))
        advanced_layout.addWidget(add_checkbox_row("Auto-Pick Roblox Version From the Open Roblox", self.auto_pick_roblox_cb))

        auto_pick_label = QLabel("If the Microsoft Store Roblox is the only Roblox open, snipes join with it.\nOtherwise (Roblox Player open, or no Roblox open) the normal Roblox Player is used.")
        auto_pick_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        advanced_layout.addWidget(auto_pick_label)

        self.minimize_other_windows_cb = QCheckBox()
        self.minimize_other_windows_cb.setChecked(CONFIG_DATA["minimize_other_windows"])
        advanced_layout.addWidget(add_checkbox_row("Bring Roblox to the Front on Snipe", self.minimize_other_windows_cb))
        self.roblox_login_links_cb = QCheckBox()
        self.roblox_login_links_cb.setChecked(CONFIG_DATA.get("roblox_login_links", True))

        self.auto_pause_sniper_cb = QCheckBox()
        self.auto_pause_sniper_cb.setChecked(CONFIG_DATA["auto_pause_sniper"])
        self.auto_resume_cb = QCheckBox()
        self.auto_resume_cb.setChecked(CONFIG_DATA.get("auto_resume_after_snipe", True))
        advanced_layout.addWidget(add_checkbox_row("Auto Pause Sniper Upon Snipe", self.auto_pause_sniper_cb))

        pause_duration_label = QLabel("This setting will automatically pause the sniper for the configured length of the sniped category\nabove when you snipe.")
        pause_duration_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        advanced_layout.addWidget(pause_duration_label)

        self.ignore_messages_that_respond_cb = QCheckBox()
        self.ignore_messages_that_respond_cb.setChecked(CONFIG_DATA["ignore_messages_that_respond"])
        advanced_layout.addWidget(add_checkbox_row("Ignore Messages that are Responding to Other Messages", self.ignore_messages_that_respond_cb))

        scroll_layout.addWidget(advanced_frame)

        custom_links_frame = GradientFrame()
        custom_links_frame.setStyleSheet("border-radius: 12px;")
        custom_links_layout = QVBoxLayout(custom_links_frame)
        custom_links_layout.setContentsMargins(20, 20, 20, 20)

        custom_links_title = SectionHeader("Custom Link Sniping")
        custom_links_layout.addWidget(custom_links_title)

        self.snipe_ropro_links_cb = QCheckBox()
        self.snipe_ropro_links_cb.setChecked(CONFIG_DATA["snipe_ropro_links"])
        custom_links_layout.addWidget(add_checkbox_row("Snipe RoPro Links", self.snipe_ropro_links_cb))

        snipe_ropro_links_label = QLabel("This setting will make it so you will still join servers even if the user who sent the message\nsends a RoPro (ro.pro / ropro.io) link instead of a roblox.com link.")
        snipe_ropro_links_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        custom_links_layout.addWidget(snipe_ropro_links_label)

        self.snipe_joinrbx_links_cb = QCheckBox()
        self.snipe_joinrbx_links_cb.setChecked(CONFIG_DATA["snipe_joinrbx_links"])
        custom_links_layout.addWidget(add_checkbox_row("Snipe JoinRBX Links", self.snipe_joinrbx_links_cb))

        snipe_joinrbx_links_label = QLabel("This setting will make it so you will still join servers even if the user who sent the message\nsends a JoinRBX (join-rbx.vexsys.site) link instead of a roblox.com link.")
        snipe_joinrbx_links_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        custom_links_layout.addWidget(snipe_joinrbx_links_label)

        self.snipe_roseal_links_cb = QCheckBox()
        self.snipe_roseal_links_cb.setChecked(CONFIG_DATA["snipe_roseal_links"])
        custom_links_layout.addWidget(add_checkbox_row("Snipe RoSeal Links", self.snipe_roseal_links_cb))

        snipe_roseal_links_label = QLabel("This setting will make it so you will still join servers even if the user who sent the message\nsends a RoSeal (roseal.live) link instead of a roblox.com link.")
        snipe_roseal_links_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        custom_links_layout.addWidget(snipe_roseal_links_label)

        self.snipe_fishstrap_links_cb = QCheckBox()
        self.snipe_fishstrap_links_cb.setChecked(CONFIG_DATA["snipe_fishstrap_links"])
        custom_links_layout.addWidget(add_checkbox_row("Snipe FishStrap links", self.snipe_fishstrap_links_cb))

        snipe_fishstrap_links_label = QLabel("This setting will make it so you will still join servers even if the user who sent the message\nsends a FishStrap (fishstrap.app) link instead of a roblox.com link.")
        snipe_fishstrap_links_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-top: 5px;")
        custom_links_layout.addWidget(snipe_fishstrap_links_label)

        scroll_layout.addWidget(custom_links_frame)

        if platform.system() == "Windows":
            advanced_protocol_frame = GradientFrame()
            advanced_protocol_frame.setStyleSheet("border-radius: 12px;")
            adv_layout = QVBoxLayout(advanced_protocol_frame)
            adv_layout.setContentsMargins(20, 20, 20, 20)

            override_protocol_label = SectionHeader("Protocol Override (Will only override roblox://)")
            adv_layout.addWidget(override_protocol_label)

            version_selection_layout = QHBoxLayout()
            version_selection_layout.setSpacing(15)
            
            version_label = QLabel("Selected Version:")
            version_label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
            version_selection_layout.addWidget(version_label)
            
            self.override_version_label = QLabel("No version selected")
            self.override_version_label.setStyleSheet("font-size: 14px; color: #888888; background-color: #2d2d2d; border: 1px solid #444; border-radius: 6px; padding: 8px 12px;")
            self.override_version_label.setMinimumHeight(50)
            self.override_version_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            version_selection_layout.addWidget(self.override_version_label)
            
            self.select_override_btn = QPushButton("Select Version")
            self.select_override_btn.setFixedSize(170, 40)
            if CONFIG_DATA["gradient_theme"] == True:
                self.select_override_btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8739f, stop:1 #b04e86);
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 13px;
                    }
                    QPushButton:hover {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f28db3, stop:1 #c25e96);
                    }
                    QPushButton:disabled {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9e5675, stop:1 #943f72);
                    }
                """)
            else:
                self.select_override_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #e8739f;
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 13px;
                    }
                    QPushButton:hover {
                        background-color: #f28db3;
                    }
                    QPushButton:disabled {
                        background-color: #9e5675;
                    }
                """)
            self.select_override_btn.clicked.connect(self.select_override_version)
            version_selection_layout.addWidget(self.select_override_btn)
            
            adv_layout.addLayout(version_selection_layout)

            self.not_supported_note_label = QLabel("Note: The newest Microsoft Store version of Roblox (Name is \"Roblox - Windows\") is not supported.")
            self.not_supported_note_label.setStyleSheet("font-size: 12px; color: #888888; margin-top: 8px; margin-bottom: 0px;")
            self.not_supported_note_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            adv_layout.addWidget(self.not_supported_note_label)

            self.protocol_status_label = QLabel("")  # empty (hidden) in the normal state: the field already says it
            self.protocol_status_label.setStyleSheet("font-size: 13px; color: #ff5555; font-weight: 500; margin-top: 8px; margin-bottom: 12px;")
            self.protocol_status_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            adv_layout.addWidget(self.protocol_status_label)

            protocol_buttons_layout = QHBoxLayout()
            protocol_buttons_layout.setSpacing(10)
            
            self.override_btn = QPushButton("Override Protocol")
            self.override_btn.setFixedHeight(40)
            if CONFIG_DATA["gradient_theme"] == True:
                self.override_btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8739f, stop:1 #b04e86);
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 14px;
                    }
                    QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f28db3, stop:1 #c25e96);
                    }
                    QPushButton:disabled {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9e5675, stop:1 #943f72);
                    }
                """)
            else:
                self.override_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #e8739f;
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 14px;
                    }
                    QPushButton:hover {
                        background-color: #f28db3;
                    }
                    QPushButton:disabled {
                        background-color: #9e5675;
                    }
                """)
            self.override_btn.clicked.connect(self.override_roblox_protocol)
            protocol_buttons_layout.addWidget(self.override_btn, 1)
            
            self.restore_btn = QPushButton("Restore Protocol")
            self.restore_btn.setFixedHeight(40)
            if CONFIG_DATA["gradient_theme"] == True:
                self.restore_btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #e8739f, stop:1 #b04e86);
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 14px;
                    }
                    QPushButton:hover {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f28db3, stop:1 #c25e96);
                    }
                    QPushButton:disabled {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9e5675, stop:1 #943f72);
                    }
                """)
            else:
                self.restore_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #e8739f;
                        color: white;
                        border-radius: 6px;
                        font-weight: 600;
                        font-size: 14px;
                    }
                    QPushButton:hover {
                        background-color: #f28db3;
                    }
                    QPushButton:disabled {
                        background-color: #9e5675;
                    }
                """)
            self.restore_btn.clicked.connect(self.restore_roblox_protocol)
            protocol_buttons_layout.addWidget(self.restore_btn, 1)
            
            adv_layout.addLayout(protocol_buttons_layout)

            scroll_layout.addWidget(advanced_protocol_frame)

        credentials_frame = GradientFrame()
        credentials_frame.setStyleSheet("border-radius: 12px;")
        credentials_layout = QVBoxLayout(credentials_frame)
        credentials_layout.setContentsMargins(20, 20, 20, 20)

        credentials_title = SectionHeader("Credentials")
        credentials_layout.addWidget(credentials_title)

        token_layout = QHBoxLayout()
        token_layout.setSpacing(15)

        token_star = ClickableLabel("★", "https://github.com/phuc05569/terva/blob/main/USER_GUIDE.md")
        token_star.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        token_star.setToolTip("The Discord Token is a required input. Click the star to learn how to get your Discord Token.")
        token_layout.addWidget(token_star)

        token_label = QLabel("Discord Token:")
        token_label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        token_layout.addWidget(token_label)

        token_input_widget = QWidget()
        token_input_layout = QHBoxLayout(token_input_widget)
        token_input_layout.setContentsMargins(0, 0, 0, 0)
        token_input_layout.setSpacing(0)

        self.token_input = QLineEdit()
        self.token_input.setText(CONFIG_DATA["token"])
        self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_input.setPlaceholderText("Enter your Discord token")
        self.token_input.setStyleSheet("""
            QLineEdit {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-top-left-radius: 6px;
                border-bottom-left-radius: 6px;
                border-top-right-radius: 0px;
                border-bottom-right-radius: 0px;
                padding: 8px 12px;
                font-size: 14px;
                border-right: none;
            }
        """)
        self.token_input.setFixedHeight(50)
        token_input_layout.addWidget(self.token_input)

        self.token_eye_btn = QPushButton()
        self.token_eye_btn.setFixedSize(50, 50)
        self.token_eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.token_eye_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #444;
                border-top-left-radius: 0px;
                border-bottom-left-radius: 0px;
                border-top-right-radius: 6px;
                border-bottom-right-radius: 6px;
                border-left: none;
            }
            QPushButton:hover {
                background-color: #3d3d3d;
            }
        """)

        self.token_eye_svg = QSvgWidget(self.token_eye_btn)
        self.token_eye_svg.load(QByteArray(ink_svg(EYE_CLOSED_SVG)))
        self.token_eye_svg.setFixedSize(20, 20)
        self.token_eye_svg.setProperty("_ds", True)  # re-tinted on theme changes
        self.token_eye_svg.restyle = lambda: self.token_eye_svg.load(QByteArray(ink_svg(
            EYE_OPEN_SVG if self.token_input.echoMode() == QLineEdit.EchoMode.Normal else EYE_CLOSED_SVG)))
        self.token_eye_svg.move(15, 15)
        self.token_eye_svg.setStyleSheet("background: transparent;")

        self.token_eye_btn.clicked.connect(self.toggle_token_visibility)
        token_input_layout.addWidget(self.token_eye_btn)

        token_layout.addWidget(token_input_widget)
        credentials_layout.addLayout(token_layout)

        scroll_layout.addWidget(credentials_frame)

        status_frame = GradientFrame()
        status_frame.setStyleSheet("border-radius: 12px;")
        status_layout = QVBoxLayout(status_frame)
        status_layout.setContentsMargins(20, 20, 20, 20)

        status_title = SectionHeader("Sniper Status")
        status_layout.addWidget(status_title)
        
        # One primary run button (Start while idle, red Stop while running) with the state pill beside it.
        run_row = QHBoxLayout()
        run_row.setSpacing(14)
        self.start_btn = RunButton()
        self.start_btn.setFixedHeight(50)
        self.start_btn.setText("Start Sniping")
        self.status_label = StatusPill()
        self.status_label.setText("Status: Stopped")
        self.status_label.setStyleSheet("font-size: 14px; color: #ff5555;")
        self.status_label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        run_row.addWidget(self.start_btn, 1)
        run_row.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        status_layout.addLayout(run_row)

        self.save_btn = QPushButton("Save Settings")
        self.save_btn.setFixedHeight(42)
        self.save_btn.setStyleSheet(SECONDARY_BUTTON_CSS)
        self.save_btn.clicked.connect(self.save_settings_btn)
        status_layout.addWidget(self.save_btn)

        scroll_layout.addWidget(status_frame)
        scroll_layout.addStretch()

        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)
        return tab

    def toggle_token_visibility(self):
        if self.token_input.echoMode() == QLineEdit.EchoMode.Password:
            self.token_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.token_eye_svg.load(QByteArray(ink_svg(EYE_OPEN_SVG)))
        else:
            self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.token_eye_svg.load(QByteArray(ink_svg(EYE_CLOSED_SVG)))
        self.token_input.setCursorPosition(0)

    def select_override_version(self):
        if platform.system() != 'Windows':
            QMessageBox.warning(self, "Unsupported Platform", "Roblox version selection is only available on Windows.")
            return
        
        dialog = RobloxVersionDialog(self, allow_custom=CONFIG_DATA["advanced_mode"])
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected_version = dialog.get_selected_version()
            if selected_version:
                self.selected_override_version = selected_version
                self.override_version_label.setText(selected_version["name"])
                # applied now and kept applied from here on (see keep_protocol_override)
                CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=selected_version["path"],
                                   roblox_version_picked=True, override_protocol_type=selected_version["type"],
                                   override_protocol_version=selected_version.get("version", ""))
                save_settings()
                if keep_protocol_override() == "missing":
                    QMessageBox.warning(self, "Roblox version", "That Roblox version couldn't be applied. Try another one.")
                self.update_protocol_status()

    def override_roblox_protocol(self):
        if not hasattr(self, 'selected_override_version') or not self.selected_override_version:
            QMessageBox.warning(self, "No Version Selected", "Please select a Roblox version first.")
            return
        
        success = override_roblox_protocol(
            self.selected_override_version["path"], 
            self.selected_override_version["type"],
            self.selected_override_version["version"]
        )
        
        if success:
            QMessageBox.information(self, "Success", "Roblox protocol overridden successfully!")
            self.update_protocol_status()
        else:
            QMessageBox.warning(self, "Error", "Failed to override Roblox protocol. Please try running as administrator.")

    def restore_roblox_protocol(self):
        selected = getattr(self, "selected_override_version", None)
        if selected and selected.get("type") == "store" and not is_roblox_protocol_overridden():
            CONFIG_DATA.update(override_protocol_enabled=False, override_protocol_path="", override_protocol_type="",
                               override_protocol_version="")
            self.selected_override_version = None
            self.override_version_label.setText("No version selected")
            save_settings()
            self.update_protocol_status()
            return

        success = restore_roblox_protocol()
        
        if success:
            # turned off: it stays off (nothing re-applies it) until a version is chosen again
            CONFIG_DATA.update(override_protocol_enabled=False, override_protocol_path="", override_protocol_type="",
                               override_protocol_version="")
            self.selected_override_version = None
            self.override_version_label.setText("No version selected")
            save_settings()
            QMessageBox.information(self, "Roblox version", "roblox:// links are back to Roblox's own setting.")
            self.update_protocol_status()
        else:
            QMessageBox.warning(self, "Error", "Failed to restore Roblox protocol. Please try running as administrator.")

    def update_protocol_status(self):
        if platform.system() != 'Windows':
            self.protocol_status_label.setText("Windows only feature")
            self.protocol_status_label.show()
            self.select_override_btn.setEnabled(False)
            self.override_btn.setEnabled(False)
            self.restore_btn.setEnabled(False)
            return
        
        is_overridden = is_roblox_protocol_overridden()
        has_selected_version = hasattr(self, 'selected_override_version') and self.selected_override_version is not None

        if has_selected_version and self.selected_override_version.get("type") == "store":
            self.protocol_status_label.setText("Store app is activated directly for snipes; the Windows protocol handler is unchanged")
            self.protocol_status_label.show()
            self.protocol_status_label.setStyleSheet("font-size: 13px; color: #4CAF50; font-weight: 500; padding: 8px 0px;")
            self.override_btn.setEnabled(False)
            self.restore_btn.setEnabled(True)
            self.select_override_btn.setEnabled(True)
            return
        
        if is_overridden:
            target = get_roblox_protocol_target()
            if target and has_selected_version:
                current_path = self.selected_override_version["path"].lower().replace('"', '')
                target_path = target.lower().replace('"', '')
                if current_path in target_path:
                    self.protocol_status_label.setText("✓ Roblox protocol overridden and matches selected version")
                    self.protocol_status_label.setStyleSheet("font-size: 13px; color: #4CAF50; font-weight: 500; padding: 8px 0px;")
                    self.override_btn.setEnabled(False)
                else:
                    self.protocol_status_label.setText("⚠ Roblox protocol overridden but points to different version")
                    self.protocol_status_label.setStyleSheet("font-size: 13px; color: #FF9800; font-weight: 500; padding: 8px 0px;")
                    self.override_btn.setEnabled(True)
            else:
                self.protocol_status_label.setText("✓ Roblox protocol overridden")
                self.protocol_status_label.setStyleSheet("font-size: 13px; color: #4CAF50; font-weight: 500; padding: 8px 0px;")
                self.override_btn.setEnabled(has_selected_version)
            
            self.restore_btn.setEnabled(True)
        else:
            # nothing chosen = the normal Roblox: not an error, so no red text (the field already says "No version")
            self.protocol_status_label.setText("Chosen, not applied yet" if has_selected_version else "")
            self.protocol_status_label.setStyleSheet("font-size: 13px; color: #FF9800; font-weight: 500; padding: 8px 0px;")
            self.override_btn.setEnabled(has_selected_version)
            self.restore_btn.setEnabled(False)
        self.protocol_status_label.setVisible(bool(self.protocol_status_label.text()))
        
        self.select_override_btn.setEnabled(True)
    
    def save_settings_btn(self):
        self.save_settings()
        QMessageBox.information(self, "Success", "Settings saved successfully!")

    def _on_transparency_changed(self, value):
        CONFIG_DATA["ui_transparency"] = value
        self.transparency_value.setText(f"{value}%")
        self.bg_widget.update()  # the frosted panels follow the slider live (cheap)
        if not self.transparency_slider.isSliderDown():  # keyboard / click on the track: apply now
            self._apply_transparency()

    def _on_blur_changed(self, value):
        CONFIG_DATA["ui_blur"] = int(value)
        self.blur_value.setText(f"{value}%")
        self.bg_widget.update()  # instant: the blur levels are ready, the slider only mixes them
        if not self.blur_slider.isSliderDown():
            save_settings()

    def _apply_transparency(self):
        save_settings()  # the panels and cards already follow live (they draw themselves); nothing heavy to redo

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray_icon = QSystemTrayIcon(QIcon(APP_LOGO), self)
        self.tray_icon.setToolTip(self.windowTitle())
        menu = QMenu(self)
        self.tray_status = menu.addAction("Stopped")
        self.tray_status.setEnabled(False)
        menu.addSeparator()
        self.tray_toggle = menu.addAction("Start sniping", self.toggle_sniping)
        self.tray_dnd = menu.addAction("Do Not Disturb", lambda: self.set_dnd(self.tray_dnd.isChecked()))
        self.tray_dnd.setCheckable(True)
        self.tray_dnd.setChecked(bool(CONFIG_DATA.get("dnd")))
        menu.addSeparator()
        menu.addAction("Open", self.restore_from_tray)
        menu.addAction("Quit", self.quit_app)
        menu.aboutToShow.connect(self._refresh_tray)
        self.tray_icon.setContextMenu(menu)
        self._tray_icons = {}
        self._tray_timer = QTimer(self)  # the icon colour follows the state (cheap: only repaints on change)
        self._tray_timer.timeout.connect(self._refresh_tray)
        self._tray_timer.start(1000)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()
        # Hidden in the tray, closing a popup must not quit the app; closeEvent quits explicitly instead.
        QApplication.instance().setQuitOnLastWindowClosed(False)

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_from_tray()

    def minimize_to_tray(self):
        if not getattr(self, "tray_icon", None):
            self.showMinimized()
            return
        self.hide()
        if not getattr(self, "_tray_hint_shown", False):
            self._tray_hint_shown = True
            self.show_toast("Still running in the tray", "Click the tray icon to open the app")  # own notification, silent

    def restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_font_changed(self, *_):
        CONFIG_DATA["ui_font_family"] = self.font_combo.currentFont().family()
        CONFIG_DATA["ui_font_size"] = int(self.font_size_combo.currentText().split()[0])
        refresh_ui_fonts()

    def _setup_autosave(self):
        # Save shortly after any setting changes, so there is no need to press Save Settings.
        # shortcut: only widgets that exist now are hooked; custom-category checkboxes added later still need Save Settings.
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(700)
        self._autosave_timer.timeout.connect(self.save_settings)
        for tab in (self.sniper_tab, self.settings_tab, self.settings_page):
            for w in tab.findChildren(QCheckBox):
                w.toggled.connect(self._autosave_timer.start)
            for w in tab.findChildren(QLineEdit):
                w.textEdited.connect(self._autosave_timer.start)
            for w in tab.findChildren(QComboBox):  # includes the font list
                w.currentIndexChanged.connect(self._autosave_timer.start)
            for w in tab.findChildren(QSlider):
                w.valueChanged.connect(self._autosave_timer.start)

    def connect_snipe_bot(self):
        SNIPE_BOT.start(builtin_bot_token(), BUILTIN_CHANNEL_ID)

    def send_test_webhook(self):
        if not SNIPE_BOT.is_ready():
            QMessageBox.warning(self, "Snipe Bot", "The bot isn't online yet. Enter the bot token and channel ID, then click Connect Bot.")
            return
        ping = None
        self.webhook_test_btn.setEnabled(False)
        self.webhook_test_btn.setText("Sending...")
        # A sample Singularity snipe with test buttons, so you see exactly what real snipes look like.
        embed = build_snipe_embed("Singularity", "singularity",
                                  join_url="https://www.roblox.com/share?code=TEST&type=Server",
                                  original_text="TEST MESSAGE - not a real server",
                                  author_name="Snipe Bot Test", message_id="0")
        SNIPE_BOT.post(embed, image_path=_biome_icon_path("Singularity"), vote_snipe_id="test", ping=ping,
                       label="Test message",
                       on_sent=lambda message_id, error: self.webhook_test_result_signal.emit(bool(message_id), error or ""))

    def _on_webhook_test_result(self, ok, reason):
        self.webhook_test_btn.setEnabled(True)
        self.webhook_test_btn.setText("Send test message")
        if ok:
            QMessageBox.information(self, "Snipe Bot", "Test message sent. Check your channel, and try clicking a button.")
        else:
            QMessageBox.warning(self, "Snipe Bot", f"Test message failed: {reason}\n\nCheck the channel ID and that the bot can see and post in that channel.")

    def create_accounts_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)
        
        frame = GradientFrame()
        frame.setStyleSheet("border-radius: 12px;")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        
        title = SectionHeader("Account Management")
        frame_layout.addWidget(title)

        if platform.system() != "Windows":
            unsupported_label = QLabel("Account management features are only available on Windows.")
            unsupported_label.setStyleSheet("font-size: 14px; color: #ff5555; margin-bottom: 15px;")
            frame_layout.addWidget(unsupported_label)
            return tab
        
        desc = QLabel("Save and switch between different Roblox accounts. The sniper will patch your Roblox cookies to switch accounts. This feature does not violate the Roblox TOS and will not get you banned. With several Roblox open, pick the one that takes the snipes under Open Roblox windows.")
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #a0a0a0; margin-bottom: 20px;")
        frame_layout.addWidget(desc)
        
        self.pending_restart_label = QLabel("")
        self.pending_restart_label.setStyleSheet("font-size: 12px; color: #ff9800; background-color: rgba(255, 152, 0, 0.1); border-radius: 6px; padding: 8px; margin-bottom: 15px;")
        self.pending_restart_label.hide()
        frame_layout.addWidget(self.pending_restart_label)
        
        current_frame = QGroupBox("Current Roblox account")
        current_frame.setStyleSheet("""
            QGroupBox {
                font-size: 16px;
                font-weight: bold;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        current_layout = QHBoxLayout(current_frame)
        current_layout.setContentsMargins(20, 15, 20, 15)
        current_layout.setSpacing(15)
        
        self.current_headshot_label = QLabel()
        self.current_headshot_label.setFixedSize(40, 40)
        self.current_headshot_label.setStyleSheet("background-color: #3a3a3a; border-radius: 10px;")
        current_layout.addWidget(self.current_headshot_label)
        
        self.current_account_label = QLabel("Loading...")
        self.current_account_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.current_account_label.setStyleSheet("font-size: 16px; color: #e0e0e0; background-color: rgba(45, 45, 45, 80); padding: 8px; border-radius: 6px;")
        current_layout.addWidget(self.current_account_label)
        
        self.current_account_status_label = QLabel("")
        self.current_account_status_label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        self.current_account_status_label.setStyleSheet("font-size: 12px; color: #888888; background-color: rgba(45, 45, 45, 80); padding: 8px; border-radius: 6px;")
        current_layout.addWidget(self.current_account_status_label)
        
        self.detect_current_btn = QPushButton("Refresh")
        self.detect_current_btn.setFixedSize(100, 32)
        self.detect_current_btn.setStyleSheet("""
            QPushButton {
                background-color: #e8739f;
                color: white;
                border-radius: 6px;
                font-weight: 500;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
        """)
        self.detect_current_btn.clicked.connect(self.refresh_current_account_display)
        current_layout.addWidget(self.detect_current_btn)
        
        frame_layout.addWidget(current_frame)
        
        accounts_group = QGroupBox("Saved accounts")
        accounts_group.setStyleSheet("""
            QGroupBox {
                font-size: 16px;
                font-weight: bold;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        accounts_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        accounts_layout = QVBoxLayout(accounts_group)
        
        # Create scroll area for the table
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        
        # Create container widget for the table
        table_container = QWidget()
        table_container_layout = QVBoxLayout(table_container)
        table_container_layout.setContentsMargins(0, 0, 0, 0)
        table_container_layout.setSpacing(0)
        
        self.accounts_table = QTableWidget()
        self.accounts_table.setColumnCount(4)
        self.accounts_table.setHorizontalHeaderLabels(["Account", "User ID", "", ""])
        self.accounts_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.accounts_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.accounts_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.accounts_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.accounts_table.setColumnWidth(2, 100)
        self.accounts_table.setColumnWidth(3, 60)
        self.accounts_table.verticalHeader().setVisible(False)
        self.accounts_table.setShowGrid(False)
        self.accounts_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.accounts_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.accounts_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.accounts_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.accounts_table.setStyleSheet("""
            QTableWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
            }
            QHeaderView {
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
                font-size: 12px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTableWidget::item {
                padding: 8px;
                border-bottom: 1px solid #3a3a3a;
                border-right: none;
                color: white;
            }
            QTableWidget::item:selected {
                background-color: #e8739f;
                color: white;
            }
        """)
        self.accounts_table.itemSelectionChanged.connect(self.on_account_selected)
        
        table_container_layout.addWidget(self.accounts_table)
        scroll_area.setWidget(table_container)
        accounts_layout.addWidget(scroll_area)
        
        table_btn_layout = QHBoxLayout()
        table_btn_layout.setSpacing(10)
        table_btn_layout.setContentsMargins(0, 10, 0, 0)
        
        self.add_account_btn = QPushButton("+ Save Current Account")
        self.add_account_btn.setFixedHeight(40)  # same height as the Switch button
        self.add_account_btn.setFixedWidth(240)
        if CONFIG_DATA["gradient_theme"]:
            self.add_account_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 500;
                    font-size: 13px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.add_account_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    font-weight: 500;
                    font-size: 13px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        self.add_account_btn.clicked.connect(self.add_current_account)
        table_btn_layout.addWidget(self.add_account_btn)
        
        table_btn_layout.addStretch()
        
        self.switch_account_btn = QPushButton("Switch to Selected Account")
        self.switch_account_btn.setFixedHeight(40)
        self.switch_account_btn.setFixedWidth(300)
        self.switch_account_btn.setEnabled(False)
        if CONFIG_DATA["gradient_theme"]:
            self.switch_account_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 600;
                    font-size: 14px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QPushButton:disabled {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #9e5675, stop:1 #943f72);
                }
            """)
        else:
            self.switch_account_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    font-weight: 600;
                    font-size: 14px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
                QPushButton:disabled {
                    background-color: #9e5675;
                }
            """)
        self.switch_account_btn.clicked.connect(self.switch_to_selected_account)
        table_btn_layout.addWidget(self.switch_account_btn)
        
        accounts_layout.addLayout(table_btn_layout)
        frame_layout.addWidget(accounts_group)
        
        layout.addWidget(frame)
        
        self.load_saved_accounts_table()
        self.refresh_current_account_display()
        
        return tab

    def load_saved_accounts_table(self):
        self.accounts_table.setRowCount(0)
        self.accounts_table.verticalHeader().setDefaultSectionSize(50)
        if ACCOUNTS_DIR.exists():
            account_list = []
            for account_dir in ACCOUNTS_DIR.iterdir():
                if account_dir.is_dir():
                    cookies_file = account_dir / "RobloxCookies.dat"
                    if cookies_file.exists():
                        data_file = account_dir / "data.json"
                        if data_file.exists():
                            with open(data_file, 'r', encoding='utf-8') as f:
                                data = json.load(f)
                                account_list.append({
                                    "user_id": account_dir.name,
                                    "username": data.get("username", "Unknown"),
                                    "display_name": data.get("display_name", ""),
                                    "headshot_path": str(account_dir / "headshot.png") if (account_dir / "headshot.png").exists() else "",
                                    "data": data
                                })
            
            if account_list:
                self.accounts_table.setRowCount(len(account_list))
                current_id = self.get_current_roblox_account_from_storage()
                for row, account in enumerate(account_list):
                    container_widget = QWidget()
                    container_layout = QHBoxLayout(container_widget)
                    container_layout.setContentsMargins(5, 5, 5, 5)
                    container_layout.setSpacing(10)
                    
                    if account.get("headshot_path") and os.path.exists(account["headshot_path"]):
                        pixmap = QPixmap(account["headshot_path"])
                        if not pixmap.isNull():
                            rounded = QPixmap(24, 24)
                            rounded.fill(Qt.GlobalColor.transparent)
                            painter = QPainter(rounded)
                            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                            path = QPainterPath()
                            path.addRoundedRect(0, 0, 24, 24, 6, 6)
                            painter.setClipPath(path)
                            scaled = pixmap.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(0, 0, scaled)
                            painter.setPen(QPen(QColor(255, 255, 255, 128), 1))
                            painter.setBrush(Qt.BrushStyle.NoBrush)
                            painter.drawRoundedRect(QRectF(0.5, 0.5, 23, 23), 6, 6)
                            painter.end()
                            
                            headshot_label = QLabel()
                            headshot_label.setPixmap(rounded)
                            headshot_label.setFixedSize(24, 24)
                            headshot_label.setStyleSheet("background-color: transparent;")
                            container_layout.addWidget(headshot_label)
                        else:
                            placeholder = QLabel()
                            placeholder.setFixedSize(24, 24)
                            placeholder.setStyleSheet("background-color: #3a3a3a; border-radius: 12px;")
                            container_layout.addWidget(placeholder)
                    else:
                        placeholder = QLabel()
                        placeholder.setFixedSize(24, 24)
                        placeholder.setStyleSheet("background-color: #3a3a3a; border-radius: 12px;")
                        container_layout.addWidget(placeholder)
                    
                    display_text = f"{account['display_name']} (@{account['username']})" if account['display_name'] else account['username']
                    name_label = QLabel(display_text)
                    name_label.setStyleSheet("font-size: 14px; color: #ffffff; background-color: transparent;")
                    container_layout.addWidget(name_label)
                    container_layout.addStretch()
                    
                    if account["user_id"] == current_id:
                        name_label.setStyleSheet("color: #ffffff; font-size: 14px; background-color: transparent;")
                    
                    container_widget.setAutoFillBackground(False)
                    self.accounts_table.setCellWidget(row, 0, container_widget)
                    
                    id_item = QTableWidgetItem(account["user_id"])
                    if account["user_id"] == current_id:
                        id_item.setForeground(QColor(255, 255, 255))
                    self.accounts_table.setItem(row, 1, id_item)
                    
                    profile_btn = QPushButton("Profile")
                    profile_btn.setFixedSize(90, 32)
                    profile_btn.setStyleSheet("""
                        QPushButton {
                            background-color: #e8739f;
                            color: white;
                            border-radius: 6px;
                            font-weight: 500;
                            font-size: 12px;
                        }
                        QPushButton:hover {
                            background-color: #f28db3;
                        }
                    """)
                    profile_btn.clicked.connect(lambda checked, uid=account["user_id"]: webbrowser.open(f"https://www.roblox.com/users/{uid}/profile"))
                    self.accounts_table.setCellWidget(row, 2, profile_btn)
                    
                    remove_btn = QPushButton()
                    remove_btn.setFixedSize(32, 32)
                    remove_btn.setStyleSheet("""
                        QPushButton {
                            background-color: #ff5555;
                            border-radius: 6px;
                            border: none;
                        }
                        QPushButton:hover {
                            background-color: #ff8888;
                        }
                    """)
                    remove_svg = QSvgWidget(remove_btn)
                    remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
                        <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
                        <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
                    </svg>"""))
                    remove_svg.setFixedSize(14, 14)
                    remove_svg.move(9, 9)
                    remove_btn.clicked.connect(lambda checked, r=row: self.remove_account_by_row(r))
                    self.accounts_table.setCellWidget(row, 3, remove_btn)
        
        self.accounts_table.clearSelection()
        self.on_account_selected()

    def remove_account_by_row(self, row):
        if row < 0:
            return
        
        id_item = self.accounts_table.item(row, 1)
        if not id_item:
            return
        
        user_id = id_item.text()
        current_id = self.get_current_roblox_account_from_storage()
        
        if user_id == current_id:
            QMessageBox.warning(self, "Cannot Remove", "Cannot remove the currently active Roblox account.")
            return
        
        confirm = QMessageBox.question(self, "Remove Account", f"Are you sure you want to remove account {user_id}?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if confirm == QMessageBox.StandardButton.Yes:
            account_dir = ACCOUNTS_DIR / user_id
            if account_dir.exists():
                shutil.rmtree(account_dir)
            self.load_saved_accounts_table()
            logging.info(f"Removed account: {user_id}")

    def on_account_selected(self):
        selected = self.accounts_table.currentRow() >= 0
        if selected:
            id_item = self.accounts_table.item(self.accounts_table.currentRow(), 1)
            if id_item:
                user_id = id_item.text()
                current_id = self.get_current_roblox_account_from_storage()
                saved_accounts = self.get_saved_accounts_list()
                
                if user_id == current_id and user_id in saved_accounts:
                    self.switch_account_btn.setEnabled(False)
                    self.switch_account_btn.setText("Already Active")
                    self.add_account_btn.setText("+ Update Current Account")
                    self.add_account_btn.setFixedWidth(250)
                else:
                    self.switch_account_btn.setEnabled(True)
                    self.switch_account_btn.setText("Switch to Selected Account")
                    self.add_account_btn.setText("+ Save Current Account")
                    self.add_account_btn.setFixedWidth(240)
        else:
            self.switch_account_btn.setEnabled(False)
            self.switch_account_btn.setText("Switch to Selected Account")
            self.add_account_btn.setText("+ Save Current Account")
            self.add_account_btn.setFixedWidth(240)

    def switch_account_by_row(self, row):
        global restart_roblox_on_next_snipe
        if row < 0:
            return
        
        id_item = self.accounts_table.item(row, 1)
        if not id_item:
            return
        
        user_id = id_item.text()
        
        cookies_path = ACCOUNTS_DIR / user_id / "RobloxCookies.dat"
        if not cookies_path.exists():
            QMessageBox.warning(self, "Error", "Account cookies file not found.")
            return
        
        if not ROBLOX_COOKIES_PATH.exists():
            QMessageBox.warning(self, "Roblox Login Not Found",
                                "Couldn't find Roblox Player's login file, so the account wasn't switched.\n\n"
                                "Open Roblox Player (from roblox.com) and log in once, then try again. "
                                "The Microsoft Store Roblox keeps its login elsewhere and isn't supported by the account switcher.")
            return
        try:
            shutil.copy2(str(cookies_path), str(ROBLOX_COOKIES_PATH))

            is_roblox_running = False
            loop = asyncio.new_event_loop()
            try:
                is_roblox_running, _ = loop.run_until_complete(self.is_roblox_running())  # (running, process)
            finally:
                loop.close()
            
            switched_account_data = None
            data_file = ACCOUNTS_DIR / user_id / "data.json"
            if data_file.exists():
                with open(data_file, 'r', encoding='utf-8') as f:
                    switched_account_data = json.load(f)
            
            if is_roblox_running:
                restart_roblox_on_next_snipe = True
                self.update_pending_restart_notice(True)
                
                if switched_account_data:
                    username = switched_account_data.get("username", "Unknown")
                    display_name = switched_account_data.get("display_name", username)
                    display_text = f"{display_name} (@{username})" if display_name != username else username
                    self.current_account_label.setText(display_text)
                    
                    local_headshot = ACCOUNTS_DIR / user_id / "headshot.png"
                    if local_headshot.exists():
                        try:
                            pixmap = QPixmap(str(local_headshot))
                            if not pixmap.isNull():
                                rounded = QPixmap(40, 40)
                                rounded.fill(Qt.GlobalColor.transparent)
                                painter = QPainter(rounded)
                                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                                path = QPainterPath()
                                path.addRoundedRect(0, 0, 40, 40, 10, 10)
                                painter.setClipPath(path)
                                scaled = pixmap.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                                painter.drawPixmap(0, 0, scaled)
                                painter.setPen(QPen(QColor(255, 255, 255, 128), 1))
                                painter.setBrush(Qt.BrushStyle.NoBrush)
                                painter.drawRoundedRect(QRectF(0.5, 0.5, 39, 39), 10, 10)
                                painter.end()
                                self.current_headshot_label.setPixmap(rounded)
                                self.current_headshot_label.setStyleSheet("background-color: transparent;")
                        except Exception as e:
                            logging.error(f"Failed to load switched account headshot: {e}")
                            self.current_headshot_label.setStyleSheet("background-color: #3a3a3a; border-radius: 10px;")
                    
                    self.current_account_status_label.setText("⚠️ Saved in sniper (pending restart)")
                    self.current_account_status_label.setStyleSheet("font-size: 12px; color: #ff9800; background-color: rgba(45, 45, 45, 80); padding: 8px; border-radius: 6px;")
                
                self.accounts_table.clearSelection()
                logging.info(f"Successfully switched to account {user_id} (but Roblox app is also running, so applies on next restart)")
                QMessageBox.information(self, "Account Switched", 
                                    f"Successfully switched to account {user_id}!\n\n"
                                    f"Roblox is currently running. The account will be applied on the next Roblox restart "
                                    f"(triggered by the next snipe).")
            else:
                logging.info(f"Successfully switched to account {user_id}")
                QMessageBox.information(self, "Account Switched", f"Successfully switched to account {user_id}!")
                self.refresh_current_account_display()
            
            self.load_saved_accounts_table()
                
        except Exception as e:
            logging.error(f"Failed to switch account: {str(e)}")
            QMessageBox.critical(self, "Error", f"Failed to switch account: {str(e)}")

    def switch_to_selected_account(self):
        selected_row = self.accounts_table.currentRow()
        if selected_row >= 0:
            self.switch_account_by_row(selected_row)

    def add_current_account(self):
        user_id = self.get_current_roblox_account_from_storage()
        if not user_id:
            QMessageBox.warning(self, "No Account Detected", "Could not detect current Roblox account. Please make sure Roblox is running and you are logged in.")
            return
        
        updating = False
        account_dir = ACCOUNTS_DIR / user_id
        cookies_file = account_dir / "RobloxCookies.dat"
        if cookies_file.exists():
            updating = True
        
        try:
            user_data = {"username": "Unknown", "display_name": "Unknown", "headshot_url": ""}
            
            if ROBLOX_APPSTORAGE_PATH.exists():
                with open(ROBLOX_APPSTORAGE_PATH, 'r', encoding='utf-8') as f:
                    app_data = json.load(f)
                    user_data["username"] = app_data.get("Username", "Unknown")
                    user_data["display_name"] = app_data.get("DisplayName", user_data["username"])
            
            if ROBLOX_COOKIES_PATH.exists():
                account_dir.mkdir(parents=True, exist_ok=True)
                dest_cookies = account_dir / "RobloxCookies.dat"
                shutil.copy2(str(ROBLOX_COOKIES_PATH), str(dest_cookies))
            else:
                logging.error("RobloxCookies.dat not found")
                QMessageBox.warning(self, "Error", "RobloxCookies.dat not found. Please make sure Roblox is installed and you are logged in.")
                return
            
            try:
                response = fetch_roblox_user(user_id)
                if response.status_code == 200:
                    data = response.json()
                    if isinstance(data, dict) and user_id in data and data[user_id].get("success"):
                        user_info = data[user_id].get("user", {})
                        thumbnail_data = data[user_id].get("thumbnails", {})
                    elif data.get("success"):
                        user_info = data.get("user", {})
                        thumbnail_data = data.get("thumbnails", {})
                    else:
                        user_info = {}
                        thumbnail_data = {}
                    
                    if user_info:
                        if user_data["username"] == "Unknown":
                            user_data["username"] = user_info.get("name", "Unknown")
                        if user_data["display_name"] == "Unknown":
                            user_data["display_name"] = user_info.get("displayName", user_data["username"])
                        user_data["headshot_url"] = thumbnail_data.get("headshotUrl", "")
                        if not user_data["headshot_url"]:
                            user_data["headshot_url"] = thumbnail_data.get("imageUrl", "")
            except Exception as e:
                logging.error(f"API fetch failed: {e}")
            
            if user_data["headshot_url"]:
                try:
                    img_response = requests.get(user_data["headshot_url"], timeout=10)
                    if img_response.status_code == 200:
                        with open(account_dir / "headshot.png", "wb") as f:
                            f.write(img_response.content)
                        logging.info(f"Headshot saved to {account_dir / 'headshot.png'}")
                except Exception as e:
                    logging.error(f"Failed to download headshot: {e}")
            
            account_data = {
                "user_id": user_id,
                "username": user_data["username"],
                "display_name": user_data["display_name"],
                "headshot_url": user_data["headshot_url"]
            }
            
            data_file = account_dir / "data.json"
            with open(data_file, 'w', encoding='utf-8') as f:
                json.dump(account_data, f, indent=4)
            
            logging.info(f"{"Saved" if not updating else "Updated"} account: {user_id}")
            self.accounts_table.clearSelection()
            QTimer.singleShot(1000, self.load_saved_accounts_table)
            QTimer.singleShot(1000, self.refresh_current_account_display)
        except Exception as e:
            logging.error(f"Error saving account: {e}")
            QMessageBox.warning(self, "Error Saving Account", f"Failed to save account: {str(e)}")

    def refresh_current_account_display(self):
        self.current_account_label.setText("Loading...")
        self.current_account_status_label.setText("")
        try:
            user_id = self.get_current_roblox_account_from_storage()
            username = "Unknown"
            display_name = "Unknown"
            
            saved_accounts = self.get_saved_accounts_list()
            is_saved = user_id in saved_accounts
            
            if is_saved and user_id:
                data_file = ACCOUNTS_DIR / user_id / "data.json"
                if data_file.exists():
                    try:
                        with open(data_file, 'r', encoding='utf-8') as f:
                            account_data = json.load(f)
                            username = account_data.get("username", "Unknown")
                            display_name = account_data.get("display_name", username)
                    except Exception as e:
                        logging.error(f"Error reading saved account data: {e}")
            
            if username == "Unknown" and ROBLOX_APPSTORAGE_PATH.exists():
                try:
                    with open(ROBLOX_APPSTORAGE_PATH, 'r', encoding='utf-8') as f:
                        app_data = json.load(f)
                        username = app_data.get("Username", "Unknown")
                        display_name = app_data.get("DisplayName", username)
                except Exception as e:
                    logging.error(f"Error reading appStorage.json: {e}")
            
            if user_id:
                account_dir = ACCOUNTS_DIR / user_id
                local_headshot = account_dir / "headshot.png"
                local_data_file = account_dir / "data.json"
                
                try:
                    response = fetch_roblox_user(user_id)
                    if response.status_code == 200:
                        data = response.json()
                        if isinstance(data, dict) and user_id in data and data[user_id].get("success"):
                            user_info = data[user_id].get("user", {})
                            thumbnail_data = data[user_id].get("thumbnails", {})
                        elif data.get("success"):
                            user_info = data.get("user", {})
                            thumbnail_data = data.get("thumbnails", {})
                        else:
                            user_info = {}
                            thumbnail_data = {}
                        
                        if user_info:
                            if username == "Unknown":
                                username = user_info.get("name", "Unknown")
                            if display_name == "Unknown":
                                display_name = user_info.get("displayName", username)
                            headshot_url = thumbnail_data.get("headshotUrl", "")
                            if not headshot_url:
                                headshot_url = thumbnail_data.get("imageUrl", "")
                            
                            account_dir.mkdir(parents=True, exist_ok=True)
                            account_data = {
                                "user_id": user_id,
                                "username": username,
                                "display_name": display_name,
                                "headshot_url": headshot_url
                            }
                            with open(local_data_file, 'w', encoding='utf-8') as f:
                                json.dump(account_data, f, indent=4)
                            
                            if headshot_url and not local_headshot.exists():
                                try:
                                    img_response = requests.get(headshot_url, timeout=10)
                                    if img_response.status_code == 200:
                                        with open(local_headshot, "wb") as f:
                                            f.write(img_response.content)
                                        logging.info(f"Headshot saved to {local_headshot}")
                                except Exception as e:
                                    logging.error(f"Failed to download headshot: {e}")
                except Exception as e:
                    logging.error(f"API fetch failed: {e}")

                if local_headshot.exists():
                    try:
                        pixmap = QPixmap(str(local_headshot))
                        if not pixmap.isNull():
                            rounded = QPixmap(40, 40)
                            rounded.fill(Qt.GlobalColor.transparent)
                            painter = QPainter(rounded)
                            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                            path = QPainterPath()
                            path.addRoundedRect(0, 0, 40, 40, 10, 10)
                            painter.setClipPath(path)
                            scaled = pixmap.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(0, 0, scaled)
                            painter.setPen(QPen(QColor(255, 255, 255, 128), 1))
                            painter.setBrush(Qt.BrushStyle.NoBrush)
                            painter.drawRoundedRect(QRectF(0.5, 0.5, 39, 39), 10, 10)
                            painter.end()
                            self.current_headshot_label.setPixmap(rounded)
                            self.current_headshot_label.setStyleSheet("background-color: transparent;")
                    except Exception as e:
                        logging.error(f"Failed to load local headshot: {e}")
                        self.current_headshot_label.setStyleSheet("background-color: #3a3a3a; border-radius: 10px;")
                else:
                    self.current_headshot_label.setStyleSheet("background-color: #3a3a3a; border-radius: 10px;")
                
                display_text = f"{display_name} (@{username})" if display_name != username else username
                
                status_text = "✓ Saved in sniper" if is_saved else "⚠️ Not saved in sniper"
                status_color = "#4CAF50" if is_saved else "#ff9800"
                
                self.current_account_label.setText(display_text)
                self.current_account_status_label.setText(status_text)
                self.current_account_status_label.setStyleSheet(f"font-size: 12px; color: {status_color}; background-color: rgba(45, 45, 45, 80); padding: 8px; border-radius: 6px;")
                self.load_saved_accounts_table()
            else:
                self.current_headshot_label.setStyleSheet("background-color: #3a3a3a; border-radius: 10px;")
                self.current_account_label.setText("Not detected")
                self.current_account_status_label.setText("⚠️ Roblox not running or not logged in")
                self.current_account_status_label.setStyleSheet("font-size: 12px; color: #ff9800; background-color: rgba(45, 45, 45, 80); padding: 8px; border-radius: 6px;")
                self.load_saved_accounts_table()
        except Exception as e:
            logging.error(f"Error refreshing account display: {e}")
            self.current_account_label.setText("Error loading")

    def get_current_roblox_account_from_storage(self):
        try:
            if ROBLOX_APPSTORAGE_PATH.exists():
                with open(ROBLOX_APPSTORAGE_PATH, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return str(data.get("UserId", ""))
        except Exception as e:
            logging.error(f"Error reading current account: {e}")
        return None

    def get_saved_accounts_list(self):
        accounts = set()
        if ACCOUNTS_DIR.exists():
            for account_dir in ACCOUNTS_DIR.iterdir():
                cookie_dir = account_dir / "RobloxCookies.dat"
                if account_dir.is_dir() and cookie_dir.exists():
                    accounts.add(account_dir.name)
        return accounts

    def update_pending_restart_notice(self, show):
        global restart_roblox_on_next_snipe
        if show:
            self.pending_restart_label.setText('⚠️ Roblox will be restarted on the next snipe to apply account changes. <a href="#" style="color: #ff5555; text-decoration: underline; margin-left: 30px;">Click to Cancel</a>')
            self.pending_restart_label.show()
            self.pending_restart_label.setTextFormat(Qt.TextFormat.RichText)
            self.pending_restart_label.linkActivated.connect(self.cancel_pending_restart)
        else:
            self.pending_restart_label.hide()
            try:
                self.pending_restart_label.linkActivated.disconnect(self.cancel_pending_restart)
            except:
                pass

    def cancel_pending_restart(self, link):
        global restart_roblox_on_next_snipe
        restart_roblox_on_next_snipe = False
        self.update_pending_restart_notice(False)
        logging.info("Pending restart cancelled by user")

    def start_key_assignment(self, hotkey_number):
        global processing_hotkey_assignment
        processing_hotkey_assignment = True
        self.assigning_hotkey = hotkey_number
        
        listening_text = "Press key combination..."
        
        if hotkey_number == 1:
            self.hk1_display.setText(listening_text)
            self._style_keycap(self.hk1_display, listening=True)
            self.hk1_assign_btn.setText("Listening...")
            self.hk1_assign_btn.setEnabled(False)
        elif hotkey_number == 2:
            self.hk2_display.setText(listening_text)
            self._style_keycap(self.hk2_display, listening=True)
            self.hk2_assign_btn.setText("Listening...")
            self.hk2_assign_btn.setEnabled(False)
        elif hotkey_number == 3:
            self.hk3_display.setText(listening_text)
            self._style_keycap(self.hk3_display, listening=True)
            self.hk3_assign_btn.setText("Listening...")
            self.hk3_assign_btn.setEnabled(False)
        elif hotkey_number == 4:
            self.hk4_display.setText(listening_text)
            self._style_keycap(self.hk4_display, listening=True)
            self.hk4_assign_btn.setText("Listening...")
            self.hk4_assign_btn.setEnabled(False)
        elif hotkey_number == 5:
            self.hk5_display.setText(listening_text)
            self._style_keycap(self.hk5_display, listening=True)
            self.hk5_assign_btn.setText("Listening...")
            self.hk5_assign_btn.setEnabled(False)

        self.installEventFilter(self)

    def eventFilter(self, obj, event):
        if (self.assigning_hotkey and 
            event.type() == QEvent.Type.KeyPress and 
            not event.isAutoRepeat()):
            
            key = event.key()
            modifiers = event.modifiers()
            key_name = self.qt_key_to_keyboard_format(key, modifiers)
            is_modifier_only = key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift, Qt.Key.Key_Meta)
            
            if is_modifier_only:
                if self.assigning_hotkey == 1:
                    self.hk1_display.setText("Press combination... (modifier held)")
                elif self.assigning_hotkey == 2:
                    self.hk2_display.setText("Press combination... (modifier held)")
                elif self.assigning_hotkey == 3:
                    self.hk3_display.setText("Press combination... (modifier held)")
                elif self.assigning_hotkey == 4:
                    self.hk4_display.setText("Press combination... (modifier held)")
                elif self.assigning_hotkey == 5:
                    self.hk5_display.setText("Press combination... (modifier held)")
                
                return True
            
            modifier_parts = []
            if modifiers & Qt.KeyboardModifier.ControlModifier:
                modifier_parts.append("ctrl")
            if modifiers & Qt.KeyboardModifier.AltModifier:
                modifier_parts.append("alt")
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                modifier_parts.append("shift")
            if modifiers & Qt.KeyboardModifier.MetaModifier:
                modifier_parts.append("win")
            
            has_ctrl = 'ctrl' in MainWindow._pressed_keys
            has_alt = 'alt' in MainWindow._pressed_keys
            has_shift = 'shift' in MainWindow._pressed_keys
            has_win = 'win' in MainWindow._pressed_keys
            
            if 'ctrl' not in modifier_parts and has_ctrl:
                modifier_parts.append("ctrl")
            if 'alt' not in modifier_parts and has_alt:
                modifier_parts.append("alt")
            if 'shift' not in modifier_parts and has_shift:
                modifier_parts.append("shift")
            if 'win' not in modifier_parts and has_win:
                modifier_parts.append("win")
            
            if modifier_parts:
                modifier_parts.sort()  # sort for consistency (ctrl+shift+f, not shift+ctrl+f)
                final_key = "+".join(modifier_parts + [key_name])
            else:
                final_key = key_name
            
            if final_key:
                QTimer.singleShot(0, lambda: self.finish_key_assignment(final_key))
                return True
        
        return super().eventFilter(obj, event)

    def qt_key_to_keyboard_format(self, key, modifiers):
        key_map = {
            # function keys
            Qt.Key.Key_F1: "f1", Qt.Key.Key_F2: "f2", Qt.Key.Key_F3: "f3",
            Qt.Key.Key_F4: "f4", Qt.Key.Key_F5: "f5", Qt.Key.Key_F6: "f6",
            Qt.Key.Key_F7: "f7", Qt.Key.Key_F8: "f8", Qt.Key.Key_F9: "f9",
            Qt.Key.Key_F10: "f10", Qt.Key.Key_F11: "f11", Qt.Key.Key_F12: "f12",

            # whitespace/navigation
            Qt.Key.Key_Space: "space",
            Qt.Key.Key_Tab: "tab",
            Qt.Key.Key_Backspace: "backspace",
            Qt.Key.Key_Return: "enter",
            Qt.Key.Key_Enter: "enter",
            Qt.Key.Key_Escape: "esc",
            Qt.Key.Key_Delete: "delete",
            Qt.Key.Key_Insert: "insert",
            Qt.Key.Key_Home: "home",
            Qt.Key.Key_End: "end",
            Qt.Key.Key_PageUp: "page up",
            Qt.Key.Key_PageDown: "page down",
            Qt.Key.Key_Up: "up",
            Qt.Key.Key_Down: "down",
            Qt.Key.Key_Left: "left",
            Qt.Key.Key_Right: "right",

            # punctuation/unshifted
            Qt.Key.Key_Minus: "-",
            Qt.Key.Key_Equal: "=",
            Qt.Key.Key_BracketLeft: "[",
            Qt.Key.Key_BracketRight: "]",
            Qt.Key.Key_Backslash: "\\",
            Qt.Key.Key_Semicolon: ";",
            Qt.Key.Key_Apostrophe: "'",
            Qt.Key.Key_Comma: ",",
            Qt.Key.Key_Period: ".",
            Qt.Key.Key_Slash: "/",
            Qt.Key.Key_QuoteLeft: "`",

            # numpad keys
            Qt.Key.Key_0: "0", Qt.Key.Key_1: "1", Qt.Key.Key_2: "2",
            Qt.Key.Key_3: "3", Qt.Key.Key_4: "4", Qt.Key.Key_5: "5",
            Qt.Key.Key_6: "6", Qt.Key.Key_7: "7", Qt.Key.Key_8: "8",
            Qt.Key.Key_9: "9",
        }

        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            base = chr(key).lower()
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            base = chr(key)
        elif key in key_map:
            base = key_map[key]
        else:
            try:
                ch = chr(key)
                if 32 <= ord(ch) <= 126:
                    base = ch.lower()
                else:
                    return None
            except Exception:
                return None

        normalization = {
            "enter": "enter",
            "esc": "esc",
            "space": "space",
            "tab": "tab",
            "backspace": "backspace",
            "`": "`",
            "'": "'",
            "\\": "\\",
        }
        base = normalization.get(base, base)
        
        return str(base)
        
    def set_processing_hotkey_assignment(self, value):
        global processing_hotkey_assignment
        processing_hotkey_assignment = value

    def finish_key_assignment(self, key):
        global processing_hotkey_assignment
        
        if not self.assigning_hotkey:
            return

        hotkey_number = self.assigning_hotkey
        
        if key:
            if key == 'ctrl':
                key = 'ctrl'
            elif key == 'alt':
                key = 'alt'
            elif key == 'shift':
                key = 'shift'
            elif key == 'win' or key == 'meta':
                key = 'win'
            
            if hotkey_number == 1:
                CONFIG_DATA["open_roblox"] = key
                self.hk1_display.setText(str(key))
            elif hotkey_number == 2:
                CONFIG_DATA["stop_sniper"] = key
                self.hk2_display.setText(str(key))
            elif hotkey_number == 3:
                CONFIG_DATA["toggle_sniper"] = key
                self.hk3_display.setText(str(key))
            elif hotkey_number == 4:
                CONFIG_DATA["loading_asset_skipper"] = key
                self.hk4_display.setText(str(key))
            elif hotkey_number == 5:
                CONFIG_DATA["main_menu_skipper"] = key
                self.hk5_display.setText(str(key))
        else:
            if hotkey_number == 1:
                self.hk1_display.setText(str(CONFIG_DATA["open_roblox"]))
            elif hotkey_number == 2:
                self.hk2_display.setText(str(CONFIG_DATA["stop_sniper"]))
            elif hotkey_number == 3:
                self.hk3_display.setText(str(CONFIG_DATA["toggle_sniper"]))
            elif hotkey_number == 4:
                self.hk4_display.setText(str(CONFIG_DATA["loading_asset_skipper"]))
            elif hotkey_number == 5:
                self.hk5_display.setText(str(CONFIG_DATA["main_menu_skipper"]))

        self.hk1_assign_btn.setText("Assign")
        self.hk1_assign_btn.setEnabled(True)
        self.hk2_assign_btn.setText("Assign")
        self.hk2_assign_btn.setEnabled(True)
        self.hk3_assign_btn.setText("Assign")
        self.hk3_assign_btn.setEnabled(True)
        self.hk4_assign_btn.setText("Assign")
        self.hk4_assign_btn.setEnabled(True)
        self.hk5_assign_btn.setText("Assign")
        self.hk5_assign_btn.setEnabled(True)

        self._style_keycap(self.hk1_display)
        self._style_keycap(self.hk2_display)
        self._style_keycap(self.hk3_display)
        self._style_keycap(self.hk4_display)
        self._style_keycap(self.hk5_display)
        
        self.assigning_hotkey = None
        self.removeEventFilter(self)
        
        if key:
            self.save_settings()
            logging.info(f"Hotkey {hotkey_number} assigned to: {key}")
        
        QTimer.singleShot(500, lambda: self.set_processing_hotkey_assignment(False))
    
    def create_keywords_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(30, 30, 30, 30)
        scroll_layout.setSpacing(20)

        header_frame = GradientFrame()
        header_frame.setStyleSheet("border-radius: 12px;")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(20, 20, 20, 20)

        header_title = SectionHeader(f"Keyword/Category{'/RegEx' if CONFIG_DATA['advanced_mode'] else ''} Management")
        header_layout.addWidget(header_title)
        header_layout.addStretch()
        
        export_btn = QPushButton("Export")
        export_btn.setFixedSize(100, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            export_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            export_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        export_btn.clicked.connect(self.export_keywords)
        header_layout.addWidget(export_btn)
        
        import_btn = QPushButton("Import")
        import_btn.setFixedSize(100, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            import_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            import_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        import_btn.clicked.connect(self.import_keywords)
        header_layout.addWidget(import_btn)
        
        scroll_layout.addWidget(header_frame)

        custom_cat_frame = GradientFrame()
        custom_cat_frame.setStyleSheet("border-radius: 12px;")
        custom_cat_layout = QVBoxLayout(custom_cat_frame)
        custom_cat_layout.setContentsMargins(20, 20, 20, 20)

        custom_cat_title_layout = QHBoxLayout()
        custom_cat_title = SectionHeader("Custom Categories")
        custom_cat_title_layout.addWidget(custom_cat_title)

        custom_cat_title_layout.addStretch()
        self.add_custom_cat_btn = QPushButton("+ Add Custom Category")
        self.add_custom_cat_btn.setFixedSize(266, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            self.add_custom_cat_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.add_custom_cat_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        self.add_custom_cat_btn.clicked.connect(self.show_add_custom_category_dialog)
        custom_cat_title_layout.addWidget(self.add_custom_cat_btn)
        custom_cat_layout.addLayout(custom_cat_title_layout)

        self.custom_cat_list = QListWidget()
        self.custom_cat_list.setStyleSheet("""
            QListWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                height: 120;
            }
            QListWidget::item {
                padding: 0px;
                border-bottom: 1px solid #3a3a3a;
                height: 120px;
            }
            QListWidget::item:selected {
                background-color: #e8739f;
                color: white;
                border-radius: 8px;
            }
        """)
        self.custom_cat_list.setFixedHeight(120)
        custom_cat_layout.addWidget(self.custom_cat_list)

        scroll_layout.addWidget(custom_cat_frame)

        kw_frame = GradientFrame()
        kw_frame.setStyleSheet("border-radius: 12px;")
        kw_frame_layout = QVBoxLayout(kw_frame)
        kw_frame_layout.setContentsMargins(20, 20, 20, 20)

        title_layout = QHBoxLayout()
        title = SectionHeader("Keyword Management")
        title_layout.addWidget(title)

        title_layout.addStretch()
        self.plus_btn = QPushButton("+ Add Keyword")
        self.plus_btn.setFixedSize(180, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            self.plus_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.plus_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        self.plus_btn.clicked.connect(self.show_add_keyword_dialog)
        title_layout.addWidget(self.plus_btn)
        kw_frame_layout.addLayout(title_layout)

        self.keyword_table = QTableWidget()
        self.keyword_table.setColumnCount(4)
        self.keyword_table.setHorizontalHeaderLabels(["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"])
        self.keyword_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.keyword_table.horizontalHeader().setStretchLastSection(False)
        self.keyword_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.keyword_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.keyword_table.verticalHeader().setVisible(False)
        self.keyword_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.keyword_table.setStyleSheet("""
            QTableWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                height: 250;
            }
            QHeaderView {
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTableWidget::viewport {
                border-radius: 8px;
                gridline-color: transparent;
            }
        """)
        self.keyword_table.setFixedHeight(250)
        kw_frame_layout.addWidget(self.keyword_table)

        scroll_layout.addWidget(kw_frame)

        if CONFIG_DATA["advanced_mode"] == True:
            regex_frame = GradientFrame()
            regex_frame.setStyleSheet("border-radius: 12px;")
            regex_frame_layout = QVBoxLayout(regex_frame)
            regex_frame_layout.setContentsMargins(20, 20, 20, 20)

            regex_title_layout = QHBoxLayout()
            regex_title = SectionHeader("Custom RegEx Detections")
            regex_title_layout.addWidget(regex_title)

            regex_title_layout.addStretch()
            self.regex_plus_btn = QPushButton("+ Add RegEx")
            self.regex_plus_btn.setFixedSize(156, 30)
            if CONFIG_DATA["gradient_theme"] == True:
                self.regex_plus_btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #e8739f, stop:1 #b04e86);
                        color: white;
                        border-radius: 6px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                            stop:0 #f28db3, stop:1 #c25e96);
                    }
                """)
            else:
                self.regex_plus_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #e8739f;
                        color: white;
                        border-radius: 6px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background-color: #f28db3;
                    }
                """)
            self.regex_plus_btn.clicked.connect(self.show_add_regex_dialog)
            regex_title_layout.addWidget(self.regex_plus_btn)
            regex_frame_layout.addLayout(regex_title_layout)

            self.regex_table = QTableWidget()
            self.regex_table.setColumnCount(4)
            self.regex_table.setHorizontalHeaderLabels(["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"])
            self.regex_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            self.regex_table.horizontalHeader().setStretchLastSection(False)
            self.regex_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
            self.regex_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.regex_table.verticalHeader().setVisible(False)
            self.regex_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

            self.regex_table.setStyleSheet("""
                QTableWidget {
                    background-color: #2d2d2d;
                    color: #e0e0e0;
                    border: 1px solid #444;
                    border-radius: 8px;
                    height: 120;
                }
                QHeaderView {
                    background-color: #3c3c3c;
                    border-top-left-radius: 8px;
                    border-top-right-radius: 8px;
                }
                QHeaderView::section {
                    background-color: #3c3c3c;
                    color: white;
                    padding: 8px;
                    border: none;
                    font-weight: bold;
                    border-top-left-radius: 8px;
                    border-top-right-radius: 8px;
                }
                QTableWidget::viewport {
                    border-radius: 8px;
                    gridline-color: transparent;
                }
            """)
            self.regex_table.setFixedHeight(120)
            self.regex_table.setRowCount(1)
            regex_frame_layout.addWidget(self.regex_table)

            scroll_layout.addWidget(regex_frame)

        bl_frame = GradientFrame()
        bl_frame.setStyleSheet("border-radius: 12px;")
        bl_frame_layout = QVBoxLayout(bl_frame)
        bl_frame_layout.setContentsMargins(20, 20, 20, 20)

        bl_title_layout = QHBoxLayout()
        bl_title = SectionHeader("Keyword Blacklist")
        bl_title_layout.addWidget(bl_title)

        bl_title_layout.addStretch()
        self.bl_plus_btn = QPushButton("+ Add Blacklist")
        self.bl_plus_btn.setFixedSize(180, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            self.bl_plus_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.bl_plus_btn.setStyleSheet("""
                QPushButton {
                    background-color: #ff4a4a;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #ff5a5a;
                }
            """)
        self.bl_plus_btn.clicked.connect(self.show_add_blacklist_dialog)
        bl_title_layout.addWidget(self.bl_plus_btn)
        bl_frame_layout.addLayout(bl_title_layout)

        self.blacklist_table = QTableWidget()
        self.blacklist_table.setColumnCount(5)
        self.blacklist_table.setHorizontalHeaderLabels(["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"])
        self.blacklist_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.blacklist_table.horizontalHeader().setStretchLastSection(False)
        self.blacklist_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.blacklist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.blacklist_table.verticalHeader().setVisible(False)
        self.blacklist_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.blacklist_table.setStyleSheet("""
            QTableWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                height: 250;
            }
            QHeaderView {
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTableWidget::viewport {
                border-radius: 8px;
                gridline-color: transparent;
            }
        """)
        self.blacklist_table.setFixedHeight(250)
        bl_frame_layout.addWidget(self.blacklist_table)
        scroll_layout.addWidget(bl_frame)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)
        return tab

    def show_add_keyword_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Keyword")
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        category_combo = QComboBox()
        
        data = self.get_current_keyword_data()
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        
        category_combo.addItems(base_categories + custom_categories)
        
        keyword_input = QLineEdit()
        
        form.addRow("Category:", category_combo)
        form.addRow("Keyword:", keyword_input)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            category_name = category_combo.currentText()
            keyword = keyword_input.text().strip()
            if keyword:
                if self.is_url_keyword(keyword):
                    QMessageBox.warning(
                        self,
                        "Invalid Keyword",
                        f"You cannot add keywords that are contained within the following URL patterns:\n"
                        f"• roblox.com\n"
                        f"• join-rbx.vexsys.site\n"
                        f"• ro.pro\n"
                        f"• ropro.io\n"
                        f"Because it will cause you to join random servers that you do not intend to join.\n\n"
                        f"Your keyword: '{keyword}'"
                    )
                    return
                
                all_categories = base_categories + custom_categories
                try:
                    category_index = all_categories.index(category_name)
                    self.add_keyword_to_table(category_index, keyword)
                    self.save_keywords_data()
                except ValueError:
                    self.add_custom_category(category_name)
                    all_categories = base_categories + data.get("custom_categories", []) + [category_name]
                    category_index = all_categories.index(category_name)
                    self.add_keyword_to_table(category_index, keyword)
                    self.save_keywords_data()

    def show_add_blacklist_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Blacklist Keyword")
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        category_combo = QComboBox()
        
        data = self.get_current_keyword_data()
        base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        
        category_combo.addItems(base_categories + custom_categories)
        
        keyword_input = QLineEdit()
        
        form.addRow("Category:", category_combo)
        form.addRow("Keyword:", keyword_input)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            category_name = category_combo.currentText()
            keyword = keyword_input.text().strip()
            if keyword:
                if self.is_url_keyword(keyword):
                    QMessageBox.warning(
                        self,
                        "Invalid Blacklist Keyword",
                        f"You cannot add blacklist keywords that are contained within the following URL patterns:\n"
                        f"• roblox.com\n"
                        f"• join-rbx.vexsys.site\n"
                        f"• ro.pro\n"
                        f"• ropro.io\n"
                        f"Because it will cause you to never be able to snipe those URLs again, regardless of keywords.\n\n"
                        f"Your keyword: '{keyword}'"
                    )
                    return
                
                all_categories = base_categories + custom_categories
                try:
                    category_index = all_categories.index(category_name)
                    self.add_blacklist_to_table(category_index, keyword)
                    self.save_keywords_data()
                except ValueError:
                    self.add_custom_category(category_name)
                    all_categories = base_categories + data.get("custom_categories", []) + [category_name]
                    category_index = all_categories.index(category_name)
                    self.add_blacklist_to_table(category_index, keyword)
                    self.save_keywords_data()

    def add_keyword_to_table(self, col, kw):
        if not kw:
            return
            
        data = self.get_current_keyword_data()
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        if col < len(all_categories):
            category = all_categories[col]
            
            if kw not in data["keywords"].get(category, []):
                if category not in data["keywords"]:
                    data["keywords"][category] = []
                data["keywords"][category].append(kw)
                
                self.rebuild_tables_from_data(data)

    def add_blacklist_to_table(self, col, kw):
        if not kw:
            return
            
        data = self.get_current_keyword_data()
        base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        if col < len(all_categories):
            category = all_categories[col]
            
            if kw not in data["blacklist"].get(category, []):
                if category not in data["blacklist"]:
                    data["blacklist"][category] = []
                data["blacklist"][category].append(kw)
                
                self.rebuild_tables_from_data(data)

    def show_add_custom_category_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Custom Category")
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        category_input = QLineEdit()
        category_input.setPlaceholderText("Enter category name")
        
        form.addRow("Category Name:", category_input)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            category = category_input.text().strip()
            if category:
                self.add_custom_category(category)

    def add_custom_category(self, category):
        if not category:
            return
        
        data = self.get_current_keyword_data()
        if category not in data.get("custom_categories", []):
            if "custom_categories" not in data:
                data["custom_categories"] = []
            data["custom_categories"].append(category)
            
            with open(KEYWORDS_FILE, 'w') as f:
                json.dump(data, f, indent=4)
            
            self.rebuild_tables_from_data(data)
            self.update_custom_cat_list(data)
            self.refresh_custom_categories()
            
            colors = dict(CONFIG_DATA.get("biome_colors") or {})
            if f"default:{category}" not in colors:  # its own colour, apart from the ones already in use
                used = [DS.biome_color(n) for n in list(self.BASE_BIOMES) + data["custom_categories"] if n != category]
                colors[f"default:{category}"] = list(DS.fresh_category_color(used))
                CONFIG_DATA["biome_colors"] = colors
            setting_name = f"customcat_{category.replace(' ', '_')}"
            if setting_name not in CONFIG_DATA:
                CONFIG_DATA[setting_name] = False
            self.save_settings()

    def refresh_custom_categories(self):
        self.custom_category_durations.clear()
        
        if hasattr(self, 'custom_category_checkboxes'):
            for checkbox in self.custom_category_checkboxes.values():
                if checkbox and checkbox.parent():
                    parent_widget = checkbox.parent()
                    if parent_widget and parent_widget.layout():
                        parent_widget.layout().removeWidget(checkbox)
                    checkbox.deleteLater()
            self.custom_category_checkboxes.clear()
        
        custom_categories = []
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, 'r') as f:
                    keywords_data = json.load(f)
                    custom_categories = keywords_data.get("custom_categories", [])
            except:
                pass

        self.remove_custom_categories_frame()
        
        if not custom_categories:
            return

        custom_cat_frame = GradientFrame()
        custom_cat_frame.setObjectName("custom_cat_frame")
        custom_cat_frame.setStyleSheet("border-radius: 12px;")
        custom_cat_layout = QVBoxLayout(custom_cat_frame)
        custom_cat_layout.setContentsMargins(20, 20, 20, 20)

        custom_cat_title = SectionHeader("Custom Categories")
        custom_cat_layout.addWidget(custom_cat_title)

        self.custom_category_checkboxes = {}
        
        for category in custom_categories:
            cb = QCheckBox()
            setting_name = f"customcat_{category.replace(' ', '_')}"
            cb.setChecked(CONFIG_DATA.get(setting_name, False))
            #cb.setText(category)
            cb.setStyleSheet("font-size: 16px; color: #e0e0e0;")
            cb.stateChanged.connect(self.save_settings)
            cb.stateChanged.connect(lambda state, cat=category: self.update_custom_category_setting(cat, state))
            self.custom_category_checkboxes[category] = cb
            
            duration_input = QLineEdit()
            duration_key = f"pause_duration_{category.lower().replace(' ', '_')}"
            duration_input.setText(str(CONFIG_DATA.get(duration_key, 60)))
            duration_input.setFixedWidth(70)
            duration_input.setFixedHeight(30)
            duration_input.setStyleSheet("""
                QLineEdit {
                    background-color: #2d2d2d;
                    color: #e0e0e0;
                    border: 1px solid #444;
                    border-radius: 4px;
                    padding: 4px 8px;
                    font-size: 12px;
                }
            """)
            duration_input.setValidator(QIntValidator(1, 9999))
            duration_input.textChanged.connect(self.save_settings)
            self.custom_category_durations[category] = duration_input
            
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(3)
            row_layout.addWidget(cb)
            
            label = QLabel(category)
            label.setStyleSheet("font-size: 16px; color: #e0e0e0; margin-left: 4px;")
            row_layout.addWidget(label)
            row_layout.addStretch()
            
            duration_label = QLabel("Pause:")
            duration_label.setStyleSheet("font-size: 14px; color: #e0e0e0; margin-right: 8px;")
            row_layout.addWidget(duration_label)
            row_layout.addWidget(duration_input)
            
            seconds_label = QLabel("sec")
            seconds_label.setStyleSheet("font-size: 12px; color: #888888; margin-left: 4px;")
            row_layout.addWidget(seconds_label)
            
            custom_cat_layout.addWidget(row_widget)

        scroll_area = self.sniper_tab.findChild(QScrollArea)
        if scroll_area:
            scroll_content = scroll_area.widget()
            if scroll_content:
                base_cat_frame_index = -1
                for i in range(scroll_content.layout().count()):
                    item = scroll_content.layout().itemAt(i)
                    if item and item.widget() and isinstance(item.widget(), GradientFrame):
                        frame = item.widget()
                        for j in range(frame.layout().count()):
                            frame_item = frame.layout().itemAt(j)
                            if (frame_item and frame_item.widget() and 
                                isinstance(frame_item.widget(), QLabel) and 
                                "Base Categories" in frame_item.widget().text()):
                                base_cat_frame_index = i
                                break
                        if base_cat_frame_index != -1:
                            break
                
                if base_cat_frame_index != -1:
                    scroll_content.layout().insertWidget(base_cat_frame_index + 1, custom_cat_frame)
                else:
                    scroll_content.layout().insertWidget(0, custom_cat_frame)

    def remove_custom_categories_frame(self):
        scroll_area = self.sniper_tab.findChild(QScrollArea)
        if scroll_area:
            scroll_content = scroll_area.widget()
            if scroll_content:
                for i in range(scroll_content.layout().count()):
                    item = scroll_content.layout().itemAt(i)
                    if item and item.widget() and isinstance(item.widget(), GradientFrame):
                        frame = item.widget()
                        if frame.objectName() == "custom_cat_frame":
                            for j in range(frame.layout().count()):
                                frame_item = frame.layout().itemAt(j)
                                if (frame_item and frame_item.widget() and 
                                    isinstance(frame_item.widget(), QLabel) and 
                                    "Custom Categories" in frame_item.widget().text()):
                                    scroll_content.layout().removeWidget(frame)
                                    frame.deleteLater()
                                    return

    def create_custom_categories_frame(self):
        custom_cat_frame = GradientFrame()
        custom_cat_frame.setStyleSheet("border-radius: 12px;")
        custom_cat_layout = QVBoxLayout(custom_cat_frame)
        custom_cat_layout.setContentsMargins(20, 20, 20, 20)
        return custom_cat_frame

    def update_custom_category_setting(self, category, state):
        setting_name = f"customcat_{category.replace(' ', '_')}"
        CONFIG_DATA[setting_name] = (state == Qt.CheckState.Checked.value)
        self.save_settings()

    def update_custom_cat_list(self, data):
        self.custom_cat_list.clear()
        for category in data.get("custom_categories", []):
            item = QListWidgetItem()
            
            widget = QWidget()
            layout = QHBoxLayout(widget)
            layout.setContentsMargins(10, 0, 10, 0)
            layout.setSpacing(5)
            
            label = QLabel(category)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            layout.addWidget(label)
            
            remove_btn = QPushButton()
            remove_btn.setFixedSize(24, 24)
            remove_btn.setStyleSheet("""
                QPushButton {
                    background-color: #ff5555;
                    border-radius: 6px;
                    border: none;
                }
                QPushButton:hover {
                    background-color: #ff8888;
                }
            """)
            remove_svg = QSvgWidget(remove_btn)
            remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
                <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
                <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
            </svg>"""))
            remove_svg.setFixedSize(12, 12)
            remove_svg.move(6, 6)
            remove_btn.clicked.connect(lambda checked, cat=category: self.remove_custom_category(cat))
            layout.addWidget(remove_btn, alignment=Qt.AlignmentFlag.AlignRight)
            
            item.setSizeHint(QSize(0, 36))
            self.custom_cat_list.addItem(item)
            self.custom_cat_list.setItemWidget(item, widget)

    def remove_custom_category(self, category):
        data = self.get_current_keyword_data()
        if category in data.get("custom_categories", []):
            data["custom_categories"].remove(category)
            
            if category in data.get("keywords", {}):
                del data["keywords"][category]
            if category in data.get("blacklist", {}):
                del data["blacklist"][category]
            if category in data.get("regex", {}):
                del data["regex"][category]
            colors = dict(CONFIG_DATA.get("biome_colors") or {})
            if colors.pop(category, None) is not None or colors.pop(f"default:{category}", None) is not None:
                CONFIG_DATA["biome_colors"] = colors  # a new category with this name starts fresh
            
            with open(KEYWORDS_FILE, 'w') as f:
                json.dump(data, f, indent=4)
            
            setting_name = f"customcat_{category.replace(' ', '_')}"
            if setting_name in CONFIG_DATA:
                del CONFIG_DATA[setting_name]
            
            if category in self.custom_category_durations:
                del self.custom_category_durations[category]
            
            self.save_settings()
            
            self.rebuild_tables_from_data(data)
            self.update_custom_cat_list(data)
            self.refresh_custom_categories()
            
            if not data.get("custom_categories", []):
                self.remove_custom_categories_frame()

    def show_add_regex_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Custom RegEx")
        dlg.setModal(True)
        dlg.resize(480, 200)
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        category_combo = QComboBox()
        data = self.get_current_keyword_data()
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        categories = base_categories + custom_categories
        
        available_categories = []
        for cat in categories:
            if cat not in data.get("regex", {}):
                available_categories.append(cat)
        
        if not available_categories:
            QMessageBox.information(self, "No Available Categories", "All categories already have RegEx patterns defined.")
            return
        
        category_combo.addItems(available_categories)
        
        pattern_input = QLineEdit()
        pattern_input.setPlaceholderText(r"e.g. d.{0,2}r.{0,2}e{1,3}.{0,2}a")
        
        ignore_case_cb = QCheckBox("Ignore Case")
        multiline_cb = QCheckBox("Multiline")
        
        form.addRow("Category:", category_combo)
        form.addRow("Pattern (PCRE):", pattern_input)
        form.addRow(ignore_case_cb, multiline_cb)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            pattern = pattern_input.text().strip()
            if not pattern:
                return
            
            try:
                re.compile(pattern)
            except re.error as e:
                QMessageBox.warning(self, "Invalid RegEx", f"The provided RegEx pattern is invalid:\n\n{str(e)}")
                return
            
            category = category_combo.currentText()
            flags = []
            if ignore_case_cb.isChecked():
                flags.append("i")
            if multiline_cb.isChecked():
                flags.append("m")
            
            self.add_regex_to_table(category, pattern, flags)

    def add_regex_to_table(self, category, pattern, flags):
        data = self.get_current_keyword_data()
        
        if "regex" not in data:
            data["regex"] = {}
        
        data["regex"][category] = {
            "pattern": pattern,
            "flags": flags
        }
        
        self.rebuild_tables_from_data(data)

    def add_regex_to_table_cell(self, category, pattern, flags):
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = self.get_current_keyword_data().get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        if category not in all_categories:
            return
        
        col = all_categories.index(category)
        
        widget = QWidget()
        widget.setProperty("pattern", pattern)
        widget.setProperty("flags", flags)
        
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)
        
        display_pattern = pattern if len(pattern) <= 40 else pattern[:37] + "..."
        pattern_label = QLabel(display_pattern)
        pattern_label.setToolTip(pattern)
        pattern_label.setWordWrap(False)
        pattern_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(pattern_label)
        
        edit_btn = QPushButton()
        edit_btn.setFixedSize(24, 24)
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.setStyleSheet("""
            QPushButton {
                background-color: #e8739f;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
        """)

        svg = QSvgWidget(edit_btn)
        svg.load(QByteArray(ink_svg(EDIT_SVG)))
        svg.setFixedSize(12, 12)
        svg.move(6, 6)
        edit_btn.clicked.connect(lambda: self.edit_regex(category))
        layout.addWidget(edit_btn, alignment=Qt.AlignmentFlag.AlignRight)
        
        self.regex_table.setCellWidget(0, col, widget)

    def edit_regex(self, category):
        data = self.get_current_keyword_data()
        regex_data = data.get("regex", {}).get(category, {})
        
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Edit RegEx for {category}")
        dlg.setModal(True)
        dlg.resize(480, 200)
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        pattern_input = QLineEdit()
        pattern_input.setText(regex_data.get("pattern", ""))
        pattern_input.setPlaceholderText(r"e.g. d.{0,2}r.{0,2}e{1,3}.{0,2}a")
        
        ignore_case_cb = QCheckBox("Ignore Case")
        multiline_cb = QCheckBox("Multiline")
        
        flags = regex_data.get("flags", [])
        ignore_case_cb.setChecked("i" in flags)
        multiline_cb.setChecked("m" in flags)
        
        form.addRow("Pattern (PCRE):", pattern_input)
        form.addRow(ignore_case_cb, multiline_cb)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            pattern = pattern_input.text().strip()
            if not pattern:
                return
            
            try:
                re.compile(pattern)
            except re.error as e:
                QMessageBox.warning(self, "Invalid RegEx", f"The provided RegEx pattern is invalid:\n\n{str(e)}")
                return
            
            flags = []
            if ignore_case_cb.isChecked():
                flags.append("i")
            if multiline_cb.isChecked():
                flags.append("m")
            
            self.add_regex_to_table(category, pattern, flags)

    def update_table_headers_for_custom_categories(self, data):
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        current_columns = self.keyword_table.columnCount()
        needed_columns = len(all_categories)
        
        if needed_columns > current_columns:
            for i in range(current_columns, needed_columns):
                self.keyword_table.insertColumn(i)
        elif needed_columns < current_columns:
            for i in range(current_columns - 1, needed_columns - 1, -1):
                self.keyword_table.removeColumn(i)
        
        for col, category in enumerate(all_categories):
            if col < self.keyword_table.columnCount():
                self.keyword_table.setHorizontalHeaderItem(col, QTableWidgetItem(category))
                self.keyword_table.resizeColumnToContents(col)
        
        self.keyword_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.keyword_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.keyword_table.horizontalHeader().setStretchLastSection(False)

        if CONFIG_DATA["advanced_mode"] and hasattr(self, 'regex_table'):
            current_regex_columns = self.regex_table.columnCount()
            needed_regex_columns = len(all_categories)
            
            if needed_regex_columns > current_regex_columns:
                for i in range(current_regex_columns, needed_regex_columns):
                    self.regex_table.insertColumn(i)
            elif needed_regex_columns < current_regex_columns:
                for i in range(current_regex_columns - 1, needed_regex_columns - 1, -1):
                    self.regex_table.removeColumn(i)
            
            for col, category in enumerate(all_categories):
                if col < self.regex_table.columnCount():
                    self.regex_table.setHorizontalHeaderItem(col, QTableWidgetItem(category))
                    self.regex_table.resizeColumnToContents(col)
            
            self.regex_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.regex_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            self.regex_table.horizontalHeader().setStretchLastSection(False)
        
        bl_base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        bl_all_categories = bl_base_categories + custom_categories
        
        current_bl_columns = self.blacklist_table.columnCount()
        needed_bl_columns = len(bl_all_categories)
        
        if needed_bl_columns > current_bl_columns:
            for i in range(current_bl_columns, needed_bl_columns):
                self.blacklist_table.insertColumn(i)
        elif needed_bl_columns < current_bl_columns:
            for i in range(current_bl_columns - 1, needed_bl_columns - 1, -1):
                self.blacklist_table.removeColumn(i)
        
        for col, category in enumerate(bl_all_categories):
            if col < self.blacklist_table.columnCount():
                self.blacklist_table.setHorizontalHeaderItem(col, QTableWidgetItem(category))
                self.blacklist_table.resizeColumnToContents(col)
        
        self.blacklist_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.blacklist_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.blacklist_table.horizontalHeader().setStretchLastSection(False)

    def rebuild_tables_from_data(self, data):
        self.update_table_headers_for_custom_categories(data)
        
        self.keyword_table.setRowCount(0)
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        max_rows = 0
        for cat in all_categories:
            max_rows = max(max_rows, len(data["keywords"].get(cat, [])))
        
        if max_rows > 0:
            self.keyword_table.setRowCount(max_rows)
        
        while self.keyword_table.columnCount() < len(all_categories):
            self.keyword_table.insertColumn(self.keyword_table.columnCount())
        
        for col, cat in enumerate(all_categories):
            if col < self.keyword_table.columnCount():
                self.keyword_table.setHorizontalHeaderItem(col, QTableWidgetItem(cat))
            
            keywords = data["keywords"].get(cat, [])
            for row, kw in enumerate(keywords):
                if row >= self.keyword_table.rowCount():
                    self.keyword_table.insertRow(row)
                self.add_keyword_to_table_cell(row, col, kw)
        
        self.blacklist_table.setRowCount(0)
        bl_base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        bl_all_categories = bl_base_categories + custom_categories
        
        max_rows = 0
        for cat in bl_all_categories:
            max_rows = max(max_rows, len(data["blacklist"].get(cat, [])))
        
        if max_rows > 0:
            self.blacklist_table.setRowCount(max_rows)
        
        while self.blacklist_table.columnCount() < len(bl_all_categories):
            self.blacklist_table.insertColumn(self.blacklist_table.columnCount())
        
        for col, cat in enumerate(bl_all_categories):
            if col < self.blacklist_table.columnCount():
                self.blacklist_table.setHorizontalHeaderItem(col, QTableWidgetItem(cat))
            
            keywords = data["blacklist"].get(cat, [])
            for row, kw in enumerate(keywords):
                if row >= self.blacklist_table.rowCount():
                    self.blacklist_table.insertRow(row)
                self.add_blacklist_to_table_cell(row, col, kw)
        
        if CONFIG_DATA["advanced_mode"] and hasattr(self, 'regex_table'):
            self.regex_table.setRowCount(0)
            self.regex_table.setRowCount(1)
            
            while self.regex_table.columnCount() < len(all_categories):
                self.regex_table.insertColumn(self.regex_table.columnCount())
            
            for col, cat in enumerate(all_categories):
                if col < self.regex_table.columnCount():
                    self.regex_table.setHorizontalHeaderItem(col, QTableWidgetItem(cat))
                
                regex_data = data.get("regex", {}).get(cat, {})
                if regex_data:
                    self.add_regex_to_table_cell(cat, regex_data.get("pattern", ""), regex_data.get("flags", []))
                else:
                    widget = self.regex_table.cellWidget(0, col)
                    if widget:
                        self.regex_table.removeCellWidget(0, col)
        
        if hasattr(self, 'custom_cat_list'):
            self.update_custom_cat_list(data)
        
        self.save_keywords_data()
        
        for col in range(self.keyword_table.columnCount()):
            self.keyword_table.resizeColumnToContents(col)

        if CONFIG_DATA["advanced_mode"] and hasattr(self, 'regex_table'):
            for col in range(self.regex_table.columnCount()):
                self.regex_table.resizeColumnToContents(col)

        for col in range(self.blacklist_table.columnCount()):
            self.blacklist_table.resizeColumnToContents(col)

    def remove_keyword_from_table(self, row, col):
        data = self.get_current_keyword_data()
        
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        if col < len(all_categories):
            category = all_categories[col]
            
            widget = self.keyword_table.cellWidget(row, col)
            if widget:
                label = widget.findChild(QLabel)
                if label:
                    keyword_to_remove = label.text().strip()
                    
                    if category in data["keywords"] and keyword_to_remove in data["keywords"][category]:
                        data["keywords"][category].remove(keyword_to_remove)
                        
                        with open(KEYWORDS_FILE, 'w') as f:
                            json.dump(data, f, indent=4)
                        
                        self.rebuild_tables_from_data(data)

    def remove_blacklist_from_table(self, row, col):
        data = self.get_current_keyword_data()
        
        bl_base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        bl_all_categories = bl_base_categories + custom_categories
        
        if col < len(bl_all_categories):
            category = bl_all_categories[col]
            
            widget = self.blacklist_table.cellWidget(row, col)
            if widget:
                label = widget.findChild(QLabel)
                if label:
                    keyword_to_remove = label.text().strip()
                    
                    if category in data["blacklist"] and keyword_to_remove in data["blacklist"][category]:
                        data["blacklist"][category].remove(keyword_to_remove)
                        
                        with open(KEYWORDS_FILE, 'w') as f:
                            json.dump(data, f, indent=4)
                        
                        self.rebuild_tables_from_data(data)

    def rebuild_keyword_table(self):
        data = self.get_current_keyword_data()
        
        self.keyword_table.setRowCount(0)
        
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        max_rows = 0
        for cat in all_categories:
            max_rows = max(max_rows, len(data["keywords"].get(cat, [])))
        
        if max_rows > 0:
            self.keyword_table.setRowCount(max_rows)
        
        for col, cat in enumerate(all_categories):
            keywords = data["keywords"].get(cat, [])
            for row, kw in enumerate(keywords):
                if row >= self.keyword_table.rowCount():
                    self.keyword_table.insertRow(row)
                self.add_keyword_to_table_cell(row, col, kw)
        
        self.save_keywords_data()

    def rebuild_blacklist_table(self):
        data = self.get_current_keyword_data()
        
        self.blacklist_table.setRowCount(0)
        
        bl_base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        bl_all_categories = bl_base_categories + custom_categories
        
        max_rows = 0
        for cat in bl_all_categories:
            max_rows = max(max_rows, len(data["blacklist"].get(cat, [])))
        
        if max_rows > 0:
            self.blacklist_table.setRowCount(max_rows)
        
        for col, cat in enumerate(bl_all_categories):
            keywords = data["blacklist"].get(cat, [])
            for row, kw in enumerate(keywords):
                if row >= self.blacklist_table.rowCount():
                    self.blacklist_table.insertRow(row)
                self.add_blacklist_to_table_cell(row, col, kw)
        
        self.save_keywords_data()

    def get_current_keyword_data(self):
        data = {"keywords": {}, "blacklist": {}, "regex": {}, "custom_categories": []}
        
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, 'r') as f:
                    data = json.load(f)
            except:
                pass
        
        if "keywords" not in data:
            data["keywords"] = {}
        if "blacklist" not in data:
            data["blacklist"] = {}
        if "regex" not in data:
            data["regex"] = {}
        if "custom_categories" not in data:
            data["custom_categories"] = []
        
        base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        custom_categories = data.get("custom_categories", [])
        all_categories = base_categories + custom_categories
        
        for col in range(min(self.keyword_table.columnCount(), len(all_categories))):
            cat = all_categories[col]
            keywords = []
            for row in range(self.keyword_table.rowCount()):
                widget = self.keyword_table.cellWidget(row, col)
                if widget:
                    label = widget.findChild(QLabel)
                    if label and label.text().strip():
                        keywords.append(label.text().strip())
            if keywords or cat in base_categories:
                data["keywords"][cat] = keywords
        
        bl_base_categories = ["Global", "Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
        bl_all_categories = bl_base_categories + custom_categories
        
        for col in range(min(self.blacklist_table.columnCount(), len(bl_all_categories))):
            cat = bl_all_categories[col]
            keywords = []
            for row in range(self.blacklist_table.rowCount()):
                widget = self.blacklist_table.cellWidget(row, col)
                if widget:
                    label = widget.findChild(QLabel)
                    if label and label.text().strip():
                        keywords.append(label.text().strip())
            if keywords or cat in bl_base_categories:
                data["blacklist"][cat] = keywords
        
        if hasattr(self, 'regex_table') and CONFIG_DATA["advanced_mode"]:
            for col in range(min(self.regex_table.columnCount(), len(all_categories))):
                cat = all_categories[col]
                widget = self.regex_table.cellWidget(0, col)
                if widget:
                    pattern_label = widget.findChild(QLabel)
                    if pattern_label:
                        pattern = pattern_label.toolTip() if pattern_label.toolTip() else pattern_label.text()
                        if pattern:
                            flags = widget.property("flags")
                            if flags is None:
                                flags = []
                            data["regex"][cat] = {
                                "pattern": pattern,
                                "flags": flags
                            }
                elif cat in data["regex"]:
                    pass
        
        return data

    def add_keyword_to_table_cell(self, row, col, kw):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(5)
        
        display_text = kw if len(kw) <= 30 else kw[:27] + "..."
        label = QLabel(display_text)
        label.setToolTip(kw)
        label.setWordWrap(False)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(label)
        
        btn = QPushButton()
        btn.setFixedSize(24, 24)
        btn.setStyleSheet("""
            QPushButton {
                background-color: #ff5555;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #ff8888;
            }
        """)
        remove_svg = QSvgWidget(btn)
        remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
            <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
            <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
        </svg>"""))
        remove_svg.setFixedSize(12, 12)
        remove_svg.move(6, 6)
        btn.clicked.connect(lambda: self.remove_keyword_from_table(row, col))
        layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignRight)
        
        self.keyword_table.setCellWidget(row, col, widget)

    def add_blacklist_to_table_cell(self, row, col, kw):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(5)
        
        display_text = kw if len(kw) <= 30 else kw[:27] + "..."
        label = QLabel(display_text)
        label.setToolTip(kw)
        label.setWordWrap(False)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(label)
        
        btn = QPushButton()
        btn.setFixedSize(24, 24)
        btn.setStyleSheet("""
            QPushButton {
                background-color: #ff5555;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #ff8888;
            }
        """)
        remove_svg = QSvgWidget(btn)
        remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
            <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
            <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
        </svg>"""))
        remove_svg.setFixedSize(12, 12)
        remove_svg.move(6, 6)
        btn.clicked.connect(lambda: self.remove_blacklist_from_table(row, col))
        layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignRight)
        
        self.blacklist_table.setCellWidget(row, col, widget)

    def load_keywords_data(self):
        logging.info("Loading keywords data")
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    logging.info(f"Keywords file loaded with {len(data.get('custom_categories', []))} custom categories")
                    
                    if "keywords" not in data:
                        data["keywords"] = {}
                    if "blacklist" not in data:
                        data["blacklist"] = {}
                    if "regex" not in data:
                        data["regex"] = {}
                    if "custom_categories" not in data:
                        data["custom_categories"] = []
                    
                    base_categories = ["Glitched", "Dreamspace", "Cyberspace", "Singularity", "Jester", "Void Coin", "Rin"]
                    for cat in base_categories:
                        if cat not in data["keywords"]:
                            data["keywords"][cat] = []
                        if cat not in data["blacklist"]:
                            data["blacklist"][cat] = []
                    
                    if "Global" not in data["blacklist"]:
                        data["blacklist"]["Global"] = []
                    
                    if "regex" in data:
                        for category, regex_data in data["regex"].items():
                            logging.info(f"Loaded regex for {category}: {regex_data.get('pattern', '')}")
                    
                    if "Glitched" not in data["regex"]:
                        data["regex"]["Glitched"] = {
                            "pattern": r"\bg.{0,2}l.{0,2}(?:i.{0,2}t|t.{0,2}i).{0,2}c.{0,2}h[ed]*(?=\W|$)",
                            "flags": ["i"]
                        }
                    
                    if "Dreamspace" not in data["regex"]:
                        data["regex"]["Dreamspace"] = {
                            "pattern": r"d.{0,2}r.{0,2}e{1,3}.{0,2}a.{0,2}m.{0,4}(?:space|scape|spce|scpae|s.?p.?a.?c.?e)(?=\W|$)",
                            "flags": ["i"]
                        }

                    if "Cyberspace" not in data["regex"]:
                        data["regex"]["Cyberspace"] = {
                            "pattern": r"c.{0,2}y.{0,2}b{1,3}.{0,2}e.{0,2}r.{0,4}(?:space|scape|spce|scpae|s.?p.?a.?c.?e)(?=\W|$)",
                            "flags": ["i"]
                        }

                    if "Singularity" not in data["regex"]:
                        data["regex"]["Singularity"] = {
                            "pattern": r"s.{0,2}i.{0,2}n.{0,2}g.{0,2}u.{0,2}l.{0,2}a.{0,2}r.{0,2}i.{0,2}t.{0,2}y(?:\s*biome)?(?=\W|$)",
                            "flags": ["i"]
                        }

                    if "Jester" not in data["regex"]:
                        data["regex"]["Jester"] = {
                            "pattern": r"j.{0,2}e.{0,2}s.{0,2}t.{0,2}e.{0,2}r(?=\W|$)",
                            "flags": ["i"]
                        }

                    if "Void Coin" not in data["regex"]:
                        data["regex"]["Void Coin"] = {
                            "pattern": r"v.{0,2}o.{0,2}i.{0,2}d.{0,2}c.{0,2}o.{0,2}i.{0,2}n(?=\W|$)",
                            "flags": ["i"]
                        }

                    # Rin has no built-in pattern (its keywords match it); only copy a default that exists.
                    if "Rin" not in data["regex"] and "Rin" in DEFAULT_KEYWORDS_DATA["regex"]:
                        data["regex"]["Rin"] = dict(DEFAULT_KEYWORDS_DATA["regex"]["Rin"])

                    self.rebuild_tables_from_data(data)
                    self.refresh_custom_categories()
                    
            except Exception as e:
                logging.error(f"Error loading keywords: {e}")
                with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                    try:
                        data = json.load(f)
                        custom_categories = data.get("custom_categories", [])
                    except:
                        custom_categories = []
                
                with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                    default_data = default_keywords_data()
                    default_data["custom_categories"] = custom_categories
                    json.dump(default_data, f)
                self.rebuild_tables_from_data(default_data)
                self.refresh_custom_categories()
        else:
            default_data = default_keywords_data()
            with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                json.dump(default_data, f)
                logging.info("Created default keywords file")
            self.rebuild_tables_from_data(default_data)

    def save_keywords_data(self):
        logging.info("Saving keywords data")
        data = self.get_current_keyword_data()
        
        with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
            logging.info(f"Keywords data saved ({len(data.get('keywords', {}))} biomes)")
        self.keyword_matcher.reload()  # after the file is closed: inside the block it read the old, unflushed file
        page = getattr(self, "keywords_page", None)
        if page is not None and not getattr(page, "_changing", False):
            QTimer.singleShot(0, page.reload)  # the tables are the data: show what was just saved

    def export_keywords(self):
        data = self.get_current_keyword_data()
        dialog = KeywordExportDialog(self, data)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selection = dialog.get_selected_data()
            
            export_data = {
                "keywords": {},
                "blacklist": {},
                "regex": {},
                "custom_categories": selection.get("custom_categories", [])
            }
            
            for category, keywords in selection.get("keywords", {}).items():
                if keywords:
                    export_data["keywords"][category] = keywords
            
            for category, blacklist in selection.get("blacklist", {}).items():
                if blacklist:
                    export_data["blacklist"][category] = blacklist
            
            for category, regex_data in selection.get("regex", {}).items():
                if regex_data:
                    export_data["regex"][category] = regex_data
            
            file_path, _ = QFileDialog.getSaveFileName(self, "Export Keywords", "", "JSON Files (*.json)")
            if file_path:
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(export_data, f, indent=4)
                QMessageBox.information(self, "Success", "Keywords exported successfully!")
                logging.info(f"Keywords exported to {file_path}")

    def import_keywords(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Import Keywords", "", "JSON Files (*.json)")
        if file_path:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    import_data = json.load(f)
                
                current_data = self.get_current_keyword_data()
                
                for category in import_data.get("custom_categories", []):
                    if category not in current_data.get("custom_categories", []):
                        current_data.get("custom_categories", []).append(category)
                
                for category, keywords in import_data.get("keywords", {}).items():
                    if category not in current_data.get("keywords", {}):
                        current_data["keywords"][category] = []
                    
                    existing_keywords = set(kw.lower() for kw in current_data["keywords"][category])
                    for kw in keywords:
                        if kw.lower() not in existing_keywords:
                            current_data["keywords"][category].append(kw)
                
                for category, regex_data in import_data.get("regex", {}).items():
                    if category not in current_data.get("regex", {}):
                        current_data["regex"][category] = regex_data
                
                for category, blacklist in import_data.get("blacklist", {}).items():
                    if category not in current_data.get("blacklist", {}):
                        current_data["blacklist"][category] = []
                    
                    existing_blacklist = set(bw.lower() for bw in current_data["blacklist"][category])
                    for bw in blacklist:
                        if bw.lower() not in existing_blacklist:
                            current_data["blacklist"][category].append(bw)
                
                with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                    json.dump(current_data, f, indent=4)
                
                self.load_keywords_data()
                QMessageBox.information(self, "Success", "Keywords imported successfully!")
                logging.info(f"Keywords imported from {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to import keywords: {str(e)}")
                logging.error(f"Failed to import keywords: {str(e)}")

    def export_servers(self):
        with open(SERVERS_FILE, "r") as f:
            servers_data = json.load(f)
        
        dialog = ServerExportDialog(self, servers_data)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selection = dialog.get_selected_servers()
            
            export_data = []
            for server in servers_data:
                server_id = server.get("id")
                if server_id in selection:
                    export_server = server.copy()
                    selected_channels = selection[server_id]
                    if selected_channels:
                        export_server['channels'] = [ch for ch in server.get('channels', []) if ch.get('id') in selected_channels]
                    else:
                        export_server['channels'] = []
                    export_data.append(export_server)
            
            file_path, _ = QFileDialog.getSaveFileName(self, "Export Servers", "", "JSON Files (*.json)")
            if file_path:
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(export_data, f, indent=4)
                QMessageBox.information(self, "Success", "Servers exported successfully!")
                logging.info(f"Servers exported to {file_path}")

    def import_servers(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Import Servers", "", "JSON Files (*.json)")
        if file_path:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    import_data = json.load(f)
                
                with open(SERVERS_FILE, "r", encoding="utf-8") as f:
                    current_data = json.load(f)
                
                if not isinstance(import_data, list):
                    import_data = import_data.get("servers", [])
                if not isinstance(current_data, list):
                    current_data = current_data.get("servers", [])
                
                existing_server_ids = set(s.get("id") for s in current_data)
                
                for import_server in import_data:
                    server_id = import_server.get("id")
                    
                    if server_id in existing_server_ids:
                        for current_server in current_data:
                            if current_server.get("id") == server_id:
                                current_channels = set(ch.get("id") for ch in current_server.get("channels", []))
                                for import_channel in import_server.get("channels", []):
                                    if import_channel.get("id") not in current_channels:
                                        if "channels" not in current_server:
                                            current_server["channels"] = []
                                        current_server["channels"].append(import_channel)
                                break
                    else:
                        current_data.append(import_server)
                
                with open(SERVERS_FILE, "w", encoding="utf-8") as f:
                    json.dump(current_data, f, indent=4)
                
                self.load_servers()
                QMessageBox.information(self, "Success", "Servers imported successfully!")
                logging.info(f"Servers imported from {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to import servers: {str(e)}")
                logging.error(f"Failed to import servers: {str(e)}")


    def create_servers_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        frame = GradientFrame()
        frame.setStyleSheet("border-radius: 12px;")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        
        title_layout = QHBoxLayout()
        title = SectionHeader("Server Management")
        title_layout.addWidget(title)
        title_layout.addStretch()
        
        export_srv_btn = QPushButton("Export")
        export_srv_btn.setFixedSize(100, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            export_srv_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            export_srv_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        export_srv_btn.clicked.connect(self.export_servers)
        title_layout.addWidget(export_srv_btn)
        
        import_srv_btn = QPushButton("Import")
        import_srv_btn.setFixedSize(100, 30)
        if CONFIG_DATA["gradient_theme"] == True:
            import_srv_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            import_srv_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        import_srv_btn.clicked.connect(self.import_servers)
        title_layout.addWidget(import_srv_btn)
        frame_layout.addLayout(title_layout)
        
        self.server_tree = QTreeWidget()
        self.server_tree.setHeaderLabels(["Enabled", "Server Name", "Server ID", "Channels"])
        self.server_tree.setColumnWidth(0, 100)
        self.server_tree.setColumnWidth(1, 200)
        self.server_tree.setColumnWidth(2, 150)
        self.server_tree.setColumnWidth(3, 350)
        self.server_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.server_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.server_tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.server_tree.header().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.server_tree.setStyleSheet("""
            QTreeWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
                height: 500px;
                outline: none;
            }
            QHeaderView {
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 12px;
                border: none;
                font-weight: bold;
                font-size: 12px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;       
            }
            QTreeWidget::item {
                height: 50px;
                border-bottom: 1px solid #3a3a3a;
                color: #ffffff;
            }
            QTreeWidget::item:selected {
                background-color: #e8739f;
                color: #ffffff;
            }
            QTreeWidget::item:hover:!selected {
                background-color: #3a3a3a;
            }
        """)
        self.server_tree.setMinimumHeight(500)
        frame_layout.addWidget(self.server_tree)
        
        btn_layout = QHBoxLayout()
        self.add_btn_server = QPushButton("Add Server")
        if CONFIG_DATA["gradient_theme"] == True:
            self.add_btn_server.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 8px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.add_btn_server.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 8px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        self.add_btn_server.clicked.connect(self.show_add_server_dialog)
        btn_layout.addWidget(self.add_btn_server)
        btn_layout.addStretch()
        frame_layout.addLayout(btn_layout)
        frame_layout.addStretch()
        
        layout.addWidget(frame)
        layout.addStretch()

        self.load_servers()
        return tab

    def show_add_server_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Server")
        dlg.setFixedSize(400, 200)
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        self.server_name_input = QLineEdit()
        self.server_id_input = QLineEdit()
        
        self.server_name_input.setStyleSheet("padding: 8px; border-radius: 4px; background-color: #2d2d2d; color: white;")
        self.server_id_input.setStyleSheet("padding: 8px; border-radius: 4px; background-color: #2d2d2d; color: white;")
        
        form.addRow("Server Name:", self.server_name_input)
        form.addRow("Server ID:", self.server_id_input)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(lambda: self.add_server(
            self.server_name_input.text().strip(),
            self.server_id_input.text().strip()
        ))
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        dlg.exec()

    def handle_add_server(self, name, server_id):
        name = name.strip()
        server_id = server_id.strip()
        if name and server_id:
            self.add_server(name, server_id)

    def add_server(self, name, server_id):
        if not name or not server_id:
            return
            
        server_data = {
            "name": name,
            "id": server_id,
            "channels": [],
            "enabled": True
        }
        
        if not SERVERS_FILE.exists():
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            servers = [server_data]
        else:
            with open(SERVERS_FILE, "r", encoding="utf-8") as f:
                servers = json.load(f)
                servers.append(server_data)
        
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        
        self.load_servers()

    def remove_server(self, server_id):
        if not SERVERS_FILE.exists():
            return

        if server_id == "1186570213077041233":
            msg = QMessageBox(self)
            msg.setWindowTitle("Remove Maincord Server")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setText("You are about to remove the maincord server.")
            msg.setInformativeText(
                "maincord is the default server that everyone should be sniping in.\n\n"
                "Removing this server will prevent you from sniping any private servers\n"
                "posted in maincord's channels.\n\n"
                "Are you sure you want to remove this server (not recommended)?"
            )
            
            remove_btn = msg.addButton("Remove Anyway", QMessageBox.ButtonRole.AcceptRole)
            cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            msg.setDefaultButton(cancel_btn)
            
            msg.exec()
            
            if msg.clickedButton() != remove_btn:
                return
        
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            servers = json.load(f)
        
        servers = [s for s in servers if s["id"] != server_id]
        
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        
        self.load_servers()

    def edit_server_item(self, item, column):
        if column == 2:
            server_id = item.text(1)
            self.edit_server_channels(server_id)

    def edit_server_channels(self, server_id):
        if not SERVERS_FILE.exists():
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            servers = json.load(f)
            
        server = next((s for s in servers if s["id"] == server_id), None)
        if not server:
            return
            
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Edit Channels - {server['name']}")
        dlg.resize(600, 400)
        layout = QVBoxLayout(dlg)
        
        self.channels_table = QTableWidget()
        self.channels_table.setColumnCount(3)
        self.channels_table.setHorizontalHeaderLabels(["Channel Name", "Channel ID", ""])
        self.channels_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.channels_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.channels_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.channels_table.setColumnWidth(2, 40)
        self.channels_table.setStyleSheet("""
            QTableWidget {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
            }
            QHeaderView {
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QHeaderView::section {
                background-color: #3c3c3c;
                color: white;
                padding: 12px;
                border: none;
                font-weight: bold;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTableWidget::item {
                padding: 0px;
                border-bottom: 1px solid #3a3a3a;
            }
            QTableWidget::item:selected {
                background-color: #e8739f;
                color: #ffffff;
            }
            QLineEdit {
                background-color: #2d2d2d;
                color: #ffffff;
                border: 1px solid #e8739f;
                border-radius: 6px;
                padding: 4px;
                selection-background-color: #e8739f;
            }
            QTableWidget::viewport {
                border-radius: 8px;
                gridline-color: transparent;
            }
        """)
        self.channels_table.verticalHeader().setVisible(False)
        self.channels_table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.SelectedClicked)

        for channel in server["channels"]:
            self.add_channel_to_table(channel["name"], channel["id"])

        add_btn = QPushButton("Add Channel")
        if CONFIG_DATA["gradient_theme"] == True:
            add_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 8px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            add_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    padding: 8px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
        add_btn.clicked.connect(lambda: self.add_channel_dialog(server_id))
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(lambda: self.save_channels(server_id))
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        
        layout.addWidget(self.channels_table)
        layout.addWidget(add_btn)
        layout.addWidget(buttons)
        
        dlg.exec()

    def add_channel_dialog(self, server_id):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Channel")
        dlg.setFixedSize(400, 150)
        layout = QVBoxLayout(dlg)
        
        form = QFormLayout()
        channel_name = QLineEdit()
        channel_id = QLineEdit()
        
        channel_name.setStyleSheet("padding: 8px; border-radius: 4px; background-color: #2d2d2d; color: white;")
        channel_id.setStyleSheet("padding: 8px; border-radius: 4px; background-color: #2d2d2d; color: white;")
        
        form.addRow("Channel Name:", channel_name)
        form.addRow("Channel ID:", channel_id)
        layout.addLayout(form)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = channel_name.text().strip()
            cid = channel_id.text().strip()
            
            if name and cid:
                if cid == "1282554696032194593" and server_id == "1186570213077041233":
                    notice_shown = self.show_dismissible_notice(
                        "Others Channel Warning",
                        "The channel you're trying to add (ID: 1282554696032194593) is the others channel.\n\n"
                        "NOT RECOMMENDED TO SNIPE IN THIS CHANNEL\n\n"
                        "Only handout servers are posted in this channel. Sniping here may cause:\n"
                        "• A ton of false detections\n"
                        "• Wasted snipes on \"LF\" servers\n"
                        "• Unnecessary pauses and cooldowns\n\n"
                        "Are you sure you want to add this channel?",
                        "handout_channel_warning"
                    )
                    if not notice_shown:
                        return
                
                if cid in SNIPERMEOW_CHANNELS and server_id == SOL_SNIPER_SERVER_ID:
                    msg = QMessageBox(self)
                    msg.setWindowTitle("Warning: SniperMeow Channel")
                    msg.setIcon(QMessageBox.Icon.Warning)
                    msg.setText("It is not recommended that you snipe the channels where snipermeow sends messages.")
                    msg.setInformativeText(
                        "Those messages it sends are sniped directly from maincord.\n"
                        "You will 100% never join any server if you attempt to snipe these channels.\n"
                        "Please snipe maincord directly instead.\n\n"
                        "Are you sure you would like to continue and snipe these channels anyways?"
                    )
                    continue_btn = msg.addButton("Continue Anyway", QMessageBox.ButtonRole.AcceptRole)
                    cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                    msg.setDefaultButton(cancel_btn)
                    
                    msg.exec()
                    clicked_button = msg.clickedButton()
                    if clicked_button == continue_btn:
                        self.add_channel_to_table(name, cid)
                    return
                
                if cid in GLOBALMEOW_CHANNELS and not CONFIG_DATA.get("snipe_joinrbx_links", False) and server_id == SOL_SNIPER_SERVER_ID:
                    msg = QMessageBox(self)
                    msg.setWindowTitle("Notice: JoinRBX Required")
                    msg.setIcon(QMessageBox.Icon.Information)
                    msg.setText("Sniping globalmeow messages requires that you enable the Snipe JoinRBX Links feature.")
                    msg.setInformativeText(
                        "Would you like to enable the \"Snipe JoinRBX Links\" feature now?\n\n"
                        "This feature allows the sniper to properly handle and join JoinRBX links."
                    )
                    enable_btn = msg.addButton("Enable and Add Channel", QMessageBox.ButtonRole.AcceptRole)
                    cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                    msg.setDefaultButton(enable_btn)
                    
                    msg.exec()
                    clicked_button = msg.clickedButton()
                    if clicked_button == enable_btn:
                        CONFIG_DATA["snipe_joinrbx_links"] = True
                        self.snipe_joinrbx_links_cb.setChecked(True)
                        self.save_settings()
                        self.add_channel_to_table(name, cid)
                    return
                
                self.add_channel_to_table(name, cid)

    def add_channel_to_table(self, name, cid):
        row = self.channels_table.rowCount()
        self.channels_table.insertRow(row)
        
        name_item = QTableWidgetItem(name)
        name_item.setForeground(QColor("#ffffff"))
        name_item.setFlags(name_item.flags() | Qt.ItemFlag.ItemIsEditable)
        self.channels_table.setItem(row, 0, name_item)
        
        id_item = QTableWidgetItem(cid)
        id_item.setForeground(QColor("#ffffff"))
        id_item.setFlags(id_item.flags() | Qt.ItemFlag.ItemIsEditable)
        self.channels_table.setItem(row, 1, id_item)
        
        remove_btn = QPushButton()
        remove_btn.setFixedSize(24, 24)
        remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff5555;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #ff8888;
            }
        """)
        remove_svg = QSvgWidget(remove_btn)
        remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
            <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
            <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
        </svg>"""))
        remove_svg.setFixedSize(12, 12)
        remove_svg.move(6, 6)
        remove_btn_layout = QHBoxLayout(remove_btn)
        remove_btn_layout.setContentsMargins(0, 0, 0, 0)
        remove_btn.clicked.connect(lambda: self.remove_channel_from_table(row))
        self.channels_table.setCellWidget(row, 2, remove_btn)

    def remove_channel_from_table(self, row):
        self.channels_table.removeRow(row)

    def save_channels(self, server_id):
        if not SERVERS_FILE.exists():
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            servers = json.load(f)
            
        server = next((s for s in servers if s["id"] == server_id), None)
        if not server:
            return
            
        server["channels"] = []
        for row in range(self.channels_table.rowCount()):
            name_item = self.channels_table.item(row, 0)
            id_item = self.channels_table.item(row, 1)
            
            if name_item and id_item:
                name = name_item.text().strip()
                cid = id_item.text().strip()
                if name and cid:
                    server["channels"].append({
                        "name": name,
                        "id": cid
                    })
        
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        
        self.load_servers()

    def load_servers(self):
        logging.info("Loading servers data")
        if not SERVERS_FILE.exists():
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            with open(SERVERS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.default_servers, f)
            logging.info("Created empty servers file")
            return
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            servers = json.load(f)
            logging.info(f"Servers loaded: {servers}")
        kept = [x for x in servers if not (x.get("id") in RETIRED_SERVERS and not x.get("enabled", True))]
        if len(kept) != len(servers):  # a retired default nobody switched on: gone (one you turned on stays)
            servers = kept
            with open(SERVERS_FILE, "w", encoding="utf-8") as f:
                json.dump(servers, f)
            logging.info("Removed a retired default server (it was off)")
            
        self.server_tree.clear()
        for server in servers:
            item = QTreeWidgetItem(self.server_tree)
            
            enabled_checkbox = QCheckBox()
            enabled_checkbox.setChecked(server.get("enabled", True))
            enabled_checkbox.stateChanged.connect(lambda state, sid=server["id"]: self.toggle_server_enabled(sid, state))
            
            checkbox_widget = QWidget()
            checkbox_layout = QHBoxLayout(checkbox_widget)
            checkbox_layout.setContentsMargins(0, 0, 0, 0)
            checkbox_layout.addWidget(enabled_checkbox, alignment=Qt.AlignmentFlag.AlignCenter)
            
            self.server_tree.setItemWidget(item, 0, checkbox_widget)
            
            item.setText(1, server["name"])
            item.setText(2, server["id"])
            item.setForeground(1, QBrush(QColor("#ffffff")))
            item.setForeground(2, QBrush(QColor("#ffffff")))
            
            channels_widget = QWidget()
            channels_layout = QHBoxLayout(channels_widget)
            channels_layout.setContentsMargins(0, 0, 10, 0)
            channels_layout.setSpacing(10)

            label_container = QWidget()
            label_layout = QVBoxLayout(label_container)
            label_layout.setContentsMargins(0, 0, 0, 0)
            label_layout.setSpacing(0)

            channels_label = QLabel()
            channels_label.setText(", ".join([f"{ch['name']}" for ch in server["channels"]]) or "No channels")
            channels_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            channels_label.setStyleSheet("color: #ffffff; padding: 5px;")
            channels_label.setWordWrap(True)
            label_layout.addWidget(channels_label)

            channels_layout.addWidget(label_container, stretch=1)

            edit_btn = QPushButton()
            edit_btn.setFixedSize(32, 32)
            edit_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    border-radius: 6px;
                    border: none;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
            """)
            svg = QSvgWidget()
            svg.load(EDIT_SVG)
            svg.setFixedSize(16, 16)
            btn_layout = QHBoxLayout(edit_btn)
            btn_layout.setContentsMargins(0, 0, 0, 0)
            btn_layout.addWidget(svg, alignment=Qt.AlignmentFlag.AlignCenter)
            edit_btn.clicked.connect(lambda checked=False, sid=server["id"]: self.edit_server_channels(sid))
            channels_layout.addWidget(edit_btn, alignment=Qt.AlignmentFlag.AlignRight)
            
            remove_btn = QPushButton()
            remove_btn.setFixedSize(32, 32)
            remove_btn.setStyleSheet("""
                QPushButton {
                    background-color: #ff5555;
                    border-radius: 6px;
                    border: none;
                }
                QPushButton:hover {
                    background-color: #ff8888;
                }
            """)
            remove_svg = QSvgWidget()
            remove_svg.load(QByteArray(b"""<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="#fff" viewBox="0 0 16 16">
                <path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/>
                <path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/>
            </svg>"""))
            remove_svg.setFixedSize(16, 16)
            remove_btn_layout = QHBoxLayout(remove_btn)
            remove_btn_layout.setContentsMargins(0, 0, 0, 0)
            remove_btn_layout.addWidget(remove_svg, alignment=Qt.AlignmentFlag.AlignCenter)
            remove_btn.clicked.connect(lambda checked=False, sid=server["id"]: self.remove_server(sid))
            channels_layout.addWidget(remove_btn, alignment=Qt.AlignmentFlag.AlignRight)

            self.server_tree.setItemWidget(item, 3, channels_widget)
            self.server_tree.addTopLevelItem(item)

    def toggle_server_enabled(self, server_id, state):
        if not SERVERS_FILE.exists():
            return
            
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            servers = json.load(f)
        
        for server in servers:
            if server["id"] == server_id:
                server["enabled"] = (state == Qt.CheckState.Checked.value)
                break
        
        with open(SERVERS_FILE, "w", encoding="utf-8") as f:
            json.dump(servers, f, indent=4)
        
        logging.info(f"Server {server_id} enabled state changed to {state == Qt.CheckState.Checked.value}")

    def create_settings_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(30, 30, 30, 30)
        scroll_layout.setSpacing(20)

        frame = GradientFrame()
        frame.setStyleSheet("border-radius: 12px;")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)

        title = SectionHeader("Appearance")
        frame_layout.addWidget(title)
        
        form_layout = QFormLayout()
        form_layout.setVerticalSpacing(20)
        form_layout.setHorizontalSpacing(30)

        def add_checkbox_row(label_text, checkbox):
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(3)
            row_layout.addWidget(checkbox)
            label = QLabel(label_text)
            label.setStyleSheet("font-size: 16px; color: #e0e0e0; margin-left: 4px;")
            row_layout.addWidget(label)
            row_layout.addStretch()
            form_layout.addRow(row_widget)
        
        self.stillbackground_cb = QCheckBox()
        self.stillbackground_cb.setChecked(CONFIG_DATA["stillbackground"])
        add_checkbox_row("Still Background", self.stillbackground_cb)
        form_layout.addRow(self._help_text("Keeps the galaxy background still. Uses less CPU (performance increase for the UI)."))

        self.stars_cb = QCheckBox()
        self.stars_cb.setChecked(CONFIG_DATA.get("ui_stars", True))
        self.stars_cb.toggled.connect(self._on_stars_toggled)
        add_checkbox_row("Stars", self.stars_cb)
        form_layout.addRow(self._help_text("Shows the twinkling stars and shooting stars on the background. "
                                           "The Light theme never shows stars."))

        self.reduce_animations_cb = QCheckBox()
        self.reduce_animations_cb.setChecked(CONFIG_DATA.get("reduce_animations", False))
        self.reduce_animations_cb.toggled.connect(self._on_reduce_animations)
        add_checkbox_row("Reduce Animations", self.reduce_animations_cb)
        form_layout.addRow(self._help_text("Turns off the UI motion: sliding switches, page fades, smooth scrolling and menu animations. The background has its own Still Background switch."))

        transparency_row = QWidget()
        transparency_layout = QHBoxLayout(transparency_row)
        transparency_layout.setContentsMargins(0, 0, 0, 0)
        transparency_title = QLabel("UI Transparency")
        transparency_title.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        self.transparency_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.transparency_slider.setRange(0, 100)
        # Tall hit area + big round handle: presses land on the slider instead of dragging the window.
        self.transparency_slider.setMinimumHeight(32)
        self.transparency_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.transparency_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                height: 6px;
                background: #3a3a3a;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #e8739f;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                width: 20px;
                height: 20px;
                margin: -7px 0;
                border-radius: 10px;
                background: #ffffff;
                border: 3px solid #e8739f;
            }
            QSlider::handle:horizontal:hover {
                background: #f28db3;
            }
        """)
        self.transparency_slider.setValue(ui_transparency())
        self.transparency_value = QLabel(f"{ui_transparency()}%")
        self.transparency_value.setFixedWidth(45)
        self.transparency_value.setStyleSheet("font-size: 14px; color: #e0e0e0;")
        self.transparency_slider.valueChanged.connect(self._on_transparency_changed)
        self.transparency_slider.sliderReleased.connect(lambda: self._apply_transparency())  # once, after a drag
        transparency_layout.addWidget(transparency_title)
        transparency_layout.addWidget(self.transparency_slider, 1)
        transparency_layout.addWidget(self.transparency_value)
        form_layout.addRow(transparency_row)

        # Appearance: base theme (like Discord's Light/Ash/Dark/Onyx), accent colour, gradient.
        # The two hidden combos hold the choice (saved like any setting); the preview cards and swatches set them.
        self.appearance_combo = QComboBox()
        self.appearance_combo.addItems(APPEARANCES)
        self.appearance_combo.setCurrentText(CONFIG_DATA.get("ui_appearance", DEFAULT_APPEARANCE))
        self.accent_combo = QComboBox()
        self.accent_combo.addItems(list(ACCENTS) + ["Custom"])
        self.accent_combo.setCurrentText(CONFIG_DATA.get("ui_accent", DEFAULT_ACCENT))

        def picker_row(title, widgets, holder):
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(4)  # fits 6 theme cards at the default window width
            label = QLabel(title)
            label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
            label.setFixedWidth(130)
            row_layout.addWidget(label, 0, Qt.AlignmentFlag.AlignTop if len(widgets) > 0 and isinstance(widgets[0], ThemePreviewCard) else Qt.AlignmentFlag.AlignVCenter)
            for widget in widgets:
                row_layout.addWidget(widget)
            row_layout.addStretch()
            holder.setParent(row)
            holder.hide()
            form_layout.addRow(row)

        self.theme_cards = [ThemePreviewCard(name) for name in APPEARANCES]
        for card in self.theme_cards:
            card.clicked.connect(lambda _, c=card: self.appearance_combo.setCurrentText(c.appearance))
        picker_row("Theme", self.theme_cards, self.appearance_combo)
        self.accent_swatches = [AccentSwatch(name) for name in ACCENTS]
        for swatch in self.accent_swatches:
            swatch.clicked.connect(lambda _, w=swatch: self.accent_combo.setCurrentText(w.accent_name))
        self.custom_swatch = CustomColorSwatch()
        self.custom_swatch.clicked.connect(self._pick_custom_accent)
        self.accent_swatches.append(self.custom_swatch)
        picker_row("Accent color", self.accent_swatches, self.accent_combo)
        self._sync_theme_pickers()
        self.gradient_cb = QCheckBox()
        self.gradient_cb.setChecked(CONFIG_DATA.get("ui_gradient", True))
        add_checkbox_row("Gradient", self.gradient_cb)
        form_layout.addRow(self._help_text("Gradients on the background, glass panels, buttons, switches and selectors. "
                                           "Off makes everything flat, with a plain one-colour background."))

        # Font and size sit with the other look settings, lined up like the Theme row.
        font_input_css = """
            QComboBox { background-color: #2d2d2d; color: #e0e0e0; border: 1px solid #444; border-radius: 8px;
                        padding: 6px 12px; font-size: 14px; }
        """
        font_row = QWidget()
        font_row_layout = QHBoxLayout(font_row)
        font_row_layout.setContentsMargins(0, 0, 0, 0)
        font_row_layout.setSpacing(10)
        font_label = QLabel("Font")
        font_label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        font_label.setFixedWidth(130)
        self.font_combo = FontPicker(CONFIG_DATA.get("ui_font_family"))  # starts from the saved font
        self.font_combo.setStyleSheet(font_input_css)
        self.font_combo.setFixedSize(220, 36)
        size_label = QLabel("Size")
        size_label.setStyleSheet("font-size: 16px; color: #e0e0e0; margin-left: 12px;")
        self.font_size_combo = QComboBox()  # click to pick a size
        self.font_size_combo.addItems([f"{size} pt" for size in range(7, 25)])
        self.font_size_combo.setCurrentText(f"{ui_font_size()} pt")
        self.font_size_combo.setMaxVisibleItems(18)
        self.font_size_combo.setFixedSize(110, 36)
        self.font_size_combo.setStyleSheet(font_input_css)
        for widget in (font_label, self.font_combo, size_label, self.font_size_combo):
            font_row_layout.addWidget(widget)
        font_row_layout.addStretch()
        form_layout.addRow(font_row)
        form_layout.addRow(self._help_text(f"Font and size change right away for the whole app (default: DM Sans, {DEFAULT_FONT_SIZE} pt)."))
        # Connected after both exist, so the handler can read both.
        self.font_combo.currentFontChanged.connect(self._on_font_changed)
        self.font_size_combo.currentIndexChanged.connect(self._on_font_changed)

        wallpaper_row = QWidget()
        wallpaper_layout = QHBoxLayout(wallpaper_row)
        wallpaper_layout.setContentsMargins(0, 0, 0, 0)
        wallpaper_layout.setSpacing(10)
        wallpaper_label = QLabel("Wallpaper")
        wallpaper_label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        wallpaper_label.setFixedWidth(130)
        self.wallpaper_strip = WallpaperStrip()
        self._rebuild_wallpaper_thumbs()
        choose_btn = QPushButton("Custom")
        choose_btn.setFixedHeight(34)
        choose_btn.setStyleSheet(SECONDARY_BUTTON_CSS)
        choose_btn.clicked.connect(self._choose_wallpaper)
        self.wallpaper_clear_btn = QPushButton("Use galaxy")
        self.wallpaper_clear_btn.setFixedHeight(34)
        self.wallpaper_clear_btn.setStyleSheet(SECONDARY_BUTTON_CSS)
        self.wallpaper_clear_btn.clicked.connect(lambda: self._set_wallpaper(""))
        self.wallpaper_name = QLabel()
        self.wallpaper_name.setStyleSheet("font-size: 13px; color: #bbbbbb;")
        self.wallpaper_clear_btn.hide()  # the Galaxy thumbnail does this now
        self.wallpaper_name.hide()
        wallpaper_layout.addWidget(wallpaper_label, 0, Qt.AlignmentFlag.AlignTop)
        wallpaper_layout.addWidget(self.wallpaper_strip, 1)
        wallpaper_layout.addWidget(choose_btn, 0, Qt.AlignmentFlag.AlignTop)
        form_layout.addRow(wallpaper_row)
        self._show_wallpaper_name()

        # General app settings get their own card (add_checkbox_row adds to whichever form_layout is current).
        frame_layout.addLayout(form_layout)
        scroll_layout.addWidget(frame)
        frame = GradientFrame()
        frame.setStyleSheet("border-radius: 12px;")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        frame_layout.addWidget(SectionHeader("General"))
        form_layout = QFormLayout()
        form_layout.setVerticalSpacing(20)
        form_layout.setHorizontalSpacing(30)
        self.appearance_combo.currentTextChanged.connect(self._on_appearance_changed)
        self.accent_combo.currentTextChanged.connect(self._on_appearance_changed)
        self.gradient_cb.toggled.connect(self._on_appearance_changed)

        self.snipe_sound_cb = QCheckBox()
        self.snipe_sound_cb.setChecked(CONFIG_DATA.get("snipe_sound", True))
        add_checkbox_row("Sound on Snipe", self.snipe_sound_cb)
        form_layout.addRow(self._help_text("Plays a short sound when a snipe is found, so you notice it even with the window hidden."))

        self.notify_cb = QCheckBox()
        self.notify_cb.setChecked(CONFIG_DATA["toast_notifications"])
        add_checkbox_row("Toast Notifications", self.notify_cb)




        # Not shown: the app no longer connects to the dashboard's Active Snipers board.

        bot_buttons = QWidget()
        bot_buttons_layout = QHBoxLayout(bot_buttons)
        bot_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.bot_connect_btn = QPushButton("Connect Bot")
        self.bot_connect_btn.setFixedSize(150, 35)
        self.webhook_test_btn = QPushButton("Send Test Message")
        self.webhook_test_btn.setFixedSize(180, 35)
        self.webhook_test_btn.setStyleSheet("""
            QPushButton {
                background-color: #e8739f;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #f28db3;
            }
            QPushButton:disabled {
                background-color: #555;
                color: #aaa;
            }
        """)
        self.bot_connect_btn.setStyleSheet(self.webhook_test_btn.property("_base_css"))
        self.webhook_test_btn.clicked.connect(self.send_test_webhook)
        self.webhook_test_result_signal.connect(self._on_webhook_test_result)
        self.bot_connect_btn.clicked.connect(self.connect_snipe_bot)
        bot_buttons_layout.setSpacing(10)
        bot_label = QLabel("Snipe bot")
        bot_label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
        bot_label.setFixedWidth(130)
        bot_buttons_layout.addWidget(bot_label)
        bot_buttons_layout.addWidget(self.bot_connect_btn)
        self.bot_connect_btn.setText("Reconnect Bot")
        bot_buttons_layout.addWidget(self.webhook_test_btn)
        self.bot_status_label = QLabel("Bot: offline")
        self.bot_status_label.setStyleSheet("font-size: 13px; color: #bbbbbb; margin-left: 8px;")
        bot_buttons_layout.addWidget(self.bot_status_label)
        bot_buttons_layout.addStretch()
        form_layout.addRow(bot_buttons)

        webhook_note = QLabel("The TERVA bot posts each snipe with Mark as Real / Strike as Bait / Blacklist User buttons "
                              "(only the person who sniped can use them), and replies when the poster edits or deletes the message.")
        webhook_note.setWordWrap(True)
        webhook_note.setStyleSheet("font-size: 12px; color: #bbbbbb;")
        form_layout.addRow(webhook_note)



        frame_layout.addLayout(form_layout)

        self.save_btn = QPushButton("Save Settings")
        self.save_btn.setFixedHeight(45)
        if CONFIG_DATA["gradient_theme"] == True:
            self.save_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 500;
                    font-size: 16px;
                    border-radius: 8px;
                }
                    QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
            """)
        else:
            self.save_btn.setStyleSheet("""
                QPushButton {
                    background-color: #b04e86;
                    color: white;
                    font-weight: 500;
                    font-size: 16px;
                    border-radius: 8px;
                }
                    QPushButton:hover {
                    background-color: #c25e96;
                }
            """)
        self.save_btn.clicked.connect(self.save_settings_btn)
        frame_layout.addWidget(self.save_btn)

        scroll_layout.addWidget(frame)

        tap_frame = GradientFrame()
        tap_frame.setStyleSheet("border-radius: 12px;")
        tap_frame_layout = QVBoxLayout(tap_frame)
        tap_frame_layout.setContentsMargins(20, 20, 20, 20)
        
        tap_title = SectionHeader("1-Tap Hotkeys")
        tap_frame_layout.addWidget(tap_title)
        
        tap_desc = QLabel("Executes the attached action once when the hotkey is pressed.")
        tap_desc.setWordWrap(True)
        tap_desc.setStyleSheet("font-size: 13px; color: #d0d0d0; margin-bottom: 12px;")
        tap_frame_layout.addWidget(tap_desc)

        def create_hotkey_row(label_text, checkbox, key_label, key_value, duration_input=None):
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(15)
            
            row_layout.addWidget(checkbox)
            
            label = QLabel(label_text)
            label.setStyleSheet("font-size: 16px; color: #e0e0e0;")
            row_layout.addWidget(label)
            
            if duration_input:
                duration_layout = QHBoxLayout()
                duration_layout.setSpacing(5)
                duration_label = QLabel("Duration (in seconds):")
                duration_label.setStyleSheet("font-size: 12px; color: #e0e0e0; margin-left: 10px;")
                duration_layout.addWidget(duration_label)
                duration_layout.addWidget(duration_input)
                row_layout.addLayout(duration_layout)
            
            row_layout.addStretch()
            
            key_display = QLabel(key_value)
            key_display.setStyleSheet("""
                QLabel {
                    background-color: #2d2d2d;
                    border: 1px solid #444;
                    border-radius: 6px;
                    padding: 8px 12px;
                    font-size: 14px;
                    color: #e0e0e0;
                    min-width: 60px;
                    text-align: center;
                }
            """)
            row_layout.addWidget(key_display)
            
            assign_btn = QPushButton("Assign")
            assign_btn.setFixedSize(120, 35)
            assign_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    border-radius: 6px;
                    font-weight: bold;
                    font-size: 12px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
                QPushButton:pressed {
                    background-color: #cf5f8a;
                }
                QPushButton:disabled {
                    background-color: #9e5675;
                }
            """)
            row_layout.addWidget(assign_btn)
            
            return row_widget, key_display, assign_btn

        self.hk1_cb = QCheckBox()
        self.hk1_cb.setChecked(CONFIG_DATA["open_roblox_toggle"])
        hk1_row, self.hk1_display, self.hk1_assign_btn = create_hotkey_row(
            "Join Random Server", self.hk1_cb, "Key:", CONFIG_DATA["open_roblox"]
        )
        tap_frame_layout.addWidget(hk1_row)

        self.pause_duration_input = QLineEdit()
        self.pause_duration_input.setText(str(CONFIG_DATA["pause_duration"]))
        self.pause_duration_input.setFixedSize(70, 30)
        self.pause_duration_input.setStyleSheet("""
            QLineEdit {
                background-color: #2d2d2d;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
            }
        """)
        self.pause_duration_input.setValidator(QIntValidator(1, 3600))

        self.hk2_cb = QCheckBox()
        self.hk2_cb.setChecked(CONFIG_DATA["stop_sniper_toggle"])
        hk2_row, self.hk2_display, self.hk2_assign_btn = create_hotkey_row(
            "Pause Sniper", self.hk2_cb, "Key:", CONFIG_DATA["stop_sniper"], self.pause_duration_input
        )
        tap_frame_layout.addWidget(hk2_row)

        self.hk3_cb = QCheckBox()
        self.hk3_cb.setChecked(CONFIG_DATA["toggle_sniper_toggle"])
        hk3_row, self.hk3_display, self.hk3_assign_btn = create_hotkey_row(
            "Toggle Sniper (Will Resume Sniping if Paused)", self.hk3_cb, "Key:", CONFIG_DATA["toggle_sniper"]
        )
        tap_frame_layout.addWidget(hk3_row)

        scroll_layout.addWidget(tap_frame)

        hold_frame = GradientFrame()
        hold_frame.setStyleSheet("border-radius: 12px;")
        hold_frame_layout = QVBoxLayout(hold_frame)
        hold_frame_layout.setContentsMargins(20, 20, 20, 20)
        
        hold_title = SectionHeader("Hold Hotkeys")
        hold_frame_layout.addWidget(hold_title)
        
        hold_desc = QLabel("Executes the attached action continuously while the hotkey is held down.\nThese keys are required to be held down to execute their function properly.")
        hold_desc.setWordWrap(True)
        hold_desc.setStyleSheet("font-size: 13px; color: #d0d0d0; margin-bottom: 12px;")
        hold_frame_layout.addWidget(hold_desc)

        self.hk4_cb = QCheckBox()
        self.hk4_cb.setChecked(CONFIG_DATA["loading_asset_skipper_toggle"])
        hk4_row, self.hk4_display, self.hk4_assign_btn = create_hotkey_row(
            "Loading Asset Skipper", self.hk4_cb, "Key:", CONFIG_DATA["loading_asset_skipper"]
        )
        hold_frame_layout.addWidget(hk4_row)

        self.hk5_cb = QCheckBox()
        self.hk5_cb.setChecked(CONFIG_DATA["main_menu_skipper_toggle"])
        hk5_row, self.hk5_display, self.hk5_assign_btn = create_hotkey_row(
            "Play Button Skipper", self.hk5_cb, "Key:", CONFIG_DATA["main_menu_skipper"]
        )
        hold_frame_layout.addWidget(hk5_row)

        scroll_layout.addWidget(hold_frame)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)

        self.assigning_hotkey = None
        self.hk1_assign_btn.clicked.connect(lambda: self.start_key_assignment(1))
        self.hk2_assign_btn.clicked.connect(lambda: self.start_key_assignment(2))
        self.hk3_assign_btn.clicked.connect(lambda: self.start_key_assignment(3))
        self.hk4_assign_btn.clicked.connect(lambda: self.start_key_assignment(4))
        self.hk5_assign_btn.clicked.connect(lambda: self.start_key_assignment(5))

        return tab


    def create_history_tab(self):
        # Every snipe the sniper caught (last 200, kept across restarts). Double-click a row to open the message.
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        frame = GradientFrame()
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        header = SectionHeader("Snipe history")
        clear_btn = QPushButton("Clear History")
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(SECONDARY_BUTTON_CSS)
        clear_btn.clicked.connect(self._clear_snipe_history)
        header.row.addWidget(clear_btn)  # same row as the title, like the other pages
        frame_layout.addWidget(header)
        self.history_summary = QLabel()
        self.history_summary.setStyleSheet("font-size: 13px; color: #bbbbbb;")
        frame_layout.addWidget(self.history_summary)
        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(["Time", "Biome", "Keyword", "Poster", "Joined", "Vote", "Duplicate"])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history_table.setShowGrid(False)
        self.history_table.setAlternatingRowColors(True)
        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in (0, 4, 5, 6):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.history_table.setStyleSheet("""
            QTableWidget { background-color: #2d2d2d; alternate-background-color: #333333; color: #e0e0e0;
                           border: 1px solid #444; border-radius: 8px; font-size: 13px; }
            QTableWidget::item { padding: 6px 8px; }
            QTableWidget::item:selected { background-color: #e8739f; color: white; }
            QHeaderView::section { background-color: #3a3a3a; color: #e0e0e0; border: none; padding: 8px; font-size: 13px; font-weight: 600; }
        """)
        self.history_table.cellDoubleClicked.connect(self._open_history_row)
        self.history_empty = QLabel("No snipes yet. Snipes appear here as soon as the sniper catches one.")
        self.history_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.history_empty.setStyleSheet("font-size: 14px; color: #bbbbbb; padding: 40px;")
        frame_layout.addWidget(self.history_table, 1)
        frame_layout.addWidget(self.history_empty, 1)  # the empty message takes the free space, not the header
        layout.addWidget(frame)
        self._history_version = None
        self._history_timer = QTimer(tab)
        self._history_timer.timeout.connect(self._refresh_history)
        self._history_timer.start(1000)
        self._refresh_history()
        return tab

    def _refresh_history(self):
        if self._history_version == SNIPE_HISTORY_VERSION[0] and self.history_table.rowCount() == len(SNIPE_HISTORY):
            return
        self._history_version = SNIPE_HISTORY_VERSION[0]
        snipes = sorted(SNIPE_HISTORY.values(), key=lambda i: i["detected_at"], reverse=True)
        self.history_table.setRowCount(len(snipes))
        joined = sum(1 for i in snipes if i.get("joined"))
        self.history_summary.setText(f"{plural(len(snipes), 'snipe')} · {joined} joined · "
                                     f"{sum(1 for i in snipes if i.get('duplicate'))} duplicates" if snipes else "")
        for row, info in enumerate(snipes):
            voted = info.get("voted") or set()
            vote = "Blacklisted" if "blacklist" in voted else "Real" if "real" in voted else "Bait" if "bait" in voted else "—"
            values = [info["detected_at"].astimezone().strftime("%b %d  %I:%M %p"), info.get("category") or "?",
                      info.get("keyword") or "—", f"@{info['author_username']}" if info.get("author_username") else "—",
                      "Yes" if info.get("joined") else "No" if "joined" in info else "—", vote,
                      "Yes" if info.get("duplicate") else "—"]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, info.get("jump_url"))
                self.history_table.setItem(row, column, item)
        self.history_table.setVisible(bool(snipes))
        self.history_empty.setVisible(not snipes)

    def _open_history_row(self, row, column):
        item = self.history_table.item(row, 0)
        url = item.data(Qt.ItemDataRole.UserRole) if item else None
        if url:
            webbrowser.open(url)

    def _clear_snipe_history(self):
        if QMessageBox.question(self, "Clear history", "Remove all snipes from the history? "
                                "(Votes on old posts won't work afterwards.)") == QMessageBox.StandardButton.Yes:
            SNIPE_HISTORY.clear()
            save_snipe_history()
            self._refresh_history()

    def create_logs_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        frame = GradientFrame()
        frame.setStyleSheet("border-radius: 12px;")
        frame.setMinimumHeight(600)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        frame_layout.setSpacing(15)

        title = SectionHeader("Logs")
        title.setContentsMargins(0, 0, 0, 10)
        frame_layout.addWidget(title)

        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(20)
        filter_layout.setContentsMargins(0, 0, 0, 15)

        filter_label = QLabel("Filter:")
        filter_label.setStyleSheet("font-size: 14px; color: #e0e0e0; font-weight: 500;")
        filter_layout.addWidget(filter_label)

        self.info_checkbox = QCheckBox("INFO")
        self.info_checkbox.setChecked(True)
        self.info_checkbox.setStyleSheet("color: #f2a0bf; font-size: 13px;")
        self.info_checkbox.stateChanged.connect(self.update_log_filter)
        filter_layout.addWidget(self.info_checkbox)

        self.warning_checkbox = QCheckBox("WARNING")
        self.warning_checkbox.setChecked(True)
        self.warning_checkbox.setStyleSheet("color: #ffb84a; font-size: 13px;")
        self.warning_checkbox.stateChanged.connect(self.update_log_filter)
        self.logs_search = QLineEdit()
        self.logs_search.setPlaceholderText("Search logs (Ctrl+F)")
        self.logs_search.setFixedWidth(220)
        self.logs_search.textChanged.connect(self.update_log_filter)
        filter_layout.addWidget(self.warning_checkbox)

        self.error_checkbox = QCheckBox("ERROR")
        self.error_checkbox.setChecked(True)
        self.error_checkbox.setStyleSheet("color: #ff6b6b; font-size: 13px;")
        self.error_checkbox.stateChanged.connect(self.update_log_filter)
        filter_layout.addWidget(self.error_checkbox)

        filter_layout.addStretch()

        clear_btn = QPushButton("Clear Logs")
        clear_btn.setFixedHeight(32)
        clear_btn.setFixedWidth(110)
        if CONFIG_DATA["gradient_theme"]:
            clear_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QPushButton:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #cf5f8a, stop:1 #943f72);
                }
            """)
        else:
            clear_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
                QPushButton:pressed {
                    background-color: #cf5f8a;
                }
            """)
        clear_btn.clicked.connect(self.clear_logs)
        filter_layout.addWidget(clear_btn)

        export_btn = QPushButton("Export Logs")
        export_btn.setFixedHeight(32)
        export_btn.setFixedWidth(120)
        if CONFIG_DATA["gradient_theme"]:
            export_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QPushButton:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #cf5f8a, stop:1 #943f72);
                }
            """)
        else:
            export_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
                QPushButton:pressed {
                    background-color: #cf5f8a;
                }
            """)
        export_btn.clicked.connect(self.export_logs)
        filter_layout.addWidget(export_btn)

        open_dir_btn = QPushButton("Open Logs")
        open_dir_btn.setFixedHeight(32)
        open_dir_btn.setFixedWidth(110)
        if CONFIG_DATA["gradient_theme"]:
            open_dir_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #e8739f, stop:1 #b04e86);
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QPushButton:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #cf5f8a, stop:1 #943f72);
                }
            """)
        else:
            open_dir_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e8739f;
                    color: white;
                    font-weight: 500;
                    font-size: 12px;
                    border-radius: 6px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #f28db3;
                }
                QPushButton:pressed {
                    background-color: #cf5f8a;
                }
            """)
        open_dir_btn.clicked.connect(self.open_logs_directory)
        filter_layout.addWidget(open_dir_btn)

        frame_layout.addLayout(filter_layout)

        self.logs_table = QTableWidget()
        self.logs_table.setColumnCount(3)
        self.logs_table.setHorizontalHeaderLabels(["Time", "Level", "Message"])
        self.logs_table.setColumnWidth(0, 90)
        self.logs_table.setColumnWidth(1, 80)
        self.logs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.logs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.logs_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.logs_table.verticalHeader().setVisible(False)
        self.logs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.logs_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.logs_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.logs_table.setAlternatingRowColors(True)
        self.logs_table.setShowGrid(False)

        if CONFIG_DATA["gradient_theme"]:
            scrollbar_handle = "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e8739f, stop:1 #b04e86);"
            scrollbar_hover = "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f28db3, stop:1 #c25e96);"
        else:
            scrollbar_handle = "background-color: #e8739f;"
            scrollbar_hover = "background-color: #f28db3;"
        
        table_stylesheet = f"""
            QTableWidget {{
                background-color: #2a2a2a;
                alternate-background-color: #252525;
                gridline-color: #3a3a3a;
                color: #e0e0e0;
                border: 1px solid #444;
                border-radius: 8px;
            }}
            QTableWidget::item {{
                padding: 8px;
                border-bottom: 1px solid #3a3a3a;
            }}
            QTableWidget::item:selected {{
                background-color: #e8739f;
                color: white;
            }}
            QHeaderView {{
                background-color: #3c3c3c;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }}
            QHeaderView::section {{
                background-color: #3c3c3c;
                color: white;
                padding: 12px;
                border: none;
                font-weight: bold;
                font-size: 12px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }}
            QHeaderView::section:first {{
                border-top-left-radius: 8px;
            }}
            QHeaderView::section:last {{
                border-top-right-radius: 8px;
            }}
            QScrollBar:vertical {{
                background-color: #2a2a2a;
                width: 12px;
                border-radius: 6px;
            }}
            QScrollBar::handle:vertical {{
                {scrollbar_handle}
                border-radius: 6px;
                min-height: 20px;
            }}
            QScrollBar::handle:vertical:hover {{
                {scrollbar_hover}
            }}
            QScrollBar::add-line:vertical {{
                border: none;
                background: none;
            }}
            QScrollBar::sub-line:vertical {{
                border: none;
                background: none;
            }}
            QScrollBar:horizontal {{
                background-color: #2a2a2a;
                height: 12px;
                border-radius: 6px;
            }}
            QScrollBar::handle:horizontal {{
                {scrollbar_handle}
                border-radius: 6px;
                min-width: 20px;
            }}
            QScrollBar::handle:horizontal:hover {{
                {scrollbar_hover}
            }}
            QScrollBar::add-line:horizontal {{
                border: none;
                background: none;
            }}
            QScrollBar::sub-line:horizontal {{
                border: none;
                background: none;
            }}
        """
        self.logs_table.setStyleSheet(table_stylesheet)

        frame_layout.addWidget(self.logs_table)

        layout.addWidget(frame)
        layout.addStretch()

        log_emitter.log_signal.connect(self.add_log_entry)
        if not log_emitter.isRunning():
            log_emitter.start()

        self.log_entries = []
        self.load_session_log()  # this session so far: lines logged before the page was opened were never shown

        return tab

    LOG_LINE = re.compile(r"^\d{4}-\d{2}-\d{2} (\d{2}:\d{2}:\d{2}),\d{3} - (?:V[\d.]+ - )?([A-Z]+) - (.*)$")

    def load_session_log(self):
        """What this session has logged so far (the page used to start empty and show only what came after it was
        opened, so everything from Start sniping on was missing)."""
        try:
            with open(LOGS_DIR / log_filename, encoding="utf-8", errors="replace") as fh:
                raw = fh.read().split("\n")
        except Exception as e:
            logging.debug(f"Logs page: this session's file couldn't be read ({type(e).__name__})")
            return
        entries = []
        for line in raw:
            found = self.LOG_LINE.match(line)
            if found:
                entries.append({"timestamp": found.group(1), "level": found.group(2), "message": found.group(3)})
            elif line.startswith("    ") and entries:  # a line continued on the next ones (the environment block)
                entries[-1]["message"] += "\n" + line
        entries = entries[-self.LOG_LINES_KEPT:]
        self.logs_table.setRowCount(0)
        for entry in reversed(entries):  # newest on top; log_entries itself stays oldest-first
            if self._log_visible(entry):
                self._append_log_row(entry)
        self.log_entries = entries

    LOG_LINES_KEPT = 5000

    def add_log_entry(self, timestamp, level, message):
        # One new row per line (rebuilding the whole table for every line made the UI slower and slower).
        entry = {'timestamp': timestamp, 'level': level, 'message': message}
        self.log_entries.append(entry)
        if len(self.log_entries) > self.LOG_LINES_KEPT:
            del self.log_entries[:len(self.log_entries) - self.LOG_LINES_KEPT]
        if self._log_visible(entry):
            bar = self.logs_table.verticalScrollBar()
            scrolled = bar.value()
            self._append_log_row(entry, 0)  # newest on top
            if scrolled:  # reading further down: keep the same lines in view instead of sliding them by a row
                bar.setValue(scrolled + self.logs_table.rowHeight(0))
            if self.logs_table.rowCount() > self.LOG_LINES_KEPT:
                self.logs_table.removeRow(self.logs_table.rowCount() - 1)  # the oldest is at the bottom

    def _log_visible(self, entry):
        level = entry['level']
        if (level == 'INFO' and not self.info_checkbox.isChecked()) or \
           (level == 'WARNING' and not self.warning_checkbox.isChecked()) or \
           (level == 'ERROR' and not self.error_checkbox.isChecked()):
            return False
        query = self.logs_search.text().strip().lower() if hasattr(self, "logs_search") else ""
        return not query or query in entry['message'].lower()

    def update_log_filter(self):
        show_info = self.info_checkbox.isChecked()
        show_warning = self.warning_checkbox.isChecked()
        show_error = self.error_checkbox.isChecked()

        scroll_value = self.logs_table.verticalScrollBar().value()
        self.logs_table.setRowCount(0)

        for entry in reversed(self.log_entries):  # newest on top
            if self._log_visible(entry):
                self._append_log_row(entry)
        self.logs_table.verticalScrollBar().setValue(scroll_value)

    def _append_log_row(self, entry, row=None):
        level = entry['level']
        if True:
            row = self.logs_table.rowCount() if row is None else row
            self.logs_table.insertRow(row)

            time_item = QTableWidgetItem(entry['timestamp'])
            time_item.setForeground(QColor("#888888"))
            time_item.setFont(QFont("Consolas", 11))
            self.logs_table.setItem(row, 0, time_item)

            level_item = QTableWidgetItem(level)
            level_item.setFont(QFont("Consolas", 11))
            if level == 'INFO':
                level_item.setForeground(QColor("#f2a0bf"))
            elif level == 'WARNING':
                level_item.setForeground(QColor("#ffb84a"))
            elif level == 'ERROR':
                level_item.setForeground(QColor("#ff6b6b"))
            self.logs_table.setItem(row, 1, level_item)

            message_item = QTableWidgetItem(entry['message'])
            message_item.setFont(QFont("Consolas", 11))
            message_item.setForeground(QColor("#e0e0e0"))
            message_item.setToolTip(entry['message'])
            self.logs_table.setItem(row, 2, message_item)

    def clear_logs(self):
        self.log_entries.clear()
        self.logs_table.setRowCount(0)

    def export_logs(self):
        try:
            current_log_file = LOGS_DIR / log_filename
            if not current_log_file.exists():
                QMessageBox.warning(self, "Export Logs", "No log file found to export.")
                return
            
            save_path, _ = QFileDialog.getSaveFileName(
                self,
                "Export Logs",
                str(current_log_file),
                f"Log Files (*.log);;All Files (*)"
            )
            
            if save_path:
                shutil.copy2(str(current_log_file), save_path)
                QMessageBox.information(self, "Export Logs", f"Logs exported successfully to:\n{save_path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export logs:\n{str(e)}")

    def open_logs_directory(self):
        try:
            logs_path = str(LOGS_DIR)
            
            if platform.system() == "Windows":
                os.startfile(logs_path)
            elif platform.system() == "Darwin":  # macOS
                subprocess.Popen(["open", logs_path])
            else:
                logging.error(f"Unsupported OS: {platform.system()}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to open logs directory:\n{str(e)}")

    def create_credits_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        scroll_layout = QVBoxLayout(content)
        scroll_layout.setContentsMargins(10, 10, 10, 10)
        scroll_layout.setSpacing(24)

        def create_svg_icon(svg_bytes, url, username, platform):
            container = QWidget()
            container_layout = QVBoxLayout(container)
            container_layout.setContentsMargins(0, 0, 0, 0)
            container_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            svg_widget = QSvgWidget()
            svg_widget.load(ink_svg(svg_bytes))
            svg_widget.setProperty("_ds", True)  # re-tinted on theme changes
            svg_widget.restyle = lambda: svg_widget.load(ink_svg(svg_bytes))
            svg_widget.setFixedSize(28, 28)
            svg_widget.setCursor(Qt.CursorShape.PointingHandCursor)
            def open_url(event):
                if url:
                    webbrowser.open(url)
                else:  # no profile link (e.g. only a Discord username): copy the username instead
                    QApplication.clipboard().setText(username)
                    QToolTip.showText(event.globalPosition().toPoint(), f"Copied @{username}")
            svg_widget.mousePressEvent = open_url

            overlay_layout = QHBoxLayout()
            overlay_layout.setContentsMargins(0, 0, 0, 0)
            overlay_layout.addWidget(svg_widget)
            
            container_layout.addLayout(overlay_layout)
            
            platform_name = platform.capitalize()
            if platform == "discord_srv":
                platform_name = "Discord"
            icon = ""
            if platform != "website" and platform != "discord_srv":
                icon = "@"
            container.setToolTip(f"🔗 {icon}{username} - {platform_name}")
            
            return container

        def create_rounded_pixmap(path, size, radius=12):
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                return QPixmap()
            
            rounded = QPixmap(size, size)
            rounded.fill(Qt.GlobalColor.transparent)
            
            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            
            path = QPainterPath()
            path.addRoundedRect(0, 0, size, size, radius, radius)
            painter.setClipPath(path)
            
            scaled = pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(0, 0, scaled)
            painter.end()
            
            return rounded

        def create_profile_card(img_path, name, quote, icons):
            frame = GradientFrame()
            frame.setFixedHeight(220)
            frame.setStyleSheet("border-radius: 16px;")
            layout = QHBoxLayout(frame)
            layout.setContentsMargins(24, 16, 24, 16)
            layout.setSpacing(24)
            layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            img_label = QLabel()
            rounded_pixmap = create_rounded_pixmap(img_path, 180, 16)
            img_label.setPixmap(rounded_pixmap)
            img_label.setFixedSize(180, 180)
            img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img_label.setStyleSheet("background-color: transparent;")

            info_frame = QFrame()
            info_frame.setStyleSheet("""
                QFrame {
                    background-color: rgba(30,30,30,180);
                    border-radius: 12px;
                }
                QLabel {
                    background-color: transparent;
                }
            """)
            info_layout = QVBoxLayout(info_frame)
            info_layout.setContentsMargins(18, 12, 18, 12)
            info_layout.setSpacing(10)

            name_label = DSLabel(name, "subtitle", weight=DS.WEIGHT_BOLD)  # theme text colours: readable on Light too
            quote_label = DSLabel(f"“{quote}”", "body", "secondary")
            quote_label.setWordWrap(True)

            icons_layout = QHBoxLayout()
            icons_layout.setSpacing(12)
            for icon_widget in icons:
                icons_layout.addWidget(icon_widget)
            icons_layout.addStretch()

            info_layout.addWidget(name_label)
            info_layout.addWidget(quote_label)
            info_layout.addLayout(icons_layout)
            info_layout.addStretch()

            layout.addWidget(img_label)
            layout.addWidget(info_frame)
            return frame

        # Sol Sniper V3's authors: this app was rebuilt from their open-source code (their links as in Sol Sniper V3).
        vex_icons = [
            create_svg_icon(DISCORD_SVG, "https://discord.com/users/1018875765565177976", "vex.sys", "discord"),
            create_svg_icon(ROBLOX_SVG, "https://www.roblox.com/users/682980257/profile", "vex_coder", "roblox"),
            create_svg_icon(GITHUB_SVG, "https://github.com/vexsyx", "vexsyx", "github"),
        ]
        scroll_layout.addWidget(create_profile_card(
            resource_path("vex.png"), "vex", "Creator of Sol Sniper V3, which TERVA was rebuilt from", vex_icons))
        yeswe_icons = [
            create_svg_icon(DISCORD_SVG, "https://discord.com/users/463575384961581066", "yeswe", "discord"),
            create_svg_icon(ROBLOX_SVG, "https://www.roblox.com/users/551612000/profile", "or472", "roblox"),
            create_svg_icon(GITHUB_SVG, "https://github.com/the2727", "the2727", "github"),
        ]
        scroll_layout.addWidget(create_profile_card(
            resource_path("yeswe.png"), "yeswe", "Sol Sniper V3 contributor", yeswe_icons))

        ervi_icons = [
            create_svg_icon(DISCORD_SVG, "https://discord.com/users/903613593889677333", "ervi.img", "discord"),
            create_svg_icon(ROBLOX_SVG, "https://www.roblox.com/users/3764249355/profile", "llervyx_11", "roblox"),
        ]
        ervi_card = create_profile_card(
            resource_path("ervi.png"), "Ervi", "im gay", ervi_icons
        )
        scroll_layout.addWidget(ervi_card)

        scroll_layout.addStretch()
        scroll.setWidget(content)
        scroll.setStyleSheet("border-radius: 12px;")
        layout.addWidget(scroll)
        return tab
    
    def get_stylesheet(self):
        if CONFIG_DATA["gradient_theme"] == True:
            return """
                QMainWindow {
                    background-color: #1e1e1e;
                    border-radius: 12px;
                }
                QWidget {
                    background-color: transparent;
                    color: #e0e0e0;
                    font-size: 14px;
                }
                QTabWidget::pane {
                    border: none;
                }
                QCheckBox {
                    spacing: 10px;
                    color: #e0e0e0;
                    font-size: 16px;
                }
                QCheckBox::indicator {
                    width: 24px;
                    height: 24px;
                }
                QCheckBox::indicator:unchecked {
                    background-color: #3a3a3a;
                    border: 2px solid #555;
                    border-radius: 4px;
                }
                QCheckBox::indicator:checked {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 #e8739f, stop:1 #b04e86);
                    border: 2px solid #f28db3;
                    border-radius: 4px;
                }
                QCheckBox:disabled {
                    color: #b0b0b0;
                }
                QCheckBox::indicator:disabled {
                    background-color: #2a2a2a;
                    border: 2px solid #404040;
                    border-radius: 4px;
                }
                QCheckBox::indicator:checked:disabled {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                        stop:0 #9e5675, stop:1 #7e3561);
                    border: 2px solid #5a3a4c;
                    border-radius: 4px;
                }
                QLineEdit, QComboBox {
                    background-color: #2d2d2d;
                    border: 1px solid #444;
                    border-radius: 8px;
                    padding: 10px;
                    color: #e0e0e0;
                    font-size: 14px;
                    height: 40px;
                }
                QLineEdit:disabled, QComboBox:disabled {
                    background-color: #252525;
                    color: #b0b0b0;
                    border: 1px solid #383838;
                }
                QComboBox::drop-down {
                    border: none;
                }
                QComboBox:disabled {
                    color: #b0b0b0;
                }
                QListWidget {
                    background-color: #2d2d2d;
                    border: 1px solid #444;
                    border-radius: 8px;
                    color: #e0e0e0;
                    font-size: 14px;
                }
                QListWidget:disabled {
                    background-color: #252525;
                    color: #b0b0b0;
                    border: 1px solid #383838;
                }
                QListWidget::item {
                    padding: 12px;
                    border-bottom: 1px solid #3a3a3a;
                }
                QListWidget::item:selected {
                    background-color: #e8739f;
                    color: white;
                }
                QListWidget::item:disabled {
                    color: #b0b0b0;
                    background-color: transparent;
                }
                QListWidget::item:selected:disabled {
                    background-color: #9e5675;
                    color: #d0d0d0;
                }
                QLabel {
                    color: #e0e0e0;
                    background-color: transparent;
                }
                QLabel:disabled {
                    color: #b0b0b0;
                }
                QScrollBar:vertical {
                    background: transparent;
                    width: 12px;
                    margin: 2px 0 2px 0;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #e8739f, stop:1 #b04e86);
                    min-height: 24px;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical:hover {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QScrollBar::handle:vertical:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #9e5675, stop:1 #943f72);
                }
                QScrollBar::add-line:vertical,
                QScrollBar::sub-line:vertical {
                    height: 0;
                    background: none;
                }
                QScrollBar:horizontal {
                    background: transparent;
                    height: 12px;
                    margin: 0 2px 0 2px;
                    border-radius: 6px;
                }
                QScrollBar::handle:horizontal {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #e8739f, stop:1 #b04e86);
                    min-width: 24px;
                    border-radius: 6px;
                }
                QScrollBar::handle:horizontal:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #f28db3, stop:1 #c25e96);
                }
                QScrollBar::handle:horizontal:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #9e5675, stop:1 #943f72);
                }
                QScrollBar::add-line:horizontal,
                QScrollBar::sub-line:horizontal {
                    width: 0;
                    background: none;
                }
            """
        else:
            return """
                QMainWindow {
                    background-color: #1e1e1e;
                    border-radius: 12px;
                }
                QWidget {
                    background-color: transparent;
                    color: #e0e0e0;
                    font-size: 14px;
                }
                QTabWidget::pane {
                    border: none;
                }
                QCheckBox {
                    spacing: 10px;
                    color: #e0e0e0;
                    font-size: 16px;
                }
                QCheckBox::indicator {
                    width: 24px;
                    height: 24px;
                }
                QCheckBox::indicator:unchecked {
                    background-color: #3a3a3a;
                    border: 2px solid #555;
                    border-radius: 4px;
                }
                QCheckBox::indicator:checked {
                    background-color: #e8739f;
                    border: 2px solid #f28db3;
                    border-radius: 4px;
                }
                QCheckBox:disabled {
                    color: #b0b0b0;
                }
                QCheckBox::indicator:disabled {
                    background-color: #2a2a2a;
                    border: 2px solid #404040;
                    border-radius: 4px;
                }
                QCheckBox::indicator:checked:disabled {
                    background-color: #9e5675;
                    border: 2px solid #5a3a4c;
                    border-radius: 4px;
                }
                QLineEdit, QComboBox {
                    background-color: #2d2d2d;
                    border: 1px solid #444;
                    border-radius: 8px;
                    padding: 10px;
                    color: #e0e0e0;
                    font-size: 14px;
                    height: 40px;
                }
                QLineEdit:disabled, QComboBox:disabled {
                    background-color: #252525;
                    color: #b0b0b0;
                    border: 1px solid #383838;
                }
                QComboBox::drop-down {
                    border: none;
                }
                QComboBox:disabled {
                    color: #b0b0b0;
                }
                QListWidget {
                    background-color: #2d2d2d;
                    border: 1px solid #444;
                    border-radius: 8px;
                    color: #e0e0e0;
                    font-size: 14px;
                }
                QListWidget:disabled {
                    background-color: #252525;
                    color: #b0b0b0;
                    border: 1px solid #383838;
                }
                QListWidget::item {
                    padding: 12px;
                    border-bottom: 1px solid #3a3a3a;
                }
                QListWidget::item:selected {
                    background-color: #e8739f;
                    color: white;
                }
                QListWidget::item:disabled {
                    color: #b0b0b0;
                    background-color: transparent;
                }
                QListWidget::item:selected:disabled {
                    background-color: #9e5675;
                    color: #d0d0d0;
                }
                QLabel {
                    color: #e0e0e0;
                    background-color: transparent;
                }
                QLabel:disabled {
                    color: #b0b0b0;
                }
                QScrollBar:vertical {
                    background: transparent;
                    width: 12px;
                    margin: 2px 0 2px 0;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical {
                    background: #e8739f;
                    min-height: 24px;
                    border-radius: 6px;
                }
                QScrollBar::handle:vertical:hover {
                    background: #f28db3;
                }
                QScrollBar::handle:vertical:pressed {
                    background: #9e5675;
                }
                QScrollBar::add-line:vertical,
                QScrollBar::sub-line:vertical {
                    height: 0;
                    background: none;
                }
                QScrollBar:horizontal {
                    background: transparent;
                    height: 12px;
                    margin: 0 2px 0 2px;
                    border-radius: 6px;
                }
                QScrollBar::handle:horizontal {
                    background: #e8739f;
                    min-width: 24px;
                    border-radius: 6px;
                }
                QScrollBar::handle:horizontal:hover {
                    background: #f28db3;
                }
                QScrollBar::handle:horizontal:pressed {
                    background: #9e5675;
                }
                QScrollBar::add-line:horizontal,
                QScrollBar::sub-line:horizontal {
                    width: 0;
                    background: none;
                }
            """
    
    def setup_connections(self):
        for index, button in self.nav_buttons.items():
            button.clicked.connect(lambda _, i=index: self.tab_widget.setCurrentIndex(i))

        self.start_btn.clicked.connect(self.toggle_sniping)

        self.token_input.textChanged.connect(self.save_settings)
        self.token_input.textChanged.connect(self._on_token_edited)
        self.glitch_cb.stateChanged.connect(self.save_settings)
        self.dream_cb.stateChanged.connect(self.save_settings)
        self.cyber_cb.stateChanged.connect(self.save_settings)
        self.singularity_cb.stateChanged.connect(self.save_settings)
        self.jester_cb.stateChanged.connect(self.save_settings)
        self.void_cb.stateChanged.connect(self.save_settings)
        self.rin_cb.stateChanged.connect(self.save_settings)
        self.rin_duration.textChanged.connect(self.save_settings)
        
        self.glitch_duration.textChanged.connect(self.save_settings)
        self.dream_duration.textChanged.connect(self.save_settings)
        self.cyber_duration.textChanged.connect(self.save_settings)
        self.singularity_duration.textChanged.connect(self.save_settings)
        self.jester_duration.textChanged.connect(self.save_settings)
        self.void_duration.textChanged.connect(self.save_settings)
        
        self.notify_cb.stateChanged.connect(self.save_settings)
        self.minimize_other_windows_cb.stateChanged.connect(self.save_settings)
        self.roblox_login_links_cb.stateChanged.connect(self.save_settings)
        self.auto_pause_sniper_cb.stateChanged.connect(self.save_settings)
        self.auto_resume_cb.stateChanged.connect(self.save_settings)
        self.pause_duration_input.textChanged.connect(self.save_settings)
        self.hk1_cb.stateChanged.connect(self.save_settings)
        self.hk2_cb.stateChanged.connect(self.save_settings)
        self.hk3_cb.stateChanged.connect(self.save_settings)
        self.stillbackground_cb.stateChanged.connect(self.save_settings)
        self.snipe_ropro_links_cb.stateChanged.connect(self.save_settings)
        self.snipe_joinrbx_links_cb.stateChanged.connect(self.save_settings)
        self.snipe_roseal_links_cb.stateChanged.connect(self.save_settings)
        self.snipe_fishstrap_links_cb.stateChanged.connect(self.save_settings)
        self.ignore_messages_that_respond_cb.stateChanged.connect(self.save_settings)


    def restore_override_version(self):
        """The saved Roblox version, as Settings shows it and joins use it. Read when the window opens (it used to be
        read only on Start sniping, so Settings said "No version selected" until then)."""
        if CONFIG_DATA["override_protocol_enabled"] and CONFIG_DATA["override_protocol_path"]:
            self.selected_override_version = {
                "name": saved_roblox_version_name(),
                "path": CONFIG_DATA["override_protocol_path"],
                "type": CONFIG_DATA["override_protocol_type"],
                "version": CONFIG_DATA["override_protocol_version"]
            }
            if hasattr(self, "override_version_label"):
                self.override_version_label.setText(self.selected_override_version["name"])

    def load_settings(self):
        if KEYWORDS_FILE.exists():
            try:
                with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        keywords = data
                    else:
                        keywords = data.get("keywords", [])
                    
                    self.keyword_list.clear()
                    for kw in keywords:
                        self.keyword_list.addItem(kw['name'])
            except:
                pass
        else:
            os.makedirs(KEYWORDS_FILE.parent, exist_ok=True)
            with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.default_keywords, f)
        
        if SERVERS_FILE.exists():
            try:
                with open(SERVERS_FILE, "r", encoding="utf-8") as f:
                    servers = json.load(f)
                    self.server_list.clear()
                    for server in servers:
                        self.server_list.addItem(server['name'])
            except:
                pass
        else:
            os.makedirs(SERVERS_FILE.parent, exist_ok=True)
            with open(SERVERS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.default_servers, f)
        
        load_settings()
        
        self.restore_override_version()
        
        if hasattr(self, 'override_protocol_container'):
            self.override_protocol_container.setVisible(CONFIG_DATA["advanced_mode"])
        
        self.update_protocol_status()
    
    def add_keyword_list(self):
        dialog = KeywordDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_settings()
    
    def remove_keyword_list(self):
        if self.keyword_list.currentRow() >= 0:
            row = self.keyword_list.currentRow()
            self.keyword_list.takeItem(row)
            
            if KEYWORDS_FILE.exists():
                try:
                    with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if isinstance(data, list):
                            keywords = data
                            if 0 <= row < len(keywords):
                                del keywords[row]
                                with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                                    json.dump(keywords, f, indent=4)
                        else:
                            keywords = data.get("keywords", [])
                            custom_categories = data.get("custom_categories", [])
                            if 0 <= row < len(keywords):
                                del keywords[row]
                                with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                                    json.dump({"keywords": keywords, "custom_categories": custom_categories}, f, indent=4)
                except:
                    pass
            else:
                with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
                    json.dump(self.default_keywords, f)

    def save_settings(self):
        CONFIG_DATA["token"] = self.token_input.text()
        CONFIG_DATA["glitchsniping"] = self.glitch_cb.isChecked()
        CONFIG_DATA["dreamsniping"] = self.dream_cb.isChecked()
        CONFIG_DATA["cybersniping"] = self.cyber_cb.isChecked()
        CONFIG_DATA["singularitysniping"] = self.singularity_cb.isChecked()
        CONFIG_DATA["jestersniping"] = self.jester_cb.isChecked()
        CONFIG_DATA["voidcoinsniping"] = self.void_cb.isChecked()
        CONFIG_DATA["rinsniping"] = self.rin_cb.isChecked()
        CONFIG_DATA["pause_duration_rin"] = self.rin_duration.text()
        CONFIG_DATA["toast_notifications"] = self.notify_cb.isChecked()
        CONFIG_DATA["advanced_mode"] = True  # no switch any more: RegEx patterns and a custom Roblox path stay on
        CONFIG_DATA["minimize_other_windows"] = self.minimize_other_windows_cb.isChecked()
        CONFIG_DATA["roblox_login_links"] = self.roblox_login_links_cb.isChecked()
        CONFIG_DATA["auto_pause_sniper"] = self.auto_pause_sniper_cb.isChecked()
        CONFIG_DATA["auto_resume_after_snipe"] = self.auto_resume_cb.isChecked()
        CONFIG_DATA["open_roblox_toggle"] = self.hk1_cb.isChecked()
        CONFIG_DATA["stop_sniper_toggle"] = self.hk2_cb.isChecked()
        CONFIG_DATA["toggle_sniper_toggle"] = self.hk3_cb.isChecked()
        CONFIG_DATA["loading_asset_skipper_toggle"] = self.hk4_cb.isChecked()
        CONFIG_DATA["main_menu_skipper_toggle"] = self.hk5_cb.isChecked()
        CONFIG_DATA["pause_duration"] = self.pause_duration_input.text()
        CONFIG_DATA["stillbackground"] = self.stillbackground_cb.isChecked()
        CONFIG_DATA["reduce_animations"] = self.reduce_animations_cb.isChecked()
        CONFIG_DATA["snipe_sound"] = self.snipe_sound_cb.isChecked()
        CONFIG_DATA["ui_stars"] = self.stars_cb.isChecked()
        CONFIG_DATA["ui_appearance"] = self.appearance_combo.currentText()
        CONFIG_DATA["ui_accent"] = self.accent_combo.currentText()
        CONFIG_DATA["ui_gradient"] = self.gradient_cb.isChecked()
        CONFIG_DATA["ui_transparency"] = self.transparency_slider.value()
        CONFIG_DATA["snipe_ropro_links"] = self.snipe_ropro_links_cb.isChecked()
        CONFIG_DATA["snipe_joinrbx_links"] = self.snipe_joinrbx_links_cb.isChecked()
        CONFIG_DATA["snipe_roseal_links"] = self.snipe_roseal_links_cb.isChecked()
        CONFIG_DATA["snipe_fishstrap_links"] = self.snipe_fishstrap_links_cb.isChecked()
        CONFIG_DATA["ignore_messages_that_respond"] = self.ignore_messages_that_respond_cb.isChecked()
        CONFIG_DATA["pause_duration_glitched"] = self.glitch_duration.text()
        CONFIG_DATA["pause_duration_dreamspace"] = self.dream_duration.text()
        CONFIG_DATA["pause_duration_cyberspace"] = self.cyber_duration.text()
        CONFIG_DATA["pause_duration_singularity"] = self.singularity_duration.text()
        CONFIG_DATA["pause_duration_jester"] = self.jester_duration.text()
        CONFIG_DATA["pause_duration_void_coin"] = self.void_duration.text()
        CONFIG_DATA["auto_join_roblox"] = self.auto_join_roblox_cb.isChecked()
        CONFIG_DATA["auto_pick_roblox_version"] = self.auto_pick_roblox_cb.isChecked()
        CONFIG_DATA.pop("multi_roblox", None)  # the Several Roblox setting was removed in 4.18.1
        CONFIG_DATA["ui_font_family"] = self.font_combo.currentFont().family()
        CONFIG_DATA["ui_font_size"] = int(self.font_size_combo.currentText().split()[0])

        if "dismissed_notices" not in CONFIG_DATA:
            CONFIG_DATA["dismissed_notices"] = {
                "handout_channel_warning": False,
                "handout_channel_warning_launch": False,
                "missing_maincord_warning": False,
                "locked_pre_release_warning": False
            }

        if hasattr(self, 'custom_category_durations'):
            for category, duration_input in list(self.custom_category_durations.items()):
                try:
                    if duration_input and not duration_input.isHidden():
                        duration_key = f"pause_duration_{category.lower().replace(' ', '_')}"
                        CONFIG_DATA[duration_key] = duration_input.text()
                except (RuntimeError, AttributeError):
                    if category in self.custom_category_durations:
                        del self.custom_category_durations[category]
        
        if getattr(self, 'selected_override_version', None):
            CONFIG_DATA["override_protocol_enabled"] = True
            CONFIG_DATA["override_protocol_path"] = self.selected_override_version["path"]
            CONFIG_DATA["override_protocol_type"] = self.selected_override_version["type"]
            CONFIG_DATA["override_protocol_version"] = self.selected_override_version["version"]

        data = self.get_current_keyword_data()
        custom_categories = data.get("custom_categories", [])
        
        for key in list(CONFIG_DATA.keys()):
            if key.startswith("customcat_"):
                category_name = key.replace("customcat_", "").replace("_", " ")
                if category_name not in custom_categories:
                    custom_categories.append(category_name)
        
        for category in custom_categories:
            checkbox = self.custom_category_checkboxes.get(category)
            if checkbox:
                setting_name = f"customcat_{category.replace(' ', '_')}"
                CONFIG_DATA[setting_name] = checkbox.isChecked()
            else:
                setting_name = f"customcat_{category.replace(' ', '_')}"
                if setting_name not in CONFIG_DATA:
                    CONFIG_DATA[setting_name] = False


        save_settings()
        logging.info("Settings saved successfully")

    


    def check_pause_status(self):
        global sniper_paused, pause_end_time
        
        if sniper_paused and pause_end_time:
            if datetime.now() >= pause_end_time:
                self.unpause_sniper(reason="the pause time ran out")

    def temporarily_pause_sniper(self, duration_seconds, reason="you pressed Pause"):
        global sniper_paused, pause_end_time
        self._pause_reason = reason  # named on every snipe skipped while paused
        if duration_seconds is None:  # manual pause, or Resume automatically is off: only Resume ends it
            pause_end_time, sniper_paused = None, True
            logging.info(f"Sniper paused until you resume ({reason})")
            self.show_toast("Paused", "Press Resume to continue sniping")
            self.start_btn.setText("Resume Sniping")
            return
        try:
            duration_int = int(duration_seconds)
            pause_end_time = datetime.now() + timedelta(seconds=duration_int)
            sniper_paused = True
            
            logging.info(f"Sniper paused for {duration_int} seconds ({reason})")
            self.show_toast(f"Paused · {duration_int // 60}:{duration_int % 60:02d}", "Sniping resumes by itself")
            
            
            self.status_label.setText(f"Status: Paused ({duration_int}s)")
            self.status_label.setStyleSheet("font-size: 14px; color: #FF9800;")
            self.start_btn.setText("Resume Sniping")
            
        except Exception as e:
            logging.error(f"Error in temporarily_pause_sniper: {e}")
            logging.error(f"Duration value received: {duration_seconds}, type: {type(duration_seconds)}")

    def unpause_sniper(self, reason="you pressed Resume"):
        global sniper_paused, pause_end_time
        if sniper_paused == False:
            logging.info("Sniper already running, skipping unpause")
            return
        
        sniper_paused = False
        pause_end_time = None
        
        if sniper_active:
            self.status_label.setText("Status: Running")
            self.status_label.setStyleSheet("font-size: 14px; color: #55ff55;")
            self.start_btn.setText("Stop Sniping")
            self.show_toast("Sniping resumed", "")
            logging.info(f"Sniper Unpaused ({reason})")
        else:
            self.status_label.setText("Status: Stopped")
            self.status_label.setStyleSheet("font-size: 14px; color: #ff5555;")

    def _sync_sidebar_status(self):
        if not hasattr(self, "sidebar_status"):
            return
        if sniper_paused and pause_end_time:
            left = max(0, int((pause_end_time - datetime.now()).total_seconds()))
            self.sidebar_status.set_state("Paused", f"{left // 60}:{left % 60:02d}")
        elif sniper_paused:
            self.sidebar_status.set_state("Paused")
        else:
            starting = self.sniper_starting()
            self.sidebar_status.set_state("Sniping" if sniper_active else "Starting" if starting else "Stopped",
                                          "click to cancel" if starting else "")

    def toggle_sniping(self):
        global sniper_active, sniper_paused
        if sniper_paused:
            self.unpause_sniper()
        elif self.sniper_starting():  # pressed again while Initializing (even as Discord connects): cancel the start
            self.stop_sniping(toast=False)
            logging.info("Start cancelled")
            self.show_toast("Start cancelled", "Sniping didn't start")
        elif sniper_active:
            self.stop_sniping(toast=True)
        else:
            self.start_sniping()
        for refresh in (self._sync_sidebar_status, self._refresh_tray, getattr(self.home_page, "refresh", None)):
            if refresh:
                refresh()

    def start_sniping(self):
        self.save_settings()
        self.load_settings()
        global sniper_active
        
        if not CONFIG_DATA["token"]:
            self.show_toast("Add your Discord token first", "Settings \u2192 Discord", kind="warning")
            logging.info("Start: no Discord token yet; sniping not started")
            self.open_settings("Discord")
            return
        if not roblox_version_chosen():  # snipes join with the chosen Roblox: none chosen, nothing to join with
            self.show_toast("Choose your Roblox version first", "Pick the Roblox snipes open with", kind="warning")
            logging.info("Start: no Roblox version chosen yet; sniping not started (press Start again after choosing)")
            self.select_override_version()
            return
        if platform.system() == "Windows" and not IN_TESTS:  # tests never touch real apps
            for step in fix_bootstrapper_settings():
                logging.warning(f"Needs the user: {step}")
                self.show_toast("One setting to change", step, kind="warning")
            self.warn_multi_instance()

        try:
            
            if hasattr(self, 'discord_client') and self.discord_client:
                self.stop_sniping(toast=False, wait_for_close=True, reason="started again")
            if platform.system() == "Windows" and not IN_TESTS:  # tests never touch real apps
                roblox_handoff_prepare()  # the open Roblox's link key is learned now, not at the first snipe

            self.discord_client = DiscordClient(self)
            
            self.discord_thread = threading.Thread(
                target=self.run_discord_in_thread,
                daemon=True
            )
            self.discord_thread.start()
            self._starting = True  # until Discord is ready (_on_sniper_ready) or the start is cancelled (stop_sniping)
            if CONFIG_DATA.get("roblox_login_links", True):
                LINK_CHECKER.warm_up()  # so the first snipe's check needs one trip, not two

            self.status_label.setText("Status: Initializing")
            self.status_label.setStyleSheet("font-size: 14px; color: #F57736;")
            self.start_btn.setText("Stop Sniping")
            self.start_btn.setEnabled(False)

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to start sniper: {str(e)}")
            logging.error(f"Error starting sniper: {e}")
            self.start_btn.setEnabled(True)

    def stop_sniping(self, toast=False, wait_for_close=False, reason="you pressed Stop"):
        global sniper_active, sniper_paused
        sniper_paused = False
        self._starting = False
        LINK_CHECKER.stop_warm()


        if hasattr(self, 'discord_client') and self.discord_client:
            try:
                if hasattr(self.discord_client, 'is_running'):
                    self.discord_client.is_running = False
                
                client_loop = getattr(self.discord_client, 'loop', None)
                # Before login discord.py's loop is a _MissingSentinel, not a loop: nothing to close then.
                if isinstance(client_loop, asyncio.AbstractEventLoop) and client_loop.is_running():
                    if wait_for_close:
                        try:
                            for task in asyncio.all_tasks(client_loop):
                                task.cancel()
                        except:
                            pass
                    # Always disconnect: forgetting the client used to leave the account connected in the background.
                    future = asyncio.run_coroutine_threadsafe(self.discord_client.close(), client_loop)
                    if wait_for_close:
                        try:
                            future.result(timeout=2.0)
                        except:
                            pass
            except RuntimeError:
                pass
            except Exception as e:
                logging.error(f"Error stopping Discord client: {e}")
            finally:
                self.discord_client = None
        else:
            logging.info("No Discord client instance found to stop")

        sniper_active = False
        joining = self._end_joining()
        if joining:  # a snipe still joining: its card goes now
            self.notifier.dismiss(joining["key"])
        self.status_label.setText("Status: Stopped")
        self.status_label.setStyleSheet("font-size: 14px; color: #ff5555;")
        self.start_btn.setText("Start Sniping")
        self.start_btn.setEnabled(True)
        logging.info(f"Sniper Stopped ({reason})")
        
        if toast:
            self.show_toast("Sniping stopped", "")










    







    def run_discord_in_thread(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        client = self.discord_client  # this thread's client: a later Start makes a new one

        async def start_discord():
            try:
                await client.start(CONFIG_DATA["token"])
            except Exception as e:
                logging.error(f"Discord client error: {e}")
                if "Improper token has been passed" in str(e) or getattr(e, "code", None) == 4004 \
                        or "Authentication failed" in str(e):  # 4004: the token stopped working (password reset)
                    self.run_on_ui(self.show_token_error)
                else:
                    self.run_on_ui(self.update_status_error)
                # only if it's still the running client: an old one failing late must not stop a new start
                problem = f"Discord connection closed ({type(e).__name__})"
                self.run_on_ui(lambda: self.stop_sniping(reason=problem) if self.discord_client is client else None)

        try:
            loop.run_until_complete(start_discord())
        except Exception as e:
            logging.error(f"Unexpected error in discord thread: {e}")
        finally:
            # Finish the library's leftover tasks (its close can stall), so quitting doesn't log "Task was destroyed".
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.wait(pending, timeout=2.0))
            except Exception:
                pass
            loop.close()


    def open_token_guide(self):
        TokenGuideDialog(self).exec()

    def check_token_async(self):
        """Ask Discord, in the background, whether the saved token still works (one read-only request with your own
        token, the same check a login does). A rejected token shows the red banner; no answer (offline) changes nothing."""
        token = (CONFIG_DATA.get("token") or "").strip()
        if not token:
            return

        def work():
            try:
                r = requests.get("https://discord.com/api/v9/users/@me", headers={"Authorization": token}, timeout=10)
            except requests.RequestException:
                return
            if (CONFIG_DATA.get("token") or "").strip() != token:
                return  # changed meanwhile: the newer token gets its own check
            if r.status_code == 401:
                self.run_on_ui(self.show_token_error)
            elif r.status_code == 200:
                self.run_on_ui(self._token_ok)
        threading.Thread(target=work, daemon=True, name="TokenCheck").start()

    def _token_ok(self):
        if getattr(self, "token_invalid", False):
            self.token_invalid = False
            if getattr(self, "home_page", None):
                self.home_page.refresh()

    def _on_token_edited(self, _text=""):
        # a new token: the old "not valid" warning no longer applies; check the new one once typing stops
        if getattr(self, "token_invalid", False):
            self.token_invalid = False
            if getattr(self, "home_page", None):
                self.home_page.refresh()
        if not hasattr(self, "_token_check_timer"):
            self._token_check_timer = QTimer(self)
            self._token_check_timer.setSingleShot(True)
            self._token_check_timer.setInterval(1500)
            self._token_check_timer.timeout.connect(self.check_token_async)
        self._token_check_timer.start()

    def show_token_error(self):
        # Banner on Home (with a fix button) + a notification; no blocking dialog.
        self.token_invalid = True
        self.show_toast("Discord token isn't valid", "Get a fresh one (User Guide) and paste it in Settings \u2192 Discord",
                        kind="error")
        if getattr(self, "home_page", None):
            self.home_page.refresh()

    def update_status_error(self):
        self.status_label.setText("Status: Error - Check Token")
        self.start_btn.setText("Start Sniping")
        self.start_btn.setEnabled(True)
        self.status_label.setStyleSheet("font-size: 14px; color: #ff5555;")

    async def run_discord_client(self):
        try:
            await self.discord_client.start(CONFIG_DATA["token"])
        except Exception as e:
            logging.error(f"Discord client error: {e}")
            if "Improper token has been passed" in str(e):
                self.run_on_ui(lambda: QMessageBox.warning(
                    self, "Invalid Discord Token", 
                    "Your Discord token is invalid.\nPlease follow the steps on the GitHub README to obtain a valid Discord Token."
                ))
            elif "list index out of range" in str(e):
                self.run_on_ui(lambda: QMessageBox.warning(
                    self, "Unexpected Error", 
                    "An unexpected error has occured. Please attempt to restart the sniper.\nIf the issue persists, create a support thread in the Discord server. (NOT A TICKET!!)"
                ))
            self.run_on_ui(self.update_status_error)

    def run_on_ui(self, fn):
        # The Discord account runs on its own thread; anything touching the window goes through the UI thread.
        if threading.current_thread() is threading.main_thread():
            fn()
        else:
            self.ui_call.emit(fn)

    def _on_sniper_ready(self):
        self._starting = False
        self.status_label.setText("Status: Running")
        self.status_label.setStyleSheet("font-size: 14px; color: #55ff55;")
        self.start_btn.setEnabled(True)
        self.show_toast("Sniping started", "Connected to Discord")

    def _place_size_grip(self):
        if hasattr(self, 'size_grip'):
            self.size_grip.move(self.width() - self.size_grip.width(), self.height() - self.size_grip.height())
            self.size_grip.raise_()

    def _sync_nav_pill(self, animate):
        index = self.tab_widget.currentIndex()
        for i, btn in self.nav_buttons.items():
            btn.setChecked(i == index)
        if index in self.nav_buttons:
            self.nav_pill.move_to(self.nav_buttons[index].geometry(), animate)

    def _help_text(self, text):
        # A help line; fold_descriptions_into_info turns it into the row's "i" badge.
        label = QLabel(text)
        label.setStyleSheet("font-size: 12px; color: #e0e0e0;")
        return label

    def _brand_block(self):
        # The app's one brand mark: icon, then name and version on one line, centred in the title bar. Two stacked
        # lines didn't fit the bar's frame (they touched its top and bottom); the icon lines up with the nav icons.
        block = QWidget()
        row = QHBoxLayout(block)
        row.setContentsMargins(DS.px(12), 0, 0, 0)
        row.setSpacing(DS.SPACE["s"] + 2)
        logo = QLabel()

        def paint_mark():  # the bare TERVA mark (no tile), dark on the Light theme so it stays visible
            name = "terva-mark-dark.png" if DS.colors()["light"] else "terva-mark-light.png"
            path = brand_file(name)
            dpr = logo.devicePixelRatioF() or 1.0
            pix = QPixmap(path).scaledToHeight(round(DS.px(26) * dpr), Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(dpr)
            logo.setPixmap(pix)
            logo.setFixedSize(round(pix.width() / dpr), round(pix.height() / dpr))

        paint_mark()
        logo.setProperty("_ds", True)  # re-tinted on theme changes
        logo.restyle = paint_mark
        logo.mousePressEvent = lambda event: self.open_snake_game()  # the hidden snake game, moved from the title bar
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)
        version = f"v{CURRENT_VERSION}" + (f" · beta {BETA_VERSION}" if IS_BETA_VERSION else "")

        name = BrandText(DS.px(12))

        class VersionTag(DSLabel):  # sits on TERVA's baseline, letter-spaced like the logo's wide letters
            def restyle(self):
                super().restyle()
                f = self.font()
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
                self.setFont(f)
                descent = round(QFontMetricsF(f).descent())
                self.setFixedHeight(name.height() + descent)  # text bottom-aligned: baseline = TERVA's bottom
                self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
                self.setContentsMargins(0, 0, 0, 0)
                line.setContentsMargins(0, descent, 0, 0)  # same space above as the version hangs below: TERVA centred

        names = QWidget()
        line = QHBoxLayout(names)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(DS.SPACE["s"])
        line.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)
        line.addWidget(VersionTag(version.upper(), "caption", "secondary"), 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(names, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        return block

    def _on_reduce_animations(self, checked):
        CONFIG_DATA["reduce_animations"] = bool(checked)
        apply_ui_effects()

    def _on_appearance_changed(self, *_):
        CONFIG_DATA["ui_appearance"] = self.appearance_combo.currentText()
        CONFIG_DATA["ui_accent"] = self.accent_combo.currentText()
        CONFIG_DATA["ui_gradient"] = self.gradient_cb.isChecked()
        apply_theme()
        self._sync_theme_pickers()
        QTimer.singleShot(0, lambda: self._sync_nav_pill(False))

    def _pick_custom_accent(self):
        # Rainbow circle: choose any colour; it becomes the accent (and stays saved as your custom colour).
        start = QColor(CONFIG_DATA.get("ui_custom_accent") or "#e8739f")
        color = QColorDialog.getColor(start, self, "Pick an accent color")
        if color.isValid():
            CONFIG_DATA["ui_custom_accent"] = color.name()
            if self.accent_combo.currentText() == "Custom":
                self._on_appearance_changed()  # same choice, new colour: re-apply directly
            else:
                self.accent_combo.setCurrentText("Custom")
        self._sync_theme_pickers()

    def _sync_theme_pickers(self):
        for card in self.theme_cards:
            card.setChecked(card.appearance == self.appearance_combo.currentText())
        for swatch in self.accent_swatches:
            swatch.setChecked(swatch.accent_name == self.accent_combo.currentText())

    def _rebuild_wallpaper_thumbs(self):
        thumbs = ([WallpaperThumb("Solid", "solid"), WallpaperThumb("Galaxy", "")]
                  + [WallpaperThumb(n, f"builtin:{n}") for n in BUILTIN_WALLPAPERS])
        for path in CONFIG_DATA.get("ui_custom_wallpapers") or []:
            name = os.path.splitext(os.path.basename(path))[0]
            thumbs.append(WallpaperThumb(name[:14], path, deletable=True))
        for thumb in thumbs:
            thumb.clicked.connect(lambda _, t=thumb: self._set_wallpaper(t.choice))
            thumb.delete_requested.connect(self._delete_custom_wallpaper)
        self.wallpaper_thumbs = thumbs
        self.wallpaper_strip.set_thumbs(thumbs)

    def _choose_wallpaper(self):
        # Custom: the picture is copied into the settings folder and added to the gallery.
        path, _ = QFileDialog.getOpenFileName(self, "Choose a wallpaper", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path or QImage(path).isNull():
            return
        folder = SETTINGS_DIR / "wallpapers"
        folder.mkdir(exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(path))
        target, n = folder / f"{stem}{ext}", 2
        while target.exists():
            target, n = folder / f"{stem}-{n}{ext}", n + 1
        shutil.copy2(path, target)
        CONFIG_DATA["ui_custom_wallpapers"] = list(CONFIG_DATA.get("ui_custom_wallpapers") or []) + [str(target)]
        self._rebuild_wallpaper_thumbs()
        self._set_wallpaper(str(target))

    def _delete_custom_wallpaper(self, path):
        CONFIG_DATA["ui_custom_wallpapers"] = [p for p in CONFIG_DATA.get("ui_custom_wallpapers") or [] if p != path]
        try:
            if Path(path).parent == SETTINGS_DIR / "wallpapers":  # only our own copy is deleted
                Path(path).unlink()
        except OSError:
            pass
        if CONFIG_DATA.get("ui_wallpaper") == path:
            CONFIG_DATA["ui_wallpaper"] = ""
        self._rebuild_wallpaper_thumbs()
        self._set_wallpaper(CONFIG_DATA.get("ui_wallpaper") or "")

    def _set_wallpaper(self, path):
        preset = WALLPAPER_THEMES.get(path[8:]) if path.startswith("builtin:") else None
        if preset:  # a wallpaper theme also sets its matching base and accent colour
            CONFIG_DATA["ui_custom_accent"] = preset[2]
            self.appearance_combo.blockSignals(True)
            self.accent_combo.blockSignals(True)
            self.appearance_combo.setCurrentText(preset[1])
            self.accent_combo.setCurrentText("Custom")
            self.appearance_combo.blockSignals(False)
            self.accent_combo.blockSignals(False)
            self._on_appearance_changed()
        CONFIG_DATA["ui_wallpaper"] = path
        save_settings()
        self._show_wallpaper_name()
        self.bg_widget.sync_animation()
        if not preset:  # a picture with its own theme was already re-styled by that theme change
            DS.restyle_all(QApplication.instance())  # cards turn see-through over a picture, solid on the flat colour
        if hasattr(self, "stars_row"):
            self.stars_row.setVisible(path == "")  # Stars and Still background only apply to the galaxy
            self.still_row.setVisible(path == "")
        self.bg_widget.update()

    def _show_wallpaper_name(self):
        path = CONFIG_DATA.get("ui_wallpaper") or ""
        custom = bool(path) and not path.startswith("builtin:")
        self.wallpaper_name.setText(os.path.basename(path) if custom else "")
        self.wallpaper_clear_btn.setEnabled(bool(path))
        for thumb in self.wallpaper_thumbs:
            thumb.setChecked(thumb.choice == path)

    def _on_stars_toggled(self, checked):
        CONFIG_DATA["ui_stars"] = bool(checked)
        self.bg_widget.sync_animation()  # stars move: the clock starts again
        self.bg_widget.update()

    def _on_still_background(self, checked):
        CONFIG_DATA["stillbackground"] = bool(checked)
        self.bg_widget.animated = not checked  # applies right away, no restart needed
        self.bg_widget.sync_animation()

    def _animate_page_in(self, index):
        # The new page fades in while gliding up a few pixels.
        page = self.tab_widget.widget(index)
        if page is None or reduce_animations():
            return
        old = getattr(self, "_page_anim", None)
        if old is not None:
            old.stop()
            old.finished.emit()
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        home = page.pos()
        anim = QVariantAnimation(self)
        anim.setDuration(260)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(k):
            effect.setOpacity(float(k))
            page.move(home.x(), home.y() + round(14 * (1 - float(k))))

        def done():
            page.setGraphicsEffect(None)  # no lasting cost once the page is in
            stack = page.parentWidget()
            if stack is not None:
                page.setGeometry(stack.contentsRect())  # where the layout wants it, even if the window was resized
            else:
                page.move(home)
        anim.valueChanged.connect(step)
        anim.finished.connect(done)
        self._page_anim = anim
        anim.start()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, 'bg_widget'):
            self.bg_widget.update()  # repaint at once when restored (the galaxy paused while minimized)

    def resizeEvent(self, event):
        if hasattr(self, 'bg_widget'):
            self.bg_widget.setGeometry(0, 0, self.width(), self.height())
        self._place_size_grip()
        if getattr(self, "_geometry_timer", None):
            self._geometry_timer.start()  # remember the window size
        if hasattr(self, 'nav_pill') and not self.nav_pill.anim.state() == QVariantAnimation.State.Running:
            QTimer.singleShot(0, lambda: self._sync_nav_pill(False))
        super().resizeEvent(event)  # no setMask: a pixel mask makes jagged corners; the background rounds them smoothly

    JOIN_WATCH_SECONDS = 45  # a cold start takes 10-12 s; much longer means something went wrong

    def _trace(self, stage, t=None):
        trace = getattr(self, "_join_trace", None)
        if isinstance(trace, dict):
            trace.setdefault(stage, t if t is not None else time.time())

    # ---------- the joining card: a snipe's card while Roblox has its link but isn't in the server yet ----------
    JOINING_QUEUE_SECONDS = 10  # no join request this long after the hand-off: probably a full server's queue
    JOINING_CHECK_SECONDS = 1.0  # the log is checked every tick, Roblox's process every other tick (2 s)
    _joining_lock = threading.Lock()  # the watch and _watch_join never both write the card's last word

    def _start_joining_card(self, trace, log, sent):
        """The snipe's link was just handed to the open Roblox (`sent`, this PC's clock): its card becomes
        "Joining <biome>..." and stays until the join request, Roblox closing or Stop sniping. Adds no wait: the card
        is updated by a signal and the watch has its own thread. Quick join / Test join / Rejoin have no "card"."""
        card = trace.pop("card", None) if isinstance(trace, dict) else None  # taken once: a later launch can't reuse it
        if not card:
            return
        key, biome = card
        with self._joining_lock:
            joining = self._joining = {"key": key, "biome": biome, "sent": sent, "done": False}
        self.notifier.finish(key, "snipe", f"Joining {biome}…", "Link sent to Roblox", sticky=True)
        if not IN_TESTS:  # the tests run the watch themselves
            threading.Thread(target=self._watch_joining_card, args=(joining, log), daemon=True, name="JoiningCard").start()

    def _end_joining(self, key=None, hand_over=False):
        """The joining card's watch (for `key`, or any) stops touching the card; returns it, or None if none was on.
        hand_over: _watch_join gave up while Roblox still holds the link: the watch stays on and gives the result."""
        with self._joining_lock:
            joining = getattr(self, "_joining", None)
            if not joining or joining["done"] or (key and joining["key"] != key):
                return None
            joining["handed_over" if hand_over else "done"] = True
            return joining

    def _watch_joining_card(self, joining, log):
        key, biome, sent = joining["key"], joining["biome"], joining["sent"]

        def last_word(update=None, *args):  # ends the watch; the card is updated only if nobody else ended it first
            with self._joining_lock:
                if not joining["done"]:
                    joining["done"] = True
                    if update:
                        update(*args)

        queued, tick = False, 0
        try:
            while not joining["done"]:
                if not sniper_active:  # stop_sniping dismisses it itself; this covers any other way sniping ends
                    return last_word(self.notifier.dismiss, key)
                if tick % 2 == 0 and not open_roblox_players():
                    logging.info(f"Joining card: Roblox closed before joining {biome}; card removed")
                    return last_word(self.notifier.dismiss, key)
                joined_at = (roblox_log_state(log) if log else {}).get("joined_at")
                if joined_at and joined_at >= sent - self.LOG_CLOCK_SLACK:  # the join request: Roblox is in
                    if joining.get("handed_over"):  # after a long wait _watch_join had given up: the result is here
                        return last_word(self.notifier.finish, key, "success", biome,
                                         f"In the server after {max(0.0, time.time() - sent):.0f} s of waiting")
                    return last_word()  # _watch_join turns the card into the join result
                waited = time.time() - sent
                if waited > self.QUEUE_WATCH_SECONDS:
                    return last_word(self.notifier.finish, key, "warning", biome,
                                     f"Not in the server after {self.QUEUE_WATCH_SECONDS // 60} min")
                if not queued and waited >= self.JOINING_QUEUE_SECONDS:
                    queued = True
                    # the server had accepted the connection (+0.8 s) and then sent nothing for
                    # 2.5 min ("Infinite yield possible on WaitForChild(...)"): not a queue, a slow server. Say
                    # which one it is, from Roblox's own log.
                    accepted = wait_for_roblox_log(log, ("Connection accepted", "Replicator created"),
                                                   sent - self.LOG_CLOCK_SLACK, 0) is not None
                    with self._joining_lock:
                        if not joining["done"]:  # honest: Roblox's log has no queue position for the app to read
                            self.notifier.finish(key, "snipe", f"Joining {biome}…",
                                                 "The server accepted you but is slow to send the game"
                                                 if accepted else
                                                 "Still connecting (possibly in a queue) · the app can't see your "
                                                 "place in line", sticky=True)
                tick += 1
                time.sleep(self.JOINING_CHECK_SECONDS)
        except Exception as e:
            logging.warning(f"Joining card: watch ended ({type(e).__name__})")
            last_word(self.notifier.dismiss, key)  # never leave a card up that nothing will take down

    def _watch_join(self, detected, key, biome, info, trace=None):
        # Follows Roblox's log (whichever log is newest, so a restart is covered too) until the join request appears.
        if (trace or {}).get("leave_failed"):
            return False  # nothing was joined; the card already says so
        deadline = max(detected, (trace or {}).get("watch_started", detected)) + self.JOIN_WATCH_SECONDS
        joined_at = None
        while time.time() < deadline and joined_at is None and sniper_active:
            logs = {latest_roblox_log()} | {roblox_log_of(p) for p in open_roblox_players()}
            logs.discard(None)
            if not logs:
                time.sleep(0.5)
                continue
            for log in logs:
                joined_at = wait_for_roblox_log(log, "! Joining game", detected, 1.0 / len(logs))
                if joined_at:
                    break
        if joined_at:
            last = getattr(self, "_last_join", None)
            if last and last[1] >= detected:  # remember which join this was, for the same-server check
                self._last_join = (last[0], last[1], joined_at)
            seconds = max(0.0, joined_at - detected)
            ways = (trace if isinstance(trace, dict) else getattr(self, "_join_trace", None) or {}).get("ways", [])
            # the time to Roblox's join request (the queue place is decided then), not to the world loading
            self._end_joining(key)
            self.notifier.finish(key, "success", biome, " · ".join([f"Join request in {seconds:.1f} s", *ways]))
        elif not sniper_active:
            # Stop sniping ends the watch at once: the card closes (silently) instead of saying Joining... for 45 s.
            self.notifier.finish(key, "status", biome, "Join cancelled \u2014 sniping stopped")
        else:
            logs = {latest_roblox_log()} | {roblox_log_of(p) for p in open_roblox_players()}
            if any(wait_for_roblox_log(log, "launchUGCGame", detected, 0) for log in logs if log):
                # Roblox took the server and is still getting in: usually a full server's queue. A joining card
                # stays up (its watch gives the result); without one the card says so and times out.
                if not self._end_joining(key, hand_over=True):
                    self.notifier.finish(key, "warning", biome, "Still joining \u2014 waiting in the server's queue")
            else:
                self._end_joining(key)
                self.notifier.finish(key, "error", biome, "No join seen \u2014 the server link may no longer work")
        if isinstance(info, dict):  # History: the real join, how long it took, and where the time went
            info["joined"] = bool(joined_at)
            info["join_seconds"] = round(joined_at - detected, 2) if joined_at else None
            if joined_at:
                info["server_id"] = self._current_job_id()  # the server Roblox joined (from its log), for History
            stages = dict(trace or {})
            if info.get("t_posted"):
                stages["posted"] = info["t_posted"]
            if joined_at:
                stages["joined"] = joined_at
            info["timeline"] = {k: round(stage_seconds(k, v, detected), 2) for k, v in stages.items()
                                if k in ("posted", "left", "received", "joined") and isinstance(v, (int, float))}
            info["fallback"] = bool(stages.get("fallback"))
            save_snipe_history()
            log_snipe_summary(info, stages, detected, joined_at)
        if joined_at:
            self._start_biome_check(log, joined_at, info, trace)
        return bool(joined_at)

    # ---------- biome check: is the sniped biome really in the server? ----------
    def _start_biome_check(self, log, joined_at, info, trace):
        """A join was seen: Home says "Checking the biome..." and the check starts fresh for this server."""
        info = info if isinstance(info, dict) else None
        job = (info or {}).get("server_id") or self._current_job_id()
        self._biome_join = {"job": job, "info": info}  # read by _on_biome_result: which snipe this server is
        self._biome_status = ("Checking the biome…", "info")
        # A fast join (Roblox logged the link: "received") starts its own watcher in _watch_after_join
        if not (trace if isinstance(trace, dict) else getattr(self, "_join_trace", None) or {}).get("received"):
            self._watch_biome(log, joined_at, job)

    BIOME_CARD_SECONDS = 20  # twice the longest "Show for" choice (10 s)

    def _on_biome_result(self, result):
        """In BIOME_RESULT_CALLBACKS (a background thread): true / bait on Home, a silent notification, History and
        the snipe post."""
        job, biome, after = result.get("job"), result.get("biome"), result.get("after")
        if job and job != self._current_job_id():
            logging.info(f"Biome check: server {job} isn't the current server any more, result dropped")
            return
        joined = getattr(self, "_biome_join", None) or {}
        info = joined.get("info") if joined.get("job") == job else None  # Quick join / Test join: no snipe
        category = (info or {}).get("category")
        verdict, shown = biome_verdict(self.keyword_matcher, category, biome)
        # (headline, notification kind, Home's dot)
        if result.get("timeout"):
            headline, kind, level = f"Biome check: no answer from Roblox in {self.BIOME_LINE_SECONDS:.0f} s", "status", "idle"
        elif verdict == "true":
            headline, kind, level = f"{category} is in the server", "success", "success"
        elif verdict == "bait":
            headline, kind, level = f"{category or shown} is not in the server", "error", "error"  # red bar
        else:
            headline, kind, level = f"Biome in the server: {shown}", "status", "info"
        seconds = f"{after:.1f} s after joining" if after is not None else ""
        word = {"true": "TRUE", "bait": "BAIT"}.get(verdict)
        if result.get("timeout"):
            detail = "Roblox never showed the biome"
        elif word:  # just "TRUE" / "BAIT": the seconds stay in the log and History
            detail = word
        else:
            detail = f"Roblox shows {biome}" + (f" · {seconds}" if seconds else "")
        self._biome_status = (f"{word + ' - ' if word else ''}{headline}" + (f" ({seconds})" if seconds else ""), level)
        # Silent (the snipe card already played the sound), and up longer than a normal card so it isn't missed.
        self.notifier.notify(kind, headline, detail, sound=False,  # green for TRUE (no biome colour)
                             duration=self.BIOME_CARD_SECONDS)
        if info is not None:
            info["biome_check"] = {"biome": biome, "verdict": verdict, "after": after}
            save_snipe_history()
            if verdict in ("true", "bait"):
                SNIPE_BOT.note_biome_check(info.get("bot_message_id"), f"{SnipeBot.CHECK_LINE}{biome} ({verdict})")
        if getattr(self, "home_page", None):
            self.run_on_ui(self.home_page.refresh)

    def show_toast(self, title, message, guildid=None, channelid=None, messageid=None, kind="status"):
        # Old call sites: everything now goes to the app's own notifications (no Windows toasts).
        self.notifier.notify(kind, title, message)

    def show_dismissible_notice(self, title, message, notice_key):
        dismissed_notices = CONFIG_DATA.get("dismissed_notices", {})
        if dismissed_notices.get(notice_key, False):
            return True
        
        msg = QMessageBox()
        msg.setWindowTitle(title)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setText(message)
        
        dont_show_checkbox = QCheckBox("Don't show this again")
        msg.setCheckBox(dont_show_checkbox)
        
        proceed_btn = msg.addButton("Proceed", QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(cancel_btn)
        
        msg.exec()
        
        if dont_show_checkbox.isChecked():
            if "dismissed_notices" not in CONFIG_DATA:
                CONFIG_DATA["dismissed_notices"] = {}
            CONFIG_DATA["dismissed_notices"][notice_key] = True
            self.save_settings()
        
        return msg.clickedButton() == proceed_btn

    def show_notice(self, title, message, icon=QMessageBox.Icon.Information):
        msg = QMessageBox(self)
        msg.setWindowTitle(title)
        msg.setIcon(icon)
        msg.setText(message)
        
        ok_btn = msg.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        msg.setDefaultButton(ok_btn)
        
        msg.exec()
        
        return msg.clickedButton() == ok_btn

    def is_url_keyword(self, keyword):
        url_patterns = [
            "roblox.com",
            "join-rbx.vexsys.site",
            "ro.pro",
            "ropro.io"
        ]
        
        keyword_lower = keyword.lower()
        for pattern in url_patterns:
            if keyword_lower in pattern:
                return True
        return False


class DiscordClient(discord.Client):
    def __init__(self, main_window):
        super().__init__(
            chunk_guilds_at_startup=False,
            member_cache_flags=discord.MemberCacheFlags.none(),
            fetch_offline_members=False
        )
        self.main_window = main_window
        self._servers_mtime = self._servers_file_mtime()
        self.monitored_channels = self.load_monitored_channels()
        self.monitored_servers = self.load_monitored_servers()
        self.ready = False
        self._recent_by_author = {}  # (channel, author) -> (time, text, has link, message), for keyword+link splits

    def load_monitored_channels(self):
        channels = set()
        try:
            if SERVERS_FILE.exists():
                with open(SERVERS_FILE, 'r') as f:
                    servers = json.load(f)
                for server in servers:
                    if server.get('enabled', True):
                        for channel in server.get('channels', []):
                            channels.add(channel['id'])
        except Exception as e:
            logging.error(f"Error loading monitored channels: {e}")
        return channels

    def load_monitored_servers(self):
        servers = set()
        try:
            if SERVERS_FILE.exists():
                with open(SERVERS_FILE, 'r') as f:
                    server_data = json.load(f)
                for server in server_data:
                    if server.get('enabled', True):
                        servers.add(server['id'])
        except Exception as e:
            logging.error(f"Error loading monitored servers: {e}")
        return servers

    def reload_monitors(self):
        self.monitored_channels = self.load_monitored_channels()
        self.monitored_servers = self.load_monitored_servers()

    @staticmethod
    def _servers_file_mtime():
        try:
            return SERVERS_FILE.stat().st_mtime_ns
        except OSError:
            return None

    def _refresh_monitors_if_changed(self):
        # Servers/channels edited in the Servers tab apply right away, without Stop/Start.
        mtime = self._servers_file_mtime()
        if mtime != self._servers_mtime:
            self._servers_mtime = mtime
            self.reload_monitors()

    async def on_ready(self):
        logging.info(f'Logged in as {self.user}')
        # The snipe bot only accepts Real/Bait/Blacklist clicks from this account.
        if CONFIG_DATA.get("sniper_account_id") != str(self.user.id):
            CONFIG_DATA["sniper_account_id"] = str(self.user.id)
            save_settings()

        global sniper_active
        sniper_active = True
        self.main_window.run_on_ui(self.main_window._on_sniper_ready)
        self.main_window.keyword_matcher = KeywordMatcher(KEYWORDS_FILE)
        self.main_window.keyword_matcher.update_categories(CONFIG_DATA)
        self.main_window.token_invalid = False
        self.main_window.run_on_ui(self.main_window.discord_reconnected)
        logging.info("Sniper Started")
        if handoff_windows():  # tests have no Windows layer: they never look at real programs
            logging.info(f"Fast Join at start: {roblox_handoff_status()}")

    async def on_connect(self):
        logging.info("Connected to Gateway, waiting for ready...")

    async def on_disconnect(self):
        self.main_window.run_on_ui(self.main_window.discord_disconnected)

    async def on_resumed(self):
        self.main_window.run_on_ui(self.main_window.discord_reconnected)

    async def on_error(self, event_method, *args, **kwargs):
        logging.error(f"Discord client error in {event_method}: args={args}, kwargs={kwargs}", exc_info=True)
        
        # dont let on_message handler errors crash the client
        if event_method == 'on_message':
            if args and len(args) > 0:
                message = args[0]
                logging.error(f"Failed to process message from {message.author if hasattr(message, 'author') else 'unknown'}")

    async def on_raw_message_edit(self, payload):
        # Alert when someone edits a message we already sniped (e.g. adds "gone" after posting).
        try:
            info = SNIPE_HISTORY.get(str(payload.message_id))
            new_content = (payload.data or {}).get("content")
            if not info:
                await self._recheck_edited(payload, new_content)
                return
            if new_content is None or new_content == info["content"]:
                return  # only link previews/embeds changed
            post_alert_reply(info, build_edit_embed(info, new_content), "Edited message alert",
                             once_key=alert_key("Edited", info, new_content))
            info["content"] = new_content
            save_snipe_history()
        except Exception as e:
            logging.error(f"Error handling edited message: {type(e).__name__}")

    EDIT_RECHECK_MINUTES = 10
    SPLIT_SECONDS = 30  # a keyword message and a link message from the same person count together

    async def _recheck_edited(self, payload, new_content):
        # Someone posted the link first and added the keyword later: check the edited message like a new one.
        if not new_content or getattr(payload, "channel_id", None) is None:
            return
        self._refresh_monitors_if_changed()
        if str(payload.channel_id) not in self.monitored_channels or str(payload.guild_id) not in self.monitored_servers:
            return
        age = datetime.now(timezone.utc) - discord.utils.snowflake_time(int(payload.message_id))
        if age.total_seconds() > self.EDIT_RECHECK_MINUTES * 60:
            return  # old messages being edited (e.g. "ended") aren't new snipes
        if not sniper_active or sniper_paused or self.main_window.is_processing:
            logging.info(f"Message {payload.message_id} was edited, but the sniper is "
                         f"{'paused' if sniper_paused else 'busy' if sniper_active else 'stopped'}; not checked")
            return
        message = getattr(payload, "message", None)  # the edited message, sent with the event
        if message is None or (message.content or "") != new_content:
            channel = self.get_channel(int(payload.channel_id))
            if channel is None:
                logging.warning(f"Message {payload.message_id} was edited in a channel the sniper can't see; not checked")
                return
            message = await channel.fetch_message(int(payload.message_id))
        logging.info(f"Message {payload.message_id} was edited; checking it again")
        await self.on_message(message)

    async def on_raw_message_delete(self, payload):
        try:
            # Kept in History (a poster deleting their message must not erase a snipe you joined); flagged instead,
            # which also keeps the delete alert to one post.
            info = SNIPE_HISTORY.get(str(payload.message_id))
            if info and not info.get("deleted"):
                info["deleted"] = True
                save_snipe_history()
                logging.info(f"Message {payload.message_id} ({info.get('category') or '?'}) was deleted by its poster; "
                             "its History entry is kept")
                post_alert_reply(info, build_delete_embed(info), "Deleted message alert",
                                 once_key=alert_key("Deleted", info))
        except Exception as e:
            logging.error(f"Error handling deleted message: {type(e).__name__}")

    MAX_MESSAGE_AGE_SECONDS = 60

    async def on_message(self, message):
        channel_id = str(getattr(message.channel, "id", ""))
        if channel_id in self.monitored_channels:
            self.main_window.channel_activity[channel_id] = time.time()  # Servers page: last activity
        # Paused messages still go on: process_server_link logs each snipe it skips because of the pause.
        if not sniper_active or self.main_window.is_processing:
            return
        bot_user = getattr(getattr(SNIPE_BOT, "client", None), "user", None)
        if str(getattr(message.author, "id", "")) in (OWN_BOT_ID, str(getattr(bot_user, "id", None))):
            return  # the snipe bot's own posts (its "Message Edited" alert repeats the link and the biome)

        try:
            self._refresh_monitors_if_changed()
            channel_id = str(message.channel.id)
            guild_id = str(message.guild.id) if message.guild else None  # DMs have no server
            
            if channel_id not in self.monitored_channels or guild_id not in self.monitored_servers:
                return

            content = message.content or ""
            for snapshot in getattr(message, "message_snapshots", None) or []:  # forwarded messages
                content += "\n" + (getattr(snapshot, "content", "") or "")
            has_link = bool(URLExtractor.extract_urls(URLExtractor.clean_content(content)))
            now = time.time()
            key = (channel_id, str(message.author.id))
            previous = self._recent_by_author.get(key)
            self._recent_by_author[key] = (now, content, has_link, message)
            if len(self._recent_by_author) > 500:  # forget old entries
                self._recent_by_author = {k: v for k, v in self._recent_by_author.items() if now - v[0] <= self.SPLIT_SECONDS}
            if previous and now - previous[0] <= self.SPLIT_SECONDS and previous[2] != has_link:
                # "jester" in one message and the link in the next (or the other way round): read them together
                content = previous[1] + "\n" + content
                if not has_link:
                    message = previous[3]  # the snipe is the message that holds the link
                has_link = True

            for url in URLExtractor.extract_urls(content):  # every link post, for the duplicate URL check
                remember_link_post(url, message.author.id, getattr(message.author, "name", None), message.id,
                                   getattr(message, "jump_url", None), content)
            content_lower = content.lower()
            if not any(url_indicator in content_lower for url_indicator in ['roblox', 'ro.pro', 'ropro', 'join-rbx', 'https', 'http']):
                if not message.embeds:
                    return
            
            embeds_data = []
            if message.embeds:
                for embed in message.embeds:
                    embed_dict = embed.to_dict()
                    embeds_data.append(embed_dict)
                
                if not embeds_data and not content:
                    return
            
            is_forward = "forward" in str(getattr(getattr(message, "reference", None), "type", "")).lower()
            if CONFIG_DATA.get("ignore_messages_that_respond", False) and message.reference and not is_forward:
                logging.warning(f"Message {message.id} is replying, skipping")
                return

            if is_blacklisted_user(message.author.id):
                logging.info(f"Message {message.id} is from a user you blacklisted, skipping")
                return

            # An edited message counts from its edit (the keyword added later), not from when it was first posted
            posted = getattr(message, "edited_at", None) or getattr(message, "created_at", None)
            age = now - posted.timestamp() if isinstance(posted, datetime) else None
            if age is not None and age > self.MAX_MESSAGE_AGE_SECONDS:
                # two Hell snipes acted on messages 294 s and 523 s old (read late after a reconnect)
                logging.info(f"Message {message.id} was posted {age:.0f} s ago, skipping (older than "
                             f"{self.MAX_MESSAGE_AGE_SECONDS} s: the server is likely gone)")
                return

            # Keep a reference: asyncio holds tasks only weakly, so an unreferenced snipe could be dropped mid-run.
            if not hasattr(self, "_snipe_tasks"):
                self._snipe_tasks = set()
            task = asyncio.create_task(self.main_window.process_server_link(
                content,  
                embeds=embeds_data if message.author.bot else None, 
                discord_user_id=self.user.id, 
                discord_channel_id=message.channel.id, 
                discord_server_id=message.guild.id, 
                discord_message_id=message.id, 
                avatar_url=self.user.display_avatar.url,
                message=message
            ))
            self._snipe_tasks.add(task)
            task.add_done_callback(self._snipe_tasks.discard)
        except Exception as e:
            logging.error(f"Error in on_message handler: {e}", exc_info=True)





if __name__ == "__main__":
    if "--presence" in sys.argv:  # the Discord status helper (see _start_presence): no window, ends with TERVA
        parent = int(sys.argv[sys.argv.index("--presence") + 1])
        logging.basicConfig(filename=str(SETTINGS_DIR / "logs" / "rich-presence.log"), filemode="w", level=logging.INFO,
                            format="%(asctime)s - %(message)s")
        discord_presence.run_helper(lambda: str(latest_roblox_log() or "") or None, SETTINGS_FILE,
                                    PRESENCE_PUBLIC_FILE, lambda: psutil.pid_exists(parent),
                                    str(PRESENCE_PAUSED_FILE), CURRENT_VERSION)
        sys.exit(0)
    finish_update_from_argv()  # before anything else: the old copy may still be closing
    if another_copy_running():  # opened again (e.g. while the first copy was still loading): show that one instead
        hand_over_to_running_copy(sys.argv[1:])
        sys.exit(0)
    if len(sys.argv) > 1:
        if send_to_existing_instance(sys.argv[1:]):
            sys.exit(0)

    app = QApplication(sys.argv)
    update_check = start_update_check()
    if update_check is None:  # no update check: the loading card shows from the first moment
        splash("Opening\u2026", 0.05)
    setup_logging()
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(APP_LOGO))
    
    dark_palette = QPalette()
    dark_palette.setColor(QPalette.ColorRole.Window, QColor(30, 30, 30))
    dark_palette.setColor(QPalette.ColorRole.WindowText, Qt.GlobalColor.white)
    dark_palette.setColor(QPalette.ColorRole.Base, QColor(35, 35, 35))
    dark_palette.setColor(QPalette.ColorRole.AlternateBase, QColor(45, 45, 45))
    dark_palette.setColor(QPalette.ColorRole.ToolTipBase, Qt.GlobalColor.white)
    dark_palette.setColor(QPalette.ColorRole.ToolTipText, Qt.GlobalColor.white)
    dark_palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.white)
    dark_palette.setColor(QPalette.ColorRole.Button, QColor(50, 50, 50))
    dark_palette.setColor(QPalette.ColorRole.ButtonText, Qt.GlobalColor.white)
    dark_palette.setColor(QPalette.ColorRole.BrightText, Qt.GlobalColor.red)
    dark_palette.setColor(QPalette.ColorRole.Link, QColor(242, 141, 179))
    dark_palette.setColor(QPalette.ColorRole.Highlight, QColor(232, 115, 159))
    dark_palette.setColor(QPalette.ColorRole.HighlightedText, Qt.GlobalColor.black)
    app.setPalette(dark_palette)
    
    load_settings()
    migrate_old_autostart()
    if UPDATED_FROM:
        logging.info(f"Updated to {CURRENT_VERSION} (from {os.path.basename(UPDATED_FROM[0])})")
        if autostart_points_elsewhere():  # Start with Windows still opens the old EXE: point it at this one
            set_autostart(True, minimized=bool(CONFIG_DATA.get("start_minimized", True)))
    load_bundled_fonts()

    UI_FONT_SCALE = ui_font_size() / DEFAULT_FONT_SIZE  # module level: sets the global used by setStyleSheet
    apply_ui_font(app)
    apply_theme()
    apply_ui_effects()
    app.styleHints().colorSchemeChanged.connect(  # "Sync with Windows" follows the Windows light/dark setting live
        lambda _: apply_theme() if CONFIG_DATA.get("ui_appearance") == "Sync with Windows" else None)

    global gradient_theme_persist
    gradient_theme_persist = CONFIG_DATA.get("gradient_theme", True)

    if update_on_open(update_check):
        sys.exit(0)

    local_server = QLocalServer()
    if not local_server.listen(APP_NAME):
        if send_to_existing_instance(sys.argv[1:]):
            sys.exit(0)
        else:
            QLocalServer.removeServer(APP_NAME)
            local_server.listen(APP_NAME)

    def handle_new_connection():
        # Opening the app again just brings the running copy to the front.
        socket = local_server.nextPendingConnection()
        if socket:
            socket.waitForReadyRead(500)
            socket.disconnectFromServer()
            socket.deleteLater()
        if "window" in globals():  # a copy opened while this one is still building its window: it shows anyway
            window.restore_from_tray()

    local_server.newConnection.connect(handle_new_connection)

    splash("Loading your settings\u2026", 0.4)
    window = MainWindow()
    splash("Preparing your pages\u2026", 0.65)
    window.local_server = local_server
    window.hide()
    
    window.initialize_ui()
    refresh_ui_fonts()  # re-apply the user's font and size everywhere once the window exists

    splash("Finishing up\u2026", 0.95)  # then splash() glides to 100 %, says "Ready", rests and fades
    app.processEvents()
    splash()  # the window is ready: close the opening splash
    if "--minimized" in sys.argv and getattr(window, "tray_icon", None):  # Start with Windows, minimized to the tray
        window._tray_hint_shown = True
    else:
        window.show()
        QTimer.singleShot(900, window.show_whats_new_if_new)  # after the window has drawn

    sys.exit(app.exec())
