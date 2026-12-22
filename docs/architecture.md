# Hellrider — architecture and internals

The technical companion to `user-guide.md`. It describes what the code
does and why, module by module, so a change can be made without
re-deriving the design. `api.md` lists every route; `settings.md` every
persisted key.

Contents

1. [Shape of the app](#1-shape-of-the-app)
2. [Start-up](#2-start-up)
3. [Threads and the real-time contract](#3-threads-and-the-real-time-contract)
4. [The audio engine](#4-the-audio-engine)
5. [Voices: presets, chains, nodes](#5-voices)
6. [Soundboard](#6-soundboard)
7. [The music path](#7-the-music-path)
8. [Integrations](#8-integrations)
9. [Session routines](#9-session-routines)
10. [State sync and the UI](#10-state-sync-and-the-ui)
11. [Persistence](#11-persistence)
12. [Testing](#12-testing)
13. [Conventions, decisions, limits](#13-conventions-decisions-limits)

---

## 1. Shape of the app

One Python process (3.13, a venv in `.venv\`), no build step, no
external services except the ones it integrates with on the same PC.

```
app/
  main.py          bootstrap: engine, integrations, HTTP server, tray, own window
  api.py           FastAPI routes (REST + /trigger/* + static UI + logs)
  ws.py            WebSocket hub: state / music / mixer pushes, 20 Hz meters
  storage.py       JSON persistence (atomic writes, corruption recovery), DEFAULT_SETTINGS
  paths.py         every file/folder path; --data re-points them
  logging_setup.py rotating file log, in-memory ring for the UI, uncaught-exception hooks
  engine/
    engine.py      the audio engine: threads, routing, crossfades, drift, watchdog, controls
    stream.py      PortAudio/WASAPI streams and their callbacks (capture, broadcast, monitor)
    ring.py        lock-free SPSC block ring with drift correction
    devices.py     WASAPI device listing and name-based resolution
    gate.py        microphone noise gate
    meters.py      RMS/peak meter
    music.py       music tap: loopback capture, ducking, mono ring, stereo FIFO, monitor copy
    chain.py       Node base class, parameter smoothing, Chain
    spectral.py    STFT pitch/formant shifter (the character knob)
    nodes/         every other DSP node (filters, distortion, reverb, vocoder, ...)
    presets.py     built-in + user presets, chain construction, per-voice side data
    soundboard.py  clip import (trim, loudness), library, VoicePool playback
    scenes.py      scenes store
  ytmusic.py       YouTube Music Desktop companion-server client (pairing, state poll, commands)
  player.py        Hellrider's own YouTube Music player: a hidden window on music.youtube.com (shell/player.js)
  ytlibrary.py     the user's library, read with the same sign-in (shell/library.js)
  ytsearch.py      YouTube Music catalogue search (ytmusicapi) + recently played
  ytaccount.py     the user's Google account: likes and playlists (YouTube Data API)
  discordbot.py    Discord music bot (discord.py, stereo Opus from the tap's FIFO)
  goxlr.py         GoXLR Utility websocket client (fader -> YouTube Music volume/mute; read-only)
  mixer.py         Windows per-app volume mixer (pycaw) + volume rules
  appdevices.py    one app's own output / input (undocumented AudioPolicyConfig)
  dial.py          a knob's value while it is turned: every detent added to the last value asked for, writes coalesced; logs/dial.log
  routines.py      Start/End session routines: parser, runner, actions
  launcher.py      startup manager: GoXLR Utility service, YouTube Music (hidden)
  winutil.py       process/window helpers (psutil, user32), default browser
  window.py        builds, starts and signals the native window
  shell/           HellriderWindow.cs: the window itself, a native program (OS frame + WebView2)
  tray.py          tray icon and menu (pystray)
  hotkeys.py       global hotkeys (pynput), off by default
  icon.py          the d20 icon, drawn with PIL
static/            index.html, app.js (vanilla, one file), style.css (one file)
data/              presets_builtin.json (shipped) + everything the user creates
docs/, tests/, tools/, logs/
```

Dependencies (`requirements.txt`): sounddevice/PortAudio, numpy, scipy,
soundfile, FastAPI + uvicorn, pystray, Pillow, qrcode, pynput,
PyAudioWPatch (WASAPI loopback), discord.py[voice], pywebview,
ytmusicapi, pycaw, psutil, pytest.

## 2. Start-up

`run.bat` (in this order):

1. reads the port from `data\settings.json` (default 8787);
2. runs `tools\stop.ps1`: kills python processes running `app.main` from
   *this* folder (and their children), and anything of ours listening on
   the port; waits for the port to free and WASAPI to release the devices;
3. starts the **base install's** `pythonw.exe` with
   `__PYVENV_LAUNCHER__` pointing at the venv (the venv's own
   `pythonw.exe` launcher in Python 3.13.0 starts the *console*
   interpreter — a window would appear), arguments
   `-m app.main --open --background --root <folder>`;
4. waits up to 30 s for the port, prints the last log lines on failure.
   `--console` / `--no-tray` run `python.exe` in the visible window instead.

`app.main.main()`:

1. `sys.setswitchinterval(0.001)` — the audio callbacks are Python; with
   the default 5 ms a busy thread could hold the GIL for a whole 256-sample
   block;
2. `paths.ensure_dirs()`, `setup_logging()` (file + console if any),
   icon files, `attach_ring_log()`, then — only now — `detach_console()`
   for `--background`: dup2 the C fds to NUL, `FreeConsole`, `SetStdHandle`,
   and import `sounddevice` at once (PortAudio's init closes a stray low
   handle; if the log file had that fd it died — hence the order);
3. read settings (`storage.read_settings` merges new defaults) and write
   them back;
4. `Engine(settings).start()`; `HotkeyManager`;
5. `YTMusic` (token from settings, `save_token` callback, `on_volume` →
   tap compensation, `pin_volume` in monitor mode), `DiscordMusicBot`,
   `GoXLRLink` (fader → coalesced `setVolume`, mute → mute/unmute),
   `Search` (with `ytm.on_track` → recents), `Mixer`, `RoutineStore` +
   `Runner`, `Launcher` (starts helpers unless `HELLRIDER_NO_AUDIO`);
   `engine.state_extras` gets `routine` and `launcher` snapshots;
6. `create_app(engine, extras)`; uvicorn on `0.0.0.0:<port>` on a daemon
   thread, `log_config=None` (no stderr handler — there is no stderr);
7. QR PNG for the LAN URL; then the **own window** is started as a separate
   program, and the tray takes the main thread (tray → Quit calls `shutdown()`
   and tells the window to go). With `--browser` or no window program, `--open`
   spawns a browser window instead, unless a tab from before the restart
   reconnects within 4 s.

`shutdown()` (idempotent) stops mixer, GoXLR link, bot, YouTube Music
client, hotkeys, engine, and asks uvicorn to exit.

Flags: `--port`, `--open`, `--browser`, `--window` (force the own window
in dev), `--no-tray`, `--no-audio` (never opens devices; sets
`HELLRIDER_NO_AUDIO=1`), `--data DIR` (another data folder, incl. its own
`logs\`), `--background`, `--root`, `--lite`.

**Editions.** `--lite` (or `HELLRIDER_LITE=1`, or a `lite.flag` file next
to `run.bat`) builds the object graph without `YTMusic`, `DiscordMusicBot`,
`GoXLRLink`, `Search`, `RoutineStore`/`Runner` and `Launcher`; the engine,
the mixer, the API, the tray and the window are the same objects. The API
gets `None` for those parts and answers 503 (or an empty listing) instead
of failing, and `state.edition` tells the UI which tabs and settings to
show (`isLite()` in app.js). `tools/package_lite.py` copies the tree into
a standalone folder with that flag, a trimmed `requirements.txt` and the
Lite documents from `docs/lite/`; it only reads the source tree, so the
installation it is built from keeps running exactly as it was.

**The deck plugin** (`tools/ulanzi-plugin/`) is the one piece of Hellrider
that runs outside this process: UlanziDeck loads its `app.html` in a webview
and talks to it over a local websocket, and it turns each press into a GET
against the trigger API. It exists for one thing the deck's own actions
cannot do — a key that is told about the press and the release separately,
so a voice can be *held*. `tools/install_ulanzi_plugin.py` draws its key
images (the same `app/icon.py` d20) and copies or links it into
`%APPDATA%\ulanzi\UlanziDeck\Plugins\`.

## 3. Threads and the real-time contract

| thread | owner | does |
|---|---|---|
| PortAudio capture callback | `stream.py` | copy mono mic block into `in_ring`, meter |
| PortAudio broadcast callback | `stream.py` | `b_ring` → × voice gain → `music.mix_into` (ducked) → `pool_b.mix_into` → clip → meter → out |
| PortAudio monitor callback | `stream.py` | `m_ring` → × gain → `music.mix_into_monitor` → `pool_m.mix_into` → clip → out |
| `dsp` worker | `engine.py` | pull `in_ring`, record/gate, run current + fading chains, route per the preview matrix into `b_ring` / `m_ring` |
| `ctl` control loop | `engine.py` | every 2 s: drift corrector, stream watchdog/reconnect, underrun toasts, trash purge, lazy saves; every 0.5 s tick: young-generation GC every 10 s, full GC every 15 min when idle |
| PyAudioWPatch loopback callback | `music.py` | mono into the music ring, stereo into the FIFO, monitor copy |
| PyAudioWPatch keep-alive output | `music.py` | silence to the tapped device (a loopback only delivers while something renders) |
| `uvicorn` | `api.py` | HTTP + WebSocket; `Hub.broadcaster` at 20 Hz on the asyncio loop |
| `ytmusic` | `ytmusic.py` | 1 Hz state poll (2.5 s idle, 5 s offline) |
| `discord-bot` | `discordbot.py` | discord.py client loop; a player thread pulls 20 ms frames |
| `goxlr` | `goxlr.py` | websocket client, JSON-patch state |
| `mixer` | `mixer.py` | COM apartment, 0.5 s session poll |
| `routine-*` | `routines.py` | one routine at a time |
| `launcher` | `launcher.py` | start-up helpers |
| main | `main.py` | the tray |

Rules the audio side lives by (the "D" numbers are the design decisions
the code comments cite):

- Callbacks and the worker **never allocate**: every buffer is created in
  `_init_runtime` / `Node.prepare`; numpy `out=` everywhere (D25).
- The rings are single-producer / single-consumer; indices are Python
  ints (atomic under the GIL); the control thread only *requests* a
  correction and the consumer executes it at a block boundary (D27).
- The control side never touches audio buffers. Parameter changes are a
  single float assignment to `Smooth.target`; the DSP thread ramps
  toward it over 32 ms (D29). Chain swaps and voice switches go through
  `engine._cmd` (a list; append/pop are atomic) and are executed by the
  worker at the top of its loop.
- Garbage collection is manual (D26): `gc.freeze()` + `gc.disable()` at
  start; the control loop collects the young generation every 10 s and
  runs a full sweep only every 15 min when nothing plays and the bot is
  idle. A full collection took > 10 ms with the bot/WebView2/YT client
  loaded and cost both output callbacks a period.
- A crashing DSP chain is caught at the engine boundary, dropped, and the
  voice falls back to dry with a toast (D19). Audio never stops.

## 4. The audio engine

`Engine` (`engine/engine.py`) owns settings, the three rings
(`in_ring`, `b_ring`, `m_ring`; 32 blocks each), meters, gate, the music
tap, two `VoicePool`s (broadcast, monitor), the library/preset/scene
stores, one `Chain` per preset, the `StreamSet`, and the control state
(`active_id`, `preview_on`, `morph_on`, gains).

**Block size** = `settings.block_size` (128/256/512/1024), or 1024 in safe
mode. `ring_target` = 3 blocks of buffering (6 in safe mode).

**Devices** (`engine/devices.py`): WASAPI only (MME truncates names);
resolved by *name* — exact, substring, then fuzzy ≥ 0.75 — never by
index (D7–D10). Defaults: capture `Chat Mic (TC-HELICON GoXLR Mini)`,
broadcast `CABLE Input (VB-Audio Virtual Cable)`, monitor Sample → Music
→ System GoXLR channel (D15). A missing device = `setup_required`, never a
silently wrong device.

**Streams** (`engine/stream.py`): 48 kHz float32, `latency="low"`,
`blocksize=block`. Exclusive WASAPI is attempted for the mic and the
cable when `settings.exclusive` is on and falls back to shared
(auto-convert on) if refused; the headphone channel is always shared so
other apps can still play through it. Each callback stamps `last_cb`;
`alive(role)` = stream active and a callback within 2 s.

**Worker loop**: with no microphone it still runs the block on silence
(so fades and switches settle) at block cadence. Per block
(`_process_block`): optional test-line recording (raw, pre-gate) → gate →
`_run_chain(active_id)` → crossfade mix of the current source (ramping
0→1 with `sin(g·π/2)`) plus up to 3 fading sources (ramping down with the
same curve; any pair sums equal-power) → routing:

| state | broadcast ring | monitor ring |
|---|---|---|
| dry (no voice, nothing fading) | dry input, zero added latency | dry if PREVIEW else silence |
| voice, preview off | wet | silence |
| voice, preview *live* | wet | wet |
| voice, preview *private* | **dry** | wet |

`_switch(new_id, fade_ms)` (worker side): a voice still fading *out* is
faded back *up* from where it is (no reset, no click); a fresh voice's
chain is `reset()` first so no tail from an earlier character leaks
(D39); the outgoing voice joins `_fading` (merged if already there);
every fading rate is raised to at least the new one so nothing lingers
past the fade. Fade resolution (`_resolve_fade`): explicit `fade` >
MORPH time when MORPH is on > the voice's own `fade_ms` > `crossfade_ms`.

**Drift** (`_drift_tick`, every 2 s after a 10 s warm-up): every ring
keeps `fill_ema` (≈1 s time constant regardless of block size). Above
`target + win_hi` (≈1024 samples' worth of blocks) the control thread
requests a **drop** — the consumer skips the *lowest-energy* buffered
block; below `target − win_lo` (≈512 samples) on an output ring whose
stream is alive it requests a **dup** — the head block is emitted twice
with a 64-sample equal-power splice. Corrections are counted per minute;
> 30/min raises one toast per 10 min if `notify_corrections` is on.

**Watchdog** (`_watchdog_tick`): a stream that stops calling back is
closed and reopened every 2 s for 60 s (`reconnecting`, amber, toast),
then marked `failed` (red, hard error, "Restart engine"). The music tap
is reopened the same way. `restart()` tears everything down, re-inits
PortAudio, re-reads settings, rebuilds the runtime and re-activates the
voice that was on.

**Latency** (`latency()`): PortAudio's own estimates per stream + ring
fill × block + one block, + 16 ms when the active chain has a spectral
stage. Shown in the top bar and Diagnostics.

**Gate** (`engine/gate.py`): per-block RMS detection with 6 dB
hysteresis and hold, per-sample one-pole gain envelope (attack/release),
closed gain `floor_db`. Disabled or fully open it returns the input
buffer itself, keeping the dry path allocation-free. *Learn room noise*
records the max level for 3 s and sets threshold = noise + 10 dB.

**Test line / audition**: `record_sample()` captures 3 s of raw mic on
the worker, normalises to −3 dBFS (max +18 dB), trims below −45 dBFS,
saves `data\dm_sample.wav`. `audition(pid)` renders it through a freshly
built copy of the chain on a helper thread, padded to whole blocks plus a
2 s tail that is trimmed once the effect decays, peak-limited, and plays
it in the **monitor pool only** under the id `__audition__`.

**Session log**: `_event()` appends `{t, kind, label, detail}` to memory
(last 1000) and `logs\session.log` for voices, sounds, scenes, STOP ALL,
MORPH, routines.

## 5. Voices

`presets.py` — `PresetStore` merges `data\presets_builtin.json` (22
shipped voices) with `data\presets_user.json`:

- `overrides` — a built-in whose *sound* was edited stores a full shadow
  copy under its own id (D36); *Reset to default* deletes it;
- `customs` (+ `custom_order`) — voices created with *Save as new*
  (`custom_N`);
- side data keyed by id, never marking a voice as edited: `favourites`,
  `colors`, `icons`, `groups` (id → group), `group_names` (renames),
  `order` (full list order), `fades` (per-voice crossfade), `intensity`,
  `recent` (last 8 used).

`build_chain(pdef)` instantiates one node per chain entry from
`NODE_REGISTRY` and appends a `LimiterNode` (−1 dBFS ceiling, D30;
never user-removable). `chain.py`: `Node` holds `Smooth` parameters
(target/value, 32 ms one-pole ramp) and enum parameters; `STRUCTURAL`
params trigger a re-`prepare()` on the DSP thread; `describe()` feeds the
editor UI. `Chain.set_intensity()` scales the spectral node's pitch and
formant together.

`spectral.py` is the character knob: a 1024/256 Hann STFT phase vocoder
that **time-stretches** by 1/ratio (integer synthesis hop, ≤ 2 cents
off) and resamples back, with the spectral envelope (cepstral liftering,
40 bins) pre-warped so formants move independently of pitch, and loose
identity phase locking around peaks. Latency 768 samples = 16 ms,
constant for every block size; the dry path is delay-matched for the
`mix` control.

Nodes (`nodes/`): gain, hpf, lpf, peak, bandpass, noise_gate, ring_mod,
bitcrush, distortion (tanh/hard/fold), tremolo, stutter, chorus,
detune_layer (a second pitch-shifted voice), vocoder, whisperize, reverb,
delay, limiter. `voice-editing.md` §4 explains each in listening terms.

Engine-side preset operations (`set_preset_param`, `save_preset`,
`save_preset_as`, `reset_preset`, `rename`, `delete` with 45 s undo,
favourite/colour/icon/group/fade/move/rename group) all end in
`bump_content()` so every client refetches its lists.

## 6. Soundboard

`soundboard.py` — import (`SoundLibrary.import_bytes`): the original is
written to `data\sounds\orig\<id>.<ext>`, decoded with libsndfile to
48 kHz mono (`resample_poly` if needed), `find_trim()` finds the first
and last 5 ms window above −48 dBFS (keeping 10 ms / 40 ms of air),
`process_clip()` applies the trim with 3 ms edge fades, K-weighted
(BS.1770) loudest-400 ms measurement → gain to −16 LUFS capped at −1 dBFS
peak, a 200-point peak envelope for the thumbnail; the processed array
is cached as `data\sounds\<id>.npy` and the metadata in `data\sounds.json`
(name, category, gain_db, favourite, colour, icon, retrigger, loop,
fade_out_ms, trim_start/end, orig, duration, lufs, norm_db, peaks,
peaks_full). Clips from before trim/loudness existed are upgraded on
load. Limits: 20 MB, 60 s, wav/flac/ogg/mp3.

Playback: two `VoicePool`s (broadcast + monitor, D43) with 8 slots each
(D41; the oldest slot is stolen). `trigger()` sets a slot, `mix_into()`
adds every active slot × gain into the callback buffer with per-voice
fade-outs (20 ms default, or the clip's `fade_out_ms`) and looping
(wrap inside a block handled). `engine.play_sound()` triggers on every
pool whose stream is open, `stop_sound` / `stop_voice` (with the fade) /
`stop_all`, `set_voice` (live gain and loop for one copy). The test tone
(`__testtone__`, 1 s pink noise at −18 dBFS) plays on the broadcast pool
only.

## 7. The music path

`engine/music.py` — `MusicTap`. YouTube Music plays to a GoXLR channel
(the user hears it through the GoXLR); the tap opens a WASAPI **loopback**
capture of that channel with PyAudioWPatch (sounddevice's PortAudio has
no loopback) plus a silent keep-alive output on the same device. The
capture callback:

- downmixes to mono into `ring` (mono, for the mic route) and, in
  monitor mode, `ring_m` (the headphone copy);
- with `stereo_on` (the bot is playing), writes stereo frames into a
  1 s FIFO the bot reads in 20 ms slices;
- drops a block when the ring runs more than 8 blocks ahead (the Game
  channel and the CABLE share no clock: ~one skip per 25 min at the
  ~14 ppm measured).

`mix_into(out, voice)` runs in the **broadcast callback**: reads one
block, computes the **duck** envelope from the voice block's RMS
(threshold `duck_threshold_db`, 30 ms attack, 350 ms hold, 0.9 s release,
floor `duck_db`), and — on the mic route — adds `music × gain × duck ×
comp` to the feed. On the bot route it only advances the envelope; the
bot applies it when it reads the FIFO. `mix_into_monitor()` adds the
headphone copy × `monitor_db` (no ducking) in the monitor callback.

**Source-volume compensation**: the loopback carries YouTube Music's own
volume, so `set_source_volume(vol, muted)` (from the 1 Hz poll) sets
`comp = 100 / volume` (capped +20 dB); Discord's copy is restored to full
scale, and the *You hear* slider never changes what players get. In
monitor mode YouTube Music is pinned to 100 % and the user's level is
Hellrider's own `monitor_db` / `monitor_mute`.

`engine.set_music()` refuses to tap the channel that is Hellrider's own
headphone output (the loopback would carry the voice monitor to Discord).

## 8. Integrations

**Hellrider's own player** (`player.py`, `shell/player.js`,
`HellriderWindow.exe --player`) — music.youtube.com in a hidden WebView2
window. `Player` keeps that program alive and passes orders (`{id, cmd,
data}`) and news over its stdin and stdout; `HostedMusic` is a `YTMusic` whose
state comes from the page, so everything built on `ytmusic.py` works with
either. The page itself chooses the sound device (`setSinkId`): Windows'
per-program device is per .exe, and every WebView2 program shares one. The
mixer recognises its sound by process id. A crash, a silent page or a clock
that stands still starts it again, and the song goes on where it was.
Tested on a stand-in for the site (`tests/fake_ytm`), and on GitHub with a
virtual sound cable and the real site (`tests/setup/try_player.py`).

**YouTube Music Desktop** (`ytmusic.py`) — the app's companion server at
`http://127.0.0.1:9863/api/v1`, plain urllib. Pairing:
`POST /auth/requestcode` (appId/appName/appVersion) → code shown in the
strip → `POST /auth/request` blocks until the user clicks Allow → token,
persisted via `save_token` into `settings.music.token`. Then `GET /state`
at 1 Hz while playing (2.5 s idle, 5 s when unreachable), `GET
/playlists` every 5 min, `POST /command` for transport / volume / seek /
queue index / like; `changeVideo` with `videoId` and/or `playlistId`
plays something (radio = playlist `RDAMVM<videoId>`). A command wakes
the poll 0.3 s later so the UI follows at once. `version` bumps only
when something the UI shows changed. 401/403 → "pair again".

**YouTube Music search** (`ytsearch.py`) — `ytmusicapi.YTMusic()`
unauthenticated: `search(query, filter)` normalised to
`{type, title, subtitle, thumb, videoId, playlistId, browseId, duration}`;
albums resolve to their `audioPlaylistId` via `get_album`. Google changes
the web interface now and then; a failure sets `error` and the rest of
the app is unaffected. Recents: `note_playing()` on every track change,
last 60, `data\music_recent.json`.

**The account** (`ytaccount.py`) — the companion server can like only the
song that plays and cannot touch playlists, so those go to the YouTube Data
API with the user's own OAuth client (desktop app, PKCE, loopback redirect to
`/oauth/google`). `data\google.json` holds the client and the refresh token:
never returned, backed up or packaged.

**Followed playlists** (`ytfollowed.py`) — the companion server's `/playlists`
is YouTube Music's "add to playlist" menu, so it only has playlists you can
edit. Other people's are added by link and kept in
`data\playlists_followed.json`; `snapshot()` puts them after your own.

**The library** (`ytlibrary.py`) — the saved playlists, without adding them by
hand. Only YouTube Music's own web page has them, so
`HellriderWindow.exe --library signin` opens that page to sign in once, and
`--library read` opens it unseen (20 s after the start, every six hours, and on
Refresh). `app/shell/library.js` runs in the page, asks for the library the way
the page itself does and posts `{signedIn, playlists}` back; the window writes
that to a file and closes. This is not an official interface and can break when
Google changes the page: the last list read stays in `data\ytm_library.json`.
The sign-in stays in the browser profile `data\ytmusic`: never read by Python,
returned, backed up or packaged.

**Live updates** — YouTube Music Desktop 2.1 answers `/state` once per 5 s
(429 in between, which is not an error), so `YTMusic._realtime` also listens
on its socket.io `state-update` events. A play is only judged "did not take"
on news newer than the play.

**Discord from the deck** is not part of Hellrider: it is a standalone
UlanziDeck plugin (`tools/ulanzi-plugin/com.hellrider.discord.ulanziPlugin`).
UlanziDeck runs a plugin whose `CodePath` is a `.js` file as a Node process,
so the plugin opens Discord's pipe itself. It carries no dependencies - its
websocket client is 150 lines, because the Node UlanziDeck ships (20.12) has
no global `WebSocket`. Its own README records what UlanziDeck does with a
plugin, which is nowhere documented, and the trap in Discord's RPC that cost
a release (`SET_VOICE_SETTINGS_2` looks like mute and is not).

**Discord bot** (`discordbot.py`) — discord.py 2.7 on its own thread and
event loop (intents: guilds, voice_states, members — the last is
privileged and must be ticked in the portal). `_TapSource` is a real
`discord.AudioSource` returning 20 ms stereo int16 frames from the tap's
FIFO × gain (re-arming the FIFO from the consumer side; counting
*starved* and *quiet* frames for diagnostics). `join()` connects
(`self_deaf`, 30 s timeout, tears down a half-open voice client first),
then `vc.play(source, application="audio", bitrate=<channel or
bitrate_kbps>, fec, expected_packet_loss=5 %, bandwidth="full",
signal_type="music")`. A **home channel** (`channel_id`) is joined on
ready and rejoined 3 s after a drop; **parked** (after an explicit
`leave()`) suppresses the rejoin until the next `join()`, a new home
channel, or a restart. Concurrent joins wait on one lock. `enabled` is
the power switch: `configure()` starts/stops the thread; `wait_online()`
blocks for callers that just switched it on. Without a home channel and
with `follow_user_id` set, the bot follows that user between channels;
with a home channel `follow_user_id` is only used by `bot join` in a
routine to find the user's channel. `_after_play` never touches shared
state (an earlier version silenced the new player).

**GoXLR Utility** (`goxlr.py`) — `ws://127.0.0.1:14564/api/websocket`.
`GetStatus` once, then unsolicited `Patch` messages (JSON Patch, id
2⁶⁴−1) applied to the cached status; `Ping` every 30 s idle; reconnect
with backoff. From the status: the fader carrying `fader_channel`
(default Music), its volume (0–255 → %) and mute state → `on_volume`
(coalesced to one `setVolume` per 350 ms in main) / `on_mute`; profile
names, device type, the mic profile's gate/compressor for display.
`command()` sends `{"Command": [serial, payload]}`; the only command
Hellrider ever sends is `LoadProfile` from a routine's `goxlr profile`.
Nothing on the device is changed otherwise.

**Windows mixer** (`mixer.py`) — pycaw on a worker thread with its own
COM apartment. Every 0.5 s it enumerates every *active render device*
(the default device alone would miss apps routed to GoXLR channels),
each device's audio sessions, merges several sessions of one process,
reads `SimpleAudioVolume` and the peak meter, applies **rules** once per
(exe, pid) and the **pending** user changes queued by the API
(`set_volume` / `set_mute`, per pid). `version` bumps when anything
visible changed; the hub pushes snapshots only to clients on the Mixer
tab. Rules live in `data\mixer.json`.

The same thread owns the **devices** half (Hellrider's EarTrumpet): every
active playback and recording endpoint with its own `IAudioEndpointVolume`
volume and mute, which one is the `eConsole` default and which one the
`eCommunications` one. Enumerating them with their volumes costs ~110 ms,
so it runs every 3 s and only while a client is subscribed to the mixer
stream (`Mixer.watch`, driven by the hub as clients open and leave the
Mixer tab), plus immediately after a change. Writes go through the same
queue pattern (`_dev_pending`): `SetMasterVolumeLevelScalar`, `SetMute`,
and `AudioUtilities.SetDefaultDevice` (pycaw's `IPolicyConfig`, console +
multimedia for *default*, communications for *calls*). Failures land in
`device_error` rather than in the HTTP reply, because the work happens a
tick later. Hellrider's own capture/broadcast/monitor are resolved by
name, so changing a Windows default never moves them.

**Startup manager** (`launcher.py`) — on start (and on *Start helpers
now*): start `goxlr-daemon.exe` if not running (found in Program Files /
LocalAppData, or `goxlr_path`) and close the Utility's viewer window
(`goxlr-utility-ui.exe`) if it pops up; start YouTube Music Desktop
(newest `app-*` folder under `%LOCALAPPDATA%\youtube_music_desktop_app`,
or `Update.exe --processStart`) and hide its window — `WM_CLOSE` if its
own *hide to tray on close* is on (read from its `config.json`),
otherwise `ShowWindow(SW_HIDE)`. `snapshot()` is cached for 5 s because
it is part of every state push.

**Own window** (`window.py`, `shell/HellriderWindow.cs`) — a native Windows
program in its own process, with the operating system's title bar around the
WebView2 page. Python only starts it, asks it to show itself and tells it to
quit. Moving, resizing, Snap and Win+arrows never reach any code of ours, and
the window knows nothing about Python, so a stalled or even suspended engine
cannot hold it up (`test_shell.py` suspends one and moves the window).

It replaced a frameless pywebview window hosted in the Python process, whose
title bar was drawn by the page: each drag went page -> script bridge ->
helper thread -> `WM_SYSCOMMAND`, so a mouse-up that beat the message started
a move with no button held, and every window event ran Python on the GUI
thread alongside the audio engine.

`window.py` compiles the program on first use (and when the source is newer)
with the C# compiler that ships with Windows, against the WebView2 libraries
pywebview installs, into `bin\` - no binary in the repository, nothing extra
to install, and it stays within C# 5 for that compiler. One window per state
file: a second launch signals the first through named events (show, reload,
quit) and leaves, which is also how the tray brings it back. Closing hides.
Position, size, maximized and *Always on top* live in `data\window.state`,
seeded once from the old `settings.window`; a position on a monitor that is
gone is brought back on screen. *Always on top* and *Reload interface* are in
the window's system menu. A renderer that dies or stops responding is
reloaded, a dead WebView2 browser process restarts the program, links to
other sites open in the default browser, and problems go to `logs\window.log`.
Exit code 2 means no WebView2: Hellrider then uses the default browser. The
profile stays in `data\webview`, so the page's preferences carried over.

**Tray** (`tray.py`) — pystray; the icon is the d20 with a status dot;
it runs on the main thread.

**Hotkeys** (`hotkeys.py`) — pynput `GlobalHotKeys`; rebuilt on every
settings save; any bad binding aborts registration with an error.

## 9. Session routines

`routines.py` — `parse(text)`: per line, strip, skip blanks and `#`
comments (a `#` after `open`/`run` belongs to the line), `shlex` in
non-POSIX mode, quotes stripped. `RoutineStore` keeps `start`/`end` in
`data\routines.json` (defaults on first run; the v2.0 default End that
said `bot leave` is upgraded once to `bot off`). `Runner.run(name,
text)` refuses while one is running, otherwise executes on a thread:
each step becomes `{line, status: running|ok|failed, detail}` in
`state`, bumping the engine's state version so every UI shows progress;
exceptions become `failed` with the message and the run continues; the
end is logged as a session event.

Actions are dispatched in `_do()` (see `user-guide.md` §8 for the
language). Bot power goes through `_bot_power()` →
`bot.configure({"enabled": …})` + `storage.write_settings` — the same
switch as Settings → Music → Music bot. `open <url>` remembers the browser window that
appears (diff of top-level windows before/after) so `close urls` can
`WM_CLOSE` exactly that; the second and later URLs are opened without
the new-window flag so they become tabs of it. `close "<prog>"` posts
`WM_CLOSE` to the program's windows and `taskkill /F` after 8 s.

## 10. State sync and the UI

One-way data flow: the browser fetches lists (`/api/presets`,
`/api/sounds`, `/api/scenes`) and receives pushes over `/ws`:

- `state` — `engine.get_state()` whenever `state_version` changed
  (`_bump()` after any control change). `content_rev` inside it tells
  clients to refetch lists (`bump_content()`, D50).
- `meters` — 20 Hz: input/broadcast RMS+peak+clip, gate, music tap
  snapshot, playing voices, health counters. A client sends
  `{"meters": false}` when its tab is hidden and the hub stops sending
  frames to it (a dozen forgotten tabs each painting meters is how
  Firefox once reached 15 GB).
- `music` — the YouTube Music snapshot + the bot snapshot, whenever
  either's `version` changed.
- `mixer` — only to clients that sent `{"mixer": true}` (the Mixer tab).
- `error` / `warning` / `info` — toasts from engine threads via
  `engine.notify` → `Hub.push_event_threadsafe`.

`static/app.js` (one file, `"use strict"`, no framework): `state` holds
the engine state and the lists; `renderVoices/Sounds/Scenes` rebuild
list DOM and register row references in `voiceEls/soundEls/sceneEls` so
meters and active marks update in place; the music strip and the dock
are built once and updated in place (1 Hz pushes must not rebuild a
slider mid-drag); meter painting is coalesced into one
`requestAnimationFrame` and skips repaints when nothing changed;
`renderSettings()` builds the whole sheet from the current state each
time it opens — one builder per tab (`settingsAudio` … `settingsSystem`),
each given a `section(title)` factory for its page, the tab remembered
per device; `setAppTab()` switches
sections and subscribes/unsubscribes the mixer stream. Per-device
preferences live in `localStorage` (`hr.*`): tap mode, theme, text size,
scenes column, open tab, settings tab. `index.html` is served with
`?v=<mtime>` cache-busting on the two assets and `no-cache` headers, so
a restart never runs old JS against new CSS.

## 11. Persistence

All JSON via `storage.atomic_write_json` (write `.tmp`, fsync, replace).
A file that fails to parse is copied to `*.corrupt-<stamp>.json`, defaults
are used, and the UI warns once (D57).

| file | holds |
|---|---|
| `data\settings.json` | everything in `settings.md` |
| `data\presets_builtin.json` | the 22 shipped voices (read-only, in git) |
| `data\presets_user.json` | overrides, customs, favourites, colours, icons, groups, order, fades, intensity, recent |
| `data\sounds.json` + `data\sounds\*.npy` + `data\sounds\orig\*` | soundboard metadata, processed clips, originals |
| `data\scenes.json` | scenes |
| `data\routines.json` | Start / End routine text |
| `data\mixer.json` | volume rules |
| `data\music_recent.json` | recently played |
| `data\google.json` | the Google sign-in (not in backups) |
| `data\dm_sample.wav` | the test line |
| `data\qr.png` | phone QR for the current LAN address |
| `data\webview\` | WebView2 profile (cookies/localStorage of the own window) |
| `logs\hellrider.log` (+ `.1`…`.5`) | rotating log, 2 MB × 5 |
| `logs\session.log` | what fired when |

Backups (`/api/backup`) zip `presets_user.json`, `sounds.json`,
`settings.json`, `scenes.json`, `routines.json`, `mixer.json`,
`music_recent.json`, `dm_sample.wav` and the sounds folder; restore
validates names, writes them and restarts the engine.

## 12. Testing

`.venv\Scripts\python -m pytest tests` (≈ 45 s). `conftest.py` re-points
every path at a scratch folder (`paths.use_data_dir`), so tests never
touch `data\` or `logs\`, and provides `spawn_app()` — a real
`app.main --no-audio` on a free port.

| file | covers |
|---|---|
| `test_presets.py` | every built-in renders finite, level-sane, real-time-safe audio (D35) |
| `test_crossfade.py` | crossfade mixer: no clicks, no dip, re-activation mid-fade |
| `test_ring.py` | the ring buffer and its drop/dup corrections |
| `test_library.py` | clip import, trim, loudness, playback pool |
| `test_gate.py` | the noise gate |
| `test_audition.py` | test-line rendering incl. the whole-block padding |
| `test_music.py` | tap mixing, ducking, compensation, monitor copy, stereo FIFO + bot source |
| `test_goxlr.py` | JSON-patch tracking, fader → volume/mute mapping |
| `test_dial.py` | a fast spin against a target whose reading is stale (the bug: twenty detents, +2), writes in order and never closer than the gap even when a write takes time, a rate-limit refusal retried after the wait asked for, a report that lags the write not dragging the knob back (the real YouTube Music lagged 5 s), a change made elsewhere still winning, twenty parallel turns losing nothing, fractions adding up on a whole-number target |
| `test_bot.py` | parked semantics, join lock, `wait_online`, routines switching the bot on/off, End routine upgrade |
| `test_discord_plugin.py` | the standalone UlanziDeck plugin: its package rules, that it carries no dependencies, and the plugin running under **UlanziDeck's own Node** against a stand-in deck (handshake, acknowledgements, every key drawn, a settings page answered). One test presses the key against the real Discord, behind `HELLRIDER_TOUCH_DISCORD=1` |
| `test_shell.py` | the native window: an OS frame, the page inside it, every engine thread suspended while it moves and answers, closing hides, a second launch shows it, the system menu's *Always on top*, opening where it was and never off-screen |
| `test_ytmusic_play.py` | a play must end in music: against a stand-in for YouTube Music Desktop's player with its startup quirk (a first play on the restored song sticks in buffering, or is ignored), the play is watched and given a pause + play; a pause pressed meanwhile is not overruled, a volume change is not mistaken for one, the rescue keeps to the rate limit. With nothing loaded a play resumes the remembered last song (changeVideo), which survives a restart; `unlock_play` turns off only "continue where you left off" when it would lock the player, keeps the rest of YouTube Music's config as it was, and leaves other combinations alone |
| `test_autostart.py` | the Startup entry is a shortcut to pythonw.exe and no step goes through cmd or a batch file (`cmd /K` kept a prompt open after every boot) |
| `test_lite.py` | the Lite edition answers instead of crashing where a part is missing, still plays voices and sounds, and the full edition beside it is unchanged |
| `test_deck_plugin.py` | the UlanziDeck plugin package holds together: manifest rules, every file it names, every action the main service handles |
| `test_deck_live.py` | stands in for UlanziDeck — serves the plugin, opens it in a headless browser, speaks the deck's websocket protocol, and checks a press and a release against a real Hellrider |
| `test_routines.py` | parsing, execution against the real engine |
| `test_settings.py` | defaults stay in step with each module's `DEFAULTS`, merge/recovery, mixer queue |
| `test_api.py` | the HTTP API against a spawned app |
| `test_ui.py` | headless Edge/Chrome over the DevTools protocol: boot, voice switch, editor, settings tabs, scenes, the Session picker, the title bar's own buttons, the top bar at 1280–2600 px and the layout at 430–1600 px |

Tools: `tools\render.py` renders a sample through a preset offline
(`--list` lists presets), `tools\devices.py` lists WASAPI endpoints and
what auto-detect would pick, `tools\make_samples.py` synthesises the dry
voice samples the tests use, `tools\stop.ps1` is run.bat's failsafe,
`tools\rollback.bat` checks out a tagged version's program files.

## 13. Conventions, decisions, limits

- Windows only, by design (WASAPI, GoXLR, VB-Cable, WebView2, pycaw).
- No authentication on the API: it is meant for the LAN the phone is on
  (D55). Don't expose the port to the internet.
- Every control endpoint is idempotent and safe to hammer (D51);
  `/trigger/*` are GET aliases for controllers that can only fetch a URL
  (D52).
- Secrets (`music.token`, `discord.token`) never reach the UI
  (`public_settings()` masks them) but are in `settings.json` and backups.
- The UI is deliberately single-file and framework-free; CSS colour is
  functional (blue = voices, ember = sounds, magenta = scenes, violet =
  preview/settings, crimson = stop/music). Three themes are per device.
- Known limits: the music tap needs the tapped channel at 48 kHz; the
  Discord bot needs a Guild Install with the Members intent; YouTube
  Music search depends on ytmusicapi keeping up with Google; the Windows
  mixer sees only sessions of the current user; `close urls` can only
  close windows it saw appear.

**v3.6: the bot is the only way to Discord.** The microphone route is gone:
`MusicTap.mix_into` only computes the duck envelope, which the bot applies in
`stereo_read`. The tap is open while `MusicTap.wanted()` - the bot streams
(`stereo_on`) or monitor mode - and `Engine.follow_music()` opens or closes it;
the bot calls it on join, leave, drop and stop. Restarting the whole app
(`main.restart_app`) spawns a small waiter that starts `relaunch_command()` once
this process has gone, then quits through the tray like *Quit*.
