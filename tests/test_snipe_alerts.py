"""Offline checks for the snipe bot code in main.py: embeds, pings, votes and the button-click rules.
Nothing connects to Discord: the bot's channel and the button interactions are fakes.

Run: python tests/test_snipe_alerts.py
"""
import ast
import asyncio
import json
import logging
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import random
from types import SimpleNamespace
from unittest import mock

import disnake

SRC = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
WANTED = {"PING_ID_PATTERN", "BUILTIN_CHANNEL_ID", "BUILTIN_PING_ROLE_ID", "WEBHOOK_STYLES", "BIOME_ICONS_DIR", "_biome_icon_path", "_webhook_ping",
          "_no_backticks", "build_snipe_embed", "send_snipe_alert", "SNIPE_HISTORY", "SNIPE_HISTORY_LIMIT",
          "remember_snipe", "_detected_user", "build_edit_embed", "build_delete_embed",
          "poster_record", "UNBLACKLIST_BUTTON", "VOTE_LABELS", "is_blacklisted_user", "_allowed_mentions", "VOTE_BUTTONS", "vote_buttons", "asking_buttons",
          "parse_vote_click", "VOTER_ROLE_ID", "DATA_THREAD_NAME", "DATA_PREFIX", "SharedVotes", "SHARED_VOTES",
          "has_voter_role", "vote_fields", "confirm_button", "VERDICTS", "SnipeBot", "post_alert_reply", "alert_key", "footer_with_key",
          "footer_has_key", "SNIPE_HISTORY_FILE", "SNIPE_HISTORY_VERSION", "save_snipe_history", "load_snipe_history",
          "DUPLICATE_WINDOW_SECONDS", "RECENT_LINKS", "link_key", "remember_link_post", "earlier_post_by_someone_else",
          "build_duplicate_embed", "parse_join_link"}

# Pull only these helpers out of main.py, so the GUI app isn't started.
tree = ast.parse(SRC)
nodes = [n for n in tree.body
         if (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in WANTED)
         or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in WANTED for t in n.targets))]
assert {getattr(n, "name", None) or n.targets[0].id for n in nodes} == WANTED

tmp = Path(tempfile.mkdtemp())
CONFIG = {}
saves = []
ns = {"re": re, "json": json, "hashlib": hashlib, "random": random, "time": __import__("time"), "Path": Path, "logging": logging, "threading": threading, "asyncio": asyncio,
      "datetime": datetime, "disnake": disnake, "CONFIG_DATA": CONFIG, "SETTINGS_DIR": tmp,
      "resource_path": lambda rel: str(tmp / "bundled" / rel), "save_settings": lambda: saves.append(1)}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), ns)
(tmp / "biome_icons").mkdir()
build, send = ns["build_snipe_embed"], ns["send_snipe_alert"]
ROLE = "123456789012345678"
OWNER = "900000000000000001"


class FakeBot:
    """Stands in for SNIPE_BOT: records what would be posted."""
    def __init__(self):
        self.ready, self.posts = True, []

    def is_ready(self):
        return self.ready

    def post(self, embed, **kwargs):
        self.posts.append((embed, kwargs))
        if kwargs.get("on_sent"):
            kwargs["on_sent"](555000, None)


fake_bot = FakeBot()
ns["SNIPE_BOT"] = fake_bot

# Pings: always the built-in role (settings can't change it); an explicit ping (test) still works.
CONFIG.update({"webhook_ping_id": "999999999999999999", "webhook_ping_type": "User"})
assert ns["_webhook_ping"]()[0] == "<@&1578017812792746115>"
CONFIG.clear()
assert ns["_webhook_ping"]((ROLE, "User"))[0] == f"<@{ROLE}>"
assert ns["BUILTIN_CHANNEL_ID"] == "1578016268546613309"
m = ns["_allowed_mentions"]((ROLE, "Role"))
assert m.everyone is False and [r.id for r in m.roles] == [int(ROLE)] and m.users == []
m = ns["_allowed_mentions"](("nope", "Role"))
assert m.everyone is False and m.roles == [] and m.users == []

# Snipe embed layout, matching the screenshots.
when = datetime(2026, 12, 4, 3, 53, tzinfo=timezone.utc)
e = build("Singularity", "singularity", "https://www.roblox.com/share?code=abc&type=Server",
          "https://www.roblox.com/share?code=abc&type=Server RAW SINGULARITY", "Teto (@az.ph)", "https://a/x.png",
          "https://discord.com/channels/1/2/3", 1434821799253774367, when)
assert e["description"].splitlines() == [
    f"### 🪐 SINGULARITY Detected — <t:{int(when.timestamp())}:R>",
    "> ### [🔗 Click to Join Server 🔗](https://www.roblox.com/share?code=abc&type=Server)"]
assert e["color"] == 0xf07c00 and e["footer"] == {"text": "ID: 1434821799253774367"}
assert e["author"] == {"name": "Teto (@az.ph)", "icon_url": "https://a/x.png"}
f = {x["name"]: x["value"] for x in e["fields"]}
assert f["🔎 Keyword"] == "`singularity`" and f["📌 Original Message Link"] == "https://discord.com/channels/1/2/3"
for cat, emoji in [("Glitched", "👾"), ("Dreamspace", "🌸"), ("Cyberspace", "💻"), ("Jester", "🎭"),
                   ("Void Coin", "🪙"), ("Rin", "🦊"), ("My Custom", "🔔"), (None, "🔔")]:
    assert build(cat, "k")["description"].startswith(f"### {emoji} "), cat
e = build("Glitched", "a`b" * 600, "roblox://placeId=1", "x```y" * 500)
f = {x["name"]: x["value"] for x in e["fields"]}
assert len(f["🔎 Keyword"]) <= 1024 and len(f["📝 Original Message"]) <= 1024
assert f["📝 Original Message"].count("```") == 2 and "Click to Join" not in e["description"]
assert disnake.Embed.from_dict(build("Rin", "rin", "https://x", "t", "a", None, "https://j", 1, when)).to_dict()

# Icons: your folder first, then the built-in ones.
(tmp / "bundled" / "biome_icons").mkdir(parents=True)
(tmp / "bundled" / "biome_icons" / "rin.png").write_bytes(b"bundled")
assert ns["_biome_icon_path"]("Rin") == tmp / "bundled" / "biome_icons" / "rin.png"
(tmp / "biome_icons" / "rin.png").write_bytes(b"mine")
assert ns["_biome_icon_path"]("Rin") == tmp / "biome_icons" / "rin.png"
assert ns["_biome_icon_path"]("Glitched") is None and ns["_biome_icon_path"](None) is None

# send_snipe_alert: remembers the snipe, posts it with vote buttons, and keeps the bot's message id for replies.
msg = SimpleNamespace(author=SimpleNamespace(id=777, display_name="Teto", name="az.ph",
                                             display_avatar=SimpleNamespace(url="https://cdn/t.png")),
                      created_at=when, jump_url="https://discord.com/channels/1/2/900", content="RAW SINGULARITY")
info = send("Rin", "rin", "https://www.roblox.com/share?code=a&type=Server", "RAW SINGULARITY + embed",
            msg, [{"thumbnail": {"url": "https://bot/thumb.png"}}], 1, 2, 900)
assert info["content"] == "RAW SINGULARITY" and info["author_id"] == "777" and info["bot_message_id"] == 555000
embed, kw = fake_bot.posts[-1]
assert kw["vote_snipe_id"] == "900" and kw["image_path"] == tmp / "biome_icons" / "rin.png"
assert embed["author"]["name"] == "Teto (@az.ph)" and embed["footer"]["text"] == "ID: 900"
assert "thumbnail" not in embed  # the icon file is attached instead
fake_bot.ready = False
info_off = send("Glitched", "glitch", "https://x", "t", msg, None, 1, 2, 901)
assert info_off["message_id"] == "901" and len(fake_bot.posts) == 1  # remembered, nothing posted while offline
fake_bot.ready = True
assert send("Glitched", "glitch") is None  # no message id: nothing to remember

# History keeps only the newest snipes.
for i in range(ns["SNIPE_HISTORY_LIMIT"] + 5):
    ns["remember_snipe"](f"h{i}", "Rin", "", None, None, None)
assert len(ns["SNIPE_HISTORY"]) == ns["SNIPE_HISTORY_LIMIT"] and "h0" not in ns["SNIPE_HISTORY"]
ns["SNIPE_HISTORY"]["900"] = info

# Edited / deleted alerts reply to the bot's snipe message.
later = datetime(2026, 12, 4, 5, 0, tzinfo=timezone.utc)
e = ns["build_edit_embed"](info, "RAW SINGULARITY gone", later)
f = {x["name"]: x["value"] for x in e["fields"]}
assert e["description"] == f"### ✏️ Message Edited — <t:{int(later.timestamp())}:R>\n> ### The user edited their original message"
assert f["📝 Old Message"] == "```\nRAW SINGULARITY\n```" and f["🆕 New Message"] == "```\nRAW SINGULARITY gone\n```"
assert f["👤 Detected User"] == "<@777> (@az.ph)" and f["⏱️ Original Detection"] == f"<t:{int(info['detected_at'].timestamp())}:R>"
d = ns["build_delete_embed"](info, later)
f = {x["name"]: x["value"] for x in d["fields"]}
assert d["description"].startswith("### 🗑️ Message Deleted") and d["footer"]["text"] == "Message was removed after detection"
assert f["🗂️ Deleted Message"] == "[Jump to original location](https://discord.com/channels/1/2/900)"
ns["post_alert_reply"](info, d, "Deleted message alert")
assert fake_bot.posts[-1][1]["reply_to"] == 555000

# Vote buttons: anyone with the voter role; the poster's id rides in the button.
labels = [(b.label, str(b.emoji), b.style, b.custom_id, b.disabled) for b in ns["vote_buttons"]("900", "777")]
assert labels == [("Mark as Real", "✅", disnake.ButtonStyle.success, "dbs2:real:900:777", False),
                  ("Strike as Bait", "❌", disnake.ButtonStyle.danger, "dbs2:bait:900:777", False),
                  ("Blacklist User", "⛔", disnake.ButtonStyle.secondary, "dbs2:blacklist:900:777", False)]
assert [b.label for b in ns["vote_buttons"]("900", "777", blacklisted=True)][2] == "Unblacklist User"
parse = ns["parse_vote_click"]
assert parse("dbs2:bait:900:777") == ("bait", "900", "777", None, False)
assert parse("dbsc:real:900:777:555000") == ("real", "900", "777", 555000, True)
assert parse("dbs:bait:900:42") == ("bait", "900", None, None, False)  # a post from before 4.7
for bad in ("", None, "dbs:nuke:1", "other:real:1", "dbs:real:", "dbs:real", "dbsc:real:900:777:x"):
    assert parse(bad) is None, bad
# one post per snipe: marker footers
k = ns["alert_key"]("", {"message_id": "900"})
ek = ns["alert_key"]("Edited", {"message_id": "900"}, "new text")
assert k == "ID: 900" and ek.startswith("Edited ") and ek.endswith(" · ID: 900") and ek != ns["alert_key"]("Edited", {"message_id": "900"}, "other")
assert ns["footer_with_key"]("ID: 900", k) == k and ns["footer_with_key"]("User edited", ek) == f"User edited | {ek}"
assert ns["footer_has_key"](f"User edited | {ek}", ek) and not ns["footer_has_key"](f"User edited | {ek}", k)

# Shared votes: several voters, one vote each, the poster's record counts each snipe once (first vote).
sv = ns["SharedVotes"]()
sv.apply({"type": "vote", "snipe": "1", "poster": "777", "voter": "a", "verdict": "real", "t": 1}, 11)
sv.apply({"type": "vote", "snipe": "1", "poster": "777", "voter": "b", "verdict": "real", "t": 2}, 12)
sv.apply({"type": "vote", "snipe": "1", "poster": "777", "voter": "b", "verdict": "real", "t": 2}, 12)  # same message twice
assert sv.tally("1") == (2, 0), sv.tally("1")
assert sv.record("777") == (1, 0)  # two people voted real on one snipe: the record says 1
sv.apply({"type": "vote", "snipe": "1", "poster": "777", "voter": "c", "verdict": "bait", "t": 3}, 13)
assert sv.tally("1") == (2, 1) and sv.record("777") == (1, 0)  # first vote decides the record
sv.apply({"type": "vote", "snipe": "1", "poster": "777", "voter": "a", "verdict": "bait", "t": 4}, 14)
assert sv.tally("1") == (1, 2)  # a voter changing their mind counts once, the latest
sv.apply({"type": "vote", "snipe": "2", "poster": "777", "voter": "a", "verdict": "bait", "t": 5}, 15)
assert sv.record("777") == (1, 1)
sv.apply({"type": "blacklist", "target": "777", "by": "a", "on": True, "t": 6}, 16)
assert sv.blacklisted("777") is True and sv.blacklisted("888") is None
sv.apply({"type": "blacklist", "target": "777", "by": "b", "on": False, "t": 7}, 17)
sv.apply({"type": "blacklist", "target": "777", "by": "a", "on": True, "t": 6.5}, 18)  # arrives late, but older
assert sv.blacklisted("777") is False

# Role check.
assert ns["has_voter_role"](SimpleNamespace(roles=[SimpleNamespace(id=ns["VOTER_ROLE_ID"])]))
assert not ns["has_voter_role"](SimpleNamespace(roles=[SimpleNamespace(id=1)])) and not ns["has_voter_role"](SimpleNamespace())


# Button clicks against a fake data thread and post.
class FakeResponse:
    def __init__(self, taken=False):
        self.sent, self.edited, self.deferred, self.taken = [], [], 0, taken

    async def defer(self):  # a silent acknowledgement: no message at all
        if self.taken:
            raise RuntimeError("already answered by another app")
        self.deferred += 1

    async def send_message(self, text, ephemeral=False, components=None):
        if self.taken:
            raise RuntimeError("already answered by another app")
        self.sent.append((text, ephemeral, components))

    async def edit_message(self, content=None, components=None):  # changes the private message the click came from
        if self.taken:
            raise RuntimeError("already answered by another app")
        self.edited.append((content, components))


class FakeThread:
    id = 4040
    def __init__(self):
        self.saved = []

    async def send(self, content):
        self.saved.append(content)
        return SimpleNamespace(id=len(self.saved) + 9000)


def click(custom_id, user_id, roles=(ns["VOTER_ROLE_ID"],), taken=False):
    inter = SimpleNamespace(component=SimpleNamespace(custom_id=custom_id),
                            author=SimpleNamespace(id=int(user_id), roles=[SimpleNamespace(id=r) for r in roles]),
                            response=FakeResponse(taken), message=SimpleNamespace(id=555000))
    bot = ns["SnipeBot"]()
    bot.data_thread = THREAD
    refreshed = []

    async def fake_refresh(post_id, snipe_id, poster_id):
        refreshed.append((post_id, snipe_id, poster_id))
    bot._refresh_post = fake_refresh
    bot._revert_asking_later = lambda *a: None
    asyncio.run(bot._on_button_click(inter))
    return inter.response, refreshed


THREAD = FakeThread()
SV = ns["SHARED_VOTES"]
r, _ = click("dbs2:real:900:777", 123, roles=())
assert r.sent[0][0].startswith("Only members with the <@&") and not THREAD.saved  # no role: no vote
r, _ = click("dbs2:real:test:", 1)
assert "test" in r.sent[0][0]
r, refreshed = click("dbs2:bait:900:777", 222)  # first press: the button itself asks, nothing saved yet
assert not r.sent and not THREAD.saved and not refreshed
asking = r.edited[0][1]
assert r.edited[0][0] is None and [b.label for b in asking] == ["Mark as Real", "Are you sure?", "Blacklist User"]
assert asking[1].custom_id == "dbsc:bait:900:777:555000"
r, refreshed = click("dbsc:bait:900:777:555000", 222)  # pressed again on the post: counted, no message anywhere
assert r.deferred == 1 and not r.sent and not r.edited
assert len(THREAD.saved) == 1 and refreshed == [(555000, "900", "777")]
assert json.loads(THREAD.saved[0][len(ns["DATA_PREFIX"]):])["voter"] == "222" and SV.tally("900") == (0, 1)
assert ns["SNIPE_HISTORY"]["900"]["voted"] == {"bait"}  # History's vote column
r, _ = click("dbsc:real:900:777:555000", 333, taken=True)  # another app answered this click first
assert len(THREAD.saved) == 1  # so this app saves nothing (no double count)
r, _ = click("dbsc:real:900:777:555000", 333)
assert SV.tally("900") == (1, 1) and ns["poster_record"]("777") == (0, 1)  # 2 votes shown, record counted once
r, _ = click("dbs2:real:900:777", 333)  # the same button again: asks to take the vote back
assert r.edited[0][1][0].label == "Are you sure? (take back your vote)" and SV.tally("900") == (1, 1)
r, _ = click("dbsc:real:900:777:555000", 333)
assert SV.tally("900") == (0, 1) and SV.choice("900", "333") is None  # taken back
r, _ = click("dbsc:bait:900:777:555000", 222)  # the first vote taken back: the record goes with it
assert SV.tally("900") == (0, 0) and ns["poster_record"]("777") == (0, 0) and not ns["SNIPE_HISTORY"]["900"]["voted"]
r, _ = click("dbsc:bait:900:777:555000", 222)
r, _ = click("dbsc:real:900:777:555000", 333)
r, _ = click("dbs2:blacklist:900:777", 222)  # Blacklist asks on its button too
assert r.edited[0][1][2].label == "Are you sure?" and r.edited[0][1][2].custom_id == "dbsc:blacklist:900:777:555000"
assert not ns["is_blacklisted_user"]("777")
r, _ = click("dbsc:blacklist:900:777:555000", 222)
assert ns["is_blacklisted_user"]("777") and r.deferred == 1
r, _ = click("dbs2:blacklist:900:777", 333)
assert r.sent[0][0] == "They're already blacklisted."
r, _ = click("dbs2:unblacklist:900:777", 333)
assert r.edited[0][1][2].label == "Are you sure?"
r, _ = click("dbsc:unblacklist:900:777:555000", 333)
assert not ns["is_blacklisted_user"]("777")
embed = ns["vote_fields"]({"fields": [{"name": "🔎 Keyword", "value": "x"}]}, "900", "777")
names = {f["name"]: f["value"] for f in embed["fields"]}
assert names["🗳️ Votes"] == "✅ Confirmed real by <@333>\n❌ Bait, reported by <@222>"
assert names["📊 Poster's record"] == "✅ 0 real · ❌ 1 bait"


# A confirmed vote edits the ORIGINAL snipe post in place (who + counts); no new channel message is ever sent.
class FakePost:
    def __init__(self, embed):
        self.embeds, self.edits = [disnake.Embed.from_dict(embed)], []

    async def edit(self, **kw):
        self.edits.append(kw)
        self.embeds = [kw["embed"]]


class FakeChannel:
    def __init__(self, post=None, error=None):
        self.post, self.error, self.fetched, self.sent = post, error, [], []

    async def fetch_message(self, message_id):
        self.fetched.append(message_id)
        if self.error:
            raise self.error
        return self.post

    async def send(self, *a, **kw):
        self.sent.append((a, kw))


def confirm_on(channel, custom_id, user_id):
    """Press Confirm on the private prompt with the real _refresh_post; returns (response, log lines)."""
    inter = SimpleNamespace(component=SimpleNamespace(custom_id=custom_id),
                            author=SimpleNamespace(id=int(user_id), roles=[SimpleNamespace(id=ns["VOTER_ROLE_ID"])]),
                            response=FakeResponse(), message=SimpleNamespace(id=1))
    bot = ns["SnipeBot"]()
    bot.data_thread, bot.channel_id = THREAD, 1
    bot.client = SimpleNamespace(get_channel=lambda cid: channel)
    bot._revert_asking_later = lambda *a: None
    with mock.patch.object(logging, "info") as info, mock.patch.object(logging, "warning") as warn:
        asyncio.run(bot._on_button_click(inter))
    return inter.response, [str(c.args[0]) for c in info.call_args_list + warn.call_args_list]


post = FakePost(build("Singularity", "singularity", "https://x", "t", "a", None, "https://j", 950, when))
ns["remember_snipe"]("950", "Singularity", "", None, 777, None)
ch = FakeChannel(post)
r, logs = confirm_on(ch, "dbsc:real:950:777:555950", 401)
assert r.edited == [("✅ Counted: real.", [])] and not r.sent  # the private prompt changed, no new message
assert ch.fetched == [555950] and not ch.sent and len(post.edits) == 1
fields = post.edits[-1]["embed"].to_dict()["fields"]
f = {x["name"]: x["value"] for x in fields}
assert f["🗳️ Votes"] == "✅ Confirmed real by <@401>" and f["🔎 Keyword"] == "`singularity`"  # layout kept
assert logs == ["Vote on snipe 950: real", "Snipe bot: edited snipe post 555950 with the vote"], logs
r, logs = confirm_on(ch, "dbsc:bait:950:777:555950", 402)  # someone else: the same line, counts updated
fields = post.edits[-1]["embed"].to_dict()["fields"]
assert [x["value"] for x in fields if x["name"] == "🗳️ Votes"] == ["✅ Confirmed real by <@401>\n❌ Bait, reported by <@402>"]
assert not ch.sent and len(post.edits) == 2
r, logs = confirm_on(ch, "dbsc:real:950:777:1", 404)  # Are you sure? pressed on the post: no message anywhere, post edited
assert r.deferred == 1 and not r.sent and not r.edited and not ch.sent and len(post.edits) == 3
assert logs == ["Vote on snipe 950: real", "Snipe bot: edited snipe post 1 with the vote"], logs  # post = the clicked message
gone = FakeChannel(error=disnake.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message"))
r, logs = confirm_on(gone, "dbsc:real:950:777:555950", 403)  # the snipe post was deleted
assert r.edited and not gone.sent and SV.tally("950") == (3, 1)
assert logs[0] == "Vote on snipe 950: real" and "the post was deleted" in logs[1] and "nothing else posted" in logs[1], logs

# The bot token is never written to the logs.
bot_src = SRC[SRC.index("class SnipeBot:"):SRC.index("SNIPE_BOT = SnipeBot()")]
for line in bot_src.splitlines():
    if "logging." in line or "status_callback(" in line:
        assert not re.search(r"\{[^}]*token", line), line  # no {token} inserted into a message

print("All snipe bot checks passed.")
