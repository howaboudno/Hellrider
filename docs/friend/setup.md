# Setting up Hellrider

Steps 1 to 3 are in `START HERE.txt`: VB-Cable, `install.bat`, first start.
Steps 4 and 5 are needed. The rest is as you like.

## 4. Check the sound

Click the **coloured dot** at the top left. Three devices are listed, and all
three should say `ok`:

| device | should be |
|---|---|
| capture | `Chat Mic (TC-HELICON GoXLR ...)` if your mic is plugged into the GoXLR. For a USB mic: the mic itself |
| broadcast | `CABLE Input (VB-Audio Virtual Cable)` |
| monitor | `Sample (TC-HELICON GoXLR ...)`, or your headphones if you have no GoXLR |

To change one: **gear > Audio > Audio devices**, choose, **Apply devices**.

**Which mic is yours?** An XLR mic, such as the XLR version of the Fifine,
goes into the GoXLR and reaches Hellrider as *Chat Mic*. A USB mic, such as
the Fifine K668, goes straight into the PC: pick it as *Microphone* here.
With a USB mic the GoXLR's own mic settings (gate, EQ, mute button) do not
touch your voice.

**Set the cable to 48 kHz.** Press Win+R, run `mmsys.cpl`. On the *Playback*
tab: *CABLE Input* > Properties > Advanced > **2 channel, 24 bit, 48000 Hz**.
Do the same on the *Recording* tab for *CABLE Output*.

## 5. Discord

User Settings > **Voice & Video**:

1. **Input device: `CABLE Output (VB-Audio Virtual Cable)`**. Leave the
   output device as it is.
2. Turn **off**: Noise Suppression (Krisp), Echo Cancellation, Automatic Gain
   Control, Advanced Voice Activity. They wreck changed voices and sounds.
3. **Input Sensitivity**: manual, all the way to the **left**.

Check it: in Hellrider, **gear > System > Test tone**. Discord's mic bar has
to move.

Now that Discord lets everything through, keep your keyboard out: **gear >
Mic > Noise gate > Learn room noise**, and stay quiet for three seconds.

## 6. The GoXLR

Hellrider runs the **GoXLR Mini** itself: faders, mute buttons, microphone,
routing and lights are all in the **GoXLR** tab. You do not need any other
GoXLR program, only TC-Helicon's driver, which you have if the GoXLR already
works on this PC.

**Close the other GoXLR programs**, meaning TC-Helicon's *GoXLR App* and the
*GoXLR Utility*, and switch them off in Task Manager > Startup apps. Only one
program can run the GoXLR at a time; while another does, the GoXLR tab says so.

Since nothing else sets the GoXLR up any more, let Hellrider start with
Windows: **gear > System**.

Your sound comes from a *profile*. Hellrider uses the Utility's if you ever
had that. If not, it starts with the *Default* profile and also copies the
ones TC-Helicon's app saved in Documents: choose yours in **GoXLR >
Profiles**. Then check **GoXLR > Microphone**: the kind of microphone, and
the gain. Pick *condenser (48 V)* only if yours is an XLR condenser.

**A full-size GoXLR** is different: Hellrider leaves that to the free GoXLR
Utility (<https://github.com/GoXLR-on-Linux/goxlr-utility/releases>) and shows
it in the same tab.

To go back to the Utility on a Mini: **gear > Music > Hellrider runs the GoXLR
itself**, off, and restart Hellrider.

## 7. Music from YouTube Music

You need **YouTube Music Desktop App** from <https://ytmdesktop.app>.

1. In it: Settings > Integrations > turn on **Companion server** and
   **Enable companion authorization**.
2. In Hellrider, on the **Music** tab: **Connect to YouTube Music**. A code appears;
   press **Allow** in YouTube Music.
3. In Hellrider's **Mixer** tab, set YouTube Music's *Plays to* to **Game
   (GoXLR)**. Make sure nothing else plays to Game, or your players will hear
   that too. Put real games on *System*.
4. **gear > Music > Music from**: **Game**.

Discord hears the music through a music bot of your own, next section. It
dips while you talk. *You hear* and *Discord* in the player at the bottom are
two separate volumes.

To like songs and add them to your playlists from Hellrider: **gear > Music >
Likes and playlists**. That takes about ten minutes, once.

## 8. The music bot: Discord hears the music

The bot joins your voice channel and plays the music in stereo; while it is
in a channel, Discord hears the music, and when it leaves, not. You need your
**own** bot, and the right to add it to the server:

1. <https://discord.com/developers/applications> > *New Application*. On the
   **Bot** page: *Reset Token*, copy it, and turn on **Server Members
   Intent**.
2. On the **Installation** page: tick **Guild Install**, untick *User
   Install*. Scope **bot**; permissions **Connect**, **Speak**, **View
   Channels**. Save, open the *Install Link*, and pick the server.
3. In Hellrider: **gear > Music > Music bot**: paste the token, *Save token*,
   tap your own name in the list, and press *Make home* on your voice
   channel. Discord hears the music while the bot is in a channel: *Join*
   there, or *Join my channel* on the player.

Never show anyone the token. It is stored in `data\settings.json` and inside
backups.

## 9. Make it yours

- **gear > Theme**: the look and the colours.
- **gear > System**: start with Windows, and a QR code that puts Hellrider on
  your phone (same Wi-Fi).
- **Session** tab (show it with the **⋯** button after the tabs): what *Start* and *End* should do, one action per line.
- `docs\user-guide.md` explains every button, `docs\voice-editing.md` every
  voice.

## If something is wrong

- **Nobody hears me.** Discord's input must be *CABLE Output*. Is the dot at
  the top left green?
- **It crackles.** gear > Audio > Latency > *Safe*.
- **I sound like a robot even with No filter.** Krisp is still on in Discord.
- **I hear myself twice.** Turn PREVIEW off.
- **It will not start.** Run `run.bat --console` and read the last lines.
- **Anything else.** Dot at the top left > *Open full log*, and send that to
  whoever gave you Hellrider.

A newer version later: unzip it where you want Hellrider to live and
double-click its `update.bat`. It installs itself, takes the voices, sounds
and settings of the Hellrider you have, and starts in its place; the desktop
icon moves along. The old folder is left as it was - if the new version will
not start, the old one comes back; once the new one works, delete the old
folder. It also removes Hellrider Lite, if that is on the PC.
