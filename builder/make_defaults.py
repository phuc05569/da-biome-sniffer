"""Make the owner's current setup the defaults every install starts with (run before a build).

Copies settings.json, keywords.json and servers.json from the app's settings folder into ../assets/defaults/, leaving out
everything personal or machine-specific (see PERSONAL). Prints only file names and counts, never values.
Usage: python make_defaults.py
"""
import ast
import json
import os
from pathlib import Path

SOURCE = Path(os.environ["LOCALAPPDATA"]) / "da-biome-sniffer"
TARGET = Path(__file__).resolve().parent.parent / "assets" / "defaults"

# Never shipped, and kept as they are when an update resets someone's setup. Must match main.PERSONAL_SETTINGS.
PERSONAL = {"token", "sniper_account_id", "bait_strikes", "blacklisted_discord_users", "account_notes", "account_order", "snipe_account_id",
            "window_geometry", "dismissed_notices", "ui_custom_wallpapers", "real_votes", "last_seen_version",
            "override_protocol_enabled", "override_protocol_path", "override_protocol_type", "override_protocol_version",
            "config_reset_version"}


def built_in_keywords():
    """main.DEFAULT_KEYWORDS_DATA, read without importing the app."""
    tree = ast.parse((TARGET.parent / "main.py").read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DEFAULT_KEYWORDS_DATA")
    return ast.literal_eval(node.value)


def main():
    TARGET.mkdir(exist_ok=True)
    settings = json.loads((SOURCE / "settings.json").read_text(encoding="utf-8"))
    shipped = {k: v for k, v in settings.items() if k not in PERSONAL}
    if isinstance(shipped.get("ui_wallpaper"), str) and not shipped["ui_wallpaper"].startswith("builtin:"):
        shipped.pop("ui_wallpaper")  # a picture on this PC only
    (TARGET / "settings.json").write_text(json.dumps(shipped, indent=4), encoding="utf-8")
    for name in ("keywords.json", "servers.json"):
        data = json.loads((SOURCE / name).read_text(encoding="utf-8"))
        if name == "keywords.json":  # keep the app's built-in exclusions (e.g. "star fall" for Singularity)
            for biome, words in built_in_keywords().get("blacklist", {}).items():
                if biome == "Global":
                    continue  # the all-biomes list stays exactly as the owner set it
                mine = data.setdefault("blacklist", {}).setdefault(biome, [])
                mine += [w for w in words if w not in mine]
        (TARGET / name).write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
    print(f"defaults written to {TARGET}: {len(shipped)} settings ({len(settings) - len(shipped)} personal left out), "
          "keywords.json, servers.json")


if __name__ == "__main__":
    main()
