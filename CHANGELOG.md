# Changelog

Versions are git tags; `tools\rollback.bat` restores the program files of
any of them (your `data\` is never touched).

## v4.16.1 — 2026-12-27 — An older Hellrider no longer comes back

- **Fixed: after a restart of the PC an old Hellrider could start.** Setup took over *Start with
  Windows* from the version you had, but Windows went on starting that old one.
- Setup, and every new version once, now cleans up after older ones: what started or opened
  an older Hellrider (Windows start, desktop, Start menu, taskbar) opens this one or goes. Of the
  installed versions, this one and the one before it stay, so an update can still be undone.
- Your settings, voices, sounds and backups are not touched, and neither are a test version or
  the folder of an old unzipped Hellrider: nothing starts that any more, so delete it when you like.
- Windows' list of apps shows the version you really have.

## v4.16.0 — 2026-12-27 — A queue that follows the music

- **Queue**: the song that plays is always at the top of Up next. Scroll up for what you heard
  before it, down for what comes. While you look around yourself it stays where you are, and
  follows again at the next song.
- **Small player**: a robot icon lets the music bot join your voice channel or leave it. It is
  coloured while the bot is in a channel.
- **Volume apart from the GoXLR**: the music volume in Hellrider and the GoXLR's Music fader no
  longer move together. Set the one in Hellrider so that the fader all the way up is as loud as
  you ever want it, then use the fader. It starts at 100 %, so nothing changes until you turn it.
  The deck's music knob and the hotkeys move the volume in Hellrider. Discord hears no difference.

## v4.15.1 — 2026-12-26 — Only the player, and on to the artist

- **Small window**: the new button at the right end of the player turns Hellrider's window into
  just the player, small and on top of your other windows. Drag it higher for a big cover, or
  fold out the queue and the search with the list button. The button with the arrows brings the
  whole window back where it was. It remembers its own place and size.
- **Artist and album**: click the artist or the album under the song to go there. Every song's
  menu has **Go to artist** and **Go to album** too, on the phone as well.
- **Updates**: Hellrider looks for a new version a minute after it starts and once a day after
  that, and tells you when there is one. It installs nothing until you press the button.
- **"Could not reach GitHub to look for an update"** no longer appears when the PC
  has an expired certificate: Hellrider brings its own list of trusted ones.

## v4.14.2 — 2026-12-25 — Hellrider stays pinned to the taskbar

- Pinned to the taskbar, Hellrider now keeps working after every update. The pin used to point
  into the folder of the version it was made with. In versions before 4.14.1 a click on it did
  nothing, and a later update deleted that folder, so the pin lost its icon.
- A pin you already have is repaired by itself, shortly after this version starts.

## v4.14.1 — 2026-12-24 — The normal Hellrider replaces a running test version

- Opening the normal Hellrider while a test version runs closes the test version, its window
  included, and starts the normal one with a fresh engine. Before, a window could stay behind
  with nothing running in it, and clicking its taskbar button only showed that dead window.
- The same when the other one is still starting: the one you click last wins.
- Hellrider pinned to the taskbar from its own window now starts Hellrider.

## v4.14.0 — 2026-12-24 — Routines as boxes, and your Hue lights

- **Session**: every step of a routine is a box you fill in from lists of your own voices,
  sounds, scenes, playlists and programs. Drag it to another place, switch it off for now, or
  test it alone. A box turns red when what it needs is not there any more. **Undo** takes back
  the last changes, and **Edit as text** shows the routine as the lines it always was.
- **Philips Hue**: a routine can start a scene in a room, and switch, dim or colour a room, one
  lamp or every lamp. **Lights back** puts them as they were before a routine changed them.
  Pair the bridge once under Settings > System > Philips Hue. Needs the square Hue Bridge.
- Hellrider talks to the bridge itself on your home network, never over the internet, and only
  to the bridge you paired. Its key is encrypted and is in no backup.
- A `#` inside quotes is part of the name: `sound "Hit #2"` works.

## v4.13.0 — 2026-12-23 — Safer, better sound, and the phone is back

Everything new since 4.2.1; the versions in between were test versions.

To do once after this update:

- **Ulanzi deck**: press update under Settings > System > Ulanzi deck, then quit UlanziDeck
  from its tray icon and start it again. Without this the deck's keys do nothing.
- **Button links** in other programs have to be copied again: Settings > System > Button links.
- **Phone**: add it again under Settings > System > Phones.
- **GoXLR**: turn off the routing Music > Chat Mic, or listeners hear the music twice.

What is new:

- **Security**: only this PC and the phones you pair get in. Older versions could be operated by
  anybody on the same network once the phone option was on, and by websites. The bot token is encrypted.
- **Sound**: the music plays on the GoXLR's Music channel in stereo, and your own volume no
  longer changes what Discord hears. An EQ with presets, for your ears only.
- **Mixer** in groups, with rows that stay in place, and the GoXLR's faders on the same page.
- **Queue** you can sort and save as a playlist, hotkeys that work in a game, playlists with
  covers, and a search for everything at once while you type.
- **Phone**: scan a QR code, type six digits, and block or remove it whenever you like.
- **New icons** from Lucide or Tabler, on screen and on the deck, in the colours of your theme.
- **Session routines** open programs you approved once (Session > Programs). They run no commands.
- Updates are looked for only when you press the button. The Google Cloud setup and YouTube
  Music Desktop are no longer needed and are gone.

More about routines:

- **`open "Obsidian"`** in a session routine starts a program again, once you approved it
  under **Programs** on the Session tab. You choose it in Windows' own file window, and only
  there: no text, backup, website or phone can add one. A program starts without parameters.
- `open` lines that 4.4 switched off come back by themselves and work after the approval.
  Commands (`run`) stay out.

## v4.12.1 — 2026-12-23 — The page follows the top bar

- When the top bar grew by itself (a tab switched on, a font that came late), the page could
  stay partly under it until the next change. It now moves along at once.

## v4.12.0 — 2026-12-23 — The phone is back

- **Add a phone** (Settings > System > Phones): scan a QR code that works once, then type
  the six digits the phone shows on the PC. The key is inside the QR code and never goes
  over the network.
- **A list of phones** with when each was last used, and Block, Let in again and Remove.
  Blocking puts a phone out at once.
- **A notification on the PC for every new phone.**
- Every request of a phone is signed and counts once, so what is overheard cannot be used.
  A phone gets the player, mixer, GoXLR and voices; not the settings, logs, backups or routines.
- Without a phone nothing listens on the network, as before. The first phone makes Windows
  ask to open its firewall, for your own private network only.

## v4.11.0 — 2026-12-23 — New icons

- **The drawn key images are gone.** The deck now has the icons of Lucide or Tabler, two
  public icon sets made by people; you choose which (Settings > Theme > Icons).
- **The deck follows Hellrider's theme**: another theme or another set changes every key at
  once, the separate Discord keys and the display above a dial too. Keys you placed stay.
- **On is clearly different from off**: the whole key is filled, and mute, deafen, camera
  and play change their icon.
- **82 icons for voices, sounds and scenes**, from the same two sets. A new sound or scene
  gets one that fits its name, in English or Dutch; so do the ones you never chose an icon for.
- The deck's keys need an update once: Settings > System > Ulanzi deck.

## v4.10.0 — 2026-12-23 — Queue, hotkeys, playlists, search

- **Up next can be sorted by dragging**, and they play in that order: with the mouse
  anywhere on a row, on a touch screen by the dots in front, or Alt + arrow keys.
- **"Save as playlist"** makes a private playlist in your YouTube Music of the queue.
- **Hotkeys that work while a game has the keyboard** (Settings > Controls): the music,
  like, the volume or mute of one app or of a whole group, the microphone, and the voices
  and sounds as before. Press the keys to choose them. The same key twice, or one that
  another program has, gets a warning. Windows itself tells Hellrider of these keys, so it
  no longer sees any other key you press (pynput is gone).
- **Playlists show their covers**, have a filter that narrows while you type, and can be
  kept on top.
- **Search finds songs, albums, artists and playlists together while you type**, your own
  playlists too.

## v4.9.0 — 2026-12-23 — Mixer and phone layout

- **The Mixer groups the apps**: Games, Chat, Music, Browser and Other, each with a
  slider and a mute for the whole group that keep the balance inside it. The ⋮ on a
  row moves an app to another group, for good.
- **A row keeps its place.** Changing its device, silence or closing the app moves
  nothing; a closed app dims. A new one fades in at the bottom of its group.
- **The GoXLR's four faders are on the Mixer page.** They follow your hand, and your
  hand's fader follows them.
- An app with several sounds at once is one row.
- **On a narrow screen the player has the screen to itself**, with "Up next" and
  "Find music" a tap away. A phone starts with the player alone; the ⋯ button adds the
  Mixer, GoXLR, Voice changer and Session. (Phone access itself is still off.)

## v4.8.0 — 2026-12-23 — EQ

- **An EQ for the music you hear**, in Settings > Music > EQ: seven presets, and
  "Add preset" to make, name and keep your own, with ten bands of 12 dB up or down.
  The standard ones cannot be changed or deleted.
- **The listeners in Discord hear no difference.** Hellrider takes the EQ out of the
  bot's copy again.
- A preset that raises something first turns the whole song down by as much, so a loud
  song does not crackle. It sounds a little softer; your own volume makes up for it.

## v4.7.0 — 2026-12-23 — Top bar

- **The top bar shows what you listen on, with a master volume and a mute.** With a
  GoXLR that is its headphones, otherwise Windows' own output. It never changes what
  Discord hears.
- **The voice changer's buttons are only there while you use it**: on its own tab, and
  on every tab while a voice or a looping sound is on. The microphone meters and the
  delay stay on its tab.
- The connections (GoXLR, music, bot) are named and stay visible in a window half a
  screen wide. The sections sit in the bar itself on a wide screen.

## v4.6.0 — 2026-12-23 — Audio

- **The music plays on the GoXLR's Music channel**, and the fader, its mute button,
  *You hear* and the deck's music knob all set that one channel. None of them changes
  what the listeners in Discord hear, however low you put it.
- **The bot hears Hellrider's player and nothing else.** A video in your browser on
  the Music channel stays with you.
- **Sounds with two channels play in stereo**, also the clips you already had. They
  were mixed down to one.
- Gone: "Hellrider plays the music in my headphones", the choice of channel and the
  fader link. They are not needed any more.

## v4.5.0 — 2026-12-23 — Preview

- **A preview to click through while the real Hellrider keeps working.** "Hellrider
  Preview" in the Start menu, or Settings > System > Open the preview, shows the
  whole interface in your browser with made-up apps, songs, voices and a made-up
  GoXLR. Every slider and button responds, and none of it reaches your sound, the
  GoXLR, Discord or the internet: the page is not allowed to make any connection.
- **A test version is easy to tell from the daily one.** "Hellrider Test" has a blue
  icon with a T, a blue title bar with its own name, its own button on the taskbar,
  and a TEST mark with the build number at the top of the page.

## v4.4.0 — 2026-12-23 — Session routines start no programs, tokens are encrypted

- **Session routines cannot run commands, start programs or open files any more.**
  `run` is gone and `open` takes web addresses only. Lines like that in your own
  routines turn into comments that begin with `# no longer possible:`.
- **Windows encrypts the bot token** for your account, also in the copy an update
  keeps. A copy of the settings file is worthless on another PC. After moving to a new
  PC or Windows account, paste the token again.
- **The separate Discord keys for the Ulanzi deck encrypt their sign-in too** (plugin
  1.2.0). Update them in Settings > System > Ulanzi deck and restart UlanziDeck.
- The path of the GoXLR Utility in the settings file can only point at
  `goxlr-daemon.exe`.

## v4.3.1 — 2026-12-23 — Second security check

- **A backup cannot bring commands along.** Lines in its session routines that
  start a program are switched off, unless this PC already has the same line.
- A sound clip that is far too long is refused before it is unpacked. A small file
  with hours of silence took all the memory for a while.
- Error messages about a clip no longer show folder names.
- A volume button link with a nonsense value is refused. It went to the loudest.
- **The installer works on a PC that never had a Hellrider.** It refused the empty
  "copy from" box, so a new user could not get past that page.
- Behind the scenes: every part of the installer is checked against a known
  fingerprint when it is built, and the build may write to GitHub only at the very
  end.

## v4.3.0 — 2026-12-23 — Closed to everything but this PC (deck plugin 1.11.0)

- **Hellrider answers this PC only.** Up to 4.2 anyone on the same network could
  open it without a password if the firewall let them, and a website open in any
  browser on this PC could press its buttons and run a session routine, which can
  start programs. Now everything needs a key that only Hellrider's own window, the
  deck and your button links have, and requests from websites are refused.
- **The phone is switched off** until it has a protected way in. If an older
  version opened Windows' firewall for it, **Settings > System > Security** closes
  it again.
- **Do this once:** update the Ulanzi keys (Settings > System > Ulanzi deck) and
  restart UlanziDeck. Button links in other programs have to be copied again.
- **The bot token is in no backup any more.** A restored backup is checked first,
  and cannot change which programs Hellrider starts.
- **Nothing goes out by itself** except to YouTube Music and, with the bot on,
  Discord. Hellrider looks for a new version only when you press the button.
- **Gone:** the Google Cloud setup for likes (the YouTube Music sign-in does it)
  and playing through YouTube Music Desktop. An old Google key is handed back to
  Google and deleted.

## v4.2.1 — 2026-12-22 — One Hellrider at a time

- Clicking the icon again while Hellrider is still starting no longer starts a
  second one. Two at once fought over the GoXLR and kept YouTube Music from
  loading for minutes, most likely right after installing.

## v4.2.0 — 2026-12-22 — The Ulanzi keys know the new player (deck plugin 1.10.0)

- **Four new jobs for a Music key**: like this song, shuffle, repeat and
  mute, each with its own picture, lit while it is on. Next and previous got
  their own pictures too.
- **Keys say what is wrong** in a word (starting, sign in, no device), and the
  now-playing key and dial in a sentence, instead of only "not connected".
- A music key that could not do its job flashes red. It used to stay quiet.
- **Settings > System > Ulanzi deck** installs or updates the keys. The ones
  you placed stay where they are.

## v4.1.1 — 2026-12-22 — Tested together

- A scene with music changes the voice at once, also when the music player is
  still starting.
- Behind the scenes: every version is now tested as a whole, with the music
  player, the deck, a GoXLR fader, scenes, routines and a crash halfway.

## v4.1.0 — 2026-12-22 — The music player looks after itself

- **Falls over, gets up, plays on.** If the player crashes or hangs,
  Hellrider starts it again and continues the same song at the same second. Paused music
  stays paused.
- **Stuck music is noticed**: a song that says it plays while its clock
  stands still gets a push, then a fresh player, then a plain message.
- **Picking another device in the Mixer always works**: Hellrider checks where
  Windows really plays the sound, and moves it over if it stayed behind.
- **It says what is wrong**: not signed in, sound device gone, no internet,
  or YouTube's own reason for refusing a song.
- A play or playlist key pressed while the player still starts (right after
  the PC did) waits for it instead of failing.
- The volume slider, knob and fader follow your hand: about twenty steps a
  second instead of one to three.

## v4.0.0 — 2026-12-22 — Hellrider plays YouTube Music itself

- **No YouTube Music Desktop needed.** Hellrider opens music.youtube.com in a
  window of its own that you never see, and works its buttons: play, skip,
  queue, likes, shuffle, repeat, volume. Nothing to pair. A button press
  shows at once, where the other app allowed one look per five seconds.
- **The one sign-in does it all**: your playlists, the ones you follow, likes
  and adding to playlists. The separate Google Cloud project is only needed
  when YouTube Music Desktop plays.
- It plays on the channel the music bot listens on (Game) by itself. The
  Mixer shows it as YouTube Music and can put it on another device.
- **Settings > Music > YouTube Music is played by** switches back to YouTube
  Music Desktop. **Check the player** tests every part and names what is
  broken, for when YouTube changes its site.

## v3.8.0 — 2026-12-22 — Sign in to YouTube Music

- **Followed playlists by themselves.** Sign in to YouTube Music once
  (Music tab > **Sign in to show them**) and the playlists by other people in
  your library show up in Hellrider and on the deck. Read at the start, every
  six hours and on Refresh. The sign-in stays on this PC, in Hellrider's own
  browser profile. YouTube Music Desktop still plays the music.
- If Google does not accept the sign-in in Hellrider's window, it says so,
  and nothing else changes.

## v3.7.0 — 2026-12-22 — One setup program, and an Update button

- **Hellrider-Setup.exe** installs everything, Python included. No
  administrator, no `install.bat`, no separate Python. It copies your voices,
  sounds and settings from the Hellrider you use now and leaves that folder
  as it is.
- **Settings > System > Version** looks for a new version, shows what
  changed and installs it. Everything keeps playing during the download. If
  the new version does not start, the old one comes back by itself.
- The desktop shortcut brings Hellrider forward when it already runs,
  instead of restarting it.

## Also new — deck plugin 1.9.0

- **Followed playlists.** YouTube Music Desktop only passes on playlists you
  can edit. Playlists by other people can now be added on the Music tab
  (**Followed playlists > Add**, by link, several at once), from a search, or
  while one plays. They then work wherever a playlist is picked: Music tab,
  scenes, routines and the deck's Playlist key.
- **Deck: Playlist key.** Pick one of your YouTube Music playlists; a press
  plays it (optionally shuffled), and pressed again while it plays it skips
  to the next song, pauses / resumes, or starts over, your choice. Lit while
  that playlist plays, with its name on the key. Takes the place of the old
  Music mood key (moods went in 3.5). Trigger: `/trigger/playlist/<id>`.
- **Deck: new key images.** Plain icons for what each key does instead of
  the Hellrider d20 on every key, or a D&D look (gold on leather, the
  Session key a d20). **Key style** on any key's settings page switches the
  whole deck; `install_ulanzi_plugin.py --theme dnd` makes D&D the default
  and also applies to the Discord plugin. Reinstall the plugin:
  `tools\install_ulanzi_plugin.py`.

## v3.6.1 — 2026-12-12 — Join from the player; update.bat moves in

- The whole player has a **Join** / **Leave** button on the right: the music
  bot into your voice channel (switched on if it is off) or out again. The
  small player has none.
- The settings icon is its old size again (3.5 drew it at 9 px).
- `update.bat` no longer writes over the installed program: the unzipped new
  version installs itself, copies the old one's voices, sounds and settings
  (`data\`, `samples\`), and starts in its place, with the desktop shortcut
  and *Start with Windows*. The old folder is not changed and comes back if
  the new one will not start.
- Hellrider Lite is no more. `update.bat` takes over from a Lite install and
  removes it, and removes any other Lite on the PC with its shortcuts and
  Windows start; what was made in one is kept in a zip.

## v3.6.0 — 2026-12-12 — The bot is the way

- The player is whole on the Music tab and small on every other tab.
- Music to Discord: the bot only. The microphone route and the "Send the
  music to Discord" switch are gone; the music goes out while the bot is in
  a voice channel. The player's *Discord* slider now really sets the bot's
  level (it used to set the old route's).
- Settings: Music and Bot are one tab.
- Restart the bot, and restart Hellrider entirely (window and tray too) from
  Settings, the System tab or the tray; the bot goes back into its channel.
  Settings offers it after changes that need it.
- Music tab: **Listen again** and **Mixes for you**, from what you play.

## v3.5.1 — 2026-12-10 — update.bat

- `update.bat` in an unzipped new version stops the installed Hellrider,
  replaces its program files and starts it again. Voices, sounds and settings
  stay; the replaced files are kept in `previous-version\` and come back by
  themselves when the new version does not start.
- Starting one copy no longer stops another whose folder name begins the same
  (Hellrider and Hellrider-Lite).

## v3.5.0 — 2026-12-10 — An audio interface first

- Tabs: Music, Mixer and GoXLR. The Hellrider tab is now **Voice changer**;
  it and Session are shown on request (the ⋯ button).
- Music: the player floats on every tab, and folds. Like, add to playlist and
  start a mix from any song, the one playing included; play next, queue,
  remove; playlists, albums and artists open.
- Likes of other songs and playlists use your own Google account: gear >
  Music > Likes and playlists.
- The music is no longer paused by Hellrider misjudging a play, and the
  player follows YouTube Music at once instead of up to 5 seconds later.
- Moods are gone.

## v3.4.2 — 2026-12-10 — Pairing with YouTube Music works again

- YouTube Music only pairs with an app whose version is three numbers, and
  "3.4" is two. Hellrider now always sends it three.

## v3.4.1 — 2026-12-10 — The music bot has sound again

- Fresh installs got davey 0.2, which discord.py 2.7.1 cannot use: the bot's
  ring lit up in Discord but nobody could hear it. Held at 0.1.x.

## v3.4 — 2026-12-10 — The GoXLR built in, for everybody

- A new install runs the GoXLR Mini itself, with no GoXLR Utility. Where the
  Utility was never used it starts from default profiles of its own.
- A full-size GoXLR is left to the Utility.
- The switch for it: gear > Music > GoXLR fader.

## v3.3 — 2026-12-10 — For a friend

- The top bar says **No filter** instead of *DM voice*.
- `tools\package_friend.py` builds the whole of Hellrider as one zip for
  somebody else: nothing of this desk in it, no deck plugins, its own guide.
- `install.bat` offers to install Python, makes a desktop shortcut, and says
  what is still missing.

## v3.2 — 2026-12-10 — Themes

- **Settings → Theme.** Four styles (Clay, Neumorphic, Glass, Liquid
  glass) and eight palettes, in any combination, per device. New palettes:
  River Styx (the default), Infernal Engine, Demon Ichor, Adamantine and
  Elturel; Midnight, Avernus and Graphite stay.
- The window's title bar and the level meters follow the palette.

## v3.1 — 2026-12-10 — Clay

- **New look: claymorphism.** Soft pastel shapes with rounded corners on
  the dark ground, each in its section's colour. What is live has the full
  colour and a pale ring; a chosen tab or option is pale with a bar.
- **Phone:** the Settings button no longer falls off the top bar.

## v3.0 — 2026-12-10 — Hellrider runs the GoXLR

- **No GoXLR Utility needed.** Hellrider opens the GoXLR itself, and the
  GoXLR tab is its own: Mixer, Microphone, Routing, Lights, Profiles.
  The Utility's profiles are used as they are.
- **Starts at logon**, through a Windows task rather than the Startup
  folder, which Windows holds back for a minute or so.
- **Faders stay in step** with their volumes across a restart of the PC.
- **Mixer:** each app's own output and input.
- `tools\switch_build.py` switches to this build and back.

## v2.18 — 2026-11-26 — music moods, and a UX pass

**Moods: your own D&D labels on songs.** *Combat, Boss, Tension,
Exploration, Tavern, Sad, Avernus* to start with - rename, recolour, add or
delete them under **Edit moods**. A mood is a label, not a playlist: one song
can carry several, nothing is filed twice, and YouTube Music never sees any
of it (`data\music_moods.json`, part of the backup).
- **Tag** a song with the tag button: under the music strip while it plays,
  next to every search result and recently played song. Tap a mood to add or
  remove it; the button takes the colour of the song's first mood.
- **Play** a mood by tapping it on the Music tab (now the first thing there):
  its songs play shuffled, one after another, with no repeat until each has
  had its turn. Tap it again for another song from it. Next and previous
  (strip, deck, dial) stay inside the mood; playing anything else, or
  picking another song in YouTube Music's window, ends it. YouTube Music
  cannot be handed a list of songs, so Hellrider starts each next one itself,
  just before the current one ends.
- **"No mood yet"**: the songs you played lately that have no mood are
  counted under the moods; **Sort them** tags them in one go, or the cross
  stops asking about one.
- **Deck:** a new **Music mood** key (pick the mood; lit while it plays,
  shows the mood's name). Reinstall the plugin: `tools\install_ulanzi_plugin.py`.
- **Routines:** `music mood "Tavern"`. **Triggers:** `/trigger/mood/<id or name>`.

**UX pass** (the laws you gave):
- The music strip no longer shows a red warning while the bot is simply not
  in a channel - that is its normal state. It says so in one line, with a
  **Join my channel** button.
- Settings → Audio: block size, exclusive and safe mode moved under
  **Fine-tune** - the three latency presets already set them. It opens by
  itself when your settings match none of the presets.
- Long explanations in Settings show their first sentence; **More** shows
  the rest (about a third less to read on every tab).
- The Music tab now reads moods, search, up next, playlists, recently played
  - the order they are used in at the table.

## v2.17 — 2026-11-26 — design rules

The interface follows a set of design rules from now on:
- **Colours in OKLCH.** Every item colour keeps its hue, but all ten now have
  the same lightness per role, so no colour shouts louder than another (amber
  and moss were brighter than the rest, crimson and indigo darker).
- **Gradients mix in OKLCH,** so blue-to-cyan or orange-to-yellow no longer
  dull in the middle.
- **Borders are translucent,** so they sit right on every surface and theme.
- **Raised layers are lighter:** the settings sheet and toasts now stand out
  by being lighter than the page, not by a shadow you can hardly see.
- **Icon strokes follow the text beside them:** thinner next to regular text,
  heavier next to bold, and they grow with the Larger-text setting.
- **Icon swaps blur:** play/pause, a remembered mixer level, a changed item
  icon - the old icon blurs out as the new one comes in.
- Rounded corners inside rounded corners are concentric (album art, mixer
  rows, now-playing rows, playlist rows, editor sections, toasts).
- Full-height views use the dynamic viewport height.

## v2.16 — 2026-11-17 — the "Start playback" lock

**Fixed for real: after a boot the deck's play did nothing and YouTube Music
showed a "Start playback" bubble until you clicked in it.** v2.15 had the
wrong cause. Read from YouTube Music Desktop's own code: when *Continue where
you left off* and *...paused* are both on, it opens its player with
Chromium's autoplay rule "needs a click in this page first", so every play
from outside - deck, Hellrider, its companion API - is refused until somebody
clicks inside its window. With the setting off it uses "no click needed".

Hellrider now turns *Continue where you left off* off (only that one setting,
only in that combination, logged) and takes over its job: it remembers the
last song (`data\ytm_resume.json`), and a play while YouTube Music has
nothing loaded starts that song. Like before, the song starts from the top.

Also fixed: the test suite's spawned Hellriders no longer touch the real
YouTube Music settings.

Not yet verified on a real boot - you were in a call. It takes effect from
YouTube Music Desktop's next start; restart both or reboot.

## v2.15 — 2026-11-17 — play means play, also after a boot

**Fixed: after a boot the YouTube Music controls did nothing until you
clicked inside YouTube Music Desktop.** The command arrived and YouTube Music
accepted it, but did not play. At startup it restores your last song paused
and never played, and on that song a plain play - which is what both *play*
and *play/pause* come down to inside it - often does not take: measured, the
first play after a fresh start stuck in 4 of 6 tries, on "buffering" at 0:00
for good or simply ignored. Pressing play again only repeats it. A pause
followed by a play got it going every time, and that is what Hellrider now
does: it watches every play, and if the music has not started within 3
seconds it sends a pause and a play. A pause or a skip pressed meanwhile is
respected; a volume change is not mistaken for one.

It was not a boot problem as such - it happens on every fresh start of
YouTube Music Desktop, which is just what a boot is. Verified on the real
player with six fresh starts, pressing the deck's play/pause each time: six
times music, four of them needing the rescue. Such a first play takes about
7 seconds instead of 2.

Every play is now logged with how it ended, so a play that goes nowhere can
no longer happen silently.

## v2.14 — 2026-11-06 — a real window

**The window is now a native Windows program.** It was hosted inside the
Python process with a title bar the page drew itself, and each drag travelled
page → Python → helper thread → Windows. A mouse-up that beat that message
left a move running with no button held, which is the window sticking to
itself, and every window event ran in the same process as the audio engine.

Now it has Windows' own title bar and runs in its own 48 MB process, so
moving, resizing, Snap Layouts and Win+arrows are plain Windows behaviour with
no code of ours involved. Tested by suspending every thread of a running
Hellrider and then dragging, corner-resizing, snapping and maximizing its
window with real mouse and keyboard input.

- **Always on top** moved to the title bar's right-click menu, beside a new
  **Reload interface**. The half-screen button is gone: Win+Left and Win+Right
  do it.
- A page that crashes or stops responding reloads by itself.
- Links to other sites open in your browser.
- Position, size and preferences carried over.
- Nothing new to install: it compiles on first start with the C# compiler
  built into Windows. Without WebView2 Hellrider uses your browser.

## v2.13 — 2026-11-06 — no prompt left behind at boot

**Fixed: a command prompt stayed open after every PC boot.** The Startup
folder held a batch file saying `start "" /min run.bat`, and `start` runs a
batch file under `cmd /K`, which keeps the prompt open after the script ends.
Autostart is now a shortcut to the windowless `pythonw.exe` running
`toolsoot.pyw`, so no console ever exists. An existing batch file is
replaced the next time Hellrider starts.

## v2.12 — 2026-10-21 — the bot joins only when told

**Fixed: the music bot walked into the D&D voice channel on every PC boot.**
Hellrider starts with Windows; the bot's power switch stays on from the last
`bot join` until a `bot off`; and every time the bot logged in it went
straight to its home channel - the log shows it joining within a second of
every start for a week, streaming whatever was playing.

Now the bot joins a voice channel **only when told**: *Join now* in the
app, `bot join` in a routine, or the deck's bot key. Every run starts out of
every channel, and switching the bot on is not an order either.

- Once told, it stays told: if Discord drops it, it goes back to the
  channel it was **sent to** - before, it went to the home channel even
  when `bot join` had found you somewhere else.
- Picking a home channel in Settings no longer moves the bot; it is only
  where `bot join` goes when you are not in a voice channel.
- *Leave* / `bot leave` keeps it out, as before.

The bot can still come online at boot (the power switch is unchanged), so
the deck key joins in about a second instead of waiting ten for a login.

## v2.11 — 2026-10-17 — every detent counts

**Fixed: twenty clicks of a D200X knob moved the level by one or two.**
Three things stacked up, and all three are fixed:

- **The root cause, in Hellrider.** `/trigger/volume/music` added each delta
  to YouTube Music's volume *as Hellrider last polled it* — up to a second
  old while music plays. Every detent of a fast turn read the same number
  and wrote "that + 2". Now a knob's value belongs to Hellrider while it is
  being turned (`app/dial.py`): each delta is added to the last value asked
  for, under a lock. It hands back to the reading only once YouTube Music
  *reports* the value that was written — measured, that report can lag the
  write by more than five seconds, so a timer would have dragged a late
  detent back to the old volume. A reading that is neither stale nor ours
  is somebody else's change, and wins.
- **Parallel requests.** The endpoint runs on a thread pool, so even
  Hellrider's own levels could read-modify-write over each other. The read
  and the write now happen inside one lock.
- **The plugin fired one request per detent, all at once,** into YouTube
  Music's rate-limited companion server and in no particular order. Each
  knob now keeps one request in flight and adds up whatever is turned
  meanwhile; YouTube Music is written at most every 0.35 s, with the latest
  total. A fast spin is a few requests instead of twenty, and none is lost.
- **Found on the way, against the real YouTube Music:** a detent arriving
  while a write was out could start a second one 2 ms later, and the third
  was refused ("Rate limit exceeded, retry in 1 second") — the volume never
  got there. The write slot now stays taken until the write is back, the gap
  counts from a write's start, and a refusal is retried after the wait the
  server asks for.

Verified against the real YouTube Music with music paused: twenty parallel
detents from 29 landed on 49, and one more turned while it still reported
30 landed on 50, not 31.

**New: Speed-up** on both knob actions — *Gentle* (up to 3x when spun
fast, the default), *Strong* (up to 6x) or *Off* — on top of the existing
**Knob step**, which is now honoured to the decimal (0.5 dB steps add up).

**New: two logs of every detent**, with millisecond timestamps and matching
numbers: the plugin's (UlanziDeck's `logs\com.hellrider.ulanzideck.log`:
each detent, every field UlanziDeck sent with it, each send, each answer)
and Hellrider's `logs\dial.log` (each request arriving, what it was added
to, what reached the target). See troubleshooting.md.

Hellrider desk plugin 1.6.0.

## v2.10 — 2026-10-15 — one Discord route, and a mute key that mutes

**Removed: the Discord client inside Hellrider** (everything v2.8 added).
`app/discordrpc.py`, `/trigger/discord/*`, `/api/discord/me`,
`/api/discord/voice-channels`, `/api/discord/authorize`, the `discord …`
routine lines, Settings → *You in Discord*, and the five Discord keys in the
Hellrider desk plugin (back to sixteen actions, v1.5.0). Your own Discord on
the deck is the standalone **Hellrider Discord** plugin's job alone. The
settings tab is called *Bot* again, and a leftover `discord_client` block was
taken out of `data\settings.json`. The music bot is untouched.

**Fixed, standalone plugin 1.1.0: mute and deafen did nothing.** The keys
sent `SET_VOICE_SETTINGS_2`, which works without authorising and which
Discord faithfully echoes back through `VOICE_SETTINGS_UPDATE_2` - so the
keys lit up, and the v2.8 and v2.9 checks passed, because they checked the
echo. But it is a flag Discord keeps for that one application; the
microphone never moves. Measured properly this time, by reading Discord's
own `GET_VOICE_SETTINGS` before and after: only `SET_VOICE_SETTINGS`
changes the real state, and `VOICE_SETTINGS_UPDATE` reports it. The keys now
use those, and light only from Discord's real state.

What that changes, and two of Discord's rules that come with it:

- Mute and deafen need the one-time *Allow* like the other three. There
  never was a no-set-up tier for them; v2.8 and v2.9 said there was, and
  that was wrong. Deafening does not switch mute on either - that claim came
  from the same misread.
- A mute or deafen set from the deck lasts while UlanziDeck is running. Quit
  it and Discord puts your microphone back - measured.
- Only one program may control Discord's voice settings at a time; if
  another Discord plugin holds them, these two keys flash red.

## v2.9 — 2026-10-14 — the Discord keys, without Hellrider in the way

The five Discord keys from v2.8 again, as a **standalone UlanziDeck
plugin**: nothing else installed, nothing else running - no Hellrider, no
helper, no server, and no npm either.

- It works because UlanziDeck runs a plugin whose `CodePath` is a **.js**
  file as a **Node** process (a `.html` one gets a webview), and Node can
  open `\\.\pipe\discord-ipc-N`. The webview kind cannot, which is why the
  v2.8 keys had to ask Hellrider.
- **Mute and deafen need only an application id**; camera, leave and join
  need one *Allow* in Discord, asked for in any key's settings panel. The id,
  the secret and the tokens live in `%APPDATA%\Hellrider Discord\` so
  reinstalling the plugin does not lose them.
- Two things the real deck taught us, both of which pass on a developer
  machine and fail on the one that matters: UlanziDeck ships **Node 20**,
  which refuses `import` in a `.js` file without a `package.json` saying
  `"type": "module"` (Node 22.7+ guesses, and hides it), and has **no global
  `WebSocket`** (that came in 22) - hence a hand-written websocket client,
  tested against a real server, fragmented frames and all.
- `install_ulanzi_plugin.py` now installs both plugins (`--only desk` /
  `--only discord`), and `--out` gives each its own subfolder.
- The v2.8 route is untouched: the in-app keys, `/trigger/discord/*` and the
  `discord …` routine lines are what the phone and the session routines
  drive, which a deck plugin cannot be.

## v2.8 — 2026-10-14 — your own Discord on the deck

Five keys for the Discord window on your own desktop, because the Discord
plugins for UlanziDeck are not good: **mute**, **deafen**, **camera**,
**leave the voice channel** and **join one particular channel**. Hellrider
reaches Discord down the local RPC pipe it opens for games, so the keys show
what Discord actually is — press mute in Discord and the key lights too, and
a toggle then does the right thing instead of the opposite.

- **Mute and deafen need nothing set up at all.** Measured against the real
  client rather than guessed: `SET_VOICE_SETTINGS_2` writes `self_mute` /
  `self_deaf` and a `VOICE_SETTINGS_UPDATE_2` subscription pushes both back,
  and Discord grants those to anything that handshakes. The handshake wants a
  real application id, which is decoded out of the music bot's token, so
  there is nothing to paste.
- **Leaving, joining and the camera** answer 4006 until Discord has been
  allowed once: Settings → **Discord** → *You in Discord* takes the client
  secret and does the dance (`https://localhost/` as the redirect). The token
  refreshes itself afterwards. `rpc.video.write` is a scope Discord keeps for
  approved apps, so it is asked for first and dropped if refused — the camera
  key may still say "invalid scope" while the rest works.
- New triggers `/trigger/discord/mute|deafen/{on|off|toggle}`,
  `/trigger/discord/video`, `/trigger/discord/leave`,
  `/trigger/discord/join/{channel_id}`, and `/api/discord/me` /
  `/api/discord/voice-channels` (the join key's settings page lists your
  channels by name — from Discord once authorised, from the music bot before
  that, since the ids are the same).
- Routine lines `discord mute on`, `discord deafen toggle`, `discord video`,
  `discord leave`, `discord join "The Table"` — so *End D&D session* can drop
  you out of voice.
- Settings' **Bot** tab is now **Discord**: the music bot and you, in one
  place.

## v2.7.1 — 2026-10-08 — what the hardware showed

Three things only a real track could reveal, caught by pointing the plugin
at the running Hellrider and reading back what it sends:

- The cover arrives as a 120 px thumbnail, sized for the music strip's
  56 px row, and the dial slot draws it at 200. `/api/music/art` now takes
  the largest thumbnail YouTube Music lists and asks Google for it at
  400 px (the size is a parameter in those URLs).
- Covers are cropped square instead of squashed — YouTube Music gives out
  16:9 thumbnails as readily as square ones.
- With no cover at all, the paused bars were drawn on top of the fallback
  music note. The note just dims now.

## v2.7 — 2026-10-08 — now playing on the dial strip

- The long strip on a D200X turned out not to be a key at all: it is the
  **dial area**, three 126×140 slots, one above each knob, and UlanziDeck
  refuses a plugin dropped on it. The SDK does have a sanctioned way in —
  `setFeedbackLayout` / `setFeedback` — which the vendored SDK copy was too
  old to carry. Upgraded to the current one (it also brings `setState`,
  `setImage` and `setTitle`).
- **Now playing (dial)**: put it on a knob and the slot above shows the
  cover with a progress bar (a music note when there is no cover, two bars
  when paused) and the track underneath. Turning the knob rides the music
  volume, pushing it plays or pauses. The slot layout can be the built-in
  cover-plus-line or two lines of text, and the second line can be the
  artist or what is next in the queue.
- The full-width strip stays UlanziDeck's own widget. Writing its background
  image is nearly free (0.3 → 0.5 % of its CPU at one write a second) but it
  only re-reads that file when you change pages, so it cannot be live. Said
  here so nobody tries it again.

## v2.6 — 2026-10-08 — the long key is a now-playing display

- **Now playing**, a fifteenth deck action built for the two-cell-wide key
  at the bottom of a D200 / D200X: the cover, the track, the artist, *next*
  from the queue, and a progress bar. It is not an icon with a word on it —
  the plugin draws the whole key on a canvas and pushes it as an image
  (`setBaseDataIcon`). A **Key shape** setting switches between the wide key
  and an ordinary square one, where the cover becomes a wash behind the
  words. Pressing it plays/pauses, or next, or previous, or nothing.
- `GET /api/music/art` serves the current track's cover through Hellrider.
  A cover loaded straight from Google would taint the canvas the key is
  drawn on, and then it could not be read back out of it.
- The key is redrawn only when something visible changed — the track, the
  queue, play/pause, or the progress bar by a whole step — about 26 redraws
  a song instead of one a second.
- Long titles wrap to a second line rather than being cut at the cover.

## v2.5 — 2026-10-08 — the whole desk on the deck

- The UlanziDeck plugin grew from six keys to **fourteen**: MORPH, PREVIEW,
  the noise gate, music (play/pause, next, previous, and it can print the
  track on the key), the Start / End session routines, the Discord bot, a
  **Volume** key that is also a D200X **knob**, and Restart audio.
- **The keys follow Hellrider.** The plugin holds a websocket to each
  Hellrider it is pointed at, so a key lights up because MORPH is on, that
  voice is the one in use, the clip is playing, a routine is running, the
  bot is in a channel — however it got that way: the app, the phone, a
  routine. Hellrider not running means the keys sit dark and light the
  moment it comes up.
- New triggers for all of it: `/trigger/morph/toggle`,
  `/trigger/preview/toggle`, `/trigger/gate/{on|off|toggle}`,
  `/trigger/bot/{on|off|join|leave|toggle}`,
  `/trigger/volume/{target}?delta=|?to=`, `/trigger/engine/restart`, and
  `/trigger/state`, which hands a controller everything it needs to light
  its keys in one GET. Toggles answer with the state they left behind.
- A knob sends a change per detent, so the level applies at once but
  `settings.json` is written two seconds after your hand stops.
- `/trigger/bot/...` runs through the routine runner, so a key does exactly
  what a routine's `bot join` does instead of a second, subtly different
  path.
- The trigger map lists all of it; in Lite the keys that need music, the
  bot or routines answer 404 rather than half-working.

## v2.4 — 2026-10-08 — a deck key you can hold

- **Hellrider plugin for UlanziDeck** (Ulanzi D200 / D200X), installed with
  `tools\install_ulanzi_plugin.py`: six keys — **Voice (hold)**, Voice
  (tap), Sound, Scene, Your own voice, Stop all sounds. The settings panel
  of each lists your own voices, clips and scenes by name, read from the
  running Hellrider.
- **Voice (hold)** is the point of it. UlanziDeck's built-in Website and
  Hotkey actions fire once per press; a plugin is told about the press and
  the release separately, so the voice is worn only while the key is down.
  If the release is lost the voice is dropped after 30 s rather than left
  on, and on a deck that reports only clicks the key degrades to a toggle.
- Releasing a held voice now gives back **the voice you were in before**
  instead of always going dry — holding the goblin in the middle of a
  narrator scene lands you back in the narrator (`/trigger/preset/<id>/hold/up`).
- The trigger URLs and the presets / sounds / scenes listings answer with
  `Access-Control-Allow-Origin: *`, so a deck plugin or a page can tell
  "done" from "Hellrider is not running". Nothing else does.

## v2.3 — 2026-09-24 — devices in the mixer, and a Lite edition for friends

- **Mixer → Devices**: every playback and recording endpoint with its own
  volume and mute, and one click to choose what Windows plays to, records
  from, and gives to calls (Windows keeps that one separately) — the
  EarTrumpet feature, inside Hellrider. Hellrider's own three devices are
  addressed by name, so changing a default never moves them. The list is
  refreshed only while a Mixer tab is open (it costs ~110 ms to read).
- Auto-detect now falls back to **Windows' own default** microphone and
  headphones when the GoXLR / VB-Cable names are not on the PC — a fresh
  install on someone else's machine comes up working. The cable never
  falls back: it has to be the virtual cable Discord listens to.
- **Hellrider Lite**: the voice changer, the soundboard and the mixer,
  with YouTube Music, the Discord bot, the GoXLR link and the session
  routines left out, plus a setup guide written for someone who has never
  installed Python. `tools\package_lite.py` builds a complete standalone
  folder (and a zip) beside this one; the source tree is only read, so the
  installation it is built from is untouched. `lite.flag` next to
  `run.bat`, `--lite` or `HELLRIDER_LITE=1` all switch an install over,
  and the UI follows: two tabs, five settings tabs, no music strip.
- 99 tests: the device rows and their chips, the endpoint API, and a Lite
  instance answering (not crashing) where a part is missing while a full
  instance beside it is unchanged.

## v2.2 — 2026-09-24 — the window sizes and snaps

- The window can be **resized** again: frameless on Windows had left it
  without a sizing border, so nothing but maximize changed its size. Edges
  and corners drag, **Win+Left / Win+Right / Win+Up / Win+Down** work,
  dropping it against a screen edge snaps it, and hovering the maximize
  button offers Snap Layouts.
- New **half-screen button** in the title bar: Hellrider on one half of the
  monitor it is on, the other half on the next press — Discord beside it on
  a 1080p second screen.
- Dragging the title bar is now Windows' own move (it hands over once the
  pointer really moves, so clicks and double-clicks still work), which is
  what makes drag-to-edge snapping possible.
- The layout follows: from **900 px** (half of 1080p) the app keeps its
  two-column desktop layout with a tighter top bar, list rows and mixer
  rows, and the scenes column moves underneath the two instead of
  squeezing in beside them. Phones keep the segment bar.
- A remembered size is trimmed to the screen it opens on, and undoing a
  maximize no longer shaves 14 px off the window every time.
- The window's handle is now resolved inside Hellrider's own process. It
  used to be looked up by title, which can return the shell's proxy window
  — or a second Hellrider.

## v2.1 — 2026-09-22 — routines drive the bot, docs, cleanup

- **Session routines and the bot**: `bot join` switches the bot on if it
  is off, waits until it is online and joins the channel *you* are in
  (Settings → Bot → tap your name) or its home channel; `bot off` leaves
  and switches it off; new `bot on`. The default End routine now says
  `bot off` (a stored copy of the old default is upgraded once).
- A bot told to **leave** stays out (parked) instead of rejoining its
  home channel three seconds later. Two joins at once (start-up settling
  and a routine) wait for each other instead of one being refused; a
  join that times out is reported instead of passing as success.
- Settings → **Music** split into **Music** and **Bot**; the Bot tab gains
  "that's me" and an encoder bitrate choice.
- The settings button and the section tabs are always on screen: the
  wide-screen top bar wraps, and the tabs share the row only from 2600 px.
- Now-playing dock: per-copy volume and loop, and the stop button's fade,
  were calling endpoints that did not exist — added.
- Mixer: queued volume/mute changes for an app are all applied, whatever
  order they were queued in; the YouTube Music poll wakes right after a
  command so play/pause shows without the poll lag; the launcher's
  process scan is cached (it was part of every state push).
- Documentation: user guide, architecture, API and settings references,
  this changelog; setup / troubleshooting / stream-deck brought up to
  date. Tests: API against a spawned app, bot semantics, settings drift,
  top-bar layout at seven widths, the Session picker (62 → 84 tests).

## v2.0 — 2026-09-22 — one window

- Section tabs: **Hellrider · Music · GoXLR · Mixer · Session**.
- Music tab: YouTube Music search (songs, albums, playlists, artists),
  recently played, your playlists, the queue.
- GoXLR tab: the Utility's own web UI embedded (pop-out, reload).
- Mixer tab: every app with an audio session on any active playback
  device, per GoXLR channel, with meter / volume / mute and **Remember**
  rules re-applied whenever the app starts.
- Session tab: Start / End D&D session routines — plain-text actions
  (bot, music, voice, scene, sound, preview, morph, GoXLR profile, open,
  close urls, close program, run, wait, say), step-by-step log, Stream
  Deck URLs `/trigger/session/start|end`.
- Startup manager: starts the GoXLR Utility service and YouTube Music
  (hidden) if they are not running, closes the Utility's viewer window.
- Health strip gains goxlr · music · bot lamps.

## v1.6 — 2026-09-21 — GoXLR fader, taskbar icon, correction storms

- GoXLR Utility link: the Music fader sets YouTube Music's volume, its
  mute button mutes YouTube Music; the mic profile's gate/compressor are
  shown read-only. Hellrider never writes to the GoXLR. The music tap
  refuses to capture the headphone channel.
- Taskbar icon is the d20 (own AppUserModelID + WM_SETICON).
- Clock-correction storms traced to GIL stalls (full GC every 30 s, 5 ms
  switch interval): 1 ms switch interval, young-generation GC only, a
  full sweep every 15 min when idle. The toast fires only above 30/min,
  at most every 10 min, and can be turned off.

## v1.5 — 2026-09-21 — own window

- Hellrider's own window (pywebview / WebView2): frameless, stay on top,
  minimize, maximize, hide to tray; closing hides. Geometry remembered.
- d20 icon for tray, window and favicon.
- Bot: stereo FIFO race fixed (silence after re-join); starved / quiet
  frame diagnostics in the strip.
- Volume slider paced for the companion server's rate limit; toasts
  bottom-right, smaller, at most three, shift beside an open sheet.
- Settings sheet split into tabs.

## v1.4 — 2026-09-21 — Discord music bot

- The music as its own participant: stereo Opus at the channel's bitrate,
  home channel with rejoin, one join at a time.
- *You hear* and *Discord* levels independent: source-volume compensation,
  optional monitor mode (Hellrider plays the music in the headphones,
  mute-for-me).
- Tokens masked in the UI.

## v1.3 — 2026-09-20 — YouTube Music

- Companion-server client: pairing, transport, volume, playlists, queue;
  scenes can start a playlist.
- WASAPI loopback tap of a GoXLR channel into the Discord feed with
  ducking under the voice; Stream Deck URLs for the music.

## v1.2 — 2026-09-20 — polish

- Microphone noise gate with *Learn room noise*; a recordable test line
  and per-voice audition (headphones only); now-playing dock (loop,
  fade-out, live volume); waveform seek; Recent voices; health strip and
  device toasts; the active voice's level bar; session log; themes
  (Midnight / Avernus / Graphite); phone reconnect hardening; drag
  reorder only from the row itself; audition padding fix.

## v1.1 — 2026-09-20 — background launch

- `run.bat` starts Hellrider without a console window (base pythonw +
  venv launcher variables), stops earlier instances first; the log is
  served in the UI; browser memory fix (meters coalesced, hidden tabs
  opt out); git tags and `tools\rollback.bat`.

## v1.0 — 2026-09-10 … 19 — the voice changer

- The engine (WASAPI streams, rings with drift correction, crossfades,
  watchdog), 22 presets with pitch/formant shifting, the soundboard,
  scenes, the web UI on PC and phone, Stream Deck triggers, hotkeys,
  backups.
