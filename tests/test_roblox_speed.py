import ctypes
"""Checks for roblox_speed.py. Never reads the real Roblox login, never calls Roblox, never starts Roblox."""
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import roblox_speed as rs  # noqa: E402

VALID = {"privateServerInviteData": {"status": "Valid", "placeId": 15532962292, "linkCode": "12345678901234567890"}}


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses, self.headers, self.posts = list(responses), {}, []
        self.cookies = mock.Mock()

    def post(self, url, json=None, timeout=None):
        self.posts.append((url, json, dict(self.headers), timeout))
        return self.responses.pop(0)


class LinkCheckTests(unittest.TestCase):
    def test_login_is_read_from_the_encrypted_file(self):
        path = os.path.join(tempfile.mkdtemp(), "RobloxCookies.dat")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"CookiesVersion": "1", "CookiesData": base64.b64encode(b"x").decode()}, f)
        text = b"# Netscape\n.roblox.com\tTRUE\t/\tTRUE\t0\t.ROBLOSECURITY\tSECRETVALUE\n"
        self.assertEqual(rs.read_roblox_login(path, decrypt=lambda d: text), "SECRETVALUE")
        self.assertIsNone(rs.read_roblox_login(path, decrypt=lambda d: b"no login here"))
        self.assertIsNone(rs.read_roblox_login(path + ".missing"))

    def test_direct_link_only_for_valid_servers(self):
        self.assertEqual(rs.direct_link(VALID),
                         "roblox://experiences/start?placeId=15532962292&linkCode=12345678901234567890")
        self.assertIsNone(rs.direct_link({"privateServerInviteData": {"status": "Expired", "placeId": 0}}))
        self.assertIsNone(rs.direct_link({"status": "Expired", "placeId": 0, "linkCode": None}))
        bad = {"privateServerInviteData": {"status": "Valid", "placeId": 1, "linkCode": "1&x=evil"}}
        self.assertIsNone(rs.direct_link(bad), "a link code that isn't plain letters/digits is never used")
        self.assertIsNone(rs.direct_link(None))

    def test_resolve_fetches_the_anti_forgery_token_once(self):
        session = FakeSession([FakeResponse(403, headers={"x-csrf-token": "tok"}), FakeResponse(200, VALID),
                               FakeResponse(200, VALID)])
        checker = rs.LinkChecker(read_login=lambda: "SECRET", session_factory=lambda: session)
        self.assertEqual(checker.resolve("abc"), VALID)
        self.assertEqual(checker.resolve("abc"), VALID)
        self.assertEqual(len(session.posts), 3)
        self.assertEqual(session.posts[0][0], rs.RESOLVE_URL)
        self.assertTrue(session.posts[0][0].startswith("https://apis.roblox.com/"), "the login only goes to Roblox")
        self.assertEqual(session.posts[1][2].get("x-csrf-token"), "tok")
        session.cookies.set.assert_called_once_with(".ROBLOSECURITY", "SECRET", domain=".roblox.com")

    def test_no_login_or_errors_mean_no_answer(self):
        self.assertIsNone(rs.LinkChecker(read_login=lambda: None).resolve("abc"))
        session = FakeSession([FakeResponse(500, {})])
        self.assertIsNone(rs.LinkChecker(read_login=lambda: "S", session_factory=lambda: session).resolve("abc"))

    def test_a_lookup_never_waits_behind_the_keep_warm_check(self):
        session = FakeSession([FakeResponse(200, {"ok": 1})])
        checker = rs.LinkChecker(read_login=lambda: "S", session_factory=lambda: session)
        with checker._slots[0]["lock"]:  # the keep-warm check is busy on the first connection
            t = time.time()
            done = threading.Event()
            threading.Thread(target=lambda: (checker.resolve("abc"), done.set()), daemon=True).start()
            self.assertTrue(done.wait(1.0), "the lookup used the free connection")
            self.assertLess(time.time() - t, 1.0)

    def test_keep_warm_repeats_until_stopped(self):
        checker = rs.LinkChecker(read_login=lambda: None)
        calls = []
        checker.resolve = lambda code, slot=None: calls.append(code)
        checker.KEEP_WARM_SECONDS = 0.05
        checker.warm_up()
        time.sleep(0.3)
        checker.stop_warm()
        seen = len(calls)
        time.sleep(0.2)
        self.assertGreaterEqual(seen, 6)  # both connections each round
        self.assertEqual(len(calls), seen)

    def test_lookup_never_waits_and_only_for_share_links(self):
        slow = mock.Mock(resolve=lambda code: (time.sleep(0.3), VALID)[1])
        self.assertIsNone(rs.LinkChecker.start(slow, "roblox://experiences/start?placeId=1"))
        uri = "roblox://navigation/share_links?code=abcdef0123&type=Server"
        lookup = rs.LinkChecker.start(slow, uri)
        self.assertIsNone(lookup.uri_now(), "no answer yet: the snipe isn't held back")
        lookup.done.wait(2)
        self.assertTrue(lookup.uri_now().startswith("roblox://experiences/start?placeId=15532962292"))
        self.assertEqual(lookup.status(), "Valid")


if __name__ == "__main__":
    unittest.main()
