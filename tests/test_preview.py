"""The preview page (app/preview): the real interface on made-up data. It has
to answer everything the interface asks, look like the real answers, and be
unable to reach anything."""

import http.server
import json
import re
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import icon, paths, preview  # noqa: E402
from record_preview import record  # noqa: E402
from test_ui import BROWSER, CDP, cdp  # noqa: E402, F401

ROOT = Path(__file__).resolve().parent.parent
MOCK = (ROOT / "app" / "preview" / "mock.js").read_text(encoding="utf-8")
browser = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")


def shape(x):
    """The keys, all the way down; a list counts as its items together."""
    if isinstance(x, dict):
        return {k: shape(v) for k, v in x.items()}
    if isinstance(x, list):
        out = {}
        for v in x:
            if isinstance(s := shape(v), dict):
                out.update(s)
        return out
    return None


def test_recorded_answers_look_like_the_real_ones():
    old = json.loads((ROOT / "app" / "preview" / "recorded.json").read_text(encoding="utf-8"))
    new = json.loads(json.dumps(record()))
    for k in new:
        if k in ("devices", "mixer", "music"):          # these differ with the machine: the top is enough
            assert set(old[k]) == set(new[k]), k
        else:
            assert shape(old[k]) == shape(new[k]), f"{k} changed: run python tests/record_preview.py"
    assert set(old["music"]["ytm"]) == set(new["music"]["ytm"]) and set(old["music"]["bot"]) == set(new["music"]["bot"])


def test_a_mixer_row_has_every_field():
    real = re.search(r'item = \{"pid": pid, "exe": exe, "path": where\[pid\], "name": name, "volume": round.*?\}', (ROOT / "app" / "mixer.py").read_text(encoding="utf-8"), re.S)[0]
    made = MOCK[MOCK.index("return { pid, exe, name"):][:400]
    for k in re.findall(r'"(\w+)":', real):
        assert k == "path" or re.search(rf"\b{k}\b", made), k       # the path is for the groups, it is not sent


def test_every_address_the_interface_uses_has_an_answer():
    answers = [(m, p.strip("/").split("/")) for m, p in re.findall(r'\["(GET|POST|PUT|DELETE) (/[^"]+)"', MOCK)]

    def fits(asked, there):                              # a part filled in later fits anything
        return len(asked) == len(there) and all("$" in a or t.startswith(":") or a == t for a, t in zip(asked, there))
    missing, n = [], 0
    for f in ("app.js", "music.js", "goxlr.js", "session.js"):
        js = (ROOT / "static" / f).read_text(encoding="utf-8")
        js = re.sub(r'\$\{on \? [^}]*\}', "${on}", js)
        for path, method in re.findall(r'\b(?:api|fetch)\(["`](/[^"`]+)["`](?:, (?:\{ method: )?"(\w+)")?', js):
            asked, n = path.split("?")[0].strip("/").split("/"), n + 1
            if not any(m == (method or "GET") and fits(asked, there) for m, there in answers):
                missing.append(f"{f}: {method or 'GET'} {path}")
    assert not missing and n > 80, (n, missing)


def test_the_page_carries_everything_itself():
    html = preview.page()
    assert "connect-src 'none'" in html and "default-src 'none'" in html
    assert not re.search(r'(src|href)="(?!data:|#)[^"$]', html.split("<body>")[0])
    assert "Content-Security-Policy" not in preview.page(hosted=True)


def test_a_test_version_has_its_own_name_and_icon(monkeypatch):
    assert paths.name() == "Hellrider"
    monkeypatch.setattr(paths, "build", lambda: {"channel": "test-4-preview", "build": 5})
    assert paths.name() == "Hellrider Test"
    red, _, blue, _ = icon.d20(64).getpixel((32, 8))
    tred, _, tblue, _ = icon.d20(64, test=True).getpixel((32, 8))
    assert red > blue and tblue > tred


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    return preview.write(tmp_path_factory.mktemp("preview") / "p.html").as_uri()


def look(cdp, url, script, width=None):  # noqa: F811
    cdp.inside.add(url)                                  # it needs no key
    return cdp.run(url, script, width)


@browser
@pytest.mark.parametrize("width", [1400, 390])
def test_every_tab_opens_and_nothing_is_missing(page, cdp, width):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), errors = [], wide = [];
      addEventListener('error', e => errors.push(e.message)); addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
      const at = n => { if (document.documentElement.scrollWidth > innerWidth) wide.push(n); };
      const filled = {}; setPlayerView('find');
      for (const t of ['music', 'mixer', 'goxlr', 'hellrider', 'session']) {
        document.querySelector(`.apptab[data-app=${t}]`).click(); await wait(250); at(t);
        filled[t] = document.querySelector(`.apppage[data-app=${t}]`).innerText.length;
        if (t === 'goxlr') for (const g of ['mic', 'routing', 'lights', 'profiles', 'mixer']) { document.querySelector(`[data-k=tab-${g}]`).click(); await wait(120); at('goxlr ' + g); }
      }
      document.querySelector('#gear').click(); await wait(400);
      const sets = [...document.querySelectorAll('#settings .set-tab')]; for (const s of sets) { s.click(); await wait(40); }
      closeSheets(); openSheet('diag'); await wait(150); closeSheets();
      const themes = THEMES.map(([id]) => { prefs.set('hr.theme', id); applyTheme(); return getComputedStyle(document.body).backgroundColor + document.documentElement.dataset.theme; });
      document.documentElement.dataset.theme = 'dark'; await wait(30);
      return { errors, wide, filled, sets: sets.length, themes: new Set(themes).size, theme: document.documentElement.dataset.theme, unknown: HR_PREVIEW.unknown,
               bad: [...document.querySelectorAll('.toast.error')].map(x => x.textContent), loaded: performance.getEntriesByType('resource').map(r => r.name).filter(n => !n.startsWith('data:')) };
    })()""", width)
    assert out["errors"] == [] and out["unknown"] == [] and out["bad"] == [] and out["loaded"] == [], out
    assert all(n > 100 for n in out["filled"].values()) and out["sets"] == 7 and out["themes"] == 8, out
    assert out["wide"] == [] and out["theme"] == "graphite", out


@browser
def test_the_marks_fit_the_top_bar(page, cdp):  # noqa: F811
    """The preview's mark and the test version's, at every width, with the voice buttons beside them."""
    for width in (1280, 1600, 1800, 1920, 2200, 2560):
        out = look(cdp, page, """(async () => {
          const gear = () => { const g = document.querySelector('#gear').getBoundingClientRect(); return [g.right <= innerWidth && g.top < 60, document.querySelector('#topbar').scrollWidth <= innerWidth]; };
          setAppTab('hellrider'); await new Promise(r => setTimeout(r, 100)); const a = gear();
          document.querySelector('.sample').remove(); markTest({ channel: 'test-x', version: '10.10.10', build: 1234 });
          await new Promise(r => setTimeout(r, 100));
          return [a, gear(), document.title, document.querySelector('#test-mark').offsetWidth > 30];
        })()""", width)
        assert out == [[True, True], [True, True], "Hellrider Test", True], (width, out)


@browser
def test_controls_respond(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), r = {};
      const slide = (n, v) => { n.value = v; n.dispatchEvent(new Event('input')); n.dispatchEvent(new Event('change')); };
      await api('/api/music/cmd', 'POST', { command: 'setVolume', data: 12 }); await wait(60); r.volume = music.data.player.volume;
      const song = music.data.track.title; await api('/api/music/cmd', 'POST', { command: 'next' }); await wait(60); r.next = music.data.track.title !== song;
      setAppTab('mixer'); await wait(200);
      slide(document.querySelector('.mx-row[data-exe="discord.exe"] input[type=range]'), 33); await wait(200); r.app = mx.data.sessions[1].volume;
      await api('/api/mixer/session', 'PUT', { pid: mx.data.sessions[3].pid, output: 'p-music' }); await wait(60); r.route = mx.data.sessions[3].channel;
      setAppTab('goxlr'); await wait(200);
      await gxDo('volume', { channel: 'Music', value: 255 }); await wait(150); r.fader = music.data.player.fader; r.apart = music.data.player.volume; r.percent = state.engine.goxlr.levels.Music[0];
      await gxDo('route', { input: 'Music', output: 'ChatMic', on: true }); await wait(150); r.routing = gx.d.routing.Music.ChatMic;
      setAppTab('hellrider'); await api('/api/preset/goblin/activate', 'POST'); await wait(60); r.voice = document.querySelector('#hears-text').textContent;
      await api('/api/sound/camp-fire/play', 'POST', {}); await wait(250); r.playing = document.querySelectorAll('.np-row').length;
      await api('/api/sounds/stop-all', 'POST'); await wait(250); r.stopped = document.querySelectorAll('.np-row').length;
      const n = state.scenes.length, d = await api('/api/scenes/storm', 'DELETE'); await wait(60); r.gone = n - state.scenes.length;
      await api(`/api/undo/${d.undo}`, 'POST'); await wait(60); r.back = state.scenes.length === n;
      const s = await api('/api/music/search?q=tram&type=songs'); r.found = s.results.length;
      r.unknown = HR_PREVIEW.unknown;
      return r;
    })()""")
    assert out == {"volume": 12, "next": True, "app": 33, "route": "Music", "fader": 100, "apart": 12, "percent": 100, "routing": True, "voice": "Goblin",
                   "playing": 1, "stopped": 0, "gone": 1, "back": True, "found": 2, "unknown": []}


@browser
def test_the_mixer_keeps_every_row_in_its_place(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), r = {}, slide = (n, v) => { n.value = v; n.dispatchEvent(new Event('input')); };
      const rows = g => [...document.querySelectorAll(`.mx-grp[data-group=${g}] .mx-row`)].map(x => x.dataset.exe), row = e => document.querySelector(`.mx-row[data-exe="${e}"]`);
      setAppTab('mixer'); await wait(300);
      r.groups = [...document.querySelectorAll('.mx-grp')].map(x => x.dataset.group); r.games = rows('Games');
      const top = () => [...document.querySelectorAll('.mx-grp .mx-row')].map(x => [x.dataset.exe, Math.round(x.getBoundingClientRect().top + scrollY)]);
      const before = JSON.stringify(top());
      await api('/api/mixer/app', 'PUT', { exe: 'steam.exe', output: 'p-music' }); await wait(200); r.device = JSON.stringify(top()) === before;
      const news = f => { const d = structuredClone(mx.data); f(d); renderNow(d); }, renderNow = d => { mx.data = d; renderMixer(); };
      news(d => { const a = d.apps.find(x => x.exe === 'steam.exe'); a.running = a.active = false; a.peak = 0; }); r.closed = [JSON.stringify(top()) === before, row('steam.exe').classList.contains('closed'), row('steam.exe').querySelector('input').disabled];
      news(d => d.apps.push({ ...d.apps[0], exe: 'brandnew.exe', name: 'Brand New', group: 'Games' })); r.added = [rows('Games').at(-1), row('brandnew.exe').classList.contains('fresh')];
      await wait(300);
      slide(document.querySelector('.mx-grp[data-group=Games] .mx-grp-head input'), 35); await wait(300); r.group = mx.data.apps.filter(a => a.group === 'Games' && a.running).map(a => a.volume);
      await api('/api/mixer/app', 'PUT', { exe: 'steam.exe', group: 'Other' }); await wait(300); r.moved = [rows('Games').includes('steam.exe'), rows('Other').at(-1)];
      r.faders = [...document.querySelectorAll('.mx-fader-head span')].map(x => x.textContent);
      await gxDo('volume', { channel: 'Chat', value: 0 }); await wait(200); r.hand = document.querySelectorAll('.mx-fader input')[2].value;        // as the real one moves
      slide(document.querySelectorAll('.mx-fader input')[1], 90); await wait(300); r.music = Math.round(state.engine.goxlr.levels.Music[0]);
      r.unknown = HR_PREVIEW.unknown; return r;
    })()""")
    assert out["groups"] == ["Games", "Chat", "Music", "Browser", "Other"] and out["games"] == ["samplegame.exe", "steam.exe", "oldgame.exe"]
    assert out["device"] and out["closed"] == [True, True, True] and out["added"] == ["brandnew.exe", True]
    assert out["group"] == [35, 20] and out["moved"] == [False, "steam.exe"]
    assert out["faders"] == ["Mic", "Music", "Chat", "Game"] and out["hand"] == "0" and out["music"] == 90 and out["unknown"] == []


@browser
def test_a_phone_starts_with_the_player(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), r = {}, tabs = () => [...document.querySelectorAll('.apptab[data-app]:not(.hidden)')].map(b => b.textContent);
      const real = window.matchMedia; window.matchMedia = q => q.includes('coarse') ? { matches: innerWidth < 900 } : real(q);          // a finger, not a mouse
      localStorage.clear(); applyEdition(); setAppTab('music'); setPlayerView('now'); await wait(300);
      r.tabs = tabs(); const p = document.querySelector('#music').getBoundingClientRect(), seen = s => document.querySelector(s).getClientRects().length > 0;
      r.whole = p.height > innerHeight * .6 && p.bottom <= innerHeight; r.fits = document.querySelector('#music').scrollHeight <= document.querySelector('#music').clientHeight + 1; r.lists = seen('.mu-next') || seen('#mu-search');
      document.querySelector('[data-view=next]').click(); await wait(200); r.next = [seen('.mu-next'), seen('#mu-search'), document.querySelector('#music').classList.contains('mini')];
      document.querySelector('[data-view=find]').click(); await wait(200); r.find = [seen('.mu-next'), seen('#mu-search')];
      showApp('mixer', true); r.asked = tabs(); r.wide = document.documentElement.scrollWidth > innerWidth;
      localStorage.clear(); window.matchMedia = real; return r;
    })()""", 390)
    assert out["tabs"] == ["Player"] and out["whole"] and out["fits"] and not out["lists"]
    assert out["next"] == [True, False, True] and out["find"] == [False, True]
    assert out["asked"] == ["Player", "Mixer"] and not out["wide"]


@browser
def test_the_eq_presets(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), names = () => [...document.querySelectorAll('.eq-presets [data-eq]')].map(b => b.textContent);
      const on = () => document.querySelector('.eq-presets .on').textContent, r = {}, $1 = s => document.querySelector(s);
      prefs.set('hr.settingsTab', 'music'); openSheet('settings'); await wait(300);
      r.names = names(); r.locked = $1('.eq-band input').disabled; r.standard = !!$1('#eq-delete');
      $1('[data-eq=bass]').click(); await wait(80); r.chosen = on(); r.on = state.engine.eq?.on;
      $1('#eq-add').click(); await wait(50);
      $1('#eq-name').value = 'Bass'; $1('#eq-name').oninput(); $1('#eq-save').click(); await wait(80); r.twice = !!$1('#eq-name');     // that name is taken
      $1('#eq-name').value = 'Mine'; $1('#eq-name').oninput(); const s = $1('.eq-band input'); s.value = 12; s.oninput(); $1('#eq-save').click(); await wait(80);
      r.mine = [on(), $1('.eq-band .v').textContent];
      $1('#eq-change').click(); $1('#eq-name').value = 'Renamed'; $1('#eq-name').oninput(); $1('#eq-save').click(); await wait(80); r.renamed = names().at(-1);
      $1('#eq-delete').click(); await wait(80); r.gone = !names().includes('Renamed'); r.unknown = HR_PREVIEW.unknown; closeSheets();
      return r;
    })()""")
    assert out["names"] == ["Bass", "Less bass", "Vocals", "Treble", "Softer treble", "Rock", "Speech"]
    assert out["locked"] and not out["standard"] and out["chosen"] == "Bass" and out["twice"]
    assert out["mine"] == ["Mine", "+12"] and out["renamed"] == "Renamed" and out["gone"] and out["unknown"] == []


@browser
def test_the_queue_playlists_and_search(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), rows = () => [...document.querySelectorAll('#mu-queue .pl-title')].map(x => x.textContent), was = rows();
      setAppTab('music'); await wait(200); const before = rows(), r = document.querySelectorAll('#mu-queue .pl-row'), mid = x => { const b = x.getBoundingClientRect(); return b.top + b.height / 2; };
      const ev = (t, on, y) => on.dispatchEvent(new PointerEvent(t, { bubbles: true, cancelable: true, pointerId: 1, pointerType: 'mouse', button: 0, clientX: r[3].getBoundingClientRect().left + 90, clientY: y }));
      ev('pointerdown', r[3].querySelector('.pl-title'), mid(r[3])); ev('pointermove', window, mid(r[2])); ev('pointermove', window, mid(r[1]) - 5); ev('pointerup', window, mid(r[1]) - 5);
      const title = music.data.track.title; document.querySelectorAll('#mu-queue .pl-row')[1].click(); await wait(300); const after = rows(), plays = music.data.track.title === title;
      const names = h => { const head = [...document.querySelectorAll('#mu-browse .mu-head')].find(x => x.textContent.startsWith(h)); return head ? [...head.nextElementSibling.querySelectorAll('.mu-card:not(.hidden) .mu-card-name')].map(x => x.textContent) : []; };
      document.querySelector('#mu-save').click(); const name = document.querySelector('.pop input'); name.value = 'Tonight'; document.querySelector('.pop form').requestSubmit(); await wait(300); const mine = names('Your playlists');
      await api('/api/music/playlists/pin', 'POST', { playlistId: music.data.playlists.find(p => p.title === 'Tonight').id, on: true }); await wait(200); const pinned = names('Pinned');
      const f = document.querySelector('#mu-filter'); f.value = 'liked'; f.dispatchEvent(new Event('input')); const narrowed = document.querySelectorAll('.mu-card:not(.hidden)').length, covers = [...document.querySelectorAll('.mu-card .pl-art')].every(a => a.style.backgroundImage || a.querySelector('svg'));
      const q = document.querySelector('#mu-q'); for (const t of ['h', 'ha', 'har']) { q.value = t; q.dispatchEvent(new Event('input')); await wait(40); } await wait(500);
      const heads = [...document.querySelectorAll('#mu-browse h3')].map(x => x.textContent), asked = HR_PREVIEW.calls.length;
      return { before, after, plays, mine, pinned, narrowed, covers, heads };
    })()""", 1280)
    b, a = out["before"], out["after"]
    assert a[:5] == [b[0], b[3], b[1], b[2], b[4]] and len(a) == len(b) and out["plays"], out        # dragged, and not also clicked
    assert "Tonight" in out["mine"] and out["pinned"] == ["Tonight"] and out["narrowed"] == 1 and out["covers"], out
    assert out["heads"][0] == "Best match" and {"Albums", "Artists"} <= set(out["heads"]), out


@browser
def test_a_routine_as_boxes(page, cdp):  # noqa: F811
    lines = ["bot join", "bot off", 'music search "a b"', "music volume 40", "music next", 'music playlist "Rainy Sunday"', 'voice "Goblin"', "voice dry", 'sound "Bell"', 'scene "Storm"', "preview off",
             "morph on", 'goxlr profile "Evening"', "open https://example.com/a?b=1#c", 'open "Obsidian"', "close urls", 'close "obsidian"', "wait 2.5", 'say "Hi there"', 'hue scene "Study" "Relax"', "hue back",
             'hue room "Living room" on', 'hue lamp "Desk" off', "hue all brightness 40", 'hue lamp "Ceiling" color ff8800']
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), $1 = s => document.querySelector(s), rows = () => [...document.querySelectorAll('#rt-steps-start .rt-step')], ta = $1('#rt-start'), r = {}, lines = %s;
      setAppTab('session'); await wait(200);
      r.kinds = lines.map(l => (readStep(l) || {}).kind); r.back = lines.filter(l => STEPS[readStep(l).kind].write(readStep(l).v) !== l); r.wrong = lines.filter(l => { const x = readStep(l), s = STEPS[x.kind]; return s.wrong && s.wrong(x.v); });
      r.fresh = Object.entries(STEPS).filter(([k, s]) => { const v = s.fresh(), t = s.write(v), x = readStep(t); return x && x.kind !== k; }).map(x => x[0]);
      const odd = "\\n  voice  Goblin   # mine\\n\\n#bot join\\n# hello there\\nfoo 'bar\\nwait 5\\n"; r.odd = readRoutine(odd).map(x => [x.kind, !!x.off]); r.kept = writeRoutine(readRoutine(odd)) === odd.replace('  voice', 'voice');
      r.unknown = ['voice "Nobody"', 'sound "x"', 'open "C:/x.exe"', 'hue scene "Study" "x"', 'hue room "x" on', 'hue lamp "Desk" color ff0000', 'say ""', 'open http://'].map(l => STEPS[readStep(l).kind].wrong(readStep(l).v)).filter(x => !x).length;
      r.none = ['hue lamp Desk brightness 0', 'hue all blink', 'music volume 200', 'bot dance', 'run "calc"', 'wait x'].filter(l => readStep(l)).length;
      ta.value = 'bot join\\nwait 1\\nhue lamp "Desk" brightness 25\\npreview on\\n'; drawSteps('start'); const names = () => rows().map(x => x.querySelector('.rt-name').textContent);
      const mid = x => { const b = x.getBoundingClientRect(); return b.top + b.height / 2; }, at = rows(), ev = (t, on, y) => on.dispatchEvent(new PointerEvent(t, { bubbles: true, cancelable: true, pointerId: 1, pointerType: 'mouse', button: 0, clientX: 100, clientY: y }));
      ev('pointerdown', at[2].querySelector('.rt-name'), mid(at[2])); ev('pointermove', window, mid(at[1])); ev('pointermove', window, mid(at[0]) - 5); ev('pointerup', window, mid(at[0]) - 5); r.dragged = names(); await wait(20);
      const grip = rows()[0].querySelector('.rt-grip'); grip.focus(); grip.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true })); r.keyed = names(); r.focus = rows().indexOf(document.activeElement.closest('.rt-step'));
      const s = rows()[1].querySelector('input[type=range]'); s.value = 70; s.onchange(); rows()[0].querySelector('.switch input').click(); rows()[3].querySelector('[aria-label^=Remove]').click(); r.text = ta.value;
      for (let i = 0; i < 9; i++) $1('#rt-undo-start').click(); r.undone = ta.value;
      const room = () => rows()[0].querySelectorAll('select'); ta.value = 'hue scene "Living room" "Camp fire"\\n'; drawSteps('start'); room()[0].value = 'Study'; room()[0].onchange(); r.room = ta.value;
      prefs.set('hr.settingsTab', 'system'); openSheet('settings'); await wait(500); const b = t => [...document.querySelectorAll('#hue-section button')].find(x => x.textContent === t);
      b('Disconnect').click(); await wait(200); $1('#hue-section input').value = '192.0.2.5'; $1('#hue-section form').requestSubmit(); await wait(300); r.press = $1('#hue-section .phone-say').textContent; b('Cancel').click(); await wait(200); r.form = !!$1('#hue-section form'); closeSheets();
      r.missing = HR_PREVIEW.unknown; return r;
    })()""" % json.dumps(lines))
    assert None not in out["kinds"] and set(out["kinds"]) == set(STEPS_ALL) and out["back"] == [] and out["wrong"] == [] and out["fresh"] == [], out
    assert out["odd"] == [["voice", False], ["bot", True], ["note", False], ["text", False], ["wait", False]] and out["kept"] and out["unknown"] == 0 and out["none"] == 0, out
    assert out["dragged"] == ["Lights", "Music bot", "Wait", "PREVIEW"] and out["keyed"] == ["Music bot", "Lights", "Wait", "PREVIEW"] and out["focus"] == 1, out
    assert out["text"] == '# bot join\nhue lamp "Desk" brightness 70\nwait 1\n' and out["undone"].startswith("bot join\nwait 1"), out
    assert out["room"].startswith('hue scene "Study" "') and "button" in out["press"] and out["form"] and out["missing"] == [], out


STEPS_ALL = re.findall(r"^  (\w+): \{ name:", (ROOT / "static" / "session.js").read_text(encoding="utf-8"), re.M)


@browser
def test_hotkeys_warn_about_the_same_key(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)); document.querySelector('#gear').click(); await wait(300);
      [...document.querySelectorAll('#settings .set-tab')].find(x => x.textContent.includes('Controls')).click(); await wait(200);
      const rows = () => [...document.querySelectorAll('.hk-row')], key = o => document.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...o }));
      const n = rows().length, saved = () => STATE().length; const STATE = () => state.engine.settings.hotkeys.bindings;
      [...document.querySelectorAll('#settings button')].find(x => x.textContent === 'Add a hotkey').click();
      const last = () => rows().at(-1); last().querySelector('select').value = 'music:like'; last().querySelector('select').onchange(); await wait(100);
      last().querySelector('.hk-key').click(); key({ keyCode: 75 }); const waits = last().querySelector('.hk-key').textContent;      // K alone: refused
      key({ keyCode: 39, ctrlKey: true, altKey: true }); await wait(100); const warned = [...document.querySelectorAll('.hk-wrong')].map(x => x.textContent), kept = saved();
      last().querySelector('.hk-key').click(); key({ keyCode: 125 }); await wait(200);
      return { n, waits, warned, kept, shown: last().querySelector('.hk-key').textContent, wrong: document.querySelectorAll('.hk-wrong').length, now: saved() };
    })()""", 1280)
    assert out["waits"] == "Press the keys…" and len(out["warned"]) == 2 and "Next song" in out["warned"][1], out
    assert out["kept"] == out["n"] and out["shown"] == "F14" and out["wrong"] == 0 and out["now"] == out["n"] + 1, out


@browser
def test_it_cannot_reach_anything(page, cdp):  # noqa: F811
    """Every way out a page has, tried from inside it, against a server that counts."""
    hits = []

    class Counts(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200); self.end_headers()
        do_POST = do_GET

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Counts)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    there = f"http://127.0.0.1:{server.server_port}"
    try:
        look(cdp, page, """(async () => {
          const at = '%s', tries = [
            () => new Image().src = at + '/image', () => navigator.sendBeacon(at + '/beacon', 'x'), () => new EventSource(at + '/events'),
            () => { const x = new XMLHttpRequest(); x.open('GET', at + '/xhr'); x.send(); }, () => fetch(at + '/fetch'), () => new WebSocket(at.replace('http', 'ws') + '/ws'),
            () => window.open(at + '/window'), () => { const f = document.createElement('iframe'); f.src = at + '/frame'; document.body.append(f); },
            () => { const s = document.createElement('script'); s.src = at + '/script'; document.body.append(s); },
            () => { const f = document.createElement('form'); f.action = at + '/form'; f.method = 'post'; document.body.append(f); f.submit(); },
            () => { const a = document.createElement('a'); a.href = at + '/link'; document.body.append(a); a.click(); }];
          for (const t of tries) { try { await t(); } catch {} }
          await new Promise(r => setTimeout(r, 1000)); return true;
        })()""" % there)
    finally:
        server.shutdown()
    assert hits == []


@browser
@pytest.mark.parametrize("width", [1280, 390])
def test_from_the_player_to_the_artist_and_the_album(page, cdp, width):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), links = () => [...document.querySelectorAll('.mu-artist .mu-link')], tr = music.data.track;
      const hero = () => { const h = document.querySelector('.mu-hero-title'); return h && h.getClientRects().length ? h.textContent : null; }, out = { artist: tr.artist, album: tr.album, links: links().map(x => x.textContent) };
      setAppTab('mixer'); links()[0].click(); await wait(400); out.first = hero(); out.tab = document.body.dataset.app;
      links()[1].click(); await wait(400); out.second = hero(); const n = mpage.views.length; links()[1].click(); await wait(300); out.once = mpage.views.length === n;
      const other = music.data.queue.items.find(i => i.videoId !== tr.id);                 // a row does not say it: it is asked
      songMenu(document.querySelector('#mu-queue .more'), other); [...document.querySelectorAll('.pop-item')].find(x => x.textContent === 'Go to artist').click(); await wait(400);
      out.third = hero() === other.author; return out; })()""", width)
    assert out["links"] == [out["artist"], out["album"]] and out["tab"] == "music", out
    assert out["first"] == out["artist"] and out["second"] == out["album"] and out["once"] and out["third"], out


@browser
def test_only_the_player_in_a_small_window(page, cdp):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), said = [], vis = q => { const x = document.querySelector(q); return !!x && x.getClientRects().length > 0; };
      const out = { browser: vis('.mu-ends .small') };                                     // no such button outside Hellrider's own window
      window.hellriderShell = true; window.chrome = window.chrome || {}; Object.defineProperty(window.chrome, 'webview', { configurable: true, value: { postMessage: m => said.push(m) } });
      document.querySelector('#music').textContent = ''; music.el = null; setAppTab('mixer'); renderMusic();
      out.shell = vis('.mu-ends .small'); music.el.small.click(); await wait(200);
      const b = document.querySelector('#music').getBoundingClientRect(); out.fills = b.left === 0 && b.top === 0 && b.width === innerWidth && b.height === innerHeight;
      out.rest = ['#topbar', '#mixer', '.fold', '.mu-bot'].filter(vis); out.kept = sessionStorage.getItem('hr.small'); out.play = vis('.mu-ctl .big') && vis('.mu-ends .small');
      out.words = vis('.mu-sl > span') || vis('.mu-sl + .mu-sl'); out.volume = vis('.mumute') && vis('.mu-sl input');
      music.el.lists.click(); await wait(300); out.bot = vis('.bot-icon.on'); document.querySelector('.bot-icon').click(); await wait(300); out.left = vis('.bot-icon:not(.on)'); document.querySelector('.bot-icon').click(); await wait(300); out.joined = vis('.bot-icon.on'); out.queue = vis('#mu-queue .pl-row') && !vis('#mu-q') && !vis('#topbar') && !vis('#page-mixer') && vis('.mu-ctl .big');
      const [next, find] = document.querySelectorAll('#mu-small-views .seg'); find.click(); await wait(200); out.search = vis('#mu-q') && document.activeElement.id === 'mu-q' && !vis('#mu-queue');
      const q = document.querySelector('#mu-q'); q.value = 'har'; q.dispatchEvent(new Event('input')); await wait(600); out.found = vis('#mu-browse .pl-row');
      next.click(); document.querySelector('.mu-artist .mu-link').click(); await wait(400); out.artist = smallWindow() && vis('.mu-hero-title') && !vis('#topbar');
      music.el.lists.click(); await wait(200); out.folded = !vis('#page-music'); music.el.lists.click(); music.el.small.click(); await wait(200);
      out.back = !smallWindow() && vis('#topbar') && !document.body.dataset.small && !sessionStorage.getItem('hr.small'); out.said = said.filter(m => m.startsWith('mini')); return out; })()""", 1280)
    assert out == {"browser": False, "shell": True, "fills": True, "rest": [], "kept": "1", "play": True, "words": False, "volume": True,
                   "bot": True, "left": True, "joined": True, "queue": True, "search": True, "found": True, "artist": True, "folded": True, "back": True,
                   "said": ["mini 1", "mini 2", "mini 1", "mini 2", "mini 0"]}


@browser
@pytest.mark.parametrize("width", [1280, 390])
def test_the_queue_follows_the_song(page, cdp, width):  # noqa: F811
    out = look(cdp, page, """(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), q = document.querySelector('#mu-queue'), n = music.data.queue.items.length;
      const until = async fn => { const t0 = Date.now(); while (!fn() && Date.now() - t0 < 4000) await wait(50); return !!fn(); };
      const top = () => { const s = q.querySelector('.now'); return Math.abs(s.getBoundingClientRect().top - q.getBoundingClientRect().top) < 12; }, plays = i => mcmd('playQueueIndex', i), at = i => () => music.data.queue.index === i && top();
      setAppTab('music'); setPlayerView('next'); await wait(300); const out = {};
      await plays(4); out.middle = await until(at(4)); out.past = q.querySelectorAll('.past').length;
      await plays(n - 1); out.last = await until(at(n - 1));                       // also with nothing under it
      q.dispatchEvent(new WheelEvent('wheel', { bubbles: true })); q.scrollTo({ top: 0, behavior: 'instant' }); await wait(100);
      out.before = q.querySelector('.pl-row').getBoundingClientRect().bottom > q.getBoundingClientRect().top;     // what was heard, a scroll up
      await plays(5); await wait(900); out.left_alone = q.scrollTop === 0;
      mpage.away = 1 - LOOKING_MS; followQueue(false); out.again = await until(at(5));
      setAppTab('mixer'); await plays(7); await wait(200); setAppTab('music'); out.back = await until(at(7)); return out; })()""", width)
    assert out == {"middle": True, "past": 4, "last": True, "before": True, "left_alone": True, "again": True, "back": True}, out
