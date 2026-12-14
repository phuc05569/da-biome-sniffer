<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/brand/terva-logo-light.png">
  <img src="assets/brand/terva-logo-dark.png" alt="TERVA" width="320">
</picture>

A Windows app for Sol's RNG (Roblox). It watches Discord channels for biome posts with server links and joins the
server for you, as fast as possible.

[![Latest release](https://img.shields.io/github/v/release/phuc05569/terva?style=for-the-badge&logo=github&label=Latest%20Release)](https://github.com/phuc05569/terva/releases/latest)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=for-the-badge)](LICENSE)

</div>

## What it does

- Watches the Discord channels you choose and matches biome keywords (Glitched, Dreamspace, Cyberspace,
  Singularity, Starfall, Hell, Jester, Void Coin, Rin and your own).
- Joins with your open Roblox without restarting it. In a game, it leaves through Roblox's menu and hands the link
  over directly.
- After joining, it checks the biome in game and tells you TRUE or BAIT. No Bloxstrap or other launcher
  needed.
- Optional snipe bot: it posts each snipe to your Discord channel with Real / Bait votes and a shared blacklist.
- History, per-biome alerts and pause times, notifications, themes, accounts, and a bug-report export.

## Download

Get the newest `TERVA.V*.exe` from
[Releases](https://github.com/phuc05569/terva/releases/latest). The app updates itself after that.

How to set it up and use it: [USER_GUIDE.md](USER_GUIDE.md). What changed: [RELEASE_NOTES.md](RELEASE_NOTES.md).

## Building from source

Windows, Python 3.12:

```powershell
pip install -r requirements.txt pyinstaller
cd builder
python -m PyInstaller --noconfirm --distpath dist --workpath build sniper.spec
```

Tests (run from the project folder):

```powershell
python tests/test_features.py
```

```powershell
python tests/test_snipe_alerts.py
```

## Credits

* Ervi / phuc05569 (Actively developing TERVA)
* [vex](https://github.com/vexsyx) (Creator of Sol Sniper V3, which TERVA was rebuilt from)
* [yeswe](https://github.com/the2727) (Sol Sniper V3 contributor)

Thank you to vex and yeswe for making Sol Sniper open source.

## License

GPL-3.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). The bundled fonts are under the SIL Open Font License
(`builder/fonts/*-OFL.txt`), and the Bootstrap icons are under the MIT License (`ui/BOOTSTRAP-ICONS-LICENSE.txt`).

*Use responsibly and respect Discord's Terms of Service and each biome-hunting server's rules.*
