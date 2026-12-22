# Hellrider — settings and data files reference

`data\settings.json` is written by the app (atomic writes) and read at
start; missing keys are filled with the defaults below, unknown keys are
kept. Every key can also be set through `PUT /api/settings` (`api.md`).
"Restart" means the audio engine restarts when the value changes (about
a second of silence); everything else applies live.

Values are validated on the way in (`clean()` in each module): numbers
are clamped to their range, unknown choices fall back to the default.

## Audio

| key | default | range / values | restart | where in the UI |
|---|---|---|---|---|
| `devices.capture` | `null` (auto) | a WASAPI device name (exact, substring or fuzzy match) | yes | Settings → Audio → Audio devices |
| `devices.broadcast` | `null` | ″ | yes | ″ |
| `devices.monitor` | `null` | ″ | yes | ″ |
| `block_size` | `256` | 128 · 256 · 512 · 1024 samples | yes | Audio → Latency |
| `safe_mode` | `false` | forces block 1024 and 6 blocks of buffering | yes | Audio → Latency, tray menu |
| `exclusive` | `false` | WASAPI exclusive mode for the mic and the cable | yes | Audio → Latency |
| `gains.broadcast_voice` | `0.0` | −24 … +12 dB | no | Audio → Levels |
| `gains.broadcast_sounds` | `0.0` | ″ | no | ″ |
| `gains.monitor_voice` | `0.0` | ″ | no | ″ |
| `gains.monitor_sounds` | `0.0` | ″ | no | ″ |
| `preview_mode` | `"private"` | `private` (table hears you dry while you preview) · `live` | no | Audio → Preview mode |

Auto-detect order: capture `Chat Mic (TC-HELICON GoXLR Mini)` → any
`chat mic`; broadcast `CABLE Input (VB-Audio Virtual Cable)` → any `cable
input`; monitor GoXLR `Sample` → `Music` → `System`.

## Voices

| key | default | range | where |
|---|---|---|---|
| `crossfade_ms` | `15` | 0 … 1500 ms — the default voice switch | Settings → Voices |
| `morph_ms` | `1000` | 0 … 1500 ms (UI: 100 … 1500) — used while MORPH is on | ″ |

Per-voice crossfades, intensity, colours etc. are in `presets_user.json`.

## Microphone gate (`gate`)

| key | default | range | notes |
|---|---|---|---|
| `enabled` | `false` | | *Learn room noise* switches it on |
| `threshold_db` | `-45.0` | −80 … 0 | opens at ≥ threshold, closes 6 dB below it after the hold |
| `attack_ms` | `5.0` | 0.5 … 100 | not in the UI |
| `hold_ms` | `120.0` | 0 … 1000 | |
| `release_ms` | `150.0` | 10 … 2000 | |
| `floor_db` | `-80.0` | −80 … −6 | closed gain; not in the UI |

## Music (`music`)

| key | default | range / values | notes |
|---|---|---|---|
| `device` | `"Game"` | substring of a playback device name (≤ 64 chars) | *Music from*; picked up while the bot is in a channel; must not be Hellrider's headphone channel |
| `duck_enabled` | `true` | | |
| `duck_db` | `-8.0` | −30 … 0 | how far the music dips under the voice |
| `duck_threshold_db` | `-42.0` | −70 … −10 | voice RMS that counts as speaking |
| `monitor` | `false` | | Hellrider plays the music into the headphones itself; YouTube Music is pinned to 100 % |
| `monitor_db` | `0.0` | −40 … +6 | the *You hear* level in monitor mode |
| `monitor_mute` | `false` | | mute for me only |
| `token` | `null` | | the companion-server token; set by pairing, cleared by *Disconnect*; never accepted from `PUT /api/settings` |
| `player` | `"builtin"` | `builtin` `desktop` | who plays YouTube Music: Hellrider itself, or the YouTube Music Desktop app. Needs a restart |


Until v3.6 there were also `enabled`, `route` (`mic` / `bot`) and `gain_db`: the
bot is now the only way to Discord, and its level is `discord.gain_db`. Old
values in a settings file are ignored.

## Discord bot (`discord`)

| key | default | range / values | notes |
|---|---|---|---|
| `token` | `null` | | bot token from the Developer Portal (a secret) |
| `enabled` | `false` | | the power switch; flipped by *Start/Stop the bot* and by routines (`bot on/off/join`) |
| `gain_db` | `0.0` | −40 … +12 | *Music level in Discord*; also the player's Discord slider |
| `follow_user_id` | `null` | a Discord user id | "that's me": `bot join` joins the channel this user is in; without a home channel the bot follows them |
| `channel_id` | `null` | a voice channel id | the home channel: joined when online, rejoined after a drop |
| `bitrate_kbps` | `0` | 0 (channel's own) · 1 … 512 | Opus encoder bitrate (*Encode at*); applied at the next join |

## GoXLR Utility link (`goxlr`)

`native` (default `false`): Hellrider runs the GoXLR itself, without the
Utility. Needs a restart. See goxlr-native.md.

| key | default | values | notes |
|---|---|---|---|
| `enabled` | `true` | | the fader drives YouTube Music's volume |
| `fader_channel` | `"Music"` | Mic LineIn Console System Game Chat Sample Music Headphones MicMonitor LineOut | which channel's fader to follow |
| `sync_volume` | `true` | | not in the UI (`enabled` covers it) |
| `sync_mute` | `true` | | the fader's mute button mutes YouTube Music |

## Startup manager (`launcher`)

| key | default | notes |
|---|---|---|
| `goxlr` | `true` | start `goxlr-daemon.exe` if it is not running |
| `ytmusic` | `true` | start YouTube Music Desktop hidden (only when it plays the music) |
| `close_goxlr_ui` | `true` | close the Utility's own viewer window when it appears |
| `goxlr_path` | `null` | override the auto-detected `goxlr-daemon.exe` |
| `ytmusic_path` | `null` | override the auto-detected `youtube-music-desktop-app.exe` (or `Update.exe`) |

## Window (`window`)

| key | default | notes |
|---|---|---|
| `w`, `h` | `1500`, `900` | size when not maximised; trimmed on start if it no longer fits the screen it opens on |
| `x`, `y` | `null` | position; null = let Windows place it |
| `on_top` | `false` | the pin |
| `maximized` | `false` | |

Written by the window itself (debounced), including after a snap — half a
1080p screen comes back as `w: 960`. Editing by hand takes effect at the
next start.

## Controls and system

| key | default | notes |
|---|---|---|
| `hotkeys.enabled` | `false` | global hotkeys (pynput) |
| `hotkeys.bindings` | `[]` | `[{"combo": "<ctrl>+<alt>+1", "action": "preset:goblin"}]`; actions: `bypass`, `stop-all`, `preview:on\|off\|toggle`, `morph:toggle`, `preset:<id>`, `sound:<id>`, `scene:<id>` |
| `autostart` | `false` | a logon task named Hellrider (or, where Windows refuses one, a shortcut in the Startup folder) that runs `tools\boot.pyw` through windowless Python: no console at boot |
| `notify_corrections` | `true` | toast on a clock-correction storm (> 30/min, at most every 10 min) |
| `port` | `8787` | HTTP port; `--port` overrides without persisting. Change the firewall rule too. |

## Per-device preferences (browser `localStorage`, not in settings.json)

| key | values |
|---|---|
| `hr.interactionMode` | `toggle` · `hold` |
| `hr.theme` | `""` (Midnight) · `avernus` · `graphite` |
| `hr.text` | `""` · `large` · `larger` |
| `hr.tab` | `voices` · `sounds` · `scenes` (phone segment) |
| `hr.scenesOpen` | `0` · `1` (desktop scenes column) |
| `hr.app` | the open section tab |
| `hr.settingsTab` | the open settings tab |

## Other data files

| file | format |
|---|---|
| `data\presets_user.json` | `{overrides: {id: preset}, customs: {id: preset}, custom_order: [], favourites: [], colors: {}, icons: {}, groups: {id: group}, group_names: {}, order: [], fades: {id: ms}, intensity: {id: 0..1.5}, recent: []}` |
| `data\presets_builtin.json` | `{presets: [{id, name, group, color?, icon?, chain: [{type, params}]}]}` — shipped, read-only |
| `data\sounds.json` | `{sounds: [meta]}` (fields in `api.md` → Sounds) |
| `data\scenes.json` | `{scenes: [scene]}` |
| `data\routines.json` | `{start: "…", end: "…"}` |
| `data\mixer.json` | `{rules: {"valorant-win64-shipping.exe": {volume: 100}, "steam.exe": {volume: 60, mute: false}}}`; `output` / `input` hold a device id |
| `data\music_recent.json` | `{recent: [{id, title, artist, thumb, t}]}` |
| `data\dm_sample.wav` | the test line, 48 kHz mono PCM16 |

A corrupted file is moved aside as `<name>.corrupt-<date>.json` and
replaced by defaults; the UI warns once.
