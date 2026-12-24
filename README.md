# Hellrider

The audio desk for running D&D over Discord, in one window: a real-time
voice changer (22 creature / NPC voices with independent pitch and formant
shifting), a polyphonic soundboard with scenes, YouTube Music into the
call — ducked under your voice, or in stereo through a Discord bot — the
GoXLR Utility embedded, a Windows per-app mixer with remembered levels,
and Start / End session routines that set the whole table up in one key.
Classic DSP only: no AI, no cloud, no accounts, no telemetry. It
answers the PC it runs on and the phones you paired, and nothing else.

Built for Windows 11 with a GoXLR Mini (`Chat Mic` in, a GoXLR channel as
headphones), VB-Audio Virtual Cable out to Discord, YouTube Music.
No other GoXLR or music program needed. Python 3.13, 48 kHz mono float32 inside, ~20–60 ms
of added latency depending on the profile.

## Install

1. Download **Hellrider-Setup.exe** from
   [the latest release](https://github.com/howaboudno/Hellrider/releases/latest)
   and run it. It is not signed, so Windows may say "Windows protected your
   PC": choose *More info*, then *Run anyway*. Everything it needs is inside.
2. Install VB-Cable and set it to 48 kHz: `docs/setup.md` §2–3 (one-time).
3. Discord: input device = `CABLE Output`, Krisp / AGC / echo **off**, input
   sensitivity manual and all the way left: `docs/setup.md` §6.

New versions: gear → **System** → **Version**. The versions marked
*Pre-release* are test versions; they install beside the normal one as
"Hellrider Test".

From source: `install.bat` once, then `run.bat` (Python 3.12 or 3.13).
How a release is made: [docs/releasing.md](docs/releasing.md).

## The window

| section | what it holds |
|---|---|
| **Hellrider** | voices (favourites, recent, groups, live intensity, per-voice crossfades, audition), soundboard (auto-trimmed, loudness-matched clips; loop, fade-out, seek, now-playing dock), scenes (voice + sounds + playlist in one tap) |
| **Music** | YouTube Music search, recently played, your playlists, the queue — the strip above every section has transport, *You hear* and the duck lamp |
| **GoXLR** | the GoXLR's faders, routing, lights and profiles |
| **Mixer** | every app playing audio, per GoXLR channel, with a meter, volume, mute and *Remember* rules — plus the devices themselves: what Windows plays to, records from and gives to calls |
| **Session** | *Start D&D session* / *End D&D session* routines: steps you put together from boxes (or write as text), the programs they may open, and your Philips Hue lights |

Top bar: engine status and health, **Discord hears** (what is going out
right now), NO FILTER / MORPH / PREVIEW / STOP ALL, meters, latency,
settings. Everything is also a Stream Deck URL (`/api/trigger-map`).

## Documentation

| read | for |
|---|---|
| [docs/setup.md](docs/setup.md) | installation, VB-Cable, Discord, YouTube Music, the bot, first run |
| [docs/user-guide.md](docs/user-guide.md) | every screen and control, the routine language, settings tab by tab |
| [docs/voice-editing.md](docs/voice-editing.md) | tuning voices: the editor, every effect, recipes, all 22 presets decoded |
| [docs/stream-deck.md](docs/stream-deck.md) | trigger URLs, the two Ulanzi deck plugins (the desk: hold a voice, now playing; and a standalone one for your own Discord), Stream Deck / Companion, global hotkeys |
| [docs/troubleshooting.md](docs/troubleshooting.md) | symptoms → causes → fixes |
| [docs/architecture.md](docs/architecture.md) | how it is built: threads, engine, DSP, integrations, state sync, persistence |
| [docs/api.md](docs/api.md) | the HTTP + WebSocket API, route by route |
| [docs/settings.md](docs/settings.md) | every key in `settings.json` and the other data files |
| [CHANGELOG.md](CHANGELOG.md) | what changed in each version |

## Layout

```
app\            the Python package: engine (DSP, streams, rings), integrations, API, window, tray
static\         the web UI: index.html, app.js, style.css (no build step, no CDN)
data\           presets, sounds, scenes, routines, settings (JSON; atomic writes)
docs\           the manuals above
tests\          pytest suite incl. API tests against a spawned app and headless-browser UI tests
tools\          render.py (offline preset renderer), devices.py (device list), make_samples.py,
                stop.ps1 (run.bat's failsafe), rollback.bat (back to a tagged version),
                package_lite.py (build the Lite edition for a friend)
samples\        synthetic dry-voice test samples (generated)
logs\           rotating log + the session log
```

## Development

- Tests: `.venv\Scripts\python -m pytest tests` (about a minute; the UI
  tests use the installed Edge or Chrome headless).
- Lint (optional): `.venv\Scripts\python -m pip install pyflakes` once, then
  `.venv\Scripts\python -m pyflakes app tests tools` (two `# noqa` imports are expected).
- A second instance without audio for UI work:
  `.venv\Scripts\python -m app.main --no-tray --no-audio --port 8788 --data <scratch folder>`
- Offline render: `.venv\Scripts\python tools\render.py --in samples\voice_dry.wav --preset goblin --out out.wav`
- Visible console: `run.bat --console`; browser instead of the own window: `run.bat --browser`.
- Versions are git tags (`v1.1` … `v2.3`); `tools\rollback.bat` goes back to one
  without touching `data\`.
- Logs: Diagnostics → *Open full log* in the UI, or `logs\hellrider.log`.
- Design decisions are cited in code comments as `D<n>` (they come from
  the original build spec); `docs/architecture.md` §13 summarises the
  ones that still shape the code.

## Licences

Parts of `app/goxlr_native` come from the GoXLR Utility (MIT); see
[THIRD-PARTY-LICENSES.txt](THIRD-PARTY-LICENSES.txt). Not affiliated with
TC-Helicon, Google, YouTube, Discord or Ulanzi.
