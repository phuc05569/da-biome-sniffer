import logging
import ctypes
"""End-to-end checks of every feature, fully offline.

Builds the real MainWindow in Qt test mode (a throwaway settings folder, never your real one) and drives each feature
with fake Discord messages, fake Roblox processes and a fake bot connection. Nothing is sent to Discord or Roblox,
nothing is launched or killed. Run from the repo root:  python tests/test_features.py
"""
import platform
import re
import asyncio
import shutil
import json
import os
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QStandardPaths, QTimer, Qt

QStandardPaths.setTestModeEnabled(True)  # must happen before main.py picks its settings folder
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT / "builder")  # resource_path() looks here for the bundled icons and fonts when not frozen

from PyQt6.QtWidgets import QApplication, QMessageBox, QTableWidgetItem  # noqa: E402

app = QApplication([])
import main  # noqa: E402

assert "qttest" in str(main.SETTINGS_DIR), f"refusing to run outside the Qt test folder: {main.SETTINGS_DIR}"

RESULTS = []


import contextlib


@contextlib.contextmanager
def self_logs():
    """Collect what the app logs inside the block."""
    lines = []

    class _H(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())
    h, root = _H(), logging.getLogger()
    level = root.level
    root.addHandler(h)
    root.setLevel(logging.INFO)
    try:
        yield lines
    finally:
        root.removeHandler(h)
        root.setLevel(level)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    if os.environ.get("TEST_PROGRESS"):  # TEST_PROGRESS=1: print each result as it happens (finds crashes)
        print(("PASS " if ok else "FAIL ") + name, flush=True)


def pump(seconds=0.1):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()


# ---------- build the window with every outside connection replaced ----------
_real_shipped = main._shipped
main._shipped = lambda name: None  # the checks below use the app's built-in setup; the shipped one is checked on its own
for f in (main.SETTINGS_FILE, main.KEYWORDS_FILE, main.SERVERS_FILE):
    if f.exists():
        f.unlink()
main.load_settings()
main.load_bundled_fonts()
main.gradient_theme_persist = True
main.KEYWORDS_FILE.write_text(json.dumps(main.default_keywords_data()), encoding="utf-8")
main.SERVERS_FILE.write_text(json.dumps([{"name": "maincord", "id": "1186570213077041233", "enabled": True,
                                          "channels": [{"name": "biomes", "id": "1282542323590496277"}]}]), encoding="utf-8")
main.SNIPE_BOT.start = lambda *a, **k: None                      # never log the real bot in
main.LINK_CHECKER = types.SimpleNamespace(start=lambda uri: None, warm_up=lambda: None, stop_warm=lambda: None)  # never the real Roblox login
REAL_STARTUP_CHECKS = main.MainWindow.perform_startup_checks  # read by the startup checks below
main.MainWindow.perform_startup_checks = lambda self: None        # no Roblox/GitHub network calls
main.MainWindow.init_key_listener = lambda self: None             # no global keyboard hook
main.MainWindow.start_hotkey_monitor = lambda self: None
REAL_KILL_ROBLOX = main.MainWindow.kill_roblox_process
REAL_ENSURE_STARTED = main.MainWindow._ensure_roblox_started
REAL_IN_GAME_NOW = main.MainWindow._in_game_now
main.MainWindow._in_game_now = lambda self: None
main.MainWindow._current_job_id = lambda self: None  # never read your real Roblox  # never read your real Roblox's state
main.MainWindow._ensure_roblox_started = lambda self, exe, uri, wait=4.0: True  # never relaunch the real Roblox
main.MainWindow.kill_roblox_process = lambda self: None          # never close the real Roblox
REAL_RESTART_AND_JOIN, REAL_FAST_JOIN = main.MainWindow.restart_and_join, main.MainWindow.fast_join
REAL_CHECK_FAST_JOIN = main.MainWindow._check_fast_join
main.MainWindow.restart_and_join = lambda self, exe, uri: True   # (the Fast Join section uses the real ones,
main.MainWindow.fast_join = lambda self, uri, players=None: False  #  with every process and window faked)
REAL_FOCUS = main.MainWindow.focus_roblox_window

main.MainWindow.focus_roblox_window = lambda self: False         # never type into the real Roblox
main.SoundPlayer._run = lambda self: [self._queue.get() for _ in iter(int, 1)]  # tests never play real sound
REAL_CHECK_TOKEN = main.MainWindow.check_token_async
main.MainWindow.check_token_async = lambda self: None  # tests never send your (or a fake) token to Discord
REAL_INPUT_SHIELD = main.INPUT_SHIELD
main.INPUT_SHIELD = types.SimpleNamespace(hold=lambda s: None, release=lambda: None)  # never block your input
window = main.MainWindow()
window.initialize_ui()
window.notifier.offscreen = True  # notification cards are real widgets but never appear on your screen
window.show()
pump(0.5)

GUILD, CHANNEL = 1186570213077041233, 1282542323590496277
SOLS = "15532962292"


class FakeUser:
    def __init__(self, uid=111, name="poster", bot=False):
        self.id, self.name, self.display_name, self.bot = uid, name, name, bot
        self.display_avatar = types.SimpleNamespace(url="https://cdn.example/avatar.png")


def fake_message(content, mid=9001, author=None, channel=CHANNEL, guild=GUILD, reference=None, embeds=()):
    return types.SimpleNamespace(
        id=mid, content=content, embeds=list(embeds), reference=reference, author=author or FakeUser(),
        channel=types.SimpleNamespace(id=channel), guild=types.SimpleNamespace(id=guild),
        created_at=datetime.now(timezone.utc), jump_url=f"https://discord.com/channels/{guild}/{channel}/{mid}")


class Recorder:
    def __init__(self):
        self.launched, self.alerts, self.pauses = [], [], []


def run_snipe(text, rec, config=None, mid=9001, author=None, paused=False):
    """Feed one message through process_server_link with Roblox, the bot and pausing recorded."""
    saved = dict(main.CONFIG_DATA)
    main.CONFIG_DATA.update({"glitchsniping": True, "dreamsniping": True, "cybersniping": True, "singularitysniping": True,
                             "jestersniping": True, "voidcoinsniping": True, "rinsniping": True,
                             "auto_join_roblox": True, "auto_pause_sniper": True, "only_join_sols_links": True,
                             "snipe_ropro_links": True, "snipe_joinrbx_links": True, "snipe_roseal_links": True,
                             "snipe_fishstrap_links": True, "minimize_other_windows": False})
    main.CONFIG_DATA.update(config or {})
    main.sniper_active, main.sniper_paused = True, paused
    window.is_processing = False
    window.keyword_matcher = main.KeywordMatcher(main.KEYWORDS_FILE)

    async def roblox_running():
        return True, None

    async def ropro(url):
        rec.ropro_urls = getattr(rec, "ropro_urls", []) + [url]
        return f"roblox://placeId={SOLS}&linkCode=777"
    msg = fake_message(text, mid=mid, author=author)
    with mock.patch.object(window, "launch_game", side_effect=lambda uri: rec.launched.append(uri)), \
            mock.patch.object(window, "is_roblox_running", side_effect=roblox_running), \
            mock.patch.object(window, "resolve_ropro_link", side_effect=ropro), \
            mock.patch.object(window, "show_toast"), \
            mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda d, **k: rec.pauses.append(d)), \
            mock.patch.object(main, "send_snipe_alert", side_effect=lambda *a, **k: rec.alerts.append((a, k))):
        result = asyncio.run(window.process_server_link(text, message=msg, discord_message_id=mid,
                                                        discord_channel_id=CHANNEL, discord_server_id=GUILD))
    main.CONFIG_DATA.clear()
    main.CONFIG_DATA.update(saved)
    main.sniper_paused = paused  # the auto pause now sets the flag itself; checks look at rec.pauses
    return result


# ---------- 1. snipe detection: every link type ----------
LINKS = {
    "private server": ("glitch https://www.roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=12345678",
                       f"roblox://placeId={SOLS}&linkCode=12345678"),
    "share link": ("glitch https://www.roblox.com/share?code=abc123def456&type=Server",
                   "roblox://navigation/share_links?code=abc123def456&type=Server"),
    "JoinRBX public": ("glitch https://join-rbx.vexsys.site/public?placeid=15532962292&gameinstanceid=aaaa-bbbb",
                       f"roblox://experiences/start?placeId={SOLS}&gameInstanceId=aaaa-bbbb"),
    "JoinRBX private": ("glitch https://join-rbx.vexsys.site/private?placeid=15532962292&link_code=55555",
                        f"roblox://placeId={SOLS}&linkCode=55555"),
    "RoSeal": ("glitch https://roseal.live/join?placeId=15532962292&gameInstanceId=cccc-dddd",
               f"roblox://experiences/start?placeId={SOLS}&gameInstanceId=cccc-dddd"),
    "FishStrap": ("glitch https://fishstrap.app/v1/joingame?placeId=15532962292&gameInstanceId=eeee-ffff",
                  f"roblox://experiences/start?placeId={SOLS}&gameInstanceId=eeee-ffff"),
    "start deeplink": ("glitch https://www.roblox.com/games/start?placeId=15532962292&launchData=123/abc",
                       f"roblox://placeId={SOLS}&launchData=123/abc"),
    "RoPro": ("glitch https://ro.pro/1234567", f"roblox://placeId={SOLS}&linkCode=777"),
}
for name, (text, uri) in LINKS.items():
    rec = Recorder()
    run_snipe(text, rec)
    check(f"link type: {name} joins the right server", rec.launched == [uri], f"launched {rec.launched}")
    check(f"link type: {name} posts the bot alert", len(rec.alerts) == 1)

# ---------- 2. categories and keywords ----------
CATEGORY_TEXT = {"Glitched": "glitched", "Dreamspace": "dreamspace", "Cyberspace": "cyberspace",
                 "Singularity": "singularity", "Jester": "jester", "Void Coin": "void coin", "Rin": "rin"}
CATEGORY_KEY = {"Glitched": "glitchsniping", "Dreamspace": "dreamsniping", "Cyberspace": "cybersniping",
                "Singularity": "singularitysniping", "Jester": "jestersniping", "Void Coin": "voidcoinsniping",
                "Rin": "rinsniping"}
PAUSE_KEY = {"Glitched": "pause_duration_glitched", "Dreamspace": "pause_duration_dreamspace",
             "Cyberspace": "pause_duration_cyberspace", "Singularity": "pause_duration_singularity",
             "Jester": "pause_duration_jester", "Void Coin": "pause_duration_void_coin", "Rin": "pause_duration_rin"}
LINK = " https://www.roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=12345678"
for category, word in CATEGORY_TEXT.items():
    rec = Recorder()
    only_this = {key: key == CATEGORY_KEY[category] for key in CATEGORY_KEY.values()}
    only_this[PAUSE_KEY[category]] = 321
    run_snipe(word + LINK, rec, only_this)
    alert_category = rec.alerts[0][0][0] if rec.alerts else None
    check(f"category {category}: detected", alert_category == category, f"got {alert_category}")
    check(f"category {category}: pauses until Resume", rec.pauses == [None], f"paused {rec.pauses}")
    rec = Recorder()
    run_snipe(word + LINK, rec, {CATEGORY_KEY[category]: False})
    check(f"category {category}: ignored when switched off", not rec.launched and not rec.alerts)

rec = Recorder()
run_snipe("glitch pls" + LINK, rec)
check("global blacklist word (pls) skips the message", not rec.launched and not rec.alerts)
rec = Recorder()
run_snipe("glitch https://www.roblox.com/games/123456/Other-Game?privateServerLinkCode=1", rec)
check("links to other games are joined (Only Join Sol's RNG was removed)", rec.launched == ["roblox://placeId=123456&linkCode=1"])
rec = Recorder()
run_snipe("glitch" + LINK, rec, {"auto_join_roblox": False})
check("Auto Join off: Roblox not opened, alert still posted, no pause", not rec.launched and len(rec.alerts) == 1 and not rec.pauses)
rec = Recorder()
run_snipe("glitch" + LINK, rec, {"auto_pause_sniper": False})
check("Auto Pause off: no pause after a snipe", rec.launched and not rec.pauses)
rec = Recorder()
run_snipe("glitch https://ro.pro/1234567", rec, {"snipe_ropro_links": False})
check("RoPro links off: RoPro link skipped", not rec.launched)
rec = Recorder()
run_snipe("hello there", rec)
check("message without a link is ignored", not rec.launched and not rec.alerts)

# keyword false positives (found while reviewing)
rec = Recorder()
run_snipe("anyone? https://www.roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=40401234", rec,
          {key: key == "glitchsniping" for key in CATEGORY_KEY.values()})
check("keyword inside the link (404 in the link code) is not a Glitched snipe", not rec.launched,
      f"launched {rec.launched}")
rec = Recorder()
run_snipe("im using my server" + LINK, rec, {key: key == "singularitysniping" for key in CATEGORY_KEY.values()})
check("short keyword inside a word ('sing' in 'using') is not a Singularity snipe", not rec.launched,
      f"launched {rec.launched}")

ONLY_SINGULARITY = {key: key == "singularitysniping" for key in CATEGORY_KEY.values()}
ANSI = ("```ansi\n\x1b[7;33m\x1b[48;2;0;0;0m[Singularity]: The world around you distorts and stretches as you're pulled "
        "further and further into oblivion... There is no more escape.\x1b[0m\n```\n"
        "https://www.roblox.com/share?code=233a7ddafdac2e4bbda4aa2751b17d5d&type=Server")
rec = Recorder()
run_snipe(ANSI, rec, ONLY_SINGULARITY)
check("ANSI-coloured biome message with the name is a Singularity snipe",
      rec.launched == ["roblox://navigation/share_links?code=233a7ddafdac2e4bbda4aa2751b17d5d&type=Server"], f"{rec.launched}")
rec = Recorder()
run_snipe(ANSI.replace("[Singularity]: ", ""), rec, ONLY_SINGULARITY)
check("biome announcement line alone (no name) is a Singularity snipe", len(rec.launched) == 1)
rec = Recorder()
run_snipe(ANSI.replace("\x1b", "").replace("[Singularity]: ", "Singularity "), rec, ONLY_SINGULARITY)
check("colour codes without the escape character still detected", len(rec.launched) == 1)
for text, label in (("singu" + LINK, "'singu'"), ("SING server" + LINK, "'SING'"), ("singularity!!" + LINK, "'singularity!!'")):
    rec = Recorder()
    run_snipe(text, rec, ONLY_SINGULARITY)
    check(f"word-start keyword still matches {label}", len(rec.launched) == 1)
rec = Recorder()
run_snipe("glig" + LINK, rec, {key: key == "glitchsniping" for key in CATEGORY_KEY.values()})
check("misspelled keyword 'glig' still matches", len(rec.launched) == 1)
rec = Recorder()
run_snipe("glitch hopefully" + LINK, rec)
check("blacklist word at a word start ('hope' in 'hopefully') still blocks", not rec.launched)
# real-world evasion styles (from user examples)
ESC = "\x1b"
SHARE = " https://www.roblox.com/share?code=233a7ddafdac2e4bbda4aa2751b17d5d&type=Server"
JESTER_SPLIT = (f"```ansi\n{ESC}[7;45mJ{ESC}[7;40me{ESC}[7;45ms{ESC}[7;40mt{ESC}[7;45me{ESC}[7;40mr{ESC}[0m\n```⁩⁩\n"
                "Location:  behind house\nWorthwhile Stock: Oblivion Potion\nStatus: here" + SHARE)
rec = Recorder()
run_snipe(JESTER_SPLIT, rec, {key: key == "jestersniping" for key in CATEGORY_KEY.values()})
check("Jester written letter-by-letter in colour codes is detected", len(rec.launched) == 1, f"{rec.launched}")
ONLY_JESTER = {key: key == "jestersniping" for key in CATEGORY_KEY.values()}
rec = Recorder()
run_snipe("Exchange for Dark Points! Location: cave" + SHARE, rec, ONLY_JESTER)
check("the merchant line alone is NOT a Jester sign (removed on request)", not rec.launched)
SPACED_JESTER = (f"look {ESC}[2;31mJ{ESC}[0m   e  -  {ESC}[2;33ms{ESC}[0m ~ t    e  .  r  at the old house, come quick" + SHARE)
rec = Recorder()
run_snipe(SPACED_JESTER, rec, ONLY_JESTER)
check("'jester' with lots of spaces, symbols and colours between letters is detected", len(rec.launched) == 1)
rec = Recorder()
run_snipe("only jester" + SHARE, rec, ONLY_JESTER)
check("just typing 'jester' is detected", len(rec.launched) == 1)
DISGUISES = {
    "Cyrillic lookalikes": ("ѕіngulаrіtу now", ONLY_SINGULARITY),
    "small caps": ("ᴊᴇsᴛᴇʀ here", ONLY_JESTER),
    "emoji letters": ("🇯🇪🇸🇹🇪🇷 here", ONLY_JESTER),
    "strike/glitch marks": ("j̷e̷s̷t̷e̷r̷ here", ONLY_JESTER),
    "leetspeak": ("s1ngul4r1ty up", ONLY_SINGULARITY),
    "stretched letters": ("jeeeesterrrr omg", ONLY_JESTER),
    "one-letter typo": ("singularty up", ONLY_SINGULARITY),
}
for label, (text, config) in DISGUISES.items():
    rec = Recorder()
    run_snipe(text + SHARE, rec, config)
    check(f"disguise detected: {label}", len(rec.launched) == 1, f"{rec.launched}")
FANCY = "```ansi\n" + ESC + "[48;2;15;85;220m" + ESC + "[97m⭐-\U0001d412\U0001d408\U0001d40d\U0001d406\U0001d414\U0001d40b\U0001d400\U0001d411\U0001d408\U0001d413\U0001d418-⭐" + ESC + "[0m\n```" + SHARE
rec = Recorder()
run_snipe(FANCY, rec, ONLY_SINGULARITY)
check("fancy bold letters (\U0001d412\U0001d408\U0001d40d\U0001d406...) are read as normal letters", len(rec.launched) == 1)
rec = Recorder()
run_snipe("s i n g u l a r i t y  here" + SHARE, rec, ONLY_SINGULARITY)
check("spaced-out letters (s i n g u l a r i t y) are detected", len(rec.launched) == 1)

# ---------- 3. Discord message filters (on_message) ----------
client = main.DiscordClient(window)
client._connection.user = FakeUser(222, "me")
client.monitored_channels, client.monitored_servers = {str(CHANNEL)}, {str(GUILD)}
seen = []


async def fake_process(*a, **k):
    seen.append(k.get("discord_message_id"))


def deliver(msg):
    seen.clear()
    main.sniper_active, main.sniper_paused = True, False
    window.is_processing = False
    with mock.patch.object(window, "process_server_link", side_effect=fake_process):
        async def go():
            await client.on_message(msg)
            await asyncio.sleep(0)
        asyncio.run(go())
    return bool(seen)


check("monitored channel message is processed", deliver(fake_message("glitch" + LINK, mid=1)))
_old_msg = fake_message("glitch" + LINK, mid=901)
_old_msg.created_at = datetime.now(timezone.utc) - timedelta(seconds=300)
_new_msg = fake_message("glitch" + LINK, mid=902)
_new_msg.created_at = datetime.now(timezone.utc) - timedelta(seconds=30)
check("a snipe message older than 60 s is skipped (read late after a reconnect); a 30 s old one still goes",
      not deliver(_old_msg) and deliver(_new_msg))
_edited_msg = fake_message("glitch" + LINK, mid=903)
_edited_msg.created_at = datetime.now(timezone.utc) - timedelta(seconds=300)
_edited_msg.edited_at = datetime.now(timezone.utc) - timedelta(seconds=2)
check("a message posted 5 min ago but just edited (keyword added later) is still sniped", deliver(_edited_msg))
captured = []


async def capture_process(content, **k):
    captured.append((content, k.get("discord_message_id")))


def deliver_capture(msg):
    main.sniper_active, main.sniper_paused = True, False
    window.is_processing = False
    with mock.patch.object(window, "process_server_link", side_effect=capture_process):
        async def go():
            await client.on_message(msg)
            await asyncio.sleep(0)
        asyncio.run(go())


poster = FakeUser(321, "splitter")
deliver_capture(fake_message("jester at the old house", mid=501, author=poster))
deliver_capture(fake_message(LINK.strip(), mid=502, author=poster))
check("keyword in one message + link in the next (same person, 30 s) are read together",
      captured and "jester" in captured[-1][0] and captured[-1][1] == 502, f"{captured}")
captured.clear()
poster2 = FakeUser(654, "linkfirst")
deliver_capture(fake_message(LINK.strip(), mid=601, author=poster2))
deliver_capture(fake_message("its glitched", mid=602, author=poster2))
check("link first, keyword right after: also read together (snipe = the link message)",
      captured and "glitched" in captured[-1][0] and captured[-1][1] == 601, f"{captured}")
captured.clear()
fwd = fake_message("", mid=701, reference=types.SimpleNamespace(type="MessageReferenceType.forward"))
fwd.message_snapshots = [types.SimpleNamespace(content="singularity" + LINK)]
main.CONFIG_DATA["ignore_messages_that_respond"] = True
deliver_capture(fwd)
main.CONFIG_DATA["ignore_messages_that_respond"] = False
check("forwarded messages are read (and not skipped as replies)", captured and "singularity" in captured[-1][0], f"{captured}")
check("other channel is ignored", not deliver(fake_message("glitch" + LINK, mid=2, channel=42)))
main.CONFIG_DATA["ignore_messages_that_respond"] = True
check("Ignore replies on: reply skipped", not deliver(fake_message("glitch" + LINK, mid=3, reference=object())))
main.CONFIG_DATA["ignore_messages_that_respond"] = False
check("Ignore replies off: reply processed", deliver(fake_message("glitch" + LINK, mid=4, reference=object())))
main.CONFIG_DATA["blacklisted_discord_users"] = ["555"]
check("blacklisted user's message skipped", not deliver(fake_message("glitch" + LINK, mid=5, author=FakeUser(555))))
main.CONFIG_DATA["blacklisted_discord_users"] = []
main.sniper_paused = True
check("paused sniper ignores messages", not asyncio.run(client.on_message(fake_message("glitch" + LINK, mid=6))) and True)
main.sniper_paused = False

# server edits reach a running sniper (found while reviewing)
servers = json.loads(main.SERVERS_FILE.read_text(encoding="utf-8"))
servers.append({"name": "new server", "id": "999999999999999999", "enabled": True,
                "channels": [{"name": "biomes", "id": "888888888888888888"}]})
time.sleep(0.05)
main.SERVERS_FILE.write_text(json.dumps(servers), encoding="utf-8")
check("a server added while sniping is watched without restarting",
      deliver(fake_message("glitch" + LINK, mid=7, channel=888888888888888888, guild=999999999999999999)))

# an edit that adds the keyword is checked again (recent, not-yet-sniped messages only)
seen_edit = []
new_mid = int((time.time() * 1000 - 1420070400000)) << 22  # a Discord id for "now"
old_mid = int((time.time() * 1000 - 1420070400000 - 3600_000)) << 22  # an hour ago
edited = fake_message("glitch" + LINK, mid=new_mid)
fake_channel = types.SimpleNamespace(fetch_message=lambda mid: asyncio.sleep(0, result=edited))
main.sniper_active, main.sniper_paused = True, False


async def record_on_message(message):
    seen_edit.append(message.id)
with mock.patch.object(client, "get_channel", return_value=fake_channel),         mock.patch.object(client, "on_message", side_effect=record_on_message):
    for mid in (new_mid, old_mid):
        asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(
            message_id=mid, channel_id=CHANNEL, guild_id=GUILD, data={"content": "glitch" + LINK})))
check("a link posted first and edited to add the keyword is checked again", seen_edit == [new_mid], f"{seen_edit}")
check("edits to old messages (over 10 min) are not re-sniped", old_mid not in seen_edit)
seen_edit.clear()
with mock.patch.object(client, "get_channel", return_value=None),         mock.patch.object(client, "on_message", side_effect=record_on_message):
    asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(
        message_id=new_mid, channel_id=CHANNEL, guild_id=GUILD, data={"content": "glitch" + LINK}, message=edited)))
    check("edited message sent with the event is checked without fetching it", seen_edit == [new_mid], f"{seen_edit}")
    seen_edit.clear()
    main.sniper_paused = True
    with mock.patch.object(main.logging, "info") as log_info:
        asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(
            message_id=new_mid, channel_id=CHANNEL, guild_id=GUILD, data={"content": "glitch" + LINK}, message=edited)))
    main.sniper_paused = False
    check("edit while paused is skipped and the log says why",
          not seen_edit and any("paused" in str(c) for c in log_info.call_args_list))
    seen_edit.clear()
    new_server_msg = fake_message("glitch" + LINK, mid=new_mid, channel=888888888888888888, guild=999999999999999999)
    asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(
        message_id=new_mid, channel_id=888888888888888888, guild_id=999999999999999999,
        data={"content": "glitch" + LINK}, message=new_server_msg)))
    check("edits are re-checked in a server the user added (not only maincord)", seen_edit == [new_mid], f"{seen_edit}")

# end to end, real handler: a link with no keyword, then edited to add the keyword -> joined
def link_then_edit(paused_between=False, first_text="server here" + LINK):
    rec = Recorder()
    mid = (int(time.time() * 1000 - 1420070400000) << 22) + 77
    first, later = fake_message(first_text, mid=mid), fake_message("server here glitch" + LINK, mid=mid)
    main.sniper_active, main.sniper_paused = True, False
    window.is_processing = False

    async def running():
        return True, None

    async def go():
        await client.on_message(first)
        await asyncio.sleep(0.05)
        main.sniper_paused = paused_between
        await client.on_raw_message_edit(types.SimpleNamespace(message_id=mid, channel_id=CHANNEL, guild_id=GUILD,
                                                               data={"content": later.content}, message=later))
        for _ in range(40):  # posting and joining run side by side: wait for both (max 2 s)
            await asyncio.sleep(0.05)
            if rec.alerts and rec.launched:
                break
    with mock.patch.object(window, "launch_game", side_effect=lambda uri: rec.launched.append(uri)),             mock.patch.object(window, "is_roblox_running", side_effect=running),             mock.patch.object(window, "show_toast"),             mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda d, **k: rec.pauses.append(d)),             mock.patch.object(main, "send_snipe_alert", side_effect=lambda *a, **k: rec.alerts.append((a, k))):
        asyncio.run(go())
    main.sniper_paused = False
    return rec
main.CONFIG_DATA.update({"glitchsniping": True, "auto_join_roblox": True})
rec = link_then_edit()
check("REAL flow: link with no keyword, then edited to add 'glitch' -> joined and posted",
      len(rec.launched) == 1 and len(rec.alerts) == 1, f"{rec.launched} {len(rec.alerts)}")
rec = link_then_edit(paused_between=True)
check("REAL flow: the same edit while the sniper is paused is not joined", not rec.launched)
rec = link_then_edit(first_text="hello everyone")
check("REAL flow: plain text with no link, edited into link + keyword -> joined",
      len(rec.launched) == 1 and len(rec.alerts) == 1, f"{rec.launched} {len(rec.alerts)}")

# ---------- 4. edit / delete alerts ----------
posted = []
main.SNIPE_HISTORY.clear()
main.remember_snipe("7001", "Glitched", "glitch link", "https://discord.com/x", 111, "poster")
with mock.patch.object(main, "post_alert_reply", side_effect=lambda info, embed, label, **k: posted.append(label)):
    asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(message_id=7001, data={"content": "gone"})))
    asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(message_id=7001, data={"content": "gone"})))
    asyncio.run(client.on_raw_message_edit(types.SimpleNamespace(message_id=7999, data={"content": "x"})))
    asyncio.run(client.on_raw_message_delete(types.SimpleNamespace(message_id=7001)))
    asyncio.run(client.on_raw_message_delete(types.SimpleNamespace(message_id=7001)))
check("edit alert sent once for a sniped message", posted.count("Edited message alert") == 1, f"{posted}")
check("delete alert sent once for a sniped message", posted.count("Deleted message alert") == 1, f"{posted}")

# ---------- 5. bot vote buttons: anyone with the voter role, shared between every app ----------
saved_events = []


class _Thread:
    id = 4040

    async def send(self, content):
        saved_events.append(content)
        return types.SimpleNamespace(id=900000 + len(saved_events))


def click(custom_id, clicker, roles=(main.VOTER_ROLE_ID,), confirm=True):
    replies = []

    async def send_message(text, ephemeral=False, components=None):
        replies.append((text, components))

    async def edit_message(content=None, components=None):  # the post's button turns into "Are you sure?"
        replies.append((content, components))

    async def defer():  # a Real / Bait click: acknowledged silently, nothing sent
        replies.append((None, None))

    def make():
        return types.SimpleNamespace(component=types.SimpleNamespace(custom_id=custom_id),
                                     author=types.SimpleNamespace(id=clicker, roles=[types.SimpleNamespace(id=r) for r in roles]),
                                     response=types.SimpleNamespace(send_message=send_message, edit_message=edit_message,
                                                                    defer=defer),
                                     message=types.SimpleNamespace(id=4242))

    async def no_refresh(*a):
        return None
    with mock.patch.object(main.SNIPE_BOT, "data_thread", _Thread()), mock.patch.object(main.SNIPE_BOT, "_refresh_post", no_refresh), \
            mock.patch.object(main.SNIPE_BOT, "_revert_asking_later", lambda *a: None):
        asyncio.run(main.SNIPE_BOT._on_button_click(make()))
        asking = [b for b in (replies[0][1] or []) if b.custom_id.startswith("dbsc:")] if replies else []
        if confirm and asking:  # press "Are you sure?" on the post
            custom_id = asking[0].custom_id
            replies.clear()
            asyncio.run(main.SNIPE_BOT._on_button_click(make()))
    return [text for text, _ in replies]


main.SNIPE_HISTORY.clear()
main.CONFIG_DATA["bait_strikes"], main.CONFIG_DATA["real_votes"], main.CONFIG_DATA["blacklisted_discord_users"] = {}, {}, []
main.remember_snipe("8001", "Glitched", "glitch", None, 333, "baiter")
check("without the voter role a click is refused (privately) and nothing is saved",
      click("dbs2:bait:8001:333", 999, roles=())[0].startswith("Only members with the <@&1578017812792746115> role") and not saved_events)
first = click("dbs2:bait:8001:333", 222, confirm=False)
check("Strike as Bait asks 'Are you sure?' on the button itself (no message, nothing saved yet)",
      first == [None] and not saved_events, f"{first}")
click("dbs2:bait:8001:333", 222)
check("...and pressed again it is counted and saved to the shared data and History", len(saved_events) == 1 and main.SHARED_VOTES.tally("8001") == (0, 1)
      and main.SNIPE_HISTORY["8001"]["voted"] == {"bait"})
click("dbs2:bait:8001:333", 555)
check("a second role member's vote adds to the total (0 real, 2 bait)", main.SHARED_VOTES.tally("8001") == (0, 2))
check("...but the poster's record counts that snipe once", main.poster_record(333) == (0, 1), f"{main.poster_record(333)}")
click("dbs2:bait:8001:333", 222)
check("the same button again takes the vote back", main.SHARED_VOTES.tally("8001") == (0, 1))
click("dbs2:blacklist:8001:333", 222)
check("Blacklist User blacklists the poster for everyone", main.is_blacklisted_user(333))
click("dbs2:unblacklist:8001:333", 555)
check("Unblacklist User (another role member) removes them", not main.is_blacklisted_user(333))
check("test message button answers", click("dbs2:real:test:", 222)[0].startswith("✅ The vote buttons work"))
check("vote on an old post with an unknown poster explains why", "unknown" in click("dbs:real:123", 222)[0])
main.SNIPE_HISTORY.pop("1581249955245457459", None)
with mock.patch.object(main.logging, "info") as _info:
    click("dbs2:real:1581249955245457459:333", 222)
_lost = main.SNIPE_HISTORY.get("1581249955245457459") or {}
check("a vote for a snipe missing from History (post deleted) records a minimal entry with the vote, joined unknown",
      _lost.get("voted") == {"real"} and _lost.get("author_id") == "333" and "joined" not in _lost
      and any("isn't in History" in str(c.args[0]) for c in _info.call_args_list), f"{_lost}")
main.SNIPE_HISTORY.clear()
main.remember_snipe("9101", "Rin", "rin", None, 7, "x")
main.SNIPE_HISTORY.clear()
main.load_snipe_history()
check("snipes are remembered after a restart", "9101" in main.SNIPE_HISTORY and main.SNIPE_HISTORY["9101"]["category"] == "Rin")
pend = main.SnipeBot()
pend.client = types.SimpleNamespace(is_ready=lambda: False)
pend.post({"title": "x"}, label="Snipe", once_key="ID: 1")
pend.post({"title": "y"}, label="Snipe", once_key="ID: 2")
pend.pending[0] = (time.time() - 999,) + pend.pending[0][1:]
posted_later = []
pend.post = lambda *a, **k: posted_later.append(k["once_key"])
pend._flush_pending()
check("bot offline: snipes wait and are posted on reconnect; stale ones (2+ min) are dropped", posted_later == ["ID: 2"])
check("vote results and edit/delete alerts don't ping the role", main._webhook_ping(("", "Role"))[0] == "")
_bot = main.SnipeBot()
_bot.client = types.SimpleNamespace(user=types.SimpleNamespace(id=1))
_bot._read_data_message(types.SimpleNamespace(id=777001, author=types.SimpleNamespace(id=1), content=main.DATA_PREFIX +
                        json.dumps({"type": "vote", "snipe": "8500", "poster": "42", "voter": "7", "verdict": "real", "t": 1})))
_bot._read_data_message(types.SimpleNamespace(id=777002, author=types.SimpleNamespace(id=2), content=main.DATA_PREFIX +
                        json.dumps({"type": "blacklist", "target": "42", "by": "x", "on": True, "t": 2})))
check("other apps' votes are read from the data thread; messages not written by the bot are ignored",
      main.SHARED_VOTES.tally("8500") == (1, 0) and not main.is_blacklisted_user(42))

# duplicate private server URL
main.RECENT_LINKS.clear()
URL = "https://www.roblox.com/share?code=f1e3fcd7c9e76943aceb0162c7270177&type=Server"
main.remember_link_post(URL, 501, "purevanillacookie", 9001, "https://discord.com/channels/1/2/9001", URL + " we shouldnt type dreamspace")
prev = main.earlier_post_by_someone_else(URL, 502, 9002)
check("same link posted by a different user within 30 min is found", prev and prev["author_id"] == "501")
check("the same person reposting is not a duplicate", main.earlier_post_by_someone_else(URL, 501, 9003) is None)
check("older than 30 min is not a duplicate", main.earlier_post_by_someone_else(URL, 502, 9002, now=time.time() + 31 * 60) is None)
dup = main.build_duplicate_embed(prev)
check("duplicate card shows the previous post, poster and content",
      "Duplicate Private Server URL" in dup["description"] and "<@501>" in dup["fields"][0]["value"]
      and "we shouldnt type dreamspace" in dup["fields"][1]["value"] and dup["footer"]["text"] == "Duplicate URL Detection")

check("parse join links: share code and private link code",
      main.parse_join_link(URL) == ("share", "f1e3fcd7c9e76943aceb0162c7270177")
      and main.parse_join_link("https://www.roblox.com/games/15532962292/x?privateServerLinkCode=123") == ("private", ("15532962292", "123")))

# ---------- 6. Roblox types: which Roblox a snipe opens ----------
STORE = r"C:\Program Files\WindowsApps\ROBLOXCORPORATION.ROBLOX_2.650.1.0_x64__55nm5eh3cm0pr\Windows10Universal.exe"
PLAYER = r"C:\Users\u\AppData\Local\Roblox\Versions\version-abc\RobloxPlayerBeta.exe"
CALC = r"C:\Program Files\WindowsApps\Microsoft.WindowsCalculator_11.2_x64__8wekyb3d8bbwe\CalculatorApp.exe"
PHOTOS = r"C:\Program Files\WindowsApps\Microsoft.Windows.Photos_2024.1_x64__8wekyb3d8bbwe\Windows10Universal.exe"


def launch(processes, config=None):
    calls = []
    saved = dict(main.CONFIG_DATA)
    main.CONFIG_DATA.update({"auto_pick_roblox_version": True})
    main.CONFIG_DATA.update(config or {})
    fake_ps = [types.SimpleNamespace(info={"name": name}) for name, _ in processes]
    with mock.patch.object(main, "running_processes", return_value=list(processes)), \
            mock.patch.object(main.psutil, "process_iter", return_value=fake_ps), \
            mock.patch.object(main, "launch_uri_in_store_app", side_effect=lambda fam, uri: calls.append(("store", fam)) or True), \
            mock.patch.object(window, "find_roblox_executable", return_value=PLAYER), \
            mock.patch.object(main.os.path, "exists", return_value=True), \
            mock.patch.object(main.subprocess, "Popen", side_effect=lambda args: calls.append(("player", args[0]))), \
            mock.patch.object(main.os, "startfile", side_effect=lambda uri: calls.append(("default", uri)), create=True), \
            mock.patch.object(window, "kill_roblox_process", side_effect=lambda: calls.append(("kill",))):
        window.launch_game("roblox://placeId=1")
    main.CONFIG_DATA.clear()
    main.CONFIG_DATA.update(saved)
    return calls


KILL, STORE_JOIN, PLAYER_JOIN = ("kill",), ("store", "ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr"), ("player", PLAYER)
check("Roblox: only Store Roblox open -> restarted with the link in Store Roblox",
      launch([("Windows10Universal.exe", STORE)]) == [KILL, STORE_JOIN])
check("Roblox: Player open but it can't take the link -> restarted with the link",
      launch([("RobloxPlayerBeta.exe", PLAYER)]) == [KILL, PLAYER_JOIN])
check("Roblox: both open -> joins with Player",
      launch([("Windows10Universal.exe", STORE), ("RobloxPlayerBeta.exe", PLAYER)]) == [KILL, PLAYER_JOIN])
check("Roblox: none open -> just opens Player (nothing to close)", launch([]) == [PLAYER_JOIN])
check("Roblox: Auto-Pick off -> Player even if Store is open",
      launch([("Windows10Universal.exe", STORE)], {"auto_pick_roblox_version": False}) == [PLAYER_JOIN])
check("Roblox: other Store apps aren't mistaken for Roblox",
      launch([("Windows10Universal.exe", PHOTOS)]) == [PLAYER_JOIN])


class FakeProc:
    def __init__(self, name, exe):
        self.info = {"name": name, "exe": exe, "pid": 1}
        self.killed = False

    def kill(self):
        self.killed = True


procs = [FakeProc("RobloxPlayerBeta.exe", PLAYER), FakeProc("Windows10Universal.exe", STORE),
         FakeProc("Windows10Universal.exe", PHOTOS)]
with mock.patch.object(main.psutil, "process_iter", return_value=procs), \
        mock.patch.object(main.psutil, "wait_procs", return_value=([], [])) as waited:
    REAL_KILL_ROBLOX(window)  # the real one, only on fake processes
check("Close Roblox closes Roblox Player and Store Roblox", procs[0].killed and procs[1].killed)
check("Close Roblox waits until they have really exited (a Roblox started too early hands the link to the dying one)",
      waited.call_count == 1 and waited.call_args[0][0] == [procs[0], procs[1]])
check("Close Roblox leaves other Store apps (Photos) open", not procs[2].killed, "it force-closes every Windows10Universal.exe")
with mock.patch.object(main.psutil, "process_iter", return_value=[FakeProc("Windows10Universal.exe", PHOTOS)]):
    found = asyncio.run(window.get_roblox_version())[0]
check("Roblox detection ignores other Store apps", found is None, f"Photos detected as {found}")

# ---------- 7. account switcher ----------
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    live_cookie = tmp / "Roblox" / "LocalStorage" / "RobloxCookies.dat"
    accounts = tmp / "accounts"
    (accounts / "4242").mkdir(parents=True)
    (accounts / "4242" / "RobloxCookies.dat").write_text("account-cookie")
    (accounts / "4242" / "data.json").write_text(json.dumps({"username": "alt", "display_name": "alt"}))
    window.accounts_table.setRowCount(1)
    window.accounts_table.setItem(0, 1, QTableWidgetItem("4242"))
    boxes = []

    async def not_running():
        return False, None
    with mock.patch.object(main, "ROBLOX_COOKIES_PATH", live_cookie), mock.patch.object(main, "ACCOUNTS_DIR", accounts), \
            mock.patch.object(window, "is_roblox_running", side_effect=not_running), \
            mock.patch.object(QMessageBox, "information", side_effect=lambda *a, **k: boxes.append(("info", a[2]))), \
            mock.patch.object(QMessageBox, "warning", side_effect=lambda *a, **k: boxes.append(("warning", a[2]))):
        window.switch_account_by_row(0)
        check("switching with no Roblox login file says so instead of 'switched'",
              boxes and boxes[-1][0] == "warning", f"{boxes}")
        live_cookie.parent.mkdir(parents=True)
        live_cookie.write_text("old-cookie")
        boxes.clear()
        main.restart_roblox_on_next_snipe = False
        window.switch_account_by_row(0)
        check("account switch copies the saved login", live_cookie.read_text() == "account-cookie")
        check("switching while Roblox is closed doesn't ask for a restart", not main.restart_roblox_on_next_snipe,
              "it always thinks Roblox is running")

# ---------- 8. settings save and reload ----------
switches = [w for tab in (window.sniper_tab, window.settings_tab) for w in tab.findChildren(main.QCheckBox) if w.isEnabled()]
before = {id(w): w.isChecked() for w in switches}
for w in switches:
    w.blockSignals(True)
    w.setChecked(not w.isChecked())
    w.blockSignals(False)
window.save_settings()
saved_file = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
main.load_settings()
check("settings: every switch change is saved and reloads the same",
      all(main.CONFIG_DATA.get(k) == v for k, v in saved_file.items() if not isinstance(v, (dict, list))))
for w in switches:
    w.blockSignals(True)
    w.setChecked(before[id(w)])
    w.blockSignals(False)
window.save_settings()
stamp = main.SETTINGS_FILE.stat().st_mtime_ns
window.toast_notifications_cb = getattr(window, "notify_cb")
window.notify_cb.setChecked(not window.notify_cb.isChecked())
pump(1.2)
check("settings: auto-save writes a change without pressing Save", main.SETTINGS_FILE.stat().st_mtime_ns != stamp)
window.notify_cb.setChecked(not window.notify_cb.isChecked())
pump(1.0)

# ---------- 9. start / stop ----------
closed = []
loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()


async def fake_close():
    closed.append(True)
window.discord_client = types.SimpleNamespace(loop=loop, close=fake_close)
main.sniper_active = True
with mock.patch.object(window, "show_toast"):
    window.stop_sniping(toast=True)
time.sleep(0.3)
check("Stop disconnects the Discord account", closed == [True], "Stop forgets the client but leaves it connected")
loop.call_soon_threadsafe(loop.stop)
check("Stop sets the status pill to Stopped", window.status_label.text() == "Stopped")
check("Start button is the primary (not red) style when stopped", "#e5484d" not in (window.start_btn.styleSheet() or ""))

shown = []


class BadTokenClient:
    async def start(self, token):
        raise RuntimeError("Improper token has been passed.")
window.discord_client = BadTokenClient()
with mock.patch.object(window, "show_token_error", side_effect=lambda: shown.append("token dialog")), \
        mock.patch.object(window, "stop_sniping", side_effect=lambda *a, **k: shown.append("stopped")):
    t = threading.Thread(target=window.run_discord_in_thread)
    t.start()
    t.join(5)
    pump(0.5)
check("wrong Discord token: error shown and sniper stopped (from the Discord thread)", shown == ["token dialog", "stopped"], f"{shown}")
window.discord_client = None

# ---------- 9b. snipe still posted when Roblox fails to open ----------
rec = Recorder()


async def never_starts():
    return False, None
saved = dict(main.CONFIG_DATA)
main.CONFIG_DATA.update({"glitchsniping": True, "auto_join_roblox": True, "auto_pause_sniper": True})
main.sniper_active, main.sniper_paused = True, False
window.is_processing = False
window.keyword_matcher = main.KeywordMatcher(main.KEYWORDS_FILE)
real_sleep = asyncio.sleep
with mock.patch.object(window, "launch_game", side_effect=lambda uri: rec.launched.append(uri)), \
        mock.patch.object(window, "is_roblox_running", side_effect=never_starts), \
        mock.patch.object(window, "show_toast"), \
        mock.patch.object(main.asyncio, "sleep", side_effect=lambda *_: real_sleep(0)), \
        mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda d, **k: rec.pauses.append(d)), \
        mock.patch.object(main, "send_snipe_alert", side_effect=lambda *a, **k: rec.alerts.append(a)):
    asyncio.run(window.process_server_link("glitch" + LINK, message=fake_message("glitch" + LINK), discord_message_id=1,
                                           discord_channel_id=CHANNEL, discord_server_id=GUILD))
main.CONFIG_DATA.clear()
main.CONFIG_DATA.update(saved)
check("Roblox failed to open: snipe still posted, sniper not paused", len(rec.alerts) == 1 and not rec.pauses)

# ---------- 9c. bot: one post per snipe across everyone's apps ----------
class FakeEmbedFooter:
    def __init__(self, text):
        self.text = text


class FakeChannel:
    def __init__(self, footers):
        self.id = 1
        self.sent = []
        self.old = [types.SimpleNamespace(id=5550 + i, author=types.SimpleNamespace(id=1),
                                          embeds=[types.SimpleNamespace(footer=FakeEmbedFooter(f))]) for i, f in enumerate(footers)]

    def history(self, limit=40):
        async def gen():
            for m in self.old:
                yield m
        return gen()

    async def send(self, **kw):
        self.sent.append(kw)
        return types.SimpleNamespace(id=7777)


check("bot posts link built-in icons from GitHub (no upload), your own icons are still uploaded",
      main.hosted_icon_url(Path(main.resource_path("biome_icons")) / "hell.png") == main.HOSTED_ICONS + "hell.png"
      and main.hosted_icon_url(main.BIOME_ICONS_DIR / "hell.png") is None and main.hosted_icon_url(None) is None
      and (ROOT / "builder" / "biome_icons" / "hell.png").is_file())


def bot_send(channel, embed, once_key):
    bot = main.SnipeBot()
    bot.client = types.SimpleNamespace(get_channel=lambda cid: channel, user=types.SimpleNamespace(id=1))
    bot.channel_id = 1
    with mock.patch.object(main.asyncio, "sleep", side_effect=lambda *_: real_sleep(0)):
        return asyncio.run(bot._send(embed, None, None, None, None, once_key))


info = {"message_id": "123"}
ch = FakeChannel(["ID: 123"])
check("bot: a snipe another app already posted is not posted again", bot_send(ch, {"footer": {"text": "ID: 123"}}, main.alert_key("", info)) == 5550 and not ch.sent)
ch = FakeChannel(["ID: 999"])
check("bot: a new snipe is posted once", bot_send(ch, {"footer": {"text": "ID: 123"}}, main.alert_key("", info)) == 7777 and len(ch.sent) == 1)
class RaceChannel(FakeChannel):
    """Both apps checked at the same instant and both posted: the other app's post (older id) lands first."""
    def __init__(self, other_id):
        super().__init__([])
        self.other_id, self.deleted = other_id, []

    async def send(self, **kw):
        self.sent.append(kw)
        footer = kw["embed"].footer.text
        mine = types.SimpleNamespace(id=7777, author=types.SimpleNamespace(id=1), embeds=[types.SimpleNamespace(footer=FakeEmbedFooter(footer))])

        async def delete():
            self.deleted.append(7777)
        mine.delete = delete
        self.old = [types.SimpleNamespace(id=self.other_id, author=types.SimpleNamespace(id=1),
                                          embeds=[types.SimpleNamespace(footer=FakeEmbedFooter(footer))]), mine]
        return mine


ch = RaceChannel(7000)
kept = bot_send(ch, {"footer": {"text": "ID: 123"}}, main.alert_key("", info))
check("bot: two apps post the same snipe at the same instant -> the newer post deletes itself, one is left",
      kept == 7000 and ch.deleted == [7777], f"{kept} {ch.deleted}")
ch = RaceChannel(8000)
kept = bot_send(ch, {"footer": {"text": "ID: 123"}}, main.alert_key("", info))
check("bot: ...and the app with the older post keeps it", kept == 7777 and not ch.deleted)
edit_key = main.alert_key("Edited", info, "gone")
ch = FakeChannel(["ID: 123"])
bot_send(ch, {"footer": {"text": "User edited their message after detection"}}, edit_key)
check("bot: edit alert keeps its footer text and is marked", ch.sent and ch.sent[0]["embed"].footer.text == f"User edited their message after detection | {edit_key}")
ch = FakeChannel([f"User edited their message after detection | {edit_key}"])
check("bot: the same edit alert from another app is not posted twice", bot_send(ch, {}, edit_key) == 5550 and not ch.sent)

# ---------- 9d. scrolling the page over a dropdown doesn't change it ----------
from PyQt6.QtCore import QPoint, QPointF, Qt as _Qt  # noqa: E402
from PyQt6.QtGui import QWheelEvent  # noqa: E402
window.open_settings("Appearance")
pump(0.5)
before_font = window.font_combo.currentText()
wheel = QWheelEvent(QPointF(5, 5), QPointF(window.font_combo.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                    _Qt.MouseButton.NoButton, _Qt.KeyboardModifier.NoModifier, _Qt.ScrollPhase.NoScrollPhase, False)
QApplication.sendEvent(window.font_combo, wheel)
pump(0.4)
check("scrolling over the font dropdown scrolls the page, not the font", window.font_combo.currentText() == before_font,
      f"focus={window.font_combo.hasFocus()} policy={window.font_combo.focusPolicy()} now={window.font_combo.currentText()}")

# ---------- 10. appearance ----------
bg = window.bg_widget
check("the default background (the Violet Bloom picture) never redraws on a timer",
      (main.CONFIG_DATA.get("ui_wallpaper") == "builtin:Violet Bloom" and bg.is_static() and not bg.timer.isActive()),
      f"{main.CONFIG_DATA.get('ui_wallpaper')} {bg.timer.isActive()}")
saved_look = {k: main.CONFIG_DATA.get(k) for k in ("ui_wallpaper", "ui_stars")}
window._set_wallpaper("")  # the moving galaxy with stars, for the animation checks (set like a user would)
window.stars_cb.setChecked(True)
window.stillbackground_cb.setChecked(False)
window.reduce_animations_cb.setChecked(True)
pump(0.1)
check("Reduce Animations doesn't stop the background", bg.timer.isActive())
window.reduce_animations_cb.setChecked(False)
window.stillbackground_cb.setChecked(True)
pump(0.1)
check("Still Background freezes the background", not bg.timer.isActive())
window.stillbackground_cb.setChecked(False)
pump(0.1)
check("turning Still Background off starts it again", bg.timer.isActive())
window.stars_cb.setChecked(False)
window.gradient_cb.setChecked(False)
pump(0.2)
check("a flat galaxy without stars stops redrawing by itself", not bg.timer.isActive())
window.stars_cb.setChecked(bool(saved_look["ui_stars"]))
window._set_wallpaper(saved_look["ui_wallpaper"] or "")
window.font_combo.setCurrentFont(main.QFont("Inter"))
window.font_size_combo.setCurrentText("13 pt")
pump(0.3)
check("font and size apply to the whole app", app.font().family() == "Inter" and app.font().pointSize() == 13)
check("fixed-size widgets grow with the font", window.nav_buttons[0].height() > 32)
window.font_combo.setCurrentFont(main.QFont("DM Sans"))
window.font_size_combo.setCurrentText("10 pt")
pump(0.3)
check("back to default font size restores sizes", window.nav_buttons[0].height() == 32, f"{window.nav_buttons[0].height()}")
window.transparency_slider.setValue(40)
pump(0.4)
check("transparency slider is saved to settings", main.CONFIG_DATA.get("ui_transparency") == 40)
window.transparency_slider.setValue(0)
window.tab_widget.setCurrentIndex(4)  # Accounts
pump(0.6)
for _ in range(30):  # a busy machine slows the slide down: wait for it to land
    if window.nav_pill.anim.state() != main.QVariantAnimation.State.Running:
        break
    pump(0.1)
check("sidebar pill lands on the current page", abs(window.nav_pill.y() - window.nav_buttons[4].y()) <= 1,
      f"pill {window.nav_pill.y()} button {window.nav_buttons[4].y()} page {window.tab_widget.currentWidget().__class__.__name__}")

# ---------- 11. removed features stay removed ----------
check("owner card, Roblox helper and Bloxlink are gone",
      not hasattr(main, "lookup_server") and not hasattr(main, "bloxlink_roblox_id") and "roblox_helper_login" in main.REMOVED_SETTINGS)
SOURCE = (ROOT / "main.py").read_text(encoding="utf-8")
check("no GitHub downloads left in the app (the icon link is only handed to Discord)",
      [l.strip() for l in SOURCE.splitlines() if "raw.githubusercontent" in l]
      == ['HOSTED_ICONS = "https://raw.githubusercontent.com/phuc05569/terva/biome-icons/"'])
check("no dashboard / solsniper:// code left", "websocket" not in SOURCE.lower() and "solsniper://" not in SOURCE)
check("Gradient Theme and Only Join Sol's RNG switches are gone",
      not hasattr(window, "gradient_theme_cb") and not hasattr(window, "only_join_sols_links_cb"))
old = {"webhook_url": "https://example.invalid/old", "bot_token": "x", "ws_token": "y", "hide_from_board": True,
       "only_join_sols_links": True, "gradient_theme": False}
main.SETTINGS_FILE.write_text(json.dumps(dict(json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8")), **old)), encoding="utf-8")
main.load_settings()
main.save_settings()
reloaded = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
check("old webhook/bot/dashboard settings are wiped from settings.json", not any(k in reloaded for k in main.REMOVED_SETTINGS))
check("everyone gets the gradient look", reloaded.get("gradient_theme") is True and main.CONFIG_DATA["gradient_theme"] is True)
_keep = dict(main.CONFIG_DATA)
_old = dict(reloaded, token="old-token", override_protocol_enabled=True, override_protocol_path="C:/x/RobloxPlayerBeta.exe",
            override_protocol_version="version-old", setup_again="4.13.0", sound_volume=37)
main.SETTINGS_FILE.write_text(json.dumps(_old), encoding="utf-8")
main.load_settings()
_again = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
check("4.13.1 asks once more for the Discord token and Roblox version (other settings kept)",
      _again["token"] == "" and _again["override_protocol_enabled"] is False and _again["override_protocol_path"] == ""
      and _again["setup_again"] == main.SETUP_AGAIN and _again.get("sound_volume") == 37
      and _again["roblox_links_checked"] is False)
main.CONFIG_DATA["token"] = "new-token"; main.save_settings(); main.load_settings()
check("... only once: a token added afterwards stays", main.CONFIG_DATA["token"] == "new-token")
main.CONFIG_DATA.clear(); main.CONFIG_DATA.update(_keep); main.save_settings()
SPEC = (ROOT / "builder" / "sniper.spec").read_text(encoding="utf-8")
BUNDLED = ["assets/snipermeow_channels.json", "assets/globalmeow_channels.json"] + [f"assets/{n}.png" for n in
           ("roblox", "windows_store", "bloxstrap", "fishstrap")]
check("version icons and channel warnings are bundled into the EXE; vex and yeswe Credits pictures too",
      all((ROOT / f).exists() and f"'../{f}'" in SPEC for f in BUNDLED)
      and all(f"('{n}', '.')" in SPEC and (ROOT / "builder" / n).exists() for n in ("vex.png", "yeswe.png"))
      and "github.com/vexsyx" in SOURCE and "github.com/the2727" in SOURCE
      and "discord.com/users/1018875765565177976" in SOURCE and "roblox.com/users/551612000" in SOURCE)
toggled = []
saved = dict(main.CONFIG_DATA)
main.CONFIG_DATA.update({"open_roblox_toggle": False, "stop_sniper_toggle": False, "toggle_sniper_toggle": True,
                         "toggle_sniper": "f9", "loading_asset_skipper_toggle": False, "main_menu_skipper_toggle": False})
with mock.patch.object(window, "is_key_pressed", return_value=True),         mock.patch.object(window, "toggle_sniping", side_effect=lambda: toggled.append(threading.current_thread() is threading.main_thread())),         mock.patch.object(main.time, "sleep"):
    t = threading.Thread(target=window.handle_hotkeys)
    t.start()
    t.join(5)
    pump(0.3)
main.CONFIG_DATA.clear()
main.CONFIG_DATA.update(saved)
check("Toggle Sniper hotkey runs on the UI thread", toggled == [True], f"{toggled}")

# ---------- 12. themes ----------
window.appearance_combo.setCurrentText("Light")
window.accent_combo.setCurrentText("Ocean")
window.gradient_cb.setChecked(False)
pump(0.4)
# the visible Start buttons (Home and the sidebar panel); the old pre-redesign page is never shown or re-styled
check("theme applies live (light mode, Ocean accent)", main.theme()["light"]
      and "rgb(79, 156, 240)" in window.home_page.toggle.styleSheet()
      and "rgb(79, 156, 240)" in window.sidebar_status.button.styleSheet(), window.home_page.toggle.styleSheet()[:160])
check("gradient switch off: main buttons are flat", "qlineargradient" not in window.home_page.toggle.styleSheet())
window.save_settings()
saved_theme = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
check("theme choice is saved", (saved_theme.get("ui_appearance"), saved_theme.get("ui_accent"), saved_theme.get("ui_gradient"))
      == ("Light", "Ocean", False))
check("only main actions are solid: Export is a quiet (subtle) button", all(
    b.kind == "subtle" for b in window.keywords_page.findChildren(main.DSButton) if b.text() == "Export"))
onyx = [c for c in window.theme_cards if c.appearance == "Onyx"][0]
gold = [w for w in window.accent_swatches if w.accent_name == "Gold"][0]
onyx.click()
gold.click()
pump(0.4)
check("clicking a theme preview and a color circle switches the theme",
      main.CONFIG_DATA["ui_appearance"] == "Onyx" and main.CONFIG_DATA["ui_accent"] == "Gold" and onyx.isChecked() and gold.isChecked())
window.appearance_combo.setCurrentText("Dark")
window.accent_combo.setCurrentText("Sakura")
window.gradient_cb.setChecked(True)
pump(0.3)
with mock.patch.object(main.QColorDialog, "getColor", return_value=main.QColor("#12ab34")):
    window.custom_swatch.click()
    pump(0.4)
check("rainbow circle: a picked custom color becomes the accent",
      main.CONFIG_DATA["ui_accent"] == "Custom" and main.CONFIG_DATA["ui_custom_accent"] == "#12ab34"
      and main.theme()["accent"] == (18, 171, 52) and "rgb(18, 171, 52)" in window.home_page.toggle.styleSheet()
      and window.custom_swatch.isChecked())
window._set_wallpaper("")  # the galaxy (the default is now a wallpaper)
window.stars_cb.setChecked(False)
window.gradient_cb.setChecked(False)
pump(0.3)
flat = window.bg_widget._galaxy_frame().copy()
samples = {flat.pixelColor(x, y).name() for x in range(5, flat.width(), 97) for y in range(5, flat.height(), 89)}
check("Gradient off + Stars off: background is one flat colour", len(samples) == 1, f"{len(samples)} colours")
window.gradient_cb.setChecked(True)
pump(0.3)
glow = window.bg_widget._galaxy_frame().copy()
check("Gradient on: background has the gradient and glow clouds again",
      len({glow.pixelColor(x, y).name() for x in range(5, glow.width(), 97) for y in range(5, glow.height(), 89)}) > 5)
check("Stars switch off is saved", main.CONFIG_DATA["ui_stars"] is False)
window.stars_cb.setChecked(True)
window.appearance_combo.setCurrentText("Dark")
window.accent_combo.setCurrentText("Sakura")
pump(0.3)
check("pickers follow the saved choice", [c.appearance for c in window.theme_cards if c.isChecked()] == ["Dark"]
      and [w.accent_name for w in window.accent_swatches if w.isChecked()] == ["Sakura"])

# ---------- 13. tiling look: wallpaper, status bar ----------
from PyQt6.QtGui import QImage as _QImage  # noqa: E402
wall = Path(tempfile.gettempdir()) / "dbs_test_wall.png"
img = _QImage(64, 40, _QImage.Format.Format_RGB32)
img.fill(main.QColor("#6a5acd"))
img.save(str(wall))
window._set_wallpaper(str(wall))
pump(0.2)
check("wallpaper: your picture fills the background and is saved",
      window.bg_widget._wallpaper() is not None and json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))["ui_wallpaper"] == str(wall))
window._set_wallpaper("")
check("wallpaper: 'Use galaxy' goes back to the galaxy", window.bg_widget._wallpaper() is None)
added = []
for name in ("mine.png", "mine.png"):
    with mock.patch.object(main.QFileDialog, "getOpenFileName", return_value=(str(wall), "")):
        window._choose_wallpaper()
    pump(0.2)
customs = main.CONFIG_DATA["ui_custom_wallpapers"]
check("Custom adds each picture to the gallery (a copy in the settings folder)",
      len(customs) == 2 and all(Path(c).exists() and Path(c).parent == main.SETTINGS_DIR / "wallpapers" for c in customs)
      and sum(1 for t in window.wallpaper_thumbs if t.deletable) == 2 and main.CONFIG_DATA["ui_wallpaper"] == customs[-1])
strip = window.wallpaper_strip
window.open_settings("Appearance")
pump(0.4)
_tops = {t.geometry().top() for t in window.wallpaper_thumbs}
check("the wallpaper pictures wrap onto more lines and all fit inside the card",
      len(_tops) >= 1 and all(t.geometry().right() <= strip.width() for t in window.wallpaper_thumbs), str(_tops))
last = customs[-1]
victim = [t for t in window.wallpaper_thumbs if t.choice == last][0]
victim.delete_requested.emit(last)
pump(0.2)
check("the x button deletes a custom wallpaper (and its copy); the current one falls back to the galaxy",
      last not in main.CONFIG_DATA["ui_custom_wallpapers"] and not Path(last).exists() and main.CONFIG_DATA["ui_wallpaper"] == "")
for c in list(main.CONFIG_DATA["ui_custom_wallpapers"]):
    window._delete_custom_wallpaper(c)
window.tab_widget.setCurrentIndex(2)
pump(0.3)
window.title_bar.refresh_bar()
window.title_bar.refresh_bar()
bar = window.title_bar
check("status bar text is centred on the window", abs(bar.center_label.geometry().center().x() - bar.width() // 2) <= 1,
      f"{bar.center_label.geometry()} in {bar.width()}")
window.nav_buttons[5].click()
pump(0.3)
check("clicking a sidebar row switches page", window.tab_widget.currentWidget() is window.settings_page)
check("buttons are never narrower than their text",
      all(b.width() >= b.fontMetrics().horizontalAdvance(b.text()) + 8 for b in window.findChildren(main.QPushButton)
          if b.isVisible() and b.text() and b.minimumWidth() == b.maximumWidth()))

# ---------- snipe history page + sound ----------
from datetime import datetime, timezone
main.SNIPE_HISTORY.clear()
info = main.remember_snipe("h1", "Glitched", "glitch" + LINK, "https://discord.com/channels/1/2/3", 42, "poster")
info.update(keyword="glitch", joined=True, duplicate=False)
main.save_snipe_history()
window.tab_widget.setCurrentWidget(window.history_page)
pump(1.3)
t = window.history_page.table
check("History page lists a snipe (biome, keyword, poster, result)",
      t.rowCount() == 1 and [t.item(0, c).text() for c in (1, 2, 3, 4)] == ["Glitched", "glitch", "@poster", "Joined"],
      f"{[t.item(0, c).text() for c in range(t.columnCount())] if t.rowCount() else 'empty'}")
check("History is reachable from the sidebar", window.tab_widget.widget(1) is window.history_page
      and window.nav_buttons[1].text() == "History")
main.SNIPE_HISTORY.clear(); main.save_snipe_history(); pump(1.3)
check("empty History shows the empty message", t.rowCount() == 0 and window.history_page.empty.isVisibleTo(window))
with mock.patch.object(main.SoundPlayer, "play") as ps:
    main.CONFIG_DATA["snipe_sound"] = True; main.play_snipe_sound()
    main.CONFIG_DATA["snipe_sound"] = False; main.play_snipe_sound()
check("snipe sound plays when on, silent when off", ps.call_count == 1)
main.CONFIG_DATA["snipe_sound"] = True

# ---------- Fast Join: reuse the open Roblox ----------
def roblox_log_text(*events):
    base = datetime.now(timezone.utc).timestamp() - 60
    out = []
    for offset, text in events:
        t = datetime.fromtimestamp(base + offset, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        out.append(f"{t}Z,1.0,1,6 [FLog::Output] {text}")
    return "\n".join(out) + "\n"


fake_log = Path(tempfile.mkdtemp()) / "0.1_Player_ABC_last.log"
LUA = "roblox.*://navigation/x was already registered by Lua"
fake_log.write_text(roblox_log_text((1, LUA), (5, "! Joining game 'x' place 1"), (9, "leaveUGCGameInternal"), (9.1, "Client:Disconnect")), encoding="utf-8")
st = main.roblox_log_state(fake_log)
check("Roblox log: left the game -> on the home screen and ready", st["ready"] and not st["in_game"], f"{st}")
fake_log.write_text(roblox_log_text((1, LUA), (5, "Client:Disconnect"), (9, "! Joining game 'x' place 1")), encoding="utf-8")
check("Roblox log: joined after the last leave -> in a game", main.roblox_log_state(fake_log)["in_game"])
fake_log.write_text(roblox_log_text((1, "DataModel Loading")), encoding="utf-8")
check("Roblox log: still starting up -> not ready", not main.roblox_log_state(fake_log)["ready"])


class FakeProc:
    def __init__(self, name):
        self.info = {"name": name}



_REAL_THREAD = threading.Thread
def _leave_threads_only(target=None, args=(), **k):
    """Runs the leave (now started alongside the link) for real; the background join check stays off."""
    if getattr(target, "__name__", "") == "_check_fast_join":
        return mock.MagicMock()
    return _REAL_THREAD(target=target, args=args, **k)

_key_link_way = []  # with key_ready: how each link was handed over ("link direct" / "link helper")


def fast(state_text, procs=("RobloxPlayerBeta.exe",), leave_ok=True, disconnect=True, missed_first=False,
         key_ready=False):
    """key_ready: the open Roblox's link key is known (4.19.0), so the link itself can be handed over directly."""
    if not key_ready:
        return _fast(state_text, procs, leave_ok, disconnect, missed_first, key_ready)
    _key_link_way.clear()
    with mock.patch.object(main, "roblox_handoff_ready", return_value=True), \
            mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda exe, uri, direct=True:
                              _key_link_way.append("link direct" if direct else "link helper")):
        return _fast(state_text, procs, leave_ok, disconnect, missed_first, key_ready)


def _fast(state_text, procs, leave_ok, disconnect, missed_first, key_ready):
    fake_log.write_text(roblox_log_text(*state_text), encoding="utf-8")
    calls = types.SimpleNamespace(popen=[], killed=0, keys=0, order=[])
    previous_trace = getattr(window, "_join_trace", None)
    window._join_trace = {}

    def wait(path, needle, since, timeout):
        leave = needle == main.MainWindow.LEAVE_SIGNS
        if leave:  # like the real Roblox: it only leaves after the keys (missed_first: it dropped the first ones)
            if key_ready:  # the link itself waits for this sign: it comes as soon as Roblox can leave
                return time.time() if disconnect else None
            return time.time() if disconnect and calls.keys >= (2 if missed_first else 1) else None
        return time.time()
    with mock.patch.object(main.psutil, "process_iter", return_value=[FakeProc(n) for n in procs]), \
            mock.patch.object(main, "latest_roblox_log", return_value=fake_log), \
            mock.patch.object(window, "find_roblox_executable", return_value=sys.executable), \
            mock.patch.object(main.subprocess, "Popen", side_effect=lambda args, **k: calls.popen.append(args) or calls.order.append("link")), \
            mock.patch.object(window, "kill_roblox_process", side_effect=lambda: setattr(calls, "killed", calls.killed + 1)), \
            mock.patch.object(window, "focus_roblox_window", return_value=leave_ok), \
            mock.patch.object(window, "press_leave_game_keys", side_effect=lambda *a: setattr(calls, "keys", calls.keys + 1) or calls.order.append("keys") or leave_ok), \
            mock.patch.object(main, "wait_for_roblox_log", side_effect=wait), \
            mock.patch.object(window, "restart_and_join", side_effect=lambda e, u: REAL_RESTART_AND_JOIN(window, e, u)), \
            mock.patch.object(main.threading, "Thread", side_effect=_leave_threads_only), mock.patch.object(window, "LEAVE_TRY_SECONDS", 0.4):
        handled = REAL_FAST_JOIN(window, "roblox://x")
    window._join_trace = previous_trace
    return handled, calls


handled, calls = fast([(1, LUA)])
check("Fast Join, home screen: link handed to the open Roblox, nothing closed, no keys",
      handled and calls.popen == [[sys.executable, "roblox://x"]] and not calls.killed and not calls.keys, f"{calls}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")])
check("Fast Join, in a game: leaving and the link's helper run at once (Esc doesn't wait for the link), nothing closed",
      handled and calls.keys == 1 and len(calls.popen) == 1 and not calls.killed and sorted(calls.order) == ["keys", "link"],
      f"{calls}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")], disconnect=False)
check("Fast Join, Roblox did not leave after retries: keep it open and wait for the user to exit",
      handled and calls.keys >= 2 and calls.killed == 0 and len(calls.popen) == 1, f"{calls}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")], missed_first=True)
check("Fast Join, Roblox dropped the first leave keys: pressed again, left, nothing closed",
      handled and calls.keys == 2 and not calls.killed and len(calls.popen) == 1, f"{calls}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")], leave_ok=False)
check("Fast Join, Roblox can't be brought to the front: leave it open and wait for a safe exit",
      handled and calls.keys == 0 and calls.killed == 0 and len(calls.popen) == 1, f"{calls}")
handled, calls = fast([(1, LUA)], procs=())
check("Fast Join, Roblox closed: normal launch", not handled and not calls.popen)
handled, calls = fast([(1, LUA)], procs=("RobloxPlayerBeta.exe", "RobloxPlayerBeta.exe"))
check("Fast Join, multi-instance (2 Robloxes): normal launch", not handled and not calls.popen)
handled, calls = fast([(1, "DataModel Loading")])
check("Fast Join, Roblox still starting: keep it open and wait until it is ready",
      handled and not calls.killed and not calls.popen)

restarted = []
with mock.patch.object(main, "wait_for_roblox_log", return_value=None), \
        mock.patch.object(main, "running_processes", return_value=[("RobloxPlayerBeta.exe", "fake.exe")]), \
        mock.patch.object(window, "restart_and_join", side_effect=lambda e, u: restarted.append(u)):
    window._check_fast_join(fake_log, time.time(), sys.executable, "roblox://x")
check("Fast Join: unconfirmed link handoff leaves the live Roblox open", restarted == [])

_saved_launch_config = {k: main.CONFIG_DATA.get(k) for k in
                        ("override_protocol_enabled", "override_protocol_path", "override_protocol_type")}
main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=r"C:\Froststrap\Froststrap.exe",
                        override_protocol_type="bootstrapper")
_froststrap_args = main.roblox_uri_command(r"C:\Froststrap\Froststrap.exe", "roblox://join")
main.CONFIG_DATA.update(_saved_launch_config)
check("selected Froststrap receives the link through its player argument",
      _froststrap_args == [r"C:\Froststrap\Froststrap.exe", "-player", "roblox://join"])

_pending_log_states = iter([
    {"ready": True, "in_game": True, "left_at": None},
    {"ready": True, "in_game": False, "left_at": time.time()},
])
_pending_handoffs = []
_pending_info = {}
_pending_trace = {"pending_until_exit": True, "pending_wait_for_exit": True}
_pending = {"uri": "roblox://pending", "key": "pending", "biome": "Glitched", "info": _pending_info,
            "trace": _pending_trace, "detected": time.time(), "executable": sys.executable,
            "log": str(fake_log), "wait_for_exit": True}
_pending_old = getattr(window, "_pending_join", None)
_pending_old_quit = getattr(window, "_really_quit", False)
_pending_old_last = getattr(window, "_last_join", None)
window._pending_join, window._really_quit = _pending, False
_pending_was_active, main.sniper_active = main.sniper_active, True  # a waiting join only runs while sniping
_pending_pause = main.CONFIG_DATA.get("auto_pause_sniper")
main.CONFIG_DATA["auto_pause_sniper"] = False
class _NoThread:
    def __init__(self, *args, **kwargs): pass
    def start(self): pass
with mock.patch.object(main, "open_roblox_players", return_value=[FakeProc("RobloxPlayerBeta.exe")]), \
        mock.patch.object(main, "roblox_log_of", return_value=fake_log), \
        mock.patch.object(main, "roblox_log_state", side_effect=lambda path: next(_pending_log_states)), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda exe, uri: _pending_handoffs.append((exe, uri))), \
        mock.patch.object(main.threading, "Thread", _NoThread), \
        mock.patch.object(window, "_watch_join", return_value=True), \
        mock.patch.object(window.notifier, "notify"):
    window._wait_for_pending_join(_pending)
main.CONFIG_DATA["auto_pause_sniper"] = _pending_pause
window._pending_join = _pending_old
window._really_quit = _pending_old_quit
window._last_join = _pending_old_last
check("pending Fast Join waits for the current game to end, then hands off without closing Roblox",
      _pending_handoffs == [(sys.executable, "roblox://pending")] and window._pending_join is _pending_old)

_missing_launcher_pending = dict(_pending, executable=None, log=str(fake_log), wait_for_exit=False)
_missing_handoffs, _missing_errors = [], []
with mock.patch.object(main, "open_roblox_players", return_value=[FakeProc("RobloxPlayerBeta.exe")]), \
        mock.patch.object(main, "roblox_log_of", return_value=fake_log), \
        mock.patch.object(main, "roblox_log_state", return_value={"ready": True, "in_game": False, "left_at": None}), \
        mock.patch.object(window, "roblox_executable_for_client", return_value=None), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda exe, uri: _missing_handoffs.append((exe, uri))), \
        mock.patch.object(window.notifier, "finish", side_effect=lambda *args: _missing_errors.append(args)), \
        mock.patch.object(window, "_watch_join", return_value=True):
    window._pending_join = _missing_launcher_pending
    window._really_quit = False
    window._wait_for_pending_join(_missing_launcher_pending)
check("pending Fast Join reports a missing launcher instead of handing off an invalid path",
      not _missing_handoffs and bool(_missing_errors) and window._pending_join is None)
window._pending_join = _pending_old
window._really_quit = _pending_old_quit
for _why, _over in (("expired", dict(detected=time.time() - window.SAME_SERVER_SECONDS - 1)), ("stopped", {}),
                     ("paused", {})):  # paused: it used to join whenever you left your game, pause or not
    _ended, _sent = [], []
    main.sniper_active = _why != "stopped"
    main.sniper_paused = _why == "paused"
    _p = dict(_pending, **_over)
    window._pending_join = _p
    with mock.patch.object(main, "open_roblox_players", return_value=[FakeProc("RobloxPlayerBeta.exe")]), \
            mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda exe, uri: _sent.append(uri)), \
            mock.patch.object(window.notifier, "finish", side_effect=lambda *a: _ended.append(a)):
        window._wait_for_pending_join(_p)
    check(f"a waiting snipe ends when {_why} instead of blocking newer snipes",
          not _sent and _ended and _ended[0][1] == "warning" and window._pending_join is None)
main.sniper_active, main.sniper_paused = _pending_was_active, False
window._pending_join = _pending_old

def check_run(events, left=None):
    """Run the safety net against a fake log timeline: {needle: [times relative to now]}."""
    sent, restarted, now = [], [], time.time()
    clock = [now]  # fake "current time": moves forward as the code waits, like the real log

    def wait(path, needle, since, timeout):
        deadline = max(clock[0], since) + timeout
        times = [now + t for t in events.get(needle, []) if since <= now + t <= deadline]
        clock[0] = max(clock[0], min(times) if times else deadline)
        return min(times) if times else None
    with mock.patch.object(main, "wait_for_roblox_log", side_effect=wait),             mock.patch.object(main, "running_processes", return_value=[("RobloxPlayerBeta.exe", "fake.exe")]),             mock.patch.object(main.subprocess, "Popen", side_effect=lambda args, **k: sent.append(args)),             mock.patch.object(window, "restart_and_join", side_effect=lambda e, u: restarted.append(u)):
        REAL_CHECK_FAST_JOIN(window, fake_log, now, sys.executable, "roblox://x", None if left is None else now + left)
    return sent, restarted


sent, restarted = check_run({"receiving deeplink": [2], "launchUGCGame": [2.3], "! Joining game": [3]})
check("Fast Join check: link taken and joined -> nothing re-sent, no restart", not sent and not restarted)
sent, restarted = check_run({"receiving deeplink": [0.1, 2.5], "launchUGCGame": [2.8], "! Joining game": [3.5]})
check("Fast Join check: link dropped while leaving -> sent again at once, then joined, no restart",
      len(sent) == 1 and not restarted, f"{sent} {restarted}")
sent, restarted = check_run({"receiving deeplink": [0.1, 0.2, 0.3]})
check("Fast Join check: dropped every time -> 2 resends, live Roblox remains open", len(sent) == 2 and not restarted)
sent, restarted = check_run({"receiving deeplink": [2.0], "NetworkClient:Remove": [1.2], "launchUGCGame": [2.3],
                             "! Joining game": [3.0]}, left=0.0)
check("Fast Join check, after leaving: old server already removed when the link arrives -> taken, no resend",
      not sent and not restarted, f"{sent} {restarted}")
sent, restarted = check_run({"receiving deeplink": [2.0, 5.5], "NetworkClient:Remove": [3.5], "launchUGCGame": [5.8],
                             "! Joining game": [6.5]}, left=0.0)
check("Fast Join check, after leaving: link arrived before the old server was removed -> resent once, joined",
      len(sent) == 1 and not restarted, f"{sent} {restarted}")
sent, restarted = check_run({"receiving deeplink": [2.0]}, left=0.0)
check("Fast Join check, after leaving: uncertain teardown -> one quick resend, Roblox kept open",
      len(sent) == 1 and not restarted, f"{sent} {restarted}")
# Your real Roblox log, Dec 11 00:44 (Roblox 0.750): link 1.7 s after leaving, old server removed 1.3 s later, its
# join 0.43 s after that. The old check resent at link + 1.2 s and Roblox left that server to join it again (+2.5 s).
sent, restarted = check_run({"receiving deeplink": [1.71], "NetworkClient:Remove": [3.03], "launchUGCGame": [3.46],
                             "! Joining game": [4.26]}, left=0.0)
check("Fast Join check, after leaving: a link that came before the old server was removed is kept -> no resend",
      not sent and not restarted, f"{sent} {restarted}")
sent, restarted = check_run({"receiving deeplink": [2.0], "launchUGCGame": [2.3], "NetworkClient:Remove": [2.5],
                             "! Joining game": [3.0]}, left=0.0)
check("Fast Join check, after leaving: a link Roblox took is never sent twice (a second link restarts the join)",
      not sent and not restarted, f"{sent} {restarted}")

# biome colours you pick on Keywords
_kp = window.keywords_page
window.kw_set_color("Glitched", (10, 20, 30))
check("a picked biome colour is saved and used everywhere the biome's colour shows",
      main.CONFIG_DATA["biome_colors"]["Glitched"] == [10, 20, 30] and main.DS.biome_color("Glitched") == (10, 20, 30))
window.kw_set_color("Glitched", None)
check("Reset puts the biome's own colour back", "Glitched" not in main.CONFIG_DATA["biome_colors"]
      and main.DS.biome_color("Glitched") == main.DS.default_biome_color("Glitched"))
_kp.reload(keep=False)
_row = _kp.list.itemWidget(_kp.list.item(_kp._names.index("Glitched")))
check("each biome row has a coloured dot (Global has none)", _row.dot is not None
      and _kp.list.itemWidget(_kp.list.item(0)).dot is None)
_pop = main.KeywordsPage.__init__.__globals__["ColorPopup"]("Glitched", (200, 50, 50), (64, 214, 196))
_got = []
_pop.finished.connect(_got.append)
_pop._use((64, 214, 196)); _pop.close()
check("the colour picker's preset gives back that colour when it closes", _got and _got[0] == (64, 214, 196), str(_got))
_kp.list.setCurrentRow(_kp._names.index("Glitched"))
check("the biome's colour is only on the left list: the cards on the right stay plain",
      getattr(_kp.kw_card, "tint", None) is None and _row.selected)
_K = main.KeywordsPage.__init__.__globals__
_ok = True
for _c in ((0, 0, 0), (64, 64, 64), (255, 255, 255), (128, 128, 128), (255, 0, 0), (10, 255, 40), (30, 30, 200),
           (64, 48, 16), (250, 250, 120)):
    _pal = _K["biome_palette"](None, _c)
    _img, _flip = _K["nebula"](_pal, 7)
    _ok = _ok and len(_pal) == 5 and all(0 <= v <= 255 for c in _pal for v in c) and not _img.isNull()
check("every colour you can pick (greys, black, white, dark, bright, pure) makes a row nebula", _ok)
_used = [main.DS.biome_color(n) for n in window.BASE_BIOMES]
_new = main.DS.fresh_category_color(_used)
check("a new category gets a bright colour that stands apart from the biomes already in use",
      _new not in _used and max(_new) > 200, str(_new))
window.add_custom_category("Test Cat X")
check("a new category keeps its colour (saved when it's made)",
      main.DS.default_biome_color("Test Cat X") == main.DS.default_biome_color("Test Cat X")
      and "default:Test Cat X" in main.CONFIG_DATA["biome_colors"])
window.remove_custom_category("Test Cat X")
check("deleting a category forgets its colour", "default:Test Cat X" not in main.CONFIG_DATA["biome_colors"])
_kp.reload(keep=False)
_kp.list.setCurrentRow(_kp._names.index("Glitched"))
check("the RegEx section starts hidden behind its eye", _kp.regex_box.isHidden() and not _kp.regex_eye.shown)
check("RegEx off: only the see-through eye is left (no title)", _kp.regex_label.isHidden() and _kp.regex_state.isHidden()
      and not _kp.regex_eye.isHidden() and "transparent" in _kp.regex_eye.styleSheet())
_kp.regex_eye.click()
check("the eye shows the whole RegEx section, title too", not _kp.regex_box.isHidden() and not _kp.regex_label.isHidden())
_kp.regex_eye.click()

from PyQt6.QtWidgets import QAbstractItemView as _QAIV
check("Logs glide by pixels, slower than pages (they jumped 3 rows a notch)",
      window.logs_table.verticalScrollMode() == _QAIV.ScrollMode.ScrollPerPixel
      and window.logs_table.property("smooth_step") < main._components.SmoothScroll.STEP
      and window.logs_table.property("smooth_ms") > main._components.SmoothScroll.MS)
check("History scrolls the same way as Logs",
      window.history_page.table.verticalScrollMode() == _QAIV.ScrollMode.ScrollPerPixel
      and window.history_page.table.property("smooth_step") == window.logs_table.property("smooth_step"))

from types import SimpleNamespace as _NS
from ui.pages import keywords as _kw
def _mkrow():
    return _NS(selected=False, hovered=False, speed=0.0, ramp=None, clock=0.0, settle=None, dot=_NS(spin=0.0))
for _hold in (0.3, 2.5, 7.0):  # brief hover, a few seconds, long
    _row = _mkrow(); _row.hovered = True
    _t, _speeds = 0.0, []
    while _t < _hold:
        _t += 0.05; _kw.advance_row(_row, 0.05, _t); _speeds.append(_row.speed)
    _row.hovered = False
    _from, _prev, _back, _flow = _row.dot.spin, _row.dot.spin, False, []
    for _ in range(200):
        _t += 0.05; _c = _row.clock; _kw.advance_row(_row, 0.05, _t); _flow.append(_row.clock - _c)
        _back |= _row.dot.spin < _prev - 1e-6 and _row.settle is not None
        _prev = _row.dot.spin if _row.settle is not None else _prev
    _turned = _prev - _from
    check(f"keywords star: full speed on hover, then brakes over about half a turn and rests upright ({_hold} s hover)",
          len(set(_speeds)) == 1 and _row.settle is None and abs(_row.dot.spin % 90) < 1e-6
          and 135 <= _turned <= 225 and not _back and _flow[-1] < _flow[0] + 1e-9,
          f"turned {_turned:.0f}, rest {_row.dot.spin}")
_row = _mkrow(); _row.selected = _row.hovered = True
for _i in range(60):
    _kw.advance_row(_row, 0.05, _i * 0.05)
check("hovered: the star spins a bit faster than a chosen one", abs(_row.speed - _kw.HOVER_SPIN) < 1e-6
      and 0.75 * _kw.HOVER_SPIN <= _kw.CHOSEN_SPIN < _kw.HOVER_SPIN)
_row.hovered = False
for _i in range(60, 120):
    _kw.advance_row(_row, 0.05, _i * 0.05)
check("chosen, hover ends: back to the chosen speed (no stop)", abs(_row.speed - _kw.CHOSEN_SPIN) < 1e-6 and _row.settle is None)

# input shield rules (the real hooks are never installed by tests)
check("Input shield blocks your key presses and mouse clicks",
      all(main.shield_blocks("key", m, 0) for m in (0x100, 0x104))
      and all(main.shield_blocks("mouse", m, 0) for m in (0x201, 0x204, 0x207, 0x20B)))
check("Input shield never locks the mouse: moving and scrolling still work",
      not any(main.shield_blocks("mouse", m, 0) for m in (0x200, 0x20A, 0x20E)))
check("Input shield lets the app's own keys and clicks through",
      not main.shield_blocks("key", 0x100, 0x10) and not main.shield_blocks("mouse", 0x201, 0x01))
check("Input shield never blocks key-ups or button-ups (no stuck keys)",
      not any(main.shield_blocks("key", m, 0) for m in (0x101, 0x105))
      and not any(main.shield_blocks("mouse", m, 0) for m in (0x202, 0x205, 0x208, 0x20C)))
released = []
with mock.patch.object(main, "INPUT_SHIELD", types.SimpleNamespace(hold=lambda s: None, release=lambda: released.append(1))),         mock.patch.object(main.psutil, "process_iter", return_value=[FakeProc("RobloxPlayerBeta.exe")]),         mock.patch.object(main, "latest_roblox_log", return_value=fake_log),         mock.patch.object(window, "find_roblox_executable", return_value=sys.executable),         mock.patch.object(main.subprocess, "Popen", side_effect=OSError("boom")):
    fake_log.write_text(roblox_log_text((1, LUA)), encoding="utf-8")
    try:
        REAL_FAST_JOIN(window, "roblox://x")
    except OSError:
        pass
check("Input shield is switched off if Fast Join hits an error", released == [1])
shield = main.InputShield()
with mock.patch.object(main.threading, "Thread"):
    shield.hold(60)
check("Input shield switches itself off after 8 s at most", shield._until - time.time() <= main.InputShield.MAX_SECONDS + 0.1)
shield.release()
check("Input shield release switches it off at once", not shield.active)
common = lambda: (mock.patch.object(main.psutil, "process_iter", return_value=[FakeProc("RobloxPlayerBeta.exe")]),
                  mock.patch.object(main, "running_processes", return_value=[("RobloxPlayerBeta.exe", PLAYER)]),
                  mock.patch.object(window, "find_roblox_executable", return_value=PLAYER),
                  mock.patch.object(main.os.path, "exists", return_value=True))
with common()[0], common()[1], common()[2], common()[3], \
        mock.patch.object(window, "fast_join", return_value=True) as fj, \
        mock.patch.object(window, "kill_roblox_process") as kill, mock.patch.object(main.subprocess, "Popen") as po:
    window.launch_game("roblox://x")
check("launch_game: Roblox open -> joins with it (nothing closed, nothing started)", fj.called and not kill.called and not po.called)
with common()[0], common()[2], common()[3], mock.patch.object(main, "running_processes") as _scan, \
        mock.patch.object(window, "fast_join", return_value=True) as fj, \
        mock.patch.object(window, "kill_roblox_process"), mock.patch.object(main.subprocess, "Popen"):
    window.launch_game("roblox://x")
check("launch_game: a Roblox Player open -> one process scan before the leave (no Store scan, fast_join gets the list)",
      not _scan.called and fj.call_args is not None and len(fj.call_args.args[1]) == 1, f"{fj.call_args}")
main.restart_roblox_on_next_snipe = True
with common()[0], common()[1], common()[2], common()[3], \
        mock.patch.object(window, "fast_join", return_value=True) as fj, \
        mock.patch.object(window, "kill_roblox_process") as kill, mock.patch.object(main.subprocess, "Popen") as po:
    window.launch_game("roblox://x")
check("launch_game: account switched -> Roblox restarted so the new account is used",
      not fj.called and kill.called and po.called and not main.restart_roblox_on_next_snipe)

# ---------- Sol's loading screen and live log reading ----------
handled, calls = fast([(1, LUA), (5, "! Joining game 'x' place 15532962292 at 1.2.3.4")])
check("Sol's never said it loaded (joined 55 s ago): leaves anyway, never waits for the user",
      handled and calls.keys == 1 and calls.killed == 0, f"{calls}")
with mock.patch.object(main.MainWindow, "FAST_JOIN_LOADING_SECONDS", 55.6), \
        mock.patch.object(main.MainWindow, "WAIT_FOR_SOLS_LOADING", True):  # joined 55 s ago: 0.6 s of load left
    t0 = time.time()
    handled, calls = fast([(1, LUA), (5, "! Joining game 'x' place 15532962292 at 1.2.3.4")])
    waited = time.time() - t0
check("Sol's still loading right after joining: waits for the load (capped), then leaves",
      handled and calls.keys == 1 and calls.killed == 0 and 0.3 < waited < 3, f"{calls} waited={waited:.2f}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x' place 15532962292 at 1.2.3.4"), (9, "[BloxstrapRPC] In Main Menu")])
check("Sol's loaded: leaves the game and hands the link over (no restart)",
      handled and calls.keys == 1 and not calls.killed, f"{calls}")

live = Path(tempfile.mkdtemp()) / "live_Player_X_last.log"
live.write_text(roblox_log_text((1, "old line")), encoding="utf-8")


def roblox_writes_later():
    time.sleep(0.3)
    with open(live, "a", encoding="utf-8") as f:
        f.write(roblox_log_text((61, "half ")).rstrip("\n"))  # Roblox writes a line in two parts
        f.flush()
        time.sleep(0.1)
        f.write("receiving deeplink\n")
threading.Thread(target=roblox_writes_later, daemon=True).start()
t_start = time.time()
seen_at = main.wait_for_roblox_log(live, "receiving deeplink", t_start - 5, 3)
check("log watcher sees a line Roblox adds later, even one written in two parts", seen_at is not None, f"{seen_at}")
check("log watcher gives up after its time limit", main.wait_for_roblox_log(live, "never written", 0, 0.2) is None)

# ---------- link helpers and post speed ----------
procs = [types.SimpleNamespace(pid=11, info={"name": "RobloxPlayerBeta.exe"}),
         types.SimpleNamespace(pid=22, info={"name": "RobloxPlayerBeta.exe"})]
main.ROBLOX_LINK_HELPERS.clear(); main.ROBLOX_LINK_HELPERS.add(22)
with mock.patch.object(main.psutil, "process_iter", return_value=procs):
    real = main.open_roblox_players()
check("the helper that carries a link isn't counted as a second Roblox (no false multi-instance)",
      [p.pid for p in real] == [11])
with mock.patch.object(main.psutil, "process_iter", return_value=procs), \
     mock.patch.object(main, "handoff_windows", lambda: types.SimpleNamespace(main_window=lambda pid: 1 if pid == 22 else None)):
    real = main.open_roblox_players()
check("a helper whose link missed has Roblox's own window: it counts as a second Roblox", [p.pid for p in real] == [11, 22])
main.ROBLOX_LINK_HELPERS.add(22)
with mock.patch.object(main.psutil, "process_iter", return_value=procs[:1]):
    main.open_roblox_players()
check("helpers that have quit are forgotten", not main.ROBLOX_LINK_HELPERS)
# ---------- 4.19.0: the link handed to the open Roblox directly ----------
class _FakeHandoff:
    """The Windows calls the hand-off makes, on a fake record, window and helper: nothing real is touched."""
    class COPYDATA(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_ssize_t), ("cbData", ctypes.c_uint32), ("lpData", ctypes.c_void_p)]

    def __init__(self):
        self.stored, self.answer, self.window = bytearray(32), True, 0x4062C
        self.sends, self.procedure, self.on_pump, self.boxes, self.seen = [], None, None, [], []

    def main_window(self, pid=None):
        return self.window

    def record(self, exe):
        return ("handle", self)

    def read(self, rec, offset, size):
        return bytes(self.stored[offset:offset + size])

    def write(self, rec, offset, data):
        self.stored[offset:offset + len(data)] = data

    def close(self, rec):
        pass

    def sink(self, procedure):
        self.procedure = procedure
        return 0xABC

    def pump(self):
        if self.on_pump:
            self.on_pump()

    def dismiss(self, window):
        self.dismissed = getattr(self, "dismissed", []) + [window]

    def send(self, window, pid, message_id, message, milliseconds):
        self.sends.append((window, pid, message_id, message))
        return self.answer

    def forward(self, window, pid, address, milliseconds):
        struct = self.COPYDATA.from_address(address)
        self.sends.append((window, pid, "passed on", ctypes.string_at(struct.lpData, struct.cbData)))
        return True

    def DefWindowProcW(self, *a):
        return 0

    def hand_over(self, data, then=None):
        """The fake helper hands `data` to the app's window on the next pump, remembering what the record held then."""
        def once():
            self.on_pump = None
            self.seen.append(self.read(None, 0, 12))
            buf = ctypes.create_string_buffer(data)
            cds = self.COPYDATA(49361, len(data), ctypes.cast(buf, ctypes.c_void_p).value)
            self.boxes += [buf, cds]
            self.procedure(0xABC, 0x4A, 0, ctypes.addressof(cds))
            if then:
                then()
        self.on_pump = once


CLIENT = types.SimpleNamespace(pid=13164, info={"name": "RobloxPlayerBeta.exe"}, create_time=lambda: time.time() - 99)
OTHER = types.SimpleNamespace(pid=13165, info={"name": "RobloxPlayerBeta.exe"}, create_time=lambda: time.time() - 99)
NEWBORN = types.SimpleNamespace(pid=13164, info={"name": "RobloxPlayerBeta.exe"}, create_time=lambda: time.time())
_fake_exe = Path(tempfile.mkdtemp()) / "RobloxPlayerBeta.exe"  # an empty stand-in: the watch needs a program to start
_fake_exe.write_bytes(b"")
CLIENT.exe = lambda: str(_fake_exe)
EXE = r"C:\Roblox\RobloxPlayerBeta.exe"
DLINK = "roblox://navigation/share_links?code=0123456789abcdef0123456789abcdef&type=Server"
KEY = bytes((i * 37 + 11) & 255 for i in range(len(main.HANDOFF_PROBE)))
PROBE_MESSAGE = bytes([0x73]) + bytes(c ^ k for c, k in zip(main.HANDOFF_PROBE.encode(), KEY)) + b"\0"
LINK_MESSAGE = bytes([0x73]) + bytes(c ^ k for c, k in zip(DLINK.encode(), KEY)) + b"\0"
_fake = _FakeHandoff()
_real_windows, _real_helpers = main._handoff_windows, set(main.ROBLOX_LINK_HELPERS)
main._handoff_windows, main.ROBLOX_LINK_HELPERS = _fake, set()


def _fresh():
    main.HANDOFF_KEYS.clear()
    main.HANDOFF_STATE.update(learning=None, refused=set(), failures={}, last_way=None, last_pid=None, watch=False)
    _fake.stored[:] = bytearray(32)
    _fake.stored[0:12] = _fake.window.to_bytes(8, "little") + CLIENT.pid.to_bytes(4, "little")
    _fake.sends.clear(); _fake.on_pump = None; _fake.answer = True; _fake.seen.clear()


class _AtOnce:
    """A thread that runs at once where it's started, then ends the watch (as Stop sniping does)."""
    names = []

    def __init__(self, target, args=(), daemon=False, name=None):
        _AtOnce.names.append(name)
        target(*args)
        main.HANDOFF_STATE["watch"] = False

    def start(self):
        pass


def _stop_while_it_waits(seconds):
    """Stop sniping while the watch waits: it must end at once (it checks every 50 ms)."""
    main.HANDOFF_STATE["watch"] = False


try:
    _started = []

    def _no_launch(args, **kwargs):  # nothing may start in this block: the helper is only written down
        _started.append(list(args))
        return 9000 + len(_started)
    with mock.patch.object(main.psutil, "process_iter", return_value=[CLIENT]), \
            mock.patch.object(main.psutil, "pid_exists", return_value=False), \
            mock.patch.object(main, "start_as_user", side_effect=_no_launch):
        _fresh()
        main.send_link_to_open_roblox(EXE, DLINK)
        check("no key for the open Roblox yet: the link goes by Roblox's helper, as before",
              len(_started) == 1 and _started[0][-1] == DLINK and main.HANDOFF_STATE["last_way"] == "helper"
              and not _fake.sends, f"{_started}")

        # ---- learning the key ----
        _started.clear()
        _fake.stored[0:8] = (0x1234).to_bytes(8, "little"); _fake.stored[16:20] = (7).to_bytes(4, "little")
        _fake.hand_over(PROBE_MESSAGE)
        with mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _started.append(list(a)) or 4321):
            learned = main.roblox_handoff_learn(EXE, CLIENT.pid)
        check("the key run: one helper with a well-formed long link, caught by the app (the record's window was the "
              "app's meanwhile, its pid still the open Roblox's)",
              bool(learned) and len(_started) == 1 and _started[0][-1] == main.HANDOFF_PROBE and len(_fake.seen) == 1
              and int.from_bytes(_fake.seen[0][:8], "little") == 0xABC
              and int.from_bytes(_fake.seen[0][8:12], "little") == CLIENT.pid, f"{_started} {_fake.seen}")
        check("the key is learned; the record is put back (window, pid) and its number cleared; the run is over",
              learned["key"] == KEY and learned["header"] == 0x73 and learned["id"] == 49361
              and int.from_bytes(_fake.read(None, 0, 8), "little") == 0x1234
              and _fake.read(None, 8, 4) == CLIENT.pid.to_bytes(4, "little")
              and _fake.read(None, 16, 4) == b"\0\0\0\0" and main.HANDOFF_STATE["learning"] is None
              and not main.HANDOFF_STATE["failures"] and 4321 in main.ROBLOX_LINK_HELPERS, f"{_fake.stored[:20].hex(' ')}")
        check("the direct way is ready for this Roblox only", main.roblox_handoff_ready(CLIENT.pid)
              and not main.roblox_handoff_ready(999) and not main.roblox_handoff_ready(None))

        # ---- sending with the key ----
        _started.clear()
        with mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _started.append(list(a)) or 4322):
            main.send_link_to_open_roblox(EXE, DLINK)
        check("key known: the app's own link message goes straight to the open Roblox, no helper started",
              _fake.sends == [(_fake.window, CLIENT.pid, 49361, LINK_MESSAGE)] and not _started
              and main.HANDOFF_STATE["last_way"] == "direct" and main.HANDOFF_STATE["last_pid"] == CLIENT.pid,
              f"{_fake.sends} {_started}")
        check("the message is built like the helper's (header, link XORed with the key, zero) and the record's number "
              "is written; Roblox's own mutex for the record is never taken (held during a send, it made Roblox crash)",
              _fake.sends[0][3] == LINK_MESSAGE and _fake.read(None, 16, 4) == (1).to_bytes(4, "little")
              and not hasattr(_fake, "hold") and not hasattr(main._HandoffWindows, "hold")
              and not hasattr(main._HandoffWindows, "OpenMutexW"))

        _fake.sends.clear(); _started.clear()
        main.send_link_to_open_roblox(EXE, "roblox://" + "x" * (len(KEY) + 1))
        check("a link longer than the key learned goes by the helper", len(_started) == 1 and not _fake.sends)
        _started.clear()
        main.send_link_to_open_roblox(EXE, DLINK, direct=False)
        check("a link that must not reach Roblox yet goes by the helper, key or not", len(_started) == 1)
        _fake.answer, _fake.sends, _started = False, [], []
        with mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _started.append(list(a)) or 4323):
            main.send_link_to_open_roblox(EXE, DLINK)
        check("Roblox didn't answer the app's message: the helper is started at once",
              len(_fake.sends) == 1 and len(_started) == 1 and main.HANDOFF_STATE["last_way"] == "helper")
        _fake.answer = True

        _fake.stored[0:12] = (0xBEEF).to_bytes(8, "little") + (777).to_bytes(4, "little")
        check("the record names a Roblox that has closed: pointed at the open one",
              main.roblox_handoff_repair(EXE, CLIENT.pid) == _fake.window
              and _fake.read(None, 0, 12) == _fake.window.to_bytes(8, "little") + CLIENT.pid.to_bytes(4, "little"))
        _fake.window, _before = None, bytes(_fake.stored[:16])
        check("the Roblox window isn't up yet: nothing is changed",
              main.roblox_handoff_repair(EXE, CLIENT.pid) is None and bytes(_fake.stored[:16]) == _before)
        _fake.window = 0x4062C

        # ---- when Roblox refuses the app's message ----
        main.roblox_handoff_failed(CLIENT.pid)
        check("Roblox didn't take the link directly: its key is forgotten (the helper is used until it's learned again)",
              not main.HANDOFF_KEYS and CLIENT.pid in main.HANDOFF_STATE["refused"]
              and main.HANDOFF_STATE["failures"] == {CLIENT.pid: 1}
              and not main.roblox_handoff_ready(CLIENT.pid) and not main.roblox_handoff_deliver(EXE, DLINK))
        _fake.hand_over(PROBE_MESSAGE)
        with mock.patch.object(main, "start_as_user", return_value=4326):
            main.roblox_handoff_learn(EXE, CLIENT.pid)
        check("learned again after one refusal: the direct way is back",
              main.roblox_handoff_ready(CLIENT.pid) and main.roblox_handoff_deliver(EXE, DLINK)
              and main.HANDOFF_STATE["failures"] == {CLIENT.pid: 1})
        main.roblox_handoff_failed(CLIENT.pid)
        check("refused twice: the direct way is given up for this Roblox",
              CLIENT.pid in main.HANDOFF_STATE["refused"] and main.HANDOFF_STATE["failures"] == {CLIENT.pid: 2})
        _fake.hand_over(PROBE_MESSAGE)
        check("given up: no more key runs for it", main.roblox_handoff_learn(EXE, CLIENT.pid) is None
              and not main.HANDOFF_KEYS and _fake.on_pump is not None)
        _fake.on_pump = None

        _fresh()
        _fake.stored[8:12] = (777).to_bytes(4, "little")
        _fake.hand_over(PROBE_MESSAGE)
        check("the record names another Roblox: no key run (it would learn the wrong key), nothing changed",
              main.roblox_handoff_learn(EXE, CLIENT.pid) is None and not main.HANDOFF_KEYS
              and _fake.read(None, 8, 4) == (777).to_bytes(4, "little") and _fake.on_pump is not None)
        _fake.on_pump = None

        _fresh()
        _fake.stored[0:8] = (0x1234).to_bytes(8, "little")
        with mock.patch.object(main, "start_as_user", return_value=4325):
            check("the key run's helper hands nothing over: no key, counted once, the record put back",
                  main.roblox_handoff_learn(EXE, CLIENT.pid) is None and not main.HANDOFF_KEYS
                  and main.HANDOFF_STATE["failures"] == {CLIENT.pid: 1}
                  and int.from_bytes(_fake.read(None, 0, 8), "little") == 0x1234
                  and main.HANDOFF_STATE["learning"] is None)
        main.roblox_handoff_learn(EXE, CLIENT.pid)
        check("two key runs without a hand-over: the direct way is given up for this Roblox",
              main.HANDOFF_STATE["failures"] == {CLIENT.pid: 2})

        _fresh()
        _fake.stored[0:8] = (0x1234).to_bytes(8, "little")
        _fake.hand_over(PROBE_MESSAGE, then=lambda: _fake.hand_over(b"\x11a link that came meanwhile\x00"))
        with mock.patch.object(main, "start_as_user", return_value=4324):
            main.roblox_handoff_learn(EXE, CLIENT.pid)
        check("a snipe during the key run: the helper's link is passed on to the open Roblox unchanged, the key is "
              "still learned", _fake.sends == [(_fake.window, CLIENT.pid, "passed on", b"\x11a link that came meanwhile\0")]
              and main.HANDOFF_KEYS[CLIENT.pid]["key"] == KEY, f"{_fake.sends}")

        _fresh()
        with mock.patch.object(main.psutil, "process_iter", return_value=[CLIENT, OTHER]):
            _fake.sends.clear()
            check("two Roblox open: the direct way steps aside", not main.roblox_handoff_deliver(EXE, DLINK)
                  and not _fake.sends)
        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            check("no Roblox open: no direct message", not main.roblox_handoff_deliver(EXE, DLINK))

        # ---- the watch while sniping ----
        _fresh()
        _fake.hand_over(PROBE_MESSAGE)
        _AtOnce.names = []
        with mock.patch.object(main.threading, "Thread", _AtOnce):
            main.HANDOFF_STATE["watch"] = True
            _t0 = time.time()
            main.roblox_handoff_watch()
        check("the watch learns the open Roblox's key, once, and ends when sniping stops",
              _AtOnce.names == ["HandoffKey"] and main.HANDOFF_KEYS[CLIENT.pid]["key"] == KEY
              and time.time() - _t0 < 2, f"{_AtOnce.names}")
        _fresh()
        with mock.patch.object(main.threading, "Thread", _AtOnce), \
                mock.patch.object(main.psutil, "process_iter", return_value=[]), \
                mock.patch.object(main.time, "sleep", _stop_while_it_waits):
            main.HANDOFF_STATE["watch"] = True
            main.roblox_handoff_watch()
        check("no Roblox open: the watch has nothing to learn", _AtOnce.names == ["HandoffKey"] and not main.HANDOFF_KEYS)
        _fresh()
        with mock.patch.object(main.threading, "Thread", _AtOnce), \
                mock.patch.object(main.psutil, "process_iter", return_value=[NEWBORN]), \
                mock.patch.object(main.time, "sleep", _stop_while_it_waits):
            main.HANDOFF_STATE["watch"] = True
            main.roblox_handoff_watch()
        check("a Roblox that just started isn't learned yet (it takes links only ~10 s after it starts)",
              _AtOnce.names == ["HandoffKey"] and not main.HANDOFF_KEYS)
        _fresh(); main.HANDOFF_STATE["refused"].add(CLIENT.pid); main.HANDOFF_STATE["failures"][CLIENT.pid] = 2
        with mock.patch.object(main.threading, "Thread", _AtOnce), \
                mock.patch.object(main.time, "sleep", _stop_while_it_waits):
            main.HANDOFF_STATE["watch"] = True
            main.roblox_handoff_watch()
        check("a Roblox that gave up the direct way isn't learned again", _AtOnce.names == ["HandoffKey"])
        main.HANDOFF_STATE["watch"] = False

        # ---- the join: Roblox doesn't confirm the app's own message ----
        _fresh()
        main.HANDOFF_KEYS[CLIENT.pid] = dict(learned)
        main.HANDOFF_STATE.update(last_way="direct", last_pid=CLIENT.pid)
        _ways = []
        with mock.patch.object(main, "send_link_to_open_roblox",
                               side_effect=lambda exe, uri, direct=True: _ways.append(direct)), \
                mock.patch.object(window, "FAST_JOIN_DELIVER_TIMEOUT", 0.2), \
                mock.patch.object(window, "FAST_JOIN_ACCEPT_TIMEOUT", 0.1),                 mock.patch.object(main, "running_processes",  # no look at real programs: your Roblox isn't "new"
                                  return_value=[("RobloxPlayerBeta.exe", "fake.exe")]),                 mock.patch.object(main, "open_roblox_players", return_value=[]):
            with self_logs() as _lines:
                window._check_fast_join(live, time.time() - 1, EXE, "roblox://x")
        check("Roblox didn't take the app's own link message: the same link goes by the helper at once, its key is "
              "forgotten", _ways == [False] and not main.HANDOFF_KEYS and CLIENT.pid in main.HANDOFF_STATE["refused"]
              and any("didn't take the link from the app's own message" in l for l in _lines), f"{_ways}")
        check("the hand-off makes real Windows calls only outside tests",
              main._handoff_windows is _fake and _real_windows is None)
finally:
    main._handoff_windows, main.ROBLOX_LINK_HELPERS = _real_windows, _real_helpers
    window._handoff_missed = False
    main.HANDOFF_KEYS.clear()
    main.HANDOFF_STATE.update(learning=None, refused=set(), failures={}, last_way=None, last_pid=None, watch=False)

with mock.patch.object(main, "roblox_handoff_ready", return_value=False):
    handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")])
    check("in a game without the key: the link doesn't wait for the leave (the helper is slow enough on its own)",
          handled and sorted(calls.order) == ["keys", "link"], f"{calls.order}")
handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")], key_ready=True)
check("in a game with the key: the link waits for Roblox's log to say it's leaving, then is handed over directly",
      handled and _key_link_way == ["link direct"] and calls.order == [],  # the log already said "leaving": no keys needed
      f"{_key_link_way} {calls.order}")
handled, calls = fast([(1, LUA)], key_ready=True)
check("home screen with the key: the link goes at once, directly, no keys",
      handled and _key_link_way == ["link direct"] and not calls.keys and not calls.popen, f"{_key_link_way}")
with mock.patch.object(window, "IN_GAME_LINK_FIRST", True):  # the instant-leave experiment (off by default: slower)
    handled, calls = fast([(1, LUA), (5, "! Joining game 'x'")], key_ready=True, disconnect=False)
check("in a game with the key: no leave keys at all, the link goes at once and Roblox leaves by itself",
      handled and _key_link_way == ["link direct"] and not calls.keys and not calls.popen, f"{_key_link_way} {calls.order}")
handled, calls = fast([(1, LUA)], key_ready=True)  # last: Roblox back at its home screen for the checks below
check("home screen with the key, after a game: the link goes at once, directly",
      handled and _key_link_way == ["link direct"] and not calls.keys, f"{_key_link_way}")

order = []


def slow_launch(uri):
    time.sleep(0.5)
    order.append("joined")


async def running():
    return True, None
main.CONFIG_DATA.update({"glitchsniping": True, "auto_join_roblox": True, "auto_pause_sniper": False})
main.sniper_active, main.sniper_paused = True, False
window.is_processing = False
with mock.patch.object(window, "launch_game", side_effect=slow_launch),         mock.patch.object(window, "is_roblox_running", side_effect=running), mock.patch.object(window, "show_toast"),         mock.patch.object(main, "send_snipe_alert", side_effect=lambda *a, **k: order.append("posted")):
    asyncio.run(window.process_server_link("glitch" + LINK, message=fake_message("glitch" + LINK), discord_message_id=1,
                                           discord_channel_id=CHANNEL, discord_server_id=GUILD))
check("the snipe is posted while Roblox is still joining (the post doesn't wait for Roblox)", order == ["posted", "joined"], f"{order}")
main.CONFIG_DATA["auto_pause_sniper"] = True

# ---------- phase 0 fixes ----------
saved_kw = main.KEYWORDS_FILE.read_text(encoding="utf-8") if main.KEYWORDS_FILE.exists() else None
mine = main.default_keywords_data()
mine["keywords"]["Glitched"].append("myownword")
mine["blacklist"]["Global"].append("myblock")
mine["regex"].pop("Rin", None)  # saved files from before have no Rin pattern
main.KEYWORDS_FILE.write_text(json.dumps(mine), encoding="utf-8")
with mock.patch.object(main.logging, "error") as log_error:
    window.load_keywords_data()
after = json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))
check("keywords load without the 'Rin' error", not any("Rin" in str(c) for c in log_error.call_args_list), f"{log_error.call_args_list}")
check("your own keywords and blacklist survive a restart (were reset to defaults before)",
      "myownword" in after["keywords"]["Glitched"] and "myblock" in after["blacklist"]["Global"])
check("no Rin pattern is invented (detection unchanged)", "Rin" not in after["regex"])
if saved_kw is not None:
    main.KEYWORDS_FILE.write_text(saved_kw, encoding="utf-8")
    window.load_keywords_data()
credit = [l for l in window.findChildren(main.QLabel) if "im gay" in l.text()]
check("Credits quote has both quote marks and no negative margin",
      credit and credit[0].text().startswith("“") and "margin-left: -8px" not in credit[0].styleSheet())

# ---------- phase 1: design system ----------
from ui import theme as DS
from ui import components as UI
for mode in ("Dark", "Ash", "Onyx", "Cozy", "Light"):
    with mock.patch.object(main, "resolved_appearance", return_value=mode):
        c = DS.colors()
    check(f"{mode}: text and secondary text readable on panels (>= 4.5:1)",
          DS.contrast(c["text"], c["layer"]) >= 4.5 and DS.contrast(c["text_secondary"], c["layer"]) >= 4.5,
          f"{DS.contrast(c['text'], c['layer']):.1f} {DS.contrast(c['text_secondary'], c['layer']):.1f}")
    check(f"{mode}: status colours visible on panels (>= 3:1)",
          all(DS.contrast(c[k], c["layer"]) >= 3.0 for k in ("success", "warning", "error", "info")),
          str({k: round(DS.contrast(c[k], c["layer"]), 1) for k in ("success", "warning", "error", "info")}))
primary = UI.Button("Start", "primary")
accent = DS.colors()["accent"]
check("design-system buttons keep their token colours (old recolouring skipped)",
      DS.rgb(accent) in primary.styleSheet() and primary.property("_ds"), primary.styleSheet()[:160])
saved_accent = (main.CONFIG_DATA.get("ui_accent"), main.CONFIG_DATA.get("ui_custom_accent"))
main.CONFIG_DATA.update(ui_accent="Ocean")
main.apply_theme()
check("design-system widgets follow a theme change right away", DS.rgb(DS.colors()["accent"]) in primary.styleSheet()
      and DS.colors()["accent"] != accent)
main.CONFIG_DATA.update(ui_accent=saved_accent[0], ui_custom_accent=saved_accent[1])
main.apply_theme()
check("one primary/secondary/subtle/destructive button family", all(UI.Button("x", k).kind == k for k in UI.Button.KINDS))

saved_cfg = dict(main.CONFIG_DATA)
main.CONFIG_DATA.update(ui_font_family="DM Sans", ui_wallpaper="builtin:Twilight Lake")
main.migrate_design_settings({"ui_font_family": "DM Sans", "ui_wallpaper": "builtin:Twilight Lake"})
check("migration: settings still on the old default move to Inter + Solid",
      main.CONFIG_DATA["ui_font_family"] == "Inter" and main.CONFIG_DATA["ui_wallpaper"] == "solid")
main.CONFIG_DATA.update(ui_font_family="Segoe UI Variable")
main.migrate_design_settings({"ui_font_family": "Segoe UI Variable", "design_version": 2})
check("migration v3: the Segoe UI Variable default moves to Inter", main.CONFIG_DATA["ui_font_family"] == "Inter")
main.CONFIG_DATA.update(ui_font_family="Inter", ui_wallpaper="builtin:Lily Night")
main.migrate_design_settings({"ui_font_family": "Inter", "ui_wallpaper": "builtin:Lily Night"})
check("migration: your own font and wallpaper choices are kept",
      main.CONFIG_DATA["ui_font_family"] == "Inter" and main.CONFIG_DATA["ui_wallpaper"] == "builtin:Lily Night")
main.CONFIG_DATA["ui_font_family"] = "DM Sans"
main.migrate_design_settings({"ui_font_family": "DM Sans", "design_version": 2})
check("migration runs only once", main.CONFIG_DATA["ui_font_family"] == "DM Sans")
check("settings are backed up before migrating", main.SETTINGS_FILE.with_suffix(".json.bak").exists())
main.CONFIG_DATA.clear(); main.CONFIG_DATA.update(saved_cfg)
main.CONFIG_DATA["ui_font_family"] = "Segoe UI Variable"
main.apply_ui_font(app)
check("Segoe UI Variable (its Text size) is the app font", app.font().family() in ("Segoe UI Variable Text", "Segoe UI"),
      app.font().family())

# ---------- phase 2: notification sound ----------
from ui.sound import SoundPlayer, BURST_SECONDS
snd = ROOT / "assets" / "notify.mp3"
head = snd.read_bytes()[:3]
check("the notification sound is the supplied MP3 file itself (not re-encoded)", head == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"), head)
check("no processed copy of the sound is shipped", not (ROOT / "assets" / "notify.wav").exists())
player = SoundPlayer(snd, 60)
check("volume 60 % is the player's volume (the file itself is never rewritten)", player.available and player.volume == 60)
calls = []
with mock.patch.object(SoundPlayer, "_run", lambda self: [calls.append(self._queue.get()) or time.sleep(1.8)]):
    t0 = time.perf_counter(); first = player.play(); took = time.perf_counter() - t0
    second = player.play()
check("play() returns at once while the sound plays on its own thread", first and took < 0.01, f"{took * 1000:.1f} ms")
check("a second sound within the burst window is skipped (one sound per burst)", second is False)
player.set_volume(0)
player._last_play = 0
check("volume 0 plays nothing", player.play() is False)
check("the snipe sound uses the new sound, not Windows' Exclamation", "SystemExclamation" not in Path(main.__file__).read_text(encoding="utf-8"))

# ---------- phase 3: the app's own notifications ----------
import ui.notify as N
base_cfg = {"toast_notifications": True, "snipe_sound": True}
night = time.struct_time((2026, 1, 1, 23, 30, 0, 0, 1, -1))
day = time.struct_time((2026, 1, 1, 14, 0, 0, 0, 1, -1))
check("rules: a snipe shows and sounds", N.alert_policy(base_cfg, "snipe", "Glitched") == (True, True))
check("rules: started/stopped/paused are silent", N.alert_policy(base_cfg, "status") == (True, False))
check("rules: failures and errors sound", N.alert_policy(base_cfg, "error") == (True, True)
      and N.alert_policy(base_cfg, "warning") == (True, True))
check("rules: Do Not Disturb hides and mutes everything", N.alert_policy(dict(base_cfg, dnd=True), "snipe", "Glitched") == (False, False))
quiet = dict(base_cfg, quiet_hours_enabled=True, quiet_start="23:00", quiet_end="08:00")
check("rules: quiet hours (23:00-08:00) mute but still show", N.alert_policy(quiet, "snipe", "Glitched", night) == (True, False))
check("rules: outside quiet hours the sound plays", N.alert_policy(quiet, "snipe", "Glitched", day) == (True, True))
per = dict(base_cfg, biome_alerts={"Jester": {"notify": True, "sound": False}, "Rin": {"notify": False, "sound": False}})
check("rules: per-biome sound off", N.alert_policy(per, "snipe", "Jester") == (True, False))
check("rules: per-biome notification off", N.alert_policy(per, "snipe", "Rin") == (False, False))
check("rules: DND beats per-biome and quiet hours", N.alert_policy(dict(per, dnd=True, **{k: v for k, v in quiet.items() if k.startswith("quiet")}), "snipe", "Glitched", day) == (False, False))
check("rules: Notifications switched off shows nothing", N.alert_policy(dict(base_cfg, toast_notifications=False), "snipe")[0] is False)

sounds = []
cfg = dict(base_cfg, notif_duration=1)
n = N.Notifier(cfg, play_sound=lambda: sounds.append(1), offscreen=True)
with mock.patch.object(N, "windows_locked", return_value=False):
    for i in range(5):
        n.notify("warning", f"Problem {i}", "details")
    pump(0.4)
    for _ in range(20):  # a cold first start can delay the slide-in: wait until all cards are in place (max 2 s)
        before = [c.pos() for c in n.cards]
        pump(0.1)
        settled = before == [c.pos() for c in n.cards] and len({c.pos().y() for c in n.cards}) == len(n.cards)
        if settled:
            break
check("at most 3 notifications on screen; the rest wait", len(n.cards) == 3 and len(n.queue) == 2, f"{len(n.cards)} {len(n.queue)}")
tops = sorted(c.pos().y() for c in n.cards)
check("cards are stacked without overlapping", all(b - a >= n.cards[0].height() for a, b in zip(tops, tops[1:])), str(tops))
area = QApplication.primaryScreen().availableGeometry()
check("cards sit at the top-right of the screen", all(c.pos().x() + c.width() <= area.right() + 1 and c.pos().x() > area.center().x()
                                                      and c.pos().y() < area.top() + 400 for c in n.cards))
f = n.cards[0].windowFlags()
check("cards never take focus, let clicks through, stay on top, no taskbar button",
      all(flag in f for flag in (Qt.WindowType.WindowDoesNotAcceptFocus, Qt.WindowType.WindowTransparentForInput,
                                 Qt.WindowType.WindowStaysOnTopHint, Qt.WindowType.Tool))
      and n.cards[0].testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
check("the on-top hooks are on while cards are visible", bool(n._guard._hooks) or platform.system() != "Windows")
pump(4.5)
check("cards fade away after the duration and queued ones follow", not n.cards and not n.queue)
check("no hooks left when nothing is visible (zero cost at idle)", not n._guard._hooks)
check("one sound per burst request (the player skips repeats)", len(sounds) == 5)  # the player itself de-duplicates

with mock.patch.object(N, "windows_locked", return_value=False):
    n.notify("snipe", "Glitched", "Joining…", key="snipe:1", sticky=True, biome="Glitched")
    pump(1.6)
    sticky_alive = len(n.cards) == 1 and n.cards[0].text.startswith("Joining")
    n.notify("snipe", "Glitched", "Joining…", key="snipe:1", sticky=True, biome="Glitched")
    pump(0.2)
    same_card = len(n.cards) == 1
    n.finish("snipe:1", "success", "Glitched", "Joined in 3.9 s")
    pump(0.3)
    updated = len(n.cards) == 1 and n.cards[0].text == "Joined in 3.9 s" and n.cards[0].kind == "success"
    pump(1.6)
check("a snipe card stays until the join result is known", sticky_alive)
check("the same event again updates the existing card (no duplicate)", same_card)
check("the join result updates the same card in place", updated)
check("after the result the card times out normally", not n.cards)
with mock.patch.object(N, "windows_locked", return_value=True):
    n.notify("error", "x", "y"); pump(0.2)
check("nothing is shown while Windows is locked", not n.cards)
sounds.clear()
with mock.patch.object(N, "windows_locked", return_value=False):
    n.notify("error", "BAIT - the server shows NORMAL", "Roblox shows NORMAL", sound=False, duration=3)  # red bar
    pump(0.3)
    biome_card = n.cards[0] if n.cards else None
    pump(1.5)  # past this notifier's 1 s Show for
    biome_kept = biome_card in n.cards
check("the biome result card plays no sound and stays longer than Show for",
      not sounds and biome_card is not None and biome_card.timer.interval() == 3000 and biome_kept, f"{sounds}")
_scr = N.QGuiApplication.primaryScreen()
_top = _scr.availableGeometry().top()
with mock.patch.object(n, "_roblox_title_bar_bottom", return_value=_top + 31):
    _below = n._slot_pos(0, _scr).y()
with mock.patch.object(n, "_roblox_title_bar_bottom", return_value=_top + 400):  # small Roblox window mid-screen
    _windowed = n._slot_pos(0, _scr).y()
with mock.patch.object(n, "_roblox_title_bar_bottom", return_value=None):
    _plain = n._slot_pos(0, _scr).y()
check("cards sit below a maximized Roblox's title bar (its close button stays clear), else at the screen top",
      _below == _top + 31 + N.MARGIN and _windowed == _plain == _top + N.MARGIN, f"{_below} {_windowed} {_plain}")
with mock.patch.object(N, "windows_locked", return_value=False):
    n.notify("snipe", "Glitched", "Joining…", key="snipe:2", sticky=True, biome="Glitched")
    pump(0.3)
    n.finish("snipe:2", "snipe", "Joining Glitched…", "Still connecting (possibly in a queue)", sticky=True)
    pump(1.5)
    joining_kept = [c.title for c in n.cards if c.key == "snipe:2"] == ["Joining Glitched…"]
    n.dismiss("snipe:2"); pump(0.5)
    n.finish("snipe:2", "status", "Glitched", "Join cancelled"); pump(0.2)
check("a sticky update keeps the joining card up; dismiss removes it and a later update can't bring it back",
      joining_kept and not [c for c in n.cards if c.key == "snipe:2"])
n.clear()

_watch_was_active, main.sniper_active = main.sniper_active, True  # the join watcher only runs while sniping
info = {"message_id": "77"}
finished = []
with mock.patch.object(main, "latest_roblox_log", return_value=Path("x.log")), \
        mock.patch.object(main, "wait_for_roblox_log", return_value=time.time() + 4.2), \
        mock.patch.object(window, "_current_job_id", return_value=None), \
        mock.patch.object(window.notifier, "finish", side_effect=lambda *a: finished.append(a)), \
        mock.patch.object(main, "save_snipe_history"):
    window._watch_join(time.time(), "snipe:77", "Glitched", info)
mine = [f for f in finished if f[0] == "snipe:77"]
check("join watcher: the card shows the time to the join request and History records it",
      mine and mine[0][1] == "success" and mine[0][3].startswith("Join request in 4.")
      and info["joined"] is True and 4.0 <= info["join_seconds"] <= 4.5, f"{mine} {info}")
info = {"message_id": "78"}
finished.clear()
with mock.patch.object(main, "latest_roblox_log", return_value=Path("x.log")), \
        mock.patch.object(main, "wait_for_roblox_log", return_value=None), \
        mock.patch.object(window.notifier, "finish", side_effect=lambda *a: finished.append(a)), \
        mock.patch.object(main, "save_snipe_history"), mock.patch.object(window, "JOIN_WATCH_SECONDS", 0.5):
    window._watch_join(time.time(), "snipe:78", "Glitched", info)
mine = [f for f in finished if f[0] == "snipe:78"]
check("join watcher: no join seen -> the card says so and History marks it failed",
      mine and mine[0][1] == "error" and info["joined"] is False)
info = {"message_id": "79"}
finished.clear()
main.sniper_active = False  # Stop sniping pressed while the card says Joining...
_t0 = time.time()
with mock.patch.object(main, "latest_roblox_log", return_value=Path("x.log")), \
        mock.patch.object(main, "wait_for_roblox_log", return_value=None), \
        mock.patch.object(window.notifier, "finish", side_effect=lambda *a: finished.append(a)), \
        mock.patch.object(main, "save_snipe_history"):
    window._watch_join(time.time(), "snipe:79", "Glitched", info)
mine = [f for f in finished if f[0] == "snipe:79"]
check("Stop sniping ends the Joining card at once (silent 'Join cancelled'), not after 45 s",
      mine and mine[0][1] == "status" and "cancelled" in mine[0][3] and time.time() - _t0 < 2, f"{mine}")
main.sniper_active = _watch_was_active
src_main = Path(main.__file__).read_text(encoding="utf-8")
check("no Windows toasts or tray balloons are left", "win11toast" not in src_main and "showMessage(" not in src_main)

# ---------- phase 4: navigation, Home, Settings, tray, close ----------
check("sidebar: Home, History, Keywords, Servers, Accounts, Settings, About",
      [window.nav_buttons[i].text() for i in range(7)] == list(main.PAGES)
      and [window.tab_widget.tabText(i) for i in range(7)] == list(main.PAGES))
check("Settings sections in the agreed order", list(window.settings_page.sections)[:8] ==
      ["Sniping", "Appearance", "Notifications", "Hotkeys", "Discord", "Miscellaneous", "Logs", "Advanced"])
in_settings = lambda w: window.settings_page.isAncestorOf(w)
check("existing controls moved into Settings (same objects, same wiring)",
      all(in_settings(w) for w in (window.auto_join_roblox_cb, window.stars_cb, window.notify_cb, window.token_input,
                                   window.hk1_cb, window.select_override_btn, window.restore_btn)))
check("no Advanced mode switch: RegEx patterns and a custom Roblox path are always on",
      not hasattr(window, "advanced_mode_cb") and main.CONFIG_DATA.get("advanced_mode") is True)
check("no Save Settings buttons anywhere (settings save by themselves)",
      not [b for b in window.tab_widget.findChildren(main.QPushButton) if b.text() == "Save Settings"])
saved_token = main.CONFIG_DATA.get("token")
main.CONFIG_DATA["token"] = ""
main.sniper_active, main.sniper_paused = False, False
st = window.home_status()
_token_step = next(x for x in window.setup_steps(fresh=True) if x["name"] == "Discord token")
check("Home: stopped, Start button, the setup card's first step asks for the token with a fix button",
      st["state"] == "Stopped" and st["button"] == "Start sniping" and not _token_step["ok"]
      and _token_step["fix_text"] == "Add token" and st["health"]["Discord"][1] == "error")
_token_step["fix"]()
pump(0.2)
check("the step's fix button opens Settings -> Discord", window.tab_widget.currentWidget() is window.settings_page
      and window.settings_page.current() == "Discord")
main.CONFIG_DATA["token"] = saved_token
main.sniper_active, main.sniper_paused = True, True
main.pause_end_time = main.datetime.now() + main.timedelta(seconds=125)
st = window.home_status()
check("Home: paused shows the time left and Resume", st["state"] == "Paused" and st["detail"].startswith("Resumes in 2:0")
      and st["button"] == "Resume")
window._refresh_tray()
paused_icon = window.tray_icon.icon().cacheKey()
check("tray: status line and Resume while paused", window.tray_status.text() == "Paused" and window.tray_toggle.text() == "Resume")
main.sniper_active, main.sniper_paused = False, False
window._refresh_tray()
check("tray icon colour follows the state", window.tray_icon.icon().cacheKey() != paused_icon
      and window.tray_status.text() == "Stopped")
check("tray menu: status, Start/Stop, Do Not Disturb, Open, Quit (no Pause 5 min)",
      [a.text() for a in window.tray_icon.contextMenu().actions() if a.text()] ==
      ["Stopped", "Start sniping", "Do Not Disturb", "Open", "Quit"])
window.set_dnd(True)
check("Do Not Disturb is the same switch on Home, in Settings and in the tray",
      main.CONFIG_DATA["dnd"] and window.dnd_cb.isChecked() and window.tray_dnd.isChecked() and window.home_page.dnd.isChecked())
window.set_dnd(False)
check("Home's Do Not Disturb is the app's switch control", isinstance(window.home_page.dnd, main.SwitchCheckBox))
window.volume_slider.setValue(35)
check("volume slider sets the sound volume and is saved", main.CONFIG_DATA["notif_volume"] == 35 and main.notification_sound().volume == 35)
window.volume_slider.setValue(60)
window.quiet_cb.setChecked(True)
window.quiet_start.setTime(main.QTime(22, 30))
check("quiet hours are saved from Settings", main.CONFIG_DATA["quiet_hours_enabled"] and main.CONFIG_DATA["quiet_start"] == "22:30")
window.quiet_cb.setChecked(False)
before = window.auto_join_roblox_cb.isChecked()
window._autosave_timer.stop()
window.auto_join_roblox_cb.setChecked(not before)
check("autosave still covers controls that moved into Settings", window._autosave_timer.isActive())
window.auto_join_roblox_cb.setChecked(before)

class _Evt:
    def __init__(self): self.ignored = self.accepted = False
    def ignore(self): self.ignored = True
    def accept(self): self.accepted = True
main.CONFIG_DATA["close_behavior"] = ""
with mock.patch.object(window, "_ask_close_behavior", return_value=("tray", False)) as ask, \
        mock.patch.object(window, "minimize_to_tray") as to_tray:
    e = _Evt(); main.MainWindow.closeEvent(window, e)
    e2 = _Evt(); main.MainWindow.closeEvent(window, e2)
check("closing asks every time by default (Ask stays the setting)",
      ask.call_count == 2 and e.ignored and e2.ignored and to_tray.call_count == 2
      and main.CONFIG_DATA["close_behavior"] == "",
      f"asked {ask.call_count} ignored {e.ignored}/{e2.ignored} tray {to_tray.call_count} "
      f"setting {main.CONFIG_DATA['close_behavior']!r} quit {getattr(window, '_really_quit', None)} icon {bool(getattr(window, 'tray_icon', None))}")
with mock.patch.object(window, "_ask_close_behavior", return_value=("tray", True)) as ask, \
        mock.patch.object(window, "minimize_to_tray") as to_tray:
    e = _Evt(); main.MainWindow.closeEvent(window, e)
    e2 = _Evt(); main.MainWindow.closeEvent(window, e2)
check("with 'Remember my choice' ticked it stops asking and keeps 'keep sniping in the tray'",
      ask.call_count == 1 and e.ignored and e2.ignored and to_tray.call_count == 2
      and main.CONFIG_DATA["close_behavior"] == "tray" and window.close_behavior_combo.currentIndex() == 1)
main.CONFIG_DATA["close_behavior"] = ""
window.close_behavior_combo.setCurrentIndex(0)

# ---------- phase 5: Keywords page ----------
kp = window.keywords_page
names = [c["name"] for c in window.kw_categories()]
check("Keywords list: Global, the biomes in priority order, then your categories", names[:10] == ["Global"] + [n for n in main.BIOME_ORDER if n in names], f"{names}")
check("Star Fall sits right below Lost Forest", main.in_biome_order(["Jester", "Star Fall", "Rin", "Lost Forest", "Mine"])
      == ["Lost Forest", "Star Fall", "Jester", "Rin", "Mine"])
window.kw_change("Glitched", "keywords", "glitchzz", True)
on_disk = json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))
check("adding a keyword chip saves keywords.json", "glitchzz" in on_disk["keywords"]["Glitched"])
check("...and detection uses it right away", window.keyword_matcher.check_keywords("glitchzz here")[0])
window.kw_change("Glitched", "keywords", "glitchzz", False)
check("removing a chip saves it too", "glitchzz" not in json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["keywords"]["Glitched"])
window.kw_change("Global", "blacklist", "zzblock", True)
check("global blacklist word saved and blocks detection",
      "zzblock" in json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["blacklist"]["Global"]
      and window.keyword_matcher.check_blacklist("glitch zzblock", "Glitched"))
window.kw_change("Global", "blacklist", "zzblock", False)
was = window.glitch_cb.isChecked()
window.kw_set_enabled("Glitched", not was)
check("the biome switch drives the same setting as before", window.glitch_cb.isChecked() == (not was))
window.kw_set_enabled("Glitched", was)
check("Keywords has no pause time any more (a snipe pauses until Resume)", window.keywords_page.pause_row.isHidden()
      if hasattr(window, "keywords_page") else True)
window.kw_set_alert("Jester", "sound", False)
check("per-biome alert saved", main.CONFIG_DATA["biome_alerts"]["Jester"] == {"notify": True, "sound": False})
window.kw_set_alert("Jester", "sound", True)
window.add_custom_category("Test Cat")
kp.reload()
check("custom category appears in the list", "Test Cat" in kp._names)
window.kw_change("Test Cat", "keywords", "zzcat", True)
check("custom category keywords are saved", "zzcat" in json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["keywords"]["Test Cat"])
window.remove_custom_category("Test Cat")
kp.reload()
check("deleting a custom category removes it and its keywords",
      "Test Cat" not in kp._names and "Test Cat" not in json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["keywords"])
window.kw_set_regex("Rin", r"r.?i.?n\b")
check("RegEx pattern saved", json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["regex"].get("Rin", {}).get("pattern") == r"r.?i.?n\b")
window.kw_set_regex("Rin", "")
check("RegEx pattern removal sticks", "Rin" not in json.loads(main.KEYWORDS_FILE.read_text(encoding="utf-8"))["regex"])
sw = window.new_switch()
sw.blockSignals(True); sw.setChecked(True); sw.blockSignals(False)
check("a switch set quietly still shows the right state (knob moved)", sw._pos == 1.0)

# ---------- phase 5: History page ----------
from ui.pages import history as H
now = datetime.now().astimezone()
items = [{"message_id": "a", "detected_at": now, "biome": "Glitched", "keyword": "glitch", "poster": "@max", "joined": True, "join_seconds": 3.9},
         {"message_id": "b", "detected_at": now - main.timedelta(days=2), "biome": "Jester", "keyword": "jest", "poster": "@kol", "joined": False},
         {"message_id": "c", "detected_at": now - main.timedelta(days=9), "biome": "Glitched", "keyword": "gli", "poster": "@zed", "joined": True, "join_seconds": 5.1, "fallback": True}]
ids = lambda rows: [r["message_id"] for r in rows]
check("History search finds keyword or poster", ids(H.filter_items(items, "kol")) == ["b"] and ids(H.filter_items(items, "gli")) == ["a", "c"])
check("History filters: biome, joined/failed, today, last 7 days",
      ids(H.filter_items(items, biome="Jester")) == ["b"] and ids(H.filter_items(items, result="Failed")) == ["b"]
      and ids(H.filter_items(items, period="Today", now=now)) == ["a"] and ids(H.filter_items(items, period="Last 7 days", now=now)) == ["a", "b"])
check("History stats line: total, joined %, average, best, fallback restarts",
      H.stats_line(items) == "3 snipes · 67% joined · average join request 4.5 s · best 3.9 s · 1 fallback restart", H.stats_line(items))
csv_path = Path(tempfile.mkdtemp()) / "h.csv"
main.write_history_csv(csv_path, items[:2])
csv_text = csv_path.read_text(encoding="utf-8-sig").splitlines()
check("CSV export writes a header and one line per snipe", len(csv_text) == 3 and csv_text[0].startswith("time,biome,keyword")
      and ",yes,3.9," in csv_text[1] and ",no,," in csv_text[2], str(csv_text[:3]))
check("History keeps up to 1000 snipes", main.SNIPE_HISTORY_LIMIT == 1000)

main.SNIPE_HISTORY.clear()
with mock.patch.object(main.SNIPE_BOT, "is_ready", return_value=False):
    snap = main.send_snipe_alert("Glitched", "glitch", join_url="https://www.roblox.com/share?code=abc&type=Server",
                                 original_text="glitch", message_id="777", guild_id="1", channel_id="2")
check("each snipe keeps its server link (for Copy link / Rejoin)", snap["join_url"].endswith("type=Server"))
trace = {"detected": 100.0, "left": 100.4, "received": 102.9, "fallback": True}
snap["t_posted"] = 100.2
with mock.patch.object(main, "latest_roblox_log", return_value=Path("x.log")), \
        mock.patch.object(main, "wait_for_roblox_log", return_value=103.9), \
        mock.patch.object(window.notifier, "finish"), mock.patch.object(main.time, "time", return_value=100.5), \
        mock.patch.object(main, "sniper_active", True), mock.patch.object(window, "_current_job_id", return_value=None):
    window._watch_join(100.0, "snipe:777", "Glitched", snap, trace)
check("the join timeline is recorded: posted, left, link received, joined",
      snap["timeline"] == {"posted": 0.2, "left": 0.4, "received": 2.9, "joined": 3.9} and snap["fallback"] is True, f"{snap.get('timeline')}")
check("a Roblox log time stamped before the send shows as 0.00 s, never negative (posted stays signed)",
      main.stage_seconds("received", 99.69, 100.0) == 0.0 and main.stage_seconds("joined", 101.09, 100.0) > 1.08
      and main.stage_seconds("posted", 99.5, 100.0) == -0.5)
window._leave_keys = []
with mock.patch.object(main, "roblox_leave_events", return_value={"leave": 99.5, "link accepted": 99.69, "join": 101.09}), \
        mock.patch.object(main.logging, "info") as _leave_log:
    window._log_leave_timing("x.log", 100.0)
check("Leave timing: the link's own steps never show before the send (the leave keeps its sign)",
      "link accepted +0.00" in str(_leave_log.call_args) and "leave -0.50" in str(_leave_log.call_args),
      f"{_leave_log.call_args}")
check("in a game the link waits for the menu leave by default (link-first measured slower, Dec 12)",
      main.MainWindow.IN_GAME_LINK_FIRST is False)
window._link_first_count = 0
with mock.patch.object(window, "IN_GAME_LINK_FIRST", "ab"), self_logs() as _lf_lines:
    _lf = [window._link_first_this_time() for _ in range(3)]
check("link-first A/B test alternates in-game snipes (link alone, keys, link alone) and logs each one",
      _lf == [True, False, True] and sum("link-first test" in l for l in _lf_lines) == 3, f"{_lf} {_lf_lines}")
_saved_trace, _saved_lookup = getattr(window, "_join_trace", None), getattr(window, "_link_lookup", None)
window._join_trace = {"detected": 100.0}
window._leave_keys = [("Front", 100.05), ("Esc", 100.10), ("L", 100.65), ("Enter", 100.85)]
window._link_lookup = types.SimpleNamespace(started=100.02, finished=100.30)
with mock.patch.object(main, "roblox_leave_events", return_value={"leave": 100.95}), self_logs() as _st_lines:
    window._log_snipe_timing("x.log", 101.0, 100.9, 103.4, left_at=100.97)  # received stamped before the send
window._leave_keys, window._link_lookup = [], None
with mock.patch.object(main, "roblox_leave_events", return_value={}), self_logs() as _st_home:
    window._log_snipe_timing("x.log", 100.3, 100.5, 101.2)  # home screen: no leave, no share link
window._join_trace, window._link_lookup = _saved_trace, _saved_lookup
check("Snipe timing: one line, every stage in ms after the message was seen (Roblox's link steps never before the hand-off)",
      "Snipe timing (ms after the message was seen): lookup start 20 · lookup done 300 · first leave key 100 · "
      "Roblox leaving 950 · link handed 1000 · Roblox link received 1000 · join request 3400" in _st_lines, str(_st_lines))
check("Snipe timing: stages that didn't happen show as '-'",
      "Snipe timing (ms after the message was seen): lookup start - · lookup done - · first leave key - · "
      "Roblox leaving - · link handed 300 · Roblox link received 500 · join request 1200" in _st_home, str(_st_home))
snap["join_uri"] ="roblox://navigation/share_links?code=abc&type=Server"
launched = []
with mock.patch.object(window, "launch_game", side_effect=lambda u: launched.append(u)), \
        mock.patch.object(window, "_watch_join"), mock.patch.object(window.notifier, "notify"):
    window.rejoin("777"); pump(0.3)
check("Rejoin reuses the exact link the snipe used", launched == [snap["join_uri"]])
window.history_page.refresh(force=True)
window.history_page.table.selectRow(0); pump(0.1)
check("detail panel shows the timeline and enables Rejoin", window.history_page.stage_rows["joined"][1].text().startswith("3.90 s")
      and window.history_page.rejoin_btn.isEnabled())

# Dec 12: a Singularity joined in 4.28 s (server 3c77243e, also sniped earlier) was missing from History: the poster
# deleted their message while Roblox joined, and the delete handler removed the snipe from History.
main.SNIPE_HISTORY.clear()
_t0 = time.time()
main.remember_snipe("1581249955245450000", "Star Fall", "star fall", None, 1, "p",
                    now=datetime.fromtimestamp(_t0 - 600).astimezone())
main.SNIPE_HISTORY["1581249955245450000"].update(joined=True, server_id="3c77243e-1111-2222-3333-444455556666")
lost = main.remember_snipe("1581249955245457459", "Singularity", "singularity", None, 1, "p")
_alerts = []


def _joined_after_delete(*a):
    asyncio.run(client.on_raw_message_delete(types.SimpleNamespace(message_id=1581249955245457459)))
    return _t0 + 4.28


with mock.patch.object(main, "latest_roblox_log", return_value=Path("x.log")), \
        mock.patch.object(main, "wait_for_roblox_log", side_effect=_joined_after_delete), \
        mock.patch.object(window, "_current_job_id", return_value="3c77243e-1111-2222-3333-444455556666"), \
        mock.patch.object(window.notifier, "finish"), mock.patch.object(main, "sniper_active", True), \
        mock.patch.object(main, "post_alert_reply", side_effect=lambda info, embed, label, **k: _alerts.append(label)):
    window._watch_join(_t0, "snipe:1581249955245457459", "Singularity", lost)
    asyncio.run(client.on_raw_message_delete(types.SimpleNamespace(message_id=1581249955245457459)))  # again: no 2nd alert
_rows = {r["message_id"]: r for r in window.history_items()}
_row = _rows.get("1581249955245457459") or {}
check("a joined snipe whose message the poster deleted mid-join stays in History, joined, with its server",
      _row.get("joined") is True and _row.get("join_seconds") == 4.28 and _row.get("deleted") is True
      and (_row.get("server_id") or "").startswith("3c77243e") and "1581249955245450000" in _rows
      and _alerts == ["Deleted message alert"], f"{_row} {_alerts}")
# Row 0 stays selected from the check above while its snipe changes: refresh alone must redraw the detail
# (re-selecting the selected row emits no signal, so the panel used to keep the old snipe's text).
check("History: row 0 is still selected before the refresh (the case that left the detail stale)",
      window.history_page.table.currentRow() == 0)
window.history_page.refresh(force=True); pump(0.1)
check("History detail shows the server id and that the message was deleted",
      window.history_page.d_title.text() == "Singularity" and "server 3c77243e" in window.history_page.d_sub.text()
      and "poster deleted the message" in window.history_page.d_sub.text(),
      f"{window.history_page.d_title.text()} | {window.history_page.d_sub.text()}")
main.SNIPE_HISTORY.clear(); main.save_snipe_history()

# ---------- phase 5: Servers page ----------
from ui.pages import servers as SV
check("channel link parsing (with or without a message id)",
      SV.parse_channel_link("https://discord.com/channels/1186570213077041233/1282542323590496277") == ("1186570213077041233", "1282542323590496277")
      and SV.parse_channel_link("https://discord.com/channels/111111111111111111/222222222222222222/333333333333333333")[1] == "222222222222222222"
      and SV.parse_channel_link("not a link") is None)
check("last activity reads like people talk", SV.relative_time(None) == "no messages seen yet" and SV.relative_time(30) == "active just now"
      and SV.relative_time(150) == "active 2 min ago" and SV.relative_time(7300) == "active 2 h ago")
saved_servers = main.SERVERS_FILE.read_text(encoding="utf-8")
note = window.server_add_channel_from_link("444444444444444444", "555555555555555555")
srv = {s["id"]: s for s in window.servers_list()}
check("add from link creates the server with that channel", "444444444444444444" in srv
      and srv["444444444444444444"]["channels"] == [{"name": "channel", "id": "555555555555555555"}] and note.startswith("Added"))
window.server_add_channel_from_link("444444444444444444", "666666666666666666")
check("add from link adds a channel to a server already listed",
      len({s["id"]: s for s in window.servers_list()}["444444444444444444"]["channels"]) == 2)
check("the same channel isn't added twice", "already" in window.server_add_channel_from_link("444444444444444444", "666666666666666666"))
window.server_set_enabled("444444444444444444", False)
check("server switch saved", {s["id"]: s for s in window.servers_list()}["444444444444444444"]["enabled"] is False)
edited = dict({s["id"]: s for s in window.servers_list()}["444444444444444444"], name="Renamed")
window.server_save(edited)
check("edit dialog save writes the server", {s["id"]: s for s in window.servers_list()}["444444444444444444"]["name"] == "Renamed")

class _Perms:
    def __init__(self, view): self.view_channel = view
class _Chan:
    def __init__(self, view=True): self.name = "biomes"; self._view = view
    def permissions_for(self, me): return _Perms(self._view)
class _Guild:
    me = object(); name = "Guild"
fake_client = types.SimpleNamespace(
    is_ready=lambda: True,
    get_guild=lambda gid: _Guild() if gid == 444444444444444444 else None,
    get_channel=lambda cid: _Chan(view=cid != 666666666666666666) if cid in (555555555555555555, 666666666666666666) else None)
window.discord_client, main.sniper_active = fake_client, True
access = window.check_channel_access()
check("access check: readable, no permission, and not-in-server are told apart",
      access[("444444444444444444", "555555555555555555")] == ("Readable", "success")
      and access[("444444444444444444", "666666666666666666")] == ("No permission to read", "error")
      and access[("1186570213077041233", "1282542323590496277")][0] == "You're not in this server", str(access))
main.sniper_active = False
window.discord_client = None
check("access check needs the sniper connected (says so instead of guessing)", window.check_channel_access() is None)
window.channel_activity.clear()
client.monitored_channels = {"1282542323590496277"}
asyncio.run(client.on_message(types.SimpleNamespace(channel=types.SimpleNamespace(id=1282542323590496277), id=1)))
check("last activity is recorded for watched channels (even while stopped/paused)",
      window.channel_activity_age("1282542323590496277") is not None and window.channel_activity_age("1282542323590496277") < 5)
main.SERVERS_FILE.write_text(saved_servers, encoding="utf-8")
window.servers_page.refresh()

# ---------- phase 5: Accounts page ----------
made = []
for uid, name in (("101", "alpha"), ("202", "bravo"), ("303", "charlie")):
    d = main.ACCOUNTS_DIR / uid
    d.mkdir(parents=True, exist_ok=True)
    (d / "RobloxCookies.dat").write_text("fake", encoding="utf-8")  # test files only, never a real login
    (d / "data.json").write_text(json.dumps({"username": name}), encoding="utf-8")
    made.append(d)
window.account_set_order(["303", "101"])
check("saved accounts follow your order (unordered ones last)", [a["user_id"] for a in window.accounts_list()][:3] == ["303", "101", "202"])
window.account_set_note("202", "alt for Rin")
check("account note saved and shown", next(a for a in window.accounts_list() if a["user_id"] == "202")["note"] == "alt for Rin")
window.account_set_note("202", "")
with mock.patch.object(window, "switch_account_by_row") as sw:
    window.account_switch("202")
row_202 = window._account_row("202")
check("Switch uses the existing account switcher on the right account", sw.called and row_202 >= 0
      and window.accounts_table.item(sw.call_args[0][0], 1).text() == "202")
procs = [types.SimpleNamespace(pid=1), types.SimpleNamespace(pid=2)]
with mock.patch.object(main, "open_roblox_players", return_value=procs), \
        mock.patch.object(main, "roblox_log_of", side_effect=lambda p: Path(f"{p.pid}.log")), \
        mock.patch.object(main, "roblox_log_user_id", side_effect=lambda log: "101" if log.name == "1.log" else None), \
        mock.patch.object(main, "roblox_log_state", side_effect=lambda log: {"sols_loading": False, "in_game": log.name == "1.log", "ready": True}):
    wins = window.roblox_windows()
check("Open Roblox panel: account only when the log says so, otherwise Unknown",
      wins[0]["account"] == "alpha" and wins[0]["state"] == "In game" and wins[1]["account"] == "Unknown"
      and wins[1]["state"] == "Home screen", str(wins))
for d in made:
    shutil.rmtree(d, ignore_errors=True)
main.CONFIG_DATA["account_order"] = []

# ---------- phase 6: test tools + bot permissions ----------
main.CONFIG_DATA.update({"glitchsniping": True, "jestersniping": False})
window.keyword_matcher = main.KeywordMatcher(main.KEYWORDS_FILE)
ex = window.explain_message("glitch " + LINK)
check("tester: would snipe, with the keyword", ex["kind"] == "success" and "Glitched" in ex["headline"] and "glitch" in ex["headline"])
ex = window.explain_message("glitch but no link")
check("tester: no link", ex["headline"].startswith("Not sniped: no server link"))
ex = window.explain_message("jester " + LINK)
check("tester: matches a biome that is switched off (says which)", ex["kind"] == "warning" and "Jester" in ex["headline"]
      and "switched off" in ex["headline"], ex["headline"])
ex = window.explain_message("glitch pls " + LINK)
check("tester: names the blacklist word that blocked it", ex["headline"] == "Blocked: “pls” is on the global blacklist", ex["headline"])
ex = window.explain_message("hello " + LINK)
check("tester: no keyword", ex["headline"] == "Not sniped: no keyword matched")
check("the tester and real sniping use the same decision function",
      "decision = self.classify_message(content, embeds)" in Path(main.__file__).read_text(encoding="utf-8"))
check("test join refuses text without a server link", window.check_test_link("hello") != "" and window.check_test_link(LINK) == "")
joined_uri = []
with mock.patch.object(window, "launch_game", side_effect=lambda u: joined_uri.append(u)), \
        mock.patch.object(window, "_watch_join"), mock.patch.object(window.notifier, "notify"), \
        mock.patch.object(main.SNIPE_BOT, "post") as bot_post:
    window.test_join(LINK); pump(0.5)
check("test join joins the pasted server and posts nothing to Discord", joined_uri and not bot_post.called, f"{joined_uri}")

class _P:  # fake disnake permissions
    view_channel = send_messages = embed_links = attach_files = create_private_threads = send_messages_in_threads = True
    read_message_history = False
    mention_everyone = False
class _Role:
    mentionable = True
class _G:
    me = object()
    def get_role(self, rid): return _Role()
class _Ch:
    guild = _G()
    def permissions_for(self, me): return _P()
bot = main.SnipeBot()
bot.client = types.SimpleNamespace(get_channel=lambda cid: _Ch())
bot.channel_id = 1
perms = asyncio.run(bot._permissions())
check("bot permission check finds the missing one (read history)",
      [label for label, ok in perms if not ok] == ["Read history (stops double posts between apps)"], str(perms))
check("permission results read clearly", "✗ Missing: Read history" in window.describe_permissions(perms)
      and "isn't online" in window.describe_permissions(None))
main.SNIPE_BOT.permissions = perms
check("Home shows a banner when the bot misses a permission",
      any("missing a permission" in p["text"] for p in window.home_status()["problems"]))
main.SNIPE_BOT.permissions = None

# ---------- phase 6: banners, notices, diagnostics, backup, autostart, shortcuts, geometry, logs ----------
with mock.patch.object(main.QMessageBox, "warning") as box, mock.patch.object(window, "show_toast") as toast:
    window.show_token_error()
check("invalid token: notification + Home banner, no blocking dialog", not box.called and toast.called
      and any("isn't valid" in p["text"] for p in window.home_status()["problems"]))
window.token_invalid = False
saved_tok = main.CONFIG_DATA.get("token")
main.CONFIG_DATA["token"] = ""
with mock.patch.object(main.QMessageBox, "warning") as box, mock.patch.object(window, "show_toast"):
    window.start_sniping()
check("Start without a token opens Settings -> Discord instead of a pop-up", not box.called
      and window.settings_page.current() == "Discord")
main.CONFIG_DATA["token"] = saved_tok or "test-token"
_ver = {k: main.CONFIG_DATA.get(k) for k in ("override_protocol_enabled", "override_protocol_path", "override_protocol_type")}
main.CONFIG_DATA.update(override_protocol_enabled=False, override_protocol_path="", override_protocol_type="")
_sel, window.selected_override_version = getattr(window, "selected_override_version", None), None
_tok_text = window.token_input.text(); window.token_input.setText("test-token")  # Start reads the token from the box
with mock.patch.object(window, "select_override_version") as pick, mock.patch.object(window, "show_toast"), \
        mock.patch.object(main, "DiscordClient") as _new_client:
    window.start_sniping()
check("Start without a Roblox version opens the version picker and doesn't start", pick.called and not _new_client.called)
_pkg = Path(os.environ["LOCALAPPDATA"]) / "Packages" / "ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr"
main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path="ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr",
                        override_protocol_type="store")
with mock.patch.object(main.Path, "is_dir", return_value=True):
    check("a Microsoft Store Roblox choice counts as chosen (it's saved as the app's name, not a file)",
          main.roblox_version_chosen())
main.CONFIG_DATA.update(override_protocol_type="bootstrapper", override_protocol_path=str(Path(main.__file__)))
check("a chosen Roblox or launcher that's still installed counts as chosen", main.roblox_version_chosen())
main.CONFIG_DATA.update(override_protocol_path="C:/gone/RobloxPlayerBeta.exe")
check("... one that was uninstalled doesn't", not main.roblox_version_chosen())
main.CONFIG_DATA.update(_ver)
window.selected_override_version = _sel
window.token_input.setText(_tok_text)
main.CONFIG_DATA["token"] = saved_tok
main.sniper_active = True
notes = []
with mock.patch.object(window.notifier, "notify", side_effect=lambda *a, **k: notes.append(("notify", a))), \
        mock.patch.object(window.notifier, "finish", side_effect=lambda *a, **k: notes.append(("finish", a))):
    window.discord_disconnected(); window.discord_disconnected()
    window._disconnect_notice(); window._disconnect_notice()
    window.discord_reconnected(); window.discord_reconnected()
check("connection notices: one 'disconnected' (after a grace period), one 'back', no spam",
      [n[0] for n in notes] == ["notify", "finish"] and notes[1][1][2] == "Discord is back", str(notes))
window.discord_disconnected(); window.discord_reconnected()
check("a short blip that recovers within the grace period shows nothing", len(notes) == 2)
main.sniper_active = False
names = [c["name"] for c in window.setup_checklist()]
check("setup checklist covers token, servers, keywords, Roblox, its version, links, bot, permissions",
      names == ["Discord token", "Servers", "Keywords", "Roblox", "Roblox version", "Roblox links", "Snipe bot",
                "Bot permissions"]
      and all(c["ok"] or callable(c.get("fix")) for c in window.setup_checklist()))
fake_token = "MTA4" + "x" * 22 + ".GabcDE." + "y" * 34
main.CONFIG_DATA["token"] = fake_token
report = window.diagnostics_report()
check("diagnostics report never contains the token", fake_token not in report and "TERVA" in report)
check("redact() removes tokens and webhooks from shared text",
      main.redact(f"x {fake_token} https://discord.com/api/webhooks/1/abc") == "x [token removed] [webhook removed]")
acc = main.ACCOUNTS_DIR / "909"
acc.mkdir(parents=True, exist_ok=True)
(acc / "data.json").write_text(json.dumps({"username": "bk"}), encoding="utf-8")
(acc / "RobloxCookies.dat").write_text("secret-cookie", encoding="utf-8")
bk = Path(tempfile.mkdtemp()) / "b.zip"
main.write_backup(bk)
import zipfile as _zip
with _zip.ZipFile(bk) as z:
    inside = z.namelist()
    blob = b"".join(z.read(n) for n in inside)
check("backup has settings, keywords, servers, history and account names",
      {"manifest.json", "settings.json", "keywords.json", "servers.json", "accounts/909/data.json"} <= set(inside))
check("backup never holds the Discord token or Roblox login cookies",
      fake_token.encode() not in blob and b"secret-cookie" not in blob and not any(n.endswith(".dat") for n in inside))
data, summary = main.read_backup(bk)
check("backup is validated and summarised before restoring", "servers" in summary and isinstance(data["servers.json"], list))
bad = Path(tempfile.mkdtemp()) / "bad.zip"
bad.write_text("not a zip", encoding="utf-8")
try:
    main.read_backup(bad); rejected = False
except ValueError:
    rejected = True
check("a broken or foreign file is refused with a reason", rejected)
saved_settings_text = main.SETTINGS_FILE.read_text(encoding="utf-8")
window.apply_backup(dict(data, **{"settings.json": dict(data["settings.json"], ui_font_size=13)}))
restored = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
check("restoring keeps this PC's own token and writes a before-restore copy",
      restored.get("token") == fake_token and (main.SETTINGS_DIR / "settings.json.before-restore").exists())
main.SETTINGS_FILE.write_text(saved_settings_text, encoding="utf-8")
shutil.rmtree(acc, ignore_errors=True)
main.CONFIG_DATA["token"] = saved_tok

reg = {main.AUTOSTART_NAME: f'"{sys.executable}" --minimized'}  # an old Run entry from before 4.6
tasks = {}
class _Key:
    def __enter__(self): return self
    def __exit__(self, *a): return False
scripts = []
refuse = {"v": False}
def _schtasks(args, **k):
    if args[0] == "powershell":  # Register-ScheduledTask, all in one command: no file on disk
        script = args[-1]; scripts.append(script)
        if refuse["v"]:
            return types.SimpleNamespace(returncode=1, stdout="")
        exe = re.search(r"-Execute '((?:[^']|'')*)'", script).group(1).replace("''", "'")
        tasks[main.AUTOSTART_TASK] = f"<Command>{exe}</Command>" + ("<Arguments>--minimized</Arguments>" if "--minimized" in script else "")
        return types.SimpleNamespace(returncode=0, stdout="")
    name = args[args.index("/TN") + 1]
    if "/Delete" in args:
        tasks.pop(name, None)
        return types.SimpleNamespace(returncode=0, stdout="")
    return types.SimpleNamespace(returncode=0 if name in tasks else 1, stdout=tasks.get(name, ""))
with mock.patch.object(main.winreg, "OpenKey", return_value=_Key()),         mock.patch.object(main.winreg, "DeleteValue", side_effect=lambda k, n: reg.pop(n) if n in reg else (_ for _ in ()).throw(FileNotFoundError())),        mock.patch.object(main.winreg, "QueryValueEx", side_effect=lambda k, n: (reg[n], 1) if n in reg else (_ for _ in ()).throw(OSError())),         mock.patch.object(main, "_run_hidden", side_effect=_schtasks),         mock.patch.object(main, "RUNNING_AS_ADMIN", True), mock.patch.object(main.sys, "frozen", True, create=True):
    main.migrate_old_autostart()
    migrated = main.AUTOSTART_NAME not in reg and main.AUTOSTART_TASK in tasks
    script = scripts[-1] if scripts else ""
    on, value = main.autostart_enabled(), main._autostart_value() or ""
    main.set_autostart(False)
    off = main.autostart_enabled()
    reg[main.AUTOSTART_NAME] = "old entry"; refuse["v"] = True
    kept = main.set_autostart(True) is False and main.AUTOSTART_NAME in reg
    refuse["v"] = False; reg.pop(main.AUTOSTART_NAME, None)
check("Start with Windows: the old Run entry moves to a Task Scheduler task (admin apps can't start from Run)", migrated)
check("the task starts the app minimized, with admin rights, at your sign-in, no time limit",
      on and value.endswith("--minimized") and sys.executable in value and "-RunLevel Highest" in script
      and "-AtLogOn" in script and "[TimeSpan]::Zero" in script and "-AllowStartIfOnBatteries" in script)
check("switching it off removes the task", not off)
check("if Task Scheduler refuses, the old startup entry is kept (removed only after the new task is verified)", kept)
check("Start with Windows writes no task file to Temp (it could be swapped before Task Scheduler reads it)",
      "/XML" not in "".join(map(str, scripts)) and "da-biome-sniffer-task.xml" not in (ROOT / "main.py").read_text(encoding="utf-8"))

window.tab_widget.setCurrentIndex(0)
window._shortcuts[2].activated.emit()
check("Ctrl+3 opens Keywords", window.tab_widget.currentWidget() is window.keywords_page)
with mock.patch.object(window.history_page, "focus_search") as fs:
    window._shortcuts[-1].activated.emit(); pump(0.2)
check("Ctrl+F jumps to History's search", window.tab_widget.currentWidget() is window.history_page and fs.called)
main.CONFIG_DATA["window_geometry"] = ""
window.move(-20000, -20000)
window._restore_geometry()
check("a window position on a monitor that's gone falls back to the main screen",
      any(sc.availableGeometry().contains(window.frameGeometry().center()) for sc in QApplication.screens()))

window.log_entries.clear(); window.logs_table.setRowCount(0)
for i in range(30):
    window.add_log_entry("00:00:00", "INFO", f"line {i}")
with mock.patch.object(window, "update_log_filter") as rebuild:
    window.add_log_entry("00:00:01", "INFO", "one more")
_log_col = lambda: [window.logs_table.item(r, 2).text() for r in range(window.logs_table.rowCount())]
check("a new log line is appended without rebuilding the whole table", not rebuild.called and window.logs_table.rowCount() == 31)
check("Settings > Logs: the newest line is row 0 after a live line arrives, the oldest at the bottom",
      _log_col()[0] == "one more" and _log_col()[1] == "line 29" and _log_col()[-1] == "line 0", f"{_log_col()[:3]} … {_log_col()[-1:]}")
window.logs_search.setText("line 1")
check("Logs search filters the lines", window.logs_table.rowCount() == 11
      and _log_col()[0] == "line 19" and _log_col()[-1] == "line 1", f"{_log_col()}")
window.logs_search.setText("")
with mock.patch.object(window, "LOG_LINES_KEPT", 20):
    window.add_log_entry("00:00:02", "INFO", "cap")
check("the log list is capped (no endless growth)", len(window.log_entries) == 20)
check("at the cap the oldest line is dropped from the bottom, the new one is on top",
      _log_col()[0] == "cap" and _log_col()[-1] == "line 1" and "line 0" not in _log_col(), f"{_log_col()[:2]} … {_log_col()[-2:]}")

# the page used to start empty: everything logged before it was opened (the link key learned right after Start
# sniping) never showed, only the file on disk had it
main.log_filename = "qttest-session.log"
(main.LOGS_DIR / main.log_filename).unlink(missing_ok=True)
with open(main.LOGS_DIR / main.log_filename, "a", encoding="utf-8") as _fh:
    _fh.write("2026-12-12 12:36:02,552 - V4.19.0 - INFO - Fast Join: watching the open Roblox: one open\n"
              "2026-12-12 12:36:07,415 - V4.19.0 - INFO - Fast Join: the open Roblox's link key is learned (4.8 s)\n"
              "2026-12-12 12:36:08,034 - V4.19.0 - INFO - Environment (for bug reports)\n"
              "    App: 4.19.0 · admin=True\n"
              "2026-12-12 07:14:28,780 - INFO - Link helper: start call took 0.01 s (a line from an older format)\n"
              "not a log line\n")
window.load_session_log()
_shown = [window.logs_table.item(r, 2).text() for r in range(window.logs_table.rowCount())]
check("Settings > Logs shows what this session logged before the page was opened (the link key lines included)",
      any("link key is learned (4.8 s)" in m for m in _shown) and any("watching the open Roblox" in m for m in _shown), f"{_shown}")
check("lines loaded from the session file are newest first (the file's last line on top, its first at the bottom)",
      len(_shown) == 4 and _shown[0].startswith("Link helper: start call") and _shown[1].startswith("Environment")
      and "link key is learned" in _shown[2] and "watching the open Roblox" in _shown[3], f"{_shown}")
check("a line continued on the next ones stays one row; other formats are read too",
      sum(m.startswith("Environment") for m in _shown) == 1
      and any(m == "Environment (for bug reports)\n    App: 4.19.0 · admin=True" for m in _shown)
      and any(m.startswith("Link helper: start call") for m in _shown) and not any(m == "not a log line" for m in _shown),
      f"{_shown}")
window.info_checkbox.setChecked(False)
window.load_session_log()
check("the Info filter applies to the loaded lines too", window.logs_table.rowCount() == 0)
window.info_checkbox.setChecked(True)
(main.LOGS_DIR / main.log_filename).unlink()
main.log_filename = None

# ---------- long Roblox sessions: the whole log counts ----------
big = Path(tempfile.mkdtemp()) / "0.1_Player_LONG_last.log"
lines = [roblox_log_text((1, LUA), (2, "! Joining game 'x' place 15532962292 at 1.2.3.4"), (12, "[BloxstrapRPC] In Main Menu")).rstrip("\n")]
filler = roblox_log_text((20, "[FLog::SlimRendererAnimation] heartbeat " + "z" * 200)).rstrip("\n")
lines += [filler] * 12000  # ~3 MB after the join, like a Roblox left open for hours
big.write_text("\n".join(lines) + "\n", encoding="utf-8")
t0 = time.perf_counter()
st = main.roblox_log_state(big)
first_ms = (time.perf_counter() - t0) * 1000
check("a join far back in a long log still counts as 'in a game' (was read as home screen)", st["in_game"] and st["ready"]
      and not st["sols_loading"], str(st))
with open(big, "a", encoding="utf-8") as f:
    f.write(roblox_log_text((30, "leaveUGCGameInternal"), (30.1, "Client:Disconnect")))
t0 = time.perf_counter()
st = main.roblox_log_state(big)
again_ms = (time.perf_counter() - t0) * 1000
check("a leave added later is noticed, reading only the new lines", not st["in_game"] and again_ms < 20,
      f"first {first_ms:.0f} ms, again {again_ms:.1f} ms")

# ---------- clean UI pass: details that were broken ----------
import ui.components as UIC
from PyQt6.QtWidgets import QDialog, QPushButton, QLineEdit
saved_mode = main.CONFIG_DATA.get("ui_appearance")
main.CONFIG_DATA["ui_appearance"] = "Light"; main.apply_theme(); pump(0.2)
check("white icons are tinted to the text colour (visible on Light)",
      b'fill="#fff"' not in main.ink_svg(main.DISCORD_SVG) and b"#FFFFFF" not in main.ink_svg(main.ROBLOX_SVG))
main.CONFIG_DATA["ui_appearance"] = saved_mode or "Dark"; main.apply_theme(); pump(0.2)
dlg = QDialog(window); old_btn = QPushButton("OK", dlg); old_btn.setFixedSize(40, 18); QLineEdit(dlg)
old_btn.setStyleSheet("background: #e8739f;")
dlg.show(); pump(0.2)
check("every dialog gets the clean look when shown (old tiny buttons grow, main action is primary)",
      dlg.property("_ds_dialog") and old_btn.height() >= UIC.T.px(UIC.T.CONTROL_HEIGHT) and old_btn.property("primary")
      and old_btn.styleSheet() == "", f"{old_btn.size()}")
dlg.close()
window.tab_widget.setCurrentWidget(window.keywords_page); pump(0.4)
kl = window.keywords_page.list
rows = [kl.itemWidget(kl.item(i)) for i in range(kl.count())]
check("Keywords list rows fill their item (content centred, not pushed down by old item padding)",
      all(abs(r.geometry().height() - kl.visualItemRect(kl.item(i)).height()) <= 2 for i, r in enumerate(rows)),
      str([(r.geometry().height(), kl.visualItemRect(kl.item(i)).height()) for i, r in enumerate(rows)][:3]))
window.tab_widget.setCurrentWidget(window.accounts_page); pump(0.4)
al = window.accounts_page.list
check("Accounts rows fill their item (name and ID no longer overlap)",
      all(abs(al.itemWidget(al.item(i)).height() - al.visualItemRect(al.item(i)).height()) <= 2 for i in range(al.count())))
window.tab_widget.setCurrentWidget(window.settings_page)
over = []
for name, section in window.settings_page.sections.items():
    window.settings_page.show_section(name); pump(0.3)
    body = section.findChild(main.QScrollArea)
    if body is not None and body.widget() is not None and body.widget().minimumSizeHint().width() > body.viewport().width() + 1:
        over.append((name, body.widget().minimumSizeHint().width(), body.viewport().width()))
check("no Settings section is wider than the window (nothing cut off on the right)", not over, str(over))
fields = [f for f in window.keywords_page.findChildren(UIC.TextField)]
check("text fields and buttons are the same height (fields line up with their Add button)",
      all(f.height() == UIC.T.px(UIC.T.CONTROL_HEIGHT) for f in fields) if fields else False)

# ---------- top bar, cards, About on Light ----------
bar = window.title_bar
bar.refresh_bar(); pump(0.1)
check("top bar: status pill centred, close button inside the bar with a margin from the corner",
      abs(bar.center_label.geometry().center().x() - bar.width() // 2) <= 1
      and bar.close_btn.geometry().right() <= bar.width() - 8 and bar.close_btn.geometry().bottom() < bar.height())
check("sidebar: Servers uses the Discord logo", "Servers" in UIC.NAV_SVGS and window.nav_buttons[3].text() == "Servers")
window.tab_widget.setCurrentWidget(window.servers_page); pump(0.4)
sp = window.servers_page
check("Servers list card is exactly as tall as its rows (no empty space, no scrollbar)",
      sp.list_card.height() - sp.list.height() <= 2 * UIC.T.SPACE["xs"] + 2 and not sp.list.verticalScrollBar().isVisible(),
      f"card {sp.list_card.height()} list {sp.list.height()}")
main.CONFIG_DATA["ui_appearance"] = "Light"; main.apply_theme(); pump(0.3)
window.tab_widget.setCurrentWidget(window.about_page); pump(0.3)
from PyQt6.QtWidgets import QLabel as _QL
dark_enough = [lab for lab in window.about_page.findChildren(_QL) if lab.text().strip()
               and UIC.T.contrast(lab.palette().color(lab.foregroundRole()).getRgb()[:3], UIC.T.colors()["layer"]) < 4.5]
check("About on Light: every text is readable (no white-on-white)", not dark_enough, str([l.text() for l in dark_enough]))
tip = main.GlassTooltip.instance()
tip.show_text(main.QPoint(10, 10), "@ervi.img - Discord", None); pump(0.2)
check("tooltips follow the theme (dark text on Light)", "rgb(26, 26, 30)" in tip.label.styleSheet())
tip.hide()
main.CONFIG_DATA["ui_appearance"] = saved_mode or "Dark"; main.apply_theme(); pump(0.2)

# ---------- bug pass ----------
main.apply_theme(); pump(0.2)
window.tab_widget.setCurrentWidget(window.home_page); pump(0.3)
check("Start sniping keeps its large size after a theme change", window.home_page.toggle.height() == UIC.T.px(40),
      str(window.home_page.toggle.height()))
check("primary, secondary and subtle buttons are exactly the same height",
      UIC.Button("a", "primary").sizeHint().height() == UIC.Button("b", "secondary").sizeHint().height()
      == UIC.Button("c", "subtle").sizeHint().height())
area = QApplication.primaryScreen().availableGeometry()
check("the minimum window size never exceeds the screen", window.minimumWidth() <= area.width()
      and window.minimumHeight() <= area.height())
keep = QDialog(window); keep.setProperty("_keep_style", True); kl_ = main.QLabel("GAME OVER", keep)
kl_.setStyleSheet("color: #ff5555;"); keep.show(); pump(0.1)
check("dialogs with their own look (the snake game) are left alone by the app-wide style",
      not keep.property("_ds_dialog") and kl_.styleSheet() != ""); keep.close()
check("version 0.4.3, no beta label", main.CURRENT_VERSION == "0.4.3" and not main.IS_BETA_VERSION
      and window.windowTitle() == "TERVA V0.4.3")
check("Roblox version remains user-selected: startup and version picker do not query update service",
      "check_new_roblox_version_on_launch" not in REAL_STARTUP_CHECKS.__code__.co_names
      and "requests" not in main.get_installed_roblox_versions.__code__.co_names)
window._app_update_info = {"version": "4.9.1", "url": "https://github.com/phuc05569/terva/releases/tag/v4.9.1"}
update_banner = next((p for p in window.home_status()["problems"] if "TERVA 4.9.1" in p["text"]), None)
check("app update appears as a Home release link without changing Roblox selection",
      bool(update_banner) and update_banner["action"] == "View release"
      and "check_app_update_async" in REAL_STARTUP_CHECKS.__code__.co_names,
      str([p["text"] for p in window.home_status()["problems"]]))
with mock.patch.object(main.sys, "frozen", True, create=True):
    window._setup_cache = None
    ready_banner = next((p for p in window.home_status()["problems"] if "4.9.1 is ready" in p["text"]), None)
check("in the EXE with updates on, Home says the update is ready with Restart now",
      bool(ready_banner) and ready_banner["action"] == "Restart now")
window._app_update_info = None
saved_wall = main.CONFIG_DATA.get("ui_wallpaper")
saved_transparency = main.CONFIG_DATA.get("ui_transparency")
main.CONFIG_DATA["ui_transparency"] = 30  # at 0 % the cards are meant to stay solid
window._set_wallpaper("builtin:Twilight Lake"); pump(0.2)
see_through = UIC.T.surface_alpha() < 1  # cards draw themselves with this opacity
window._set_wallpaper(saved_wall or "solid"); pump(0.2)
main.CONFIG_DATA["ui_transparency"] = saved_transparency
check("cards turn see-through over a picture and solid again on the flat colour",
      see_through and UIC.T.surface_alpha() == 1)

check("new installs start on the black theme (Onyx)", main.DEFAULT_APPEARANCE == "Onyx"
      and "\"ui_appearance\": 'Onyx'" in Path(main.__file__).read_text(encoding="utf-8"))

# ---------- protocol override kept applied (registry calls are mocked: the real roblox:// is never touched) ----------
pdir = Path(tempfile.mkdtemp())
old_exe = pdir / "version-old" / "RobloxPlayerBeta.exe"
new_exe = pdir / "version-new" / "RobloxPlayerBeta.exe"
new_exe.parent.mkdir(parents=True); new_exe.write_text("x")
saved_proto = {k: main.CONFIG_DATA.get(k) for k in ("override_protocol_enabled", "override_protocol_path",
                                                      "override_protocol_type", "override_protocol_version")}
with mock.patch.object(main.platform, "system", return_value="Windows"),         mock.patch.object(main, "override_roblox_protocol", return_value=True) as apply_,         mock.patch.object(main, "newest_installed_player", return_value=(str(new_exe), "version-new")):
    main.CONFIG_DATA.update(override_protocol_enabled=False, override_protocol_path="")
    check("protocol: nothing happens while it's off", main.keep_protocol_override() == "off" and not apply_.called)
    main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=str(new_exe),
                            override_protocol_type="legacy", override_protocol_version="version-new")
    with mock.patch.object(main, "get_roblox_protocol_target", return_value=f'"{new_exe}" "%1"'):
        check("protocol: still pointing at the chosen Roblox -> left alone", main.keep_protocol_override() == "kept"
              and not apply_.called)
    with mock.patch.object(main, "get_roblox_protocol_target", return_value=r'"C:\Roblox\RobloxPlayerLauncher.exe" "%1"'):
        check("protocol: Roblox reset roblox:// -> the chosen version is applied again",
              main.keep_protocol_override() == "applied" and apply_.call_args[0][0] == str(new_exe))
    main.CONFIG_DATA.update(override_protocol_path=str(old_exe), override_protocol_version="version-old")
    with mock.patch.object(main, "get_roblox_protocol_target", return_value=f'"{old_exe}" "%1"'):
        result = main.keep_protocol_override()
    check("protocol: the chosen version was updated away -> moves to the newest Roblox Player and applies it",
          result == "applied" and main.CONFIG_DATA["override_protocol_path"] == str(new_exe)
          and main.CONFIG_DATA["override_protocol_version"] == "version-new")
main.CONFIG_DATA.update(saved_proto)

# ---------- 4.1.1: sliders ----------
check("transparency goes the full 0-100 %", window.transparency_slider.maximum() == 100 and window.transparency_slider.minimum() == 0)
window.transparency_slider.setValue(0); pump(0.05)
v0 = window.transparency_slider.value()
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtCore import QPointF, QEvent as _QE
sl = window.transparency_slider
press = QMouseEvent(_QE.Type.MouseButtonPress, QPointF(sl.width() * 0.75, sl.height() / 2), QPointF(),
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
release = QMouseEvent(_QE.Type.MouseButtonRelease, QPointF(sl.width() * 0.75, sl.height() / 2), QPointF(),
                      Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
QApplication.sendEvent(sl, press); QApplication.sendEvent(sl, release); pump(0.05)
check("clicking the slider track jumps there (not one page step)", 65 <= sl.value() <= 85, str(sl.value()))
check("a Blur slider exists (0 keeps the picture sharp)", window.blur_slider.maximum() == 100 and main.ui_blur() >= 0)
window.transparency_slider.setValue(15); pump(0.05)

# ---------- 4.1.2: speed and scrolling ----------
from datetime import datetime as _dt, timedelta as _td
_now = _dt.now().astimezone()
for n in range(600):
    _i = main.remember_snipe(f"perf{n}", "Glitched", "glitch link", "https://discord.com/channels/1/2/3", 5, f"u{n}",
                             now=_now - _td(minutes=n))
    _i.update(keyword="glitch", joined=True, join_seconds=4.0)
window.tab_widget.setCurrentWidget(window.history_page); pump(0.2)
t0 = time.perf_counter(); window.history_page.refresh(force=True); took = time.perf_counter() - t0
check("History with hundreds of snipes rebuilds fast (was minutes)", took < 2.0 and window.history_page.table.rowCount() >= 600,
      f"{took:.2f} s")
window.tab_widget.setCurrentWidget(window.home_page); pump(0.2)
t0 = time.perf_counter()
for _ in range(5):
    window.home_page.refresh()
per = (time.perf_counter() - t0) / 5
check("Home's once-a-second refresh stays light with a long history", per < 0.03, f"{per * 1000:.1f} ms")
for n in range(600):
    main.SNIPE_HISTORY.pop(f"perf{n}", None)
main.save_snipe_history()
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtCore import QPoint as _QP
from PyQt6.QtWidgets import QScrollArea as _QSA
window.tab_widget.setCurrentWidget(window.settings_page); window.settings_page.show_section("Appearance"); pump(0.3)
_bar = window.settings_page.sections["Appearance"].findChild(_QSA).verticalScrollBar(); _bar.setValue(0)
_vp = window.wallpaper_strip.viewport()
_pos = QPointF(_vp.width() / 2, _vp.height() / 2)
_wheel = QWheelEvent(_pos, QPointF(_vp.mapToGlobal(_pos.toPoint())), _QP(0, 0), _QP(0, -120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
QApplication.sendEvent(_vp, _wheel)
if not _wheel.isAccepted():  # not swallowed: a real wheel goes on up to the page (a sent one doesn't, so pass it on)
    _page_vp = window.settings_page.sections["Appearance"].findChild(_QSA).viewport()
    _at = QPointF(_page_vp.mapFromGlobal(_vp.mapToGlobal(_pos.toPoint())))
    QApplication.sendEvent(_page_vp, QWheelEvent(_at, _wheel.globalPosition(), _QP(0, 0), _QP(0, -120), Qt.MouseButton.NoButton,
                                                 Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
pump(0.4)
check("the mouse wheel over the picture strip scrolls the page (inner areas don't swallow it)", _bar.value() > 0, str(_bar.value()))

# ---------- defaults = the owner's setup ----------
_src = Path(main.__file__).read_text(encoding="utf-8")
check("new installs get the owner's look: Violet Bloom, accent #a77cf2, transparency 63 %, blur 10",
      all(t in _src for t in ('"ui_wallpaper": "builtin:Violet Bloom"', '"ui_custom_accent": "#a77cf2"',
                              '"ui_transparency": 63,', '"ui_blur": 10,')))
check("the only default server is maincord, with its biomes channel",
      [(sv["name"], [c["name"] for c in sv["channels"]]) for sv in window.default_servers] == [("maincord", ["biomes"])]
      and "merchants" not in _src and "kaday" not in _src.lower())

check("settings live in the terva folder (the old sol-sniper folder isn't used)", main.SETTINGS_DIR.name == "terva")
import tempfile as _tf2
_base = Path(_tf2.mkdtemp()); (_base / "da-biome-sniffer" / "second-roblox").mkdir(parents=True)
(_base / "da-biome-sniffer" / "settings.json").write_text("{}", encoding="utf-8")
_moved = main.move_old_settings(_base / "terva")
check("first start as TERVA copies the old settings folder over (not the second-Roblox files), only once",
      _moved and (_base / "terva" / "settings.json").exists() and not (_base / "terva" / "second-roblox").exists()
      and (_base / "da-biome-sniffer" / "settings.json").exists() and main.move_old_settings(_base / "terva") is False)

_w = main.CONFIG_DATA.get("ui_wallpaper")
window._set_wallpaper("solid"); pump(0.1)
_hidden = not window.stars_row.isVisibleTo(window.settings_page) and not window.still_row.isVisibleTo(window.settings_page)
window._set_wallpaper(""); pump(0.1)
_shown = window.stars_row.isVisibleTo(window.settings_page) and window.still_row.isVisibleTo(window.settings_page)
window._set_wallpaper(_w or "solid"); pump(0.1)
check("Stars and Still background only show for the galaxy background", _hidden and _shown)

window.accounts_page._windows_busy = time.monotonic() - 10  # an answer lost long ago
with mock.patch.object(window, "roblox_windows", return_value=[{"pid": 1, "account": "alt", "state": "In game"}]):
    window.tab_widget.setCurrentWidget(window.accounts_page); window.accounts_page.refresh_windows(); pump(0.6)
from PyQt6.QtWidgets import QLabel as _QL2
check("Open Roblox windows recovers from a lost answer and lists Roblox",
      any(l.text() == "Roblox 1" for l in window.accounts_page.findChildren(_QL2)))

_two = [{"pid": 1, "account": "main", "state": "In game", "user_id": "111"},
        {"pid": 2, "account": "alt", "state": "Home screen", "user_id": "222"}]
from PyQt6.QtWidgets import QPushButton as _QPB2
_saved_pick = main.CONFIG_DATA.get("snipe_account_id")
main.CONFIG_DATA["snipe_account_id"] = ""
with mock.patch.object(window, "roblox_windows", return_value=_two), \
        mock.patch.object(window, "accounts_list", return_value=[{"user_id": "222", "username": "alt"}]), \
        mock.patch.object(window, "current_account_id", return_value="111"):
    window.accounts_page._refresh_now(); pump(0.6)
    _labels = [l.text() for l in window.accounts_page.findChildren(_QL2) if l.isVisibleTo(window.accounts_page)]
    _picks = [b for b in window.accounts_page.findChildren(_QPB2) if b.text() == "Snipe with this" and b.isVisibleTo(window.accounts_page)]
    check("two Roblox open: Accounts says snipes join slower and offers a pick for each window",
          any("slower" in t for t in _labels) and len(_picks) == 2)
    _picks[1].click(); pump(0.6)
    _labels = [l.text() for l in window.accounts_page.findChildren(_QL2) if l.isVisibleTo(window.accounts_page)]
    check("picking a window saves it and marks it", main.CONFIG_DATA["snipe_account_id"] == "222"
          and "Takes snipes" in _labels)
with mock.patch.object(window, "roblox_windows", return_value=_two[:1]):
    window.accounts_page._refresh_now(); pump(0.6)
    _labels = [l.text() for l in window.accounts_page.findChildren(_QL2) if l.isVisibleTo(window.accounts_page)]
    check("one Roblox open: no slower note, no pick buttons", not any("slower" in t for t in _labels))

class _P:
    def __init__(self, uid): self.uid, self.killed = uid, False
    def kill(self): self.killed = True
_procs = [_P("111"), _P("222")]
_launched = []
with mock.patch.object(window, "get_current_roblox_account_from_storage", return_value="222"), \
        mock.patch.object(main, "roblox_log_of", side_effect=lambda p: p.uid), \
        mock.patch.object(main, "roblox_log_user_id", side_effect=lambda log: log), \
        mock.patch.object(window, "roblox_executable_for_client", return_value=sys.executable), \
        mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _launched.append(a)):
    window.multi_instance_join("roblox://x", _procs)
check("multi-instance: only the picked window is replaced, the other stays open",
      _procs[1].killed and not _procs[0].killed and _launched)
main.CONFIG_DATA["snipe_account_id"] = _saved_pick or ""

# ---------- 4.2.0 upgrades ----------
saved_active, saved_paused = main.sniper_active, main.sniper_paused
main.sniper_active, main.sniper_paused = True, False; window._sync_sidebar_status()
_ss = window.sidebar_status
check("sidebar status shows Sniping with a Stop button", _ss.status.label.text() == "Sniping" and _ss.button.text() == "Stop sniping")
main.sniper_active = False; window._sync_sidebar_status()
check("sidebar status shows Stopped with a Start button", _ss.status.label.text() == "Stopped" and _ss.button.text() == "Start sniping")
main.sniper_active, main.sniper_paused = saved_active, saved_paused
with mock.patch.object(window, "toggle_sniping") as _tog:
    _ss.button.click(); pump(0.05)
check("the sidebar button starts/stops sniping from any page", _tog.call_count == 1)
import ui.notify as N2
_n = N2.Notifier({"toast_notifications": True, "snipe_sound": False}, play_sound=lambda: None, offscreen=True)
with mock.patch.object(N2, "windows_locked", return_value=False):
    _n.notify("snipe", "Glitched", "Joining…", key="snipe:x", sticky=True, biome="Glitched"); pump(0.3)
check("snipe cards carry their biome (edge in the biome's colour)", _n.cards and _n.cards[0].biome == "Glitched")
for c in list(_n.cards): c.hide()
sp_ = window.settings_page
window.tab_widget.setCurrentWidget(sp_); pump(0.1)
sp_.search.setText("volume"); pump(0.2)
check("Settings search jumps to the section with the setting", sp_.current() == "Notifications"
      and sp_.nav.isRowHidden(list(sp_.sections).index("Sniping")), sp_.current())
sp_.search.setText("zzzz-nothing"); pump(0.1)
check("Settings search says when nothing matches", sp_.no_match.isVisibleTo(sp_))
sp_.search.setText(""); pump(0.1)
check("clearing the search shows every section again", not any(sp_.nav.isRowHidden(i) for i in range(sp_.nav.count())))

# ---------- 4.3.0: token check and guide (Discord is faked: no request leaves the PC) ----------
saved_token = main.CONFIG_DATA.get("token")
main.CONFIG_DATA["token"] = "fake-token-for-tests"
window.token_invalid = False
shown_errors = []
for status, expect_invalid in ((401, True), (200, False)):
    with mock.patch.object(main.requests, "get", return_value=types.SimpleNamespace(status_code=status)) as fake_get, \
            mock.patch.object(window, "show_toast", side_effect=lambda *a, **k: shown_errors.append(a)):
        REAL_CHECK_TOKEN(window)
        for _ in range(30):
            pump(0.05)
            if bool(getattr(window, "token_invalid", False)) == expect_invalid:
                break
    check(f"startup token check: Discord answers {status} -> {'red banner' if expect_invalid else 'all good'}",
          bool(window.token_invalid) == expect_invalid and fake_get.call_args[0][0].endswith("/users/@me"))
window.token_invalid = True
with mock.patch.object(main.requests, "get", side_effect=main.requests.ConnectionError("offline")):
    REAL_CHECK_TOKEN(window); pump(0.3)
check("offline: the token check changes nothing (no false alarm)", window.token_invalid is True)
window.home_page.refresh(); pump(0.1)
from ui.components import Banner as _Banner
_banners = [b for b in window.home_page.findChildren(_Banner) if "isn't valid" in b.text.text()]
check("the invalid-token banner offers the token guide", bool(_banners) and _banners[0].secondary_button is not None
      and _banners[0].secondary_button.text() == "How to get a new one")
window._on_token_edited("new")
check("pasting a new token clears the 'not valid' warning at once", window.token_invalid is False)
window._token_check_timer.stop()
main.CONFIG_DATA["token"] = saved_token
from ui.pages.tools import TokenGuideDialog, TOKEN_SNIPPET
_guide_src = (ROOT / "USER_GUIDE.md").read_text(encoding="utf-8")
check("the in-app snippet is the same as the User Guide's", TOKEN_SNIPPET.strip() in _guide_src)
_g = TokenGuideDialog(window); _g.show(); pump(0.2)
check("the token guide's snippet box is never squeezed by the wrapped text", _g.code.height() >= UIC.T.px(96)
      and _g.code.parentWidget().height() >= _g.code.parentWidget().minimumSizeHint().height(),
      f"code {_g.code.height()}/{_g.code.minimumHeight()} card {_g.code.parentWidget().height()}/"
      f"{_g.code.parentWidget().minimumSizeHint().height()} dialog {_g.size()} font {main.CONFIG_DATA.get('ui_font_family')} "
      f"{main.CONFIG_DATA.get('ui_font_size')}")
_g.copy_snippet()
check("the token guide copies the snippet to the clipboard", QApplication.clipboard().text() == TOKEN_SNIPPET
      and _g.copy_btn.text() == "Copied")
_g.close()
check("Settings -> Discord has a 'How do I get my token?' link", window.token_guide_btn.text() == "How do I get my token?"
      and window.settings_page.isAncestorOf(window.token_guide_btn))

# ---------- 4.4.0: forest biomes and 120 s pauses are defaults ----------
_d = main.default_keywords_data()
check("Lost Forest and Radiant Forest are default biomes", _d["custom_categories"] == ["Lost Forest", "Radiant Forest"]
      and "radiant" in _d["keywords"]["Radiant Forest"] and "lost" in _d["keywords"]["Lost Forest"]
      and _d["blacklist"]["Global"] == ["pls", "hope", "summon"] and {"end", "ended", "gone"} <= set(_d["end_words"]))
check("every biome pauses 120 s after joining by default", main.get_pause_duration_for_category("Some New Biome") == 120
      and "'300'" not in (ROOT / "main.py").read_text(encoding="utf-8").split("DEFAULT_KEYWORDS_DATA")[0])
check("Radiant Forest has its built-in icon", main._biome_icon_path("Radiant Forest") is not None)
check("cards without a biome picture show the compass icon", window.notifier.default_icon is not None)

# ---------- 4.5.0: edits, end words, same server, order, pause ----------
rec = Recorder()
run_snipe("radiant forest https://www.roblox.com/share?code=abc999&type=Server", rec,
          config={"customcat_Radiant_Forest": True})
check("the forest biomes snipe by default (Radiant Forest)", len(rec.launched) == 1, f"{rec.launched}")
bot_post = fake_message("radiant forest" + LINK, mid=8801, author=FakeUser(int(main.OWN_BOT_ID or 5), "snipe bot", bot=True))
_saved_own = main.OWN_BOT_ID
main.OWN_BOT_ID = str(bot_post.author.id)
check("the snipe bot's own posts (its 'Message Edited' alert) are never sniped", not deliver(bot_post))
main.OWN_BOT_ID = _saved_own
check("a normal poster's message is still read", deliver(fake_message("glitch" + LINK, mid=8802)))
for text, joins in (("glitch" + LINK + " (ended", False), ("glitch" + LINK + " gone", False),
                    ("glitch" + LINK + " ends in 5 min", True), ("glitch" + LINK + " till the end", True),
                    ("glitch" + LINK + " ending soon", True), ("glitch" + LINK + " my friend is here", True)):
    rec = Recorder()
    run_snipe(text, rec)
    check(f"end words: {text.replace(LINK, ' <link>')!r} -> {'joined' if joins else 'not joined (biome over)'}",
          bool(rec.launched) == joins, f"{rec.launched}")
check("tester explains an ended message", window.classify_message("glitch" + LINK + " ended")["result"] == "ended")
matcher = main.KeywordMatcher(main.KEYWORDS_FILE)
matcher.update_categories(dict(main.CONFIG_DATA, glitchsniping=True, singularitysniping=True, rinsniping=True,
                               customcat_Lost_Forest=True, customcat_Radiant_Forest=True))
_order = [c for c in matcher.categories_to_check if c in ("Singularity", "Radiant Forest", "Lost Forest", "Rin")]
check("priority order: Singularity, Radiant Forest, Lost Forest, then Jester/Void Coin/Rin", _order ==
      ["Singularity", "Radiant Forest", "Lost Forest", "Rin"], f"{_order}")
check("a message naming both forests counts as Radiant Forest", matcher.check_keywords("lost forest is now radiant forest")[1] == "Radiant Forest")
check("Lost Forest: 'lost' and 'lost jungle (forest)' match", matcher.check_keywords("lost")[1] == "Lost Forest"
      and matcher.check_keywords("lost jungle (forest)")[1] == "Lost Forest")
for _t, _cat in (("l.o.s.t", "Lost Forest"), ("l-o-s-t forest", "Lost Forest"), ("r.a.d.i.a.n.t", "Radiant Forest"),
                 ("raidant", "Radiant Forest"), ("radinat", "Radiant Forest"), ("glicthed", "Glitched")):
    _hit = next((c for c in (matcher.check_keywords(v)[1] for v in main.URLExtractor.keyword_texts(_t)) if c), None)
    check(f"disguised spelling '{_t}' is read as {_cat}", _hit == _cat, f"{_hit}")
check("normal text with dots isn't glued into a keyword ('it's 5:30 a.m.')",
      not any(matcher.check_keywords(v)[0] for v in main.URLExtractor.keyword_texts("it's 5:30 a.m. now")))
_names = [c["name"] for c in window.kw_categories()]
check("Keywords page lists the biomes in the same order", _names.index("Singularity") < _names.index("Radiant Forest")
      < _names.index("Lost Forest") < _names.index("Jester"), f"{_names}")
# same server: already there -> no rejoin
window._last_join = ("roblox://navigation/share_links?code=abc111&type=Server", time.time(), 1000.0)
same = "radiant forest https://www.roblox.com/share?code=abc111&type=Server"
with mock.patch.object(main.MainWindow, "_in_game_now", lambda self: 1000.2):
    rec = Recorder()
    run_snipe(same, rec, config={"customcat_Radiant_Forest": True})
check("same server as the one you joined (e.g. Lost -> Radiant repost): not rejoined", not rec.launched and not rec.pauses)
with mock.patch.object(main.MainWindow, "_in_game_now", lambda self: 1900.0):
    rec = Recorder()
    run_snipe(same, rec, config={"customcat_Radiant_Forest": True})
check("same link, but you switched to another server yourself since: joined again", len(rec.launched) == 1)
window._last_join = ("roblox://navigation/share_links?code=abc111&type=Server", time.time(), 1000.0)
with mock.patch.object(main.MainWindow, "_in_game_now", lambda self: None):
    rec = Recorder()
    run_snipe(same, rec, config={"customcat_Radiant_Forest": True})
check("same server but you already left it: joined again", len(rec.launched) == 1)
window._last_join = None
# leave failed: no pause, no 'joined'
def _fail_launch(uri):
    window._trace("leave_failed", True)
rec = Recorder()
with mock.patch.object(window, "launch_game", side_effect=_fail_launch):
    saved_cfg = dict(main.CONFIG_DATA)
    main.CONFIG_DATA.update({"glitchsniping": True, "auto_join_roblox": True, "auto_pause_sniper": True})
    main.sniper_active, main.sniper_paused = True, False
    window.is_processing = False

    async def _yes():
        return True, None
    with mock.patch.object(window, "is_roblox_running", side_effect=_yes), mock.patch.object(window, "show_toast"), \
            mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda d, **k: rec.pauses.append(d)), \
            mock.patch.object(main, "send_snipe_alert", return_value={}):
        asyncio.run(window.process_server_link("glitch" + LINK, message=fake_message("glitch" + LINK, mid=8810),
                                               discord_message_id=8810, discord_channel_id=CHANNEL, discord_server_id=GUILD))
    main.CONFIG_DATA.clear(); main.CONFIG_DATA.update(saved_cfg)
check("couldn't leave the old game: no pause, nothing recorded as joined", not rec.pauses and window._last_join is None)
# pause
rec = Recorder()
run_snipe("glitch" + LINK, rec, config={"auto_resume_after_snipe": True, "pause_duration_glitched": "120"})
check("after a snipe the sniper pauses until Resume (old pause times ignored)", rec.pauses == [None], f"{rec.pauses}")
main.sniper_paused, main.pause_end_time = False, None
window.temporarily_pause_sniper(None)
window.check_pause_status()
check("a pause with no end time never resumes by itself", main.sniper_paused and main.pause_end_time is None
      and window.home_status() is not None)
window.unpause_sniper()
check("Resume ends it", not main.sniper_paused)
# paused: no snipe joins, and the log says which snipe was skipped and why (user report, Dec 12)
main.sniper_active = True
with mock.patch.object(main.logging, "info") as _plog, mock.patch.object(window, "show_toast"):
    window.temporarily_pause_sniper(None, reason="pause hotkey")
    rec = Recorder()
    run_snipe("glitch" + LINK, rec, paused=True)
    window.unpause_sniper()
_plines = [str(c) for c in _plog.call_args_list]
check("paused: a snipe is not joined or posted, and it is logged why",
      not rec.launched and not rec.alerts and any("Glitched" in l and "paused (pause hotkey)" in l and "not joined" in l
                                                 for l in _plines), f"{_plines}")
check("a manual pause and Resume are logged with a reason",
      any("Sniper paused until you resume (pause hotkey)" in l for l in _plines)
      and any("Sniper Unpaused (you pressed Resume)" in l for l in _plines), f"{_plines}")
rec = Recorder()
window._last_join = None
run_snipe("glitch" + LINK, rec)
check("resume works after it: the next snipe is joined", len(rec.launched) == 1, f"{rec.launched}")
window._last_join = None
# leak: the auto pause was left to the UI thread, so a snipe queued behind the first one still joined
rec = Recorder()
_two_saved = dict(main.CONFIG_DATA)
main.CONFIG_DATA.update({"glitchsniping": True, "dreamsniping": True, "auto_join_roblox": True, "auto_pause_sniper": True,
                         "minimize_other_windows": False})
main.sniper_active, main.sniper_paused = True, False
window.is_processing = False


async def _yes_running():
    return True, None


async def _two_snipes():
    await asyncio.gather(*(window.process_server_link(text, message=fake_message(text, mid=mid), discord_message_id=mid,
                                                      discord_channel_id=CHANNEL, discord_server_id=GUILD)
                           for mid, text in ((8901, "glitch" + LINK),
                                             (8902, "dreamspace " + LINK.replace("12345678", "87654321")))))
with mock.patch.object(window, "launch_game", side_effect=lambda uri: rec.launched.append(uri)), \
        mock.patch.object(window, "is_roblox_running", side_effect=_yes_running), mock.patch.object(window, "show_toast"), \
        mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda d, **k: rec.pauses.append(d)), \
        mock.patch.object(main, "send_snipe_alert", return_value={}):
    asyncio.run(_two_snipes())
main.CONFIG_DATA.clear(); main.CONFIG_DATA.update(_two_saved)
check("auto pause takes effect at once: a second snipe queued behind the first is not joined",
      len(rec.launched) == 1 and main.sniper_paused, f"{rec.launched} paused={main.sniper_paused}")
window._last_join = None


# leak: paused while the snipe's link was being looked up (a share link asks Roblox first) -> still launched
async def _paused_during_lookup(urls):
    main.sniper_paused = True
    return f"roblox://placeId={SOLS}&linkCode=1", SOLS, urls[0]
rec = Recorder()
with mock.patch.object(window, "uri_for_urls", side_effect=_paused_during_lookup):
    run_snipe("glitch" + LINK, rec)
check("paused while the link was looked up: not joined", not rec.launched and not rec.alerts, f"{rec.launched}")
# Paused messages still reach process_server_link (which logs the skip) instead of vanishing in on_message
main.sniper_active, main.sniper_paused, window.is_processing = True, True, False
seen.clear()
with mock.patch.object(window, "process_server_link", side_effect=fake_process):
    async def _go_paused():
        await client.on_message(fake_message("glitch" + LINK, mid=8903))
        await asyncio.sleep(0)
    asyncio.run(_go_paused())
check("a message that arrives while paused is still read, so its skip is logged", seen == [8903], f"{seen}")
# leak: the pause hotkey while stopped left the next Start silently paused
_hk_saved = dict(main.CONFIG_DATA)
main.CONFIG_DATA.update({"open_roblox_toggle": False, "stop_sniper_toggle": True, "stop_sniper": "f8",
                         "toggle_sniper_toggle": False})
main.sniper_active, main.sniper_paused = False, False
_hk_pauses = []
with mock.patch.object(window, "is_key_pressed", return_value=True), mock.patch.object(main.time, "sleep"), \
        mock.patch.object(window, "temporarily_pause_sniper", side_effect=lambda *a, **k: _hk_pauses.append(a)), \
        mock.patch.object(window, "handle_skipper_hotkeys"):
    window.handle_hotkeys()
    pump(0.2)
    main.sniper_active = True
    window.handle_hotkeys()
    pump(0.2)
main.CONFIG_DATA.clear(); main.CONFIG_DATA.update(_hk_saved)
check("the pause hotkey does nothing while stopped, and pauses while sniping", _hk_pauses == [(None,)], f"{_hk_pauses}")
main.sniper_active, main.sniper_paused, main.pause_end_time = True, False, None
check("Settings no longer offers Resume automatically", not window.settings_page.isAncestorOf(window.auto_resume_cb))
_played = []
_n = main.Notifier({"toast_notifications": True, "snipe_sound": True}, play_sound=lambda: _played.append(1), offscreen=True)
_n.paused = lambda: True
_n._handle(dict(kind="snipe", title="Glitched", text="Joining", key="k1", sticky=False, biome=None, icon=None))
_n._handle(dict(kind="warning", title="Bait", text="x", key=None, sticky=False, biome=None, icon=None))
check("while paused: no snipe card, warnings still show, nothing plays",
      [c for c in _n.cards + _n.queue if getattr(c, "key", None) == "k1"] == [] and len(_n.cards) == 1 and not _played)
_n._handle(dict(kind="snipe", title="Quick join", text="Joining", key="test-join", sticky=True, biome=None, icon=None))
check("while paused: Quick join (started by you) still shows, silently", len(_n.cards) == 2 and not _played)
for _c in list(_n.cards): _c.close()
# end words are editable on Keywords -> Global
window.kw_change("Global", "end_words", "finished", True)
check("end words can be added (Keywords -> Global)", "finished" in window.kw_end_words()
      and "finished" in window.keyword_matcher.end_words)
window.kw_change("Global", "end_words", "finished", False)
check("and removed", "finished" not in window.kw_end_words())

# ---------- 4.5.0: "Bring Roblox to the front" minimizes nothing ----------
check("nothing is ever minimized any more (that hid the taskbar/tray and parked notifications in the corner)",
      not hasattr(main.MainWindow, "minimize_other_windows") and "SW_MINIMIZE" not in (ROOT / "main.py").read_text(encoding="utf-8"))
_focused = []
with mock.patch.object(window, "_roblox_window", return_value=123),         mock.patch.object(window, "focus_roblox_window", side_effect=lambda: _focused.append(1)):
    window._bring_roblox_to_front(wait=0.5)
check("after a join, Roblox is brought to the front", _focused == [1])

# ---------- 4.5.0: focusing Roblox touches only Roblox ----------
_calls = []
_u32 = types.SimpleNamespace(
    GetForegroundWindow=lambda: 77, GetWindowThreadProcessId=lambda h, p: 5,
    AttachThreadInput=lambda a, b, on: _calls.append(("attach", on)) or 1,
    SetForegroundWindow=lambda h: _calls.append(("front", h)), keybd_event=lambda *a: _calls.append(("key",)),
    SendInput=lambda n, p, size: _calls.append(("input", n)) or 1,
    BringWindowToTop=lambda h: _calls.append(("top", h)), SwitchToThisWindow=lambda h, alt: _calls.append(("switch", h)))
with mock.patch.object(main.ctypes, "windll", types.SimpleNamespace(user32=_u32, kernel32=types.SimpleNamespace(GetCurrentThreadId=lambda: 9))):
    main.MainWindow._set_foreground(4242)
check("Roblox behind another app: only Roblox is brought forward (no other window touched)",
      ("front", 4242) in _calls and all(c[0] != "front" or c[1] == 4242 for c in _calls) and ("attach", False) in _calls)
check("the fallback never types a key (a 0-pixel mouse move instead of Alt)", ("key",) not in _calls and ("input", 1) in _calls)
check("there is one focus function (the old one restored every window titled 'Roblox')",
      (ROOT / "main.py").read_text(encoding="utf-8").count("    def focus_roblox_window(self):") == 1)

# ---------- 4.5.1 audit fixes ----------
from ui.notify import Notifier as _N
_n = _N({"notif_duration": 5}, play_sound=lambda: None, offscreen=True)
for i in range(3):
    _n.notify("status", f"filler {i}", "x"); pump(0.05)
_n.notify("snipe", "Glitched", "Joining", key="dup"); pump(0.05)
_n.notify("snipe", "Glitched", "Joining again", key="dup"); pump(0.05)
check("an update for a card still waiting in the queue doesn't make a second copy",
      len([c for c in _n.cards + _n.queue if c.key == "dup"]) == 1 and len(_n.queue) == 1)
_n.clear()
check("the keyword lists (your blacklist) are never written to the log",
      "Keywords data saved: {data}" not in (ROOT / "main.py").read_text(encoding="utf-8"))
# Roblox's menu as measured live: what each key does in each state.
_MENU = {"game": {"esc": "menu", "l": "game", "enter": "game"}, "chat": {"esc": "game", "l": "chat", "enter": "SENT CHAT"},
         "menu": {"esc": "game", "l": "prompt", "enter": "game"}, "prompt": {"esc": "menu", "l": "prompt", "enter": "LEFT"}}
def _leave_from(start, broken=False):
    st = {"s": start, "left": None, "rounds": 0, "chat_sent": False}
    def keys(*a):
        st["rounds"] += 1
        for k in ("esc", "l", "enter"):
            nxt = _MENU.get(st["s"], {}).get(k, st["s"])
            if nxt == "SENT CHAT":
                st["chat_sent"] = True; nxt = "chat"
            if nxt == "LEFT" and not broken:
                st["left"] = time.time(); nxt = "home"
            elif nxt == "LEFT":
                nxt = "prompt"
            st["s"] = nxt
        return True
    with mock.patch.object(window, "focus_roblox_window", return_value=True),             mock.patch.object(window, "press_leave_game_keys", side_effect=keys),             mock.patch.object(main, "wait_for_roblox_log", side_effect=lambda *a: st["left"]),             mock.patch.object(window, "LEAVE_TRY_SECONDS", 0.5):
        left = main.MainWindow._leave_game(window, "log", time.time())
    return left, st
for _start, _most in (("game", 1), ("menu", 2), ("prompt", 2), ("chat", 2)):
    _l, _st = _leave_from(_start)
    check(f"leave from '{_start}': Roblox left within {_most} round(s) of Esc -> L -> Enter, no chat message sent",
          _l and _st["rounds"] <= _most and not _st["chat_sent"], f"{_st}")
_l, _st = _leave_from("game", broken=True)
check("leave: Roblox never leaves -> keeps trying until the time limit, never closes Roblox", _l is None and _st["rounds"] >= 2)
_presses, _front_count = [], []
with mock.patch.object(window, "_roblox_window", return_value=4242), mock.patch.object(window, "_roblox_in_front", side_effect=lambda h: _front_count.append(1) or True),         mock.patch.object(window, "keyboard", types.SimpleNamespace(press=lambda k: _presses.append(k), release=lambda k: None)),         mock.patch.object(main.time, "sleep", side_effect=lambda s: _presses.append(("wait", s))), mock.patch.object(window, "LEAVE_TAP_KEYS", True):
    main.MainWindow.press_leave_game_keys(window)
_L, _ESC, _ENTER = "l", main.pynput_keyboard.Key.esc, main.pynput_keyboard.Key.enter
_ls = [i for i, x in enumerate(_presses) if x == _L]
_ens = [i for i, x in enumerate(_presses) if x == _ENTER]
check("one round taps the keys: Esc, L every 50 ms from 0.15 s (up to 1.2 s), Enter every 50 ms from 0.12 s after "
      "the first L (up to 0.6 s); Roblox's window is checked before every tap",
      _presses[:4] == [_ESC, ("wait", 0.15), _L, ("wait", 0.05)] and 20 <= len(_ls) <= 22 and 9 <= len(_ens) <= 11
      and _presses[_ls[-1] + 1:_ls[-1] + 3] == [("wait", 0.12), _ENTER] and min(_ens) > max(_ls)
      and len(_front_count) == len(_ls) + len(_ens) + 1, f"{_presses[:6]} L={len(_ls)} Enter={len(_ens)}")
_presses = []
with mock.patch.object(window, "_roblox_window", return_value=4242), mock.patch.object(window, "_roblox_in_front", return_value=True),         mock.patch.object(window, "keyboard", types.SimpleNamespace(press=lambda k: _presses.append(k), release=lambda k: None)),         mock.patch.object(main.time, "sleep", side_effect=lambda s: _presses.append(("wait", s))),         mock.patch.object(window, "LEAVE_TAP_KEYS", False):
    main.MainWindow.press_leave_game_keys(window)
check("with tapping switched off: Esc, 0.55 s, L, 0.2 s, Enter, then a backup L and Enter if Roblox hasn't left",
      _presses == [main.pynput_keyboard.Key.esc, ("wait", 0.55), "l", ("wait", 0.2), main.pynput_keyboard.Key.enter,
                   ("wait", 0.15), "l", ("wait", 0.2), main.pynput_keyboard.Key.enter, ("wait", 0.0)], f"{_presses}")
_presses, _seen = [], {"n": 0}
def _log_after_esc(path, needle, since, timeout):
    _seen["n"] += 1
    return 123.0 if _presses else None  # Roblox starts leaving right after Esc (as measured)
with mock.patch.object(window, "_roblox_window", return_value=4242), mock.patch.object(window, "_roblox_in_front", return_value=True), \
        mock.patch.object(window, "keyboard", types.SimpleNamespace(press=lambda k: _presses.append(k), release=lambda k: None)), \
        mock.patch.object(main, "wait_for_roblox_log", side_effect=_log_after_esc):
    main.MainWindow.press_leave_game_keys(window, "log", 0)
check("leave keys stop once Roblox starts leaving: only Esc pressed, no stray L/Enter", _presses == [main.pynput_keyboard.Key.esc], f"{_presses}")
_presses.clear()
with mock.patch.object(window, "_roblox_window", return_value=4242), mock.patch.object(window, "_roblox_in_front", return_value=True), \
        mock.patch.object(window, "keyboard", types.SimpleNamespace(press=lambda k: _presses.append(k), release=lambda k: None)), \
        mock.patch.object(main, "wait_for_roblox_log", return_value=50.0):
    main.MainWindow.press_leave_game_keys(window, "log", 0)
check("no keys at all when Roblox already has the link or is leaving (retry round can't hit the next join)", _presses == [], f"{_presses}")
fake_log.write_text(roblox_log_text((1, LUA), (5, "! Joining game 'aaaa-1111' place 15532962292 at 1.2.3.4"),
                                    (6.5, "Client:Disconnect")), encoding="utf-8")
main._log_states.clear()
check("a teleport (Sol's auto-rejoin) isn't read as leaving: the old server's disconnect 1.5 s after the join",
      main.roblox_log_state(fake_log)["in_game"])
fake_log.write_text(roblox_log_text((1, LUA), (5, "! Joining game 'aaaa-1111' place 15532962292 at 1.2.3.4"),
                                    (8, "leaveUGCGameInternal"), (8.1, "Client:Disconnect")), encoding="utf-8")
main._log_states.clear()
check("a real leave (leaveUGCGameInternal) is read as leaving", not main.roblox_log_state(fake_log)["in_game"])
fake_log.write_text(roblox_log_text((1, LUA), (5, "! Joining game 'aaaa-1111' place 15532962292 at 1.2.3.4"),
                                    (300, "Client:Disconnect")), encoding="utf-8")
main._log_states.clear()
check("a kick / lost connection long after joining still counts as out of the game", not main.roblox_log_state(fake_log)["in_game"])

# ---------- 4.5.1: already in the server a link names (however you got there) ----------
_link = "glitch https://roseal.live/join?placeId=15532962292&gameInstanceId=AAAA-bbbb-1111"
with mock.patch.object(main.MainWindow, "_current_job_id", lambda self: "aaaa-bbbb-1111"):
    rec = Recorder(); run_snipe(_link, rec, mid=8901)
check("link names the server you're already in (you joined it yourself): not rejoined", not rec.launched and not rec.pauses)
with mock.patch.object(main.MainWindow, "_current_job_id", lambda self: "cccc-dddd-2222"):
    rec = Recorder(); run_snipe(_link, rec, mid=8902)
check("link names a different server: joined", len(rec.launched) == 1)
fake_log.write_text(roblox_log_text((1, LUA), (5, "! Joining game 'ABCD-1234' place 15532962292 at 1.2.3.4")), encoding="utf-8")
main._log_states.clear()
check("the server id is read from Roblox's log", main.roblox_log_state(fake_log)["job_id"] == "abcd-1234")

with mock.patch.object(main.win32gui, "GetForegroundWindow", return_value=4242),         mock.patch.object(main.win32gui, "IsIconic", return_value=True):
    check("a minimized Roblox never counts as in front (Windows still reports it as the front window)",
          not main.MainWindow._roblox_in_front(window, 4242))

# ---------- 4.5.2: Windows refuses for a moment while you type in another app -> keep trying (checked) ----------
_tries = []
_front = {"v": False}
def _fake_set(h):
    _tries.append(h)
    if len(_tries) == 3:
        _front["v"] = True  # the typing lock ended
    return "attach" if _front["v"] else None
with mock.patch.object(window, "_roblox_window", return_value=4242),         mock.patch.object(window, "_roblox_in_front", side_effect=lambda h: _front["v"]),         mock.patch.object(window, "_set_foreground", side_effect=_fake_set),         mock.patch.object(main.win32gui, "IsIconic", return_value=False):
    _ok = REAL_FOCUS(window)
check("focus keeps trying while Windows refuses, and succeeds once allowed", _ok and len(_tries) == 3, f"{_tries}")
_front["v"] = False; _tries.clear()
with mock.patch.object(window, "_roblox_window", return_value=4242),         mock.patch.object(window, "_roblox_in_front", return_value=False),         mock.patch.object(window, "_set_foreground", side_effect=lambda h: _tries.append(h)),         mock.patch.object(main.win32gui, "IsIconic", return_value=False), mock.patch.object(window, "FOCUS_TRY_SECONDS", 0.3):
    _t0 = time.time(); _ok = REAL_FOCUS(window); _took = time.time() - _t0
check("never brought forward -> gives up after its time limit (no keys are pressed)", not _ok and _took < 1.0 and len(_tries) >= 2)

# ---------- 4.6.0: always admin, but Roblox and links run as you ----------
_started = []
with mock.patch.object(main, "RUNNING_AS_ADMIN", True),         mock.patch.object(main, "_start_with_shell_token", side_effect=lambda a, **k: _started.append(a) or 4321),         mock.patch.object(main.subprocess, "Popen", side_effect=lambda *a, **k: _started.append(("ADMIN", a))):
    _pid = main.start_as_user(["RobloxPlayerBeta.exe", "roblox://x"])
    main.send_link_to_open_roblox("RobloxPlayerBeta.exe", "roblox://y")
check("as admin: Roblox is started with your normal rights (never inherits admin)",
      _pid == 4321 and _started == [["RobloxPlayerBeta.exe", "roblox://x"], ["RobloxPlayerBeta.exe", "roblox://y"]]
      and 4321 in main.ROBLOX_LINK_HELPERS, f"{_started}")
_asked = []
with mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _asked.append(k) or None):
    main.send_link_to_open_roblox("RobloxPlayerBeta.exe", "roblox://x")
check("the link helper starts at high CPU priority from its first instruction", _asked == [{"high": True}], str(_asked))
_started.clear()
with mock.patch.object(main, "RUNNING_AS_ADMIN", True), mock.patch.object(main, "_start_with_shell_token", return_value=None),         mock.patch.object(main.subprocess, "Popen", side_effect=lambda a, **k: _started.append(a) or types.SimpleNamespace(pid=77)):
    _pid = main.start_as_user(["RobloxPlayerBeta.exe", "roblox://x"])
check("if Windows refuses, the join still happens (started directly, logged)", _pid == 77 and _started)
_opened = []
with mock.patch.object(main, "RUNNING_AS_ADMIN", True),         mock.patch.object(main, "_start_with_shell_token", side_effect=lambda a: _opened.append(a) or 1):
    os.startfile("https://example.com")
check("as admin: links open in your browser through Explorer, as you", _opened and _opened[0][0].lower().endswith("explorer.exe")
      and _opened[0][1] == "https://example.com")
check("not admin (source/tests): programs start the normal way", main.RUNNING_AS_ADMIN is False)
check("the EXE asks for admin (uac_admin in the build spec)", "uac_admin=True" in (ROOT / "builder" / "sniper.spec").read_text(encoding="utf-8"))

# ---------- 4.6.1 audit ----------
_S = main.InputShield()
_bad = 0
for _i in range(60):
    _S.hold(0.05 if _i % 3 else 1)
    if _i % 2: _S.release()
    time.sleep(0.02 if _i % 5 else 0.07)
    _bad += _S.active and _S._thread is None
_S.release(); time.sleep(0.2)
check("input shield: overlapping holds never leave a snipe unprotected, and it ends fully off", _bad == 0 and not _S.active and _S._thread is None)
with mock.patch.object(_S, "_hook_loop", side_effect=RuntimeError("boom")):
    _S.hold(1); time.sleep(0.1)
_S.release(); time.sleep(0.05)
check("input shield: a crash in the hook thread doesn't stop the next snipe from being protected", _S._thread is None)
_src = (ROOT / "main.py").read_text(encoding="utf-8")
check("the Roblox installer from Temp is started as you, never as admin",
      'start_as_user([installer_path, "--silent", "--no-launch"])' in _src)
_ran = []
with mock.patch.object(main, "RUNNING_AS_ADMIN", True),         mock.patch.object(main, "_start_with_shell_token", side_effect=lambda a, **k: _ran.append((a, k)) or ("exit", 0)):
    _ok = main.launch_uri_in_store_app("ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr", "roblox://x")
check("Store Roblox is activated as you (and its result is still checked)",
      _ok and _ran and _ran[0][1].get("wait") and _ran[0][0][0].lower().endswith(("powershell.exe", "powershell")))

check("Singularity isn't sniped when the message is about a Starfall ('would be dubs if someone pawn singu')",
      window.classify_message("https://www.roblox.com/share?code=375a67e0&type=Server fresh starfall again would be dubs if someone pawn singu")["result"] == "blacklisted"
      and window.classify_message("singularity https://www.roblox.com/share?code=375a67e0&type=Server")["result"] == "snipe")

_restarts = []
def _queue_wait(path, needle, since, timeout):
    return None if needle == "! Joining game" else time.time()  # link taken, join started, never "in" (queue)
with mock.patch.object(main, "wait_for_roblox_log", side_effect=_queue_wait),         mock.patch.object(window, "restart_and_join", side_effect=lambda e, u: _restarts.append(u)):
    window._check_fast_join(fake_log, time.time(), sys.executable, "roblox://x")
check("full server: Roblox took the link and is in the queue -> Roblox is NOT restarted", _restarts == [])

check("link on one line, keyword on the next ('...type=Server' + newline + 'Lost forest fresh') is sniped",
      window.classify_message("https://www.roblox.com/share?code=c4c251e5&type=Server\nglitch fresh")["result"] == "snipe"
      and window.classify_message("https://www.roblox.com/share?code=c4c251e5&type=Server\nglitch")["urls"]
      == ["https://www.roblox.com/share?code=c4c251e5&type=server"])

# ---------- Quick join ----------
from ui.pages.tools import QuickJoinDialog as _QJ
_joins = []
with mock.patch.object(window, "test_join", side_effect=lambda text, title="Test join": _joins.append((text, title))):
    _d = _QJ(window, window)
    _d.text.setPlainText("hey anyone in here lol")
    _none = list(_joins)
    _d.text.setPlainText("fresh lost forest https://www.roblox.com/share?code=82afab51&type=Server (use condensed)")
    _d.text.setPlainText("https://www.roblox.com/share?code=82afab51&type=Server again")
check("Quick join: text without a link does nothing; the first text with a link joins once, like a snipe",
      _none == [] and len(_joins) == 1 and _joins[0][1] == "Quick join" and "82afab51" in _joins[0][0], f"{_joins}")
check("Quick join is on Home and no longer in Settings", window.home_page.isAncestorOf(window.home_page.quick_join)
      and not window.settings_page.isAncestorOf(window.home_page.quick_join)
      and not hasattr(window, "open_test_join"))

# ---------- restart safety net (processes and launches are faked) ----------
launched_again = []
with mock.patch.object(main, "open_roblox_players", return_value=[]), \
        mock.patch.object(main.subprocess, "Popen", side_effect=lambda args, **k: launched_again.append(args)):
    REAL_ENSURE_STARTED(window, "RobloxPlayerBeta.exe", "roblox://x", wait=0.3)
check("restart: no Roblox running a few seconds later -> it is launched once more", launched_again == [["RobloxPlayerBeta.exe", "roblox://x"]])
launched_again.clear()
with mock.patch.object(main, "open_roblox_players", return_value=[object()]), \
        mock.patch.object(main.subprocess, "Popen", side_effect=lambda args, **k: launched_again.append(args)):
    REAL_ENSURE_STARTED(window, "RobloxPlayerBeta.exe", "roblox://x", wait=0.3)
check("restart: Roblox is running -> nothing launched twice", launched_again == [])

# ---------- biome check after a join: true or bait (no Roblox, no Discord: a temp log and fake posts) ----------
def _presence(biome, at=None):
    t = datetime.fromtimestamp(at or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
    return (f'{t}Z,12.5,1a2b,6 [FLog::CreatorOutput] [BloxstrapRPC] {{"command":"SetRichPresence","data":{{"state":'
            f'"Equipped _None_","smallImage":{{"hoverText":"Sol\'s RNG","assetId":1}},"largeImage":{{"hoverText":"{biome}",'
            f'"assetId":2}}}}}}\n')


_names = ["STARFALL", "SAND STORM", "LOST FOREST", "うっせぇわ", "ビバリウム", "モンストロ", "唱", "踊"]
check("biome check: the biome is read from Bloxstrap's presence line, the Japanese-named biomes too",
      [window.BIOME_LINE.search(_presence(b)).group(1) for b in _names] == _names)

_blog = Path(tempfile.mkdtemp()) / "0.1_Player_biome_last.log"
_blog.write_text(_presence("NORMAL", time.time() - 30), encoding="utf-8")  # an older line: never this join's answer
_got = []
with mock.patch.object(main, "IN_TESTS", False), mock.patch.object(main, "BIOME_RESULT_CALLBACKS", [_got.append]):
    window._watch_biome(_blog, time.time() - 1, "job-1")
    time.sleep(0.5)
    with open(_blog, "a", encoding="utf-8") as _fh:
        _fh.write(_presence("STARFALL"))
    for _ in range(50):
        if _got:
            break
        time.sleep(0.1)
check("biome check: a presence line written after the join reaches the callbacks from the watcher thread",
      len(_got) == 1 and _got[0]["biome"] == "STARFALL" and _got[0]["job"] == "job-1" and _got[0]["timeout"] is False
      and 0 <= _got[0]["after"] < 5, f"{_got}")
_got.clear()
with mock.patch.object(main, "IN_TESTS", False), mock.patch.object(main, "BIOME_RESULT_CALLBACKS", [_got.append]), \
        mock.patch.object(window, "BIOME_LINE_SECONDS", 0.6):
    window._watch_biome(_blog, time.time(), "job-2")
    for _ in range(40):
        if _got:
            break
        time.sleep(0.1)
check("biome check: no presence line in time -> biome None, timeout True",
      _got == [{"biome": None, "after": None, "job": "job-2", "timeout": True}], f"{_got}")

_kwfile = Path(tempfile.mkdtemp()) / "keywords.json"
_kwd = main.default_keywords_data()
_kwd["keywords"]["Starfall"] = ["starfall", "star fall"]
_kwfile.write_text(json.dumps(_kwd), encoding="utf-8")
_m = main.KeywordMatcher(_kwfile)
_m.update_categories({"glitchsniping": True, "jestersniping": True, "rinsniping": True, "customcat_Starfall": True,
                      "customcat_Lost_Forest": True})
_cases = {("Starfall", "STARFALL"): ("true", "Starfall"), ("Lost Forest", "LOST FOREST"): ("true", "Lost Forest"),
          ("Glitched", "NORMAL"): ("bait", "NORMAL"), ("Glitched", "STARFALL"): ("bait", "Starfall"),
          ("Glitched", "RAINY"): ("bait", "RAINY"), ("Glitched", "うっせぇわ"): ("bait", "うっせぇわ"),
          ("Jester", "NORMAL"): ("unknown", "NORMAL"), (None, "唱"): ("unknown", "唱"), ("Glitched", None): ("unknown", None)}
_wrong = {k: main.biome_verdict(_m, *k) for k, want in _cases.items() if main.biome_verdict(_m, *k) != want}
check("biome check: true / bait / unknown (merchants, no keyword, no line); Roblox's text matched like Discord messages",
      not _wrong, f"{_wrong}")
check("biome check: Rin is a merchant, not a biome -> unknown, never true or bait",
      "Rin" in main.NOT_BIOME_CATEGORIES and main.biome_verdict(_m, "Rin", "NORMAL") == ("unknown", "NORMAL")
      and main.biome_verdict(_m, "Rin", "RIN")[0] == "unknown")

_calls = []
with mock.patch.object(window, "_watch_biome", side_effect=lambda *a: _calls.append(a)), \
        mock.patch.object(window, "_current_job_id", return_value="job-t"):
    window._start_biome_check(Path("x.log"), 100.0, None, {"detected": 99.0})  # Quick join / Test join / fresh start
    window._start_biome_check(Path("x.log"), 100.0, None, {"detected": 99.0, "received": 99.5})  # fast join: has its own
check("biome check: a join without the fast join's watcher gets one, a fast join's isn't doubled; Home says Checking",
      _calls == [(Path("x.log"), 100.0, "job-t")] and window._biome_status == ("Checking the biome…", "info"), f"{_calls}")

main.SNIPE_HISTORY.clear()
_info = main.remember_snipe("9101", "Glitched", "glitch", None, 333, "poster")
_info.update(server_id="job-9", bot_message_id=555, joined=True)
window._biome_join = {"job": "job-9", "info": _info}
_notes, _cards = [], []
with mock.patch.object(window, "_current_job_id", return_value="job-9"), mock.patch.object(window, "keyword_matcher", _m), \
        mock.patch.object(window.notifier, "notify", side_effect=lambda *a, **k: _cards.append(a)), \
        mock.patch.object(main.SNIPE_BOT, "note_biome_check", side_effect=lambda pid, line: _notes.append((pid, line))):
    window._on_biome_result({"biome": "GLITCHED", "after": 9.0, "job": "job-old", "timeout": False})  # left that server
    _stale = (list(_cards), list(_notes))  # looked at before the next (good) result adds its own
    window._on_biome_result({"biome": "NORMAL", "after": 12.3, "job": "job-9", "timeout": False})
check("biome check: a result for a server you already left is dropped", _stale == ([], []), f"{_stale}")
check("biome check: bait -> notification, Home line, History entry and the snipe post edit",
      _cards == [("error", "Glitched is not in the server", "BAIT")]
      and window._biome_status == ("BAIT - Glitched is not in the server (12.3 s after joining)", "error")
      and _info["biome_check"] == {"biome": "NORMAL", "verdict": "bait", "after": 12.3}
      and _notes == [(555, "Checked in game: NORMAL (bait)")], f"{_cards} {window._biome_status} {_notes}")
window.home_page.refresh()
check("Home's Recent snipes has no biome check line above the snipes", not hasattr(window.home_page, "biome_check"))
from ui.pages.history import biome_check_text as _biome_check_text
_saved = {i["message_id"]: i for i in json.loads(main.SNIPE_HISTORY_FILE.read_text(encoding="utf-8"))}
window.history_page.refresh(force=True)
window.history_page.table.selectRow(0); pump(0.1)
check("History stores the biome check and shows it in the detail; entries without one stay as they were",
      _saved["9101"]["biome_check"] == {"biome": "NORMAL", "verdict": "bait", "after": 12.3}
      and "in game: NORMAL (bait)" in window.history_page.d_sub.text()
      and _biome_check_text(None) == "", window.history_page.d_sub.text())

window._biome_join = {"job": "job-q", "info": None}  # Quick join: no snipe, no keyword
_cards.clear(); _notes.clear()
with mock.patch.object(window, "_current_job_id", return_value="job-q"), mock.patch.object(window, "keyword_matcher", _m), \
        mock.patch.object(window.notifier, "notify", side_effect=lambda *a, **k: _cards.append(a)), \
        mock.patch.object(main.SNIPE_BOT, "note_biome_check", side_effect=lambda pid, line: _notes.append((pid, line))):
    window._on_biome_result({"biome": "STARFALL", "after": 7.5, "job": "job-q", "timeout": False})
    window._on_biome_result({"biome": None, "after": None, "job": "job-q", "timeout": True})
check("biome check: Quick join shows the biome that is there; no line -> says so; no post is edited",
      [c[:2] for c in _cards] == [("status", "Biome in the server: Starfall"),
                                  ("status", "Biome check: no answer from Roblox in 180 s")]
      and _cards[1][2] == "Roblox never showed the biome" and not _notes, f"{_cards}")

_kwcalls = []
with mock.patch.object(window, "_current_job_id", return_value="job-q"), mock.patch.object(window, "keyword_matcher", _m), \
        mock.patch.object(window.notifier, "notify", side_effect=lambda *a, **k: _kwcalls.append(k)), \
        mock.patch.object(main, "notification_sound") as _snd, \
        mock.patch.dict(main.CONFIG_DATA, {"snipe_sound": True}):
    window._on_biome_result({"biome": "STARFALL", "after": 7.5, "job": "job-q", "timeout": False})
check("biome check card: no sound even with Sound on Snipe on, and up longer than the longest Show for (10 s)",
      _kwcalls and _kwcalls[0].get("sound") is False and _kwcalls[0].get("duration", 0) > 10 and not _snd.called, f"{_kwcalls}")

# ---------- the joining card: Joining <biome>... from the link hand-off until the join, Roblox closing or Stop ----------
_jcalls = []


def _jrec(name):
    return lambda *a, **k: _jcalls.append((name, a, k))


def _jwait(cond, secs=3.0):
    end = time.time() + secs
    while time.time() < end and not cond():
        pump(0.05)
    return cond()


def _jpatches(players, joined_at=None):
    return (mock.patch.object(main, "IN_TESTS", False),  # the watch thread runs (it never does in test mode)
            mock.patch.object(main, "open_roblox_players", return_value=players),
            mock.patch.object(main, "roblox_log_state", return_value={"joined_at": joined_at}),
            mock.patch.object(window, "JOINING_QUEUE_SECONDS", 0.3), mock.patch.object(window, "JOINING_CHECK_SECONDS", 0.05),
            mock.patch.object(window.notifier, "finish", side_effect=_jrec("finish")),
            mock.patch.object(window.notifier, "dismiss", side_effect=_jrec("dismiss")))


_jwas = main.sniper_active
main.sniper_active = True
with contextlib.ExitStack() as _js:
    [_js.enter_context(p) for p in _jpatches([FakeProc("RobloxPlayerBeta.exe")])]
    _jtrace = {"detected": time.time(), "card": ("snipe:501", "Glitched")}
    window._start_joining_card(_jtrace, Path("x.log"), time.time())
    _jshown = list(_jcalls)
    _jqueued = _jwait(lambda: any(c[0] == "finish" and "possibly in a queue" in c[1][3] and c[2].get("sticky")
                                  for c in _jcalls))
    _jearly = [c for c in _jcalls if c[0] == "dismiss"]
    window.stop_sniping()
    _jwait(lambda: any(c[0] == "dismiss" for c in _jcalls))
    pump(0.2)
check("joining card: a snipe's hand-off turns its card into 'Joining Glitched…' (kept up), taken once",
      _jshown == [("finish", ("snipe:501", "snipe", "Joining Glitched…", "Link sent to Roblox"), {"sticky": True})]
      and "card" not in _jtrace, f"{_jshown}")
check("joining card: no join request after the threshold -> 'possibly in a queue' wording, still kept up",
      _jqueued and not _jearly, f"{_jcalls}")
check("joining card: Stop sniping removes it (once)",
      [c for c in _jcalls if c[0] == "dismiss"] == [("dismiss", ("snipe:501",), {})], f"{_jcalls}")

_jcalls.clear()
main.sniper_active = True
with contextlib.ExitStack() as _js:
    [_js.enter_context(p) for p in _jpatches([])]  # Roblox is gone
    window._start_joining_card({"detected": time.time(), "card": ("snipe:502", "Glitched")}, Path("x.log"), time.time())
    _jgone = _jwait(lambda: ("dismiss", ("snipe:502",), {}) in _jcalls)
check("joining card: removed when Roblox's process is gone", _jgone, f"{_jcalls}")

_jcalls.clear()
with contextlib.ExitStack() as _js:
    [_js.enter_context(p) for p in _jpatches([FakeProc("RobloxPlayerBeta.exe")], joined_at=time.time() + 1)]
    window._start_joining_card({"detected": time.time(), "card": ("snipe:503", "Glitched")}, Path("x.log"), time.time())
    _jdone = _jwait(lambda: window._joining["done"])
check("joining card: the join request ends the watch and leaves the card to the join result (not removed)",
      _jdone and [c[0] for c in _jcalls] == ["finish"], f"{_jcalls}")

_jcalls.clear()
with contextlib.ExitStack() as _js:
    [_js.enter_context(p) for p in _jpatches([FakeProc("RobloxPlayerBeta.exe")])]
    _js.enter_context(mock.patch.object(window, "launch_game",  # stands in for the hand-off ("sent the link")
                                        side_effect=lambda u: window._start_joining_card(window._join_trace, Path("x.log"), time.time())))
    _js.enter_context(mock.patch.object(window, "_watch_join"))
    _js.enter_context(mock.patch.object(window.notifier, "notify"))
    window.test_join(LINK, title="Quick join"); pump(0.5)
check("joining card: not shown for Quick join / Test join (no snipe card in their trace)", not _jcalls, f"{_jcalls}")
main.sniper_active = _jwas


class _BiomePost:
    def __init__(self):
        self.embeds, self.edits = [main.disnake.Embed.from_dict(main.build_snipe_embed("Glitched", "glitch", "https://x"))], []

    async def edit(self, **kw):
        self.edits.append(kw)
        self.embeds = [kw["embed"]]


_post = _BiomePost()
_bot = main.SnipeBot()
_bot.channel_id = 1
_bot.client = types.SimpleNamespace(get_channel=lambda cid: types.SimpleNamespace(
    fetch_message=lambda mid: asyncio.sleep(0, result=_post)))
asyncio.run(_bot._add_check_line(4242, "Checked in game: NORMAL (bait)"))
asyncio.run(_bot._add_check_line(4242, "Checked in game: GLITCHED (true)"))  # e.g. another user's app: replaces it
_desc = _post.embeds[0].to_dict()["description"]
check("snipe post: the check is added to the post itself (only the card is edited), a newer check replaces the old",
      len(_post.edits) == 2 and all(set(e) == {"embed"} for e in _post.edits) and _desc.startswith("### ")
      and _desc.endswith("\nChecked in game: GLITCHED (true)") and "NORMAL" not in _desc, _desc)
_post.attachments = [types.SimpleNamespace(filename="biome.png")]
_post.embeds = [main.disnake.Embed.from_dict(dict(main.build_snipe_embed("Hell", "hell", "https://x"),
                                                   thumbnail={"url": "https://cdn.discordapp.com/attachments/1/2/biome.png?ex=1"}))]
asyncio.run(_bot._add_check_line(4242, "Checked in game: HELL (true)"))
check("snipe post edit keeps the icon as the card's thumbnail (no big copy above the card)",
      _post.edits[-1]["embed"].to_dict()["thumbnail"]["url"] == "attachment://biome.png")


class _Gone(main.disnake.NotFound):
    def __init__(self):  # no HTTP response to build it from
        Exception.__init__(self, "Unknown Message")


async def _deleted(mid):
    raise _Gone()
_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True).start()
_bot.loop = _loop
_bot.client = types.SimpleNamespace(is_ready=lambda: True,
                                    get_channel=lambda cid: types.SimpleNamespace(fetch_message=_deleted))
with self_logs() as _lines:
    try:
        _bot.note_biome_check(4242, "Checked in game: NORMAL (bait)").result(3)
    except Exception:
        pass
    time.sleep(0.2)  # the done callback runs on the bot's loop
_loop.call_soon_threadsafe(_loop.stop)
check("snipe post deleted: one log line, nothing else posted",
      [l for l in _lines if "biome check" in l] == ["Snipe bot couldn't add the biome check to snipe post 4242 (the post was deleted)"],
      f"{_lines}")
window._biome_status = window._biome_join = None
main.SNIPE_HISTORY.clear(); main.save_snipe_history()

# ---------- report ----------
window._really_quit = True  # skip the ask-once close question
window.close()
# ---------- faster snipes: login link check (the second Roblox was removed in 4.13.0: it was slower) ----------
_src_main = (ROOT / "main.py").read_text(encoding="utf-8")
check("faster snipes: login check on for new installs, no second Roblox any more",
      '"roblox_login_links": True,' in _src_main and "second_roblox_join" not in _src_main
      and not hasattr(window, "second_roblox_cb"))
check("faster snipes: the login check switch is on the Settings page",
      window.roblox_login_links_cb.isChecked() == main.CONFIG_DATA.get("roblox_login_links", True))
_old = Path(tempfile.mkdtemp()) / "Local"
(_old / "da-biome-sniffer" / "second-roblox" / "version-x").mkdir(parents=True)
_running = [types.SimpleNamespace(info={"exe": str(_old / "da-biome-sniffer" / "second-roblox" / "version-x" / "RobloxPlayerBeta.exe")})]
with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(_old)}), mock.patch.object(main.psutil, "process_iter", return_value=_running):
    main.remove_second_roblox_folder()
check("old second-Roblox folder kept while a Roblox still runs from it", (_old / "da-biome-sniffer" / "second-roblox").exists())
with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(_old)}), mock.patch.object(main.psutil, "process_iter", return_value=[]):
    main.remove_second_roblox_folder()
check("old second-Roblox folder removed once nothing runs from it", not (_old / "da-biome-sniffer" / "second-roblox").exists())
window._link_lookup = types.SimpleNamespace(uri_now=lambda: "roblox://experiences/start?placeId=1&linkCode=2",
                                            started=time.time(), done=threading.Event(), status=lambda: "Valid")
check("link check answered in time: the direct server link is sent", window._fast_uri("roblox://x").startswith(
    "roblox://experiences/start"))
window._link_lookup = types.SimpleNamespace(uri_now=lambda: None, started=time.time(), done=threading.Event(),
                                            status=lambda: None)
check("no answer yet: the share link is sent at once (never waits)", window._fast_uri("roblox://x") == "roblox://x")
window._link_lookup = None


class _RobloxProc:
    def __init__(self, pid, age):
        self.pid, self._age = pid, age

    def create_time(self):
        return time.time() - self._age


check("a Roblox open 15 s takes links even before Roblox 0.750 logs its old ready line",
      main.roblox_open_for(_RobloxProc(1, 20), 15) and not main.roblox_open_for(_RobloxProc(1, 5), 15)
      and not main.roblox_open_for(object(), 15))

main.splash("Loading your settings\u2026")
check("opening splash: shown with its status line (no PyInstaller tk splash)", main.SPLASH is not None
      and main.SPLASH.text == "Loading your settings\u2026" and "Splash(" not in (ROOT / "builder" / "sniper.spec").read_text())
main.splash("Preparing your pages\u2026", 0.65)
main.splash("Back", 0.2)
check("opening splash: the progress track only moves forward", abs(main.SPLASH.progress - 0.65) < 1e-9)
main.splash()
check("opening splash: closes when the window is ready", main.SPLASH is None)

_saved_lock = main.APP_LOCK
_saved_lock_name, main.APP_LOCK_NAME = main.APP_LOCK_NAME, f"Local\\dbs-test-app-{os.getpid()}"  # not the real app's
check("one copy only: the first copy takes the app lock", main.another_copy_running() is False)
_first = main.APP_LOCK
check("one copy only: a second copy sees the first one", main.another_copy_running() is True)
ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(main.APP_LOCK)); ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_first))
main.APP_LOCK, main.APP_LOCK_NAME = _saved_lock, _saved_lock_name
with mock.patch.object(main, "send_to_existing_instance", side_effect=[False, False, True]) as _send, \
        mock.patch.object(main.time, "sleep"):
    check("a second copy keeps knocking until the first copy (still loading) answers",
          main.hand_over_to_running_copy([]) and _send.call_count == 3)
_src = (ROOT / "main.py").read_text(encoding="utf-8")
check("Restart now waits for the old copy to close (it holds the one-copy lock)",
      '"--after-restart", str(os.getpid())' in _src)

# ---------- Microsoft Store Roblox logs ----------
_web_dir, _store_dir = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
(_web_dir / "0.700_20261210T010000Z_Player_AAA_last.log").write_text("old", encoding="utf-8")
time.sleep(0.05)
(_store_dir / "0.700_20261210T020000Z_Player_BBB_last.log").write_text("new", encoding="utf-8")
with mock.patch.object(main, "ROBLOX_LOG_DIRS", (_web_dir, _store_dir)):
    _found = main.latest_roblox_log()
check("join watching reads the Microsoft Store Roblox's own log folder too",
      _found is not None and _found.name.startswith("0.700_20261210T020000Z"), str(_found))
check("plural counts: 1 server, 2 biomes", main.plural(1, "server") == "1 server" and main.plural(2, "biome") == "2 biomes")

# ---------- retired default server ----------
_saved_servers = main.SERVERS_FILE.read_text(encoding="utf-8")
main.SERVERS_FILE.write_text(json.dumps([{"id": "1186570213077041233", "name": "maincord", "enabled": True, "channels": []},
                                         {"id": "1369649706468376707", "name": "kaday", "enabled": False, "channels": []}]),
                             encoding="utf-8")
window.load_servers()
_ids = [x["id"] for x in json.loads(main.SERVERS_FILE.read_text(encoding="utf-8"))]
check("kaday (off) is removed; maincord stays", _ids == ["1186570213077041233"], str(_ids))
main.SERVERS_FILE.write_text(json.dumps([{"id": "1369649706468376707", "name": "kaday", "enabled": True, "channels": []}]),
                             encoding="utf-8")
window.load_servers()
check("kaday you switched on yourself stays", len(json.loads(main.SERVERS_FILE.read_text(encoding="utf-8"))) == 1)
main.SERVERS_FILE.write_text(_saved_servers, encoding="utf-8")
window.load_servers()
check("shipped defaults: only maincord", [x["name"] for x in json.loads((ROOT / "assets" / "defaults" / "servers.json").read_text(encoding="utf-8"))] == ["maincord"])

# ---------- logs for bug reports ----------
import zipfile
_logs_texts = [b.text() for b in window.settings_page.findChildren(main.DSButton)]
check("Logs is watch-only (no Export there): sending logs is Diagnostics -> Export bug report",
      "Export" not in _logs_texts and "Clear view" in _logs_texts and "Export bug report\u2026" in _logs_texts)
_fake_log = main.LOGS_DIR / "01-01-2099 00-00-00.log"
_fake_log.write_text("Launching game with URI: roblox://navigation/share_links?code=abc123def&type=Server\n"
                     "x privateServerLinkCode=987654 token " + "A" * 24 + "." + "B" * 6 + "." + "C" * 27 + "\n",
                     encoding="utf-8")
_zip = Path(tempfile.mkdtemp()) / "report.zip"
_rdir = Path(tempfile.mkdtemp())
(_rdir / "0.750_x_Player_1_last.log").write_text("2026-12-12T23:01:54Z receiving deeplink\n2026-12-12T23:01:54Z userid 123 secret\n"
                                                 "2026-12-12T23:02:00Z ! Joining game 'j' place 1 at 1.2.3.4\n", encoding="utf-8")
main.SNIPE_HISTORY["bug1"] = {"message_id": "bug1", "category": "Hell", "content": "private text", "author_username": "who",
                              "detected_at": datetime.now().astimezone(), "biome_check": {"verdict": "true"}}
with mock.patch.object(main, "ROBLOX_LOGS_DIR", _rdir):
    window.write_bug_report(str(_zip))
main.SNIPE_HISTORY.pop("bug1")
with zipfile.ZipFile(_zip) as _z:
    _names = _z.namelist()
    _body = _z.read(f"logs/{_fake_log.name}").decode("utf-8")
    _rbody = _z.read("roblox/0.750_x_Player_1_last.log").decode("utf-8")
    _snipes = _z.read("recent_snipes.json").decode("utf-8")
check("bug report: Roblox's join/leave lines only, and recent snipes without who posted them or what they said",
      "receiving deeplink" in _rbody and "Joining game" in _rbody and "secret" not in _rbody
      and '"Hell"' in _snipes and "private text" not in _snipes and '"who"' not in _snipes, _rbody + _snipes)
check("bug report: one zip with the diagnostics and recent logs",
      "diagnostics.txt" in _names and f"logs/{_fake_log.name}" in _names, str(_names))
check("bug report: link codes and tokens are removed",
      "abc123def" not in _body and "987654" not in _body and "A" * 24 not in _body and "code=<hidden>" in _body, _body)
_fake_log.unlink()
with mock.patch.object(main, "measure_clock_offset", return_value=-2.2), \
        mock.patch.object(main, "running_roblox_tools", return_value=["Potassium.exe"]), \
        self_logs() as _lines:
    window.log_environment()
check("every log starts with the environment summary (version, Windows, clock, Roblox, tools, settings)",
      any("Environment (for bug reports)" in l and "Clock: this PC is -2.2 s" in l and "Potassium.exe" in l
          and "Settings: " in l and '"token"' not in l for l in _lines), str(_lines)[:300])
with self_logs() as _lines:
    main.log_snipe_summary({"category": "Glitched", "keyword": "glitch", "message_id": str(1 << 40),
                            "jump_url": "https://discord.com/channels/111/222/333",
                            "join_uri": "roblox://navigation/share_links?code=ff&type=Server"},
                           {"left": 101.0, "received": 103.0, "ways": ["checked link"]}, 100.0, 104.5)
check("each snipe gets one summary line: biome, keyword, server, link type, steps, result (no link code)",
      any("Snipe summary: Glitched" in l and "server 111 channel 222" in l and "share link" in l
          and "received 3.00 s" in l and "JOIN REQUEST in 4.50 s" in l and "code=ff" not in l for l in _lines), str(_lines))

# ---------- updates when the app opens ----------
check("update on open: never runs from source (only the EXE updates itself)", main.update_on_open() is False)
check("from source there's no update check (the loading card shows at once)", main.start_update_check() is None)
import threading as _th
def _fake_check(update=None, done=True, age=0.0):
    ev = _th.Event()
    if done:
        ev.set()
    return {"done": ev, "update": update, "at": time.monotonic() - age}
_cards = []
with mock.patch.object(main, "splash", side_effect=lambda *a, **k: _cards.append(a[0] if a else None)):
    check("no update found: the loading card shows (its first card), nothing else",
          main.update_on_open(_fake_check()) is False and _cards == ["Starting\u2026"])
    _cards.clear()
    with mock.patch.object(main.app_updates, "OPEN_CHECK_TIMEOUT", 0.1):
        main.update_on_open(_fake_check(done=False, age=5))
    check("a slow check (over a second) shows the loading card meanwhile, so the app never looks frozen",
          _cards[:1] == ["Checking for updates\u2026"], str(_cards))
check("update on open is a setting, on by default", '"auto_update": True,' in (ROOT / "main.py").read_text(encoding="utf-8")
      and window.auto_update_cb.isChecked() == bool(main.CONFIG_DATA.get("auto_update", True)))
_upd = Path(tempfile.mkdtemp())
_new, _old, _other = _upd / "TERVA V9.9.9.exe", _upd / "TERVA V4.9.0.exe", _upd / "notes.exe"
for _f in (_new, _old, _other):
    _f.write_text("x")
_argv = sys.argv[:]
with mock.patch.object(main.sys, "executable", str(_new)), mock.patch.object(main.psutil, "Process"):
    sys.argv[:] = ["app", "--after-update", "123", str(_old), "--minimized"]
    main.finish_update_from_argv()
    _left = sys.argv[:]
    sys.argv[:] = ["app", "--after-update", "123", str(_other)]
    main.finish_update_from_argv()
sys.argv[:] = _argv
check("after an update the old version's EXE is deleted and its arguments are removed",
      not _old.exists() and _new.exists() and _left == ["app", "--minimized"], str(_left))
check("after an update nothing else is ever deleted (only 'TERVA V*.exe' in the app's folder)", _other.exists())
main.UPDATED_FROM.clear()

# ---------- extras: fix Roblox links, join details, what's new ----------
_player = ("C:/fake/Roblox/Versions/version-1/RobloxPlayerBeta.exe", "version-1")
with mock.patch.object(main, "newest_installed_player", return_value=_player),         mock.patch.object(main.platform, "system", return_value="Windows"):
    with mock.patch.object(main, "roblox_link_command", return_value='"C:/gone/Froststrap.exe" --player "%1"'):
        check("Roblox links pointing to a removed program are found broken", main.roblox_links_broken())
    with mock.patch.object(main, "roblox_link_command", return_value=f'"{sys.executable}" %1'):
        check("Roblox links pointing to a program that exists are fine", not main.roblox_links_broken())
    _writes = []
    with mock.patch.object(main.winreg, "CreateKey", mock.MagicMock()),             mock.patch.object(main.winreg, "SetValueEx", lambda k, name, r, t, v: _writes.append((name, v))):
        with mock.patch.object(main, "roblox_link_command", return_value='"C:/gone/Froststrap.exe" --player "%1"'):
            check("Fix Roblox links points roblox:// and roblox-player: at the newest Roblox Player",
                  main.fix_roblox_links() and _writes.count(("", f'"{_player[0]}" %1')) == 2, str(_writes))
        _writes.clear()
        with mock.patch.object(main, "roblox_link_command", return_value=f'"{sys.executable}" -player "%1"'):
            check("Fix Roblox links leaves links that open an installed launcher (Froststrap) alone",
                  main.fix_roblox_links() and not _writes, str(_writes))
with mock.patch.object(main, "newest_installed_player", return_value=None),         mock.patch.object(main.platform, "system", return_value="Windows"),         mock.patch.object(main, "roblox_link_command", return_value=f'"{sys.executable}" -player "%1"'):
    check("Fix Roblox links succeeds for Froststrap-only installs whose links work", main.fix_roblox_links())
_froot = Path(tempfile.mkdtemp())
(_froot / "AppData/Roaming/Froststrap/Versions/version-f").mkdir(parents=True)
(_froot / "AppData/Roaming/Froststrap/Versions/version-f/RobloxPlayerBeta.exe").write_bytes(b"")
with mock.patch.object(main.os.path, "expanduser", lambda p: p.replace("~", str(_froot))):
    check("Froststrap's own Roblox copy counts as an installed Roblox Player",
          (main.newest_installed_player() or ("", ""))[1] == "version-f", str(main.newest_installed_player()))
check("Diagnostics' setup checklist has a Roblox links item with a Fix button",
      any(c["name"] == "Roblox links" and c["fix_text"] == "Fix" for c in window.setup_checklist()))
with mock.patch.object(main, "roblox_links_broken", return_value=True):
    check("Home's setup card asks to fix broken Roblox links",
          any(x["name"] == "Roblox links" and not x["ok"] and x["fix_text"] == "Fix"
              for x in window.setup_steps(fresh=True)))

window._join_trace = {"detected": time.time()}
window._note_join_way("left while the link was on its way")
window._note_join_way("checked link")
window._note_join_way("checked link")
check("a snipe card says how the join was sped up, once each",
      window._join_trace["ways"] == ["left while the link was on its way", "checked link"], str(window._join_trace))

import tempfile as _tf
_SAMPLE_NOTES = "\n".join(["# TERVA 4.14.0", "## Changed", "- newest", "## Also includes 4.13.1",
    "- note 4.13.1", "## After updating", "- re-add keys", "## Also includes 4.13.0", "- note 4.13.0",
    "## Also includes 4.12.0", "- a", "## Also includes 4.11.0", "- b", "## Also includes 4.10.1", "- c",
    "## Also includes 4.10.0", "- d", "## Also includes 4.9.4", "- Faster snipes", "## Also includes 4.9.1",
    "- Initializing", "## Also includes 4.8.1", "- old"])
_notes_file = os.path.join(_tf.mkdtemp(), "RELEASE_NOTES.md")
open(_notes_file, "w", encoding="utf-8").write(_SAMPLE_NOTES)  # the real file only holds the newest version
with mock.patch.object(main, "resource_path", lambda n, _r=main.resource_path: _notes_file if n == "RELEASE_NOTES.md" else _r(n)):
    _since = main.whats_new_markdown(since="4.10.1")
    check("What's new after an update lists only the versions since the one you had",
          "# 4.12.0" in _since and "# 4.11.0" in _since and "# 4.10.1" not in _since and "# 4.10.0" not in _since and "# 4.9.4" not in _since, _since[:80])
    check("What's new from an older version lists everything since then",
          "# 4.10.0" in main.whats_new_markdown(since="4.9.4") and "# 4.9.4" not in main.whats_new_markdown(since="4.9.4"))
    check("What's new: the After updating steps show once, only under the version that needs them",
          main.whats_new_markdown(since="4.13.0").count("## After updating") == 1
          and "## After updating" not in main.whats_new_markdown(since="4.13.1")
          and "## After updating" not in main.whats_new_markdown(since="4.14.0"))
    _sample_all = main.whats_new_markdown()
check("What's new covers everything since 4.9.0 but not older versions",
      _sample_all.startswith("## ") and "Also includes" not in _sample_all and "# TERVA" not in _sample_all
      and "# 4.9.4" in _sample_all and "# 4.9.1" in _sample_all and "Faster snipes" in _sample_all
      and "4.8.1" not in _sample_all and "Initializing" in _sample_all, _sample_all[:80])
from ui.pages import home as _home
_sr = _home.SnipeRow()
_sr.set({"time": "12:01", "biome": "Glitched", "poster": "someone", "joined": True})
_sr.resize(700, 40); _sr.show(); pump(0.1)
check("recent snipe row shows the biome name next to its light", _sr.biome.width() >= _sr.biome.sizeHint().width(),
      f"{_sr.biome.width()}")
_sr.close()
_Ls = [main.DS._to_oklab(main.DS.glow_color(c))[0] for c in
       ((0, 0, 255), (255, 255, 0), (0, 255, 0), (128, 0, 255), (0, 0, 0), (255, 255, 255), (64, 214, 196))]
check("every light but red glows equally bright (red is kept vivid and a touch dimmer)", max(_Ls) - min(_Ls) < 0.01, f"{min(_Ls):.3f}-{max(_Ls):.3f}")
check("no 'voice will NOT be supported' warning from the snipe bot library",
      not main.disnake.VoiceClient.warn_dave and not main.disnake.VoiceClient.warn_nacl)
_kpg = window.keywords_page
_dot = next(r.dot for r in (_kpg.list.itemWidget(_kpg.list.item(i)) for i in range(_kpg.list.count())) if r and r.dot)
_tip = main.GlassTooltip.instance()
_tip.show_text(_dot.mapToGlobal(_dot.rect().center()), _dot.toolTip(), _dot); pump(0.05)
check("a small control's tooltip is centred under it, on one line",
      abs(_tip.geometry().center().x() - _dot.mapToGlobal(_dot.rect().center()).x()) <= 1
      and _tip.label.height() < _tip.label.fontMetrics().height() * 1.8, f"{_tip.geometry()}")
_tip.hide()
_started, _store = [], []
_orig = (main.start_as_user, main.launch_uri_in_store_app, getattr(window, "selected_override_version", None),
         main.CONFIG_DATA.get("override_protocol_enabled"))
main.start_as_user = lambda args, *a, **k: _started.append(list(args))
main.launch_uri_in_store_app = lambda fam, uri: _store.append((fam, uri)) or True
main.CONFIG_DATA["override_protocol_enabled"] = True
window.selected_override_version = {"path": sys.executable, "type": "bootstrapper"}
window.open_roblox()
window.selected_override_version = {"path": sys.executable, "type": "player"}
window.open_roblox()
window.selected_override_version = {"path": "ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr", "type": "store"}
window.open_roblox(); pump(0.3)
check("Open Roblox opens the version you chose (bootstrapper with -player, Player, Store app)",
      _started == [[sys.executable, "-player"], [sys.executable]] and _store == [("ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr", "roblox://")],
      f"{_started} {_store}")
main.start_as_user, main.launch_uri_in_store_app, window.selected_override_version = _orig[:3]
main.CONFIG_DATA["override_protocol_enabled"] = _orig[3]
_hp = window.home_page
_order = [b.text() for b in sorted((_hp.quick_join, _hp.test_msg, _hp.open_roblox), key=lambda b: b.x())]
check("Home buttons: Quick join, Test a message, Open Roblox", _order == ["Quick join", "Test a message", "Open Roblox"], f"{_order}")
_kb = window.keywords_page
check("Keywords has Quick join left of Test a message", _kb.quick_join_btn.isVisibleTo(_kb) and _kb.quick_join_btn.x() < _kb.tester_btn.x())
check("no 'Install Roblox' step on the setup card (everyone has Roblox)",
      "Roblox" not in [x["name"] for x in window.setup_steps(fresh=True)]
      and "Roblox" in [x["name"] for x in window.setup_checklist()])
_saved = {k: main.CONFIG_DATA.get(k) for k in ("override_protocol_enabled", "override_protocol_path",
                                                "override_protocol_type", "roblox_version_picked")}
main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=sys.executable,
                        override_protocol_type="legacy", roblox_version_picked=False)
_step = next(x for x in window.setup_steps(fresh=True) if x["name"] == "Roblox version")
check("a Roblox version saved automatically still shows the setup step (you can pick one)",
      not _step["ok"] and _step["detail"].startswith("Now picked for you"), _step["detail"])
main.CONFIG_DATA["roblox_version_picked"] = True
check("once you pick a Roblox version yourself, the step is done",
      next(x for x in window.setup_steps(fresh=True) if x["name"] == "Roblox version")["ok"])
window.selected_override_version = None
window.restore_override_version()
check("Settings shows the saved Roblox version from the start (not only after Start sniping)",
      window.selected_override_version and window.override_version_label.text() != "No version selected")
main.CONFIG_DATA.update(_saved)
check("Keywords motion: 60 fps, paused when the app isn't in use", window.keywords_page._motion_timer.interval() == 16)
_row = _mkrow(); _row.hovered = True
_kw.advance_row(_row, 0.016, 0.016)
check("hover: the star spins at full speed at once (no wind-up)", _row.speed == _kw.HOVER_SPIN)
_kpm = window.keywords_page
_kpm._anim_time = 5.0
_kpm._move_art()
check("Keywords motion doesn't run while another app is in front", not window.isActiveWindow() and _kpm._anim_time == 5.0)
check("action buttons in a row are the same width (Home and Keywords)",
      len({b.minimumWidth() for b in (_hp.quick_join, _hp.test_msg, _hp.open_roblox)}) == 1
      and _kb.quick_join_btn.minimumWidth() == _kb.tester_btn.minimumWidth())
_sec, _pri = main._components.button_css("secondary"), main._components.button_css("primary")
check("buttons are frosted glass: see-through fills, the main action only a little",
      "background: rgba(" in _sec and "background: rgba(" in _pri and ", 205)" in _pri
      and "border-top" not in _pri and "border-top" in _sec)  # clear ones: a light top edge; main ones: none
check("History's biome lights are the same size as Home's recent snipes",
      window.history_page.table.iconSize().width() == main.DS.px(14) == _home.BiomeLight().width())
def _coloured(curve):
    _img = _kw.nebula(_kw.biome_palette(None, main.DS.default_biome_color("Jester")), 3, curve=curve)[0]
    return sum(_img.pixelColor(x, y).alpha() > 120 for x in range(96) for y in range(16))
check("Jester, Cyberspace, Void Coin, Radiant Forest and Star Fall rows show their other colours more often",
      {"Jester", "Cyberspace", "Void Coin", "Radiant Forest", "Star Fall"} <= main.DS.BIOME_MORE_COLOUR
      and _coloured(0.85) > _coloured(1.5) * 1.3)
_r = main.DS.even_glow((235, 72, 72), main.DS.GLOW_LIGHTNESS[0]); _r2 = main.DS.even_glow((235, 72, 72), main.DS.GLOW_LIGHTNESS[1])
check("red lights stay bright red (not faded to pink) on both themes",
      all(c[0] > 190 and c[1] < 100 and c[2] < 100 for c in (_r, _r2)))
from PyQt6.QtGui import QColor as _QCx
check("Radiant Forest's row uses its icon's black, blue and pink",
      [round(_QCx(*c).hsvHueF(), 1) for c in main.DS.BIOME_PALETTES["Radiant Forest"][1:]][0] > 0.6
      and _QCx(*main.DS.BIOME_PALETTES["Radiant Forest"][0]).valueF() < 0.15
      and 0.8 < _QCx(*main.DS.BIOME_PALETTES["Radiant Forest"][-1]).hsvHueF() < 0.95)
with mock.patch.dict(main.os.environ, {"_MEIPASS2": "x", "_PYI_APPLICATION_HOME_DIR": "y"}):
    _env = main.fresh_app_env()
check("Restart now / update start the new copy fresh (keeps its theme and certificates)",
      _env.get("PYINSTALLER_RESET_ENVIRONMENT") == "1" and not any(k.startswith(("_MEI", "_PYI")) for k in _env))
check("Roblox source: roblox.com, Bloxstrap, Fishstrap, Froststrap, Store",
      [main.roblox_source(p) for p in (r"C:\Users\a\AppData\Local\Roblox\Versions\v\RobloxPlayerBeta.exe",
                                       r"C:\Users\a\AppData\Local\Bloxstrap\Versions\v\RobloxPlayerBeta.exe",
                                       r"C:\Users\a\AppData\Local\Fishstrap\Versions\v\RobloxPlayerBeta.exe",
                                       r"C:\Users\a\AppData\Roaming\Froststrap\Versions\v\RobloxPlayerBeta.exe",
                                       r"C:\Program Files\WindowsApps\ROBLOXCORPORATION\Windows10Universal.exe", "")]
      == ["Roblox Player", "Bloxstrap", "Fishstrap", "Froststrap", "Microsoft Store", None])
import tempfile as _tf
_f2 = Path(_tf.mkdtemp()); (_f2 / "Froststrap.exe").write_bytes(b""); (_f2 / "Update.exe").write_bytes(b""); (_f2 / "current").mkdir()
_f1 = Path(_tf.mkdtemp()); (_f1 / "Froststrap.exe").write_bytes(b"")
check("Froststrap 2 gets --player (it rejects -player), Froststrap 1 and Bloxstrap keep -player",
      main.player_flag(_f2 / "Froststrap.exe") == "--player" and main.player_flag(_f1 / "Froststrap.exe") == "-player"
      and main.player_flag(r"C:\x\Bloxstrap.exe") == "-player")
_saved_ov = {k: main.CONFIG_DATA.get(k) for k in ("override_protocol_enabled", "override_protocol_type", "override_protocol_path")}
main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_type="bootstrapper", override_protocol_path=str(_f2 / "Froststrap.exe"))
check("a snipe through Froststrap 2 passes the link first (no -player)",
      main.roblox_uri_command(str(_f2 / "Froststrap.exe"), "roblox://x") == [str(_f2 / "Froststrap.exe"), "roblox://x"])
main.CONFIG_DATA.update(_saved_ov)

_web = r"C:\Users\a\AppData\Local\Roblox\Versions\v\RobloxPlayerBeta.exe"
class _P2:
    def __init__(self, uid): self.uid, self.killed = uid, False
    def kill(self): self.killed = True
_ps, _launch = [_P2("111"), _P2("222")], []
with mock.patch.object(window, "get_current_roblox_account_from_storage", return_value="111"), \
        mock.patch.object(window, "snipe_account", return_value=None), \
        mock.patch.object(main, "roblox_log_of", side_effect=lambda p: p.uid), \
        mock.patch.object(main, "roblox_log_user_id", side_effect=lambda log: log), \
        mock.patch.object(main, "roblox_executable_of", return_value=_web), \
        mock.patch.object(main.os.path, "exists", return_value=True), \
        mock.patch.object(window, "roblox_executable_for_client", return_value=r"C:\x\Bloxstrap\Bloxstrap.exe"), \
        mock.patch.object(main, "start_as_user", side_effect=lambda a, **k: _launch.append(a)):
    window.multi_instance_join("roblox://x", _ps)
check("multi-instance never mixes: open roblox.com windows get a roblox.com one, even with Bloxstrap chosen",
      _launch and _launch[0][0] == _web)
_mixed = [{"pid": 1, "account": "a", "state": "In game", "user_id": "1", "source": "Bloxstrap"},
          {"pid": 2, "account": "b", "state": "In game", "user_id": "2", "source": "Roblox Player"}]
window.accounts_page._shown_windows = None; window.accounts_page._show_windows(_mixed); pump(0.2)
_lt = [l.text() for l in window.accounts_page.findChildren(_QL2) if l.isVisibleTo(window.accounts_page)]
check("Accounts warns when open Roblox come from different places", any("different Roblox" in t for t in _lt))
_bl, _br = Path(_tf.mkdtemp()), Path(_tf.mkdtemp())
(_bl / "Froststrap" / "current").mkdir(parents=True)
for _n in ("Froststrap.exe", "Update.exe"): (_bl / "Froststrap" / _n).write_bytes(b"")
(_bl / "Froststrap" / "current" / "sq.version").write_text("<package><metadata><version>2.0.8</version></metadata></package>")
(_br / "Froststrap" / "Versions" / "version-abc").mkdir(parents=True)
(_br / "Froststrap" / "Versions" / "version-abc" / "RobloxPlayerBeta.exe").write_bytes(b"")
_lines = main.bootstrapper_lines(_bl, _br)
check("logs show Froststrap version, Player argument, its Roblox build and the Confirm launches warning",
      len(_lines) == 1 and "Froststrap 2.0.8" in _lines[0] and "--player" in _lines[0] and "version-abc" in _lines[0]
      and "Confirm launches is on" in _lines[0])
(_br / "Froststrap" / "Settings.json").write_text('{"ConfirmLaunches": false, "PlayerChannel": "production", "Secret": "x"}')
_lines = main.bootstrapper_lines(_bl, _br)
check("bootstrapper log reads its settings, keeps only known keys", "production" in _lines[0]
      and "Secret" not in _lines[0] and "WARNING" not in _lines[0])
_fs = _br / "Froststrap" / "Settings.json"
_fs.write_text('{"ConfirmLaunches": true, "ChannelChangeMode": 1, "AutoRejoin": true}')
_todo = main.fix_bootstrapper_settings(_bl, _br)
_after = json.loads(_fs.read_text())
check("Froststrap: Confirm launches and the channel prompt are turned off, other settings kept, a copy kept",
      not _todo and _after == {"ConfirmLaunches": False, "ChannelChangeMode": 0, "AutoRejoin": True}
      and (_br / "Froststrap" / "Settings.json.before-sniffer").exists())
_fs.unlink()
_todo = main.fix_bootstrapper_settings(_bl, _br)
check("Froststrap without a settings file: tells the user what to turn off", len(_todo) == 1 and "Confirm launches" in _todo[0])
(_bl / "Froststrap" / "current" / "AppIcon.ico").write_bytes(b"")
check("Froststrap shows its own icon, not the app's", main.get_app_icon(_bl / "Froststrap" / "Froststrap.exe")
      == str(_bl / "Froststrap" / "current" / "AppIcon.ico") and "vex" not in main.get_app_icon(r"C:\\x\\Other.exe"))
_fsx = r"C:\Users\a\AppData\Roaming\Froststrap\Versions\v\RobloxPlayerBeta.exe"
_saved_ov2 = (main.CONFIG_DATA.get("override_protocol_enabled"), getattr(window, "selected_override_version", None))
main.CONFIG_DATA["override_protocol_enabled"] = True
window.selected_override_version = {"type": "legacy", "path": _web}
with mock.patch.object(window, "find_roblox_executable", return_value=_web), \
        mock.patch.object(main, "roblox_executable_of", return_value=_fsx):
    _got = window.roblox_executable_for_client(object())
check("roblox.com chosen but a Froststrap Roblox is open: the snipe stays with Froststrap's copy", _got == _fsx)
main.CONFIG_DATA["override_protocol_enabled"], window.selected_override_version = _saved_ov2
_steps = []
with mock.patch.object(main, "open_roblox_players", return_value=[object()]), \
        mock.patch.object(window, "roblox_executable_for_client", return_value=sys.executable), \
        mock.patch.object(main, "roblox_executable_of", return_value=_fsx), \
        mock.patch.object(main, "roblox_log_of", return_value="log"), \
        mock.patch.object(main.os.path, "exists", return_value=True), \
        mock.patch.object(main, "roblox_log_state", return_value={"ready": True, "in_game": True, "left_at": None,
                                                                 "joined_at": 1, "job_id": None, "sols_loading": False}), \
        mock.patch.object(main, "INPUT_SHIELD"), \
        mock.patch.object(window, "_fast_join_steps", side_effect=lambda u, e, *a: _steps.append(e) or True):
    REAL_FAST_JOIN(window, "roblox://x")
check("fast join hands the link with the open Roblox's own copy, skipping a slow bootstrapper start",
      _steps == [_fsx])
import threading as _th
class _LK:
    def __init__(self, delay):
        self.started, self.done = time.time(), _th.Event()
        _th.Timer(delay, self.done.set).start()
    def uri_now(self): return "roblox://direct" if self.done.is_set() else None
    def status(self): return None
window._link_lookup = _LK(0.2); _t0 = time.time(); _u1 = window._fast_uri("roblox://share"); _w1 = time.time() - _t0
window._link_lookup = _LK(5.0); _t0 = time.time(); _u2 = window._fast_uri("roblox://share"); _w2 = time.time() - _t0
window._link_lookup = None
check("the hand-off waits briefly for the direct link, and never longer than the cap",
      _u1 == "roblox://direct" and _w1 < 0.35 and _u2 == "roblox://share" and _w2 < window.LINK_CHECK_WAIT + 0.1)
_saved_v = {k: main.CONFIG_DATA.get(k) for k in ("override_protocol_enabled", "override_protocol_path",
                                                  "override_protocol_type", "override_protocol_version", "roblox_version_picked")}
main.CONFIG_DATA.update(override_protocol_enabled=True, override_protocol_path=_web, override_protocol_type="legacy")
_fsv = {"name": "Froststrap", "path": r"C:\x\Froststrap\Froststrap.exe", "type": "bootstrapper", "version": ""}
window._versions_cache = (time.time(), [{"name": "Web", "path": _web, "type": "legacy"}, _fsv])
with mock.patch.object(main.platform, "system", return_value="Windows"), \
        mock.patch.object(main, "open_roblox_players", return_value=[object()]), \
        mock.patch.object(main, "roblox_executable_of", return_value=_fsx):
    _p = [x for x in window.home_status()["problems"] if "snipes are set to" in x["text"]]
    check("Home says when the open Roblox (Froststrap) isn't the chosen one (Roblox Player), with both choices",
          len(_p) == 1 and _p[0]["action"] == "Use Froststrap" and _p[0]["secondary"] == "Keep Roblox Player")
    with mock.patch.object(main, "keep_protocol_override", return_value="applied"), mock.patch.object(main, "save_settings"):
        _p[0]["on_action"]()
    check("Use Froststrap switches snipes to it and the notice goes away",
          main.CONFIG_DATA["override_protocol_path"] == _fsv["path"]
          and not [x for x in window.home_status()["problems"] if "snipes are set to" in x["text"]])
    main.CONFIG_DATA.update(override_protocol_path=_web, override_protocol_type="legacy")
    _p = [x for x in window.home_status()["problems"] if "snipes are set to" in x["text"]]
    _p[0]["on_secondary"]()
    check("Keep Roblox Player hides the notice for this pair",
          not [x for x in window.home_status()["problems"] if "snipes are set to" in x["text"]])
window._mismatch_dismissed = None
main.CONFIG_DATA.update(_saved_v)
window.selected_override_version = None
_ck = Path(_tf.mkdtemp()) / "RobloxCookies.dat"; _ck.write_bytes(b"picked")
class _NP:
    pid = 99
with mock.patch.object(main, "ROBLOX_COOKIES_PATH", _ck), \
        mock.patch.object(main, "open_roblox_players", return_value=[_NP()]), \
        mock.patch.object(main, "roblox_log_of", return_value="log"), \
        mock.patch.object(main, "roblox_log_user_id", return_value="222"), \
        mock.patch.object(main.time, "sleep"):
    window._restore_login_after(b"usual", "222", {1, 2})
check("after a picked-account snipe, Roblox's usual login is put back", _ck.read_bytes() == b"usual")
_rl = Path(_tf.mkdtemp()) / "roblox.log"
_rl.write_text("first line cut\n"
               "2026-12-11T02:24:40.362Z,1,1,6 [FLog::SingleSurfaceApp] leaveUGCGameInternal\n"
               "2026-12-11T02:24:40.618Z,1,1,6,Info [DFLog::NetworkClient] Client:Disconnect\n"
               "2026-12-11T02:24:42.518Z,1,1,6,Info [DFLog::NetworkClient] Client:Disconnect\n"
               "2026-12-11T02:24:42.651Z,1,1,6,Warning [FLog::Output] App NoReload receiving deeplink\n"
               "2026-12-11T02:24:43.301Z,1,1,6 [FLog::Output] ! Joining game 'x' place 1\n")
_ev = main.roblox_leave_events(_rl, 0)
check("leave timing reads Roblox's leave, both disconnects, link and join",
      list(_ev) == ["leave", "connection closed", "cleaned up", "link accepted", "join"]
      and abs(_ev["cleaned up"] - _ev["connection closed"] - 1.9) < 0.01)
_base = _ev["leave"] - 1.0
window._leave_keys = [("Esc", _base + 0.01), ("L", _base + 0.71), ("Enter", _base + 1.01)]
with mock.patch.object(main.logging, "info") as _li:
    window._log_leave_timing(_rl, _base)
_msg = _li.call_args[0][0] if _li.call_args else ""
check("one leave timing line lists keys and Roblox events in order",
      _msg.startswith("Leave timing") and _msg.index("Esc") < _msg.index("Enter") < _msg.index("cleaned up"))
window._leave_keys = []
_sl = ("https://www.roblox.com/share-links?code=abc123def456&type=Server&is_retargeting=false&af_dp=roblox%3A%2F%2F"
       "navigation%2Fshare_links%3Fcode%3Dabc123def456%26type%3DServer&pid=Server")
_found = main.URLExtractor.extract_urls(f"glitch {_sl}")
check("share-links links (Roblox's app-share format) are read as server links",
      main.URLExtractor.parse_share_link(_found[0]) == ("abc123def456", "Server")
      and main.parse_join_link(_sl) == ("share", "abc123def456")
      and main.link_key(_sl) == main.link_key("https://www.roblox.com/share?code=abc123def456&type=Server"))
main.sniper_active = True
with mock.patch.object(main, "wait_for_roblox_log", lambda *a: 1000.0 + 95), \
     mock.patch.object(main.logging, "info") as _li:
    window._log_queue_wait("log", 1000.0, 998.0)
check("a full-server queue wait is logged with how long it took",
      "after waiting 95 s in Roblox's queue" in _li.call_args[0][0])
with mock.patch.object(main, "wait_for_roblox_log", lambda *a: None), mock.patch.object(main.logging, "info") as _li, \
     mock.patch.object(window, "QUEUE_WATCH_SECONDS", 0):
    window._log_queue_wait("log", 1000.0, 998.0)
check("a queue that never ends is logged too", "not in the server after 0 min" in _li.call_args[0][0])
main.sniper_active = False
_was = main.sniper_active; main.sniper_active = False
with mock.patch.object(main, "wait_for_roblox_log", lambda *a: None), mock.patch.object(main.logging, "info") as _li:
    window._log_queue_wait("log", main.time.time() - 30, 0)
main.sniper_active = _was
check("stopping sniping during a queue logs the join as cancelled", "join cancelled" in _li.call_args[0][0])
_pl = main.place_launcher_url("roblox://experiences/start?placeId=15532962292&linkCode=123abc", 7)
check("direct start: private server link goes to RequestPrivateGame",
      "request=RequestPrivateGame&placeId=15532962292&linkCode=123abc" in _pl and "browserTrackerId=7" in _pl)
check("direct start: public server link goes to RequestGameJob",
      "request=RequestGameJob&placeId=1&gameId=ab-cd" in main.place_launcher_url(
          "roblox://experiences/start?placeId=1&gameInstanceId=ab-cd", 7))
check("direct start: a share link without a server can't be started directly",
      main.place_launcher_url("roblox://navigation/share_links?code=abc&type=Server", 7) is None)
class _Old:
    pid = 111
    def __init__(self): self.closed = False
    def terminate(self): self.closed = True
class _New:
    pid = 222
_old = _Old()
_started = []
with mock.patch.object(main.roblox_speed, "read_roblox_login", lambda: "login"), \
     mock.patch.object(main, "roblox_ticket", lambda login: "TICKET"), \
     mock.patch.object(main, "roblox_executable_of", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
     mock.patch.object(main, "start_as_user", lambda a, **k: _started.append(a)), \
     mock.patch.object(main, "open_roblox_players", lambda: [_old, _New()]), \
     mock.patch.object(main, "roblox_log_of", lambda p: "newlog"), \
     mock.patch.object(main, "wait_for_roblox_log", lambda *a: 5.0), \
     mock.patch.object(main.threading, "Thread", lambda target=None, args=(), **k: mock.MagicMock(start=lambda: target(*args))):
    _ok = window._direct_join("roblox://experiences/start?placeId=1&linkCode=xyz", _old)
check("after a missed hand-off, a snipe starts Roblox straight into the server and closes the old one",
      _ok and _started and _started[0][1].startswith("roblox-player:1+launchmode:play+gameinfo:TICKET+")
      and "RequestPrivateGame" in main.urllib.parse.unquote(_started[0][1]) and _old.closed)
window._handoff_missed = False
class _Open:
    pid = 500
_dj = []
with mock.patch.object(main, "open_roblox_players", lambda: [_Open()]), \
     mock.patch.object(window, "roblox_executable_for_client", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
     mock.patch.object(main, "roblox_executable_of", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
     mock.patch.object(main.os.path, "exists", lambda p: True), \
     mock.patch.object(main, "roblox_log_of", lambda p: "log"), \
     mock.patch.object(main, "roblox_log_state", lambda l: {"ready": True, "sols_loading": False, "in_game": True, "joined_at": None}), \
     mock.patch.object(main, "handoff_record_pid", lambda e: 999), \
     mock.patch.object(main.psutil, "pid_exists", lambda pid: False), \
     mock.patch.object(window, "_direct_join", lambda uri, old: _dj.append(old.pid) or True), \
     mock.patch.object(main, "multi_instance_tool_running", lambda: True), \
     mock.patch.object(main, "INPUT_SHIELD", mock.MagicMock()):
    _r = REAL_FAST_JOIN(window, "roblox://x")
check("a hand-off record naming a closed Roblox makes the first snipe start Roblox directly",
      _r is True and _dj == [500])
_dj.clear()
with mock.patch.object(main, "open_roblox_players", lambda: [_Open()]), \
     mock.patch.object(window, "roblox_executable_for_client", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
     mock.patch.object(main, "roblox_executable_of", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
     mock.patch.object(main.os.path, "exists", lambda p: True), \
     mock.patch.object(main, "roblox_log_of", lambda p: "log"), \
     mock.patch.object(main, "roblox_log_state", lambda l: {"ready": True, "sols_loading": False, "in_game": True, "joined_at": None}), \
     mock.patch.object(main, "handoff_record_pid", lambda e: 999), \
     mock.patch.object(main.psutil, "pid_exists", lambda pid: False), \
     mock.patch.object(window, "_direct_join", lambda uri, old: _dj.append(old.pid) or True), \
     mock.patch.object(window, "_fast_join_steps", lambda *a: "normal"), \
     mock.patch.object(main, "multi_instance_tool_running", lambda: False), \
     mock.patch.object(main, "INPUT_SHIELD", mock.MagicMock()):
    _r = REAL_FAST_JOIN(window, "roblox://x")
check("with only one Roblox allowed, a snipe always uses the normal hand-off", _r == "normal" and _dj == [])
window._handoff_missed = False
# a multi-instance tool the app can't see (friend's report, 0.4.2: two 16 s joins, each leaving a second Roblox)
def _hidden_tool_join(keys, record, missed=False, missed_pid=None):
    _dj.clear()
    window._handoff_missed, window._missed_pid = missed, missed_pid
    with mock.patch.object(window, "roblox_executable_for_client", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
         mock.patch.object(main, "roblox_executable_of", lambda p: "C:/R/RobloxPlayerBeta.exe"), \
         mock.patch.object(main.os.path, "exists", lambda p: True), \
         mock.patch.object(main, "roblox_log_of", lambda p: "log"), \
         mock.patch.object(main, "roblox_open_for", lambda p, s: True), \
         mock.patch.object(main, "roblox_log_state", lambda l: {"ready": True, "sols_loading": False, "in_game": True, "joined_at": None}), \
         mock.patch.object(main, "HANDOFF_KEYS", keys), \
         mock.patch.object(main, "handoff_record_pid", lambda e: record), \
         mock.patch.object(window, "show_toast", lambda *a, **k: None), \
         mock.patch.object(window, "_direct_join", lambda uri, old: _dj.append(old.pid) or True), \
         mock.patch.object(window, "_fast_join_steps", lambda *a: "normal"), \
         mock.patch.object(main, "multi_instance_tool_running", lambda: False), \
         mock.patch.object(main, "INPUT_SHIELD", mock.MagicMock()):
        return REAL_FAST_JOIN(window, "roblox://x", [_Open()]), list(_dj)
check("hidden multi-instance tool: an open Roblox with no hand-off record is joined directly, without leaving first",
      _hidden_tool_join({1: {}}, None) == (True, [500]))
check("hidden multi-instance tool: the Roblox that already missed a link isn't given another",
      _hidden_tool_join({}, 500, missed=True, missed_pid=500) == (True, [500]))
check("after a miss, a Roblox opened without the tool joins the fast way again",
      _hidden_tool_join({}, 500, missed=True, missed_pid=400) == ("normal", []))
check("no record and nothing known yet: the normal hand-off is tried", _hidden_tool_join({}, None) == ("normal", []))
_old, _second, _late = _Old(), _New(), iter([0, 1])
_windows = lambda: [_old, _second] if next(_late, 1) else [_old]  # the second Roblox shows its window a moment later
window._handoff_missed, window._handoff_pid, window._players_before_join = False, 111, {111}
main.ROBLOX_LINK_HELPERS.add(222)
with mock.patch.object(main, "open_roblox_players", _windows), \
     mock.patch.object(main, "running_processes", lambda: [("RobloxPlayerBeta.exe", "x")]), \
     mock.patch.object(main, "roblox_process_kind", lambda n, p: "player"), \
     mock.patch.object(main, "roblox_executable_of", lambda p: "x"), \
     mock.patch.object(main, "roblox_log_of", lambda p: "newlog"), \
     mock.patch.object(main, "wait_for_roblox_log", lambda path, needle, *a: 5.0 if needle == "! Joining game" else None), \
     mock.patch.object(window, "show_toast", lambda *a, **k: _toasts.append(a[0]) if "_toasts" in globals() else None), \
     mock.patch.object(main, "INPUT_SHIELD", mock.MagicMock()):
    REAL_CHECK_FAST_JOIN(window, "log", time.time(), "x", "roblox://x")
check("a link that opened a second Roblox is noticed even when its window comes late, and the old one is closed",
      window._handoff_missed and window._missed_pid == 111 and _old.closed)
main.ROBLOX_LINK_HELPERS.clear()
window._handoff_missed, window._missed_pid = False, None
class _P:
    pid = 500
_toasts = []
with mock.patch.object(main, "multi_instance_tool_running", lambda: True), \
     mock.patch.object(main, "open_roblox_players", lambda: [_P()]), \
     mock.patch.object(main, "roblox_executable_of", lambda p: "x"), \
     mock.patch.object(main, "handoff_record_pid", lambda e: 999), \
     mock.patch.object(main.psutil, "pid_exists", lambda pid: False), \
     mock.patch.object(window, "show_toast", lambda *a, **k: _toasts.append(a[0])):
    window.warn_multi_instance()
check("Start sniping warns when a multi-instance tool left the hand-off broken", _toasts == ["Snipes will be slow right now"])
_toasts.clear()
with mock.patch.object(main, "multi_instance_tool_running", lambda: False), \
     mock.patch.object(window, "show_toast", lambda *a, **k: _toasts.append(a[0])):
    window.warn_multi_instance()
check("no multi-instance tool: no warning", _toasts == [])
window._leave_keys = []
_t0 = time.time()
main.MainWindow._settle_after_focus(window, 0)  # no real window: Windows answers at once
_took = time.time() - _t0
check("Roblox brought to the front: keys start once it has taken the focus (~0.05 s), not a fixed 0.25 s",
      0.04 <= _took < 0.2 and window._leave_keys and window._leave_keys[0][0] == "Front", f"{_took:.3f}")
del window._leave_keys
_sent = []
_marks = {"doTeleport: url": 99.9, "NetworkClient:Remove": 99.8, "! Joining game": 100.2}
with mock.patch.object(main, "wait_for_roblox_log", side_effect=lambda path, needle, since, timeout: _marks.get(needle)), \
        mock.patch.object(window, "_current_job_id", return_value="old-server"), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda e, u, **k: _sent.append(u)), \
        mock.patch.object(main, "sniper_active", True):
    _r = main.MainWindow._after_join_check(window, "log", 100.0, "new-server", "old-server", "exe", "roblox://snipe", 0)
check("jump back: logged, but no resend by default (a resend crashed Roblox twice)", _r is False and not _sent, f"{_sent}")
with mock.patch.object(main, "wait_for_roblox_log", side_effect=lambda path, needle, since, timeout: _marks.get(needle)), \
        mock.patch.object(window, "_current_job_id", return_value="old-server"), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda e, u, **k: _sent.append(u)), \
        mock.patch.object(main, "sniper_active", True), mock.patch.object(window, "RESEND_AFTER_JUMP_BACK", True):
    _r = main.MainWindow._after_join_check(window, "log", 100.0, "new-server", "old-server", "exe", "roblox://snipe", 0)
check("jump back with the resend switched on: the snipe's link is sent once more", _r is True and _sent == ["roblox://snipe"], f"{_sent}")
_sent.clear()
with mock.patch.object(main, "wait_for_roblox_log", side_effect=lambda path, needle, since, timeout: _marks.get(needle)), \
        mock.patch.object(window, "_current_job_id", return_value="third-server"), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda e, u, **k: _sent.append(u)), \
        mock.patch.object(main, "sniper_active", True):
    _r = main.MainWindow._after_join_check(window, "log", 100.0, "new-server", "old-server", "exe", "roblox://snipe", 0)
check("a later server change that isn't back to the old server: logged only, no resend", _r is False and not _sent)
with mock.patch.object(main, "wait_for_roblox_log", side_effect=lambda path, needle, since, timeout: _marks.get(needle)), \
        mock.patch.object(window, "_current_job_id", return_value="old-server"), \
        mock.patch.object(main, "send_link_to_open_roblox", side_effect=lambda e, u, **k: _sent.append(u)), \
        mock.patch.object(main, "sniper_active", False), mock.patch.object(window, "RESEND_AFTER_JUMP_BACK", True):
    _r = main.MainWindow._after_join_check(window, "log", 100.0, "new-server", "old-server", "exe", "roblox://snipe", 0)
check("jump back after Stop sniping: no resend", _r is False and not _sent)
check("the shipped release notes start fresh: only this version", main.whats_new_markdown().startswith("- Multi-instance:")
      and "Also includes" not in main.whats_new_markdown())
main.CONFIG_DATA["last_seen_version"] = main.CURRENT_VERSION
with mock.patch.object(main, "WhatsNewDialog") as _wn:
    window.show_whats_new_if_new()
check("What's new isn't shown again for a version already seen", not _wn.called)
main.CONFIG_DATA["last_seen_version"] = "4.8.1"
window.show()
with mock.patch.object(main, "WhatsNewDialog") as _wn:
    window.show_whats_new_if_new()
check("What's new is shown once the first time a new version opens",
      _wn.called and main.CONFIG_DATA["last_seen_version"] == main.CURRENT_VERSION)

_steps = window.setup_steps(fresh=True)
check("Home's setup card lists only the one-time steps, each with a step title and a fix",
      [x["name"] for x in _steps] == ["Discord token", "Servers", "Keywords", "Roblox version", "Roblox links"]
      and all(x.get("step") and callable(x.get("fix")) for x in _steps))
window.home_page.setup.set_steps([dict(x, ok=True) for x in _steps])
check("the setup card hides once every step is done", window.home_page.setup.isHidden())
window.home_page.setup.set_steps([dict(x, ok=(i != 0)) for i, x in enumerate(_steps)])
check("the setup card shows progress while a step is left", not window.home_page.setup.isHidden()
      and window.home_page.setup.count.text() == "4 of 5 done")

# ---------- the shipped setup: new installs start with it; the 4.9 update resets old setups once ----------
_cfg = Path(tempfile.mkdtemp())
_paths = dict(SETTINGS_DIR=_cfg, SETTINGS_FILE=_cfg / "settings.json", KEYWORDS_FILE=_cfg / "keywords.json",
              SERVERS_FILE=_cfg / "servers.json")
with mock.patch.multiple(main, _shipped=_real_shipped, **_paths):
    (_cfg / "settings.json").write_text(json.dumps({"token": "T" * 10, "sniper_account_id": "1", "ui_appearance": "Light",
                                                    "bait_strikes": {"9": 2}}), encoding="utf-8")
    (_cfg / "servers.json").write_text("[]", encoding="utf-8")
    main.apply_shipped_defaults()
    _new = json.loads((_cfg / "settings.json").read_text(encoding="utf-8"))
    _shipped_settings = json.loads((ROOT / "assets" / "defaults" / "settings.json").read_text(encoding="utf-8"))
    check("the big update resets settings to the shipped setup but keeps the token, account and strikes",
          _new["token"] == "T" * 10 and _new["sniper_account_id"] == "1" and _new["bait_strikes"] == {"9": 2}
          and _new.get("ui_appearance") == _shipped_settings.get("ui_appearance")
          and _new["config_reset_version"] == main.CONFIG_RESET_VERSION)
    check("the old files are kept in a backup folder first",
          json.loads((_cfg / f"before-{main.CONFIG_RESET_VERSION}" / "settings.json").read_text())["ui_appearance"] == "Light")
    check("servers and keywords come from the shipped setup",
          (_cfg / "servers.json").read_text(encoding="utf-8") == (ROOT / "assets" / "defaults" / "servers.json").read_text(encoding="utf-8")
          and (_cfg / "keywords.json").exists())
    _new["ui_appearance"] = "Ash"
    (_cfg / "settings.json").write_text(json.dumps(_new), encoding="utf-8")
    main.apply_shipped_defaults()
    check("it resets only once: changes made after the update stay",
          json.loads((_cfg / "settings.json").read_text(encoding="utf-8"))["ui_appearance"] == "Ash")
check("the shipped setup holds nothing personal",
      not (main.PERSONAL_SETTINGS & set(_shipped_settings)))
check("the shipped servers no longer include kaday", not any(x.get("name") == "kaday"
      for x in json.loads((ROOT / "assets" / "defaults" / "servers.json").read_text(encoding="utf-8"))))

_old_matcher = window.keyword_matcher
_flags = {k: main.CONFIG_DATA.get(k) for k in ("glitchsniping", "dreamsniping", "cybersniping", "singularitysniping",
                                               "jestersniping", "voidcoinsniping", "rinsniping", "customcat_Star_Fall",
                                               "customcat_Lost_Forest", "customcat_Radiant_Forest")}
main.CONFIG_DATA.update({k: True for k in _flags})
window.keyword_matcher = main.KeywordMatcher(ROOT / "assets" / "defaults" / "keywords.json")
window.keyword_matcher.update_categories(main.CONFIG_DATA)
_u = "https://www.roblox.com/share?code=abc&type=Server "
_res = {t: window.classify_message(_u + t)["result"] for t in (
    "rin", "bring snacks", "singu", "using it", "stafall", "start now", "glitch", "glide", "obi", "mobile",
    "lost forest", "i lost", "spawn radiant", "radiant", "dream space", "cyber space", "viod coin", "jestr")}
_hit = lambda t: _res[t] not in ("no_keyword", "blacklisted")
check("shipped keywords catch real posts and typos",
      all(_hit(t) for t in ("rin", "singu", "stafall", "glitch", "obi", "lost forest", "radiant", "dream space",
                            "cyber space", "viod coin", "jestr")), str(_res))
check("shipped keywords skip look-alike words",
      not any(_hit(t) for t in ("bring snacks", "using it", "start now", "glide", "mobile", "i lost", "spawn radiant")),
      str(_res))
window.keyword_matcher = _old_matcher
main.CONFIG_DATA.update(_flags)

from PyQt6.QtTest import QTest
_alerts = []
with mock.patch.object(main._components, "ALERT_SOUND", lambda: _alerts.append(1)):
    _box = main.QMessageBox(main.QMessageBox.Icon.Warning, "Heads up", "Something to check", parent=window)
    _box.show(); pump(0.2)
    check("a warning pop-up plays your notification sound instead of Windows' own, with no system icon",
          _alerts == [1] and _box.icon() == main.QMessageBox.Icon.NoIcon)
    _start = window.pos()
    with mock.patch.object(main._components, "_drag_window") as _drag:
        QTest.mousePress(_box, Qt.MouseButton.LeftButton, pos=main.QPoint(5, 5))
    check("pressing a panel's empty space drags the app window", _drag.called and _drag.call_args[0][0] is window)
    _box.close(); pump(0.1)
check("panel dragging is installed for clicks on the blocked app window",
      sys.platform != "win32" or isinstance(getattr(app, "_panel_drag", None), main.PanelDrag))

check("smooth wheel scrolling is on app-wide", isinstance(getattr(app, "_smooth_scroll", None), main.SmoothScroll))

_saved_m = window.keyword_matcher
_fl2 = {k: main.CONFIG_DATA.get(k) for k in ("singularitysniping", "customcat_Star_Fall", "customcat_Lost_Forest", "customcat_Radiant_Forest")}
main.CONFIG_DATA.update({k: True for k in _fl2})
window.keyword_matcher = main.KeywordMatcher(ROOT / "assets" / "defaults" / "keywords.json")
window.keyword_matcher.update_categories(main.CONFIG_DATA)
for _t in """starfall please pop cata
star fall pop catalyst if you want idrc
fresh lost forest (ENDED)
starfall just spawned so that means extremely fresh
Starfall (pop cata however you want)
starfall for anyone who wants to use catalyst (singu Now)
freshest starfall ever trust me
lost forest off rip i just joined the server
sandstorm started 4 minutes ago. ended/sorry for late post
starfall (do singu pls) (ENDED)
lost forest (pls condensed)
radient forest GONE
STARFALL {u} USE SINGULARITY
fresh lost forest (too much lost forests 😭 ) END
lost forest (done)""".splitlines():
    _m = _t.replace("{u}", "https://www.roblox.com/share?code=abc&type=Server") if "{u}" in _t else "https://www.roblox.com/share?code=abc&type=Server " + _t
    _r = window.classify_message(_m)
    _want = ("ended", "no_keyword", "blacklisted") if any(w in _t.lower() for w in ("ended", " end", "gone", " off ", "sandstorm", "done")) or ("pls" in _t and "lost" not in _t) else ("snipe",)
    check(f"real post handled right: {_t}", _r["result"] in _want
          and (_r["result"] != "snipe" or _r["category"] == ("Lost Forest" if "lost" in _t.lower() else "Star Fall")), str(_r))
window.keyword_matcher = _saved_m
main.CONFIG_DATA.update(_fl2)

_bar = window.findChild(main.ModernTitleBar)
def _bar_text():
    _bar.refresh_bar(); return _bar.center_label.text()
_saved_state = (main.sniper_active, main.sniper_paused, main.pause_end_time)
main.sniper_active, main.sniper_paused, main.pause_end_time = True, True, None
window.status_label.setText("Status: Running")  # the old label says Running; the bar must not trust it
check("title bar says Paused while paused (button says Resume)", "Paused" in _bar_text() and "Sniping" not in _bar_text())
main.sniper_paused = False
check("title bar says Sniping once resumed", "Sniping" in _bar_text())
main.sniper_active = False
window._starting = True
check("title bar, sidebar and Home say Starting while connecting, and the button offers Cancel",
      "Starting" in _bar_text() and window.home_status()["button"] == main.STARTING_LABEL
      and (window._sync_sidebar_status() or window.sidebar_status.button.text() == main.STARTING_LABEL))
with mock.patch.object(window, "stop_sniping") as _stop, mock.patch.object(window, "start_sniping") as _start:
    window.toggle_sniping()
check("pressing Initializing cancels the start instead of starting again", _stop.called and not _start.called)
main.sniper_active = True  # Discord just connected, the window hasn't shown Running yet
with mock.patch.object(window, "stop_sniping") as _stop, mock.patch.object(window, "show_toast") as _toast:
    window.toggle_sniping()
check("a cancel pressed as Discord connects still counts as Cancel", _stop.called
      and _toast.call_args[0][0] == "Start cancelled")
main.sniper_active = False
window._starting = False
check("title bar says Stopped when stopped", "Stopped" in _bar_text())
main.sniper_active, main.sniper_paused, main.pause_end_time = _saved_state

# ---------- pop-ups open as glass panels inside the app ----------
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel
main.apply_theme()  # installs the dialog styler, as at app start
window.show()
_seen = {}


def _look():
    d = QApplication.activeModalWidget()
    _seen.update(frameless=bool(d.windowFlags() & Qt.WindowType.FramelessWindowHint), glass=bool(d.property("_glass")),
                 dim=any(type(c).__name__ == "_Dim" and c.isVisible() for c in window.children()),
                 heading=bool(d.findChild(QLabel, "_panelTitle")), centered=abs(d.geometry().center().x()
                                                                         - window.geometry().center().x()) < 3)
    QTest.keyClick(d, Qt.Key.Key_Escape)


QTimer.singleShot(200, _look)
_answer = QMessageBox.question(window, "Delete server", "Remove it?")
check("pop-ups open as a glass panel over the dimmed app, centred, titled inside, no Windows title bar",
      all(_seen.get(k) for k in ("frameless", "glass", "dim", "heading", "centered")), str(_seen))
check("Esc closes a panel (as No/Cancel) and the dim goes away", _answer == QMessageBox.StandardButton.No
      and not any(type(c).__name__ == "_Dim" and c.isVisible() for c in window.children()))

# ---------- notification card transparency & blur settings ----------
import ui.notify as _ntb_notify  # noqa: E402
import ui.components as _ntb_comp  # noqa: E402
from PyQt6.QtCore import QPoint as _ntb_QPoint  # noqa: E402
from PyQt6.QtGui import QImage as _ntb_QImage, QRegion as _ntb_QRegion  # noqa: E402
from PyQt6.QtWidgets import QWidget as _ntb_QWidget  # noqa: E402

check("notification defaults: transparency 50 %, blur 0 %; frost deepens smoothly 1..100 with no 0->1 jump",
      _ntb_notify.DEFAULT_NOTIF_TRANSPARENCY == 50
      and _ntb_notify.DEFAULT_NOTIF_BLUR == 0
      and _ntb_notify.card_alpha(0, False, 0) == 248          # solid, no frost
      and _ntb_notify.card_alpha(0, True, 100) == 189         # full frost, full glass
      and abs(_ntb_notify.card_alpha(0, True, 1) - _ntb_notify.card_alpha(0, False, 0)) <= 6  # 0 -> 1 is small
      and _ntb_notify.card_alpha(0, True, 25) == 189          # frost look reached by 25 %
      and _ntb_notify.card_alpha(100, True, 100) == 110
      and _ntb_notify.card_alpha(100, False, 0) == 150
      and _ntb_comp.blur_policy() == (3, 0, 0)                # None: the main window's standard blur, unchanged
      and _ntb_comp.blur_policy(0) == (0, 0, 0)
      and _ntb_comp.blur_policy(1, (14, 14, 17))[0] == 4      # 1..100: Acrylic with a ramping tint
      and 0 < (_ntb_comp.blur_policy(1, (14, 14, 17))[2] >> 24) < (_ntb_comp.blur_policy(50, (14, 14, 17))[2] >> 24)
      < (_ntb_comp.blur_policy(100, (14, 14, 17))[2] >> 24) <= 80)


def _ntb_paint_alpha(_c):
    _im = _ntb_QImage(_c.size(), _ntb_QImage.Format.Format_ARGB32)
    _im.fill(0)
    _c.render(_im, _ntb_QPoint(), _ntb_QRegion(), _ntb_QWidget.RenderFlag.DrawChildren)
    return _im.pixelColor(_im.width() // 2, _im.height() // 2).alpha()


_ntb_p_cfg = {"notif_transparency": 0, "notif_blur": 25}
_ntb_card = _ntb_notify.NotificationCard("status", "", "", offscreen=True, config=_ntb_p_cfg)
_ntb_a_solid_def = _ntb_paint_alpha(_ntb_card)
_ntb_card.setProperty("_desktop_blur", True)
_ntb_a_blur_def = _ntb_paint_alpha(_ntb_card)
_ntb_p_cfg["notif_transparency"] = 100
_ntb_a_blur_max = _ntb_paint_alpha(_ntb_card)  # still blur 0: both maxes are the solid range
_ntb_card.setProperty("_desktop_blur", False)
_ntb_a_solid_max = _ntb_paint_alpha(_ntb_card)
_ntb_card.deleteLater()
check("notification card paintEvent reads notif_transparency and notif_blur for its fill",
      (_ntb_a_solid_def, _ntb_a_blur_def, _ntb_a_blur_max, _ntb_a_solid_max) == (248, 189, 110, 150),
      f"{(_ntb_a_solid_def, _ntb_a_blur_def, _ntb_a_blur_max, _ntb_a_solid_max)}")

_ntb_off_card = _ntb_notify.NotificationCard("status", "", "", offscreen=True, config={"notif_transparency": 0})
_ntb_off_card.setProperty("_desktop_blur", True)
_ntb_off_ret = _ntb_comp.desktop_blur(_ntb_off_card, level=0)
check("desktop_blur with level=0 disables blur and clears _desktop_blur",
      _ntb_off_ret is False and _ntb_off_card.property("_desktop_blur") is False)
_ntb_off_card.deleteLater()

_ntb_blur_calls = []


def _ntb_fake_blur(widget, level=None, tint=None):
    _ntb_blur_calls.append(level)
    _on = level is None or int(level) > 0
    widget.setProperty("_desktop_blur", _on)
    return _on


_ntb_cfg = {"toast_notifications": True, "snipe_sound": False, "notif_duration": 10,
            "notif_transparency": 0, "notif_blur": 25}
_ntb_notifier = _ntb_notify.Notifier(_ntb_cfg, play_sound=lambda: None, reduce_motion=lambda: True, offscreen=True)
with mock.patch.object(_ntb_notify, "windows_locked", return_value=False), \
        mock.patch.object(_ntb_comp, "desktop_blur", side_effect=_ntb_fake_blur):
    _ntb_notifier.notify("status", "Preview", "Body", key="ntb:1")
    pump(0.1)
    _ntb_c0 = _ntb_notifier.cards[0] if _ntb_notifier.cards else None
    _ntb_live_ok = (_ntb_c0 is not None and _ntb_blur_calls == [25]
                    and _ntb_c0.property("_desktop_blur") is True and _ntb_c0.fill_alpha() == 189)
    _ntb_cfg["notif_blur"] = 85
    _ntb_notifier.refresh_appearance(blur=True)
    _ntb_live_ok = _ntb_live_ok and _ntb_blur_calls[-1] == 85 and _ntb_c0.property("_desktop_blur") is True
    _ntb_cfg["notif_blur"] = 0
    _ntb_notifier.refresh_appearance(blur=True)
    _ntb_live_ok = _ntb_live_ok and _ntb_blur_calls[-1] == 0 and _ntb_c0.property("_desktop_blur") is False and _ntb_c0.fill_alpha() == 248
    _ntb_cfg["notif_transparency"] = 100
    _ntb_notifier.refresh_appearance(blur=False)
    _ntb_live_ok = _ntb_live_ok and _ntb_c0.fill_alpha() == 150
_ntb_notifier.clear()
check("Notifier applies notif_blur to cards and updates visible cards live when settings change",
      _ntb_live_ok, str(_ntb_blur_calls))

_ntb_section = window.settings_page.sections["Notifications"]
_ntb_row_titles = [r.title.text() for r in _ntb_section.findChildren(_ntb_comp.SettingRow)]
check("Settings -> Notifications has Transparency and Blur rows with 0-100 sliders",
      "Transparency" in _ntb_row_titles and "Blur" in _ntb_row_titles
      and _ntb_section.isAncestorOf(window.notif_transparency_slider)
      and _ntb_section.isAncestorOf(window.notif_blur_slider)
      and window.notif_transparency_slider.minimum() == 0 and window.notif_transparency_slider.maximum() == 100
      and window.notif_blur_slider.minimum() == 0 and window.notif_blur_slider.maximum() == 100,
      str(_ntb_row_titles))

_ntb_saved_ui = (main.CONFIG_DATA.get("ui_transparency"), main.CONFIG_DATA.get("ui_blur"))
_ntb_saved_nf = (main.CONFIG_DATA.get("notif_transparency"), main.CONFIG_DATA.get("notif_blur"))
window.notif_transparency_slider.setValue(45)
window.notif_blur_slider.setValue(75)
_ntb_disk = json.loads(main.SETTINGS_FILE.read_text(encoding="utf-8"))
check("notification Transparency and Blur sliders update labels, save keys, and do not change Appearance settings",
      window.notif_transparency_value.text() == "45%"
      and window.notif_blur_value.text() == "75%"
      and main.CONFIG_DATA["notif_transparency"] == 45 and _ntb_disk.get("notif_transparency") == 45
      and main.CONFIG_DATA["notif_blur"] == 75 and _ntb_disk.get("notif_blur") == 75
      and (main.CONFIG_DATA.get("ui_transparency"), main.CONFIG_DATA.get("ui_blur")) == _ntb_saved_ui)
window.notif_transparency_slider.setValue(_ntb_saved_nf[0] if _ntb_saved_nf[0] is not None else 0)
window.notif_blur_slider.setValue(_ntb_saved_nf[1] if _ntb_saved_nf[1] is not None else 50)

failed = [r for r in RESULTS if not r[1]]
for name, ok, detail in RESULTS:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else f"  ({detail})"))
print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)

# ---------- the status row's Account light follows the picked snipe account ----------
check("the Account light is green only once an account is picked on Accounts (Snipe with)",
      window._account_health() == (window._account_name(), "idle")
      and (window.set_snipe_account("424242"), window._account_health()[1] == "success"
           and CONFIG_DATA["snipe_account_id"] == "424242")[1]
      and (window.set_snipe_account(""), window._account_health()[1] == "idle")[1])
