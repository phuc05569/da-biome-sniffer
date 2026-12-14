"""Discord status checks. A fake pipe and a fake Roblox log: never the real Discord, Roblox or internet."""
import json
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import discord_presence as dp

FAILED = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


JOB = "a65656b5-4fc6-4b64-9f7c-78199226d7fc"
LOG = (
    "2026-12-14T01:46:29.651Z,11.6,58a4,6 [FLog::Output] ! Joining game '" + JOB + "' place 15532962292 at 10.0.0.1\n"
    '2026-12-14T01:46:37.513Z,19.5,7fcc,6,Info [FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence",'
    '"data":{"state":"Equipped \\"Celestial\\"","smallImage":{"hoverText":"Sol\'s RNG","assetId":1},'
    '"largeImage":{"hoverText":"STARFALL","assetId":2}}}\n'
)
fake_image = lambda asset: {1: "https://img/small.png", 2: "https://img/starfall.png"}.get(asset)

state = dp.read_log(LOG)
check("the log gives the server, the join time and the game's presence",
      state["job"] == JOB and state["place"] == dp.SOLS_PLACE_ID and state["rpc"]["largeImage"]["hoverText"] == "STARFALL"
      and state["joined"] == 1797212789)

act = dp.build_activity(state, image=fake_image)
check('hover on the biome picture says "Currently in STARFALL biome"',
      act["assets"]["large_text"] == "Currently in STARFALL biome")
check("the official Roblox picture of the biome is used",
      dp.build_activity(state, image=fake_image)["assets"]["large_image"] == "https://img/starfall.png")
act = dp.build_activity(state, image=fake_image, version="0.4.1")
check("the game's status line, and the TERVA icon with its version in the small circle",
      act["state"] == 'Equipped "Celestial"' and act["details"] == "Playing Sol's RNG"
      and act["assets"]["small_image"] == dp.TERVA_ICON and act["assets"]["small_text"] == "TERVA 0.4.1"
      and act["timestamps"]["start"] == 1797212789)
check('paused sniping shows "TERVA paused"', dp.build_activity(state, image=fake_image, paused=True)["details"] == "TERVA paused")
check("no Join button for a server not known to be public (private links are never shared)", "buttons" not in act)
act = dp.build_activity(state, public_jobs={JOB}, image=fake_image)
check("Join button for a public server the app joined",
      act["buttons"] == [{"label": "Join Server",
                          "url": f"https://www.roblox.com/games/start?placeId=15532962292&gameInstanceId={JOB}"}])
check("nothing shown outside Sol's RNG", dp.build_activity({"place": "123"}, image=fake_image) is None)
left = dp.read_log("2026-12-14T02:00:00.000Z,1,1,6 [FLog::Network] leaveUGCGameInternal\n", dict(state))
check("leaving the game clears it", dp.build_activity(left, image=fake_image) is None)

raw = dp.frame(1, {"a": 1})
check("pipe messages are framed as Discord expects", struct.unpack("<II", raw[:8]) == (1, 7) and raw[8:] == b'{"a":1}')


class FakePipe:
    def __init__(self):
        self.pipe, self.sent, self.connects = None, [], 0

    def connect(self):
        self.connects += 1
        self.pipe = object()
        return True

    def set_activity(self, activity):
        self.sent.append(activity)

    def close(self):
        self.pipe = None


folder = tempfile.mkdtemp()
log = os.path.join(folder, "0.750_Player_X_last.log")
with open(log, "w", encoding="utf-8") as f:
    f.write(LOG)
on = [True]
pipe = FakePipe()
p = dp.Presence(lambda: log, lambda: on[0], pipe=pipe)
dp.roblox_image_url = fake_image
p.tick()
check("the app sends the status once it reads the log",
      len(pipe.sent) == 1 and pipe.sent[0]["assets"]["large_text"] == "Currently in STARFALL biome")
p.tick()
check("nothing is resent when nothing changed", len(pipe.sent) == 1)
with open(log, "a", encoding="utf-8") as f:
    f.write(LOG.splitlines()[1].replace("STARFALL", "GLITCHED") + "\n")
p.tick()
check("a new biome is sent", pipe.sent[-1]["assets"]["large_text"] == "Currently in GLITCHED biome")
on[0] = False
p.tick()
check("switching it off in Settings clears the status", pipe.sent[-1] is None)

settings = os.path.join(folder, "settings.json")
public = os.path.join(folder, "presence_public.txt")
with open(settings, "w") as f:
    json.dump({"discord_presence": True}, f)
with open(public, "w") as f:
    f.write(JOB + "\n")
helper_pipe, runs = FakePipe(), iter([True, False])
real_presence = dp.Presence
dp.Presence = lambda latest, enabled, **kw: real_presence(latest, enabled, pipe=helper_pipe, **kw)
dp.CHECK_SECONDS = 0
dp.run_helper(lambda: log, settings, public, lambda: next(runs))
dp.Presence = real_presence
check("the helper (used when TERVA runs as admin) shows the status with the Join button, and clears it when TERVA closes",
      helper_pipe.sent[0]["buttons"][0]["label"] == "Join Server" and helper_pipe.sent[-1] is None)

print("FAILED: " + ", ".join(FAILED) if FAILED else "All Discord status checks passed.")
sys.exit(1 if FAILED else 0)
