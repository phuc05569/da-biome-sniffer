"""Startup update for Da Biome Sniffer: finds a newer stable release on GitHub and downloads its EXE."""
import logging
import os
import re
import threading
import time
from urllib.parse import unquote, urlsplit

import requests


REPOSITORY = "phuc05569/da-biome-sniffer"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
REQUEST_TIMEOUT = 5
OPEN_CHECK_TIMEOUT = 4  # at app open: never hold the start longer than this when GitHub is slow or offline
MAX_METADATA_BYTES = 1_000_000
MAX_EXE_BYTES = 200_000_000
DOWNLOAD_ATTEMPTS = 6  # dropped or failed connections per download (each is replaced and resumes)
SLOW_SWITCHES = 30  # crawling connections replaced per download: GitHub kept handing out slow routes for minutes
                    # (62 MB took 6 min at 0.18 MB/s), so keep looking for a fast one; resuming loses nothing
SLOW_WINDOW_SECONDS = 6
SLOW_BYTES_PER_SECOND = 200_000  # under 0.2 MB/s over that window: try a new connection
PIECES = 6  # parallel connections: GitHub's server is fast for each fresh connection, then crawls (one
            # connection 0.36 MB/s while 8 at once got 0.6-2.1 MB/s each and the same line got 9 MB/s elsewhere)
PARALLEL_MIN_BYTES = 8_000_000  # smaller files: one connection
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def _version_tuple(value):
    match = _VERSION.fullmatch(str(value or "").strip())
    return tuple(map(int, match.groups())) if match else None


def parse_release(release, current_version):
    """Return a safe release-page link only for a newer stable build with the expected EXE."""
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag = str(release.get("tag_name") or "")
    version = _version_tuple(tag)
    current = _version_tuple(current_version)
    if not version or not current or version <= current:
        return None

    url = str(release.get("html_url") or "")
    parsed_url = urlsplit(url)
    expected_path = f"/{REPOSITORY}/releases/tag/{tag}"
    if (parsed_url.scheme != "https" or parsed_url.netloc.lower() != "github.com"
            or unquote(parsed_url.path) != expected_path or parsed_url.query or parsed_url.fragment):
        return None

    expected_asset = f"Da Biome Sniffer V{'.'.join(map(str, version))}.exe"
    uploaded_names = {expected_asset, expected_asset.replace(" ", ".")}  # GitHub turns spaces into dots on upload
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") not in uploaded_names or asset.get("state") != "uploaded":
            continue
        try:
            size = int(asset.get("size", 0))
        except (TypeError, ValueError):
            continue
        download = str(asset.get("browser_download_url") or "")
        parsed_download = urlsplit(download)
        if (parsed_download.scheme != "https" or parsed_download.netloc.lower() != "github.com"
                or not unquote(parsed_download.path).startswith(f"/{REPOSITORY}/releases/download/")):
            continue
        if 0 < size <= MAX_EXE_BYTES:
            return {"version": ".".join(map(str, version)), "url": url, "download_url": download,
                    "size": size, "asset_name": expected_asset}
    return None


def check_for_update(current_version, get=requests.get, timeout=REQUEST_TIMEOUT):
    """Query GitHub's latest-release API. Network/API failures return no update and never block startup."""
    try:
        response = get(LATEST_RELEASE_API, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Da-Biome-Sniffer-Update-Check",
        }, timeout=timeout)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None  # no published stable release yet (or temporarily unavailable)
    try:
        content_length = int(response.headers.get("Content-Length", "0"))
    except (TypeError, ValueError):
        content_length = 0
    if content_length > MAX_METADATA_BYTES:
        return None
    content = getattr(response, "content", b"")
    if content and len(content) > MAX_METADATA_BYTES:
        return None
    try:
        payload = response.json()
    except (ValueError, TypeError):
        return None
    return parse_release(payload, current_version)


def download_update(update, folder, progress=None, cancelled=lambda: False, get=requests.get, clock=time.monotonic):
    """Download the release EXE next to the running one. Returns its path, or None (cancelled, failed, wrong size).
    Written to a .part file first, so a half download is never started. A connection that drops, stalls or slows to
    a crawl (GitHub sometimes hands out a slow route: measured 0.03 MB/s while a fresh connection got 3.4 MB/s) is
    replaced by a new one that resumes where it stopped."""
    name = os.path.basename(str(update.get("asset_name") or ""))
    if not name.lower().endswith(".exe") or name != update.get("asset_name"):
        return None
    target = os.path.join(folder, name)
    expected = int(update.get("size") or 0)
    if PARALLEL_MIN_BYTES <= expected <= MAX_EXE_BYTES:
        path = _download_pieces(update, target, expected, progress, cancelled, get, clock)
        if path or cancelled():
            return path
        logging.info("Update download: pieces didn't work; trying one connection")
    return _download_single(update, target, expected, progress, cancelled, get, clock)


def _download_pieces(update, target, expected, progress, cancelled, get, clock):
    """Download PIECES ranges at once into one .part file, each piece replacing its own connection when it drops or
    crawls. Returns the path, or None (then one connection is tried). The size is checked before the file is used."""
    part = target + ".part"
    size = -(-expected // PIECES)
    ranges = [(i, min(i + size, expected)) for i in range(0, expected, size)]
    lock, stop = threading.Lock(), threading.Event()
    state = {"done": 0, "failed": False, "switches": 0, "lost": 0}
    started = clock()

    def piece(start, end):
        pos, failures, switches = start, 0, 0
        try:
            with open(part, "r+b") as f:
                while pos < end and not stop.is_set():
                    last = failures >= DOWNLOAD_ATTEMPTS - 1 or switches >= SLOW_SWITCHES
                    slow = False
                    headers = {"User-Agent": "Da-Biome-Sniffer-Update", "Range": f"bytes={pos}-{end - 1}"}
                    try:
                        with get(update["download_url"], stream=True, timeout=REQUEST_TIMEOUT, headers=headers) as r:
                            if r.status_code != 206:
                                raise ValueError(f"HTTP {r.status_code} for a piece")  # no ranges: use one connection
                            f.seek(pos)
                            window_start, window_bytes = clock(), 0
                            for chunk in r.iter_content(64 * 1024):
                                if cancelled() or stop.is_set():
                                    raise InterruptedError
                                chunk = chunk[:end - pos]
                                f.write(chunk)
                                pos += len(chunk)
                                window_bytes += len(chunk)
                                with lock:
                                    state["done"] += len(chunk)
                                    if progress:
                                        progress(state["done"], expected)
                                if pos >= end:
                                    break
                                now = clock()
                                if now - window_start >= SLOW_WINDOW_SECONDS:
                                    if not last and window_bytes / (now - window_start) < SLOW_BYTES_PER_SECOND:
                                        switches += 1
                                        slow = True
                                        break  # crawling: a new connection for this piece
                                    window_start, window_bytes = now, 0
                    except requests.RequestException:
                        pass
                    if pos >= end:
                        break
                    if not slow:
                        failures += 1
                    if failures >= DOWNLOAD_ATTEMPTS or last:
                        raise ValueError("piece incomplete")
        except (OSError, ValueError, InterruptedError):
            state["failed"] = True
            stop.set()
        with lock:
            state["switches"] += switches
            state["lost"] += failures

    try:
        with open(part, "wb") as f:
            f.truncate(expected)
        threads = [threading.Thread(target=piece, args=r, daemon=True, name="UpdatePiece") for r in ranges]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if state["failed"] or cancelled() or state["done"] != expected or os.path.getsize(part) != expected:
            raise ValueError("pieces incomplete")
        os.replace(part, target)
        seconds = max(clock() - started, 0.001)
        logging.info(f"Update download: {expected / 1e6:.0f} MB in {seconds:.0f} s with {len(ranges)} connections "
                     f"({expected / seconds / 1e6:.2f} MB/s, {state['switches']} slow and {state['lost']} lost replaced)")
        return target
    except (OSError, ValueError):
        try:
            os.remove(part)
        except OSError:
            pass
        return None


def _download_single(update, target, expected, progress, cancelled, get, clock):
    part = target + ".part"
    done = 0
    try:
        with open(part, "wb") as f:
            failures = switches = 0
            started = clock()
            while True:
                # the last allowed connection is kept however slow it is (a slow line still finishes)
                last = failures >= DOWNLOAD_ATTEMPTS - 1 or switches >= SLOW_SWITCHES
                slow = False
                headers = {"User-Agent": "Da-Biome-Sniffer-Update"}
                if done:
                    headers["Range"] = f"bytes={done}-"
                try:
                    with get(update["download_url"], stream=True, timeout=REQUEST_TIMEOUT, headers=headers) as response:
                        if response.status_code == 200 and done:  # the server ignored the resume: start over
                            f.seek(0)
                            f.truncate()
                            done = 0
                        elif response.status_code not in (200, 206):
                            raise ValueError(f"HTTP {response.status_code}")
                        window_start, window_bytes = clock(), 0
                        for chunk in response.iter_content(64 * 1024):
                            if cancelled():
                                raise InterruptedError
                            f.write(chunk)
                            done += len(chunk)
                            window_bytes += len(chunk)
                            if done > MAX_EXE_BYTES:
                                raise ValueError("too big")
                            if progress:
                                progress(done, expected)
                            now = clock()
                            if now - window_start >= SLOW_WINDOW_SECONDS:
                                if not last and window_bytes / (now - window_start) < SLOW_BYTES_PER_SECOND:
                                    switches += 1
                                    slow = True
                                    logging.info(f"Update download: {window_bytes / (now - window_start) / 1e6:.2f} MB/s "
                                                 f"at {done / 1e6:.0f} of {expected / 1e6:.0f} MB, trying a new connection")
                                    break  # crawling: reconnect and resume
                                window_start, window_bytes = now, 0
                except requests.RequestException as e:
                    # dropped or stalled: reconnect and resume (counted below)
                    logging.info(f"Update download: connection lost at {done / 1e6:.0f} MB ({type(e).__name__}), resuming")
                if done >= expected:
                    seconds = max(clock() - started, 0.001)
                    logging.info(f"Update download: {expected / 1e6:.0f} MB in {seconds:.0f} s "
                                 f"({expected / seconds / 1e6:.2f} MB/s, {switches} slow and {failures} lost connections replaced)")
                    break
                if not slow:
                    failures += 1  # lost, or ended early: either way a new connection resumes
                if failures >= DOWNLOAD_ATTEMPTS or last:
                    break
        if done != expected:
            raise ValueError("size mismatch")
        os.replace(part, target)
        return target
    except (requests.RequestException, OSError, ValueError, InterruptedError, KeyError):
        try:
            os.remove(part)
        except OSError:
            pass
        return None