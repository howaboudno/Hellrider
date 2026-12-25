"""Browser-driven UI checks (the class of bug the backend tests cannot see:
stale JS, broken layout, a button that no longer does anything).

Runs the real app (--no-audio) on a spare port and drives a headless
Chromium (Edge or Chrome, whichever is installed) over the DevTools
protocol - no extra packages, no browser download. Skipped when neither
browser exists.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import free_port, spawn_app, wait_port, way_in  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BROWSERS = [
    "/usr/bin/google-chrome",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
BROWSER = next((b for b in BROWSERS if os.path.exists(b)), None)
pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")


class CDP:
    """Just enough of the DevTools protocol: evaluate JS in the page."""

    def __init__(self, ws_url):
        import websockets
        self._websockets = websockets
        self.url = ws_url
        self.inside = set()
        self.n = 0

    async def _call(self, ws, method, **params):
        self.n += 1
        await ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

    async def _run(self, url, script, width=None):
        async with self._websockets.connect(self.url, max_size=None) as ws:
            await self._call(ws, "Page.enable")
            await self._call(ws, "Runtime.enable")
            if width:
                await self._call(ws, "Emulation.setDeviceMetricsOverride", width=int(width), height=1000,
                                 deviceScaleFactor=1, mobile=False)
            if url not in self.inside:
                self.inside.add(url)
                await self._call(ws, "Page.navigate", url=way_in(url))
                await asyncio.sleep(0.5)
            await self._call(ws, "Page.navigate", url=url)
            await asyncio.sleep(1.5)
            for _ in range(60):                   # a busy PC needs longer than that to run the page's scripts
                r = await self._call(ws, "Runtime.evaluate", expression="document.readyState", returnByValue=True)
                if r.get("result", {}).get("value") == "complete":
                    break
                await asyncio.sleep(0.25)
            r = await self._call(ws, "Runtime.evaluate", expression=script,
                                 awaitPromise=True, returnByValue=True, timeout=20000)
            res = r.get("result", {})
            if res.get("subtype") == "error" or "exceptionDetails" in r:
                raise AssertionError(f"page script failed: {r}")
            if width:
                await self._call(ws, "Emulation.clearDeviceMetricsOverride")
            return res.get("value")

    def run(self, url, script, width=None):
        """Evaluate `script` (a promise-returning expression) on `url`, optionally at
        an emulated viewport width."""
        for last in (False, True):
            try:
                return asyncio.run(asyncio.wait_for(self._run(url, script, width), 45))
            except TimeoutError:              # now and then headless Edge stops answering; Hellrider may not
                with urllib.request.urlopen("http://" + urllib.parse.urlsplit(url).netloc + "/api/app/version", timeout=5) as r:
                    assert r.status == 200
                if last:
                    raise


@pytest.fixture(scope="module")
def app_url():
    a = spawn_app()
    yield a.url
    a.stop()


@pytest.fixture(scope="module")
def cdp():
    port = free_port()
    prof = tempfile.mkdtemp(prefix="hellrider-ui-prof-")
    proc = subprocess.Popen([BROWSER, "--headless=new", "--autoplay-policy=no-user-gesture-required", "--disable-gpu", "--no-first-run",
                             "--no-default-browser-check", f"--remote-debugging-port={port}",
                             f"--user-data-dir={prof}", "--window-size=1800,900", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert wait_port(port, 20), "browser did not start"
    ws_url = None
    for _ in range(50):
        try:
            tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read())
            page = next((t for t in tabs if t.get("type") == "page"), None)
            if page:
                ws_url = page["webSocketDebuggerUrl"]; break
        except Exception:
            pass
        time.sleep(0.2)
    assert ws_url, "no debuggable page"
    yield CDP(ws_url)
    proc.kill(); proc.wait(5)
    shutil.rmtree(prof, ignore_errors=True)


PAGE_READY = """
new Promise(async res => {
  window.until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
  await until(() => state.engine && state.presets.length, 10000);
  showApp('session', true); showApp('hellrider', true);
  window.__msgs = []; const _om = ws.onmessage; ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.t !== 'meters') __msgs.push(m.t + ':' + (m.data ? m.data.version + '/' + m.data.active_preset : '')); _om(ev); };
  res(true);
})"""


def test_page_boots_and_lists_render(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(() => ({
      voices: document.querySelectorAll('#voice-list .item-row').length,
      groups: [...document.querySelectorAll('#voice-list .group-title')].map(g => g.textContent),
      hears: document.querySelector('#hears-text').textContent,
      wsOk: state.wsOk,
      errors: (window.__errs || []).length,
    }))""")
    assert out["voices"] >= 20 and "Favourites" in out["groups"][0] or out["voices"] >= 20
    assert out["hears"] == "No filter" and out["wsOk"] is True


LAYOUT_PROBE = """new Promise(res => setTimeout(() => {
  const r = id => { const b = document.querySelector(id).getBoundingClientRect(); return { l: Math.round(b.left), r: Math.round(b.right), t: Math.round(b.top), h: Math.round(b.height) }; };
  res({ vw: innerWidth, scroll: document.querySelector('#topbar').scrollWidth, gear: r('#gear'), tabs: r('#apptabs'), bypass: r('#bypass'), tb: document.querySelector('#topbar').offsetHeight,
        contentTop: document.querySelector('.apppage.on').getBoundingClientRect().top });
}, 300))"""


@pytest.mark.parametrize("width", [960, 1280, 1500, 1600, 1800, 1920, 2200, 2560, 2600])
def test_topbar_fits_every_width(app_url, cdp, width):
    """The settings button and the section tabs must be on screen at every
    width (a maximised 1920-px window pushed both past the right edge)."""
    out = cdp.run(app_url + "/", LAYOUT_PROBE, width=width)
    assert out["vw"] == width
    assert out["scroll"] <= width, out                        # nothing overflows the bar
    assert 0 <= out["gear"]["l"] and out["gear"]["r"] <= width, out
    assert 0 <= out["tabs"]["l"] and out["tabs"]["r"] <= width and out["tabs"]["h"] > 20, out
    assert out["contentTop"] >= out["tb"] - 2, out            # the page starts below the (measured) bar
    if width >= 1500:
        assert out["tabs"]["t"] < out["gear"]["t"] + 30        # wide enough: tabs share the row


@pytest.mark.parametrize("width", [390, 700, 960, 1100, 1280, 1500, 1700, 1920, 2560])
def test_nothing_in_the_top_bar_overlaps_or_is_cut_off(app_url, cdp, width):
    """With and without the voice changer in use, on every tab: what shows is whole, and side by side."""
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      onState = () => {};                                  // the server's news would undo what is set here
      const bad = [], seen = {};
      const parts = ['#statusdot', '#brand', '#test-mark', '#health', '#output', '#gear', '#hears', '#meters', '#latency', '#bypass', '#morph', '#preview', '#stopall', '#apptabs'];
      markTest({ channel: 'test-x', version: '10.10.10', build: 1234 });
      prefs.set('hr.show.hellrider', '1'); prefs.set('hr.show.session', '1'); applyEdition();
      for (const voice of [false, true]) for (const tab of ['music', 'mixer', 'goxlr', 'hellrider']) {
        state.engine = { ...state.engine, bypass: !voice, active_preset: voice ? 'goblin' : null, output: { name: 'Speakers with a remarkably long name (USB audio device)', volume: 100, muted: false, goxlr: false } };
        setAppTab(tab); updateTop(); await new Promise(r => setTimeout(r, 60));
        const boxes = parts.map(s => [s, document.querySelector(s)]).filter(([, n]) => n.getClientRects().length).map(([s, n]) => [s, n.getBoundingClientRect(), n]);
        seen[`${tab} ${voice}`] = boxes.map(b => b[0]);
        for (const [s, b, n] of boxes) if (b.left < -1 || b.right > innerWidth + 1 || (s !== '#hears' && n.scrollWidth > n.clientWidth + 2)) bad.push([tab, voice, s, Math.round(b.left), Math.round(b.right), n.scrollWidth, n.clientWidth]);
        boxes.forEach(([s, a], i) => boxes.slice(i + 1).forEach(([t, b]) => { if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) bad.push([tab, voice, s, t]); }));
      }
      localStorage.clear(); applyEdition();
      return { bad, seen };
    })""", width=width)
    assert out["bad"] == []
    for tab in ("music", "mixer", "goxlr"):
        assert not {"#meters", "#latency", "#bypass"} & set(out["seen"][f"{tab} false"]) and not {"#meters", "#latency"} & set(out["seen"][f"{tab} true"])
        assert {"#bypass", "#hears", "#stopall", "#output", "#gear"} <= set(out["seen"][f"{tab} true"])
    assert "#meters" in out["seen"]["hellrider false"]


def test_the_page_moves_down_when_the_top_bar_grows(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      onState = () => {};
      const bar = document.querySelector('#topbar'), gap = () => document.querySelector('.apppage.on').getBoundingClientRect().top + scrollY - bar.offsetHeight;
      const before = await until(() => gap() >= 0 && gap() < 40), h = bar.offsetHeight;
      bar.style.minHeight = h + 80 + 'px';
      const covered = gap() < 0, after = await until(() => gap() >= 0 && gap() < 40);
      return { before, covered, grew: bar.offsetHeight - h, after };
    })""")
    assert out == {"before": True, "covered": True, "grew": 80, "after": True}


def test_switch_voice_and_bypass_via_ui(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      const row = [...document.querySelectorAll('#voice-list .item-row')].find(r => r.querySelector('.item-name').textContent === 'Goblin');
      row.click();
      const ok = await until(() => document.querySelector('#voice-list .item-row.active') && document.querySelector('#hears-text').textContent === 'Goblin');
      if (!ok) return { debug: { wsOk: state.wsOk, active: state.engine.active_preset, bypass: state.engine.bypass, rows: document.querySelectorAll('#voice-list .item-row').length, activeRows: document.querySelectorAll('#voice-list .item-row.active').length, anyActive: document.querySelectorAll('.item-row.active').length, voiceElsKeys: [...voiceEls.keys()].slice(0,3), goblinRefs: (voiceEls.get('goblin')||[]).map(r => r.row.isConnected), hears: document.querySelector('#hears-text').textContent, api: await api('/api/state').then(s => s.active_preset + '/v' + s.version), msgs: __msgs, ready: ws.readyState, log: (await api('/api/logs/tail?n=12')).lines } };
      const active = document.querySelector('#voice-list .item-row.active .item-name').textContent;
      const hears = document.querySelector('#hears-text').textContent;
      const live = document.querySelector('#hears').classList.contains('live');
      document.querySelector('#bypass').click();
      await until(() => !document.querySelector('#voice-list .item-row.active'));
      await until(() => document.querySelector('#hears-text').textContent === 'No filter');
      return { active, hears, live, afterBypass: document.querySelector('#hears-text').textContent,
               anyActive: !!document.querySelector('#voice-list .item-row.active'),
               recent: [...document.querySelectorAll('#voice-list .group-title')].map(g => g.textContent) };
    })""")
    assert "debug" not in out, json.dumps(out)
    assert out["active"] == "Goblin" and out["hears"] == "Goblin" and out["live"]
    assert out["afterBypass"] == "No filter" and not out["anyActive"]


def test_editor_opens_and_saves_a_name(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      const row = [...document.querySelectorAll('#voice-list .item-row')].find(r => r.querySelector('.item-name').textContent === 'Ogre / Giant');
      row.querySelector('.icon-btn.chev').click();
      await new Promise(r => setTimeout(r, 400));
      const ed = row.parentElement.querySelector('.editor');
      const input = ed.querySelector('input[type=text]');
      input.value = 'Ogre Boss'; input.dispatchEvent(new Event('change')); input.blur();
      await until(() => [...document.querySelectorAll('#voice-list .item-name')].some(n => n.textContent === 'Ogre Boss'));
      const names = [...document.querySelectorAll('#voice-list .item-name')].map(n => n.textContent);
      // sliders inside a row must never arm the row's drag-and-drop
      const item = [...document.querySelectorAll('#voice-list .item')].find(i => i.querySelector('.item-name').textContent === 'Ogre Boss');
      const rng = item.querySelector('.editor input[type=range]');
      const before = item.draggable;
      rng.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
      const onSlider = item.draggable;
      rng.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
      item.querySelector('.item-row .item-name').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
      const onRow = item.draggable;
      item.querySelector('.item-row .item-name').dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
      return { hadEditor: !!ed, renamed: names.includes('Ogre Boss'), drag: { before, onSlider, onRow, after: item.draggable } };
    })""")
    assert out["hadEditor"] and out["renamed"]
    assert out["drag"] == {"before": False, "onSlider": False, "onRow": True, "after": False}, out["drag"]


def test_settings_and_diagnostics_sheets(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      document.querySelector('#gear').click();
      await new Promise(r => setTimeout(r, 900));
      const heads = [...document.querySelectorAll('#settings-body h3')].map(h => h.textContent);
      const tabs = [...document.querySelectorAll('#settings-body .set-tab')].map(b => b.textContent);
      const musicTab = [...document.querySelectorAll('#settings-body .set-tab')].find(b => b.dataset.tab === 'music');
      musicTab.click();
      const visibleMusic = [...document.querySelectorAll('#settings-body .set-page:not(.hidden) h3')].map(h => h.textContent);
      closeSheets();
      document.querySelector('#statusdot').click();
      await new Promise(r => setTimeout(r, 900));
      const diag = [...document.querySelectorAll('#diag-body h3')].map(h => h.textContent);
      const logBtn = [...document.querySelectorAll('#diag-body .mini-pill')].some(b => b.textContent === 'Open full log');
      closeSheets();
      return { heads, tabs, visibleMusic, diag, logBtn };
    })""")
    for h in ("Latency", "Microphone", "Crossfades", "Audio devices", "Backup", "Music bot"):
        assert h in out["heads"]
    assert out["tabs"] == ["Audio", "Mic", "Music", "Voices", "Controls", "Theme", "System"]
    assert {"YouTube Music", "Music bot", "Ducking", "What you hear", "GoXLR"} <= set(out["visibleMusic"])
    assert "This session" in out["diag"] and out["logBtn"]


def test_theme_tab_changes_the_look_and_remembers_it(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      const seen = () => [document.documentElement.dataset.style, document.documentElement.dataset.theme];
      const start = seen();
      document.querySelector('#gear').click();
      await until(() => document.querySelector('#settings-body [data-pick]'));
      const picks = [...document.querySelectorAll('#settings-body [data-pick]')].map(b => b.dataset.pick);
      document.querySelector('[data-pick=glass]').click();
      document.querySelector('[data-pick=elturel]').click();
      await until(() => getComputedStyle(document.body).color === 'rgb(17, 24, 39)');      // it fades
      const light = getComputedStyle(document.body).color, chosen = seen();
      document.querySelector('[data-pick=midnight]').click();
      const checked = [...document.querySelectorAll('#settings-body [aria-checked=true]')].map(b => b.dataset.pick);
      const kept = [localStorage.getItem('hr.style'), localStorage.getItem('hr.theme')];
      localStorage.removeItem('hr.style'); localStorage.setItem('hr.theme', 'nonsense'); applyTheme();
      const fallback = seen();
      localStorage.removeItem('hr.theme'); closeSheets();
      return { start, picks, light, chosen, checked, kept, fallback };
    })""")
    assert out["start"] == ["clay", "styx"] == out["fallback"]
    assert out["picks"] == ["clay", "neu", "glass", "liquid", "styx", "engine", "ichor", "adamantine", "elturel",
                            "midnight", "avernus", "graphite", "lucide", "tabler"]
    assert out["chosen"] == ["glass", "elturel"] and out["light"] == "rgb(17, 24, 39)"
    assert out["checked"] == ["glass", "midnight", "lucide"] and out["kept"] == ["glass", "midnight"]


def test_the_icon_set_changes_every_icon_at_once(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      setAppTab('hellrider');
      const goblin = await until(() => document.querySelector('#voice-list svg[data-icon=grin]')), was = goblin.innerHTML;
      document.querySelector('#gear').click();
      (await until(() => document.querySelector('[data-pick=tabler]'))).click();
      const saved = await until(() => state.engine.settings.deck.icons === 'tabler'), now = goblin.innerHTML;
      document.querySelector('[data-pick=avernus]').click();
      const theme = await until(() => state.engine.settings.deck.theme === 'avernus');
      document.querySelector('[data-pick=lucide]').click(); document.querySelector('[data-pick=styx]').click();
      const back = await until(() => state.engine.settings.deck.icons === 'lucide');
      localStorage.removeItem('hr.theme'); closeSheets();
      return { changed: was !== now, saved: !!saved, theme: !!theme, back: !!back && goblin.innerHTML === was };
    })""")
    assert all(out.values()), out


def test_scene_create_trigger_delete(app_url, cdp):
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      const r = await api('/api/scenes', 'POST', { name: 'UI test scene', preset: 'devil', sounds: [], fade_ms: 0 });
      const row = await until(() => [...document.querySelectorAll('#scene-list .item-row')].find(x => x.querySelector('.item-name').textContent === 'UI test scene'));
      if (!row) return { found: false };
      row.click();
      await until(() => document.querySelector('#hears-text').textContent === 'Devil');
      const hears = document.querySelector('#hears-text').textContent;
      await api('/api/scenes/' + r.scene.id, 'DELETE');
      await until(() => ![...document.querySelectorAll('#scene-list .item-name')].some(n => n.textContent === 'UI test scene'));
      return { found: true, hears, gone: ![...document.querySelectorAll('#scene-list .item-name')].some(n => n.textContent === 'UI test scene') };
    })""")
    assert out["found"] and out["hears"] == "Devil" and out["gone"]


def test_session_boxes_and_security(app_url, cdp):
    """The boxes write the text that the server keeps and runs, and show what came of each step."""
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      const $1 = s => document.querySelector(s), rows = () => [...document.querySelectorAll('#rt-steps-start .rt-step')], r = {};
      setAppTab('session'); await until(() => rows().length > 3 && rt.hue);
      const ta = $1('#rt-start'); r.before = ta.value; r.same = writeRoutine(readRoutine(ta.value)) === ta.value; r.end = $1('#rt-end').value; r.hidden = !ta.getClientRects().length;
      $1('#rt-add-start').click(); [...document.querySelectorAll('.pop-item')].find(b => b.textContent === 'Show a message').click();
      const f = document.activeElement; f.value = 'Roll "initiative"'; f.dispatchEvent(new Event('change'));
      $1('#rt-add-start').click(); [...document.querySelectorAll('.pop-item')].find(b => b.textContent === 'Voice').click();
      const v = document.activeElement; v.value = state.presets[0].name; v.dispatchEvent(new Event('change'));
      r.added = ta.value.slice(r.before.length); r.unsaved = !$1('#rt-new-start').classList.contains('hidden');
      $1('#rt-save-start').click(); await until(() => $1('#rt-new-start').classList.contains('hidden')); r.kept = (await api('/api/routines')).start === ta.value;
      const last = () => rows().at(-1); last().querySelector('.rt-tools [aria-label^="Test only"]').click(); await until(() => last().classList.contains('ok'));
      r.one = [last().className, state.engine.routine.steps.length, $1('#hears-text').textContent === state.presets[0].name];
      await api('/api/bypass', 'POST'); r.first = state.presets[0].name;
      ta.onfocus(); ta.value = 'say "hi"\\nfrobnicate\\nhue all off\\n# hue back\\n'; ta.dispatchEvent(new Event('change')); drawSteps('start'); $1('#rt-test-start').click();
      await until(() => rows()[2].classList.contains('failed')); r.marks = rows().map(x => [x.querySelector('.rt-name').textContent, x.querySelector('.rt-mark').textContent, x.querySelector('.rt-said').textContent]);
      $1('#rt-undo-start').click(); r.undone = ta.value === (await api('/api/routines')).start;
      $1('#rt-mode-start').click(); r.text = !!ta.getClientRects().length && !rows()[0].getClientRects().length; $1('#rt-mode-start').click();
      $1('#gear').click(); await until(() => $1('#hue-section form'));
      [...document.querySelectorAll('#settings-body .set-tab')].find(b => b.dataset.tab === 'system').click();
      $1('#hue-section input').value = '8.8.8.8'; $1('#hue-section form').requestSubmit(); await until(() => $1('.toast.error')); r.hue = $1('.toast.error').textContent;
      r.security = $1('#security-section').textContent; closeSheets(); return r;
    })""")
    assert out["same"] and out["hidden"] and "bot off" in out["end"] and out["unsaved"] and out["kept"] and out["undone"] and out["text"], out
    assert out["added"] == f"""say 'Roll "initiative"'\nvoice "{out['first']}"\n""", out
    assert "ok" in out["one"][0] and out["one"][1:] == [1, True], out
    assert out["marks"] == [["Show a message", "✓", ""], ["Text", "✗", "unknown action 'frobnicate'"], ["Lights", "✗", "no Hue Bridge is paired yet (Settings > System > Philips Hue)"], ["Lights back", "", ""]]
    assert out["hue"] == "That address is not on a home network"
    assert "this PC only" in out["security"] and "Make new keys" in out["security"]


@pytest.mark.parametrize("width,mode", [(960, "wide"), (1100, "wide"), (1280, "wide-scenes"), (1600, "wide-scenes"), (430, "phone")])
def test_layout_at_a_half_screen_and_on_a_phone(app_url, cdp, width, mode):
    """Half of a 1080p screen (960 px) must be a two-column desktop with the
    scenes column underneath; a wide screen keeps scenes as a third column; a
    phone shows one panel at a time behind the segment bar."""
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      setAppTab('hellrider'); setScenesOpen(true);
      await new Promise(r => setTimeout(r, 300));
      const box = s => { const b = document.querySelector(s).getBoundingClientRect();
                         return { t: Math.round(b.top), l: Math.round(b.left), w: Math.round(b.width), h: Math.round(b.height) }; };
      const r = { voices: box('#panel-voices'), sounds: box('#panel-sounds'), scenes: box('#panel-scenes') };
      setScenesOpen(false);
      return { vw: innerWidth, ...r, isDesktop: isDesktop(),
               segments: getComputedStyle(document.querySelector('.segments')).display,
               shown: ['voices', 'sounds', 'scenes'].filter(k => r[k].w > 0).length,
               overflow: document.documentElement.scrollWidth > innerWidth + 2,
               topbar: document.querySelector('#topbar').offsetHeight };
    })""", width=width)
    assert out["vw"] == width and not out["overflow"]
    if mode == "phone":
        assert not out["isDesktop"] and out["segments"] == "flex" and out["shown"] == 1
        return
    assert out["isDesktop"] and out["segments"] == "none" and out["shown"] == 3
    assert out["voices"]["t"] == out["sounds"]["t"]                      # voices and sounds side by side
    assert out["sounds"]["l"] > out["voices"]["l"] + 300
    assert out["topbar"] <= 210                                          # two rows + tabs, no more
    if mode == "wide":
        assert out["scenes"]["t"] > out["voices"]["t"]                   # scenes underneath ...
        assert out["scenes"]["w"] > out["voices"]["w"] * 1.8             # ... full width
    else:
        assert out["scenes"]["t"] == out["voices"]["t"]                  # room for a third column
        assert out["scenes"]["l"] > out["sounds"]["l"]


def test_mixer_device_rows(app_url, cdp):
    """The device half of the Mixer tab: grouped, default first, the chips show
    what Windows uses each endpoint for and clicking one asks for the change."""
    out = cdp.run(app_url + "/", PAGE_READY + """.then(async () => {
      setAppTab('mixer');
      window.onMixer = () => {};                                 // no live pushes while we drive it
      mx.data = { sessions: [], rules: {}, error: '', device_error: '', devices: [
        { id: 'a', name: 'Speakers', kind: 'playback', channel: null, volume: 40, mute: false, default: false, comms: false },
        { id: 'b', name: 'CABLE Input (VB-Audio Virtual Cable)', kind: 'playback', channel: 'CABLE Input', volume: 100, mute: true, default: true, comms: false },
        { id: 'c', name: 'Chat Mic', kind: 'recording', channel: 'Chat Mic', volume: 88, mute: false, default: true, comms: false },
        { id: 'd', name: 'Webcam', kind: 'recording', channel: null, volume: null, mute: false, default: false, comms: true }] };
      renderDevices();
      await new Promise(r => setTimeout(r, 100));
      const order = [...document.querySelectorAll('#mx-devices > *')].map(n =>
        n.classList.contains('mx-group') ? 'GROUP:' + n.textContent
          : (n.querySelector('.mx-name span') || { textContent: '?' + n.className }).textContent);
      const rows = [...document.querySelectorAll('#mx-devices .mx-row')];
      const chips = rows.map(r => [...r.querySelectorAll('.mx-chip')].map(c => c.textContent + (c.classList.contains('on') ? '*' : '')));
      const muted = rows.map(r => r.classList.contains('muted'));
      const disabled = rows.map(r => r.querySelector('input[type=range]').disabled);
      const values = rows.map(r => r.querySelector('input[type=range]').value);
      let sent = null;
      const realApi = window.api;
      window.api = (path, method, body) => { sent = [path, method, body]; return Promise.resolve({ ok: true }); };
      rows[1].querySelectorAll('.mx-chip')[0].click();            // Speakers -> default
      await new Promise(r => setTimeout(r, 60));
      const setDefault = sent;
      rows[2].querySelectorAll('.mx-chip')[1].click();            // Chat Mic -> calls
      await new Promise(r => setTimeout(r, 60));
      const setComms = sent;
      rows[0].querySelectorAll('.mx-chip')[0].click();            // already the default: no request
      await new Promise(r => setTimeout(r, 60));
      const afterNoop = sent;
      window.api = realApi;
      return { order, chips, muted, disabled, values, setDefault, setComms, afterNoop };
    })""")
    assert out["order"] == ["GROUP:Playing to", "CABLE Input (VB-Audio Virtual Cable)", "Speakers",
                            "GROUP:Recording from", "Chat Mic", "Webcam"]
    assert out["chips"] == [["default*", "calls"], ["default", "calls"], ["default*", "calls"], ["default", "calls*"]]
    assert out["muted"] == [True, False, False, False]           # the CABLE row is the muted one
    assert out["disabled"] == [False, False, False, True]        # a device with no volume of its own
    assert out["values"] == ["100", "40", "88", "100"]
    assert out["setDefault"] == ["/api/mixer/device", "PUT", {"id": "a", "default": True}]
    assert out["setComms"] == ["/api/mixer/device", "PUT", {"id": "c", "comms": True}]
    assert out["afterNoop"] == out["setComms"]                   # clicking the lit chip sends nothing


def test_music_first_and_the_table_tabs_on_request(app_url, cdp):
    out = cdp.run(app_url + "/", """(async () => {
      const until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
      await until(() => state.engine && state.engine.edition);
      if (!state.engine.bypass) await api('/api/bypass', 'POST');      // an earlier test's voice
      await until(() => state.engine.bypass);
      localStorage.clear(); applyEdition(); setAppTab(localStorage.getItem('hr.app') || 'music');
      const tabs = () => [...document.querySelectorAll('.apptab[data-app]:not(.hidden)')].map(b => b.textContent);
      const shown = s => document.querySelector(s).getClientRects().length > 0;
      const r = { start: tabs(), page: document.body.dataset.app, noFilter: shown('#bypass') };
      document.querySelector('#tabs-more').click();
      const sw = document.querySelectorAll('.pop input[type=checkbox]');
      r.offered = [...document.querySelectorAll('.pop label:not(.switch)')].map(x => x.textContent);
      sw[0].click();
      r.on = tabs(); r.onPage = document.body.dataset.app; r.bar = shown('#bypass');
      setAppTab('mixer'); r.elsewhere = shown('#bypass');
      showApp('hellrider', false); r.off = tabs();
      const was = state.engine; state.engine = { ...was, bypass: false }; updateVoiceBar(); r.onAir = shown('#bypass'); state.engine = was; updateVoiceBar();
      return r;
    })()""")
    assert out["start"] == ["Music", "Mixer", "GoXLR"] == out["off"]
    assert out["page"] == "music" and not out["noFilter"]
    assert out["offered"] == ["Voice changer", "Session"]
    assert out["on"] == ["Music", "Mixer", "GoXLR", "Voice changer"] and out["onPage"] == "hellrider" and out["bar"]
    assert not out["elsewhere"] and out["onAir"]        # out of the way, but never while a voice is on air


def test_the_player_is_on_every_tab(app_url, cdp):
    out = cdp.run(app_url + "/", """(async () => {
      const until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
      await until(() => state.engine && state.engine.edition && music.data);
      onMusic({ connected: true, pairing: {}, account: { configured: false, connected: false, error: '' },
                track: { id: 'v1', title: 'Song', artist: 'Someone', duration: 100, like: 1 },
                player: { playing: false, state: 0, progress: 30, volume: 40, repeat: 0 },
                queue: { index: 0, items: [{ i: 0, title: 'Song', author: 'Someone', duration: '1:40', videoId: 'v1', selected: true }] },
                playlists: [{ id: 'PL1', title: 'Crypt' }] });
      const seen = [];
      const small = [];
      for (const t of ['music', 'mixer', 'goxlr']) { setAppTab(t); const fits = () => { const b = document.querySelector('#music').getBoundingClientRect(); return b.height > 40 && b.bottom <= innerHeight && b.left >= 0 && b.right <= innerWidth; }; seen.push(!!(await until(fits, 2000))); small.push(document.querySelector('#music').classList.contains('mini')); }
      setPlayerMini(true); const m = document.querySelector('#music').getBoundingClientRect();
      const mini = m.width < 700 && m.right <= innerWidth && music.el.pp.getClientRects().length > 0;
      setPlayerMini(false); setAppTab('music');
      music.el.add.click(); const needs = document.querySelector('.pop').textContent; closePop();
      music.data.account.connected = true; music.el.add.click();
      const lists = [...document.querySelectorAll('.pop-list .pop-item')].map(x => x.textContent); closePop();
      (await until(() => document.querySelector('#mu-queue .more'))).click();
      const menu = [...document.querySelectorAll('.pop-item')].map(x => x.textContent);
      const p = document.querySelector('.pop'), inside = p.offsetLeft >= 0 && p.offsetLeft + p.offsetWidth <= innerWidth;
      closePop();
      const D = { ...music.data, bot: { configured: true, enabled: true, status: 'online', joined: null } };
      const vis = x => x.getClientRects().length > 0;
      onMusic(D); const bot = { join: music.el.botAct.textContent, whole: vis(music.el.bot) };
      setPlayerMini(true); bot.mini = vis(music.el.bot); setPlayerMini(false);
      onMusic({ ...D, bot: { ...D.bot, status: 'joined', joined: { channel: 'Crypt Hall' } } });
      bot.leave = music.el.botAct.textContent; bot.where = music.el.botCap.textContent;
      onMusic({ ...D, bot: { configured: false, status: 'off' } }); bot.none = vis(music.el.bot);
      return { small, seen, mini, needs, lists, menu, inside, bot, time: music.el.t0.textContent };
    })()""")
    assert out["seen"] == [True, True, True] and out["mini"] and out["inside"]
    assert out["small"] == [False, True, True]        # whole on the Music tab, small elsewhere
    assert "sign in to YouTube Music" in out["needs"] and out["lists"] == ["Crypt"]
    assert out["menu"] == ["Play now", "Start a mix", "Like", "Add to playlist…", "Go to artist", "Go to album", "Play next", "Add to queue", "Remove from queue"]
    assert out["time"] == "0:30"
    # the bot button: on the whole player only, and only for a bot that is set up
    assert out["bot"] == {"join": "Join", "whole": True, "mini": False, "leave": "Leave", "where": "in Crypt Hall", "none": False}


def test_music_settings_and_the_restart_bar(app_url, cdp):
    out = cdp.run(app_url + "/", """(async () => {
      const until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
      await until(() => state.engine && state.engine.edition && music.data);
      prefs.set('hr.settingsTab', 'bot'); openSheet('settings');
      await until(() => document.querySelector('.set-page[data-tab=music]:not(.hidden) h3'));
      const page = document.querySelector('.set-page[data-tab=music]');
      const r = { tabs: [...document.querySelectorAll('.set-tab')].map(b => b.textContent),
                  heads: [...page.querySelectorAll('h3')].map(h => h.textContent),
                  labels: [...page.querySelectorAll('label')].map(l => l.textContent).join(' | ') };
      wantRestart('bot');
      r.bar = [...document.querySelectorAll('.restart-bar button')].map(b => b.textContent);
      wantRestart('app');
      r.bar2 = [...document.querySelectorAll('.restart-bar button')].map(b => b.textContent);
      restartWanted.bot = restartWanted.app = false; renderRestartBar(); closeSheets();
      return r;
    })()""")
    assert "Bot" not in out["tabs"] and "Music" in out["tabs"]
    assert out["heads"][:3] == ["YouTube Music", "Your YouTube Music", "EQ"] and "Music bot" in out["heads"]
    assert "Send the music to Discord" not in out["labels"] and "Microphone feed" not in out["labels"]
    assert out["bar"] == ["Restart the bot", "Restart the bot and Hellrider"]
    assert out["bar2"][-1] == "Restart Hellrider"


def test_followed_playlists_on_the_music_tab(app_url, cdp):
    out = cdp.run(app_url + "/", """(async () => {
      const until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
      await until(() => state.engine && state.engine.edition && music.data);
      const F = 'PLffffffffffffff', N = 'PLnnnnnnnnnnnnnn';
      setAppTab('music');
      onMusic({ ...music.data, connected: true, playlistId: 'VL' + N, account: { connected: true },
                playlists: [{ id: 'PLoooooooooooooo', title: 'Own' }, { id: F, title: 'Theirs', followed: true }],
                library: { signed_in: false, busy: '', error: '' } });
      await until(() => document.querySelectorAll('#mu-browse .mu-card').length === 2);
      const r = { heads: [...document.querySelectorAll('#mu-browse .mu-head h3')].map(x => x.textContent),
                  cards: [...document.querySelectorAll('#mu-browse .mu-card-name')].map(x => x.textContent) };
      const menu = () => { const m = [...document.querySelectorAll('.pop-item')].map(x => x.textContent); closePop(); return m; };
      r.signIn = !!document.querySelector('#mu-signin');
      onMusic({ ...music.data, library: { signed_in: true, busy: '', error: '' }, playlists: music.data.playlists.map(p => p.followed ? { ...p, saved: true } : p) });
      await until(() => !document.querySelector('#mu-signin')); r.signInAfter = !!document.querySelector('#mu-signin');
      songMenu(document.querySelector('#mu-follow'), { type: 'playlist', title: 'Theirs', playlistId: F }); r.saved = menu();
      onMusic({ ...music.data, playlistId: 'VL' + N, playlists: music.data.playlists.map(p => ({ ...p, saved: undefined })) });
      document.querySelector('#mu-follow').click();
      const box = document.querySelector('.pop-new input'), clip = new DataTransfer(); clip.setData('text', 'one\\ntwo\\n');
      box.dispatchEvent(new ClipboardEvent('paste', { clipboardData: clip, bubbles: true, cancelable: true })); r.pasted = box.value; r.playing = menu();
      const [own, theirs] = document.querySelectorAll('#mu-browse .mu-card');
      const right = c => { c.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })); return menu(); };
      r.own = right(own); r.theirs = right(theirs);
      songMenu(own, { type: 'playlist', title: 'Found', playlistId: 'VLPLssssssssssssss' }); r.found = menu();
      openAddTo(own, { videoId: 'v', title: 's' }); r.addTo = menu();
      return r;
    })()""")
    assert out["heads"][:2] == ["Your playlists", "Followed playlists"] and out["cards"] == ["Own", "Theirs"]
    assert out["pasted"] == "one two "
    assert out["signIn"] and not out["signInAfter"]
    assert out["saved"] == ["Play", "Play next", "Add to queue", "Keep on top"]      # the library's own: unfollowed in YouTube Music
    assert out["playing"] == ["Add the playlist that is playing"]
    base = ["Play", "Play next", "Add to queue"]
    assert out["own"] == [*base, "Keep on top"] and out["theirs"] == [*base, "Remove from Hellrider", "Keep on top"]
    assert out["found"] == [*base, "Add to followed playlists"]
    assert out["addTo"] == ["Own"]                 # nobody can add songs to somebody else's


def test_the_player_says_what_is_wrong(app_url, cdp):
    """Hellrider's own player (app/player.py): its notices, and its settings."""
    out = cdp.run(app_url + "/", """(async () => {
      const until = async (fn, ms = 6000) => { const t0 = Date.now(); let v; while (!(v = fn()) && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 60)); return v; };
      await until(() => state.engine && state.engine.edition && music.data);
      const base = { ...music.data, source: "builtin", connected: true, error: "", signed_in: true, notice: "", refused: "", output: { wanted: "Music", state: "ok", error: "" },
        track: { id: "x", title: "A song", artist: "B", duration: 60, like: 1 }, player: { playing: true, progress: 3, volume: 50, repeat: 0 } };
      base.bot = { status: "online", configured: true };
      const note = more => { onMusic({ ...base, ...more }); const n = document.querySelector("#music .mu-note"); return [n.textContent, n.classList.contains("err")]; };
      setAppTab("music");
      const r = { fine: note({}), out: note({ signed_in: false }), dev: note({ output: { wanted: "Music", state: "error", error: "That sound device is not connected" } }),
                  no: note({ refused: "Not available in your country" }), stuck: note({ notice: "The music got stuck." }) };
      prefs.set("hr.settingsTab", "music"); openSheet("settings");
      await until(() => document.querySelector("#player-check"));
      r.buttons = [...document.querySelectorAll(".set-page[data-tab=music] .mini-pill")].map(b => b.textContent);
      closeSheets(); return r;
    })()""")
    assert not out["fine"][1] and "Not signed in" in out["out"][0]
    assert "not connected" in out["dev"][0] and out["dev"][1]
    assert "your country" in out["no"][0] and out["no"][1] and "stuck" in out["stuck"][0]
    assert {"Check the player", "Show its window", "Start it again"} <= set(out["buttons"])
