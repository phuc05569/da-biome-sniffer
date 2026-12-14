"""Offline tests for the Da Biome Sniffer public-release checker."""
import unittest
from unittest import mock

import app_updates


def release(tag="v4.9.0", *, draft=False, prerelease=False, name=None, url=None, download=None):
    version = tag.removeprefix("v")
    asset_name = name or f"Da Biome Sniffer V{version}.exe"
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": url or f"https://github.com/{app_updates.REPOSITORY}/releases/tag/{tag}",
        "assets": [{"name": asset_name, "state": "uploaded", "size": 50_000_000,
                    "browser_download_url": download or f"https://github.com/{app_updates.REPOSITORY}/releases/download/"
                                                       f"{tag}/{asset_name.replace(' ', '.')}"}],
    }


class AppUpdateTests(unittest.TestCase):
    def test_finds_newer_stable_release_with_expected_exe(self):
        found = app_updates.parse_release(release(), "4.8.1")
        self.assertEqual(found["version"], "4.9.0")
        self.assertEqual(found["url"], f"https://github.com/{app_updates.REPOSITORY}/releases/tag/v4.9.0")
        self.assertEqual(found["asset_name"], "Da Biome Sniffer V4.9.0.exe")
        self.assertEqual(found["size"], 50_000_000)

    def test_download_only_from_this_projects_releases(self):
        self.assertIsNone(app_updates.parse_release(release(download="https://attacker.example/x.exe"), "4.8.1"))
        self.assertIsNone(app_updates.parse_release(
            release(download="https://github.com/someone/else/releases/download/v4.9.0/x.exe"), "4.8.1"))

    def test_ignores_same_or_older_version(self):
        self.assertIsNone(app_updates.parse_release(release("v4.8.1"), "4.8.1"))
        self.assertIsNone(app_updates.parse_release(release("v4.7.9"), "4.8.1"))

    def test_ignores_prerelease_draft_and_missing_expected_exe(self):
        self.assertIsNone(app_updates.parse_release(release(prerelease=True), "4.8.1"))
        self.assertIsNone(app_updates.parse_release(release(draft=True), "4.8.1"))
        self.assertIsNone(app_updates.parse_release(release(name="source.zip"), "4.8.1"))

    def test_rejects_malformed_versions_and_non_project_release_links(self):
        self.assertIsNone(app_updates.parse_release(release("v4.9.0-beta1"), "4.8.1"))
        self.assertIsNone(app_updates.parse_release(
            release(url="https://attacker.example/releases/tag/v4.9.0"), "4.8.1"))

    def test_fetches_latest_release_with_timeout_and_user_agent(self):
        response = mock.Mock(status_code=200, headers={"Content-Length": "512"}, content=b"{}")
        response.json.return_value = release()
        get = mock.Mock(return_value=response)
        result = app_updates.check_for_update("4.8.1", get=get)
        self.assertEqual(result["version"], "4.9.0")
        args, kwargs = get.call_args
        self.assertEqual(args[0], app_updates.LATEST_RELEASE_API)
        self.assertEqual(kwargs["timeout"], app_updates.REQUEST_TIMEOUT)
        self.assertIn("User-Agent", kwargs["headers"])

    def test_no_published_release_is_a_quiet_no_update(self):
        response = mock.Mock(status_code=404)
        get = mock.Mock(return_value=response)
        self.assertIsNone(app_updates.check_for_update("4.8.1", get=get))
        response.json.assert_not_called()

    def test_network_error_is_a_quiet_no_update(self):
        get = mock.Mock(side_effect=app_updates.requests.ConnectionError("offline"))
        self.assertIsNone(app_updates.check_for_update("4.8.1", get=get))

    def test_ignores_oversized_metadata(self):
        response = mock.Mock(status_code=200, headers={
            "Content-Length": str(app_updates.MAX_METADATA_BYTES + 1),
        })
        get = mock.Mock(return_value=response)
        self.assertIsNone(app_updates.check_for_update("4.8.1", get=get))
        response.json.assert_not_called()


class DownloadTests(unittest.TestCase):
    def update(self, size):
        return {"asset_name": "Da Biome Sniffer V4.9.0.exe", "size": size,
                "download_url": f"https://github.com/{app_updates.REPOSITORY}/releases/download/v4.9.0/x.exe"}

    def fake_get(self, data, status=200):
        response = mock.MagicMock(status_code=status)
        response.__enter__.return_value = response
        response.iter_content.return_value = [data[i:i + 3] for i in range(0, len(data), 3)]
        return mock.Mock(return_value=response)

    def test_downloads_next_to_the_app_and_reports_progress(self):
        import tempfile, os
        folder, seen = tempfile.mkdtemp(), []
        path = app_updates.download_update(self.update(10), folder, progress=lambda d, t: seen.append(d),
                                           get=self.fake_get(b"0123456789"))
        self.assertEqual(path, os.path.join(folder, "Da Biome Sniffer V4.9.0.exe"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"0123456789")
        self.assertEqual(seen[-1], 10)

    def test_a_short_or_cancelled_download_leaves_nothing_to_start(self):
        import tempfile, os
        folder = tempfile.mkdtemp()
        self.assertIsNone(app_updates.download_update(self.update(99), folder, get=self.fake_get(b"0123")))
        self.assertIsNone(app_updates.download_update(self.update(4), folder, cancelled=lambda: True,
                                                      get=self.fake_get(b"0123")))
        self.assertEqual(os.listdir(folder), [], "no .part or EXE left behind")

    def test_a_crawling_connection_is_replaced_and_resumes(self):
        import tempfile
        folder, ranges, t = tempfile.mkdtemp(), [], [0.0]
        data = bytes(range(200)) * 1000  # 200 kB

        def get(url, headers=None, **kw):
            start = int(headers["Range"].split("=")[1].rstrip("-")) if "Range" in headers else 0
            ranges.append(start)
            response = mock.MagicMock(status_code=206 if start else 200)
            response.__enter__.return_value = response
            slow = len(ranges) == 1  # the first connection crawls

            def chunks(size):
                for i in range(start, len(data), 10_000):
                    t[0] += 1.0 if slow else 0.01
                    yield data[i:i + 10_000]
            response.iter_content.side_effect = chunks
            return response

        path = app_updates.download_update(self.update(len(data)), folder, get=get, clock=lambda: t[0])
        self.assertIsNotNone(path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(len(ranges), 2)
        self.assertGreater(ranges[1], 0, "the second connection resumes instead of starting over")

    def test_keeps_looking_past_many_slow_routes(self):
        import tempfile
        folder, ranges, t = tempfile.mkdtemp(), [], [0.0]
        data = bytes(range(200)) * 1000

        def get(url, headers=None, **kw):
            start = int(headers["Range"].split("=")[1].rstrip("-")) if "Range" in headers else 0
            ranges.append(start)
            response = mock.MagicMock(status_code=206 if start else 200)
            response.__enter__.return_value = response
            slow = len(ranges) <= 12  # twelve slow routes in a row, then a fast one

            def chunks(size):
                for i in range(start, len(data), 1_000):
                    t[0] += 1.0 if slow else 0.001
                    yield data[i:i + 1_000]
            response.iter_content.side_effect = chunks
            return response

        path = app_updates.download_update(self.update(len(data)), folder, get=get, clock=lambda: t[0])
        self.assertIsNotNone(path)
        self.assertEqual(len(ranges), 13, "more slow routes than DOWNLOAD_ATTEMPTS are skipped")

    def ranged_get(self, data, slow_first=0, no_ranges=False, log=None):
        import threading
        lock, count = threading.Lock(), {}

        def get(url, headers=None, **kw):
            a, b = headers["Range"].split("=")[1].split("-") if "Range" in headers else ("0", "")
            a, b = int(a), (int(b) if b else len(data) - 1)
            with lock:
                n = count[a // 1000] = count.get(a // 1000, 0) + 1
                if log is not None:
                    log.append((a, b))
            r = mock.MagicMock(status_code=200 if no_ranges else 206)
            r.__enter__.return_value = r
            body = data if no_ranges else data[a:b + 1]
            t = [0.0]

            def chunks(size):
                for i in range(0, len(body), 500):
                    yield body[i:i + 500]
            r.iter_content.side_effect = chunks
            return r
        return get

    def test_big_files_download_in_pieces_and_match(self):
        import tempfile
        data = bytes(range(256)) * 400  # ~100 kB
        log = []
        with mock.patch.object(app_updates, "PARALLEL_MIN_BYTES", 10_000):
            path = app_updates.download_update(self.update(len(data)), tempfile.mkdtemp(),
                                               get=self.ranged_get(data, log=log))
        self.assertIsNotNone(path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(len({a for a, _ in log}), app_updates.PIECES, "one range per piece")

    def test_pieces_fall_back_to_one_connection_without_ranges(self):
        import tempfile
        data = bytes(range(256)) * 100
        with mock.patch.object(app_updates, "PARALLEL_MIN_BYTES", 10_000):
            path = app_updates.download_update(self.update(len(data)), tempfile.mkdtemp(),
                                               get=self.ranged_get(data, no_ranges=True))
        self.assertIsNotNone(path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_a_crawling_piece_gets_a_new_connection(self):
        import tempfile, threading
        data = bytes(range(256)) * 400
        lock, calls, t = threading.Lock(), {}, [0.0]

        def get(url, headers=None, **kw):
            a = int(headers["Range"].split("=")[1].split("-")[0])
            b = int(headers["Range"].split("-")[1])
            with lock:
                key = "first" if a == 0 else a
                calls[key] = calls.get(key, 0) + 1
                slow = a == 0 and calls[key] == 1  # the first piece's first connection crawls
            r = mock.MagicMock(status_code=206)
            r.__enter__.return_value = r

            def chunks(size):
                for i in range(a, b + 1, 500):
                    if slow:
                        with lock:
                            t[0] += 1.0
                    yield data[i:min(i + 500, b + 1)]
            r.iter_content.side_effect = chunks
            return r
        with mock.patch.object(app_updates, "PARALLEL_MIN_BYTES", 10_000):
            path = app_updates.download_update(self.update(len(data)), tempfile.mkdtemp(), get=get, clock=lambda: t[0])
        self.assertIsNotNone(path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertGreater(sum(calls.values()), app_updates.PIECES, "the crawling piece reconnected and resumed")

    def test_a_dropped_connection_resumes(self):
        import tempfile
        data, calls = b"0123456789", []

        def get(url, headers=None, **kw):
            calls.append(headers.get("Range"))
            if len(calls) == 1:
                response = mock.MagicMock(status_code=200)
                response.__enter__.return_value = response
                def chunks(size):
                    yield data[:4]
                    raise app_updates.requests.ConnectionError("dropped")
                response.iter_content.side_effect = chunks
                return response
            response = mock.MagicMock(status_code=206)
            response.__enter__.return_value = response
            response.iter_content.return_value = [data[4:]]
            return response

        path = app_updates.download_update(self.update(10), tempfile.mkdtemp(), get=get)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(calls, [None, "bytes=4-"])

    def test_never_writes_outside_the_app_folder(self):
        import tempfile
        bad = dict(self.update(4), asset_name="..\evil.exe")
        self.assertIsNone(app_updates.download_update(bad, tempfile.mkdtemp(), get=self.fake_get(b"0123")))


if __name__ == "__main__":
    unittest.main()


class UploadedNameTests(unittest.TestCase):
    def test_github_dotted_asset_name_is_accepted_and_saved_with_spaces(self):
        r = release("v4.9.2")
        r["assets"][0]["name"] = "Da.Biome.Sniffer.V4.9.2.exe"
        found = app_updates.parse_release(r, "4.9.1")
        self.assertIsNotNone(found)
        self.assertEqual(found["asset_name"], "Da Biome Sniffer V4.9.2.exe")

