# Da Biome Sniffer — User Guide

Da Biome Sniffer watches Discord biome channels for you. When someone posts a Sol's RNG server for a biome you want, it joins the server and posts the snipe to the shared snipe channel.

---

## ▶️ Starting the app

1. Run **Da Biome Sniffer V4.19.0.exe**.
2. If Windows shows *"Windows protected your PC"*, click **More info → Run anyway**. The app isn't code-signed, so Windows doesn't recognize it yet.
3. **The app always runs as administrator.** Windows asks (UAC) when you open it; click **Yes**. That lets it bring Roblox to the front and leave the game even when the app you're using runs as admin (Task Manager, installers). Roblox, your browser and every other program the app opens still run as you, never as admin.
4. When you close the window (**×**), the app asks whether to keep sniping in the system tray or quit. Tick **Remember my choice** to stop being asked (change it back in **Settings → Miscellaneous**). The **–** button always sends it to the tray.
5. **Updates install themselves when you open the app.** If a newer version is out, a small panel shows the download, then the new version opens by itself (your settings and history stay). It never updates while the app is running: to get an update, just close and reopen the app. **Start without updating** (or Esc) skips it until the next start. Turn it off in **Settings → Miscellaneous → Update when the app opens**.
6. Every pop-up (questions, Quick join, editors) opens as a panel inside the app. **Esc** closes it.
7. After an update, a **What's new** panel shows once with what changed.

---

## 🔧 Initial Setup

1. Add your Discord token (**Settings → Discord**). Click **How do I get my token?** there for a short step-by-step guide with a **Copy snippet** button.
2. Check the servers and channels to watch (**Servers**). maincord is set up for you.
3. Switch on the biomes you want and check their keywords (**Keywords**).
4. Click **Start sniping** on **Home**.

**Settings → Diagnostics → Setup checklist** shows what's missing, with a button to fix each item.

Everything saves by itself. There are no Save buttons.

---

## 🔐 Discord Token Extraction

> ⚠️ Your token works like your password: anyone who has it can use your Discord account. Never send it to anyone, and paste it only into the app. The app keeps it on your PC only.

1. Visit the Discord web client (discord.com/app) in your browser
2. Log in and open Developer Tools (**F12**)
3. In the **Console** tab, paste:

```js
window.webpackChunkdiscord_app.push([
    [Symbol()],
    {},
    req => {
        if (!req.c) return;
        for (let m of Object.values(req.c)) {
            try {
                if (!m.exports || m.exports === window) continue;
                if (m.exports?.getToken) return copy(m.exports.getToken());
                for (let ex in m.exports) {
                    if (m.exports?.[ex]?.getToken && m.exports[ex][Symbol.toStringTag] !== 'IntlMessagesProxy') return copy(m.exports[ex].getToken());
                }
            } catch {}
        }
    },
]);

window.webpackChunkdiscord_app.pop();
console.log('%cSuccess!', 'font-size: 50px');
console.log(`%cYour token has been copied to your clipboard!`, 'font-size: 16px');
```

4. Press **Enter**. When it says *Success!*, your token is on your clipboard. Paste it into **Settings → Discord**.

---

## 🏠 Home

- **Status and Start/Stop:** *Sniping*, *Paused · 4:12* or *Stopped*, with the main button (**Ctrl+Enter** does the same).
- **Health:** Discord, the snipe bot, Roblox (closed / home screen / in game / loading) and the Roblox account. Problems show in amber or red, with a short reason.
- **Banners:** if something needs you (no token, invalid token, bot offline, missing bot permission), a banner says so with a button that fixes it.
- **Do Not Disturb:** hides notifications and mutes the sound. Sniping continues.
- **Recent snipes:** the last 5, with how long each join took. Click one to open History. Above them, the last join's biome check ("Checking the biome…", then TRUE or BAIT; see [Biome check](#-biome-check-true-or-bait)).
- **Quick actions:** Open Roblox, Quick join, Test a message.

---

## ⚡ How joining works (automatic)

The app always takes the fastest way:

- **Roblox closed:** opens Roblox straight into the server (about 10–12 s, all of it Roblox starting up).
- **Roblox on its home screen:** hands the server to the open Roblox, with no restart (about 1 s). Each Roblox has its own link key, and the app learns it in the background, starting about 3 s after that Roblox opens (also when the app runs as administrator). Until it's learned, right after Start sniping or after Roblox restarts, the link goes by Roblox's slower helper instead (about 3 s). If Roblox refuses the app's own message twice, the helper is used for that Roblox from then on.
- **Roblox in a game:** leaves first, and waits up to 2 s for Roblox's log to say it's leaving before it hands the server over, so the link is there the moment the old game is gone. If Roblox isn't leaving by then, the link goes by Roblox's helper as before.
- **Roblox in a game:** brings Roblox to the front (also when it's minimized, fullscreen or a small window) and leaves through Roblox's own menu: Esc, then L once the menu is up, then Enter on "Are you sure you want to leave?". If Roblox doesn't leave within 20 s, it stays open and the snipe waits. When you leave the game yourself, the queued server link is sent to the selected Roblox client. If Roblox exits first, the selected client launches with that link.
- **Roblox loading into Sol's RNG:** the app leaves through the menu right away; the menu works on the loading screen too.
- **How fast a snipe was** is counted from the moment the app sees the message to Roblox's **join request**: that's when your place in the server's queue is decided. Loading into the world comes after and isn't counted.
- **Roblox in front:** it comes in front of any app, maximized or not, even while you're typing. Only Roblox's window is touched: nothing is minimized, moved or hidden, and no key ever goes to another app.
- **Roblox doesn't confirm the link handoff:** the running client is left open and the status remains unconfirmed. The app does not restart Roblox just because a log marker is missing.
- **While it does this (a few seconds), your key presses and mouse clicks are held back** so they can't interrupt it. The mouse still moves. This stops on its own once Roblox has the server (after 8 seconds at most).
- **Two or more Roblox open (multi-instance):** the snipe uses the account chosen in **Accounts**. Only that account's Roblox is replaced; the others stay open.

### ✅ Biome check: TRUE or BAIT

After each join (snipes, Quick join, Test join), the app reads which biome the server really has from Roblox's log and compares it with the snipe's biome.

- **No Bloxstrap needed.** Sol's RNG writes the current biome into Roblox's log, and the app reads it from there. If no biome shows up within 180 s, Home says Roblox gave no answer.
- **It takes about 8–30 s.** Roblox writes that line whenever the game updates it, not right away. Until then, Home says **Checking the biome…**.
- **Where it shows:**
  - **Home**, in Recent snipes: "TRUE - Starfall is in the server" or "BAIT - the server shows NORMAL", with the seconds after joining.
  - **A notification**, silent (the snipe already played its sound), that stays 20 s, longer than other cards.
  - **History**, in the snipe's detail: "in game: NORMAL (bait)".
  - **The snipe bot's post** gets one line, "Checked in game: NORMAL (bait)". Nothing new is posted.
- Roblox's biome name is matched to your biomes with your keywords, the same way as Discord messages. A name none of them matches (NORMAL, RAINY, the Japanese-named biomes…) is shown as Roblox writes it.
- Quick join and Test join have no snipe to compare with, so you see the biome that's there. Jester, Void Coin and Rin aren't biomes, so you see the biome without TRUE or BAIT.
- If you leave or join another server before the answer comes, that answer is dropped.

### 🚀 Faster snipes (Settings → Sniping → Faster snipes)

- **Check links with your Roblox login** (on): while the app gets Roblox ready, it asks Roblox where the snipe's link goes and sends Roblox the server's direct address, so Roblox skips that step (about 0.3 s faster). It never waits for the answer: if Roblox is slow, the normal link is sent. It uses the Roblox login saved on this PC. The login only goes to Roblox, and is never saved, shown or logged. An expired link is still tried.
- **Second Roblox at home (fastest)** (off): a second Roblox on the same account waits at the home screen, behind your game. A snipe joins with it, so you never leave your game first (about 1–2 s faster). The moment it's joining, your old game Roblox closes (otherwise Roblox would put it back in and kick the new one). About 20 s later, a new home Roblox opens behind your game for the next snipe.
  - Turn it on, then start sniping. If Roblox was already open, close it once and open it again: the app has to be running before Roblox starts.
  - The second Roblox runs from a second Roblox folder made of links to the real one (no copy, no extra disk space). Old ones are removed after a Roblox update.
  - It uses more PC memory, and only works with Roblox Player (not the Microsoft Store Roblox). Roblox treats running two Roblox at once as against its rules (a form of exploiting) and is working to block it. Froststrap removed its own multi-instance option for this reason. Use it at your own risk; it can stop working after a Roblox update.
  - The status under the switch says what it's doing (Ready, Starting…, or what's needed).

---

## 🔔 Notifications and sound

- Notifications are small cards at the **top-right of the monitor Roblox is on**, above Roblox (also in fullscreen). They never take focus, and clicks go straight through them.
- A snipe card says **Joining…**, then updates to **Join request in 3.9 s** (the time until Roblox asked to join the server, not until the world loaded) or why it didn't join. Its edge has the biome's color.
- When the link reaches your open Roblox, the card says **Joining Starfall…** and stays while Roblox joins. If Roblox hasn't asked to join 10 s later, it says **Still connecting (possibly in a queue)**: a full server makes you wait in line, but Roblox doesn't write your place in line anywhere the app can read, so it can't show it. The card stays up until Roblox is in (then it shows the join result), you close Roblox, or you press Stop sniping. Cards can't be clicked, so there is no close button.
- At most 3 cards show at once; the same event updates its card instead of adding another.
- The sound plays for snipes and problems (failed join, Discord or Roblox trouble), once per burst. The biome check (TRUE or BAIT) is silent.
- **Settings → Notifications:** turn notifications on or off, sound for snipes, volume, how long cards stay (3–10 s), Do Not Disturb, and quiet hours (cards still show, no sound).
- **Notification transparency and blur:** Settings → Notifications has Transparency and Blur sliders (with a Preview button) affecting only the notification cards. Defaults: 50 % transparency and no blur; the frost deepens smoothly 0–100, and a BAIT card has a red left bar.
- **Per biome:** in **Keywords**, each biome has its own Notification and Sound switches.
- Order: Do Not Disturb beats quiet hours, which beat the per-biome switches.
- Nothing is shown while Windows is locked (it's still in History).

---

## 📜 History

- Every snipe (the last 1,000, kept after restarts): time, biome, keyword, poster, whether you joined and how fast (**Join request 3.9 s**: the time until Roblox asked to join), your vote, duplicate.
- A snipe stays in History when the poster deletes their message; its detail panel says "poster deleted the message". A vote for a snipe that an older version had already dropped adds a small entry with the vote.
- **Search** by keyword or poster (**Ctrl+F**), and **filter** by biome, joined/failed, today or the last 7 days.
- The line above the list shows totals: snipes, % joined, average and best time to the join request, fallback restarts.
- Select a snipe to see its **join timeline**: detected → posted → left the old game → Roblox got the link → join request sent.
- **Right-click** a snipe: Open message, Copy server link, **Rejoin** (joins that server again; if the link no longer works, the notification says so).
- **Export CSV:** all snipes, or only those that match your filters.

---

## 🔑 Keywords

- The list on the left shows **Global** and each biome (switch + keyword count). Switch a biome on to snipe it.
- **Order matters:** when a message names two biomes, the first in the list wins: Glitched, Dreamspace, Cyberspace, Singularity, Radiant Forest, Lost Forest, Jester, Void Coin, Rin, then your own.
- **Singularity** isn't sniped when the message mentions a Starfall (`starfall`, `star fall` are on its blacklist), since those are usually people hoping for one.
- **Global → End words** (`gone`, `ended`, `end`, `over`, `dead`): a message saying one of these as a whole word isn't joined, because the biome is over. "Ends in 5 min" and "till the end" still count as live.
- **Same server:** you're never made to leave and rejoin the server you're already in:
  - a link that names a server (RoSeal, FishStrap, JoinRBX public) is compared with the server Roblox says you're in, however you got there;
  - a private-server/share link is recognised when the sniper joined through it in the last 15 minutes (a share link doesn't say which server it is, so a server you joined yourself through one can't be recognised).
- Select a biome to set its **Notification/Sound** switches, its **keywords** and its **blacklist**. Click **×** on a word to remove it; type and press Enter to add one.
- **Global** holds words that block a message for every biome.
- A keyword matches the **start of a word**: `sing` matches *sing*, *singu*, *singularity*, but not *using*. Misspellings, spaced-out letters, fancy fonts and colored text are handled.
- **Test a message:** paste a message and see whether it would be sniped and why (matched keyword, biome switched off, which blacklist word blocked it). It never joins.
- **+ Add category** for your own categories. **Export/Import** to share keywords.

---

## 🌐 Servers

- Each watched server: on/off switch, name, channel count and when its channels last had a message. Click the ID to copy it; **Edit/Delete** appear when you hover.
- **Add server**, or **Add from link**: paste a channel link (Discord: right-click the channel → Copy Link) and the server and channel are filled in.
- **Check access** (while sniping): shows for each channel whether your Discord account can read it (not in the server / channel hidden / no permission).
- Changes apply right away, even while sniping.

---

## 👤 Accounts

- **Save current account**, then **Switch** between saved accounts with one click. Drag accounts to reorder them; add a short **Note** to each.
- Switching applies the next time Roblox starts (the next snipe restarts it). A banner shows while a switch is waiting, with **Cancel switch**.
  - Works with Roblox Player from roblox.com, including Bloxstrap, Fishstrap and Froststrap installs. The Microsoft Store version isn't supported for saved-account switching.
- **Open Roblox windows** lists each open Roblox with its account and state. The account only shows once that window has joined a game; before that it says **Unknown** (never a guess).

---

## 🤖 Snipe channel & vote buttons

Every snipe is posted to the shared snipe channel by the bot and pings the snipe role.

- Each snipe is posted **once**, even if many people catch it. If two apps post at the very same moment, the newer post removes itself.
- The post goes out the moment the snipe is found, while Roblox is still joining.
- If the poster edits or deletes their message, the bot replies with an alert.
- Every snipe post has three buttons. **Anyone with the voter role** can use them (one vote per person per snipe; changing your vote replaces it):
  - **Mark as Real** / **Strike as Bait:** counted the moment you click, with no "Are you sure?" step and no extra message. The bot edits its snipe post in place with one **Votes** line (e.g. ✅ Confirmed real by @A, @B (2) / ❌ Bait, reported by @C (1)) that later votes update. If the post was deleted or can't be edited, the vote is still saved and nothing else is posted.
  - **Blacklist User:** the sniper ignores their messages from now on, **in everyone's app**. The button then becomes **Unblacklist User** to undo it.
- Every post also shows the **poster's record**: how many of their snipes were voted real or bait. Each snipe counts once (by its first vote), however many people voted.
- **Blacklist / Unblacklist:** the bot asks "Are you sure?" privately; press **Confirm** to apply it.
- Votes and the blacklist are shared by every app: the bot keeps them in a private thread ("bot data") in the snipe channel that members can't see.
- **Duplicate link:** If someone else posted the same server link in the last 30 minutes, the bot adds a **Duplicate Private Server URL** card.

To check that the bot works, use **Send Test Message** in **Settings → Discord**.

---

## ⚙️ Settings

- **Search settings** (top left, or **Ctrl+F** in Settings): type part of a setting's name; it jumps there and highlights it.
- The bottom of the sidebar shows whether you're sniping, with a **Start / Stop** button on every page.

- **Sniping:** auto join, pick the Roblox version automatically, bring Roblox to the front (nothing else is minimized), pause after a snipe (it stays paused until you press Resume; while paused nothing is joined, not even a snipe that was waiting for you to leave your game), ignore replies, link types (RoPro, JoinRBX, RoSeal, FishStrap), and **Test a message**. **Quick join** is on Home; paste any text with a Roblox server link and it joins without posting.
- **Appearance:** theme (**Onyx**, the black one, by default; Dark, Ash, Cozy, Light, or follow Windows), accent color, background (**Solid** by default, Galaxy, or a picture; add your own with **Custom**), gradient, stars, still background, reduce animations, transparency (0-100 %) and blur (0 = the picture stays sharp) for pictures and the galaxy: the top bar, sidebar, main panel and cards turn into frosted glass, font (**Inter** by default) and size.
- **Notifications:** see above.
- **Hotkeys:** join a random server, pause, toggle the sniper; hold keys to skip loading screens and the play button (only while Roblox is in front).
- **Discord:** your token, the snipe bot (Reconnect, Send test message), **Check permissions**, open links in the Discord app.
- **Miscellaneous:** what the × button does, Advanced mode, **Start with Windows** (optionally minimized to the tray), **Update when the app opens**. Start with Windows is a Task Scheduler task named "Da Biome Sniffer", so the app starts with admin rights at sign-in without a UAC prompt. An old Start with Windows entry from before 4.6 is moved there automatically.
- **Logs:** the last 5,000 lines the app logged this session, including what it logged before you opened the page: search box, Info / Warnings / Errors filters, Clear, Export and Open folder. Every line names the app version (like `V4.19.0`).
  - **"Snipe bot online"** is the bot that posts snipes; it starts with the app. Sniping itself starts at **"Sniper Started"**, and **"Sniper Stopped"** says why in brackets (you pressed Stop, sniping was started again, or the Discord connection closed). A Start that didn't happen says why too ("no Discord token yet", "no Roblox version chosen yet").
  - **"Sniper paused"** and **"Sniper Unpaused"** say why in brackets (after sniping a biome, the pause hotkey, you pressed Resume). A snipe that arrives while paused gets a "Skipping message … the sniper is paused (…); not joined" line, and a message that is read but not joined says why ("no keyword of a biome you snipe", "its link can't be joined").
  - **"Fast Join at start"** says which Roblox is open, where it is and whether its link key is known. While sniping, each Roblox that opens gets "watching the open Roblox", then "the open Roblox's link key is learned (X s)" once it is.
  - **"Snipe timing"**: after each join, one line with every step in milliseconds after the app saw the message: lookup start · lookup done · first leave key · Roblox leaving · link handed · Roblox link received · join request. A "-" means that step didn't happen (no game to leave, or not a share link). Roblox's own times come from its log, which can run up to about half a second behind your PC's clock.
- **Advanced:** choose Web Roblox, an installed bootstrapper such as Froststrap, or Roblox for Windows (Microsoft Store) when installed. Web and bootstrapper selections apply to this app's Roblox link launches and are kept across Roblox updates. The Store choice uses direct package activation and does not change the system protocol handler. **Turn off** clears the selection and restores the normal roblox:// handler. Saved-account switching is not supported by the Store app.
- **Diagnostics:** setup checklist (including **Roblox links**: if they point to a removed program, such as an uninstalled Froststrap, press **Fix**; Home shows the same as a **Fix now** banner), performance, **Copy diagnostics report** (never includes your token or logins), **Back up / Restore** (settings, keywords, servers, history and your account list; your token and Roblox logins are never included).

---

## ⌨️ Keyboard shortcuts

- **Ctrl+1 … Ctrl+7:** Home, History, Keywords, Servers, Accounts, Settings, About.
- **Ctrl+Enter:** Start / stop sniping.
- **Ctrl+F:** search History (or Logs, when you're on Logs).
- **Esc:** close a dialog.

---

## 🩹 Troubleshooting

- **"Your Discord token isn't valid any more":** tokens change when you log out or change your Discord password. The app checks your token when it opens and while sniping, and shows this banner when it stops working. Click **How to get a new one**, then paste the new token in **Settings → Discord** (the banner goes away right away).
- **It doesn't join anything:**
  - Use **Test a message** on the message: it tells you exactly why.
  - Check the biome is switched on in **Keywords**, and the channel is in **Servers** (use **Check access**).
- **Something went wrong:** Settings → Diagnostics → **Copy diagnostics report**, and send it to the developer. Never send your token.
