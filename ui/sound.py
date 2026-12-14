"""The app's one notification sound: the supplied MP3 (assets/notify.mp3), played exactly as it is.

Windows' own media player (MCI) plays the file itself, so nothing is decoded or rewritten here; volume is the
player's volume (100 % = the file as supplied). A small daemon thread plays it so the caller never waits.
Several requests within BURST_SECONDS play the sound once.
"""
import ctypes
import logging
import os
import platform
import queue
import threading
import time

BURST_SECONDS = 1.5
LEAD_IN_MS = 1100  # the supplied file starts with 1.13 s of silence; start just before the sound


class SoundPlayer:
    def __init__(self, path, volume=60):
        self._path = str(path)
        self._volume = max(0, min(100, int(volume)))
        self._last_play = 0.0
        self._queue = queue.Queue()
        self._thread = None
        self.played = 0  # how many times it actually played (for tests and diagnostics)
        if not self.available:
            logging.warning("Notification sound file is missing")

    @property
    def available(self):
        return os.path.isfile(self._path)

    def set_volume(self, percent):
        """0-100 (100 = the file as supplied)."""
        self._volume = max(0, min(100, int(percent)))

    @property
    def volume(self):
        return self._volume

    def play(self):
        """Ask for the sound. Returns at once; skipped if it played in the last BURST_SECONDS or volume is 0."""
        now = time.monotonic()
        if not self.available or self._volume == 0 or now - self._last_play < BURST_SECONDS:
            return False
        self._last_play = now
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True, name="NotificationSound")
            self._thread.start()
        self._queue.put(self._volume)
        return True

    def _run(self):
        if platform.system() != "Windows":
            return
        mci = ctypes.windll.winmm.mciSendStringW
        while True:
            volume = self._queue.get()
            try:
                # opened and closed for each play, so the file is never held open when the app exits
                if mci(f'open "{self._path}" type mpegvideo alias notify_sound', None, 0, None):
                    raise OSError("the sound file couldn't be opened")
                mci("set notify_sound time format milliseconds", None, 0, None)
                mci(f"setaudio notify_sound volume to {volume * 10}", None, 0, None)
                mci(f"play notify_sound from {LEAD_IN_MS} wait", None, 0, None)  # blocks this thread only
                self.played += 1
            except Exception as e:
                logging.warning(f"Notification sound failed ({e})")
            finally:
                mci("close notify_sound", None, 0, None)
