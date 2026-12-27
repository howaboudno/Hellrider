# Hellrider — user guide

Everything on screen, what it does, and what it does to the audio. Read
`setup.md` first if the app is not installed yet; `voice-editing.md` is the
deep dive on tuning voices; `troubleshooting.md` when something is off.

Contents

1. [What Hellrider does](#1-what-hellrider-does)
2. [The window](#2-the-window)
3. [The top bar](#3-the-top-bar)
4. [Voice changer tab: voices, sounds, scenes](#4-voice-changer-tab)
5. [The player and the Music tab](#5-music)
6. [GoXLR tab](#6-goxlr-tab)
7. [Mixer tab](#7-mixer-tab)
8. [Session tab and the routine language](#8-session-tab)
9. [Settings, tab by tab](#9-settings)
10. [Diagnostics](#10-diagnostics)
11. [Tray icon, run.bat](#11-tray-runbat)
12. [Keyboard shortcuts](#12-keyboard-shortcuts)

---

## 0. Editions

There are two builds of the same app:

- **Hellrider** (this guide): everything — voices, soundboard, scenes,
  YouTube Music into the call, the Discord music bot, the GoXLR tab, the
  Windows mixer and the session routines.
- **Hellrider Lite**, for a friend who just wants to sound like a goblin:
  the voice changer, the soundboard (with scenes) and the Windows mixer.
  No YouTube Music, no bot, no GoXLR, no routines, and a shorter setup —
  its own guide is `docs/setup.md` inside that package. Build one with
  `.venv\Scripts\python tools\package_lite.py`, which writes a complete,
  standalone `..\Hellrider-Lite\` folder and a zip beside it; nothing in
  it touches your own install. A `lite.flag` file next to `run.bat` is
  what makes a copy Lite (or `run.bat --lite`).

## 1. What Hellrider does

```
GoXLR Chat Mic ──► noise gate ──► voice chain (or dry) ──► CABLE Input ──► Discord (your "mic")
                                        │                      ▲
                                        │  soundboard ─────────┤  (both mixed into the same feed)
                                        ▼
                                  headphones (GoXLR channel): PREVIEW copy, soundboard copy

Hellrider's player ──┬─► GoXLR Music channel ──► you hear it, at your fader
                     └─► Discord bot (stereo), always at full level, ducked under your voice
```

Three audio devices, always: the **microphone** (capture), the **cable**
to Discord (broadcast) and your **headphones** (monitor). Everything you
send to Discord — your voice, a character voice, sound effects —
leaves through the cable, so Discord sees one microphone. The headphones
get their own mix so you can hear a voice before the table does.

Nothing leaves the PC except the Discord bot's audio (if you use it) and
YouTube Music. With a Hue Bridge paired, Hellrider also talks to that bridge, inside your home. No accounts, no telemetry.

## 2. The window

`run.bat` opens Hellrider in its **own window**: an ordinary Windows
window (no browser tab to close by accident) in a program of its own, so it
keeps responding whatever the audio engine is doing.

Everything a window normally does works, because Windows does it: drag the
title bar, drag any edge or corner, double-click to maximize, drop it against
a screen edge, hover the maximize button for Snap Layouts, and **Win+Left /
Right / Up / Down**. Hellrider on one half with Discord on the other is
Win+Left; on a 1080p monitor that is 960 px each, where the app keeps its
two-column layout (voices beside the soundboard) with the scenes column
moving underneath.

**Right-click the title bar** (or press Alt+Space) for two extras:

| menu item | does |
|---|---|
| Always on top | the window floats over Discord and the game. Remembered. |
| Reload interface | reloads the page, if it ever misbehaves. The audio is not touched. |

The **×** only hides the window: Hellrider never quits from it, and the tray
icon's *Open UI* brings it back. Quit is in the tray menu.

Size, position, maximised and pinned state are remembered between runs; a
size remembered from a bigger screen is trimmed to fit the one it opens
on. Only this window gets in, and a browser window
that Hellrider itself opened; any other page is refused.

Under the title bar: the **top bar** (status, big controls, meters,
settings), the **section tabs** (Hellrider · Music · GoXLR · Mixer ·
Session), the **music strip** (whenever YouTube Music is around), and the
section itself. Toasts (short notices, some with **Undo**) appear bottom
right, at most three at a time.

## 3. The top bar

**Status dot** (far left): green = all three devices running; amber =
setup needed or reconnecting; red = a device gave up. Tap it for
Diagnostics (§10).

**Connections**: one lamp each for *goxlr · music · bot*. While the voice
changer is used, or when one of them has a problem, also *mic · cable ·
phones* (audio devices) and *drops* (underruns since start, amber while new
ones arrive). Hover for details; tap for Diagnostics. A phone shows the
status dot only.

**What you listen on**: the output, a mute and the master volume. With a
GoXLR that is its headphones, after everything has been mixed. Without one,
or while Windows plays to another device, it is Windows' default output.
Discord never hears a difference.

**Gear**: Settings (§9).

The rest of the bar belongs to the voice changer. It is there on the Voice
changer tab, and on every tab while a voice, the preview or a looping sound is
on. The meters and the latency stay on the Voice changer tab.

**Discord hears**: the one thing that must never be ambiguous. It names
what is going out right now — *No filter* (your own voice), a character,
or *No filter* in amber while you preview a character privately. It
flashes on every switch.

**NO FILTER** (Space): back to your own voice, with the crossfade. Lit while
you are dry.

**MORPH** (M): while lit, every voice switch uses the long *morph time*
(Settings → Voices) instead of the voice's own crossfade — for
transformation scenes.

**PREVIEW** (P): hear yourself, with the active voice, in the headphones.
In *private* preview mode (the default) the table keeps hearing you dry
while you audition; in *live* mode they hear what you hear.

**STOP ALL** (Esc): fades every playing sound out in 20 ms.

**IN / OUT meters**: microphone level and the level going to Discord.
The small lamp after IN is the noise gate (green = open); the red block
at the right end of a meter means it clipped in the last second.

**Latency**: the delay this app adds, microphone to Discord (green ≤ 60 ms,
amber > 120 ms). Discord adds its own 40–80 ms on top.

## 4. Voice changer tab

*Music*, *Mixer* and *GoXLR* are always there; **Voice changer** and
**Session** are shown when you ask for them, with the **⋯** button at the end
of the tabs (or gear → Theme → *Tabs*). The big *NO FILTER* row belongs to the
voice changer too: it is on its tab, and anywhere while a voice, a sound or
the preview is on.

Two columns (Voices, Soundboard) plus an optional third (Scenes: the
**Scenes** button in the soundboard header, or S). From 1280 px the scenes
are that third column; narrower — a half-screen window — they sit
underneath, full width. Below 900 px the three become segments
at the top and you see one at a time.

### Voices

Every row is a voice. **Tap** switches to it (tap again = back to your own
voice); in *hold* mode (Settings → Controls) it is active only while
pressed — push-to-voice. Rows are grouped:

- **Favourites** (starred voices) come first and get the keys **1–9**.
- **Recent** shows the last four non-favourite voices you used — NPCs
  recur within a session.
- then the groups: *General fantasy*, *Descent into Avernus*, *Custom*
  (yours), or any group name you type into a voice's editor. The pencil
  on a group header renames the group.

On a row: the **ear** plays your recorded test line through that voice,
headphones only, without switching Discord over (record the line once in
Settings → Mic); the **star** favourites it; the **chevron** opens the
editor (`voice-editing.md`). The active voice shows an **INTENSITY**
slider (0 % = you, 100 % = as designed, up to 150 %) and a thin level bar
that follows your output. Chips: *edited* (a built-in you changed),
*custom*, and the voice's own crossfade time if it has one.

Drag rows to reorder (desktop, toggle mode); dropping onto another group
moves the voice into it.

### Soundboard

**Add sounds** or drop wav / flac / ogg / mp3 files anywhere on the page
(≤ 20 MB, ≤ 60 s each). On import a clip is decoded to 48 kHz mono,
**auto-trimmed** (leading and trailing silence cut, 10 ms / 40 ms of air
kept) and **loudness-matched** (its loudest 400 ms lands at −16 LUFS,
peaks capped at −1 dBFS) so impacts and drones sit together. The
original file is kept so trims can be redone.

A row: tap plays it (both to Discord and to your headphones); tapping
again while it plays **stacks** another copy (or restarts it — per clip,
in its editor). The little **waveform** is a seek bar: click inside it to
play from that point. In hold mode the clip plays while pressed and fades
out on release.

The **now-playing dock** appears above the list while something plays: one
row per playing copy with elapsed time, a progress bar, its own volume
slider (−24…+12 dB, live), a **loop** toggle, **stop** (uses the clip's
fade-out) and **stop now** (instant). Playing clips show a *playing* chip
(×2, ×3 when stacked) and a progress line.

Editor (chevron): name, category (type a new one to create it; the pencil
on a category header renames it), colour, icon; **Trim** with two handles
on the full waveform (grey = cut) and *Auto-trim again*; **Gain trim**,
**Retrigger** (overlap / restart), **Loop** (ambience: plays until
stopped), **Fade-out on stop** (0 = instant, up to 5 s); Stop, move
up/down, Delete (the toast offers Undo; the deleted clip is purged
45 s later).

### Scenes

A scene is one tap that does several things: switch to a voice (or to
your own), play up to 8 sounds, optionally start a YouTube Music playlist,
with its own crossfade time. **New** creates one with the current voice;
the editor picks the rest. Scenes are big one-line pills; tap fires them.
Every scene also gets a Stream Deck URL and can be a global hotkey.

## 5. Music

### The player

Floats at the bottom of every tab while YouTube Music is there:
whole on the Music tab, small on the others. The arrow at its right end
changes that until you change tab. Cover and title (tap: the Music tab),
then:

- the **heart** likes the song, **Add to playlist** puts it in one of your
  playlists or a new one, **Start a mix** plays a mix made from it;
- **shuffle, previous, play / pause, next, repeat**, and the position in the
  song (drag to seek);
- **You hear** — how loud Hellrider plays the music to you. The GoXLR's Music
  fader comes on top. It never changes what the players get, and neither does its mute button;
- **Discord** — how loud the music bot plays in Discord (−40…+12 dB; the
  same value as Settings → Music → *Music level in Discord*);
- the **duck** lamp lights while your voice pushes the music down;
- **Join** / **Leave**, far right: sends the music bot into the voice
  channel you are in (or its home channel), switching the bot on if it is
  off, or takes it out again. While the bot is in a channel, the button shows
  which one. Only on the whole player; the small one stays small.

The line on top says where the music goes and when something is off: the
bot in its channel, or not in one (only then does Discord hear the
music: **Join**), the bot not set up, the bot
starved.
While the player is not ready, it is on the Music tab only and says why.

### The Music tab

Left, finding something: **Listen again** (the songs you play most, lately),
**Mixes for you** (a mix for each artist you play most, made from your
favourite song of theirs), **your playlists** and what you **recently
played**, or the results of a **search** (songs, albums, artists, playlists). Tapping a
song plays it; tapping a playlist, album or artist opens it. **Back** returns.
The search starts while you type and shows a bit of everything; the buttons
above the results narrow it down. **Filter your playlists** does the same for
your own. *Keep on top* in a playlist's **⋮** pins it.
Right, **Up next**: tap a song to jump to it, drag it to another place (on a
touch screen by the dots in front), or **Save as playlist**.

*Listen again* and the mixes come from what Hellrider saw you play, not from
YouTube Music's own home page: YouTube Music gives that page only to its own
app. They get better as you play.

Every song has the heart, *Add to playlist* and *Start a mix* (with a mouse
they appear under the pointer), and a **⋮** button — or a right-click — with
everything: play, mix, like, add to a playlist, play next, add to the queue,
and in *Up next* remove from the queue.

### Your YouTube Music

Sign in once: **gear → Music → Your YouTube Music**. A window with YouTube
Music's own page opens; Hellrider never sees your password. With it you like any
song, add songs to playlists and see your own and followed playlists.

## 6. GoXLR tab

With a **GoXLR Mini**, Hellrider runs the GoXLR itself: Mixer, Microphone,
Routing, Lights and Profiles are on this tab, and no other GoXLR program
may run. (Switch: gear > Music > *GoXLR fader*.)

With a full-size GoXLR, or with that switched off: the complete GoXLR Utility interface, embedded (the Utility serves it at
`http://127.0.0.1:14564/`). It takes a few
seconds to draw the first time.
**Pop out** opens it in a separate window, **Reload** reloads the frame.
The status text says whether the Utility is reachable.

Hellrider itself never changes anything on the GoXLR. It only *reads* the
Utility's state: the fader assigned to the Music channel drives YouTube
Music's volume and mute (Settings → Music → GoXLR fader), and the mic
profile's gate/compressor values are shown beside Hellrider's own gate.

## 7. Mixer tab

**GoXLR faders** (with a GoXLR): the four faders under your hand, on the
same page. Moving one by hand moves it on screen, and the other way round.

**Apps**: every app that has sound open on any playback device, one row per
program, in five groups: **Games, Chat, Music, Browser** and **Other**. Each row
has a live meter, a volume slider (0-100 %), a mute and its two devices.

- **Rows keep their place.** Another device, silence or closing the app moves
  nothing. A closed app stays where it was, dimmed. A new app fades in at the
  bottom of its group.
- **A group has its own slider and mute.** The slider moves every app in the group
  and keeps the balance between them.
- **The ⋮ on a row** moves the app to another group and has **Remember** (the
  volume rule below). Hellrider guesses the group the first time and keeps yours.

**Devices** — the EarTrumpet half: every active playback and recording
endpoint with its own volume and mute, and two chips per row:

- **default** — what Windows plays to (or records from). One click moves
  everything that has no opinion of its own onto that device.
- **calls** — the *communications* device, which Windows keeps as a
  separate setting; Discord and Teams use it unless you tell them
  otherwise. Yours is a Stream Mix channel while the default is System,
  which is exactly the sort of thing this panel is for.

A lit chip is the current one and does nothing when pressed. The sliders
are the endpoints' own volume — the same ones behind the speaker icon in
the tray. Hellrider's own three devices are chosen by name in Settings →
Audio and never follow these, so switching a default cannot take Discord
off the cable.

**One app's own devices** — *Plays to* and *Listens to* under each app:
the Output and Input of Windows' Volume mixer page, and the same setting
(a choice made there shows here). *Default* follows the default
chips. Most apps move while they play; some need a restart, and an app
with a device picked in its own settings (Discord, OBS, many games) keeps
that one - the row then says so. An app is listed while it has sound open,
or records. Hellrider remembers the choice per program (**Remembered**),
which also survives updates that Windows takes for a new app.

**Volume rules**: ★ Remember stores the current level for that program
(by exe name). Whenever a session for that program appears — every time
it starts — the level (and mute, if you stored one) is applied once.
This is the "Valorant at 100 %, other games at 60 %" habit done for you.
**Remove** deletes a rule.

## 8. Session tab

Two routines, **Start D&D session** and **End D&D session**. Each is a
list of steps, and every step is a box: **Add step**, choose what it does,
then choose from your own voices, sounds, scenes, playlists, programs and lights.

- **Drag** a box to another place, or press the up and down arrow keys on its handle.
- The **switch** skips a step for now, **▶** tests that one step, **✕** removes it.
- A **red** box says what is wrong: its voice, sound or lamp does not exist any more.
- **Undo** takes back the last changes, one at a time.
- **Save** stores the routine, **Run** saves and runs it, **Test all** runs it as it
  is on the screen without saving.

While it runs, each step gets ✓ or ✗ on its icon, with the reason when it fails;
**a failed step never stops the rest** (the point is to get to the table). Only one
routine runs at a time.

**Edit as text** shows the same routine as text: one action per line, `#` starts a
comment, quotes go around names with spaces. The boxes read and write that text, so
you can go back and forth. A comment is a *Note*, a comment that is exactly an action
is a step that is switched off, and a line Hellrider does not know stays as it is.

Stream Deck: `GET /trigger/session/start` and `/trigger/session/end` run
the saved routines (see `stream-deck.md`).

### The routine language

| line | does |
|---|---|
| `bot join` | switches the Discord bot **on** if it is off (and waits up to 30 s for it), then joins the voice channel **you** are in — Settings → Music → tap your name — or, if you are not in one, its home channel |
| `bot leave` | leaves the channel and **stays out** (the bot stays online and does not rejoin its home channel until asked) |
| `bot on` | switches the bot on and waits until it is online; Settings → Music's switch follows |
| `bot off` | leaves and switches the bot off |
| `music play` / `pause` / `stop` / `next` / `previous` | transport (`stop` pauses — YouTube Music has no stop) |
| `music volume 40` | YouTube Music's own volume, 0–100 |
| `music playlist "Tavern ambience"` | plays one of *your* playlists (name, case-insensitive; a partial name matches too) |
| `music search "dnd ambience tavern"` | plays the first song found for the words |
| `voice "Zariel"` | switches voice (name, id, or a part of the name) |
| `voice dry` | back to your own voice (`off` and `none` also work) |
| `scene "Throne room"` | fires a scene |
| `sound "Door opening"` | plays a sound |
| `preview on` / `preview off` | PREVIEW |
| `morph on` / `morph off` | MORPH |
| `goxlr profile "My profile"` | loads a GoXLR Utility profile (needs the Utility) |
| `open https://…` | opens a URL. The **first** URL a routine opens gets a **new browser window**; later URLs land in it as tabs, so `close urls` closes exactly what the routine opened |
| `open "Obsidian"` | opens a program you approved, by its name in the **Programs** list below the routines |
| `close urls` | closes the browser window(s) this routine (or an earlier one this run) opened |
| `close "obsidian"` | closes a program's windows politely; if it is still running after 8 s, kills it |
| `hue scene "Living room" "Relax"` | starts a scene of the Hue app in a room or zone |
| `hue room "Living room" on` | also `off`, `brightness 40` (1 to 100) or `color ff8800`; a zone is called a room here |
| `hue lamp "Desk" off` | the same for one lamp |
| `hue all off` | the same for every lamp |
| `hue back` | every lamp as it was before a routine changed it |
| `wait 2` | seconds (at most 60) |
| `say "Roll initiative"` | shows a toast on every screen |

**Programs** lists what `open "…"` may start. **Approve a program…** opens Windows'
own file window at the Start menu's shortcuts; choose the program or its shortcut
once, and *Open a program* offers it from then on. **Remove** takes it away again.
The approval is made in that window only, so no text, backup, website or phone can
add a program. Anything else after `open` fails with a reason in the log, and nothing
can be added to the program's command line. If an update moves the program, approve it
again. A program that is not in the Start menu's folder (some from the Microsoft Store)
has no file to choose. Approvals are not in the backup.

A routine cannot open files or run commands since v4.4. A `run` line from an older
version turns into a comment that begins with `# no longer possible:`. The `open` lines
that 4.4 to 4.12 switched off that way come back, and work once the program is approved.

A `#` starts a comment at the beginning of a word; inside quotes or in the middle of
an address it belongs to the line.

### Philips Hue

Pair once: Settings → System → **Philips Hue**. Type the IP address of the bridge (the
Hue app shows it in its settings, at your bridge), press **Find the bridge**, then the
round button on the bridge. You need the square Hue Bridge; lamps on Bluetooth only and
the old round bridge do not work. Rooms, zones and scenes are made in the Hue app, and
their names must be the same as there.

- **Lights back** remembers each lamp as it was before the first routine that touched it,
  for at most 12 hours, also when Hellrider restarts. A lamp that was off only goes off
  again. A moving scene or an effect does not start again: its colours stand still.
- The bridge takes about one command a second for a room and ten for lamps, so **Lights
  back** with many lamps takes a moment.
- Gets the bridge another address from your router? **Other address** in the same place,
  no new pairing. A fixed address in the router prevents it.
- Hellrider connects to the bridge itself, never over the internet, and sends its key only
  after the bridge has proved with its certificate that it is the one you paired.
  **Disconnect** throws the key away on this PC; the bridge itself keeps an
  entry for Hellrider, which nobody can use without that key.

Defaults (pre-filled on first run; edit freely):

```
# Start D&D session                 # End D&D session
bot join                            bot off
music search "dnd ambience tavern"  music stop
voice dry                           voice dry
preview off                         preview off
open https://www.dndbeyond.com/…    close urls
open https://www.dndbeyond.com/…    close "obsidian"
```

## 9. Settings

The gear opens the settings sheet; the tabs at its top are:

### Audio

- **Latency** — three profiles: *Low latency* (block 128, exclusive
  mode), *Balanced* (256, shared), *Safe* (1024, deep buffers). Below it
  the live numbers; under **Fine-tune** (it opens by itself when your
  settings match none of the three) which mode each device actually got
  and the manual knobs: **Block size** (128 / 256 / 512 / 1024 samples = 2.7 / 5.3 / 10.7 /
  21.3 ms), **Exclusive mode** (mic + cable only; the headphone channel
  stays shared), **Safe mode**. Each of these restarts the audio engine
  (a second of silence).
- **Audio devices** — Microphone, To Discord (VB-Cable), Headphones;
  *Auto-detect* finds the GoXLR Chat Mic, CABLE Input and a GoXLR
  channel (Sample, then Music, then System) by name. **Apply devices**
  restarts the engine.
- **Levels** — Voice → Discord, Sounds → Discord, Voice → headphones,
  Sounds → headphones (−24…+12 dB, live).
- **Preview mode** — *Private* (table hears you dry while you preview) or
  *Live*.

### Mic

- **Record a test line (3 s)** / **Play it dry** — your own line for the
  ear buttons. Normalised to −3 dBFS, silence trimmed.
- **Noise gate** — on/off, live readout (mic level, gate open/closed and
  its current attenuation), **Threshold**, **Hold**, **Release**,
  **Learn room noise (3 s)** (stay quiet; the threshold lands 10 dB above
  the loudest thing heard and the gate switches on). The gate sits before
  the voice chain; music and sounds are never gated. Attack is 5 ms,
  hysteresis 6 dB, closed gain −80 dB.
- If the GoXLR Utility is connected, the mic profile's own gate and
  compressor are shown for reference (read-only).

### Music

- **Your YouTube Music** — sign in or out (§5); **Check the player**, **Start
  it again**, **Show its window**.
- **Music bot** — the only way the music reaches Discord: it plays while
  the bot is in a voice channel, and not otherwise, so joining and leaving
  *is* the on/off switch. Status line; the voice channels of every server
  the bot is in with who is in them — tap **your own name** so *Join my
  channel* and `bot join` can find you; **Make home** makes a channel the
  bot's home (where it goes when you are not in a voice channel; choosing
  it does not move the bot); **Join** / **Leave**. The bot joins **only
  when told** - never because it came online, so a PC boot leaves it out
  of every channel. **Music level in Discord** (the same as the player's
  *Discord* slider); **Encode at** (the channel's own bitrate, or a fixed
  64…512 kbps); **Bot token** + *Save token*; **Restart the bot**,
  **Stop / Start the bot** (the switch the routines flip) and **Restart
  Hellrider**.
- **What you hear** — the two volumes: *You hear*, and the GoXLR's Music fader.
- **EQ** — changes the sound of the music for you alone. Pick a preset, or
  **Add preset**: move the ten bands (you hear it at once), give it a name,
  **Save**. Your own can be changed and deleted, the standard ones not.
  Double-click a band for 0 dB. A preset that raises something turns the
  whole song down first by as much, so it never crackles.
- **Ducking** — *Duck the music under your voice*, *Duck depth*, *Voice
  threshold* (attack 30 ms, hold 350 ms, release 0.9 s).
- **GoXLR** — *Hellrider runs the GoXLR itself*, and the connection state.

**Restarting.** Some changes - the bot's token or bitrate, who runs the
GoXLR - only take hold after a restart. Settings then shows a bar at the top
with **Restart the bot** and **Restart Hellrider** (or *Restart the bot and
Hellrider*). Restarting Hellrider quits everything, the window and the tray
icon included, and starts again in a few seconds; the bot goes back into
the channel it was in. *Restart Hellrider* is also under Settings → System
and in the tray menu.

### Voices

- **Crossfades** — *Default switch* (15 ms: click-free) and *MORPH time*
  (1000 ms). Each voice can carry its own time in its editor.

### Controls

- **This device only** (kept in this browser, not shared): *Tap
  behaviour* (toggle / hold), *Theme* (Midnight / Avernus / Graphite),
  *Text size*, and the keyboard shortcuts list on a desktop.
- **Hotkeys** — off by default. *Add a hotkey*, press the keys, choose what
  it does: the music, one app or a group of the Mixer, the microphone, or a
  voice, sound or scene. They work while a game or Discord has the keyboard,
  and the game does not get that key any more. The same key twice, or one
  that another program has, gets a warning. A letter or digit needs Ctrl,
  Alt or the Windows key with it; F1 to F24 and the media keys work alone.

### System

- **Backup** — *Download backup* (a zip of every voice edit, colour,
  scene, setting, routine, mixer rule, the recents, the test line and
  every sound clip); *Restore from backup…* replaces the current library
  and restarts the engine. The bot token is not in the backup, and
  restoring one leaves the token of this PC alone.
- **System** — *Start with Windows* (a launcher in the Startup folder);
  *Warn about clock-correction storms*; **Test tone → Discord** (1 s of
  pink noise at −18 dBFS), **Restart engine**, **Open the preview** (below), **Button links**,
  **Diagnostics & log**.
- **Open the preview** (also *Hellrider Preview* in the Start menu) — the whole
  interface in your browser, on made-up apps, songs, voices and a made-up GoXLR.
  Everything responds and nothing reaches this PC's sound, the GoXLR, Discord or
  the internet. It is one page without a program behind it; close it when done.
- **GoXLR Utility** — *Start the GoXLR Utility service if it is not
  running*, *Close the Utility's own window*, **Start it now**, and what
  happened at start.
- **Phones** — **Add a phone** shows a QR code that works once, for two minutes.
  Scan it with the phone's camera on the same Wi-Fi, type the six digits the phone
  shows on the PC, and give it a name. The first time Windows asks to open its
  firewall. Every phone is in the list with when it was last used; **Block** puts it
  out at once and **Let in again** undoes that, **Remove** forgets it. A new phone
  is announced on the PC, so one that is not yours does not go unnoticed. A phone
  gets the player, the mixer, the GoXLR and the voices; it cannot open settings,
  logs, backups, routines or this list, nor edit voices and sounds. The connection
  is signed but not encrypted: somebody on your own Wi-Fi could read along with what
  the phone shows, so use it at home and not on a shared network.
- **Philips Hue** — pairs the Hue Bridge for the Session tab (§8). **Test** counts what the
  bridge knows, **Other address** and **Disconnect** do what they say.
- **Security** — **Make new keys** shuts out every other window and every
  button link copied before. If an older version opened Windows' firewall for
  the phone, a button closes it again.

## 10. Diagnostics

Status dot, health strip, or Settings → *Diagnostics & log*. Shows the
three devices with their mode (shared / exclusive), latency, underruns,
input overflows, drift drops/dups and corrections per minute, DSP cost
per block against the block budget, buffer fill, callback errors, hard
errors; **This session** (every voice, sound and scene you fired, with
the time — "which voice was the innkeeper?", also as
`logs\session.log`); and the **Recent log** with *Open full log*,
*Download log* and *Copy recent*. Hellrider has no console window: the
log is where its output goes.

## 11. Tray, run.bat

**Tray icon** (the d20, dot = engine status): *Open UI*,
*Restart engine*, *Safe mode* (toggle), *Open data folder*, *Open log*,
**Quit** — the only way to stop the app.

**run.bat** stops any earlier Hellrider (so a forgotten instance can never
hold the port or the devices), starts a fresh one in the background and
opens the window. `run.bat --browser` uses the default browser instead of
the own window; `run.bat --console` keeps a visible console for
debugging; `run.bat --no-tray` runs without the tray icon (console only;
Ctrl+C quits).

**update.bat**, in an unzipped newer version: that folder becomes Hellrider.
It installs itself, stops the Hellrider that is running (or the one on the
desktop), copies its `data\` and `samples\` (voices, sounds, settings, the
bot and YouTube Music sign-ins) and starts in its place; the desktop
shortcut and *Start with Windows* move along. The old folder is not changed:
when the new version will not start, the old one is started again, and once
the new one works you can delete the old folder. Dragging a newer zip onto
the `update.bat` of the installed one unpacks it beside that folder first.
In the installed folder itself, `update.bat` only restarts Hellrider.
Hellrider Lite is no more: `update.bat` takes the settings out of a Lite
install the same way and then removes it, and any other Lite on the PC
(its folder, shortcuts and Windows start) - what was made in one is kept in
`Hellrider Lite - saved data.zip` in the new folder.

## 12. Keyboard shortcuts

When the page has focus and no text field is active:

| key | does |
|---|---|
| 1–9 | favourite voices, in order (toggle) |
| Space | No filter |
| Esc | STOP ALL — or close the open sheet |
| P | PREVIEW |
| M | MORPH |
| S | scenes column (wide) / Scenes segment (narrow) |
