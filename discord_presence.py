"""Discord status ("Playing TERVA") from Sol's RNG: the biome picture, the game's status line and a Join button.

Sol's RNG writes its presence into Roblox's log ("[BloxstrapRPC] {...SetRichPresence...}"), the same data Bloxstrap and
Froststrap show. This reads it and sends it to the Discord app on this PC over Discord's local pipe (no login, no
token). Biome pictures are Roblox images: their address comes from Roblox's thumbnail service.
"""
import calendar
import json
import logging
import os
import re
import struct
import threading
import time
import uuid

import requests

APP_ID = "1578191748172095548"  # the TERVA application on Discord (its name and icon show on profiles)
SOLS_PLACE_ID = "15532962292"
TERVA_ICON = "https://raw.githubusercontent.com/phuc05569/terva/biome-icons/terva.png"  # the transparent TERVA icon
CHECK_SECONDS = 3.0
RECONNECT_SECONDS = 15.0
_RPC = re.compile(r"\[BloxstrapRPC\] (\{.*\})\s*$")
_JOIN = re.compile(r"^(\S+)Z.*! Joining game '([0-9a-fA-F-]+)' place (\d+)")
_LEAVE = re.compile(r"^(\S+)Z.*(?:leaveUGCGameInternal|Client:Disconnect)")
_thumbs = {}


def roblox_image_url(asset_id, get=requests.get):
    """The picture behind a Roblox image id (cached), or None."""
    if not asset_id:
        return None
    if asset_id in _thumbs:
        return _thumbs[asset_id]
    try:
        r = get("https://thumbnails.roblox.com/v1/assets", timeout=5,
                params={"assetIds": asset_id, "size": "512x512", "format": "Png", "isCircular": "false"})
        url = r.json()["data"][0].get("imageUrl") if r.ok else None
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        url = None
    if url:
        _thumbs[asset_id] = url
    return url


def read_log(text, state=None):
    """Update `state` from new Roblox log lines: the game's last presence, the server you're in, the join time."""
    state = state if state is not None else {"rpc": None, "job": None, "place": None, "joined": None}
    for line in text.splitlines():
        if "[BloxstrapRPC]" in line:
            m = _RPC.search(line)
            try:
                msg = json.loads(m.group(1)) if m else None
            except ValueError:
                msg = None
            if msg and msg.get("command") == "SetRichPresence":
                state["rpc"] = msg.get("data") or {}
        elif "! Joining game" in line:
            m = _JOIN.search(line)
            if m:
                state.update(job=m.group(2).lower(), place=m.group(3), rpc=None, joined=_stamp(m.group(1)))
        elif _LEAVE.search(line) and "Client:Disconnect" not in line:
            state.update(job=None, place=None, rpc=None, joined=None)
    return state


def _stamp(text):
    """Roblox log time (UTC) as a unix time, for Discord's "elapsed" timer."""
    try:
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def build_activity(state, public_jobs=(), image=roblox_image_url, paused=False, version=""):
    """What Discord shows, or None when you aren't in Sol's RNG."""
    if state.get("place") != SOLS_PLACE_ID:
        return None
    rpc = state.get("rpc") or {}
    large, small = rpc.get("largeImage") or {}, rpc.get("smallImage") or {}
    biome = str(large.get("hoverText") or "").strip()
    activity = {"details": "TERVA paused" if paused else "Playing Sol's RNG",
                "assets": {"small_image": TERVA_ICON, "small_text": f"TERVA {version}".strip()}}
    if rpc.get("state"):
        activity["state"] = str(rpc["state"])[:128]
    if state.get("joined"):
        activity["timestamps"] = {"start": state["joined"]}
    big = image(large.get("assetId"))  # the game's own (official) biome picture
    if big:
        activity["assets"]["large_image"] = big
        if biome:
            activity["assets"]["large_text"] = f"Currently in {biome.upper()} biome"
    if not activity["assets"]:
        del activity["assets"]
    job = state.get("job")
    if job and job in public_jobs:  # only servers the app joined by a public link: a private link is never shared
        activity["buttons"] = [{"label": "Join Server",
                                "url": f"https://www.roblox.com/games/start?placeId={SOLS_PLACE_ID}&gameInstanceId={job}"}]
    return activity


def frame(op, payload):
    data = json.dumps(payload, separators=(",", ":")).encode()
    return struct.pack("<II", op, len(data)) + data


class DiscordPipe:
    """Discord's local pipe: handshake once, then SET_ACTIVITY messages."""

    def __init__(self, app_id=APP_ID, opener=None):
        self.app_id, self.pipe = app_id, None
        self._open = opener or (lambda path: open(path, "r+b", buffering=0))

    def connect(self):
        for i in range(10):
            try:
                self.pipe = self._open(rf"\\?\pipe\discord-ipc-{i}")
                break
            except OSError:
                continue
        else:
            logging.info("Discord status: Discord isn't open (no pipe found)")
            return False
        try:
            self.pipe.write(frame(0, {"v": 1, "client_id": self.app_id}))
            self._read()
            return True
        except OSError:
            self.close()
            return False

    def _read(self):
        head = self.pipe.read(8)
        if len(head) < 8:
            raise OSError("Discord closed the pipe")
        op, size = struct.unpack("<II", head)
        return op, json.loads(self.pipe.read(size) or b"{}")

    def set_activity(self, activity):
        self.pipe.write(frame(1, {"cmd": "SET_ACTIVITY", "nonce": str(uuid.uuid4()),
                                  "args": {"pid": os.getpid(), "activity": activity}}))
        _, reply = self._read()
        if reply.get("evt") == "ERROR":
            raise ValueError(f"Discord refused it: {(reply.get('data') or {}).get('message')}")

    def close(self):
        try:
            if self.pipe:
                self.pipe.close()
        except OSError:
            pass
        self.pipe = None


class Presence:
    """Runs in the background: reads the newest Roblox log every few seconds and keeps Discord up to date."""

    def __init__(self, latest_log, enabled, pipe=None, paused=lambda: False, version=""):
        self.latest_log, self.enabled, self.paused, self.version = latest_log, enabled, paused, version  # callables: the log path, and the Settings switch
        self.pipe = pipe or DiscordPipe()
        self.public_jobs = set()
        self.state, self._path, self._offset = None, None, 0
        self._sent, self._retry_at = "unset", 0.0
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._loop, name="discord-presence", daemon=True).start()

    def stop(self):
        self._stop.set()
        self._send(None)
        self.pipe.close()

    def _loop(self):
        while not self._stop.wait(CHECK_SECONDS):
            try:
                self.tick()
            except Exception as e:  # never let the status break the app
                logging.info(f"Discord status: {type(e).__name__}")

    def tick(self):
        if not self.enabled():
            self._send(None)
            return
        self._read_new()
        self._send(build_activity(self.state or {}, self.public_jobs, paused=self.paused(), version=self.version))

    def _read_new(self):
        path = self.latest_log()
        if not path:
            return
        if path != self._path:  # a new Roblox: start from its whole log
            self._path, self._offset, self.state = path, 0, None
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size < self._offset:
                    self._offset, self.state = 0, None
                f.seek(self._offset)
                data = f.read(size - self._offset)
        except OSError:
            return
        end = data.rfind(b"\n") + 1  # whole lines only
        self._offset += end
        self.state = read_log(data[:end].decode("utf-8", "ignore"), self.state)

    def _send(self, activity):
        key = json.dumps(activity, sort_keys=True)
        if key == self._sent:
            return
        if self.pipe.pipe is None:
            if activity is not None and time.monotonic() >= self._retry_at:
                logging.info("Discord status: connecting to Discord")
            if activity is None or time.monotonic() < self._retry_at or not self.pipe.connect():
                self._retry_at = time.monotonic() + RECONNECT_SECONDS
                if activity is None:
                    self._sent = key
                return
        try:
            self.pipe.set_activity(activity)
            self._sent = key
            logging.info("Discord status sent: " + ("cleared" if activity is None else
                         f"{(activity.get('assets') or {}).get('large_text', 'no biome')} / {activity.get('state', '')}"))
        except (OSError, ValueError) as e:
            logging.info(f"Discord status not sent: {e}")
            self.pipe.close()
            self._retry_at = time.monotonic() + RECONNECT_SECONDS


def run_helper(latest_log, settings_file, public_file, parent_alive, paused_file=None, version=""):
    """The presence as its own small process with normal rights: Discord ignores programs running as administrator,
    and TERVA always runs as administrator. Reads the Settings switch and the public servers from files."""
    def enabled():
        try:
            with open(settings_file, encoding="utf-8") as f:
                return bool(json.load(f).get("discord_presence", True))
        except (OSError, ValueError):
            return True

    p = Presence(latest_log, enabled, paused=lambda: bool(paused_file) and os.path.exists(paused_file), version=version)
    logging.info(f"Discord Rich Presence helper started; Roblox log: {latest_log()}; on: {enabled()}")
    while parent_alive():
        try:
            with open(public_file, encoding="utf-8") as f:
                p.public_jobs = set(f.read().split())
        except OSError:
            pass
        try:
            p.tick()
        except Exception as e:
            logging.info(f"Discord status: {type(e).__name__}")
        time.sleep(CHECK_SECONDS)
    p.stop()
