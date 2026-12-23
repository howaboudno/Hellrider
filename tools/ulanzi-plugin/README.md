# The Hellrider plugins for UlanziDeck

Two of them, installed by `tools\install_ulanzi_plugin.py`:

- **Hellrider** (`com.hellrider.ulanzideck.ulanziPlugin`) - the whole desk.
  Every key is one HTTP GET against a running Hellrider, described below.
- **Hellrider Discord** (`com.hellrider.discord.ulanziPlugin`) - your own
  Discord client on five keys, and **standalone**: it opens Discord's pipe
  itself and needs nothing else running, Hellrider included. It has its own
  README in that folder, and it is the one to read first if you are
  wondering how UlanziDeck runs a plugin at all.

## Hellrider: the desk

Seventeen actions for an Ulanzi deck (D200 / D200X): voices held or tapped,
sounds, scenes, MORPH, PREVIEW, the gate, music, your playlists, a now-playing display (on
a key, or in a knob's slot on the dial strip), the session routines, the
Discord bot, the levels (on a key or a knob) and Restart audio.

Two of those could not be built out of the deck's own actions. **Voice
(hold)**: the built-in Website and Hotkey actions fire once per press, but a
plugin is told about the press and the release as separate events, so a key
can wear a voice only while it is held. And **Now playing**, which is a
drawn image rather than an icon (`setBaseDataIcon` takes a data: URL), made
for the one key that is two cells wide. And **the keys light themselves**:
the plugin holds a websocket to each Hellrider it is pointed at, so a key
shows what is true now, not what this key last did.

Install:

```
.venv\Scripts\python tools\install_ulanzi_plugin.py          copy it in
.venv\Scripts\python tools\install_ulanzi_plugin.py --link   link it, to edit
```

then restart UlanziDeck (it reads `%APPDATA%\ulanzi\UlanziDeck\Plugins\`
once, at startup).

## How it is put together

| Path | What it is |
| --- | --- |
| `manifest.json` | the six actions, their icons and settings pages |
| `plugin/app.html`, `plugin/app.js` | the main service: one websocket to UlanziDeck, one HTTP GET to Hellrider per press, and one websocket per Hellrider for the state that lights the keys |
| `property-inspector/common.js` | the settings page shared by all six; fills the dropdown from the running Hellrider |
| `property-inspector/<key>/inspector.html` | the fields each key needs |
| `libs/` | Ulanzi's own SDK, vendored from UlanziTechnology/plugin-common-html (Apache 2.0, `libs/LICENSE-ulanzi-sdk.txt`) — it must be recent enough to carry `setFeedback`, which the demo's bundled copy was not |
| `assets/icons/` | drawn by the installer (`tools/deck_icons.py`): the first look, for the manifest; not kept in git |
| `assets/looks/` | also written by the installer: Lucide and Tabler in each of Hellrider's themes, as data: URLs; the plugin loads the one Hellrider names; not kept in git |

Nothing here is Hellrider-internal: every key is a GET against the trigger
API documented in `docs/stream-deck.md`, so the deck works against a
Hellrider on another PC just as well.

Tested by `tests/test_deck_plugin.py` (the package holds together) and
`tests/test_deck_live.py`, which stands in for UlanziDeck - it serves this
folder, opens `app.html` in a headless browser, speaks the same websocket
protocol, and checks both directions against a real Hellrider: a press and a
release move it, MORPH turned on elsewhere lights the key, and a turn of the
knob moves a level.
