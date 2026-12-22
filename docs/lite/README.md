# Hellrider Lite

A local voice changer, soundboard and volume mixer for Discord — the
tabletop half of [Hellrider](https://github.com/) without the parts that
need a GoXLR, YouTube Music or a Discord bot.

- **22 creature and NPC voices** with independent pitch and formant
  shifting, live intensity, per-voice crossfades and a full editor.
- **Soundboard**: drop wav / mp3 / ogg / flac in, they are trimmed and
  loudness-matched automatically; loop, fade-out, seek, stacking.
- **Scenes**: one tap for a voice and its sounds.
- **Windows mixer**: every app's volume and mute, which speakers and
  microphone Windows uses, and remembered per-app levels.
- Runs on the PC and on a phone over your own Wi-Fi. No account, no
  cloud, no telemetry — classic DSP only.

**Start with `START HERE.txt`, then `docs\setup.md`.**

Day to day: `run.bat`. Hellrider opens its own window and lives in the
tray as a d20 icon; closing the window keeps it running, tray → Quit
stops it. The log is `logs\hellrider.log` (Settings → System →
*Diagnostics & log* opens it in the app).

| file | what |
|---|---|
| `START HERE.txt` | the three one-time steps |
| `docs\setup.md` | the full walk-through, Discord settings included |
| `docs\voice-editing.md` | every effect explained, recipes, all 22 voices decoded |
| `docs\troubleshooting.md` | symptoms → fixes |
| `run.bat` | start it (`run.bat --console` shows a window with the log, for when it will not start) |
| `install.bat` | one-time install |

Everything you make — voices, sounds, scenes, settings — lives in `data\`.
Copy that folder to keep it, or use Settings → System → *Download backup*.

This is the Lite edition: the file `lite.flag` next to `run.bat` is what
switches the extra sections off.
