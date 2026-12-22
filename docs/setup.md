# Hellrider — first-time setup

Follow these in order. Steps 1–3 are one-time system setup; after that it is
`run.bat` and you're live.

## 1. Python

Python 3.13 (64-bit) is already installed on this PC — nothing to do.
(For a fresh machine: install Python 3.12 or 3.13 from python.org and tick
**"Add python.exe to PATH"**.)

## 2. VB-Audio Virtual Cable  ← the one thing still missing

This is the virtual microphone Discord will listen to. Install only the
**base VB-Cable** (one device pair), not the A+B / C+D packs, not VoiceMeeter.

1. Download VB-Cable from https://vb-audio.com/Cable/ (VBCABLE_Driver_Pack).
2. Extract, right-click `VBCABLE_Setup_x64.exe` → **Run as administrator** → Install.
3. **Reboot.**

## 3. Configure the cable to 48 kHz

1. Press Win+R, run `mmsys.cpl`.
2. **Playback** tab → `CABLE Input` → Properties → Advanced:
   - Default format: **2 channel, 24 bit, 48000 Hz**
   - Tick both "Exclusive Mode" boxes.
3. **Recording** tab → `CABLE Output` → Properties → Advanced: **48000 Hz**, same boxes.
4. Optional declutter: Settings → System → Sound → All sound devices →
   disable GoXLR channels you never use (e.g. Game, Stream Mix 2). Hellrider
   finds its devices by name, so this cannot break anything.

## 4. Install Hellrider

Double-click `install.bat`. If you did not run it as administrator, add the
firewall rule for the phone UI once, from an **administrator** PowerShell:

```
netsh advfirewall firewall add rule name="Hellrider" dir=in action=allow protocol=TCP localport=8787 profile=private
```

## 5. First run

1. Double-click `run.bat`. It first stops any Hellrider that is already
   running (so a stuck or forgotten instance can never hold the port or the
   devices), then starts fresh **in the background** and opens the UI in
   **Hellrider's own window** (not a browser tab, so closing Firefox never
   takes the interface with it). It is an ordinary Windows window with an
   ordinary title bar; closing it keeps the app running - tray → Open UI
   brings it back. Right-click the title bar for *Always on top*. Its size,
   position and pinned state are remembered. `run.bat --browser` uses the
   default browser instead. The small black window closes by
   itself after a few seconds; from then on the only trace of the app is the
   tray icon next to the clock (colour = engine status: green ok, amber
   setup/reconnecting, red error). There is no console window to close by
   accident: closing the browser never stops the app, and the only way to
   stop it is tray → **Quit** (or running `run.bat` again, which restarts it).
   Everything the app has to say goes to the log — tap the status dot →
   Diagnostics → **Open full log**, or open `logs\hellrider.log`.
   If something goes wrong at start-up the window stays open and shows the
   last log lines; `run.bat --console` runs the old visible mode for debugging.
2. Open the UI (tray → Open UI, or http://127.0.0.1:8787).
3. Tap the **status dot** (top-left) — all three devices should read `ok`:
   - capture: `Chat Mic (TC-HELICON GoXLR Mini)`
   - broadcast: `CABLE Input (VB-Audio Virtual Cable)`
   - monitor: `Sample (TC-HELICON GoXLR Mini)`
   If a different GoXLR channel should be your monitor, change it in
   Settings → Audio devices.

## 6. Wire up Discord

1. Discord → User Settings → Voice & Video:
   - **Input device: `CABLE Output (VB-Audio Virtual Cable)`**
   - Output device: your usual GoXLR channel (unchanged).
2. Voice Processing — turn **OFF**: Noise Suppression (Krisp), Echo
   Cancellation, Automatic Gain Control, Advanced Voice Activity. Set
   **Input Sensitivity manually and drag it to the far left**: Discord then
   transmits everything Hellrider sends, so soft music and quiet sound
   effects are never cut. Krisp will otherwise destroy pitched voices and
   soundboard audio.
3. Because Discord no longer gates anything, gate the **microphone** instead
   (typing, coughs, room noise): GoXLR app → Mic → Gate (threshold just above
   your typing, attack 10 ms, release 200 ms, attenuation 100 %), and/or
   Hellrider → Settings → Mic → Noise gate → *Learn room noise*.
4. In Hellrider: Settings → **Test tone → Discord**. Discord's input meter
   (Voice & Video → Mic Test / input sensitivity bar) must move. If it does,
   Discord is hearing Hellrider.

## 6b. Latency (optional, worth five minutes)

Hellrider itself can run at roughly 20–40 ms mic-to-Discord. Two things get
you there:

1. Settings → Audio → Latency → **Low latency**. This opens the microphone and the
   cable in *exclusive* mode — Windows' mixer is bypassed and nothing else on
   the PC can use those two endpoints while Hellrider runs (your headphone
   channel stays shared). If a device refuses, Hellrider falls back to shared
   mode on its own and says so in Diagnostics. If it crackles, choose
   Balanced instead.
2. VB-Cable keeps its own buffer, which by default is larger than everything
   Hellrider does combined. Open the **VB-Cable Control Panel**
   (`VBCABLE_ControlPanel.exe` in the folder you installed it from), and under
   **Options** lower the **Max Latency** to the smallest value that stays
   clean — 1024 samples is a good target.

The number next to the meters is the live estimate. Discord adds its own
40–80 ms on top, and its video runs later than its audio, so on camera your
voice arrives before your lips regardless — the app's latency matters for
your own monitoring and reaction time, not for Discord's lip-sync.

## 7. Hear yourself

Turn **PREVIEW** on in the top bar and talk: you hear yourself (with the
active effect) in the headphones via the GoXLR Sample channel. Preview mode
`private` (default) means the table hears your *dry* voice while you audition
a character; switch to `live` in Settings when you want monitoring during play.

## 8. Phone

1. Make sure the phone is on the **same Wi-Fi** (not guest Wi-Fi, not mobile data).
2. Scan the QR: tray → "Show phone QR", or Settings → Phone.
3. In the phone browser menu choose **Add to Home Screen** — it launches
   full-screen like an app.
4. Set **Tap behaviour** (toggle vs hold) per device in Settings — the phone
   and the PC each remember their own choice.

## 8b. YouTube Music through Hellrider (optional)

Hellrider plays YouTube Music itself, on the channel its music bot listens
on, and ducks Discord's copy under your voice. One step: **Settings > Music >
Sign in to YouTube Music**, with the Google account you use there. Without
it the music plays too, with advertisements and without your playlists.

Settings > Music > *YouTube Music is played by* can hand the playing back to
the YouTube Music Desktop app. That takes three one-time steps:

1. **YouTube Music → Settings → Integrations**: turn on **Companion Server**
   and **Enable companion authorization**. In Hellrider press **Connect to
   YouTube Music** (the strip at the top of the soundboard, or Settings →
   Music). A code appears; click **Allow** in YouTube Music. The
   authorization toggle switches itself off afterwards - that is normal.
2. **Windows → Settings → System → Sound → Volume mixer**: set YouTube
   Music's *Output* to **Game (TC-HELICON GoXLR Mini)** (any channel nothing
   else uses). You keep hearing it through the GoXLR - the Game fader is now
   your music knob.
3. Hellrider → Settings → Music → *Music from*: **Game**. Discord hears the
   music through the music bot (§8c) while it is in a voice channel. Set
   *Music level in Discord* while a player tells you how loud it is; *Duck
   depth* -8 dB means the music drops 8 dB whenever you speak and comes back
   about a second after you stop.

The strip shows the track, play/pause/skip, the YouTube Music volume (what
you hear) and the Discord level; the **Music** tab has search, recently
played, your playlists and the queue. Scenes can start a playlist.
The bot carries it in stereo at the channel's bitrate.

### Your volume vs. Discord's

The loopback carries YouTube Music's own volume, so Hellrider undoes it on
the way to Discord: the **You hear** slider (YouTube Music's volume) never
changes what the players get; **Discord** (Settings → Music → Music level
in Discord) is the only knob for them. Muting YouTube Music itself still
mutes everyone - the strip warns. For a private mute, either use the GoXLR
Game fader/mute, or turn on Settings → Music → **Hellrider plays the music
in my headphones**: then YouTube Music is pinned to 100 %, Hellrider mixes
the music into your headphones at its own level, and the ear button in the
strip mutes it for you alone. (Untick Game → Headphones in the GoXLR app
first, or you hear it twice.)

### The GoXLR fader as the music knob

With **GoXLR Utility** running (the community driver app; its API is on by
default), the fader assigned to the Music channel sets YouTube Music's
volume and its mute button mutes YouTube Music. Settings → Music → *GoXLR
fader* shows the connection and lets you pick another channel. Hellrider
never changes anything on the GoXLR itself - your profile stays yours.
Muting there mutes for everyone (Discord included), as you asked.

Channel plan that works: YouTube Music → **Music** (the tap captures it),
browsers and everything else → **System**, and Hellrider's *Headphones*
output (Settings → Audio) on a channel that is **not** the one the tap
captures - otherwise the loopback would pick up your own voice monitor
and send it to Discord. Hellrider refuses that combination with a message.

## 8c. The music bot: how Discord hears the music

A bot joins the voice channel as its own participant and streams the music
in **stereo at the channel's bitrate**, untouched by voice processing. It is
the only way the music reaches Discord: while the bot is in a channel the
players hear it, when it leaves they do not. One-time setup, about five
minutes:

1. **discord.com/developers/applications** → *New Application* → name it
   (e.g. "Hellrider Music") → left menu **Bot** → *Reset Token* → copy the
   token. On the same page turn on **Server Members Intent** (under
   Privileged Gateway Intents) and save.
2. Left menu **Installation**: under *Authorization Methods* tick **Guild
   Install** and untick *User Install* (a voice bot is a server add-on, not
   a user app - "Invalid scopes provided for user installation" means this
   is the wrong way round). Under *Guild Install* choose scope **bot** and
   permissions **Connect**, **Speak**, **View Channels**, save, and open
   the **Install Link** shown on that page; pick your D&D server,
   *Authorise*. (The OAuth2 → URL Generator works too: after ticking `bot`
   set *Integration Type* to **Guild Install**.)
3. Hellrider → Settings → **Music** → *Music bot*: paste the token → *Save token*. Within a few
   seconds the bot is "online" and the voice channels of your server are
   listed. Tap **your own name** in the member list so a session
   routine's `bot join` (and the deck's bot key) can find the channel you
   are in, and press **Make home** on the D&D channel: that is
   where `bot join` goes when you are not in a voice channel. **The bot
   only ever joins when told** - *Join*, `bot join`, or the deck key, and
   Discord hears the music only while it is in a channel.
   Coming online is not an order: after a PC boot it sits in the server,
   out of every channel, until you send it in. Once sent, it goes back to
   that channel if Discord drops it; *Leave* (or `bot leave`) keeps it out. *Stop the bot* is the power switch — the Session tab's
   Start routine switches it on and the End routine off again.
4. In Discord: right-click the voice channel → *Edit channel* → **Bitrate**
   as high as your boosts allow (96 kbps free; 128/256/384 with boost
   levels 1/2/3). The bot encodes at exactly that rate.

Players can set the bot's volume for themselves (right-click the bot in
the channel). The token is stored in `data\settings.json` and included in
backups - treat backups like a password.

## 8d. v2.0 - one window for everything

The window has these sections (*Voice changer* and *Session* via the ⋯ button):
**Voice changer** (voices, sounds, scenes),
**Music** (search YouTube Music - songs, albums, playlists, artists - plus
recently played, your playlists and the queue), **GoXLR** (the complete
GoXLR Utility interface, embedded), **Mixer** (every app that is playing,
grouped by GoXLR channel, with volume, mute and *Remember* rules that
re-apply a level whenever that app starts) and **Session**.

**Session** holds two routines, *Start D&D session* and *End D&D
session*: plain text, one action per line, run with the button or from
the Stream Deck (`/trigger/session/start`, `/trigger/session/end`). The
action list is shown on the page; `bot join` switches the bot on if
needed and joins you, `bot off` leaves and switches it off; `open` URLs
go into one new browser window that `close urls` closes again; `close
"obsidian"` closes a program's windows (and kills it after 8 s if it
will not); `run "…"` is any command line. Every step reports ok/failed;
a failed step never stops the rest. The full language is in
`user-guide.md` §8.

**Helpers at startup** (Settings → System): Hellrider starts the GoXLR
Utility service and YouTube Music itself if they are not running, closes
the Utility's own viewer window (the GoXLR tab shows the same page) and
hides YouTube Music into its tray icon - turn on *Hide to tray on close*
in YouTube Music's settings for the cleanest hide. You can then remove
both from Windows startup and boot straight into Hellrider.

## 8e. Your own Discord on the deck (optional)

Mute, deafen, camera, leave the voice channel, join one: those keys are not
part of Hellrider but a standalone UlanziDeck plugin that talks to the
Discord app on this PC by itself, so they work whether Hellrider is running
or not.

```
.venv\Scripts\python tools\install_ulanzi_plugin.py --only discord
```

Restart UlanziDeck; **Hellrider Discord** appears in the action list. Discord
refuses all five to a program until you have allowed it once - any key's
settings panel walks through it: add `https://localhost/` under *OAuth2 ->
Redirects* of your Discord application (the bot's is fine), paste its
Application ID and Client Secret, press *Allow this plugin in Discord* and
say yes. The details are in
`tools/ulanzi-plugin/com.hellrider.discord.ulanziPlugin/README.md`.

## 9. Session checklist (30 seconds before the table arrives)

- Tray icon present and green (if it is missing, run `run.bat`).
- Discord input = `CABLE Output`, Krisp off.
- Test tone moves Discord's meter.
- Preview on, say a line as Zariel, preview off.
- Phone UI loads.
Roll initiative.
