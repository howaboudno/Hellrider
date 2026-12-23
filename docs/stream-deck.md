# Hellrider — deck / external control

Everything in the UI is also reachable as a **plain HTTP GET** (D52), so any
controller that can fetch a URL can drive Hellrider: Stream Deck's official
"Website" action, Bitfocus Companion's Generic HTTP, AutoHotkey, curl, anything.

## The trigger map

Press **Button links** in Settings → System. It lists every live trigger URL with a human-readable label,
including your custom presets and every uploaded sound — copy-paste from
there and you can never mistype an id.

Every link ends in `k=…`, the deck's key. Without it Hellrider refuses. The key
opens only the triggers and the lists of voices, sounds, scenes and playlists.
Treat a link like a remote control: whoever has it, on this PC, can press the
button. *Settings > System > Security > Make new keys* ends all old links.

## URL patterns

```
http://127.0.0.1:8787/trigger/bypass                     back to No filter
http://127.0.0.1:8787/trigger/preset/<id>                activate a voice
http://127.0.0.1:8787/trigger/preset/<id>/hold/down      push-to-voice press...
http://127.0.0.1:8787/trigger/preset/<id>/hold/up        ...and release
http://127.0.0.1:8787/trigger/sound/<id>                 play a sound
http://127.0.0.1:8787/trigger/sounds/stop-all            STOP ALL
http://127.0.0.1:8787/trigger/preview/on                 preview on
http://127.0.0.1:8787/trigger/preview/off                preview off
http://127.0.0.1:8787/trigger/morph/on                   MORPH on (long fades)
http://127.0.0.1:8787/trigger/morph/off                  MORPH off
http://127.0.0.1:8787/trigger/morph/toggle               MORPH, the other way
http://127.0.0.1:8787/trigger/preview/toggle             PREVIEW, the other way
http://127.0.0.1:8787/trigger/gate/on|off|toggle         the noise gate
http://127.0.0.1:8787/trigger/bot/join|leave|toggle      the Discord music bot
http://127.0.0.1:8787/trigger/volume/music?delta=2       ride a level (see api.md)
http://127.0.0.1:8787/trigger/engine/restart             reopen the audio devices
http://127.0.0.1:8787/trigger/state                      what Hellrider is doing, as JSON
http://127.0.0.1:8787/trigger/scene/<id>                 fire a scene (voice + sounds)
http://127.0.0.1:8787/trigger/playlist/<id>              play one of your YouTube Music playlists
http://127.0.0.1:8787/trigger/preset/<id>?fade=1200      activate with a 1.2 s crossfade
```

Each of these also needs the key: `?k=<key>`, or `&k=<key>` after another option.

They work on the PC that runs Hellrider and nowhere else. All triggers are
idempotent — hammering a button five times is safe (D51).

Music: `/trigger/music/toggle`, `/trigger/music/next`,
`/trigger/music/previous`, `/trigger/music/play`, `/trigger/music/pause`,
`/trigger/music/like`, `/trigger/music/shuffle`, `/trigger/music/repeat`,
`/trigger/music/mute` (pressed again: off; repeat goes off, queue, song).

Playlists: `/trigger/playlist/<playlist id>` plays one of your YouTube Music
library playlists (the ids are in the trigger map). Hit again while that
playlist is the one playing, it skips to the next song; `?again=toggle`
pauses / resumes instead, `?again=restart` starts it over. `&shuffle=1`
shuffles the queue once it has loaded.

Session routines: `/trigger/session/start` and `/trigger/session/end` run
the saved Start / End D&D session routines (`user-guide.md` §8) — the
bot, the music, the browser tabs and Obsidian in one key. The answer is
`busy` while a routine is already running.

Everything else the UI can do has a JSON endpoint too — see `api.md`.

## Stream Deck (official app)

1. Drag a **System → Website** action onto a key.
2. URL: the trigger URL. Tick **"GET request in background"** so no browser
   opens.
3. Suggested layout, page 1:
   - Row 1: `bypass` (big), `preview/on`, `preview/off`, `sounds/stop-all`
   - Row 2–3: your favourite characters (`/trigger/preset/zariel` …)
   - Row 4: favourite sounds
4. A **Multi Action Switch** can pair `hold/down` and `hold/up` for
   push-to-voice on a key.

## Ulanzi deck (D200, D200X — the UlanziDeck app)

There is a **Hellrider plugin** for it, and it is the only way to get a key
that *holds* a voice instead of toggling it: UlanziDeck's own Website and
Hotkey actions fire once per press, while a plugin is told about the press
and the release separately.

Install it (once, and again after an update) with Hellrider's **Settings >
System > Ulanzi deck**, or from a source folder:

```
.venv\Scripts\python tools\install_ulanzi_plugin.py
```

Then quit UlanziDeck from the tray and start it again — it reads its
plugin folder only at startup. **Hellrider** appears in the action list:

| Key | What it does | Lit when |
| --- | --- | --- |
| **Voice (hold)** | the voice is on while you hold the key; on release you are back in whatever voice you were using before (or dry, if you were dry) | held |
| **Voice (tap)** | switch to a voice and stay there | that voice is the one in use |
| **Sound** | play a clip | the clip is playing |
| **Scene** | fire a scene | — |
| **Your own voice** | drop every effect | no voice is on |
| **Stop all sounds** | silence the soundboard | — |
| **MORPH** | long, slow crossfades | MORPH is on |
| **PREVIEW** | hear yourself without sending it to Discord | preview is on |
| **Noise gate** | the gate that cuts the room between sentences | the gate is on |
| **Music** | play / pause, next, previous, like, shuffle, repeat or mute — and it can print the track on the key. Says in a word what is wrong: starting, sign in, no device | music is playing, or its switch is on |
| **Playlist** | play one of your YouTube Music playlists (shuffled if you like); pressed again while it plays: next song, pause / resume, or start over — your pick. Shows the playlist's name | that playlist is playing |
| **Now playing** | the cover, the track, the artist, what is next in the queue and how far through you are — made for the long key | always, it is a little display |
| **Session** | run the Start or End D&D session routine | a routine is running |
| **Discord bot** | join your channel or leave (also power on / off) | the bot is in a channel |
| **Volume** | on a key, jump to a level; on one of the D200X's knobs, ride it | shows the level |
| **Restart audio** | reopen the three devices when something glitches | — |

Drag one onto a key and its settings panel lists your actual voices,
clips and scenes by name — it reads them from the running Hellrider, so
start Hellrider first. Leave **Hellrider on** at `127.0.0.1`: Hellrider
answers only the PC it runs on. Hellrider puts its key beside the plugin by
itself; after an update, quit UlanziDeck from the tray and start it again. **Morph** is the crossfade in
milliseconds: blank for an instant change, 600–1000 to slide into the
voice.

**The keys follow Hellrider, not just the other way round.** The plugin
holds one websocket to each Hellrider it is pointed at, so MORPH lights up
when you turn MORPH on in the app, the voice key lights up when a routine
or another key switches to that voice, and the knob shows the level someone
else just moved. Hellrider not running means the keys simply sit dark; they
light the moment it comes up.

**The long strip at the bottom is the dial area**, not a key. UlanziDeck
will not let a plugin be dropped on it: it is three 126×140 slots, one above
each knob, and a plugin may draw in the slot belonging to *its own* encoder
action, through the SDK's `setFeedbackLayout` / `setFeedback` and one of the
two built-in layouts (custom layouts are listed as not implemented). The
full 458×196 strip belongs to UlanziDeck's own widget — the clock, the CPU
meters, or a background image — and that widget only re-reads its image file
when you change pages, so it cannot be driven as a live display. (Measured:
rewriting that file is almost free, 0.3 → 0.5 % of UlanziDeck's CPU at one
write a second; it simply does not refresh.)

So there are two now-playing keys:

- **Now playing** — an ordinary key, drawn whole: cover, track, artist,
  *next*, progress bar. Set **Key shape** to `Wide` only if you ever get a
  wide slot; on a normal key leave it `Ordinary` and the cover becomes a
  wash behind the words.
- **Now playing (dial)** — the sanctioned way onto the strip. Put it on one
  of the three knobs: the slot above shows the cover with a progress bar
  (a music note when there is no cover, two bars when paused) and the track
  underneath; turning the knob rides the music volume and pushing it plays
  or pauses. **Slot layout** picks between the two built-ins — cover plus
  one line (`$UA1`), or two lines of text and no cover (`$UA2`) — and
  **Second line** shows the artist or what is next in the queue.

**The knob** (a D200X dial): turn to ride the level, push to jump to the
value in its settings, hold and turn for three times the step. The *music*
level is the same one the music strip calls "You hear" — percent while
YouTube Music plays it to you, dB while Hellrider mixes it into your
headphones.

Every detent counts, in order, however fast you turn: the plugin keeps one
request in flight per knob and adds up whatever you turn while it waits,
and Hellrider adds each delta to the last value asked for rather than to a
reading that may be a second old. **Knob step** is the size of one detent;
**Speed-up** makes a quick spin cover more ground than a slow one — *Gentle*
(up to 3x, the default), *Strong* (up to 6x) or *Off*. The multiplier comes
from the gap since the previous detent: under 120 ms, 70 ms and 35 ms.

If a knob ever seems to lose turns, two logs show every detent with
millisecond timestamps: the plugin's in
`%APPDATA%\ulanzi\UlanziDeck\logs\com.hellrider.ulanzideck.log` (each
detent, each send, each answer, and any field UlanziDeck sent that the
plugin did not expect), and Hellrider's in `logs\dial.log` (each request
arriving, what it was added to, what was written). The detent numbers match
across the two.

The held key lights up while it is down. Two safety nets: if the release is
ever lost (UlanziDeck restarting mid-hold), the voice is dropped after 30
seconds rather than left on; and on a deck that reports only clicks, the
key falls back to a toggle instead of doing nothing.

In the Lite edition there is no music, bot or session, and those three keys
flash red instead of half-working.

The plugin's source is `tools/ulanzi-plugin/` — `--link` instead of a copy
if you want to edit it in place. `libs/` there is Ulanzi's own SDK
(Apache 2.0); the key images are drawn by the installer, like the tray icon.

**Two looks for the keys.** *Plain icons* (the default): a simple icon for
what each key does, in the key's colour on charcoal, filled when lit. *D&D*:
the same icons in gold on dark leather in a gilt frame, the Session key a
d20, lit keys glowing red. Switch on any Hellrider key's settings page,
**Key style** at the bottom; it changes every Hellrider key at once and
sticks across restarts. To start in the D&D look instead (and for the
Discord plugin's keys, which have no switch), install with
`tools\install_ulanzi_plugin.py --theme dnd`.

## Your own Discord: a separate, standalone plugin

Mute, deafen, camera, leave the voice channel, join one - for **your** Discord
client, not the music bot - live in a second plugin that needs nothing else
running, Hellrider included:

```
.venv\Scripts\python tools\install_ulanzi_plugin.py --only discord
```

It appears as **Hellrider Discord** in the action list. It talks to the
Discord app on this PC directly, down the pipe Discord opens for games: a
plugin whose `CodePath` is a **.js** file runs as a **Node** process (a
`.html` one gets a webview, which cannot open a pipe), and Node can.

Discord refuses all five to a program until you have allowed it once. Any
key's settings panel has the fields: add `https://localhost/` under
*OAuth2 -> Redirects* of your Discord application (the music bot's is fine),
paste its Application ID and Client Secret, press *Allow this plugin in
Discord*, say yes.

The keys light from Discord's real state, so pressing mute in Discord lights
the key too. Two of Discord's own rules to know: a mute or deafen set from
the deck lasts while UlanziDeck is running (quit it and Discord puts things
back), and only one program at a time may control Discord's voice settings.

`tools/ulanzi-plugin/com.hellrider.discord.ulanziPlugin/README.md` has the
rest, including everything learned about how UlanziDeck runs a plugin.

## Bitfocus Companion

Use the **Generic HTTP** module, method GET, one instance pointing at
`127.0.0.1:8787`, then per-button paths like `/trigger/preset/goblin?k=<key>`.

## Global hotkeys (fallback path)

If you'd rather have the Stream Deck send keystrokes: Settings → **Global
hotkeys** → enable, add bindings like `<ctrl>+<alt>+1` → a preset or sound,
Save. Off by default (D54) and it stays off unless you turn it on. Combo
syntax is pynput's: `<ctrl>+<alt>+h`, `<ctrl>+<shift>+<f13>`, etc. Hotkeys
fire even while Discord or a game has focus.

## Holding rather than toggling, on other hardware

`hold/down` and `hold/up` are two separate URLs on purpose. Anything that
can tell a press from a release can drive them: a Stream Deck **Multi
Action Switch**, Companion's press/release actions, AutoHotkey's
`~F13::` / `~F13 up::`. A controller that only fires once per press cannot
do it at all — that is a limit of the controller, not of Hellrider.

## Reading the answer from a browser

An answer to a link with the key carries `Access-Control-Allow-Origin: *`, so a
deck plugin can tell "done" from "Hellrider is not running". Without the key a
website can neither press a button nor read an answer.
