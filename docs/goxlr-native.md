# GoXLR inside Hellrider (branch `goxlr-native`)

Goal: Hellrider controls the GoXLR itself, with no GoXLR Utility, and
Hellrider plus the GoXLR's audio are up right after you log on.

## What the slow start is (measured 2026-12-01)

- **The GoXLR driver is not the slow part.** TC-Helicon's driver (5.68) is a
  normal Windows driver: the GoXLR's audio devices exist from the moment
  Windows has started.
- **The audio only fully works once a program opens the GoXLR's control
  channel.** The Utility's code says it plainly: reading the first packet
  "activates the vendor interface, also initialises audio on Windows". Then
  it applies your profile (faders, mutes, volumes, routing, mic settings,
  lights) — that takes about 2 seconds.
- **The wait is for that program to start.** The Utility, TC-Helicon's GoXLR
  App and Hellrider all start from the Startup folder, and Windows holds the
  Startup folder back after logon. On every boot in the logs the Utility
  started 48–77 seconds after logon, and Hellrider within seconds of it.
  Under more load (updates, the many other autostart apps here) that wait
  gets longer.

So the fix has two halves: Hellrider becomes the program that opens the
control channel and applies the profile, and Hellrider starts from a Task
Scheduler logon task, which Windows runs at once instead of holding back.

## One owner at a time

A GoXLR holds one command conversation. Two programs talking to it read each
other's replies, and the Utility drops the device when that happens. So the
native build and the Utility can never run together. Until the switch-over:

- the build in use (`the older build`, branch `main`) keeps the Utility;
- this branch lives in `its own folder` and is only tested on the
  hardware in a window where the Utility is stopped, with the user's OK;
- `tools\goxlr_probe.py` refuses to attach while the Utility or TC-Helicon's
  app runs (`--list` is safe at any time: it makes the same calls the
  Utility's own device discovery makes).

This also changes the standing rule "Hellrider never writes settings to the
GoXLR": on this branch Hellrider *is* the GoXLR's software, so it writes
what the Utility used to (your profile). It still never sends firmware
commands — they are not even in the code.

## Source

The GoXLR Utility (github.com/GoXLR-on-Linux/goxlr-utility, MIT licence,
© Craig McLure & Nathan Adams), version 1.2.4 — the version installed here.
Ported parts say so at the top of each file. Only the GoXLR Mini's parts are
ported (no effects, no sampler, no encoders on a Mini).

## Stages

1. **Connection** — done. `app/goxlr_native/`: the driver API through ctypes
   (`tusb.py`), the command protocol with its out-of-step recovery
   (`protocol.py`), the commands by name (`device.py`). Checked against the
   real driver: API 12.5, driver 5.68.0, the GoXLR Mini found. Tests:
   `tests/test_goxlr_native.py`.
2. **Profiles** — read the Utility's `My profile.goxlr` and
   `Best settings 2026.goxlrMicProfile` (zipped XML): faders, mute
   behaviour, volumes, routing, submix, colours, mic type and gain, gate,
   compressor, EQ, de-esser, bleep, cough button.
3. **Applying a profile at start** — written, not yet run on the hardware.
   `model.py` reads what the profile and mic profile mean (with the Utility's
   defaults, range checks and backup fallback); `apply.py` turns them into
   the Utility's start-up command sequence, in its order; `startup.py`
   attaches and runs it. Checked against the Utility's own log of the
   2026-12-01 boot for "My profile" / "Best settings 2026": the same fader
   assignments, mute states and volumes, HardTune on the same four channels,
   and all 34 mic effect values identical. `tools\goxlr_probe.py --plan`
   prints the plan without sending anything. The 328-byte light map of
   firmware before 1.1.8 is not ported (this Mini runs 1.3.1.50).
   **Hardware test, 2026-12-01 11:15–11:17** (Utility closed, nobody in a
   Discord call): attach read firmware 1.3.1.50 and serial S000000001DI7 (as
   the Utility reports); `--apply` sent all 47 commands in 1.25 s with no
   error; the mic level then followed the room for the 60 s held attached;
   the build in use kept all three audio streams running (no errors in its
   log). The Utility, started again, configured the device as usual.
   Found and fixed on the way: re-enumerating devices invalidates the
   handles already open, so `open_id` now works from the last listing
   (the Utility re-enumerates only on plug / unplug).
   Open: the four fader positions in GetButtonStates read 0 throughout -
   nobody moved a fader, so whether they report only after a move is a
   question for stage 4. The lights were not looked at.
4. **Live behaviour** — done, hardware-tested 2026-12-10 (2.5 min, user at the
   controls): all four faders, mute/unmute on all four mute buttons, mic mute
   and bleep seen and answered, no errors. The log cannot tell a tap from a
   hold, nor show the lights.
   `live.py` ports the Utility's Mini handling: the device's "input changed"
   notification → GetButtonStates → what was pressed, released, held (past
   the Utility's `hold_delay`, 500 ms here) or moved. Mute buttons: a tap
   mutes to the button's target (stream, chat, phones, line out, or all) and
   a second tap unmutes; a hold mutes to all and blinks. A Mini never moves
   the volume on mute; a fader muted to all goes dark. Muting chat takes the
   mic out of chat (`chat_mute_mutes_mic_to_chat`). The cough button: hold-
   to-mute or toggle, with a hold on a toggle muting to all; it never
   unmutes a mic its fader has muted. Bleep: the GoXLR bleeps by itself,
   Hellrider only lights the button. Faders: only what moved counts (as the
   Utility, a Mini reports 0 until a fader is first moved - which explains
   the zeros of the stage 3 test); linked submix volumes follow.
   Changes are written back to the profile 5 s after the last one (the
   Utility writes at shutdown, per your shutdown commands; a PC switched off
   at the wall never shuts down cleanly). Saving was checked on a copy of
   "My profile": the same XML tree and scribbles back, the same 47-command
   start-up plan. `tools\goxlr_probe.py --apply --hold 120` runs it live and
   prints each change; `--save` lets it write the profile.
   Not ported (no such controls on a Mini): effects, sampler, encoders.
5. **The GoXLR tab** — built; checked on a pretend GoXLR, not yet on the
   hardware. `link.py` finds the GoXLR, keeps it (reconnects; sets it up again
   after the PC slept; lets go when the Utility starts) and stands in for
   `goxlr.GoXLRLink`, so the Music fader drives YouTube Music from here.
   `static/goxlr.js` is the tab: Mixer, Microphone, Routing, Lights,
   Profiles. API: `GET /api/goxlr/panel`, `GET /api/goxlr/mic-level`,
   `POST /api/goxlr/do`. Switched on by settings `goxlr.native` (default
   off, needs a restart), and only in a real install (not `--no-audio` or
   `--data`). `HELLRIDER_GOXLR_SIM=<copy of the Utility's folder>` runs the
   pretend one. Files are copied to the Utility's backups folder once per
   run; "Undo changes" puts those copies back.
   Not in the tab: submix and monitor-mix settings (applied from the
   profile, not editable), the 10-band EQ, deleting profiles. The names of
   the two light-effect sliders (Gradient, Speed) are unverified.
6. **Start-up and switch-over** — built. `tools\switch_build.py native`
   copies the old build's data (once), makes a Task Scheduler logon task,
   takes the Utility and the old Hellrider out of the Startup folder (kept in
   `data\switchover\`) and starts Hellrider through the task. `back`, or
   "Go back to the old Hellrider.bat", undoes it; the old build's folder is
   never changed. TC-Helicon's own app was already switched off in Windows.
   Because the task runs so early: the GoXLR is opened before anything else,
   the bot waits for the network, the phone address is filled in when there
   is one, and sound devices that were late are looked for again.

## Faders out of step (measured 2026-12-10, firmware 1.3.1.50)

When a channel's volume is set to something other than where its fader
stands, the GoXLR ignores that fader until it is moved past that volume and
reports nothing meanwhile. Changing the volume (also sweeping it through the
whole range) or putting another channel on the fader does not reveal the
position. So Hellrider keeps them in step instead: volumes are saved two
seconds after a fader moves, so the next start sets what the faders show; and
loading a profile or putting a channel on a fader uses the fader's position
(once it has been moved since the start). What remains: a fader moved while
the PC is off, or a volume changed on screen. Not yet confirmed by a real
reboot.
