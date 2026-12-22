# Hellrider — troubleshooting

Open the diagnostics panel first (tap the status dot, top-left, or Settings →
**Diagnostics & log**). It shows device states, underruns, drift corrections,
DSP cost per block, and the recent log. **Open full log** shows the whole log
in a new tab (also on the phone), **Download log** saves it, and the file
itself is `logs\hellrider.log`. The app has no console window — it runs in the
background and the log is where all of its output goes.

## The browser uses a lot of memory

Every open Hellrider tab is a live client. Since 2026-09-19 a tab that is
not on screen stops the meter stream and paints nothing, and `run.bat` no
longer opens another window when a tab from before the restart is still
there — but a dozen tabs left over from earlier sessions still cost a
little each. Keep one tab (or the phone) and close the rest.

## "Everyone stopped hearing me" / the app is gone

The app only stops when you choose tray → **Quit**, when Windows kills it, or
when `run.bat` is run again (it restarts). If the tray icon is missing, run
`run.bat` — it comes back with the last voice, favourites and settings intact
and Discord picks up `CABLE Output` again on its own. If `run.bat` reports
that Hellrider did not start, it prints the last log lines; `run.bat --console`
runs it in a visible window so the error is on screen.

## "N clock corrections in the last minute"

The mic (GoXLR clock), the cable (VB-Cable clock) and the headphones never
run at exactly the same speed; Hellrider skips or repeats one 5 ms block
now and then to keep the buffers aligned. Diagnostics shows the count. A
handful per minute is normal and inaudible; you do **not** need Safe mode
for that. A storm (30+ per minute) means something is starving the audio
callbacks - the toast appears at most every ten minutes and can be turned
off in Settings → System. If you actually hear crackle, go one block size
up (Settings → Audio).

## Crackling / stuttering audio

1. Diagnostics → **Corrections (1 min)**. More than ~10/minute means the
   clocks are fighting: turn on **Safe mode** (Settings, or tray menu) —
   block 1024 + deeper buffers — and see if it clears.
2. Try block size 512 instead of 256 (Settings → Audio → Latency).
3. Check **DSP per block** vs the block budget. If it is near the budget,
   something is eating CPU system-wide (a game, a browser tab with video).
4. USB: the GoXLR on a front-panel USB hub can glitch; use a rear
   motherboard port.

## My typing / coughs go out to Discord

Discord's own gate is off (it must be, so music and soft sounds get
through). Gate the mic instead: GoXLR app → Mic → Gate, or Hellrider →
Settings → Mic → *Learn room noise* (stay quiet for 3 s). Watch the
"mic … dB" readout there while you type and keep the threshold a few dB
above it. The lamp beside the IN meter is green while the gate is open.

## Discord hears nothing

1. Hellrider status dot must be green. If amber: diagnostics → which device
   is missing. `broadcast: missing` = VB-Cable problem (reinstall as admin,
   reboot).
2. Settings → **Test tone → Discord** while watching Discord's mic test bar.
   - Bar moves: Hellrider is fine — the problem is Discord-side (wrong input
     device selected, input sensitivity too high).
   - Bar dead: check Discord input = `CABLE Output`, and that `CABLE Input`
     / `CABLE Output` are both set to 48000 Hz (setup.md §3). A format
     mismatch or another app holding the cable in exclusive mode blocks it.
3. Exclusive-mode conflict: close other audio apps that may grab the cable
   (some recorders do), or untick "Allow applications to take exclusive
   control" on `CABLE Input`.

## My dry voice sounds robotic / metallic

- Something is double-processing. Make sure Discord's Noise Suppression /
  Krisp is OFF (it mangles pitched audio badly).
- The sample-rate chain must be 48 kHz end to end (GoXLR is 48 kHz natively;
  set the cable per setup.md §3).
- Bypass is a true hard bypass — if dry still sounds wrong with the status
  dot green, the problem is downstream (Discord processing) or upstream
  (GoXLR EQ/compressor settings).

## Effects sound wrong to the table but fine in preview

Discord's Krisp is still on, or Discord input sensitivity is auto. Turn both
off (setup.md §6).

## Phone can't connect

- Same network? Guest Wi-Fi and mobile data cannot reach the PC.
- Firewall rule present? Run once as administrator:
  `netsh advfirewall firewall add rule name="Hellrider" dir=in action=allow protocol=TCP localport=8787 profile=private`
- Windows treats the Wi-Fi as a *Public* network? Set it to Private
  (Settings → Network → your network → Network profile), or add the rule
  with `profile=any`.
- The QR encodes the PC's current LAN IP. If your router reassigned it,
  restart Hellrider and re-scan (or give the PC a DHCP reservation).

## GoXLR unplugged / driver restarted mid-session

The engine notices within 2 seconds and retries every 2 seconds for 60
seconds (status amber, "reconnecting"). Plug it back in and it self-heals;
audio resumes. After 60 seconds it gives up (status red) — fix the device,
then tray → **Restart engine**.

## A preset crashed

You'll see a red toast, the voice falls back to **dry automatically** (audio
never stops), and the log records a traceback. Re-activate the preset; if it
keeps failing, Reset it to default in its editor.

## Settings file corrupted (power loss etc.)

On startup Hellrider backs the bad file up as `*.corrupt-<date>.json`, loads
defaults, and shows a warning toast. Favourites/presets/sounds each live in
their own file, so damage is contained.

## Low latency won't engage ("shared" shown in Diagnostics)

Exclusive mode needs the endpoint free. Close anything else that records from
the GoXLR Chat Mic or plays to CABLE Input (a recorder, OBS, a browser tab
with a mic permission), then Settings → Restart engine. Some drivers also
refuse exclusive mode at 48 kHz float; there is no fix for that beyond
Balanced, which is still well under 60 ms.

## A voice switch clicks or "doubles" for a moment

That is the crossfade: both voices run for its duration. At the default 15 ms
nothing should be audible. If you set a long fade on a voice, a brief
chorus-like overlap while it morphs is expected — voices with a pitch stage
run 16 ms behind dry, and during the overlap you hear both. Shorten the fade
in that voice's editor if you'd rather have a hard cut.

## The page looks scrambled (names and stars stacked, no coloured caps)

The browser is running an old copy of the app's script against a new
stylesheet. The server now forbids caching the UI, so this cannot recur after
a restart; if you ever see it anyway, press **Ctrl+F5** on the PC, or close and
reopen the home-screen app on the phone.

## Music: Discord hears no music

Settings → Music must show *capturing Game (...)*. If it says *missing*, the
channel name does not match a playback device - pick it from the list. If
it captures but the level never moves, YouTube Music is not playing to
that channel: Windows → Sound → Volume mixer → YouTube Music → Output.
The strip's Discord level is separate from what you hear.

## Music: play does nothing until I click in YouTube Music

Fixed in v2.16. The real cause: with *Continue where you left off* **and**
*...paused* both on (YouTube Music -> Settings -> Playback), YouTube Music
Desktop opens its player in a mode that refuses every play until somebody
clicks inside its window - it shows a "Start playback" bubble on its play
button. Nothing sent from outside counts as that click.

Hellrider therefore turns *Continue where you left off* **off** at its start
(it logs `turned off "continue where you left off"`). YouTube Music then
opens on its home page with nothing loaded, and the first play from the deck
or the app starts the last song you played - Hellrider remembers it in
`data\ytm_resume.json`. It starts from the beginning of that song, as before.

If you turn the setting back on in YouTube Music, Hellrider turns it off
again at its next start. The change counts from YouTube Music's next start,
so right after updating, restart both (or just reboot).

v2.15's safety net stays: a play that has not started after 3 seconds gets a
pause and a play (`did not take ... - pause, then play` in
`logs\hellrider.log`).

## Music: Hellrider's own player

Settings > Music > **Check the player** goes through its parts one by one; a
✗ names what YouTube changed or what is missing. **Start it again** gives it
a fresh start, **Show its window** shows the page itself. If a change by
YouTube breaks it, set *YouTube Music is played by* to the YouTube Music
Desktop app until an update repairs it. Its log lines are in
`logs\hellrider.log` (`player`) and `logs\window.log`.

## Music: "Not connected" / "no longer authorised" (YouTube Music Desktop)

YouTube Music Desktop must be running with Companion Server on (its
Settings → Integrations). "No longer authorised" means the app forgot
Hellrider - press Connect again (turn on "Enable companion authorization"
first, click Allow when the code appears).

## Music bot: "rejected the bot token" / "Server Members Intent"

Reset the token in the Developer Portal (Bot page) and paste the new one
(Settings → Music → Music bot); tokens are shown only once. "Server Members Intent"
must be switched on on that same page - without it the bot cannot see
who is in a voice channel, so "that's me" and `bot join` have nobody to
find.

## Music bot: it left / it will not come back on its own

A bot you told to **Leave** (or a routine's `bot leave`) is *parked*: it
stays online but out of the channel until **Join**, `bot join`, a
new home channel, or a restart of the bot. That is deliberate — an End
routine must be able to clear the channel. `bot off` in a routine
switches it off entirely; the Start routine's `bot join` switches it on
again (Settings → Music shows the same switch).

## A knob changes the level by much less than I turned it

Every detent should count; if one seems not to, the two logs below say
where it went. Turn the knob a few clicks, then look at both:

- `%APPDATA%\ulanzi\UlanziDeck\logs\com.hellrider.ulanzideck.log` — the
  plugin: `detent #N` for every click as UlanziDeck reported it (and any
  unexpected field it carried), `send #N-M` when they leave for Hellrider,
  `answer` with the value that came back.
- `logs\dial.log` in the Hellrider folder — `recv` with the same numbers
  and how long the trip took, `apply` with the value it was added to, and
  `write` when it reached the target (or `FAILED` and why — YouTube Music
  not running, say).

Fewer `detent` lines than clicks means UlanziDeck did not pass them on;
`FAILED` writes mean the target refused them.

## The window will not move, or seems frozen

Since v2.14 the window is a separate native program with Windows' own title
bar, so moving and resizing it does not depend on Hellrider at all. If the
page inside misbehaves, right-click the title bar → **Reload interface**; the
audio carries on. If the window is gone, tray → **Open UI** starts a new one.
`logs\window.log` records anything that went wrong with the page.

If the app opens in your browser instead of its window, the WebView2 runtime
is missing or the window program could not be built: look for "window" in
`logs\hellrider.log`.

## A command prompt stays open after booting

Fixed in v2.13. If you still see one, turn **Start with Windows** off and on
again in Settings → System: the Startup folder should hold a `Hellrider`
shortcut, not a `Hellrider.bat`.

## The settings button (or the section tabs) is off-screen

Fixed in v2.1: on a maximised 1920-px window the single-row top bar used
to push the gear and the tabs past the right edge. If you still see it,
press Ctrl+F5 — the browser is running the old stylesheet.

## Music bot: joined, but silent

Settings → Music: with the bot in a channel the tap says *capturing Game
(...)*, and the player says "bot in <channel>". The bot's own status line is
under Music bot. A fix that will not take: **Restart the bot**, then
**Restart Hellrider** (same section).
If YouTube Music is muted, unmute it (Hellrider pins its volume to 100 % in
monitor mode). Diagnostics lists bot underruns/drops.

## Rolling back to an earlier version

`tools\rollback.bat` lists the tagged versions (v1.1, v1.2, ...), restores
the program files of the one you type, and restarts. Your voices, sounds,
scenes and settings in `data\` are not touched.

## Still stuck

Send `logs\hellrider.log` to Claude Code and describe what you heard — the
log records every device open, preset switch, drift correction and error
with timestamps.
