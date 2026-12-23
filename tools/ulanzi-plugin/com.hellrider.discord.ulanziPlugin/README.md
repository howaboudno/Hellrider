# Hellrider Discord — a standalone UlanziDeck plugin

Five keys for the Discord window on your own PC:

| Key | What it does | Lit when |
| --- | --- | --- |
| **Discord: mute me** | your microphone (toggle, or always-mute / always-unmute) | you are muted |
| **Discord: deafen me** | your ears | you are deafened |
| **Discord: camera** | the camera in the call you are in | the camera is on |
| **Discord: leave voice** | drop out of the voice channel | — |
| **Discord: join channel** | connect to one named channel | you are in it |

**Standalone**: nothing else has to be installed or running. No helper app, no
server, no Hellrider — the plugin opens Discord's own pipe itself. It has no
dependencies either: no npm, no `node_modules`.

The keys are lit by **what Discord says it is**, not by what the key last
did. Press mute in Discord itself and the key lights too, which is the only
way a toggle key can be trusted.

**One rule that is Discord's, not the plugin's:** a mute or deafen set from
the deck lasts as long as the plugin is connected. Quit UlanziDeck and
Discord puts your microphone back the way it was before. (Measured: mute on
one connection, close it, read the state from another - it had reverted.)
Every remote-control tool for Discord lives with this.

## Install

```
.venv\Scripts\python tools\install_ulanzi_plugin.py --only discord
```

Then quit UlanziDeck from the tray and start it again — it reads its plugin
folder once, at startup. **Hellrider Discord** then appears in the action
list. (Without `--only` the Hellrider desk plugin is installed as well.)

## Set-up: one click in Discord

Discord refuses all five to a program until you have allowed it once. Open
any of the keys' settings and look at *Discord application*:

1. discord.com/developers/applications → your application (one you made
   for a bot is fine) → **OAuth2**.
2. Under *Redirects* add `https://localhost/` and save. Nothing is ever sent
   there; Discord insists on having one.
3. Paste the **Application ID** and the **Client Secret** into the panel,
   press **Save**.
4. Press **Allow this plugin in Discord** and say yes to the dialog Discord
   puts in front of you.

The token refreshes itself after that. One wrinkle that is Discord's and not
the plugin's: `rpc.video.write`, the camera scope, is kept for *approved*
applications. The plugin asks for it and carries on without it if refused,
so the camera key may answer "invalid scope" for good while the other four
work. Discord's own *Toggle Camera* keybind is the way round that.

If another program already controls Discord's voice settings - Discord
allows one at a time - the mute and deafen keys flash red until it lets go.
Another Discord plugin with its own mute key is the usual suspect.

The application id, the secret and the tokens live in
`%APPDATA%\Hellrider Discord\settings.json` — **outside** the plugin folder,
so installing a new version does not lose them. Windows encrypts the secret
and the tokens for your account (`plugin/dpapi.js`): a copy of the file is
worthless on another PC. Per-key settings (what the
key does, which channel) belong to UlanziDeck, as they should.

Its log is `%APPDATA%\Hellrider Discord\plugin.log`.

## How it is put together

| File | What it is |
| --- | --- |
| `manifest.json` | the five actions. `CodePath` is a **.js** file, which is what makes this a Node plugin |
| `package.json` | `{"type": "module"}` and nothing else of substance — see below |
| `plugin/app.js` | the main service: keys in, Discord commands out, and what each key shows |
| `plugin/rpc.js` | Discord over `\\.\pipe\discord-ipc-N`: framing, the subscription that reports mute, the commands, and the OAuth dance |
| `plugin/deck.js` | UlanziDeck's half of the protocol (the same wire format the webview SDK speaks) |
| `plugin/ws.js` | a websocket client in 150 lines — see below |
| `plugin/store.js` | the settings file that survives a reinstall |
| `property-inspector/` | the settings pages; `common.js` is shared by all five |
| `libs/` | Ulanzi's own SDK for those pages, copied in by the installer from the other plugin (one vendored copy in the repository, not two) |
| `assets/icons/` | drawn by the installer, not kept in git |

### What UlanziDeck actually does with a plugin

Worth writing down, because none of it is documented and all of it cost
time:

- A `CodePath` ending in **.js** is run as a Node process; a **.html** one is
  loaded in a webview. The same `"Type": "JavaScript"` in the manifest covers
  both.
- UlanziDeck ships its own Node: `C:\Program Files (x86)\Ulanzi Studio\
  nodejs\node.exe`, **v20.12.2** at the time of writing.
- Node 20 treats a `.js` file as CommonJS and **refuses `import`** unless a
  `package.json` next to it says `"type": "module"`. Node 22.7 and later
  guess correctly, so this fails only on the machine that matters. The
  symptom is a plugin that never starts and never logs.
- Node 20 has **no global `WebSocket`** (it arrived in 22). Hence `ws.js`
  rather than one line. Ulanzi's own Discord plugin bundles npm's `ws` for
  the same reason.
- The plugin is launched as
  `node app.js <deck address> <deck port> <language> <deck version>` — the
  address and port are argv, not a query string like the webview kind.
- UlanziDeck starts a plugin **at its own startup**, whether or not any of
  its actions is on a page. There is no need to place a key to see it run.
- The main service must **echo every command it receives** back with
  `code: 0`, or UlanziDeck considers it unresponsive.
- A key is addressed by the triple `uuid` / `key` / `actionid`, which the SDK
  joins into one string with `___` between.

### What Discord gives out, and when

Measured against the running client, not taken from the docs:

- **`SET_VOICE_SETTINGS_2` is a trap.** It works on a bare handshake, and
  `VOICE_SETTINGS_UPDATE_2` faithfully reports back whatever you set - but it
  is a flag Discord keeps for *that application*, and the microphone never
  moves. The first version of this plugin used it, checked it against its
  own echo, and shipped a mute key that did nothing. Checked properly - by
  reading `GET_VOICE_SETTINGS` before and after - only `SET_VOICE_SETTINGS`
  (`mute` / `deaf`, scope `rpc.voice.write`) changes the real state, and
  `VOICE_SETTINGS_UPDATE` is the event that reports it.
- A mute or deafen set over RPC is undone by Discord when the connection
  that set it closes.
- `SELECT_VOICE_CHANNEL`, `GET_GUILDS`, `GET_CHANNELS`,
  `GET_SELECTED_VOICE_CHANNEL`, `TOGGLE_VIDEO`, `SET_VOICE_SETTINGS`,
  `GET_VOICE_SETTINGS` and their events all answer **4006 "Not
  authenticated or invalid scope"** until `AUTHENTICATE`.
- Joining is sent with `force: true` — pressing a key named after a channel
  is the approval Discord asks for before moving you out of another one.

## Tested by

`tests/test_discord_plugin.py`: the package's own rules, that it carries no
dependencies, and the plugin **actually running** — started with
UlanziDeck's own Node, with a stand-in for UlanziDeck on a websocket, which
checks the handshake, the acknowledgements, that every key is drawn, that a
settings page gets answered, and that a join key with no channel flashes red
instead of guessing.

One test presses the mute key against the **real** Discord and puts it back.
It only runs with `HELLRIDER_TOUCH_DISCORD=1`, because a test run should not
mute somebody mid-game:

```
set HELLRIDER_TOUCH_DISCORD=1
.venv\Scripts\python -m pytest tests/test_discord_plugin.py
```
