# Hellrider Lite — setup

A voice changer, a soundboard and a volume mixer for Discord. Everything
runs on your own PC; nothing is uploaded anywhere and there is no account.

You need: **Windows 10 or 11**, any microphone, and about twenty minutes
(most of it waiting for installers).

---

## 1. Python

Download **Python 3.13 (64-bit)** from <https://www.python.org/downloads/>
and run the installer. On its first screen tick **"Add python.exe to
PATH"**, then *Install Now*. Nothing else to do — Hellrider is not a
Python thing you have to learn, it just needs it the way a game needs a
graphics driver.

## 2. VB-CABLE — the virtual cable Discord listens to

Hellrider changes your voice and sends the result down a *virtual audio
cable*. Discord then uses that cable as your microphone.

1. Download the driver pack from <https://vb-audio.com/Cable/>
   (**VBCABLE_Driver_Pack**, the free "Donationware" one).
2. Unzip it somewhere, right-click **VBCABLE_Setup_x64.exe** →
   **Run as administrator** → *Install Driver*.
3. **Reboot the PC.** (It really does need this.)

Afterwards you will have two new sound devices called **CABLE Input** and
**CABLE Output**. You never have to listen to them; they are plumbing.

### Set the cable to 48 kHz

1. Press **Win+R**, type `mmsys.cpl`, Enter.
2. **Playback** tab → *CABLE Input* → **Properties** → **Advanced** →
   Default format: **2 channel, 24 bit, 48000 Hz**. OK.
3. **Recording** tab → *CABLE Output* → **Properties** → **Advanced** →
   the same **48000 Hz**. OK.

## 3. Install Hellrider

Right-click **install.bat** in this folder → **Run as administrator** (it
adds a firewall rule so your phone can open the interface on your own
Wi-Fi; without administrator it installs anyway and just skips that).

It takes a few minutes and ends with *"Install complete"*.

## 4. First start

Double-click **run.bat**. A small black window appears for a moment, then
**Hellrider's own window** opens, and a **d20 icon** appears next to your
clock.

- Closing the window does **not** stop it (it keeps changing your voice) —
  the d20 icon brings it back.
- To really stop it: right-click the d20 → **Quit**.
- The d20 is **green** when the three audio devices are running, amber
  while something is missing.

Tap the coloured dot at the top left of the window if it is not green: it
lists the three devices Hellrider uses.

| what | should be |
|---|---|
| Microphone | your own microphone (headset, USB mic, webcam…) |
| To Discord | `CABLE Input (VB-Audio Virtual Cable)` |
| Headphones | the headphones or speakers you actually listen with |

If one is wrong, open **Settings** (the gear, top right) → **Audio** →
*Audio devices*, pick the right ones and press **Apply devices**.

## 5. Tell Discord to listen to the cable

Discord → **User Settings** (the cog by your name) → **Voice & Video**:

1. **Input Device: `CABLE Output (VB-Audio Virtual Cable)`**
2. Output Device: leave it as it was (your headphones).
3. **Input Sensitivity**: switch it to **manual** and drag the slider all
   the way to the **left**. Hellrider's own noise gate takes care of
   silence, and Discord's automatic one would cut your sound effects.
4. Scroll down to **Voice Processing** and turn **OFF**: *Noise
   Suppression* (Krisp), *Echo Cancellation*, *Automatic Gain Control*,
   *Advanced Voice Activity*. They fight the voice changer and make
   monster voices sound like a broken phone.

Check it works: in Hellrider, **Settings → System → Test tone → Discord**.
Discord's own microphone bar (Voice & Video → *Mic Test*) must jump.

## 6. Use it

The window has two sections.

**Hellrider** — your voices and your sounds.

- Tap a **voice** to switch to it; tap it again to go back to your own.
  **NO FILTER** (or the space bar) always returns to your own voice.
- **PREVIEW** lets you hear yourself in your headphones. By default the
  others keep hearing your *normal* voice while you try a character out.
- The **headphone button** on a voice plays a recording of you through it
  — record that once in Settings → Mic → *Record a test line*.
- **Sounds**: press *Add sounds* (or drag files onto the window) — wav,
  mp3, ogg, flac. Tapping a sound plays it to everyone *and* to you; the
  little waveform is a seek bar. Clips are trimmed and volume-matched
  automatically, so a quiet one will not be lost.
- **Scenes** (the *Scenes* button) fire a voice and its sounds together.
- The **INTENSITY** slider on the voice you are using goes from 0 % (you)
  to 150 % (more of the character), live, mid-sentence.

**Mixer** — every app that is making sound, with its own volume and mute,
plus the **Devices** panel: which speakers Windows plays to, which
microphone it records from, and which of them calls use. One click
changes it — handy when a game grabs the wrong output. *Remember* (★)
stores an app's volume and puts it back every time that app starts.

Settings → **Mic** → *Noise gate* → **Learn room noise** (stay quiet for
three seconds) is worth doing once: it stops your keyboard and your fan
from going out with your voice.

## 7. Phone (optional)

Settings → **System** → *Phone* shows a QR code. Scan it with a phone on
the same Wi-Fi and you get the same buttons on the phone — handy for
switching voices while your hands are busy.

## If something is wrong

- **Nobody hears me.** Discord's input must be `CABLE Output`. The dot at
  the top left of Hellrider must be green. Try Settings → System → *Test
  tone → Discord* and watch Discord's mic bar.
- **I hear myself twice / an echo.** Turn PREVIEW off.
- **It crackles.** Settings → Audio → Latency → **Balanced**, or **Safe**.
- **My voice sounds robotic to everyone.** Discord's *Noise Suppression*
  (Krisp) is still on — turn it off.
- **The window is gone.** It is still running: the d20 icon next to the
  clock → *Open UI*.
- **Something else.** Settings → System → *Diagnostics & log* → **Open
  full log**, and send that file to whoever gave you this folder. It
  records every device, every switch and every error with timestamps.

`docs\voice-editing.md` is the deep end: what every knob in a voice does,
and recipes for building your own.
