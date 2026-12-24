# Hellrider — HTTP and WebSocket API

Everything the UI does goes through this API, so anything else can drive
Hellrider the same way: `curl`, a Stream Deck, AutoHotkey, a script. Base URL
`http://127.0.0.1:8787`, on this PC only. Paired phones have an address and rules of
their own, see *Phones* below.

## Who gets in

Every request needs a key (`app/guard.py`). They are in `data\keys.json`, made at
the first start, and *Settings > System > Security > Make new keys* replaces them.

| key | sent as | may |
|---|---|---|
| `local` | header `X-Hellrider-Key` | everything; for your own scripts and Hellrider's own programs |
| `ui` | cookie `hellrider` (HttpOnly, SameSite=Strict) | everything, from Hellrider's own page only |
| `deck` | `?k=` in the address | GET `/trigger/*`, `/api/presets`, `/api/sounds`, `/api/scenes`, `/api/music/playlists`, `/api/music/art`, and `/ws` |

```
curl -H "X-Hellrider-Key: <local>" http://127.0.0.1:8787/api/state
curl "http://127.0.0.1:8787/trigger/morph/on?k=<deck>"
```

A request is refused with `403` without a key or when a website sent it, with
`421` when it was meant for another address than `127.0.0.1` or `localhost`, with
`413` above 1 MB (512 MB for sounds, 2 GB for a restore) and with `411` without a
length. Only `GET /api/app/version` needs no key: the updater asks it.

| call | does |
|---|---|
| `GET /enter?t=` | a ticket that works once, within ten minutes: gives a window its cookie. Hellrider makes one for its own window and for tray → *Open UI* |
| `POST /api/ticket` `{page}` | the address of a log, the button links or the backup, to be opened once in a browser: `{ok, url}` |
| `GET /api/security` | `{firewall_rule}`: whether an older version's rule is still there |
| `POST /api/security/new-keys` | replaces all three keys and closes every open connection |
| `POST /api/security/close-firewall` | removes the old rule (Windows asks for an administrator) |

### Phones

`app/phones.py`. While a phone is paired or being paired, port 8788 (the main one + 1)
listens on the home network. None of the three keys above work there.

| call, on the PC | does |
|---|---|
| `GET /api/phones` | `{open, address, port, error, pairing, phones: [{id, name, added, seen, blocked, here}]}` |
| `POST /api/phones/pair` | a new QR code: works once, for 120 s |
| `POST /api/phones/pair/code` `{code, name}` | the six digits the phone shows; five tries, 180 s |
| `POST /api/phones/pair/cancel` | stops the pairing |
| `PUT /api/phones/{id}` `{name?, blocked?}` | another name; blocking closes its connection at once |
| `DELETE /api/phones/{id}` | forgets the phone |

| call, on the phone's port | does |
|---|---|
| `POST /phone/pair` `{nonce, name, mac}` | shows it has read the QR code |
| `POST /phone/hello` `{id, r, mac}` | opens a session: `{sid, mac}`; `202` until the code is typed |
| the routes in `ALLOWED` | header `X-Hellrider-Phone: sid.number.mac` (`?p=` for `/ws`), the mac over method, address, session, number and body; a number counts once |

Conventions:

- Bodies and responses are JSON unless stated. A control call answers
  `{"ok": true}`; a failure answers `{"ok": false, "error": "…"}` with
  `400` (bad input), `404` (unknown id), `409` (cannot do that right now)
  or `503` (that integration is not running).
- Every control endpoint is idempotent: activating the active voice, or
  stopping a sound twice, is a no-op, never a reset.
- `/trigger/*` are **GET** aliases that answer plain text (`OK`), for
  controllers that can only fetch a URL. `GET /api/trigger-map` lists all
  of them for *your* voices, sounds and scenes.
- ids: voices (`goblin`, `custom_3`), sounds (`door-opening`), scenes
  (`throne-room`) — as listed by their `GET` endpoints.

Contents: [state](#state) · [voice controls](#voice-controls) ·
[soundboard playback](#soundboard-playback) · [scenes](#scenes) ·
[test line](#test-line-and-audition) · [music](#music) · [Discord
bot](#discord-bot) · [Windows mixer](#windows-mixer) · [session
routines](#session-routines) · [startup manager / GoXLR](#startup-manager-and-goxlr) ·
[engine](#engine) · [presets](#presets) · [sounds](#sounds) ·
[scenes CRUD](#scenes-crud) · [devices & settings](#devices-and-settings) ·
[backup](#backup-and-restore) · [triggers](#triggers) · [logs](#logs-and-misc) ·
[WebSocket](#websocket-ws)

---

## State

`GET /api/state` — the full engine state (also pushed over the socket):

```
version, content_rev          counters (see WebSocket)
status                        running | setup_required | reconnecting | error
bypass, active_preset, fading, morph
preview        {on, mode: private|live}
devices        {capture|broadcast|monitor: {name, state: ok|missing|error|reconnecting|failed, mode: shared|exclusive|-}}
playing        [{voice_id, sound_id, pos, loop, fading, gain_db}]
recent         [preset ids]
settings       everything in settings.json, tokens masked as "***"
recovered_files
latency        {dry, voice, monitor, current, stft}   ms
gate_learning
music_tap      {state, error, level, duck_db, comp_db, underruns, slips, drops}
goxlr          {connected, error, serial, device, levels: {channel: [percent, muted, fader or null]}, profile, mic_profile, gate, compressor, faders}
routine        {running, name, steps: [{line, status: running|ok|failed, detail}]}
output         {name, volume, muted, goxlr} or null: what the user listens on
launcher       {cfg, report, goxlr_running, goxlr_path}
sample         {recording, seconds}
diagnostics    {block, underruns{broadcast,monitor,input}, drift{drops,dups,last_minute}, fill{...}, cpu_ms_per_block, cpu_budget_ms, callback_errors, hard_errors}
clients        {total, local}
urls           {local: "http://127.0.0.1:<port>", port}
edition        "full" | "lite"
```

In the **Lite** edition `routine`, `launcher` and `goxlr` are absent (or
null), `/api/music` answers with `ytm: null, bot: null`, the routine
endpoints answer 503, and `/api/trigger-map` lists no music or
session URLs. Everything else — voices, sounds, scenes, settings, the
mixer, the logs — is identical.

## Voice controls

| call | body | does |
|---|---|---|
| `POST /api/bypass` | `{fade?: ms}` | back to your own voice |
| `POST /api/preset/{pid}/activate` | `{fade?: ms}` | switch to a voice (404 unknown) |
| `POST /api/preset/{pid}/deactivate` | `{fade?: ms}` | dry, but only if that voice is the active one (push-to-voice release) |
| `POST /api/morph` | `{on: bool}` | MORPH |
| `POST /api/preview` | `{on: bool}` | PREVIEW |

`fade` overrides the crossfade in ms (0 = hard cut, max 1500); otherwise
MORPH time, the voice's own fade, or the default apply.

## Soundboard playback

| call | body | does |
|---|---|---|
| `POST /api/sound/{sid}/play` | `{start?: seconds}` | play a clip (from inside it with `start`); returns `{ok, voice_id}` (404 unknown clip; 409 and a warning toast when no output device is running) |
| `POST /api/sound/{sid}/stop` | — | stop every copy of that clip (with the clip's fade-out) |
| `POST /api/voice/{vid}/stop` | `{fade?: ms}` | stop one playing copy; no body = the clip's fade-out, `0` = at once |
| `PUT /api/voice/{vid}` | `{gain_db?: -24..12, loop?: bool}` | live changes to one playing copy (the now-playing dock) |
| `POST /api/sounds/stop-all` | — | STOP ALL (20 ms fade) |

## Scenes

`POST /api/scene/{sid}/trigger` — switch voice (or dry), play its sounds,
start its playlist. 404 unknown.

## Test line and audition

| call | body | does |
|---|---|---|
| `POST /api/sample/record` | `{seconds?: 1..10}` | record the test line from the microphone (409 if the mic is not running) |
| `GET /api/eq` | — | `{on, preset, presets: [{id, name, gains, own}], bands, limit}` |
| `PUT /api/eq` | `{on?, preset?}` or `{listen: gains \| null}` | switch, choose; `listen`: hear ten bands (dB) without saving them |
| `POST /api/eq/preset` | `{name, gains}` | a preset of your own, chosen at once |
| `PUT` / `DELETE /api/eq/preset/{id}` | `{name?, gains?}` | change or delete one of your own (400 for a standard one) |
| `GET /api/hotkeys` | | `{enabled, bindings: [{combo, action, error}], apps}` |
| `POST /api/hotkeys/listen` | `{on}` | the hotkeys do nothing while Settings waits for one to be pressed (20 s at most) |
| `PUT /api/mixer/app` | `{exe, volume?, mute?, output?, input?, group?}` | one row of the Mixer: a program with all its sessions |
| `PUT /api/mixer/group` | `{group, volume?, mute?}` | every app of a group; the balance inside it stays |
| `PUT /api/goxlr/level` | `{channel, volume?, muted?}` | a GoXLR channel, 0-100 % |
| `PUT /api/output` | `{volume?, mute?}` | the output and master volume in the top bar: the GoXLR's headphones, or Windows' default output |
| `POST /api/audition` | `{preset: id \| null}` | play the test line through a voice (null = dry), headphones only (409 with a reason) |

## Music

| call | body / query | does |
|---|---|---|
| `GET /api/music` | — | `{ytm: <YouTube Music snapshot>, tap: <music_tap>, bot: <bot snapshot>, settings: settings.music}` |
| `POST /api/music/cmd` | `{command, data?}` | one of `playPause play pause next previous setVolume mute unmute seekTo shuffle repeatMode playQueueIndex toggleLike toggleDislike volumeUp volumeDown` (400 otherwise; 409 with YouTube Music's message) |
| `POST /api/music/player/check` · `show` · `restart` | — | Hellrider's own player: test its parts, show its window, start it again |
| `POST /api/music/play` | `{playlistId?, videoId?}` | play a playlist and/or a song |
| `POST /api/music/play-item` | `{videoId?, playlistId?, browseId?, radio?}` | play a search result: a song, a playlist, an album (`browseId` → its audio playlist), or a radio from a song |
| `GET /api/music/search` | `q, type=all\|songs\|albums\|artists\|playlists\|videos, limit≤40, typing=1` (only the newest of those is looked up) | `{results: [{type, title, subtitle, thumb, videoId, playlistId, browseId, duration}], error}` |
| `GET /api/music/recent` | — | `{recent: [{id, title, artist, thumb, t}]}` (last 60) |
| `GET /api/music/home` | — | `{listen_again: [song], mixes: [song + {mix: true, song_title, artist}]}` from Hellrider's play history (`data\music_recent.json` → `plays`) |
| `POST /api/music/playlists/refresh` | — | re-read the library |
| `POST /api/music/library/connect` / `disconnect` | — | the YouTube Music sign-in that shows saved playlists by other people: opens a window on the PC (409 if it is open) / signs out and deletes the sign-in |
| `POST /api/music/playlists/follow` | `{text}` (one or more playlist links) or `{playlistId}` | put other people's playlists on Hellrider's list; `{ok, added, have, failed, left}`, 400 no playlist in it, 409 not shown by YouTube Music |
| `POST /api/music/playlists/unfollow` | `{playlistId}` | take one off again (YouTube Music itself is not touched); 404 unknown |
| `GET /api/music/art` | — | the current track's cover, fetched by Hellrider so a deck key can draw it; 404 when nothing is playing |
| `GET /api/music/open` | `type=album\|artist\|playlist, id` | `{ok, title, subtitle, thumb, playlistId, mixId?, tracks, albums}`, or `{ok: false, reason}` (`private`: a playlist only its owner can see) |
| `POST /api/music/queue` | `{op: "next"\|"end", videoId\|playlistId\|browseId}` or `{op: "remove", index}` or `{op: "move", from, to, videoId}` or `{op: "save", title}` | into / out of the queue, another place in it, or all of it as a new private playlist (`{id, songs}`) |
| `POST /api/music/playlists/pin` | `{playlistId, on}` | keep a playlist on top |
| `POST /api/music/like` | `{videoId, like}` | like a song; 409 without a sign-in |
| `POST /api/music/liked` | `{ids}` | `{liked: {videoId: bool}}`, empty without a sign-in |
| `POST /api/music/playlist-add` | `{videoId, playlistId}` or `{videoId, title}` | add to a playlist, or to a new private one |

YouTube Music snapshot: `connected, error, account{connected}, track{title, artist, album, id, duration, thumb, like},
player{playing, state, progress, volume, muted, repeat, ad}, queue{index,
items[{i, title, author, duration, videoId, selected}]}, playlists[{id,
title, thumb, followed?, saved?}]` (`followed`: someone else's, from
the library (`saved`) or added by hand), `library{signed_in, busy, error, at, count}`.

## Discord bot

| call | body | does |
|---|---|---|
| `POST /api/discord/join` | `{channel_id}` | join that voice channel (409 if the bot is off/starting/in error, or with the join error; a join already in progress is waited for) |
| `POST /api/discord/leave` | — | leave and stay out (parked) until the next join |

Bot snapshot (in `/api/music` and the `music` push): `configured,
enabled, status: off|starting|online|joined|error, error, user, joined{guild,
channel, bitrate, channel_id}, guilds[{id, name, channels[{id, name, bitrate,
members[{id, name}]}]}], parked, channel_id, bitrate_kbps, follow_user_id,
gain_db, frames, starved, quiet`.

Configuration (token, enabled, home channel, "that's me", level, bitrate)
is `PUT /api/settings {discord: {…}}` — see settings.

## Windows mixer

| call | body | does |
|---|---|---|
| `GET /api/mixer` | — | `{sessions: [{pid, exe, name, volume, mute, peak, active, device, channel, pinned, rule, routable, output, input, recording}], devices: [...], rules: {exe: {volume?, mute?, output?, input?}}, error, device_error}` |

`devices` (refreshed every 3 s while a client is subscribed to the mixer
stream): `{id, name, kind: playback|recording, channel, volume, mute,
default, comms}` — `volume` is null for an endpoint with no volume control
of its own.
| `PUT /api/mixer/session` | `{pid, volume?: 0..100, mute?: bool, output?: device id, input?: device id}` | change one app (applied by the worker within 0.5 s). `output` / `input`: the device Windows gives it, `""` = the default; remembered as a rule. 400 for an unknown device or app |
| `PUT /api/mixer/device` | `{id, volume?: 0..100, mute?: bool, default?: true, comms?: true}` | one endpoint: its own volume/mute, or make it the device Windows uses (`default` = console + multimedia, `comms` = the one calls get). 400 without an id; a device that is gone is reported in the next snapshot's `device_error`, not in the reply |
| `PUT /api/mixer/rule` | `{exe, volume?, mute?, remove?}` | store / delete a rule; returns `{ok, rules}` |

## Session routines

| call | body | does |
|---|---|---|
| `GET /api/routines` | — | `{start, end, actions: [[template, description]], state}` |
| `PUT /api/routines` | `{start?, end?}` | save routine text |
| `POST /api/routines/run` | `{name: start\|end, text?}` | run the saved routine, or `text` as an unsaved test run (409 while one runs) |
| `GET /api/programs` | — | `{programs: [{id, name, path, there}]}`: what `open "name"` may start |
| `POST /api/programs` | — | opens Windows' file window on the PC and answers when the user has chosen: `{ok, added, programs}`, `added` null when cancelled |
| `DELETE /api/programs/{id}` | — | a routine can no longer open it |
| `GET /api/hue` | — | `{paired, lost, address, own_certificate, pairing: {state: press\|done\|over, left, why} \| null}` |
| `GET /api/hue/things` | — | asks the bridge: `{ok, paired, rooms: [{name, scenes}], lamps: [{name, color}]}`; `ok: false` with `why` when it does not answer |
| `POST /api/hue/pair` | `{address}` | checks that a Hue Bridge is there, then waits 60 s for its button (`GET /api/hue`); 409 with the reason. `POST /api/hue/cancel` stops waiting |
| `PUT /api/hue` | `{address}` | the paired bridge has another address |
| `DELETE /api/hue` | — | forgets the bridge and its key |

Progress is in `state.routine` (pushed over the socket); a step's `n` is the number of its line, from 0.

## Startup manager and GoXLR

| call | does |
|---|---|
| `GET /api/launcher` | the launcher snapshot (cached 5 s) |
| `POST /api/launcher/start` | run the helpers now |
| `GET /api/goxlr/ui` | `{url, connected}` — the GoXLR Utility's web UI |

## Engine

| call | does |
|---|---|
| `POST /api/gate/learn` | measure the room for 3 s and set the gate threshold |
| `POST /api/test-tone` | 1 s of pink noise to Discord |
| `POST /api/engine/restart` | full engine restart |
| `POST /api/undo/{token}` | restore a deleted preset / sound / scene (`{ok, restored}`; 404 expired — tokens live 45 s) |

## Presets

| call | body | does |
|---|---|---|
| `GET /api/presets` | — | `{presets: [...], groups: [...]}` — each preset: `id, name, group, group_id, color, icon, favourite, custom, modified, fade_ms, intensity, chain, nodes: [{type, label, params: [{name, label, min, max, step, unit, curve, options, value}]}], has_spectral` |
| `POST /api/presets` | `{from: pid, name}` | *Save as new*: a custom copy with the current live parameters; `{ok, id}` |
| `PUT /api/presets/{pid}` | `{params?: [{node, name, value}], intensity?, commit?, favourite?, color?, icon?, group?, fade_ms?, name?, save?}` | live parameter changes (not persisted until `save: true`), and the side data (persisted at once). `commit: true` with `intensity` tells other clients to refresh. 400 for a bad colour/icon/empty group. |
| `POST /api/presets/{pid}/move` | `{before?: pid, delta?: ±n}` | reorder |
| `POST /api/presets/group-rename` | `{from, to}` | rename a group |
| `DELETE /api/presets/{pid}` | — | custom presets only; `{ok, undo: token}` |
| `POST /api/presets/{pid}/reset` | — | built-ins only: back to factory sound |

Colours: `azure teal indigo violet magenta crimson ember amber moss
steel`. Icons: see `ICONS` in `app/engine/presets.py`.

## Sounds

| call | body | does |
|---|---|---|
| `GET /api/sounds` | — | `{sounds: [meta...], categories}` |
| `POST /api/sounds` | multipart `files` | import; `{ok, imported: [meta], errors: [{file, error}]}` |
| `PUT /api/sounds/{sid}` | `{name?, category?, gain_db?, favourite?, retrigger?: overlap\|restart, color?, icon?, loop?, fade_out_ms?, trim?: [start, end], retrim?: true}` | edit; `trim`/`retrim` re-process the clip from the original |
| `POST /api/sounds/{sid}/move` | `{before?, delta?}` | reorder |
| `POST /api/sounds/category-rename` | `{from, to}` | `{ok, moved}` |
| `DELETE /api/sounds/{sid}` | — | `{ok, undo}` — files are purged when the undo expires |

Sound meta: `id, name, category, gain_db, favourite, color, icon,
retrigger, loop, fade_out_ms, orig, added, orig_duration, trim_start,
trim_end, auto_trim, duration, lufs, norm_db, peaks[200], peaks_full[200]`.

## Scenes CRUD

| call | body | does |
|---|---|---|
| `GET /api/scenes` | — | `{scenes: [{id, name, color, icon, preset, sounds, fade_ms, playlist, playlist_name, created}]}` |
| `POST /api/scenes` | `{name, preset?, sounds?, fade_ms?, color?, icon?, playlist?, playlist_name?}` | create; `{ok, scene}` |
| `PUT /api/scenes/{sid}` | same fields | update |
| `POST /api/scenes/{sid}/move` | `{before?, delta?}` | reorder |
| `DELETE /api/scenes/{sid}` | — | `{ok, undo}` |

## Devices and settings

`GET /api/devices` — `{capture: [...], playback: [...], current: {role:
{name, state, attempts}}}` (WASAPI endpoints: `index, name,
max_input_channels, max_output_channels, default_samplerate`).

`GET /api/settings` — settings with tokens masked.

`PUT /api/settings` — any subset of (see `settings.md` for values):

```
profile: low | balanced | safe            sets block_size / safe_mode / exclusive together
devices: {capture?, broadcast?, monitor?}  name or null = auto           -> engine restart
block_size, safe_mode, exclusive                                          -> engine restart
crossfade_ms, morph_ms, preview_mode, notify_corrections, autostart
gains: {broadcast_voice?, broadcast_sounds?, monitor_voice?, monitor_sounds?}
gate: {enabled?, threshold_db?, attack_ms?, hold_ms?, release_ms?, floor_db?}
music: {duck_enabled?, duck_db?, duck_threshold_db?}
discord: {token?, enabled?, gain_db?, follow_user_id?, channel_id?, bitrate_kbps?}
launcher: {goxlr?, close_goxlr_ui?}
deck: {icons?: lucide|tabler, theme?}
hotkeys: {enabled?, bindings?: [{combo, action}]}                        `GET /api/hotkeys` tells what is wrong with each
```

Answer: `{ok, restarting}`.

## Backup and restore

`GET /api/backup` — a zip download (`hellrider-backup-<stamp>.zip`) of
`presets_user.json`, `sounds.json`, `settings.json`, `scenes.json`,
`routines.json`, `mixer.json`, `music_recent.json`, `dm_sample.wav` and
the sounds folder. The bot token and the keys are not in it.
`POST /api/restore` — multipart with the zip; `{ok, files, restarting}`
(400 if it is not a Hellrider backup, or a damaged one: everything is checked
before anything is replaced). This PC keeps its own bot token and program paths, and routine lines
that run commands come in switched off (`switched_off` counts them).

## Triggers

Plain-text GET endpoints; `GET /api/trigger-map` prints the full list
with labels for every current voice, sound and scene.

```
/trigger/bypass[?fade=ms]                 No filter
/trigger/preset/{pid}[?fade=ms]           activate a voice
/trigger/preset/{pid}/hold/down           push-to-voice press ...
/trigger/preset/{pid}/hold/up             ... and release
/trigger/scene/{sid}                      fire a scene
/trigger/sound/{sid}                      play a sound
/trigger/sounds/stop-all                  STOP ALL
/trigger/preview/on | off | toggle         PREVIEW
/trigger/morph/on | off | toggle          MORPH
/trigger/gate/on | off | toggle           the noise gate
/trigger/music/play | pause | toggle | next | previous | like | shuffle | repeat | mute
/trigger/bot/on | off | join | leave | toggle    the Discord music bot
/trigger/volume/{target}?delta=±1 | ?to=-6     ride a level (also &seq= &n= &pt=, for the log)
/trigger/engine/restart                   reopen the three devices
/trigger/session/start | end              run a routine ("busy" if one is running)
/trigger/state                            JSON: everything a controller lights its keys with
```

The toggles answer with the state they left behind (`on` / `off`), and
`/trigger/volume/...` with the new value, so a controller can light its own
key from the reply instead of asking again.

`volume` targets are the four `gains` keys (`monitor_voice`,
`monitor_sounds`, `broadcast_voice`, `broadcast_sounds`, ±dB, clamped to
−24…+12) plus `music`, which is deliberately the same slider the music
strip shows: the GoXLR's Music channel in percent.
The change applies at once; `data\settings.json` is written two seconds
after the knob stops, not once per detent.

**Every detent counts, in order** (`app/dial.py`). A knob's delta is added
to the last value *asked for*, under a lock - not to a fresh reading -
because twenty detents arrive in well under a second and YouTube Music's
volume, as Hellrider knows it, is only as new as its last poll (once a
second while playing). Adding each detent to that reading is what once made
twenty clicks move the music by two.

When is the reading the truth again? Not after a fixed time: YouTube Music
was measured taking a volume at once and still *reporting* the old one five
seconds later. So Hellrider keeps its own value until the reading shows what
was actually written. A reading that is only the value from before the
spin, or one of Hellrider's own earlier writes, has simply not caught up; any
other value means somebody changed it elsewhere, and that wins at once
(after 15 s the reading is believed regardless).

YouTube Music is written at most every 0.35 s, always with the latest total,
one write at a time, the gap counted from the start of the previous one -
its companion server refuses a burst ("Rate limit exceeded, retry in 1
second"), and a refused write is sent again after the wait it asks for (five
tries, then it waits for the next detent). Hellrider's own levels are read
and written inside one lock.

`seq`, `n` and `pt` are optional and only for the log: which detents a
request carries, how many, and when the first one was turned (ms since
1970). **`logs\dial.log`** has a line, with milliseconds, for each request
as it *arrives* (`recv`, including how long ago the plugin saw the detent),
for what it was *added to* (`apply`, and whether the base was the own target
or a reading), and for what actually *reached* the target (`write`, or
`FAILED` with the reason).

`/trigger/bot/...` goes through the routine runner, so a key does exactly
what a routine's `bot join` line does - power on first if it has to, then
into the channel you are in.

`hold/down` remembers the voice that was active and `hold/up` puts it back
(dry, if there was none), so a held key can be used in the middle of a
scene. A `hold/up` for a voice that something else has since replaced does
nothing. Both take `?fade=ms`.

An answer to the deck key carries `Access-Control-Allow-Origin: *`, because a deck
plugin is a different origin and could not read it otherwise. No other answer does.

## Logs and misc

| call | does |
|---|---|
| `GET /api/logs/tail?n=200` | `{lines}` — the last lines from memory (≤ 400) |
| `GET /logs/hellrider.log[?download=1][&tail_kb=N]` | the log file as text |
| `GET /api/session?n=200` | `{events: [{t, kind, label, detail}]}` — this session's voice/sound/scene events (≤ 1000) |
| `GET /logs/session.log` | the session log file |
| `GET /` | the UI (`Cache-Control: no-cache`; assets are versioned by mtime) |
| `/static/*` | assets |

## WebSocket `/ws`

Server → client, JSON, one object per message:

```
{"t": "state",   "data": <GET /api/state>}                     on every state change
{"t": "music",   "data": <YouTube Music snapshot + "bot">}     on every change
{"t": "meters",  "input": {rms, peak, clip}, "broadcast": {...}, "gate": {enabled, open, gain_db, level_db, threshold_db},
                 "music": <music_tap>, "voices": [playing], "health": {underruns, overflows, corrections}}   20 Hz
{"t": "mixer",   "data": <GET /api/mixer>}                     Mixer-tab clients only, on change
{"t": "error" | "warning" | "info", "message": "…"}            toasts
```

Client → server: `{"meters": false}` pauses the meter frames for this
client (a hidden tab), `{"meters": true}` resumes; `{"mixer": true}`
subscribes to mixer snapshots (an immediate one is sent), `{"mixer":
false}` unsubscribes. Anything else is ignored.


Restarts: `POST /api/discord/restart` logs the bot out and in again and sends
it back into its channel (409 without a token). `POST /api/app/restart` quits
Hellrider - window, tray, bot, audio - and starts it again with the same
arguments; the bot's channel is handed over in `data\restart.json` (read once,
within 120 s).
