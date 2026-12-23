/* Hellrider UI — vanilla JS, no build step, no external fetches (D2/D22).
   State flows one way: REST lists + WebSocket pushes -> render.
   Per-device settings live in localStorage (tap mode, text size, scenes
   column, D48); everything else is server-side and shared. */
"use strict";

const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const COLORS = ["azure", "teal", "indigo", "violet", "magenta",
                "crimson", "ember", "amber", "moss", "steel"];

/* What a voice, sound or scene can have (static/icons.js, app/engine/icons.py), from the set chosen in Settings > Theme. */
let iconSet = "lucide";
const icon = name => { const n = ICON_SETS.names[name] ? name : "mask"; return `<svg viewBox="0 0 24 24" aria-hidden="true" data-icon="${n}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON_SETS[iconSet][n]}</svg>`; };
function useIcons(set) {
  if (!["lucide", "tabler"].includes(set) || set === iconSet) return;
  iconSet = set; prefs.set("hr.icons", set);
  for (const x of $$("svg[data-icon]")) x.innerHTML = ICON_SETS[set][x.dataset.icon];
}

const UI = {
  vol: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M11 5L6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>`,
  volOff: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M11 5L6 9H3v6h3l5 4zM16 9.5l5 5M21 9.5l-5 5"/></svg>`,
  star: on => `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 2.6l2.9 5.88 6.49.94-4.7 4.58 1.11 6.47L12 17.42l-5.8 3.05 1.1-6.47-4.69-4.58 6.49-.94z" ${on ? 'fill="currentColor"' : 'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"'}/></svg>`,
  chev: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M6.7 9.3a1 1 0 0 1 1.4 0L12 13.2l3.9-3.9a1 1 0 1 1 1.4 1.4l-4.6 4.6a1 1 0 0 1-1.4 0L6.7 10.7a1 1 0 0 1 0-1.4z"/></svg>`,
  play: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M8 5.5v13a1 1 0 0 0 1.5.86l11-6.5a1 1 0 0 0 0-1.72l-11-6.5A1 1 0 0 0 8 5.5z"/></svg>`,
  pause: `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M7 5h3.5v14H7zm6.5 0H17v14h-3.5z"/></svg>`,
  prev: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M6 6h2v12H6zm3.5 6 9-6v12z"/></svg>`,
  next: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M16 6h2v12h-2zM5.5 6l9 6-9 6z"/></svg>`,
  music: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M9 18V6l11-2v12M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zm11-2a3 3 0 1 1-6 0 3 3 0 0 1 6 0z"/></svg>`,
  list: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" d="M5 7h14M5 12h14M5 17h9"/></svg>`,
  loop: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M17 3l3 3-3 3M7 21l-3-3 3-3M20 6H9a4 4 0 0 0-4 4v1M4 18h11a4 4 0 0 0 4-4v-1"/></svg>`,
  stopSq: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg>`,
  cross: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="M6 6l12 12M18 6L6 18"/></svg>`,
  ear: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M4 13a8 8 0 0 1 16 0v3a3 3 0 0 1-3 3h-1v-6h4M4 13v3a3 3 0 0 0 3 3h1v-6H4"/></svg>`,
  pencil: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75zM20.71 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75z"/></svg>`,
};

const state = {
  engine: null, presets: [], groups: [], sounds: [], categories: [], scenes: [],
  contentRev: -1, wsOk: false,
  tab: "voices",
  openVoice: null, openSound: null, openScene: null,
  editingGroup: null, drag: null,
};

const prefs = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch {} },
};
const mode = {
  get() { return prefs.get("hr.interactionMode", "toggle"); },
  set(v) { prefs.set("hr.interactionMode", v); updateTop(); loadLists(); },
};
/* Two-column layout from here up - half of a 1080p screen (960 px) is a
   desktop, a phone is not. Keep in step with the media queries in style.css. */
const WIDE_PX = 900;
const isDesktop = () => matchMedia(`(min-width: ${WIDE_PX}px)`).matches;

/* The Lite edition (a friend's install: voices, sounds, the Windows mixer)
   has no YouTube Music, no Discord bot, no GoXLR link and no session
   routines, so their tabs and settings are not shown. `edition` comes from
   the engine state; until the first state arrives we assume the full one. */
const isLite = () => (state.engine && state.engine.edition) === "lite";
const LITE_APPS = ["hellrider", "mixer"];
const LITE_SETTINGS_TABS = ["theme", "audio", "mic", "voices", "device", "system"];
const finePointer = () => matchMedia("(pointer: fine)").matches;

/* ---------------------------------------------------------------- helpers */

async function api(path, method = "GET", body = null) {
  try {
    const opt = { method, headers: {} };
    if (body !== null) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
    const r = await fetch(path, opt);
    const data = await r.json().catch(() => ({}));
    if (!r.ok && data && data.error) toast(data.error, "error");
    return data;
  } catch {
    toast("Request failed — is the engine running?", "error");
    return null;
  }
}

/* A page for the browser, which has no key: an address that works once. */
async function openOnce(page) {
  const r = await api("/api/ticket", "POST", { page });
  if (r && r.ok) window.open(r.url, "_blank");
}

function toast(msg, kind = "ok", ms = 5000, undoToken = null, word = "Undo") {
  const box = $("#toasts");
  while (box.children.length >= 3) box.firstChild.remove();     // never more than three on screen
  const t = el("div", `toast ${kind}`);
  t.appendChild(el("span", "", msg));
  if (undoToken) {
    const b = el("button", "undo", word);
    b.onclick = async () => {
      if (typeof undoToken === "function") { t.remove(); undoToken(); return; }
      const r = await api(`/api/undo/${undoToken}`, "POST");
      t.remove();
      if (r && r.ok) toast(`Restored “${r.restored}”`);
    };
    t.appendChild(b);
    ms = Math.max(ms, 12000);
  }
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), ms);
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function iconBtn(cls, html, title, fn) {
  const b = el("button", `icon-btn ${cls}`);
  b.innerHTML = html; b.title = title; b.setAttribute("aria-label", title);
  b.onclick = e => { e.stopPropagation(); fn(e); };
  return b;
}
function throttle(fn, ms) {
  let last = 0, timer = null, pending = null;
  return (...args) => {
    pending = args;
    const now = Date.now();
    if (now - last >= ms) { last = now; fn(...pending); }
    else if (!timer) timer = setTimeout(() => { timer = null; last = Date.now(); fn(...pending); }, ms - (now - last));
  };
}
async function audition(pid, name) {
  const r = await api("/api/audition", "POST", { preset: pid });
  if (r && r.ok) toast(`Playing your test line as ${name} — headphones only`, "", 3500);
}
function buzz(ms = 12) { try { if (navigator.vibrate) navigator.vibrate(ms); } catch {} }
const presetOf = id => state.presets.find(p => p.id === id);
const soundOf = id => state.sounds.find(s => s.id === id);
/* a colour token as a canvas can use it: the browser works out the var()s and
   the colour arithmetic on a real element */
function cssColor(node, name) {
  const p = document.createElement("i");
  p.style.cssText = `display:none;color:var(${name})`;
  node.appendChild(p);
  const c = getComputedStyle(p).color;
  p.remove();
  return c;
}
/* Replace an icon: the old one blurs and fades out on top while the new one fades in.
   Unchanged markup is left alone, so a state push every second costs nothing. */
function swapIcon(node, html) {
  if (node.dataset.icon === html) return;
  const first = node.dataset.icon === undefined;
  node.dataset.icon = html;
  if (first || matchMedia("(prefers-reduced-motion: reduce)").matches) { node.innerHTML = html; return; }
  const out = document.createElement("span");
  out.className = "icon-out";
  while (node.firstChild) out.appendChild(node.firstChild);
  node.innerHTML = html;
  if (node.firstElementChild) node.firstElementChild.classList.add("icon-in");
  node.appendChild(out);
  out.addEventListener("animationend", () => out.remove(), { once: true });
  setTimeout(() => out.remove(), 300);    // no animationend in a hidden window
}

/* Inside Hellrider's own window (app/shell) the frame is Windows' own; all the
   page does differently is behave like an application, not a document. */
if (window.hellriderShell) document.body.classList.add("app-window");

/* ---------------------------------------------------------------- websocket */

let ws = null, wsRetry = 1000, wsTimer = null, lastFrameT = 0;
function connectWS() {
  if (wsTimer) { clearTimeout(wsTimer); wsTimer = null; }
  if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
  const at = PHONE ? PHONE.address() : `ws://${location.host}/ws`;
  if (!at) { wsTimer = setTimeout(connectWS, 300); return; }      // a phone that is not in yet
  ws = new WebSocket(at);
  ws.onopen = () => { wsRetry = 1000; state.wsOk = true; lastFrameT = performance.now(); document.body.classList.remove("offline"); $("#offline").classList.add("hidden"); sendVisibility(); loadLists(); if (document.body.dataset.app === "mixer") ws.send(JSON.stringify({ mixer: true })); };
  ws.onmessage = ev => {
    lastFrameT = performance.now();
    const m = JSON.parse(ev.data);
    if (m.t === "state") onState(m.data);
    else if (m.t === "meters") onMeters(m);
    else if (m.t === "error") toast(m.message, "error", 9000);
    else if (m.t === "warning") toast(m.message, "warning", 8000);
    else if (m.t === "info") toast(m.message, "", 7000);
    else if (m.t === "phone") { if (!PHONE) { toast(m.message, "warning", 30000, () => openPhones(), "Show"); if (!$("#settings").classList.contains("hidden")) drawPhones(); } }
    else if (m.t === "music") onMusic(m.data);
    else if (m.t === "mixer") onMixer(m.data);
  };
  ws.onclose = () => {
    if (PHONE) PHONE.again();
    else if (state.wsOk) fetch("/api/state").then(r => { if (r.status === 403) location.reload(); }, () => {});   // new keys: this page is out
    state.wsOk = false;
    document.body.classList.add("offline");
    $("#offline").classList.remove("hidden");
    wsTimer = setTimeout(connectWS, wsRetry);
    wsRetry = Math.min(wsRetry * 1.5, 5000);
  };
  ws.onerror = () => ws.close();
}
/* Phones: after Wi-Fi sleep the socket can look open while nothing arrives.
   Reconnect at once when the page comes back or the network returns, and
   treat 6 s without a frame (while visible and expecting frames) as dead. */
function reconnectNow() { wsRetry = 1000; if (ws && ws.readyState === WebSocket.OPEN) ws.close(); else connectWS(); }
window.addEventListener("online", () => { if (!state.wsOk) reconnectNow(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden && !state.wsOk) reconnectNow(); });
setInterval(() => {
  if (document.hidden || !ws || ws.readyState !== WebSocket.OPEN) return;
  if (performance.now() - lastFrameT > 6000) { lastFrameT = performance.now(); ws.close(); }
}, 2000);
function applyEdition() {
   const lite = isLite();
   document.body.classList.toggle("lite", lite);
   $$(".apptab[data-app]").forEach(b => b.classList.toggle("hidden", !appShown(b.dataset.app)));
   $("#tabs-more").classList.toggle("hidden", lite);
   document.body.classList.toggle("phone", isPhone());
   $(".apptab[data-app=music]").textContent = isPhone() ? "Player" : "Music";
   if (!appShown(document.body.dataset.app)) setAppTab(lite ? "hellrider" : "music");
   updateVoiceBar(); syncTopbarHeight();
 }

function onState(s) {
  /* the Recent row re-renders only when its SET of voices changes, so a
     voice you are cycling between never jumps around under your finger */
  const recentSet = st => JSON.stringify(((st && st.recent) || []).map(id => presetOf(id)).filter(p => p && !p.favourite).slice(0, 4).map(p => p.id).sort());
  const prevRecent = state.engine ? recentSet(state.engine) : null;
  const hadEdition = state.engine && state.engine.edition;
  state.engine = s;
  if (hadEdition !== s.edition) applyEdition();
  deckLook(s.settings.deck);
  if (prevRecent !== null && prevRecent !== recentSet(s) && s.content_rev === state.contentRev) renderVoices();
  if (s.content_rev !== state.contentRev) { state.contentRev = s.content_rev; loadLists(); }
  updateTop();
  updateActiveMarks();
  renderMusic();
  gxOnState(s.goxlr);
  if (document.body.dataset.app === "mixer") renderFaders();
  onUpdateState(s.update);
  if (document.body.dataset.app === "session") renderRoutineLog();
  if (!$("#diag").classList.contains("hidden")) renderDiag();
}

/* ---------------------------------------------------------------- top bar */

function syncTopbarHeight() {
  document.documentElement.style.setProperty("--tb-h", `${$("#topbar").offsetHeight + 2}px`);
}

function updateHears(s) {
  const chip = $("#hears"), main = $("#hears-text"), sub = $("#hears-sub");
  const p = presetOf(s.active_preset);
  const name = p ? p.name : (s.active_preset || "No filter");
  chip.classList.remove("live", "caution");
  sub.classList.add("hidden");
  if (!s.bypass && s.preview.on && s.preview.mode === "private") {
    main.textContent = "No filter";
    sub.textContent = `only you hear ${name} (private preview)`;
    sub.classList.remove("hidden");
    chip.classList.add("caution");
    chip.dataset.color = "steel";
    return;
  }
  if (s.bypass) {
    if (main.textContent !== "No filter") { main.textContent = "No filter"; main.classList.remove("swap"); void main.offsetWidth; main.classList.add("swap"); }
    chip.dataset.color = "steel";
    if (s.fading) { sub.textContent = "voice fading out"; sub.classList.remove("hidden"); }
    return;
  }
  if (main.textContent !== name) { main.textContent = name; main.classList.remove("swap"); void main.offsetWidth; main.classList.add("swap"); }
  chip.dataset.color = p ? p.color : "steel";
  chip.classList.add("live");
  if (s.fading) { sub.textContent = "crossfading"; sub.classList.remove("hidden"); }
}

/* What the user listens on, and how loud (app/listen.py). */
const pushOut = throttle(v => api("/api/output", "PUT", { volume: v }), 80);
let outSent = 0;
function updateOutput(o) {
  const box = $("#output"), r = $("#out-vol"), b = $("#out-mute");
  box.classList.toggle("hidden", !o);
  if (!o) return;
  box.classList.toggle("muted", !!o.muted);
  $("#out-name").textContent = o.name.split(" (")[0]; $("#out-name").title = o.name;
  swapIcon(b, o.muted ? UI.volOff : UI.vol); b.title = o.muted ? "Hear it again" : "Mute what you hear";
  if (document.activeElement === r && Date.now() - outSent < 1200) return;       // the hand is ahead of the news
  r.value = o.volume; showOut(o.volume);
}
function showOut(v) { $("#out-v").textContent = `${v} %`; $("#out-vol").style.setProperty("--fill", `${v}%`); }

/* the connections: GoXLR, music, bot */
function updateLinks() {
  const s = state.engine; if (!s) return;
  const svc = (name, st, title) => { const it = document.querySelector(`#health .h-item[data-svc="${name}"]`); if (!it) return; it.classList.remove("ok", "warn", "bad"); if (st) it.classList.add(st); it.title = title; };
  const gxs = s.goxlr || {}; svc("goxlr", gxs.connected ? "ok" : "warn", gxs.connected ? `GoXLR${gxs.native ? "" : " Utility"} connected ` : gxs.error || "GoXLR not connected");
  const md = music.data || {}; svc("ytm", md.connected ? "ok" : music.data ? "warn" : "", md.connected ? "YouTube Music connected" : "YouTube Music not connected");
  const bt = md.bot || {}; svc("bot", bt.status === "joined" ? "ok" : bt.status === "online" ? "warn" : bt.status === "error" ? "bad" : "", bt.status === "joined" ? `bot in ${bt.joined.channel}` : `bot ${bt.status || "off"}`);
}

function updateTop() {
  const s = state.engine;
  if (!s) return;
  updateVoiceBar();
  updateOutput(s.output);
  const dot = $("#statusdot");
  dot.className = "dot " + (s.status === "running" ? "dot-green" : s.status === "error" ? "dot-red" : "dot-amber");
  dot.title = `Engine: ${s.status.replace("_", " ")} — tap for diagnostics`;

  $("#bypass").classList.toggle("on", s.bypass);
  $("#bypass-sub").textContent = s.bypass ? "live — your own voice" : "tap for your own voice";
  $("#morph").classList.toggle("on", !!s.morph);
  $("#morph").title = s.morph
    ? `MORPH on: every switch takes ${s.settings.morph_ms} ms  (M)`
    : "MORPH: every switch uses the long crossfade  (M)";
  $("#preview").classList.toggle("on", s.preview.on);
  $("#preview").title = s.preview.on ? `Preview ON (${s.preview.mode}) — tap to stop monitoring  (P)` : "Hear yourself in the headphones  (P)";
  updateHears(s);
  updateLinks();
  for (const [role, info] of Object.entries(s.devices || {})) {
    const it = document.querySelector(`#health .h-item[data-role="${role}"]`); if (!it) continue;
    it.classList.remove("ok", "warn", "bad");
    it.classList.add(info.state === "ok" ? "ok" : (info.state === "failed" || info.state === "error") ? "bad" : "warn");
    it.title = `${role}: ${info.name || "—"} · ${info.state}`;
  }

  if (s.latency) {
    const ms = Math.round(s.latency.current);
    const lat = $("#latency");
    $("#latency-ms").textContent = ms;
    lat.classList.toggle("good", ms <= 60);
    lat.classList.toggle("slow", ms > 120);
    lat.title = `Delay this app adds, microphone to Discord: ~${ms} ms` +
      ` (dry ${Math.round(s.latency.dry)}, headphones ${Math.round(s.latency.monitor)}).` +
      ` Discord adds its own 40–80 ms on top.`;
  }
  $("#mode-hint").textContent = mode.get() === "hold" ? "hold to speak" : "tap to switch";
  $("#count-voices").textContent = state.presets.length || "";
  $("#count-sounds").textContent = state.sounds.length || "";
  $("#count-scenes").textContent = state.scenes.length || "";
  if (s.recovered_files && s.recovered_files.length && !state._warnedRecovered) {
    state._warnedRecovered = true;
    toast(`A settings file was corrupted and reset: ${s.recovered_files.join(", ")}`, "warning", 10000);
  }
  syncTopbarHeight();
}

/* ---------------------------------------------------------------- meters */

function dbPos(v) {
  const db = 20 * Math.log10(Math.max(v, 1e-6));
  const pts = [[-60, 0], [-30, .32], [-12, .68], [0, 1]];
  if (db <= -60) return 0;
  for (let i = 1; i < pts.length; i++) {
    if (db <= pts[i][0]) { const [d0, p0] = pts[i - 1], [d1, p1] = pts[i]; return p0 + (p1 - p0) * (db - d0) / (d1 - d0); }
  }
  return 1;
}
/* Meter drawing is coalesced into one requestAnimationFrame per screen
   refresh: the socket delivers 20 frames a second, and a hidden tab paints
   nothing at all (rAF is paused there), so a forgotten tab costs nothing.
   No save/clip/restore per frame either — the canvas element's own
   border-radius does the rounding. Firefox grew by gigabytes over a long
   session when the meters were repainted with a clip path 20 times a second
   in every open tab. */
const meters = { frame: null, raf: 0, ctx: new Map(), last: new Map() };
function meterCtx(id) {
  let m = meters.ctx.get(id);
  if (!m) {
    const c = document.getElementById(id), ctx = c.getContext("2d");
    const g = ctx.createLinearGradient(0, 0, c.width, 0);
    const root = document.body, safe = cssColor(root, "--p-safe"), peak = cssColor(root, "--p-peak");
    g.addColorStop(0, safe); g.addColorStop(.6, safe); g.addColorStop(.8, cssColor(root, "--p-vuw")); g.addColorStop(.96, peak);
    m = { c, ctx, grad: g, peak, mark: cssColor(root, "--p-text"), hold: 0, holdT: 0 };
    meters.ctx.set(id, m);
  }
  return m;
}
function drawMeter(id, rms, peak, clip) {
  const m = meterCtx(id), { c, ctx } = m, W = c.width, H = c.height;
  const now = performance.now(), pp = dbPos(peak), pr = dbPos(rms);
  if (pp >= m.hold) { m.hold = pp; m.holdT = now; }
  else if (now - m.holdT > 700) m.hold = Math.max(0, m.hold - 0.012);
  const key = `${pr.toFixed(3)}|${pp.toFixed(3)}|${m.hold.toFixed(3)}|${clip ? 1 : 0}`;
  if (meters.last.get(id) === key) return;         // idle: nothing to repaint
  meters.last.set(id, key);
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = m.grad; ctx.fillRect(0, 0, W * pr, H);
  ctx.fillStyle = m.mark;
  ctx.globalAlpha = .92; ctx.fillRect(Math.min(W - 2, W * pp), 0, 2, H);
  ctx.globalAlpha = .4; ctx.fillRect(Math.min(W - 2, W * m.hold), 0, 2, H);
  ctx.globalAlpha = .14;
  for (const d of [-30, -12, -3]) ctx.fillRect(W * dbPos(Math.pow(10, d / 20)), 0, 1, H);
  ctx.globalAlpha = 1;
  if (clip) { ctx.fillStyle = m.peak; ctx.fillRect(W - 7, 0, 7, H); }
}
function paintMeters() {
  meters.raf = 0;
  const m = meters.frame; if (!m) return;
  drawMeter("meter-in", m.input.rms, m.input.peak, m.input.clip);
  drawMeter("meter-out", m.broadcast.rms, m.broadcast.peak, m.broadcast.clip);
  if (m.health) {
    const h = m.health, under = $("#h-under");
    if (under) {
      const prev = meters.underrunsAt; meters.underrunsAt = meters.underrunsAt || [];
      $("#h-under-n").textContent = h.underruns;
      // amber while underruns are still arriving (changed within the last 10 s), red if corrections pile up
      if (meters.lastUnder !== h.underruns) { meters.lastUnder = h.underruns; meters.lastUnderT = performance.now(); }
      const recent = meters.lastUnderT && performance.now() - meters.lastUnderT < 10000 && h.underruns > 0;
      under.classList.remove("ok", "warn", "bad");
      under.classList.add(h.corrections > 10 ? "bad" : recent ? "warn" : "ok");
      under.title = `${h.underruns} underruns since start · ${h.overflows} input overflows · ${h.corrections} drift corrections in the last minute`;
    }
  }
  if (m.music && music.el) music.el.duck.classList.toggle("on", m.music.duck_db < -1);
  if (m.gate) {
    const lamp = $("#gate-lamp");
    lamp.classList.toggle("hidden", !m.gate.enabled);
    lamp.classList.toggle("open", m.gate.open);
    lamp.title = m.gate.enabled ? `Noise gate ${m.gate.open ? "open" : "closed"} · mic ${m.gate.level_db} dB, threshold ${m.gate.threshold_db} dB` : "";
    const ui = meters.gateUI;
    if (ui && ui.lamp.isConnected) {
      ui.lamp.classList.toggle("open", m.gate.enabled && m.gate.open);
      ui.txt.textContent = m.gate.enabled ? `mic ${m.gate.level_db} dB · gate ${m.gate.open ? "open" : "closed"} (${m.gate.gain_db} dB)` : `mic ${m.gate.level_db} dB · gate off`;
    }
  }
  /* the active voice row "speaks": a thin level bar follows the output */
  const ap = state.engine && !state.engine.bypass ? state.engine.active_preset : null;
  if (meters.lvlRows && meters.lvlPid !== ap) { for (const r of meters.lvlRows) r.lvl.style.width = "0%"; meters.lvlRows = null; }
  if (ap) {
    if (!meters.lvlRows || meters.lvlPid !== ap) { meters.lvlRows = voiceEls.get(ap) || []; meters.lvlPid = ap; }
    const w = `${Math.round(100 * dbPos(m.broadcast.rms))}%`;
    for (const r of meters.lvlRows) if (r.lvl.isConnected) r.lvl.style.width = w;
  }
  updateDock(m.voices || []);
  const bySound = new Map();
  for (const v of m.voices || []) {
    const cur = bySound.get(v.sound_id) || { n: 0, pos: 0 };
    cur.n += 1; cur.pos = Math.max(cur.pos, v.pos); bySound.set(v.sound_id, cur);
  }
  for (const [sid, list] of soundEls) {
    const info = bySound.get(sid), meta = soundOf(sid);
    for (const refs of list) {
      refs.row.classList.toggle("playing", !!info);
      if (info && meta && meta.duration > 0) {
        refs.progress.style.width = `${Math.min(100, 100 * info.pos / meta.duration)}%`;
        refs.badge.textContent = info.n > 1 ? `×${info.n}` : "playing";
        refs.badge.classList.remove("hidden");
      } else { refs.progress.style.width = "0%"; refs.badge.classList.add("hidden"); }
    }
  }
}
/* ---- now-playing dock: one row per playing sound, driven by meter frames */
const dock = { rows: new Map() };
const fmtT = sec => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
function dockRow(v, meta) {
  const row = el("div", "np-row"); row.dataset.color = (meta && meta.color) || "ember";
  const capEl = el("span", "np-cap"); capEl.innerHTML = icon((meta && meta.icon) || "play");
  const body = el("div", "np-body");
  const top = el("div", "np-top");
  const name = el("span", "np-name", meta ? meta.name : v.sound_id);
  const time = el("span", "np-time num", "");
  top.append(name, time);
  const bar = el("div", "np-bar"); const fill = el("div", "np-fill"); bar.appendChild(fill);
  body.append(top, bar);
  const tools = el("div", "np-tools");
  const vol = document.createElement("input"); vol.type = "range"; vol.min = -24; vol.max = 12; vol.step = 1; vol.value = v.gain_db ?? 0;
  vol.className = "np-vol"; vol.title = "Volume of this copy"; vol.setAttribute("aria-label", "Volume");
  const pushVol = throttle(val => api(`/api/voice/${v.voice_id}`, "PUT", { gain_db: val }), 60);
  const volFill = () => vol.style.setProperty("--fill", `${(Number(vol.value) + 24) / 36 * 100}%`); volFill();
  vol.addEventListener("input", () => { volFill(); pushVol(Number(vol.value)); });
  const loop = iconBtn("loop" + (v.loop ? " on" : ""), UI.loop, "Loop this copy", () => { const on = !loop.classList.contains("on"); loop.classList.toggle("on", on); api(`/api/voice/${v.voice_id}`, "PUT", { loop: on }); });
  const fadeMs = meta && meta.fade_out_ms ? meta.fade_out_ms : 0;
  const stop = iconBtn("npstop", UI.stopSq, fadeMs ? `Stop (fade ${(fadeMs / 1000).toFixed(1)} s)` : "Stop", () => api(`/api/voice/${v.voice_id}/stop`, "POST", {}));
  const kill = iconBtn("npkill", UI.cross, "Stop now", () => api(`/api/voice/${v.voice_id}/stop`, "POST", { fade: 0 }));
  tools.append(vol, loop, stop, kill);
  row.append(capEl, body, tools);
  return { row, time, fill, loop, meta };
}
function updateDock(voices) {
  const box = $("#nowplaying"); if (!box) return;
  const seen = new Set();
  for (const v of voices) {
    if (v.sound_id === "__testtone__" || v.sound_id === "__audition__") continue;
    seen.add(v.voice_id);
    let r = dock.rows.get(v.voice_id);
    if (!r) { r = dockRow(v, soundOf(v.sound_id)); dock.rows.set(v.voice_id, r); box.appendChild(r.row); }
    const dur = r.meta && r.meta.duration > 0 ? r.meta.duration : 0;
    r.time.textContent = dur ? `${fmtT(v.pos)} / ${fmtT(dur)}` : fmtT(v.pos);
    r.fill.style.width = dur ? `${Math.min(100, 100 * v.pos / dur)}%` : "0%";
    r.row.classList.toggle("fading", !!v.fading);
    r.loop.classList.toggle("on", !!v.loop);
  }
  for (const [vid, r] of dock.rows) if (!seen.has(vid)) { r.row.remove(); dock.rows.delete(vid); }
  box.classList.toggle("hidden", dock.rows.size === 0);
}

function onMeters(m) {
  meters.frame = m;                                 // keep only the newest frame
  if (!meters.raf && !document.hidden) meters.raf = requestAnimationFrame(paintMeters);
}
/* A hidden tab asks the server to stop the 20 Hz meter stream altogether. */
function sendVisibility() {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ meters: !document.hidden }));
  if (!document.hidden && meters.frame && !meters.raf) meters.raf = requestAnimationFrame(paintMeters);
}
document.addEventListener("visibilitychange", sendVisibility);

/* ---------------------------------------------------------------- lists */

const voiceEls = new Map(), soundEls = new Map(), sceneEls = new Map();

async function loadLists() {
  const [pr, sr, sc] = await Promise.all([api("/api/presets"), api("/api/sounds"), api("/api/scenes")]);
  if (pr) { state.presets = pr.presets; state.groups = pr.groups || []; }
  if (sr) { state.sounds = sr.sounds; state.categories = sr.categories; }
  if (sc) state.scenes = sc.scenes;
  renderVoices(); renderSounds(); renderScenes();
  updateTop(); updateActiveMarks();
}
function updateActiveMarks() {
  const s = state.engine;
  if (!s) return;
  for (const [pid, list] of voiceEls) {
    const on = !s.bypass && s.active_preset === pid;
    for (const refs of list) refs.row.classList.toggle("active", on);
  }
}
function register(map, id, refs) { if (!map.has(id)) map.set(id, []); map.get(id).push(refs); }

function groupHead(title, { fav = false, onRename = null } = {}) {
  const head = el("div", "group-head" + (fav ? " fav" : ""));
  const key = (fav ? "fav:" : "g:") + title;
  if (state.editingGroup === key && onRename) {
    const wrap = el("div", "group-rename");
    const input = document.createElement("input");
    input.type = "text"; input.value = title; input.maxLength = 32;
    const commit = async () => { const v = input.value.trim(); state.editingGroup = null; if (v && v !== title) await onRename(v); else loadLists(); };
    input.addEventListener("keydown", e => { if (e.key === "Enter") commit(); if (e.key === "Escape") { state.editingGroup = null; loadLists(); } });
    const ok = el("button", "mini-pill primary", "Rename"); ok.onclick = commit;
    wrap.append(input, ok); head.appendChild(wrap);
    setTimeout(() => { input.focus(); input.select(); }, 0);
    return head;
  }
  head.appendChild(el("span", "group-title", title));
  if (onRename) {
    const pen = el("button", "ghost-btn"); pen.innerHTML = UI.pencil;
    pen.title = `Rename “${title}”`; pen.setAttribute("aria-label", `Rename ${title}`);
    pen.onclick = () => { state.editingGroup = key; renderVoices(); renderSounds(); };
    head.appendChild(pen);
  }
  head.appendChild(el("span", "rule"));
  return head;
}

/* drag reorder (desktop, toggle mode only — hold mode owns the pointer) */
function attachDrag(item, kind, id, groupOf) {
  if (!finePointer() || mode.get() === "hold") return;
  /* Draggable only while the pointer is down on the row itself. A permanently
     draggable item swallows every slider inside it (intensity, editors, the
     dock): the browser starts dragging the whole row instead of the thumb. */
  const armed = e => e.target.closest(".item-row") && !e.target.closest("input, select, textarea, .icon-btn, .intensity, .wave-box, .editor, .lvl");
  item.addEventListener("pointerdown", e => { item.draggable = !!armed(e); });
  const disarm = () => { item.draggable = false; };
  item.addEventListener("pointerup", disarm); item.addEventListener("pointercancel", disarm);
  item.addEventListener("dragstart", e => {
    if (!item.draggable) { e.preventDefault(); return; }
    state.drag = { kind, id };
    item.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", id);
  });
  item.addEventListener("dragend", () => { item.classList.remove("dragging"); $$(".drop-before").forEach(x => x.classList.remove("drop-before")); state.drag = null; item.draggable = false; });
  item.addEventListener("dragover", e => {
    if (!state.drag || state.drag.kind !== kind || state.drag.id === id) return;
    e.preventDefault();
    item.classList.add("drop-before");
  });
  item.addEventListener("dragleave", () => item.classList.remove("drop-before"));
  item.addEventListener("drop", async e => {
    e.preventDefault();
    item.classList.remove("drop-before");
    if (!state.drag || state.drag.kind !== kind || state.drag.id === id) return;
    const src = state.drag.id;
    const base = kind === "voice" ? `/api/presets/${src}` : kind === "sound" ? `/api/sounds/${src}` : `/api/scenes/${src}`;
    const g = groupOf && groupOf();
    if (kind === "voice" && g !== undefined) await api(base, "PUT", { group: g });
    if (kind === "sound" && g !== undefined) await api(base, "PUT", { category: g });
    await api(`${base}/move`, "POST", { before: id });
  });
}

/* ------------------------------------------------ voices */

function renderVoices() {
  const list = $("#voice-list");
  list.textContent = "";
  voiceEls.clear(); meters.lvlRows = null;
  const favs = state.presets.filter(p => p.favourite);
  if (favs.length) {
    list.appendChild(groupHead("Favourites", { fav: true }));
    favs.forEach((p, i) => list.appendChild(makeVoiceItem(p, i + 1)));
  }
  /* recently used, non-favourite voices — NPCs recur within a session */
  const recentIds = (state.engine && state.engine.recent) || [];
  const recent = recentIds.map(id => presetOf(id)).filter(p => p && !p.favourite).slice(0, 4);
  if (recent.length) {
    list.appendChild(groupHead("Recent", { fav: true }));
    recent.forEach(p => list.appendChild(makeVoiceItem(p)));
  }
  const gidOf = p => p.group_id || p.group || "Custom";
  const groups = [];
  for (const p of state.presets) { const g = gidOf(p); if (!groups.includes(g)) groups.push(g); }
  for (const gid of groups) {
    const members = state.presets.filter(p => gidOf(p) === gid);
    list.appendChild(groupHead(members[0].group || gid, {
      onRename: async v => { await api("/api/presets/group-rename", "POST", { from: gid, to: v }); toast(`Group renamed to “${v}”`); },
    }));
    members.forEach(p => list.appendChild(makeVoiceItem(p)));
  }
  if (state.openVoice) { const l = voiceEls.get(state.openVoice); if (l) openEditor(l[0], "voice"); }
}

function makeVoiceItem(p, hotkey) {
  const item = el("div", "item");
  item.dataset.color = p.color || "azure";
  const row = el("div", "item-row");
  row.setAttribute("role", "button"); row.tabIndex = 0;
  row.classList.toggle("vivid", !!p.favourite);
  if (hotkey && hotkey <= 9) row.title = `Press ${hotkey}`;

  const cap = el("span", "item-cap"); cap.innerHTML = icon(p.icon); cap.setAttribute("aria-hidden", "true");
  const label = el("div", "item-label");
  const line = el("div", "item-line");
  line.appendChild(el("span", "item-name", p.name));
  if (p.modified) line.appendChild(el("span", "chip mod", "edited"));
  if (p.custom) line.appendChild(el("span", "chip", "custom"));
  if (p.fade_ms != null) line.appendChild(el("span", "chip", `${p.fade_ms} ms`));
  label.appendChild(line);

  if (p.has_spectral) {
    const strip = el("div", "intensity");
    strip.appendChild(el("span", "ilabel", "INTENSITY"));
    const rng = document.createElement("input");
    rng.type = "range"; rng.min = 0; rng.max = 150; rng.step = 5; rng.value = Math.round((p.intensity ?? 1) * 100);
    rng.setAttribute("aria-label", `${p.name} intensity`);
    const val = el("span", "ival", `${rng.value}%`);
    const fill = () => rng.style.setProperty("--fill", `${rng.value / 1.5}%`);
    fill();
    const push = throttle(v => api(`/api/presets/${p.id}`, "PUT", { intensity: v }), 40);
    rng.addEventListener("input", () => { val.textContent = `${rng.value}%`; fill(); push(rng.value / 100); });
    rng.addEventListener("change", () => api(`/api/presets/${p.id}`, "PUT", { intensity: rng.value / 100, commit: true }));
    ["pointerdown", "click", "keydown"].forEach(ev => rng.addEventListener(ev, e => e.stopPropagation()));
    strip.append(rng, val);
    label.appendChild(strip);
  }

  const actions = el("div", "item-actions");
  actions.appendChild(iconBtn("ear", UI.ear, `Hear your test line as ${p.name} (headphones only)`, () => audition(p.id, p.name)));
  actions.appendChild(iconBtn("star" + (p.favourite ? " on" : ""), UI.star(p.favourite),
    p.favourite ? "Remove from favourites" : "Mark as a standout voice",
    () => api(`/api/presets/${p.id}`, "PUT", { favourite: !p.favourite })));
  actions.appendChild(iconBtn("chev", UI.chev, "Edit this voice", () => toggleEditor(refs, "voice")));
  const lvl = el("div", "lvl"); lvl.setAttribute("aria-hidden", "true");
  row.append(cap, label, actions, lvl);
  item.appendChild(row);

  const refs = { item, row, lvl, data: p, editor: null, kind: "voice" };
  attachActivation(row, {
    isActive: () => state.engine && !state.engine.bypass && state.engine.active_preset === p.id,
    activate: () => api(`/api/preset/${p.id}/activate`, "POST"),
    deactivate: () => api(`/api/preset/${p.id}/deactivate`, "POST"),
  });
  attachDrag(item, "voice", p.id, () => p.group_id);
  register(voiceEls, p.id, refs);
  return item;
}

function attachActivation(row, h) {
  let held = false, suppressClick = false;
  row.addEventListener("pointerdown", e => {
    if (mode.get() !== "hold") return;
    if (e.target.closest(".icon-btn, input")) return;
    held = true; suppressClick = true;
    row.classList.add("held");
    try { row.setPointerCapture(e.pointerId); } catch {}
    buzz(14); h.activate();
  });
  const release = () => { if (!held) return; held = false; row.classList.remove("held"); buzz(8); h.deactivate(); };
  row.addEventListener("pointerup", release);
  row.addEventListener("pointercancel", release);
  row.addEventListener("click", e => {
    if (e.target.closest(".icon-btn, input")) return;
    if (suppressClick) { suppressClick = false; return; }
    if (mode.get() === "hold") return;
    buzz(12);
    if (h.isActive()) h.deactivate(); else h.activate();
  });
  row.addEventListener("keydown", e => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault(); e.stopPropagation();
    if (h.isActive()) h.deactivate(); else h.activate();
  });
  row.addEventListener("contextmenu", e => { if (mode.get() === "hold") e.preventDefault(); });
}

/* ------------------------------------------------ sounds */

function drawWave(canvas, peaks, color, alpha = 1) {
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height, n = peaks.length;
  ctx.clearRect(0, 0, W, H);
  ctx.globalAlpha = alpha;
  ctx.fillStyle = color;
  const bw = W / n;
  for (let i = 0; i < n; i++) {
    const h = Math.max(1, peaks[i] * H * 0.95);
    ctx.fillRect(i * bw, (H - h) / 2, Math.max(1, bw - 0.6), h);
  }
  ctx.globalAlpha = 1;
}

function renderSounds() {
  const list = $("#sound-list");
  list.textContent = "";
  soundEls.clear();
  if (!state.sounds.length) {
    const note = el("div", "empty-note");
    note.innerHTML = "No sounds yet.<br>Drop <b>wav · flac · ogg · mp3</b> anywhere on this page, or use <b>Add sounds</b>.<br>Clips are trimmed and loudness-matched on the way in.";
    list.appendChild(note);
    return;
  }
  const favs = state.sounds.filter(s => s.favourite);
  if (favs.length) {
    list.appendChild(groupHead("Favourites", { fav: true }));
    favs.forEach(s => list.appendChild(makeSoundItem(s)));
  }
  const cats = [...new Set(state.sounds.map(s => s.category || ""))].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b));
  for (const c of cats) {
    list.appendChild(groupHead(c || "Unsorted", {
      onRename: c ? async v => { const r = await api("/api/sounds/category-rename", "POST", { from: c, to: v }); if (r && r.ok) toast(`Moved ${r.moved} clip${r.moved === 1 ? "" : "s"} to “${v}”`); } : null,
    }));
    state.sounds.filter(s => (s.category || "") === c).forEach(s => list.appendChild(makeSoundItem(s)));
  }
  if (state.openSound) { const l = soundEls.get(state.openSound); if (l) openEditor(l[0], "sound"); }
}

function makeSoundItem(m) {
  const item = el("div", "item");
  item.dataset.color = m.color || "ember";
  const row = el("div", "item-row");
  row.setAttribute("role", "button"); row.tabIndex = 0;
  row.classList.toggle("vivid", !!m.favourite);

  const cap = el("span", "item-cap"); cap.innerHTML = icon(m.icon || "play"); cap.setAttribute("aria-hidden", "true");
  const label = el("div", "item-label");
  const line = el("div", "item-line");
  line.appendChild(el("span", "item-name", m.name));
  const badge = el("span", "chip hidden", "playing");
  line.appendChild(badge);
  line.appendChild(el("span", "chip dur", `${m.duration.toFixed(1)}s`));
  const wave = document.createElement("canvas");
  wave.className = "wave"; wave.width = 192; wave.height = 52;
  wave.title = "Click to play from here";
  const waveBox = el("span", "wave-box"); const cursor = el("span", "wave-cursor hidden"); const tip = el("span", "wave-tip hidden");
  waveBox.append(wave, cursor, tip);
  const fracOf = e => { const r = wave.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)); };
  waveBox.addEventListener("pointermove", e => { const f = fracOf(e); cursor.style.left = `${f * 100}%`; tip.style.left = `${f * 100}%`; tip.textContent = `${(f * m.duration).toFixed(1)}s`; cursor.classList.remove("hidden"); tip.classList.remove("hidden"); });
  waveBox.addEventListener("pointerleave", () => { cursor.classList.add("hidden"); tip.classList.add("hidden"); });
  ["pointerdown", "pointerup", "click", "contextmenu"].forEach(ev => waveBox.addEventListener(ev, e => { e.stopPropagation(); if (ev === "click") { api(`/api/sound/${m.id}/play`, "POST", { start: fracOf(e) * m.duration }); buzz(); } }));
  line.appendChild(waveBox);
  label.appendChild(line);

  const actions = el("div", "item-actions");
  actions.appendChild(iconBtn("star" + (m.favourite ? " on" : ""), UI.star(m.favourite),
    m.favourite ? "Remove from favourites" : "Add to favourites",
    () => api(`/api/sounds/${m.id}`, "PUT", { favourite: !m.favourite })));
  actions.appendChild(iconBtn("chev", UI.chev, "Edit this clip", () => toggleEditor(refs, "sound")));
  const progress = el("div", "progress");
  row.append(cap, label, actions, progress);
  item.appendChild(row);
  wave.repaint = () => drawWave(wave, m.peaks || [], cssColor(item, "--wave"), m.favourite ? 0.9 : 0.7);
  setTimeout(wave.repaint, 0);

  const refs = { item, row, progress, badge, data: m, editor: null, kind: "sound" };
  let heldVid = null, suppressClick = false;
  row.addEventListener("pointerdown", async e => {
    if (mode.get() !== "hold") return;
    if (e.target.closest(".icon-btn")) return;
    suppressClick = true; row.classList.add("held");
    try { row.setPointerCapture(e.pointerId); } catch {}
    buzz(14);
    const r = await api(`/api/sound/${m.id}/play`, "POST");
    heldVid = r && r.voice_id;
  });
  const release = () => { row.classList.remove("held"); if (heldVid != null) { api(`/api/voice/${heldVid}/stop`, "POST"); heldVid = null; buzz(8); } };
  row.addEventListener("pointerup", release);
  row.addEventListener("pointercancel", release);
  const fire = () => { buzz(12); api(`/api/sound/${m.id}/play`, "POST"); };
  row.addEventListener("click", e => {
    if (e.target.closest(".icon-btn")) return;
    if (suppressClick) { suppressClick = false; return; }
    if (mode.get() === "hold") return;
    fire();
  });
  row.addEventListener("keydown", e => { if (e.key !== "Enter" && e.key !== " ") return; e.preventDefault(); e.stopPropagation(); fire(); });
  row.addEventListener("contextmenu", e => { if (mode.get() === "hold") e.preventDefault(); });
  attachDrag(item, "sound", m.id, () => m.category || "");
  register(soundEls, m.id, refs);
  return item;
}

/* ------------------------------------------------ scenes */

function renderScenes() {
  const list = $("#scene-list");
  list.textContent = "";
  sceneEls.clear();
  if (!state.scenes.length) {
    const note = el("div", "empty-note");
    note.innerHTML = "A scene is one tap: a voice <b>and</b> its sounds.<br>“Dragon lair” = Dragon voice + roar.<br>Press <b>New</b> to make one.";
    list.appendChild(note);
    return;
  }
  state.scenes.forEach(sc => list.appendChild(makeSceneItem(sc)));
  if (state.openScene) { const l = sceneEls.get(state.openScene); if (l) openEditor(l[0], "scene"); }
}

function makeSceneItem(sc) {
  const item = el("div", "item");
  item.dataset.color = sc.color || "magenta";
  const row = el("div", "item-row scene-row vivid");
  row.setAttribute("role", "button"); row.tabIndex = 0;
  const cap = el("span", "item-cap"); cap.innerHTML = icon(sc.icon || "bolt"); cap.setAttribute("aria-hidden", "true");
  const label = el("div", "item-label");
  const line = el("div", "item-line"); line.appendChild(el("span", "item-name", sc.name));
  label.appendChild(line);
  const p = sc.preset ? presetOf(sc.preset) : null;
  const parts = [sc.preset === null ? "No filter" : (p ? p.name : "(missing voice)")];
  if (sc.sounds.length) parts.push(`${sc.sounds.length} sound${sc.sounds.length > 1 ? "s" : ""}`);
  if (sc.fade_ms != null) parts.push(`${sc.fade_ms} ms fade`);
  if (sc.playlist) parts.push(`♪ ${sc.playlist_name || "playlist"}`);
  label.appendChild(el("div", "scene-meta", parts.join(" · ")));
  const actions = el("div", "item-actions");
  actions.appendChild(iconBtn("chev", UI.chev, "Edit this scene", () => toggleEditor(refs, "scene")));
  row.append(cap, label, actions);
  item.appendChild(row);
  const refs = { item, row, data: sc, editor: null, kind: "scene" };
  const fire = () => {
    buzz(16);
    row.classList.add("active"); setTimeout(() => row.classList.remove("active"), 400);
    api(`/api/scene/${sc.id}/trigger`, "POST");
  };
  row.addEventListener("click", e => { if (e.target.closest(".icon-btn")) return; fire(); });
  row.addEventListener("keydown", e => { if (e.key !== "Enter" && e.key !== " ") return; e.preventDefault(); e.stopPropagation(); fire(); });
  attachDrag(item, "scene", sc.id, null);
  register(sceneEls, sc.id, refs);
  return item;
}

/* ---------------------------------------------------------------- editors */

const OPEN_KEY = { voice: "openVoice", sound: "openSound", scene: "openScene" };
const MAP_OF = { voice: voiceEls, sound: soundEls, scene: sceneEls };

function toggleEditor(refs, kind) {
  if (state[OPEN_KEY[kind]] === refs.data.id) closeEditor(refs, kind); else openEditor(refs, kind);
}
function openEditor(refs, kind) {
  const key = OPEN_KEY[kind], map = MAP_OF[kind], prev = state[key];
  if (prev && prev !== refs.data.id) for (const r of (map.get(prev) || [])) closeEditor(r, kind, true);
  state[key] = refs.data.id;
  refs.item.classList.add("open");
  if (!refs.editor) {
    refs.editor = kind === "voice" ? buildVoiceEditor(refs.data) : kind === "sound" ? buildSoundEditor(refs.data) : buildSceneEditor(refs.data);
    refs.item.appendChild(refs.editor);
  }
}
function closeEditor(refs, kind, silent) {
  const key = OPEN_KEY[kind];
  if (!silent && state[key] === refs.data.id) state[key] = null;
  refs.item.classList.remove("open");
  if (refs.editor) { refs.editor.remove(); refs.editor = null; }
}

function section(title, cls) { const s = el("div", "ed-section"); s.appendChild(el("div", "ed-title" + (cls ? " " + cls : ""), title)); return s; }
function field(label, control, hint) {
  const f = el("div", "field");
  const l = el("label", "", label);
  if (hint) l.appendChild(el("span", "hint", hint));
  f.append(l, control);
  return f;
}
function textInput(value, { placeholder = "", max = 40, list = null, onCommit }) {
  const input = document.createElement("input");
  input.type = "text"; input.value = value || ""; input.maxLength = max; input.placeholder = placeholder;
  if (list) input.setAttribute("list", list);
  input.onchange = () => { const v = input.value.trim(); if (v !== (value || "")) onCommit(v); };
  input.addEventListener("keydown", e => { if (e.key === "Enter") input.blur(); });
  return input;
}
function datalist(id, values) {
  let dl = document.getElementById(id);
  if (!dl) { dl = document.createElement("datalist"); dl.id = id; document.body.appendChild(dl); }
  dl.textContent = "";
  values.forEach(v => { const o = document.createElement("option"); o.value = v; dl.appendChild(o); });
  return id;
}
function colorField(current, onPick) {
  const row = el("div", "swatches");
  for (const c of COLORS) {
    const b = el("button", "swatch" + (c === current ? " on" : ""));
    b.dataset.color = c;
    b.title = c[0].toUpperCase() + c.slice(1); b.setAttribute("aria-label", `Colour: ${c}`);
    b.onclick = () => { row.querySelectorAll(".swatch").forEach(s => s.classList.remove("on")); b.classList.add("on"); onPick(c); };
    row.appendChild(b);
  }
  return field("Colour", row);
}
function iconField(current, onPick) {
  const grid = el("div", "icons");
  for (const name of Object.keys(ICON_SETS.names)) {
    const b = el("button", "icon-pick" + (name === current ? " on" : ""));
    b.innerHTML = icon(name); b.title = ICON_SETS.names[name]; b.setAttribute("aria-label", `Icon: ${ICON_SETS.names[name]}`);
    b.onclick = () => { grid.querySelectorAll(".icon-pick").forEach(x => x.classList.remove("on")); b.classList.add("on"); onPick(name); };
    grid.appendChild(b);
  }
  return field("Icon", grid);
}
function sliderRow(label, { min, max, step, value, fmt, onInput, onChange }) {
  const row = el("div", "param");
  row.appendChild(el("label", "param-label", label));
  const rng = document.createElement("input");
  rng.type = "range"; rng.min = min; rng.max = max; rng.step = step; rng.value = value;
  rng.setAttribute("aria-label", label);
  const val = el("span", "param-value", fmt(Number(value)));
  const fill = () => rng.style.setProperty("--fill", `${(rng.value - min) / (max - min) * 100}%`);
  fill();
  rng.addEventListener("input", () => { val.textContent = fmt(Number(rng.value)); fill(); onInput && onInput(Number(rng.value)); });
  rng.addEventListener("change", () => onChange && onChange(Number(rng.value)));
  row.append(rng, val);
  row.set = v => { rng.value = v; val.textContent = fmt(Number(v)); fill(); };
  return row;
}
function fadeField(current, { onSet }) {
  /* null = use the default from Settings */
  const wrap = el("div", "");
  const useDefault = current == null;
  const row = sliderRow("Crossfade", { min: 0, max: 1500, step: 10, value: current ?? (state.engine?.settings.crossfade_ms ?? 15),
    fmt: v => `${v} ms`, onChange: v => { chk.checked = false; onSet(v); } });
  const lab = el("label", "check");
  const chk = document.createElement("input"); chk.type = "checkbox"; chk.checked = useDefault;
  chk.onchange = () => { if (chk.checked) onSet(null); else onSet(Number(row.querySelector("input[type=range]").value)); };
  lab.append(chk, el("span", "", "Use the default from Settings"));
  wrap.append(row, lab);
  return wrap;
}
function askRow(placeholder, btnLabel, onConfirm) {
  const wrap = el("div", "inline-ask hidden");
  const input = document.createElement("input"); input.type = "text"; input.placeholder = placeholder; input.maxLength = 40;
  const go = el("button", "mini-pill primary", btnLabel);
  const submit = () => { const v = input.value.trim(); if (!v) { input.focus(); return; } wrap.classList.add("hidden"); input.value = ""; onConfirm(v); };
  go.onclick = submit;
  input.addEventListener("keydown", e => { if (e.key === "Enter") submit(); });
  wrap.append(input, go);
  wrap.reveal = v => { wrap.classList.remove("hidden"); input.value = v || ""; input.focus(); input.select(); };
  return wrap;
}
function confirmBtn(label, confirmLabel, onGo) {
  const b = el("button", "mini-pill danger", label);
  let armed = false, t = null;
  b.onclick = () => {
    if (!armed) { armed = true; b.textContent = confirmLabel; t = setTimeout(() => { armed = false; b.textContent = label; }, 4000); return; }
    clearTimeout(t); onGo();
  };
  return b;
}
function moveButtons(base) {
  const up = el("button", "mini-pill", "▲"); up.title = "Move up";
  const dn = el("button", "mini-pill", "▼"); dn.title = "Move down";
  up.onclick = () => api(`${base}/move`, "POST", { delta: -1 });
  dn.onclick = () => api(`${base}/move`, "POST", { delta: 1 });
  return [up, dn];
}

function fmtVal(p, v) {
  if (p.options) return v;
  const dec = p.step >= 1 ? 0 : (p.step >= 0.1 ? 1 : 2);
  if (p.unit === "Hz") return v >= 1000 ? `${(v / 1000).toFixed(2)} kHz` : `${v.toFixed(dec)} Hz`;
  return `${Number(v).toFixed(dec)}${p.unit ? " " + p.unit : ""}`;
}
const sliderToVal = (p, t) => p.curve === "log" ? p.min * Math.pow(p.max / p.min, t / 1000) : p.min + (p.max - p.min) * (t / 1000);
const valToSlider = (p, v) => p.curve === "log" ? 1000 * Math.log(v / p.min) / Math.log(p.max / p.min) : 1000 * (v - p.min) / (p.max - p.min);

function buildVoiceEditor(p) {
  const ed = el("div", "editor");
  const pid = p.id, base = `/api/presets/${pid}`;

  const ident = section("Identity");
  ident.appendChild(field("Name", textInput(p.name, { onCommit: async v => { await api(base, "PUT", { name: v }); toast(`Renamed to “${v}”`); } })));
  ident.appendChild(field("Group", textInput(p.group_id, { list: datalist("group-list", state.groups), onCommit: v => api(base, "PUT", { group: v }) }), "type a new name to create a group"));
  ident.appendChild(colorField(p.color, c => { p.color = c; for (const r of (voiceEls.get(pid) || [])) r.item.dataset.color = c; api(base, "PUT", { color: c }); }));
  ident.appendChild(iconField(p.icon, i => { for (const r of (voiceEls.get(pid) || [])) swapIcon(r.row.querySelector(".item-cap"), icon(i)); api(base, "PUT", { icon: i }); }));
  ed.appendChild(ident);

  const perf = section("Performance");
  if (p.has_spectral) {
    const push = throttle(v => api(base, "PUT", { intensity: v }), 40);
    perf.appendChild(sliderRow("Intensity", { min: 0, max: 150, step: 5, value: Math.round((p.intensity ?? 1) * 100), fmt: v => `${v}%`,
      onInput: v => push(v / 100), onChange: v => api(base, "PUT", { intensity: v / 100, commit: true }) }));
    perf.appendChild(el("div", "set-note", "How much of the character: scales pitch and formant together. 0% is you, 100% is the voice as designed."));
  } else {
    perf.appendChild(el("div", "set-note", "This voice has no pitch stage, so it has no intensity control."));
  }
  perf.appendChild(fadeField(p.fade_ms, { onSet: v => api(base, "PUT", { fade_ms: v }) }));
  perf.appendChild(el("div", "set-note", "The crossfade into and out of this voice. Long fades (500–1500 ms) sell a transformation; MORPH in the top bar overrides everything with the morph time."));
  ed.appendChild(perf);

  const pushParam = throttle((ni, name, value) => api(base, "PUT", { params: [{ node: ni, name, value }] }), 40);
  (p.nodes || []).forEach((node, ni) => {
    const card = section(node.label, "node");
    for (const par of node.params) {
      const row = el("div", "param");
      row.appendChild(el("label", "param-label", par.label));
      if (par.options) {
        const sel = document.createElement("select");
        for (const o of par.options) { const op = el("option", "", o); op.value = o; if (o === par.value) op.selected = true; sel.appendChild(op); }
        sel.onchange = () => pushParam(ni, par.name, sel.value);
        row.appendChild(sel); row.appendChild(el("span", "param-value", ""));
      } else if (par.fixed) {
        row.appendChild(el("span", "param-label", "fixed")); row.appendChild(el("span", "param-value", fmtVal(par, par.value)));
      } else {
        const rng = document.createElement("input");
        rng.type = "range"; rng.min = 0; rng.max = 1000; rng.step = 1; rng.value = valToSlider(par, par.value);
        rng.setAttribute("aria-label", `${node.label} ${par.label}`);
        const val = el("span", "param-value", fmtVal(par, par.value));
        const fill = () => rng.style.setProperty("--fill", `${rng.value / 10}%`);
        fill();
        rng.addEventListener("input", () => {
          let v = sliderToVal(par, Number(rng.value));
          if (par.step >= 1) v = Math.round(v / par.step) * par.step;
          val.textContent = fmtVal(par, v); fill(); pushParam(ni, par.name, v);
        });
        row.append(rng, val);
      }
      card.appendChild(row);
    }
    ed.appendChild(card);
  });

  const actions = el("div", "ed-actions");
  const hear = el("button", "mini-pill", "Hear it"); hear.innerHTML = UI.ear + " Hear it"; hear.title = "Play your recorded test line through this voice, headphones only";
  hear.onclick = () => audition(pid, p.name);
  actions.appendChild(hear);
  const save = el("button", "mini-pill primary", "Save");
  save.onclick = async () => { await api(base, "PUT", { save: true }); toast(`Saved “${p.name}”`); };
  actions.appendChild(save);
  const ask = askRow("Name for the copy", "Create", async v => { await api("/api/presets", "POST", { from: pid, name: v }); toast(`Created “${v}”`); });
  const saveAs = el("button", "mini-pill", "Save as new"); saveAs.onclick = () => ask.reveal(`${p.name} copy`);
  actions.appendChild(saveAs);
  if (!p.custom) {
    const reset = el("button", "mini-pill", "Reset sound to default");
    reset.onclick = async () => { await api(`${base}/reset`, "POST"); toast(`“${p.name}” reset to factory values`); };
    actions.appendChild(reset);
  }
  actions.appendChild(el("span", "spacer"));
  moveButtons(base).forEach(b => actions.appendChild(b));
  if (p.custom) {
    actions.appendChild(confirmBtn("Delete", "Tap again to delete", async () => {
      state.openVoice = null;
      const r = await api(base, "DELETE");
      if (r && r.ok) toast(`Deleted “${p.name}”`, "ok", 12000, r.undo);
    }));
  }
  ed.append(actions, ask);
  return ed;
}

function buildTrimEditor(m) {
  const wrap = el("div", "");
  const box = el("div", "trim");
  const canvas = document.createElement("canvas"); canvas.width = 800; canvas.height = 168;
  const shadeL = el("div", "shade"), shadeR = el("div", "shade");
  const hA = el("div", "handle"), hB = el("div", "handle");
  hA.title = "Start"; hB.title = "End";
  box.append(canvas, shadeL, shadeR, hA, hB);
  const info = el("div", "trim-info");
  const total = m.orig_duration || m.duration || 1;
  let a = m.trim_start ?? 0, b = m.trim_end ?? total;
  const color = () => cssColor(wrap.closest(".item") || wrap, "--tint");
  const layout = () => {
    const pa = a / total * 100, pb = b / total * 100;
    hA.style.left = `${pa}%`; hB.style.left = `${pb}%`;
    shadeL.style.left = "0"; shadeL.style.width = `${pa}%`;
    shadeR.style.left = `${pb}%`; shadeR.style.width = `${100 - pb}%`;
    info.textContent = "";
    info.append(el("span", "", `start ${a.toFixed(2)} s`), el("span", "", `${(b - a).toFixed(2)} s kept of ${total.toFixed(2)} s`), el("span", "", `end ${b.toFixed(2)} s`));
  };
  canvas.repaint = () => drawWave(canvas, m.peaks_full || m.peaks || [], color(), 0.9);
  setTimeout(() => { canvas.repaint(); layout(); }, 0);
  const drag = (handle, isStart) => {
    handle.addEventListener("pointerdown", e => {
      e.stopPropagation(); e.preventDefault();
      handle.setPointerCapture(e.pointerId);
      const rect = box.getBoundingClientRect();
      const move = ev => {
        const t = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width)) * total;
        if (isStart) a = Math.min(t, b - 0.02); else b = Math.max(t, a + 0.02);
        layout();
      };
      const up = async () => {
        handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up);
        await api(`/api/sounds/${m.id}`, "PUT", { trim: [Number(a.toFixed(3)), Number(b.toFixed(3))] });
      };
      handle.addEventListener("pointermove", move); handle.addEventListener("pointerup", up);
    });
  };
  drag(hA, true); drag(hB, false);
  const act = el("div", "ed-actions");
  const auto = el("button", "mini-pill", "Auto-trim again");
  auto.onclick = async () => { await api(`/api/sounds/${m.id}`, "PUT", { retrim: true }); toast("Re-trimmed"); };
  act.appendChild(auto);
  const stats = [];
  if (m.norm_db != null) stats.push(`levelled ${m.norm_db > 0 ? "+" : ""}${m.norm_db} dB`);
  if (m.lufs != null) stats.push(`${m.lufs} LUFS`);
  if (stats.length) act.appendChild(el("span", "set-note", stats.join(" · ")));
  wrap.append(box, info, act);
  return field("Trim", wrap, "drag the handles; the grey parts are cut");
}

function buildSoundEditor(m) {
  const ed = el("div", "editor");
  const sid = m.id, base = `/api/sounds/${sid}`;
  const ident = section("Clip");
  ident.appendChild(field("Name", textInput(m.name, { max: 48, onCommit: async v => { await api(base, "PUT", { name: v }); toast(`Renamed to “${v}”`); } })));
  ident.appendChild(field("Category", textInput(m.category, { max: 32, placeholder: "Unsorted", list: datalist("cat-list", state.categories), onCommit: v => api(base, "PUT", { category: v }) })));
  ident.appendChild(colorField(m.color || "ember", c => { m.color = c; for (const r of (soundEls.get(sid) || [])) r.item.dataset.color = c; api(base, "PUT", { color: c }); }));
  ident.appendChild(iconField(m.icon || "play", i => { for (const r of (soundEls.get(sid) || [])) swapIcon(r.row.querySelector(".item-cap"), icon(i)); api(base, "PUT", { icon: i }); }));
  ed.appendChild(ident);

  if (m.orig) {
    const tr = section("Trim");
    tr.appendChild(buildTrimEditor(m));
    ed.appendChild(tr);
  }

  const play = section("Playback");
  play.appendChild(sliderRow("Gain trim", { min: -24, max: 12, step: 0.5, value: m.gain_db, fmt: v => `${v > 0 ? "+" : ""}${v.toFixed(1)} dB`,
    onInput: throttle(v => api(base, "PUT", { gain_db: v }), 150) }));
  const rRow = el("div", "param");
  rRow.appendChild(el("label", "param-label", "Retrigger"));
  const sel = document.createElement("select");
  for (const [v, lbl] of [["overlap", "Overlap (stack copies)"], ["restart", "Restart from the top"]]) { const op = el("option", "", lbl); op.value = v; if (v === m.retrigger) op.selected = true; sel.appendChild(op); }
  sel.onchange = () => api(base, "PUT", { retrigger: sel.value });
  rRow.append(sel, el("span", "param-value", ""));
  play.appendChild(rRow);
  const lRow = el("div", "set-row"); lRow.appendChild(el("label", "", "Loop (ambience: plays until stopped)"));
  lRow.appendChild(makeSwitch(m.loop, v => api(base, "PUT", { loop: v }))); play.appendChild(lRow);
  play.appendChild(sliderRow("Fade-out on stop", { min: 0, max: 5000, step: 100, value: m.fade_out_ms || 0, fmt: v => v ? `${(v / 1000).toFixed(1)} s` : "instant",
    onChange: v => api(base, "PUT", { fade_out_ms: v }) }));
  ed.appendChild(play);

  const actions = el("div", "ed-actions");
  const stop = el("button", "mini-pill", "Stop this sound"); stop.onclick = () => api(`/api/sound/${sid}/stop`, "POST");
  actions.appendChild(stop);
  actions.appendChild(el("span", "spacer"));
  moveButtons(base).forEach(b => actions.appendChild(b));
  actions.appendChild(confirmBtn("Delete", "Tap again to delete", async () => {
    state.openSound = null;
    const r = await api(base, "DELETE");
    if (r && r.ok) toast(`Deleted “${m.name}”`, "ok", 12000, r.undo);
  }));
  ed.appendChild(actions);
  return ed;
}

function buildSceneEditor(sc) {
  const ed = el("div", "editor");
  const sid = sc.id, base = `/api/scenes/${sid}`;
  const ident = section("Scene");
  ident.appendChild(field("Name", textInput(sc.name, { onCommit: v => api(base, "PUT", { name: v }) })));
  ident.appendChild(colorField(sc.color, c => { for (const r of (sceneEls.get(sid) || [])) r.item.dataset.color = c; api(base, "PUT", { color: c }); }));
  ident.appendChild(iconField(sc.icon, i => { for (const r of (sceneEls.get(sid) || [])) swapIcon(r.row.querySelector(".item-cap"), icon(i)); api(base, "PUT", { icon: i }); }));
  ed.appendChild(ident);

  const what = section("What it does");
  const sel = document.createElement("select");
  const dm = el("option", "", "No filter"); dm.value = ""; sel.appendChild(dm);
  for (const p of state.presets) { const o = el("option", "", p.name); o.value = p.id; if (p.id === sc.preset) o.selected = true; sel.appendChild(o); }
  sel.onchange = () => api(base, "PUT", { preset: sel.value || null });
  what.appendChild(field("Switch to", sel));
  const list = el("div", "checklist");
  const chosen = new Set(sc.sounds);
  for (const m of state.sounds) {
    const lab = el("label", "check");
    const c = document.createElement("input"); c.type = "checkbox"; c.checked = chosen.has(m.id);
    c.onchange = () => { if (c.checked) chosen.add(m.id); else chosen.delete(m.id); api(base, "PUT", { sounds: [...chosen] }); };
    lab.append(c, el("span", "", m.name));
    list.appendChild(lab);
  }
  if (!state.sounds.length) list.appendChild(el("div", "set-note", "No sounds in the library yet."));
  what.appendChild(field("Play these sounds", list, "up to 8"));
  const pls = (music.data && music.data.playlists) || [];
  if (!isLite()) {
  const psel = document.createElement("select");
  const none = el("option", "", "— leave the music alone —"); none.value = ""; psel.appendChild(none);
  for (const pl of pls) { const o = el("option", "", pl.title || pl.id); o.value = pl.id; if (pl.id === sc.playlist) o.selected = true; psel.appendChild(o); }
  if (sc.playlist && !pls.some(pl => pl.id === sc.playlist)) { const o = el("option", "", sc.playlist_name || sc.playlist); o.value = sc.playlist; o.selected = true; psel.appendChild(o); }
  psel.onchange = () => api(base, "PUT", { playlist: psel.value || null, playlist_name: psel.selectedOptions[0]?.textContent || "" });
  what.appendChild(field("Start this playlist", psel, pls.length ? "YouTube Music" : "connect YouTube Music to see your playlists"));
  }
  what.appendChild(fadeField(sc.fade_ms, { onSet: v => api(base, "PUT", { fade_ms: v }) }));
  ed.appendChild(what);

  const actions = el("div", "ed-actions");
  const go = el("button", "mini-pill primary", "Trigger now"); go.onclick = () => api(`/api/scene/${sid}/trigger`, "POST");
  actions.appendChild(go);
  actions.appendChild(el("span", "spacer"));
  moveButtons(base).forEach(b => actions.appendChild(b));
  actions.appendChild(confirmBtn("Delete", "Tap again to delete", async () => {
    state.openScene = null;
    const r = await api(base, "DELETE");
    if (r && r.ok) toast(`Deleted “${sc.name}”`, "ok", 12000, r.undo);
  }));
  ed.appendChild(actions);
  return ed;
}

/* ---------------------------------------------------------------- upload */

async function uploadFiles(files) {
  const good = [...files].filter(f => /\.(wav|flac|ogg|mp3)$/i.test(f.name));
  if (!good.length) { toast("No supported audio files (wav, flac, ogg, mp3)", "warning"); return; }
  const box = $("#upload-progress");
  box.classList.remove("hidden");
  box.textContent = `Importing ${good.length} file${good.length > 1 ? "s" : ""} — trimming and levelling…`;
  const fd = new FormData();
  good.forEach(f => fd.append("files", f, f.name));
  try {
    const r = await fetch("/api/sounds", { method: "POST", body: fd });
    const data = await r.json();
    (data.errors || []).forEach(e => toast(`${e.file}: ${e.error}`, "error", 9000));
    if ((data.imported || []).length) toast(`Added ${data.imported.length} sound${data.imported.length > 1 ? "s" : ""}`);
  } catch { toast("Upload failed", "error"); }
  box.classList.add("hidden");
}
function initUpload() {
  $("#addsound").onclick = () => $("#file-input").click();
  $("#file-input").addEventListener("change", e => { uploadFiles(e.target.files); e.target.value = ""; });
  let depth = 0;
  const dz = $("#dropzone");
  document.addEventListener("dragenter", e => { if (!e.dataTransfer?.types?.includes("Files")) return; depth++; dz.classList.remove("hidden"); });
  document.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) dz.classList.add("hidden"); });
  document.addEventListener("dragover", e => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
  document.addEventListener("drop", e => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault(); depth = 0; dz.classList.add("hidden");
    uploadFiles(e.dataTransfer.files);
  });
}

/* ---------------------------------------------------------------- settings */

function makeSwitch(on, cb) {
  const wrap = el("label", "switch");
  const input = document.createElement("input"); input.type = "checkbox"; input.checked = !!on; input.onchange = () => cb(input.checked);
  wrap.append(input, el("span", "knob"));
  return wrap;
}
function radioRow(options, current, onPick) {
  const row = el("div", "radio-row");
  for (const [v, label, small] of options) {
    const b = el("button", "radio-pill" + (current === v ? " on" : ""), label);
    if (small) b.appendChild(el("small", "", small));
    b.onclick = () => onPick(v);
    row.appendChild(b);
  }
  return row;
}

/* The settings sheet: one builder per tab. Each gets the shared context (`c`)
   and a `section(title)` that appends a titled block to that tab's page. */

const SETTINGS_TABS = [["audio", "Audio", "settingsAudio"], ["mic", "Mic", "settingsMic"], ["music", "Music", "settingsMusic"],
                       ["voices", "Voices", "settingsVoices"], ["device", "Controls", "settingsControls"],
                       ["theme", "Theme", "settingsTheme"],
                       ["system", "System", "settingsSystem"]];

async function renderSettings() {
  const s = state.engine.settings, lat = state.engine.latency || {};
  const devs = PHONE ? null : await api("/api/devices");
  const md = music.data || {};
  const c = { s, lat, devs, gx: state.engine.goxlr || {}, md, mu: s.music || {}, bot: md.bot || {}, dc: s.discord || {} };
  const body = $("#settings-body");
  body.textContent = "";
  const TABS = PHONE ? SETTINGS_TABS.filter(t => t[0] === "theme") : isLite() ? SETTINGS_TABS.filter(t => LITE_SETTINGS_TABS.includes(t[0])) : SETTINGS_TABS;
  let cur = PHONE ? "theme" : prefs.get("hr.settingsTab", "audio"); if (cur === "bot") cur = "music"; if (!TABS.some(t => t[0] === cur)) cur = "audio";
  const tabs = el("div", "set-tabs");
  const pages = {};
  for (const [k, label] of TABS) {
    const b = el("button", "set-tab" + (k === cur ? " on" : ""), label); b.dataset.tab = k;
    b.onclick = () => { prefs.set("hr.settingsTab", k); Array.from(tabs.children).forEach(x => x.classList.toggle("on", x === b)); for (const [kk, pg] of Object.entries(pages)) pg.classList.toggle("hidden", kk !== k); body.scrollTop = 0; };
    tabs.appendChild(b);
    pages[k] = el("div", "set-page" + (k === cur ? "" : " hidden")); pages[k].dataset.tab = k;
  }
  body.appendChild(tabs);
  for (const [k] of TABS) body.appendChild(pages[k]);
  const BUILDERS = { settingsAudio, settingsMic, settingsMusic, settingsVoices, settingsControls, settingsTheme, settingsSystem };
  for (const [k, , fname] of TABS) {
    const section = title => { const sec = el("div", "set-section"); sec.appendChild(el("h3", "", title)); pages[k].appendChild(sec); return sec; };
    await BUILDERS[fname](c, section);
  }
  body.querySelectorAll(".set-note").forEach(foldNote);
  renderRestartBar();
}
/* Nobody reads a paragraph in a settings panel: a long note shows its first
   sentence, and the rest is one tap away. Notes with buttons or live values
   inside them are left whole. */
function foldNote(n) {
  if (n.children.length || n.textContent.length < 170) return;
  const text = n.textContent, m = text.match(/^(.{20,}?[.!?])\s+(\S[\s\S]*)$/);
  if (!m || m[2].length < 50) return;
  n.textContent = "";
  const rest = el("span", "hidden", " " + m[2]);
  const more = el("button", "note-more", "More");
  more.onclick = () => { rest.classList.remove("hidden"); more.remove(); };
  n.append(el("span", "", m[1]), rest, " ", more);
}

function settingsAudio(c, section) {
  const { s, lat, devs } = c;
  /* latency profile */
  const lsec = section("Latency");
  const profile = s.exclusive && !s.safe_mode && s.block_size === 128 ? "low" : s.safe_mode ? "safe" : (!s.exclusive && s.block_size === 256 ? "balanced" : "custom");
  lsec.appendChild(radioRow([["low", "Low latency", "128 · exclusive"], ["balanced", "Balanced", "256 · shared"], ["safe", "Safe", "1024 · deep buffers"]], profile,
    async v => { await api("/api/settings", "PUT", { profile: v }); toast("Restarting the engine…", "warning"); }));
  lsec.appendChild(el("div", "set-note",
    `Now: ~${Math.round(lat.current || 0)} ms mic→Discord (dry ${Math.round(lat.dry || 0)}, headphones ${Math.round(lat.monitor || 0)}). ` +
    `Low latency takes the mic and the cable in exclusive mode — nothing else on the PC can use those two while Hellrider runs. ` +
    `If it crackles, go Balanced; Safe is for troubleshooting.`));
  const devStates = state.engine.devices;
  const fine = document.createElement("details"); fine.className = "set-more"; fine.open = profile === "custom";
  fine.appendChild(el("summary", "", "Fine-tune"));
  lsec.appendChild(fine);
  fine.appendChild(el("div", "set-note", `Modes: mic ${devStates.capture.mode}, cable ${devStates.broadcast.mode}, headphones ${devStates.monitor.mode}.`));
  const bRow = el("div", "set-row"); bRow.appendChild(el("label", "", "Block size"));
  const bSel = document.createElement("select"); bSel.style.maxWidth = "190px";
  for (const b of [128, 256, 512, 1024]) { const o = el("option", "", `${b}  ·  ${(b / 48).toFixed(1)} ms`); o.value = b; if (b === s.block_size) o.selected = true; bSel.appendChild(o); }
  bSel.onchange = async () => { await api("/api/settings", "PUT", { block_size: Number(bSel.value) }); toast("Restarting the engine…", "warning"); };
  bRow.appendChild(bSel); fine.appendChild(bRow);
  const exRow = el("div", "set-row"); exRow.appendChild(el("label", "", "Exclusive mode (mic + cable)"));
  exRow.appendChild(makeSwitch(s.exclusive, async v => { await api("/api/settings", "PUT", { exclusive: v }); toast("Restarting the engine…", "warning"); }));
  fine.appendChild(exRow);
  const smRow = el("div", "set-row"); smRow.appendChild(el("label", "", "Safe mode (bigger buffers)"));
  smRow.appendChild(makeSwitch(s.safe_mode, async v => { await api("/api/settings", "PUT", { safe_mode: v }); toast("Restarting the engine…", "warning"); }));
  fine.appendChild(smRow);

  /* devices */
  const dsec = section("Audio devices");
  const roles = [["capture", "Microphone (from the GoXLR)", devs?.capture || []], ["broadcast", "To Discord (VB-Cable)", devs?.playback || []], ["monitor", "Headphones (GoXLR)", devs?.playback || []]];
  const selects = {};
  for (const [role, label, pool] of roles) {
    const sel = document.createElement("select");
    const auto = el("option", "", "Auto-detect"); auto.value = ""; sel.appendChild(auto);
    for (const d of pool) { const o = el("option", "", d.name); o.value = d.name; sel.appendChild(o); }
    sel.value = s.devices[role] || "";
    selects[role] = sel;
    const cur = state.engine.devices[role];
    const f = field(label, sel);
    f.appendChild(el("div", "set-note" + (cur.state === "ok" ? "" : " warn"), cur.state === "ok" ? `using: ${cur.name}` : cur.state.replace("_", " ")));
    dsec.appendChild(f);
  }
  const dact = el("div", "ed-actions");
  const apply = el("button", "mini-pill primary", "Apply devices");
  apply.onclick = async () => { await api("/api/settings", "PUT", { devices: { capture: selects.capture.value || null, broadcast: selects.broadcast.value || null, monitor: selects.monitor.value || null } }); toast("Restarting the engine with the new devices…", "warning"); };
  const refresh = el("button", "mini-pill", "Refresh list"); refresh.onclick = renderSettings;
  dact.append(apply, refresh); dsec.appendChild(dact);

  /* levels */
  const gsec = section("Levels");
  for (const [k, label] of [["broadcast_voice", "Voice → Discord"], ["broadcast_sounds", "Sounds → Discord"], ["monitor_voice", "Voice → headphones"], ["monitor_sounds", "Sounds → headphones"]]) {
    gsec.appendChild(sliderRow(label, { min: -24, max: 12, step: 0.5, value: s.gains[k], fmt: v => `${v > 0 ? "+" : ""}${v.toFixed(1)} dB`,
      onInput: throttle(v => api("/api/settings", "PUT", { gains: { [k]: v } }), 120) }));
  }
  gsec.appendChild(el("div", "set-note", "Clips are loudness-matched on import, so the soundboard level here should rarely need to sit far from 0 dB."));

  /* preview */
  const psec = section("Preview mode");
  psec.appendChild(radioRow([["private", "Private", "table hears you dry"], ["live", "Live", "table hears the effect"]], s.preview_mode,
    async v => { await api("/api/settings", "PUT", { preview_mode: v }); renderSettings(); }));

}

function settingsMic(c, section) {
  const { s, gx } = c;
  /* microphone gate */
  const msec = section("Microphone");
  const smp = state.engine.sample || {};
  const tact = el("div", "ed-actions");
  const rec = el("button", "mini-pill primary", smp.seconds ? "Record the test line again (3 s)" : "Record a test line (3 s)");
  rec.onclick = async () => { const r = await api("/api/sample/record", "POST", { seconds: 3 }); if (r && r.ok) toast("Recording — say a line in your normal voice…", "warning", 3500); };
  const dry = el("button", "mini-pill", "Play it dry"); dry.disabled = !smp.seconds; dry.onclick = () => audition(null, "yourself");
  tact.append(rec, dry); msec.appendChild(tact);
  msec.appendChild(el("div", "set-note", smp.seconds
    ? `Test line: ${smp.seconds} s. The headphone button on any voice plays it through that voice — only you hear it, Discord never does. Re-record whenever you like.`
    : "Record a short line of yourself once; then the headphone button on any voice lets you audition it in your headphones without switching Discord over."));
  const gate = s.gate || {};
  const gRow = el("div", "set-row"); gRow.appendChild(el("label", "", "Noise gate (typing, coughs, room noise)"));
  gRow.appendChild(makeSwitch(gate.enabled, v => api("/api/settings", "PUT", { gate: { enabled: v } }))); msec.appendChild(gRow);
  const gateLive = el("div", "gate-live");
  const gLamp = el("span", "gate-lamp"); const gTxt = el("span", "", "");
  gateLive.append(gLamp, gTxt); msec.appendChild(gateLive);
  const thr = sliderRow("Threshold", { min: -80, max: -10, step: 1, value: gate.threshold_db ?? -45, fmt: v => `${v} dB`,
    onInput: v => { gTxt.dataset.thr = v; }, onChange: v => api("/api/settings", "PUT", { gate: { threshold_db: v } }) });
  msec.appendChild(thr);
  msec.appendChild(sliderRow("Hold", { min: 0, max: 600, step: 10, value: gate.hold_ms ?? 120, fmt: v => `${v} ms`,
    onChange: v => api("/api/settings", "PUT", { gate: { hold_ms: v } }) }));
  msec.appendChild(sliderRow("Release", { min: 20, max: 1000, step: 10, value: gate.release_ms ?? 150, fmt: v => `${v} ms`,
    onChange: v => api("/api/settings", "PUT", { gate: { release_ms: v } }) }));
  const gact = el("div", "ed-actions");
  const learn = el("button", "mini-pill primary", "Learn room noise (3 s)");
  learn.onclick = async () => { await api("/api/gate/learn", "POST"); toast("Stay quiet for 3 seconds — measuring the room…", "warning", 3500); };
  gact.append(learn); msec.appendChild(gact);
  msec.appendChild(el("div", "set-note", "Sits before the voice chain; music and sounds are never gated. Set the threshold just above your typing: watch the level here while you type, then keep the threshold a few dB higher. The lamp is green while the gate is open."));
  meters.gateUI = { lamp: gLamp, txt: gTxt, thr };
  if (gx && gx.connected && gx.gate) {
    const g = gx.gate, c = gx.compressor || {};
    msec.appendChild(el("div", "set-note", `GoXLR mic profile “${gx.mic_profile}” (read-only, mirrored from the Utility): gate ${g.enabled ? "on" : "off"}, threshold ${g.threshold} dB, attenuation ${g.attenuation} %, release ${g.release}; compressor ${c.threshold} dB / ${c.ratio}:1. Hellrider’s gate above sits after it and is optional.`));
  }

}

/* Some changes only land after a restart: Settings says so at the top, with the button.
   Restarting Hellrider restarts the bot too, and the bot goes back into its channel. */
const restartWanted = { bot: false, app: false };
function wantRestart(kind) { restartWanted[kind] = true; renderRestartBar(); }
function renderRestartBar() {
  const body = $("#settings-body"); if (!body) return;
  let bar = body.querySelector(".restart-bar");
  if (!restartWanted.bot && !restartWanted.app) { if (bar) bar.remove(); return; }
  if (!bar) { bar = el("div", "restart-bar"); bar.setAttribute("role", "status"); body.prepend(bar); }
  bar.textContent = "";
  bar.appendChild(el("span", "", restartWanted.app ? "This takes effect when Hellrider restarts." : "Some bot changes only take hold after a restart."));
  if (restartWanted.bot) { const rb = el("button", "mini-pill", "Restart the bot"); rb.onclick = restartBot; bar.appendChild(rb); }
  const ra = el("button", "mini-pill primary", restartWanted.bot && !restartWanted.app ? "Restart the bot and Hellrider" : "Restart Hellrider"); ra.onclick = restartApp; bar.appendChild(ra);
}
async function restartBot() {
  restartWanted.bot = false; renderRestartBar();
  const r = await api("/api/discord/restart", "POST");
  if (r && r.ok) toast("Restarting the bot — it goes back into its channel", "warning", 6000);
}
async function restartApp() {
  restartWanted.bot = restartWanted.app = false; renderRestartBar();
  const r = await api("/api/app/restart", "POST");
  if (r && r.ok) toast("Restarting Hellrider — the window closes and comes back in a few seconds", "warning", 20000);
  else if (r && r.error) toast(r.error, "error");
}

/* The Ulanzi deck's keys (app/deckplugin.py). Nothing here without that app. */
async function settingsDeck(section) {
  const sec = section("Ulanzi deck"); sec.id = "deck-section"; sec.classList.add("hidden");
  const d = await api("/api/deck"); if (!d || !d.deck) return;
  sec.classList.remove("hidden");
  const dk = d.discord, sameDk = !dk || dk.installed === dk.version, same = d.installed === d.version && sameDk;
  sec.appendChild(el("div", "set-note", !d.installed ? "UlanziDeck is on this PC, without Hellrider’s keys." : d.installed === d.version ? `Hellrider’s keys are on it (version ${d.installed}).` : `Hellrider’s keys on it are version ${d.installed}; this Hellrider brings ${d.version}. The keys you placed stay where they are.`));
  if (!sameDk) sec.appendChild(el("div", "set-note", `The separate Discord keys on it are version ${dk.installed}; ${dk.version} brings the new icons. They are updated along with the others.`));
  const go = el("button", "mini-pill" + (same ? "" : " primary"), !d.installed ? "Install the keys" : same ? "Install them again" : d.installed === d.version ? "Update the Discord keys" : `Update to ${d.version}`), acts = el("div", "ed-actions");
  go.onclick = async () => {
    go.disabled = true; go.textContent = "Drawing the keys…";
    const r = await api("/api/deck/install", "POST");
    if (r && r.ok) { sec.textContent = ""; sec.append(el("h3", "", "Ulanzi deck"), el("div", "set-note", "Done. Now quit UlanziDeck from its icon next to the clock and start it again: it reads its keys once, at the start.")); }
    else { go.disabled = false; go.textContent = "Try again"; }
  };
  acts.appendChild(go); sec.appendChild(acts);
}

/* the EQ: what the user hears, never the listeners (app/equalizer.py) */
function settingsEq(section) {
  const sec = section("EQ"); sec.id = "eq-section";
  const send = async (path, method, body) => { const r = await api("/api/eq" + path, method, body); if (r && r.ok) draw(r); return r; };
  const hz = f => f >= 1000 ? `${f / 1000}k` : `${Math.round(f)}`, db = v => `${v > 0 ? "+" : ""}${v}`;
  let edit = null;                                         // {id, name, gains}: open in the editor; id null = a new one
  function bandSliders(d, gains, locked) {
    const box = el("div", "eq-bands");
    d.bands.forEach((f, i) => {
      const col = el("div", "eq-band"), v = el("span", "v", db(gains[i])), r = document.createElement("input"), hold = el("div", "eq-hold");
      Object.assign(r, { type: "range", min: -d.limit, max: d.limit, step: 1, value: gains[i], disabled: locked });
      r.setAttribute("aria-label", `${hz(f)} Hz`);
      const fill = () => r.style.setProperty("--fill", `${(Number(r.value) + d.limit) / d.limit * 50}%`); fill();
      r.oninput = () => { gains[i] = Number(r.value); v.textContent = db(gains[i]); fill(); hear(gains); };
      r.ondblclick = () => { if (!locked) { r.value = 0; r.oninput(); } };
      hold.appendChild(r); col.append(v, hold, el("span", "hz", hz(f))); box.appendChild(col);
    });
    return box;
  }
  const hear = throttle(gains => { if (edit) api("/api/eq", "PUT", { listen: gains }); }, 120);
  const open = p => { edit = p; api("/api/eq", "PUT", { listen: p.gains }); draw(sec.d); if (!p.id) $("#eq-name").focus(); };
  function draw(d) {
    sec.d = d; sec.textContent = ""; sec.appendChild(el("h3", "", "EQ"));
    const now = d.presets.find(p => p.id === d.preset) || d.presets[0];
    const onRow = el("div", "set-row"); onRow.append(el("label", "", "Change the sound of the music"), makeSwitch(d.on, on => { edit = null; send("", "PUT", { on }); })); sec.appendChild(onRow);
    const list = el("div", "eq-presets");
    for (const p of d.presets) {
      const b = el("button", "mini-pill" + (p.id === d.preset ? " on" : ""), p.name); b.dataset.eq = p.id; b.setAttribute("aria-pressed", String(p.id === d.preset));
      b.onclick = () => { edit = null; send("", "PUT", { preset: p.id, on: true }); };
      list.appendChild(b);
    }
    const add = el("button", "mini-pill primary", "Add preset"); add.id = "eq-add"; add.onclick = () => open({ id: null, name: "", gains: d.on ? [...now.gains] : d.bands.map(() => 0) });
    list.appendChild(add); sec.appendChild(list);
    if (!edit) {
      const look = bandSliders(d, [...now.gains], true); look.classList.toggle("off", !d.on); sec.appendChild(look);
      if (now.own) {
        const acts = el("div", "ed-actions"), ch = el("button", "mini-pill", `Change “${now.name}”`), del = el("button", "mini-pill danger", "Delete");
        ch.id = "eq-change"; ch.onclick = () => open({ id: now.id, name: now.name, gains: [...now.gains] });
        del.id = "eq-delete"; del.onclick = async () => { const r = await send(`/preset/${now.id}`, "DELETE");
          if (r && r.ok) toast(`Deleted ${now.name}`, "", 8000, () => send("/preset", "POST", { name: now.name, gains: now.gains })); };
        acts.append(ch, del); sec.appendChild(acts);
      }
    } else {
      const name = document.createElement("input"); name.id = "eq-name"; name.type = "text"; name.maxLength = 40; name.value = edit.name; name.placeholder = "Name of the preset"; name.setAttribute("aria-label", "Name of the preset");
      name.oninput = () => { edit.name = name.value; };
      const acts = el("div", "ed-actions"), save = el("button", "mini-pill primary", "Save"), no = el("button", "mini-pill", "Cancel"), zero = el("button", "mini-pill", "All to 0");
      save.id = "eq-save"; save.onclick = async () => {
        const e = edit; edit = null;
        const r = await send(e.id ? `/preset/${e.id}` : "/preset", e.id ? "PUT" : "POST", { name: e.name, gains: e.gains });
        if (!r || !r.ok) { edit = e; name.focus(); } else toast(`Saved ${e.name}`);
      };
      name.onkeydown = e => { if (e.key === "Enter") save.click(); };
      no.id = "eq-cancel"; no.onclick = () => { edit = null; api("/api/eq", "PUT", { listen: null }); draw(d); };
      zero.onclick = () => { edit.gains.fill(0); hear(edit.gains); draw(d); };
      acts.append(save, no, zero); sec.append(name, bandSliders(d, edit.gains, false), acts);
      if (!d.on) sec.appendChild(el("div", "set-note", "You hear it while you move the bands. Saving it switches the EQ on."));
    }
    sec.appendChild(el("div", "set-note", "Only you hear this. A preset that raises something first turns the whole song down by as much, so it cannot crackle: turn up your own volume if it is too quiet."));
  }
  api("/api/eq").then(d => { if (d && d.ok) draw(d); else sec.classList.add("hidden"); });
  closers.push(() => { if (edit) api("/api/eq", "PUT", { listen: null }); });
}

async function settingsMusic(c, section) {
  const { s, gx, md, mu, bot, dc } = c;
  const put = body => api("/api/settings", "PUT", body);
  const botPut = async body => { await put({ discord: body }); wantRestart("bot"); };

  /* YouTube Music */
  const musec = section("YouTube Music");
  settingsPlayer(musec, md);
  settingsLibrary(section);
  settingsEq(section);

  /* the music bot: the way the music reaches Discord */
  const bsec = section("Music bot");
  const bst = bot.status === "joined" ? `in ${bot.joined.guild} / ${bot.joined.channel} — Discord hears the music (stereo, ${bot.joined.bitrate} kbps)`
    : bot.status === "online" ? `online as ${bot.user}, not in a voice channel — Discord does not hear the music`
    : bot.status === "starting" ? "starting…" : bot.status === "error" ? bot.error : (dc.token ? "off" : dc.token_lost ? "The saved token was encrypted by another Windows account or PC, so it cannot be read here. Paste it again below." : "no token yet");
  bsec.appendChild(el("div", "set-note" + (bot.status === "joined" ? "" : bot.status === "online" ? "" : " warn"), bst));
  bsec.appendChild(el("div", "set-note", "The music goes to Discord only while the bot is in a voice channel: join and leave below, from the player, or with a session routine."));
  if (bot.status === "online" || bot.status === "joined") {
    const chans = el("div", "pl-list");
    for (const g of bot.guilds || []) for (const ch of g.channels) {
      const here = !!(bot.joined && bot.joined.channel_id === ch.id);
      const row = el("div", "pl-row" + (here ? " sel" : ""));
      const wrap = el("div", "mu-meta"); wrap.append(el("div", "pl-title", `${g.name} / ${ch.name}`));
      const who = el("div", "pl-sub bot-who");
      if (!ch.members.length) who.textContent = "empty";
      for (const m of ch.members) {
        const me = dc.follow_user_id === m.id;
        const b = el("button", "who-pill" + (me ? " on" : ""), me ? `${m.name} · me` : m.name);
        b.title = me ? "This is you — “Join my channel” finds you here. Tap to forget." : "Tap if this is you: “Join my channel” then follows you into whatever channel you are in";
        b.onclick = async () => { await put({ discord: { follow_user_id: me ? null : m.id } }); toast(me ? "Forgot who you are" : `You are ${m.name}`); setTimeout(renderSettings, 800); };
        who.appendChild(b);
      }
      wrap.appendChild(who); row.appendChild(wrap);
      row.appendChild(el("div", "pl-dur", `${Math.round(ch.bitrate / 1000)} kbps`));
      const home = dc.channel_id === ch.id;
      const hb = el("button", "mini-pill" + (home ? " on" : ""), home ? "Home channel" : "Make home");
      hb.title = "Where “Join my channel” takes the bot when you are not in a voice channel. Choosing it does not move the bot";
      hb.onclick = async () => { await put({ discord: { channel_id: home ? null : ch.id } }); toast(home ? "Bot has no home channel" : `Bot home: ${ch.name}`); setTimeout(renderSettings, 1500); };
      row.appendChild(hb);
      const jb = el("button", "mini-pill" + (here ? "" : " primary"), here ? "Leave" : "Join");
      jb.onclick = async () => {
        jb.disabled = true;
        const r = here ? await api("/api/discord/leave", "POST") : await api("/api/discord/join", "POST", { channel_id: ch.id });
        if (r && r.ok) toast(here ? "The bot left — Discord no longer hears the music" : `Bot joined ${ch.name} — Discord hears the music`);
        setTimeout(renderSettings, 1200);
      };
      row.appendChild(jb);
      chans.appendChild(row);
    }
    if (!chans.children.length) chans.appendChild(el("div", "set-note", "The bot is not in any server yet — invite it with Connect + Speak permissions."));
    bsec.appendChild(field("Voice channels", chans, "tap your own name so “Join my channel” can find you; the home channel is where it goes when you are not in one"));
  }
  bsec.appendChild(sliderRow("Music level in Discord", { min: -40, max: 12, step: 1, value: dc.gain_db ?? 0, fmt: v => `${v > 0 ? "+" : ""}${v} dB`,
    onChange: v => put({ discord: { gain_db: v } }) }));
  const brSel = document.createElement("select"); brSel.style.maxWidth = "220px";
  for (const [v, label] of [[0, "the channel’s own bitrate"], [64, "64 kbps"], [96, "96 kbps"], [128, "128 kbps"], [256, "256 kbps"], [384, "384 kbps"], [512, "512 kbps"]]) { const o = el("option", "", label); o.value = v; if (Number(dc.bitrate_kbps || 0) === v) o.selected = true; brSel.appendChild(o); }
  brSel.onchange = () => botPut({ bitrate_kbps: Number(brSel.value) });
  const brRow = el("div", "set-row"); brRow.appendChild(el("label", "", "Encode at")); brRow.appendChild(brSel); bsec.appendChild(brRow);
  const tokIn = document.createElement("input"); tokIn.type = "password"; tokIn.placeholder = dc.token ? "token saved — paste a new one to replace" : "paste the bot token from the Developer Portal"; tokIn.autocomplete = "off";
  bsec.appendChild(field("Bot token", tokIn, "Developer Portal → your application → Bot → Reset Token. Turn on Server Members Intent on the same page."));
  const tokRow = el("div", "ed-actions");
  const tokSave = el("button", "mini-pill primary", "Save token"); tokSave.onclick = async () => { const v = tokIn.value.trim(); if (!v) return; await put({ discord: { token: v, enabled: true } }); tokIn.value = ""; toast("Bot token saved — starting the bot"); setTimeout(renderSettings, 1500); };
  tokRow.append(tokSave);
  if (dc.token) {
    const rb = el("button", "mini-pill", "Restart the bot"); rb.title = "Log the bot out and in again; it goes back into its channel"; rb.onclick = restartBot;
    const off = el("button", "mini-pill", dc.enabled ? "Stop the bot" : "Start the bot"); off.onclick = async () => { await put({ discord: { enabled: !dc.enabled } }); setTimeout(renderSettings, 1500); };
    tokRow.append(rb, off);
  }
  const ra = el("button", "mini-pill", "Restart Hellrider"); ra.title = "Quit everything — window, bot, audio — and start again; the bot goes back into its channel"; ra.onclick = restartApp;
  tokRow.append(ra);
  bsec.appendChild(tokRow);
  bsec.appendChild(el("div", "set-note", "Session routines drive the bot too: “bot join” switches it on if needed and joins the channel you are in (or its home channel); “bot leave” leaves; “bot off” leaves and switches it off."));

  /* ducking */
  const dsec = section("Ducking");
  const dkRow = el("div", "set-row"); dkRow.appendChild(el("label", "", "Duck the music under your voice"));
  dkRow.appendChild(makeSwitch(mu.duck_enabled ?? true, v => put({ music: { duck_enabled: v } }))); dsec.appendChild(dkRow);
  dsec.appendChild(sliderRow("Duck depth", { min: -30, max: 0, step: 1, value: mu.duck_db ?? -8, fmt: v => `${v} dB`, onChange: v => put({ music: { duck_db: v } }) }));
  dsec.appendChild(sliderRow("Voice threshold", { min: -70, max: -10, step: 1, value: mu.duck_threshold_db ?? -42, fmt: v => `${v} dB`, onChange: v => put({ music: { duck_threshold_db: v } }) }));

  /* what the user hears */
  const hsec = section("What you hear");
  const you = (md && md.ytm && md.ytm.player) || {};
  hsec.appendChild(el("div", "set-note", you.on
    ? `The music plays on the GoXLR's ${you.on} channel, at ${you.volume} %${you.muted ? ", muted" : ""}. Its fader, “You hear” in the player and the deck's music knob are the same volume. After a change on screen the fader takes over again once you move it past the new level.`
    : "The music does not play on a GoXLR channel now, so “You hear” in the player sets the volume. The device is chosen in the Mixer."));
  hsec.appendChild(el("div", "set-note", "The bot records only the player, before your volume. Whatever you set or mute, the listeners hear the music at the bot's own level."));
  const tap = state.engine.music_tap || {};
  if (tap.state === "error") hsec.appendChild(el("div", "set-note warn", tap.error));

  /* GoXLR */
  const gxs = s.goxlr || {}, gxsec = section("GoXLR");
  const gnRow = el("div", "set-row"); gnRow.appendChild(el("label", "", "Hellrider runs the GoXLR itself, no GoXLR Utility (GoXLR Mini)"));
  gnRow.appendChild(makeSwitch(gxs.native !== false, async v => { await put({ goxlr: { native: v } }); wantRestart("app"); })); gxsec.appendChild(gnRow);
  gxsec.appendChild(el("div", "set-note" + (gx.connected ? "" : " warn"), gx.connected
    ? (gx.native ? `Hellrider runs the GoXLR itself (profile “${gx.profile}”).` : `GoXLR Utility connected (${gx.device || "GoXLR"}, profile “${gx.profile}”).`)
    : (gx.error || "GoXLR not connected.")));
}

function settingsVoices(c, section) {
  const { s } = c;
  /* crossfades */
  const fsec = section("Crossfades");
  fsec.appendChild(sliderRow("Default switch", { min: 0, max: 1500, step: 5, value: s.crossfade_ms ?? 15, fmt: v => `${v} ms`,
    onChange: v => api("/api/settings", "PUT", { crossfade_ms: v }) }));
  fsec.appendChild(sliderRow("MORPH time", { min: 100, max: 1500, step: 50, value: s.morph_ms ?? 1000, fmt: v => `${v} ms`,
    onChange: v => api("/api/settings", "PUT", { morph_ms: v }) }));
  fsec.appendChild(el("div", "set-note", "Every voice can carry its own fade in its editor. MORPH (top bar, or M) forces the morph time on every switch until you turn it off — for transformations."));

}

/* The look: a style and a palette, each with a picture of itself. Applied on
   the spot, kept per device. */
function settingsTheme(c, section) {
  const palette = id => { prefs.set("hr.theme", id); if (!PHONE) api("/api/settings", "PUT", { deck: { theme: id } }); };
  const chooser = (list, current, art, pick) => {
    const grid = el("div", "theme-grid"); grid.setAttribute("role", "radiogroup");
    for (const [id, name, note] of list) {
      const b = el("button", "theme-card"); b.setAttribute("role", "radio"); b.dataset.pick = id; b.dataset.color = "steel";
      b.setAttribute("aria-checked", String(id === current));
      b.append(art(id), el("b", "", name), el("small", "", note));
      b.onclick = () => { for (const x of grid.children) x.setAttribute("aria-checked", String(x === b)); pick(id); applyTheme(); };
      grid.appendChild(b);
    }
    return grid;
  };
  const ssec = section("Style");
  ssec.appendChild(chooser(STYLES, themeNow().style, id => { const a = el("div", "theme-art " + id); a.append(el("i"), ...(id === "clay" || id === "neu" ? [el("i")] : [])); return a; },
    id => prefs.set("hr.style", id)));
  const swatches = id => {
    const a = el("div", "theme-pal"), p = PALETTES[id];
    ["bg", "surf", "line", "text", "acc", "warn", "mute", "safe"].forEach((k, i) => a.style.setProperty("--p-" + k, p[i]));
    for (let i = 0; i < 5; i++) a.appendChild(el("i"));
    return a;
  };
  const psec = section("Colours");
  psec.appendChild(chooser(THEMES.slice(0, 5), themeNow().theme, swatches, palette));
  const old = section("Earlier colours");
  old.appendChild(chooser(THEMES.slice(5), themeNow().theme, swatches, palette));
  /* two grids, one choice */
  const grids = [psec, old].map(x => x.querySelector(".theme-grid"));
  for (const g of grids) g.addEventListener("click", () => { for (const x of document.querySelectorAll("#settings-body [data-pick]")) if (PALETTES[x.dataset.pick]) x.setAttribute("aria-checked", String(x.dataset.pick === themeNow().theme)); });
  const osec = section("Icons");
  osec.appendChild(chooser([["lucide", "Lucide", "round and light"], ["tabler", "Tabler", "a little squarer"]], iconSet, set => {
    const a = el("div", "theme-icons");
    a.innerHTML = ["flame", "ghost", "wolf", "storm", "beer", "swords"].map(n => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON_SETS[set][n]}</svg>`).join("");
    return a;
  }, set => { useIcons(set); if (!PHONE) api("/api/settings", "PUT", { deck: { icons: set } }); }));
  osec.appendChild(el("div", "set-note", isLite() ? "For your voices, sounds and scenes, and for the keys of an Ulanzi deck." : "For your voices, sounds and scenes, and for the keys of an Ulanzi deck. The deck’s colours are those of the theme you last chose on this PC."));
  if (!isLite()) { const vsec = section("Tabs"); vsec.append(...appSwitches()); vsec.appendChild(el("div", "set-note", isPhone() ? "The player is always shown. The rest is up to you." : "Music, Mixer and GoXLR are always shown. These two are for game night.")); }
  const tsec = section("Text size");
  tsec.appendChild(radioRow([["", "Normal"], ["large", "Large"], ["larger", "Larger"]], prefs.get("hr.text", ""), v => { prefs.set("hr.text", v); applyTextSize(); syncTopbarHeight(); renderSettings(); }));
  tsec.appendChild(el("div", "set-note", "The style, colours, tabs and text size are for this window only: Hellrider’s own window and a browser each keep their own."));
}

function settingsControls(c, section) {
  const { s } = c;
  /* this device */
  const isec = section("This device only");
  isec.appendChild(field("Tap behaviour", radioRow([["toggle", "Toggle", "tap on, tap off"], ["hold", "Hold", "active while pressed"]], mode.get(), v => { mode.set(v); renderSettings(); })));
  if (isDesktop()) {
    const grid = el("div", "shortcuts");
    for (const [k, d] of [["1–9", "favourite voices, in order"], ["Space", "No filter"], ["Esc", "STOP ALL (or close this panel)"], ["P", "preview"], ["M", "MORPH"], ["S", "scenes column"]]) {
      const kb = document.createElement("kbd"); kb.textContent = k;
      grid.append(kb, el("span", "", d));
    }
    isec.appendChild(field("Keyboard shortcuts", grid, "when this page has focus"));
  }

  settingsHotkeys(section("Hotkeys"), s.hotkeys);

}

/* ---- hotkeys (app/hotkeys.py): they work while a game has the keyboard */
const HK_KEY = { 19: "pause", 32: "space", 33: "page_up", 34: "page_down", 35: "end", 36: "home", 37: "left", 38: "up", 39: "right", 40: "down", 45: "insert", 46: "delete",
  106: "num_multiply", 107: "num_add", 109: "num_subtract", 110: "num_decimal", 111: "num_divide", 173: "media_volume_mute", 174: "media_volume_down", 175: "media_volume_up",
  176: "media_next", 177: "media_previous", 178: "media_stop", 179: "media_play_pause", 187: "equal", 188: "comma", 189: "minus", 190: "period" };
const hkKey = c => c >= 48 && c <= 57 || c >= 65 && c <= 90 ? String.fromCharCode(c).toLowerCase() : c >= 96 && c <= 105 ? `num_${c - 96}` : c >= 112 && c <= 135 ? `f${c - 111}` : HK_KEY[c] || null;
const hkSay = combo => combo.split("+").map(p => { p = p.replace(/[<>]/g, "").replaceAll("_", " "); return p.length > 1 ? p[0].toUpperCase() + p.slice(1) : p.toUpperCase(); }).join(" + ");
let hkListening = null;                                    // ends the wait for a key
function hkListen(button, got) {
  if (hkListening) hkListening();
  const was = button.textContent; button.textContent = "Press the keys…"; button.classList.add("waits");
  api("/api/hotkeys/listen", "POST", { on: true });
  const end = combo => {
    document.removeEventListener("keydown", key, true); button.removeEventListener("blur", stop); clearTimeout(timer); hkListening = null;
    button.classList.remove("waits"); button.textContent = combo ? hkSay(combo) : was;
    if (combo) got(combo); else api("/api/hotkeys/listen", "POST", { on: false });
  };
  const stop = () => end(null), timer = setTimeout(stop, 19000);
  const key = e => {
    e.preventDefault(); e.stopImmediatePropagation();
    if ([16, 17, 18, 91, 92, 225].includes(e.keyCode)) return;            // Shift, Ctrl, Alt, Windows: the key itself still comes
    if (e.keyCode === 27) { stop(); return; }
    const k = hkKey(e.keyCode), alone = k && /^(f\d+|media_\w+)$/.test(k);
    if (!k) { toast("Hellrider cannot use that key. Try another one", "warning"); return; }
    if (!alone && !(e.ctrlKey || e.altKey || e.metaKey)) { toast(`${hkSay(k)} needs Ctrl, Alt or the Windows key with it, or you could not type it any more`, "warning"); return; }
    end([e.ctrlKey && "<ctrl>", e.altKey && "<alt>", e.shiftKey && "<shift>", e.metaKey && "<win>", k.length > 1 ? `<${k}>` : k].filter(Boolean).join("+"));
  };
  document.addEventListener("keydown", key, true); button.addEventListener("blur", stop); hkListening = stop;
}
function settingsHotkeys(sec, saved) {
  const hk = { enabled: !!saved.enabled, bindings: saved.bindings.map(b => ({ ...b })) }; let info = { bindings: [], apps: [] };
  sec.append(el("div", "set-note", "Keys that work while a game or another window is in front. Such a key then belongs to Hellrider: the game does not get it. Changes are kept at once."));
  const row = el("div", "set-row"), list = el("div", "set-section"), sw = el("span", "hk-on"); row.append(el("label", "", "Hotkeys on"), sw); sec.append(row, list);
  const twin = b => b.combo ? hk.bindings.find(x => x !== b && x.combo === b.combo) : null;
  const save = async () => {
    draw();
    if (hk.bindings.some(twin)) return;                    // one key, two jobs: the rows say so, the old ones stay
    const r = await api("/api/settings", "PUT", { hotkeys: { enabled: hk.enabled, bindings: hk.bindings.filter(b => b.combo && b.action) } });
    if (r && r.ok) await look();
  };
  const look = async () => { const r = await api("/api/hotkeys"); if (r && r.bindings) { info = r; if (!hkListening) draw(); } };
  const jobs = () => {
    const out = isLite() ? [] : [["Music", [["music:toggle", "Play / pause"], ["music:next", "Next song"], ["music:previous", "Previous song"], ["music:like", "Like this song"], ["music:up", "Music louder"], ["music:down", "Music softer"], ["music:mute", "Mute the music for you"]]]];
    out.push(["Microphone", [["mic:mute", "Mute / unmute mic"]]]);
    const three = (kind, id, name) => [[`${kind}:up:${id}`, `${name} louder`], [`${kind}:down:${id}`, `${name} softer`], [`${kind}:mute:${id}`, `Mute ${name}`]];
    out.push(["Groups in the Mixer", ["Games", "Chat", "Browser", "Other"].flatMap(g => three("group", g, g))]);
    out.push(["Apps", info.apps.filter(a => a.exe !== "hellrider-music").flatMap(a => three("app", a.exe, a.name))]);
    out.push(["Voice changer", [["bypass", "No filter"], ["stop-all", "Stop all sounds"], ["preview:toggle", "Preview on / off"], ["morph:toggle", "MORPH on / off"],
      ...state.scenes.map(x => [`scene:${x.id}`, `Scene: ${x.name}`]), ...state.presets.map(x => [`preset:${x.id}`, `Voice: ${x.name}`]), ...state.sounds.map(x => [`sound:${x.id}`, `Sound: ${x.name}`])]]);
    return out;
  };
  const draw = () => {
    sw.replaceChildren(makeSwitch(hk.enabled, v => { hk.enabled = v; save(); }));
    list.textContent = "";
    const all = jobs(), name = a => { for (const [, g] of all) for (const [v, t] of g) if (v === a) return t; return a.split(":").slice(1).join(" "); };
    for (const b of hk.bindings) {
      const line = el("div", "hk-row"), key = el("button", "mini-pill hk-key", b.combo ? hkSay(b.combo) : "Choose a key"); key.onclick = () => hkListen(key, combo => { b.combo = combo; save(); });
      const act = document.createElement("select"); act.setAttribute("aria-label", "What it does");
      if (!b.action) act.appendChild(el("option", "", "Choose what it does")).value = "";
      for (const [title, g] of all) { if (!g.length) continue; const og = document.createElement("optgroup"); og.label = title; for (const [v, t] of g) { const o = el("option", "", t); o.value = v; og.appendChild(o); } act.appendChild(og); }
      if (b.action && !act.querySelector(`option[value="${CSS.escape(b.action)}"]`)) { const o = el("option", "", name(b.action)); o.value = b.action; act.prepend(o); }
      act.value = b.action; act.onchange = () => { b.action = act.value; save(); };
      const rm = iconBtn("", UI.cross, "Remove this hotkey", () => { hk.bindings.splice(hk.bindings.indexOf(b), 1); save(); });
      line.append(key, act, rm); list.appendChild(line);
      const other = twin(b), now = info.bindings.find(x => x.combo === b.combo && x.action === b.action);
      const wrong = other ? `The same key as ${other.action ? `“${name(other.action)}”` : "another row"}. Give one of them another key.` : now && now.error ? `${hkSay(b.combo)}: ${now.error}. Choose another key.` : "";
      if (wrong) line.appendChild(el("div", "set-note warn hk-wrong", wrong));
    }
  };
  const add = el("button", "mini-pill", "Add a hotkey"); add.onclick = () => { if (!hk.bindings.length) hk.enabled = true; hk.bindings.push({ combo: "", action: "" }); draw(); };
  const acts = el("div", "ed-actions"); acts.appendChild(add); sec.appendChild(acts);
  draw(); look();
}

/* ---- the Update button (app/updater.py) */
const megabytes = n => n >= 1e8 ? `${Math.round(n / 1e6)} MB` : `${Math.max(0.1, n / 1e6).toFixed(1)} MB`;
let updateToldFor = null, updateToldResult = false, updateBefore = "";
/* A test version runs beside the daily one: its own name, colour and mark. */
const isTestVersion = u => !!u && !!u.channel && u.channel !== "stable";
function markTest(u) {
  const mark = $("#test-mark"), on = isTestVersion(u);
  if (mark.classList.contains("hidden") !== on) return;
  mark.classList.toggle("hidden", !on);
  document.body.classList.toggle("is-test", on);
  $("#test-build").textContent = on ? ` ${u.version} · build ${u.build}` : "";
  mark.title = on ? `Test version${u.title ? ` “${u.title}”` : ""}, not the full release` : "";
  document.title = on ? "Hellrider Test" : "Hellrider";
  applyTheme();                                             // the title bar's colour
}
function onUpdateState(u) {
  if (!u) return;
  $("#gear").classList.toggle("has-news", !!u.available);
  markTest(u);
  if (u.result && !u.told && !updateToldResult) {
    updateToldResult = true;
    if (u.result.ok) toast(`Hellrider is now version ${u.result.version}`);
    else toast(`The update to ${u.result.version} did not work, so Hellrider went back to ${u.version}. Your settings are as they were.`, "error", 20000);
    api("/api/update/seen", "POST");
  }
  if (u.available && updateToldFor !== u.available.build) {
    updateToldFor = u.available.build;
    toast(`Hellrider ${u.available.version} is out. Settings > System has the Update button.`, "ok", 9000);
  }
  const now = JSON.stringify([u.status, u.progress, u.error, u.available, u.checked_at]);
  if (now !== updateBefore) { updateBefore = now; const box = $("#update-box"); if (box) paintUpdate(box, u); }
}
function paintUpdate(box, u) {
  box.textContent = "";
  const say = (text, cls = "set-note") => { const n = el("div", cls, text); box.appendChild(n); return n; };
  const act = el("div", "ed-actions");
  say(`Version ${u.version}${u.title ? ` · test version “${u.title}”` : ""}${u.build ? ` · build ${u.build}` : ""}`, "update-now");
  if (!u.supported) { say("This copy was not installed with Hellrider-Setup.exe, so it does not update itself."); return; }
  if (u.error) say(u.error, "set-note update-error").setAttribute("role", "alert");
  if (u.status === "downloading" || u.status === "installing") {
    say(u.status === "installing" ? "Restarting into the new version…" : `Downloading… ${u.progress} %. Everything keeps working meanwhile.`);
    const bar = el("div", "update-bar"), fill = el("i"); fill.style.width = `${u.progress}%`;
    bar.setAttribute("role", "progressbar"); bar.setAttribute("aria-label", "Download"); bar.setAttribute("aria-valuenow", u.progress);
    bar.appendChild(fill); box.appendChild(bar);
    return;
  }
  if (u.available) {
    say(`Version ${u.available.version} (build ${u.available.build}) is ready to install, ${megabytes(u.available.size)}. What changed:`);
    say(u.available.notes || "Nothing was written down.", "update-notes");
    const go = el("button", "mini-pill primary", `Update to ${u.available.version}`);
    go.onclick = async () => { go.disabled = true; const r = await api("/api/update/install", "POST"); if (!r || !r.ok) go.disabled = false; };
    act.appendChild(go);
    box.appendChild(act);
    say("Hellrider restarts at the end: your voice and the music are gone from Discord for about ten seconds. Your voices, sounds and settings stay. If the new version does not start, this one comes back.");
    return;
  }
  const look = el("button", "mini-pill", u.status === "checking" ? "Looking…" : "Check for updates"); look.disabled = u.status === "checking";
  look.onclick = async () => { const r = await api("/api/update/check", "POST"); if (r && r.ok && !r.available && !r.error) toast("This is the newest version"); };
  act.appendChild(look); box.appendChild(act);
  if (u.checked_at) say(`Last looked ${new Date(u.checked_at * 1000).toLocaleString()}.`);
}

function settingsSystem(c, section) {
  const { s } = c;
  if (!isLite()) settingsDeck(section);
  const upd = section("Version"), updBox = el("div"); updBox.id = "update-box"; upd.appendChild(updBox);
  paintUpdate(updBox, state.engine.update || { version: "?", supported: false });

  /* backup */
  const bsec = section("Backup");
  const bact = el("div", "ed-actions");
  const dl = document.createElement("a"); dl.className = "mini-pill primary"; dl.href = "/api/backup"; dl.download = ""; dl.textContent = "Download backup";
  const restoreIn = document.createElement("input"); restoreIn.type = "file"; restoreIn.accept = ".zip"; restoreIn.hidden = true;
  const rs = el("button", "mini-pill", "Restore from backup…"); rs.onclick = () => restoreIn.click();
  restoreIn.onchange = async () => {
    const f = restoreIn.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f, f.name);
    const r = await fetch("/api/restore", { method: "POST", body: fd }).then(x => x.json()).catch(() => null);
    if (r && r.ok) { toast(`Restored ${r.files} files — restarting the engine…`, "warning", 8000); if (r.switched_off) toast(`${r.switched_off} routine ${r.switched_off === 1 ? "line that runs a command was" : "lines that run commands were"} switched off: Hellrider runs no commands.`, "warning", 20000); } else toast((r && r.error) || "Restore failed", "error");
    restoreIn.value = "";
  };
  bact.append(dl, rs, restoreIn); bsec.appendChild(bact);
  bsec.appendChild(el("div", "set-note", "The backup holds every voice edit, colour, scene, setting and sound clip, but not the bot token. Restoring replaces the current library. Approved programs are not in it: approve them again on another PC."));

  /* system */
  const ssec = section("System");
  const auRow = el("div", "set-row"); auRow.appendChild(el("label", "", "Start with Windows"));
  auRow.appendChild(makeSwitch(s.autostart, v => api("/api/settings", "PUT", { autostart: v }))); ssec.appendChild(auRow);
  /* a full-size GoXLR needs the Utility's service */
  if (!isLite() && !(state.engine.goxlr || {}).native) {
  const la = state.engine.launcher || {}, lc = (la.cfg || s.launcher || {});
  const lsec2 = section("GoXLR Utility");
  const l1 = el("div", "set-row"); l1.appendChild(el("label", "", "Start the GoXLR Utility service if it is not running"));
  l1.appendChild(makeSwitch(lc.goxlr !== false, v => api("/api/settings", "PUT", { launcher: { goxlr: v } }))); lsec2.appendChild(l1);
  const l2 = el("div", "set-row"); l2.appendChild(el("label", "", "Close the Utility’s own window (Hellrider shows it in the GoXLR tab)"));
  l2.appendChild(makeSwitch(lc.close_goxlr_ui !== false, v => api("/api/settings", "PUT", { launcher: { close_goxlr_ui: v } }))); lsec2.appendChild(l2);
  const lact = el("div", "ed-actions"); const lnow = el("button", "mini-pill", "Start it now"); lnow.onclick = async () => { await api("/api/launcher/start", "POST"); toast("Starting the GoXLR Utility…"); setTimeout(renderSettings, 4000); }; lact.appendChild(lnow); lsec2.appendChild(lact);
  const rep = la.report || {};
  lsec2.appendChild(el("div", "set-note", `${la.goxlr_running ? "Running" : "Not running"}${rep.goxlr ? " (" + rep.goxlr + ")" : ""}. Path: ${la.goxlr_path || "?"}. With this on you can take it out of Windows’ startup.`));
  }

  const ncRow = el("div", "set-row"); ncRow.appendChild(el("label", "", "Warn about clock-correction storms"));
  ncRow.appendChild(makeSwitch(s.notify_corrections !== false, v => api("/api/settings", "PUT", { notify_corrections: v }))); ssec.appendChild(ncRow);
  ssec.appendChild(el("div", "set-note", "The mic, the cable and the headphones run on different clocks; Hellrider skips or repeats 5 ms now and then to keep them aligned. That is normal and inaudible. Only a storm (30+ per minute) raises a toast, at most every 10 minutes — or never, with this off."));
  const sact = el("div", "ed-actions");
  const tt = el("button", "mini-pill primary", "Test tone → Discord"); tt.onclick = () => { api("/api/test-tone", "POST"); toast("Sent 1 s of pink noise to Discord"); };
  const rst = el("button", "mini-pill", "Restart engine"); rst.title = "Reopen the audio devices"; rst.onclick = () => { api("/api/engine/restart", "POST"); toast("Restarting the engine…", "warning"); };
  const rapp = el("button", "mini-pill", "Restart Hellrider"); rapp.title = "Quit everything — window, bot, audio — and start again"; rapp.onclick = restartApp;
  const tm = el("button", "mini-pill", "Button links"); tm.title = "An address for everything a button can do"; tm.onclick = () => openOnce("/api/trigger-map");
  const dg = el("button", "mini-pill", "Diagnostics & log"); dg.onclick = () => { closeSheets(); openSheet("diag"); };
  const pv = el("button", "mini-pill", "Open the preview"); pv.title = "This interface with made-up apps and songs, in your browser. It moves nothing on this PC"; pv.onclick = () => api("/api/preview-page", "POST");
  sact.append(tt, rst, rapp, tm, dg, pv); ssec.appendChild(sact);
  ssec.appendChild(el("div", "set-note", "Hellrider runs in the background — there is no window to close by accident. Quit it from the tray icon next to the clock; the Hellrider shortcut starts it again."));

  settingsPhones(section);
  settingsSecurity(section);
}

/* The phones that may come in (app/phones.py) */
let phonesTimer = null;
function openPhones() {
  prefs.set("hr.settingsTab", "system"); openSheet("settings");
  const look = setInterval(() => { const sec = $("#phones-section"); if (sec) { clearInterval(look); sec.scrollIntoView({ block: "start" }); } }, 100);
  setTimeout(() => clearInterval(look), 5000);
}
function settingsPhones(section) {
  const sec = section("Phones"); sec.id = "phones-section";
  sec.append(el("div", "", ""), el("div", "", ""));
  drawPhones();
}
const ago = t => { const s = Date.now() / 1000 - t; return !t ? "never" : s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : new Date(t * 1000).toLocaleDateString(); };
async function drawPhones() {
  clearTimeout(phonesTimer);
  const sec = $("#phones-section"); if (!sec) return;
  const r = await api("/api/phones"); if (!r || !sec.isConnected) return;
  const [, list, pair] = sec.children, p = r.pairing;
  list.textContent = "";
  for (const x of r.phones) {
    const row = el("div", "set-row phone-row" + (x.blocked ? " blocked" : "")), who = el("div", "phone-who");
    who.append(el("b", "", x.name), el("small", "", x.blocked ? "blocked" : `${x.here ? "connected now" : "last used " + ago(x.seen)} · added ${new Date(x.added * 1000).toLocaleDateString()}`));
    const block = el("button", "mini-pill", x.blocked ? "Let in again" : "Block"), gone = el("button", "mini-pill", "Remove");
    block.onclick = async () => { await api(`/api/phones/${x.id}`, "PUT", { blocked: !x.blocked }); toast(x.blocked ? `${x.name} may come in again` : `${x.name} is out`); drawPhones(); };
    gone.onclick = async () => { if (!confirm(`Remove ${x.name}? To use it again you scan a new QR code.`)) return; await api(`/api/phones/${x.id}`, "DELETE"); drawPhones(); };
    row.append(who, block, gone); list.appendChild(row);
  }
  if (!r.phones.length && !p) list.appendChild(el("div", "set-note", "No phone can reach Hellrider."));
  /* only what changed, so that typing the code is not interrupted */
  const now = p ? p.state : "none";
  if (pair.dataset.state !== now) {
    pair.dataset.state = now; pair.textContent = "";
    const acts = el("div", "ed-actions"), stop = el("button", "mini-pill", "Cancel");
    stop.onclick = async () => { await api("/api/phones/pair/cancel", "POST"); drawPhones(); };
    if (now === "scan") {
      const code = el("div", "phone-qr"); code.innerHTML = p.svg;
      pair.append(code, el("div", "", "Scan this with the camera of the phone, on the same Wi-Fi as this PC. It works once."), el("div", "phone-left", ""), acts);
      pair.children[1].className = "phone-say"; acts.appendChild(stop);
    } else if (now === "code") {
      const form = el("form", "phone-form"), code = document.createElement("input"), name = document.createElement("input"), ok = el("button", "mini-pill primary", "Let it in");
      code.inputMode = "numeric"; code.autocomplete = "off"; code.maxLength = 7; code.placeholder = "000 000"; code.className = "phone-code"; code.setAttribute("aria-label", "The code on the phone");
      name.value = p.name; name.maxLength = 40; name.setAttribute("aria-label", "A name for this phone");
      form.append(code, name, ok);
      form.onsubmit = async e => { e.preventDefault(); const a = await api("/api/phones/pair/code", "POST", { code: code.value, name: name.value }); if (a && !a.ok) { code.value = ""; code.focus(); } drawPhones(); };
      pair.append(el("div", "phone-say", "A phone has scanned the code. Type the six digits it shows, and give it a name."), form, el("div", "phone-left", ""), acts);
      acts.appendChild(stop); code.focus();
    } else {
      const add = el("button", "mini-pill primary", "Add a phone");
      add.onclick = async () => {
        add.disabled = true; add.textContent = "One moment…";
        const a = await api("/api/phones/pair", "POST"); pair.dataset.state = "";
        if (a && a.public) toast("Windows calls this network “public” and keeps phones out. Change it to “private” in Windows: Settings > Network & internet > your network.", "warning", 30000);
        drawPhones();
      };
      if (now === "done") pair.appendChild(el("div", "phone-say", `${p.name} is in.`));
      if (now === "over") pair.appendChild(el("div", "phone-say", `${p.why}. No phone was added.`));
      acts.appendChild(add);
      pair.append(acts, el("div", "set-note", "On the same Wi-Fi only. A phone gets the player, and the mixer, GoXLR and voice changer if it asks for them; never these settings, backups, logs or other phones. The first time, Windows asks to open its firewall for it. If the PC gets another address on your network, add the phone again; a fixed address in your router prevents that."));
    }
  }
  const left = pair.querySelector(".phone-left"); if (left && p) left.textContent = `${Math.floor(p.left / 60)}:${String(p.left % 60).padStart(2, "0")} left`;
  if (!$("#settings").classList.contains("hidden")) phonesTimer = setTimeout(drawPhones, now === "scan" || now === "code" ? 1000 : 10000);
}

/* Who can reach Hellrider (app/guard.py) */
function settingsSecurity(section) {
  const sec = section("Security"); sec.id = "security-section";
  sec.appendChild(el("div", "set-note", "Hellrider answers this PC only: its own window, your deck and your button links. The phones above come in through a door of their own."));
  const acts = el("div", "ed-actions"), fire = el("div");
  const renew = el("button", "mini-pill", "Make new keys"); renew.title = "Shuts out every other window and every button link made before";
  renew.onclick = async () => {
    if (!confirm("Make new keys? Every button link you copied before stops working. The Ulanzi deck gets its new key by itself.")) return;
    const r = await api("/api/security/new-keys", "POST"); if (r && r.ok) toast("New keys made. Old button links no longer work.");
  };
  acts.appendChild(renew); sec.append(acts, fire);
  api("/api/security").then(r => {
    if (!r || !r.firewall_rule) return;
    fire.appendChild(el("div", "set-note", "An older version opened Windows’ firewall for the phone. Nothing uses that any more."));
    const b = el("button", "mini-pill primary", "Close it"), a = el("div", "ed-actions");
    b.onclick = async () => { b.disabled = true; const x = await api("/api/security/close-firewall", "POST"); b.disabled = false; if (x && x.ok) { fire.textContent = ""; toast("The firewall is closed again"); } };
    a.appendChild(b); fire.appendChild(a);
  });
}

/* ---------------------------------------------------------------- diagnostics */

let diagTimer = null;
function renderDiag() {
  const s = state.engine; if (!s) return;
  const d = s.diagnostics, body = $("#diag-body");
  body.textContent = "";
  const dev = el("div", "set-section"); dev.appendChild(el("h3", "", "Devices"));
  for (const [role, info] of Object.entries(s.devices)) {
    const row = el("div", "devrow");
    row.appendChild(el("span", "r", role));
    row.appendChild(el("span", "n " + (info.state === "ok" ? "s-ok" : (info.state === "failed" || info.state === "error") ? "s-bad" : "s-warn"), `${info.name || "—"} · ${info.state}${info.mode && info.mode !== "-" ? " · " + info.mode : ""}`));
    dev.appendChild(row);
  }
  body.appendChild(dev);
  const grid = el("div", "diag-grid");
  const tile = (k, v, cls = "") => { const t = el("div", "diag-tile"); t.appendChild(el("div", "k", k)); t.appendChild(el("div", "v " + cls, String(v))); grid.appendChild(t); };
  const un = d.underruns, lat = s.latency || {};
  tile("Latency mic→Discord", `${Math.round(lat.current || 0)} ms`, (lat.current || 0) > 120 ? "warn" : "");
  tile("Latency headphones", `${Math.round(lat.monitor || 0)} ms`);
  tile("Underruns", un.broadcast + un.monitor, un.broadcast + un.monitor > 50 ? "warn" : "");
  tile("Input overflows", un.input, un.input > 10 ? "warn" : "");
  tile("Drift drops / dups", `${d.drift.drops} / ${d.drift.dups}`);
  tile("Corrections per min", d.drift.last_minute, d.drift.last_minute > 10 ? "bad" : "");
  tile("DSP per block", `${d.cpu_ms_per_block} ms`, d.cpu_ms_per_block > d.cpu_budget_ms * 0.7 ? "warn" : "");
  tile("Block budget", `${d.cpu_budget_ms} ms`);
  tile("Buffer fill B/M/I", `${d.fill.broadcast} / ${d.fill.monitor} / ${d.fill.input}`);
  tile("Block size", d.block);
  tile("Callback errors", d.callback_errors, d.callback_errors > 20 ? "warn" : "");
  tile("Status", s.status.replace("_", " "), s.status === "running" ? "" : s.status === "error" ? "bad" : "warn");
  body.appendChild(grid);
  if (d.hard_errors.length) {
    const hs = el("div", "set-section"); hs.appendChild(el("h3", "", "Hard errors"));
    d.hard_errors.forEach(m => { const t = el("div", "toast error"); t.textContent = m; hs.appendChild(t); });
    body.appendChild(hs);
  }
  const ss = el("div", "set-section"); ss.appendChild(el("h3", "", "This session"));
  const sbox = el("div", "logbox session", "loading…"); ss.appendChild(sbox);
  const sact = el("div", "ed-actions");
  const sfull = el("button", "mini-pill", "Open full session log"); sfull.onclick = () => openOnce("/logs/session.log");
  sact.append(sfull); ss.appendChild(sact);
  ss.appendChild(el("div", "set-note", "Every voice, sound and scene you fired, with the time — for “which voice was the innkeeper?”"));
  body.appendChild(ss);
  api("/api/session?n=150").then(r => {
    if (!r) return;
    const glyph = { voice: "◆", sound: "▶", scene: "⚡", stop: "■", morph: "∞" };
    sbox.textContent = r.events.length ? r.events.map(e => { const d = new Date(e.t * 1000); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}  ${glyph[e.kind] || "·"} ${e.label}${e.detail ? "  · " + e.detail : ""}`; }).join(String.fromCharCode(10)) : "(nothing yet this session)";
    sbox.scrollTop = sbox.scrollHeight;
  });
  const ls = el("div", "set-section"); ls.appendChild(el("h3", "", "Recent log"));
  const box = el("div", "logbox", "loading…"); ls.appendChild(box);
  const lact = el("div", "ed-actions");
  const full = el("button", "mini-pill primary", "Open full log"); full.onclick = () => openOnce("/logs/hellrider.log");
  const dlog = document.createElement("a"); dlog.className = "mini-pill"; dlog.href = "/logs/hellrider.log?download=1"; dlog.textContent = "Download log";
  const cp = el("button", "mini-pill", "Copy recent"); cp.onclick = () => { navigator.clipboard?.writeText(box.textContent).then(() => toast("Recent log copied"), () => toast("Copy failed", "error")); };
  lact.append(full, dlog, cp); ls.appendChild(lact);
  ls.appendChild(el("div", "set-note", "Hellrider runs in the background with no console window; this is where its output goes. The full log opens in a new tab and is also the file logs\\hellrider.log."));
  body.appendChild(ls);
  api("/api/logs/tail?n=120").then(r => { if (r) { box.textContent = r.lines.join("\n"); box.scrollTop = box.scrollHeight; } });
}

/* ---------------------------------------------------------------- app tabs + pages (v2) */

const APPS = ["music", "mixer", "goxlr", "hellrider", "session"];
/* Music, Mixer and GoXLR are always there; the voice changer ("hellrider") and
   Session are for the table, shown on this device when asked for. */
const isPhone = () => matchMedia(`(max-width: ${WIDE_PX - 1}px) and (pointer: coarse)`).matches;       // a small window on the PC is not one
/* a phone starts with the player alone; the PC's own tabs are for whoever asks */
const optionalApps = () => [...(isPhone() ? [["mixer", "Mixer"], ["goxlr", "GoXLR"]] : []), ["hellrider", "Voice changer"], ...(PHONE ? [] : [["session", "Session"]])];
const appShown = name => PHONE && name === "session" ? false : isLite() ? LITE_APPS.includes(name) : optionalApps().some(a => a[0] === name) ? prefs.get("hr.show." + name, "0") === "1" : APPS.includes(name);
function showApp(name, on) {
  prefs.set("hr.show." + name, on ? "1" : "0");
  applyEdition();
  if (on) setAppTab(name);
}
/* the switches for them: on the tab bar's "more" button and in Settings > Theme */
function appSwitches() {
  return optionalApps().map(([name, label]) => {
    const row = el("div", "set-row"); row.append(el("label", "", label), makeSwitch(appShown(name), on => showApp(name, on)));
    return row;
  });
}
function updateVoiceBar() {
  const s = state.engine;
  const busy = !!s && (!s.bypass || (s.preview && s.preview.on) || (s.playing || []).some(p => p.loop));   // never hide what stays on air; a short clip does not move the page
  document.body.classList.toggle("no-voice", !busy && !(appShown("hellrider") && document.body.dataset.app === "hellrider"));
}
function setAppTab(name) {
  if (!appShown(name)) name = isLite() ? "hellrider" : "music";
  closePop();
  if (document.body.dataset.app !== name) music.miniOverride = null;   // small or whole: the tab decides again
  document.body.dataset.app = name; prefs.set("hr.app", name);
  $$(".apptab[data-app]").forEach(b => b.classList.toggle("on", b.dataset.app === name));
  $$(".apppage").forEach(pg => pg.classList.toggle("on", pg.dataset.app === name));
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ mixer: name === "mixer" }));
  updateVoiceBar();
  renderMusic();
  if (name === "music") renderMusicPage(true);
  if (name === "goxlr") loadGoxlrFrame();
  if (name === "mixer") renderMixer();
  if (name === "session") loadSession();
  syncTopbarHeight();
  window.scrollTo(0, 0);
}

/* ---- GoXLR page: the Utility's own web UI */
let gxLoaded = false;
async function loadGoxlrFrame(force) {
  const r = await api("/api/goxlr/ui");
  const st = $("#gx-status");
  if (!r) return;
  $(".gx-panel").classList.toggle("hidden", !!r.native);
  $("#gx-native").classList.toggle("hidden", !r.native);
  if (r.native) { gxOpen(); return; }
  st.textContent = r.connected ? "connected" : "GoXLR Utility not running — start it, then Reload";
  if (!gxLoaded || force) { $("#gx-frame").src = r.url; gxLoaded = true; }
  $("#gx-popout").onclick = () => window.open(r.url, "_blank");
  $("#gx-reload").onclick = () => loadGoxlrFrame(true);
}

/* ---- Mixer page: a row per program (app/mixerdesk.py), in groups that are always
   there. A row keeps its place whatever its app does; only a new one is added, at
   the bottom of its group. */
const mx = { rows: new Map(), devs: new Map(), groups: new Map(), faders: new Map(), data: null };
function onMixer(d) { mx.data = d; if (document.body.dataset.app === "mixer") renderMixer(); }
/* a slider that a hand, the GoXLR and Windows can all move: news waits while a finger is on it */
function mixSlider(label, send) {
  const box = el("div", "mx-vol"), r = document.createElement("input"), v = el("span", "v", "");
  Object.assign(r, { type: "range", min: 0, max: 100, step: 1 }); r.setAttribute("aria-label", label);
  let held = false, at = 0;
  const show = n => { v.textContent = n; r.style.setProperty("--fill", `${n}%`); }, push = throttle(send, 80);
  for (const [ev, on] of [["pointerdown", true], ["pointerup", false], ["pointercancel", false]]) r.addEventListener(ev, () => { held = on; });
  r.addEventListener("input", () => { at = Date.now(); show(r.value); push(Number(r.value)); });
  box.append(r, v);
  return { box, r, set(n) { if (held || Date.now() - at < 900 || n == null) return; if (Number(r.value) !== n || v.textContent === "") { r.value = n; show(n); } } };
}
const GROUP_COLOR = { Games: "moss", Chat: "azure", Music: "crimson", Browser: "amber", Other: "steel" };
function groupRow(name) {
  const box = el("section", "mx-grp"); box.dataset.color = GROUP_COLOR[name] || "teal"; box.dataset.group = name;
  const head = el("div", "mx-grp-head"), list = el("div", "mx-list"), empty = el("div", "mx-empty", "Nothing here now");
  const send = body => api("/api/mixer/group", "PUT", { group: name, ...body });
  const s = mixSlider(`${name}: every app in it`, volume => send({ volume }));
  const mute = iconBtn("mxmute", UI.vol, `Mute ${name}`, () => send({ mute: !box.classList.contains("muted") }));
  head.append(el("h3", "", name), s.box, mute); box.append(head, list, empty);
  return { box, list, update(apps) {
    const live = apps.filter(a => a.running && a.volume != null);
    empty.classList.toggle("hidden", apps.length > 0); head.classList.toggle("idle", !live.length);
    if (live.length) s.set(Math.max(...live.map(a => a.volume)));
    const m = live.length > 0 && live.every(a => a.mute); box.classList.toggle("muted", m); swapIcon(mute, m ? UI.volOff : UI.vol);
  } };
}
function appRow(sn, d) {
  const row = el("div", "mx-row fresh"); row.dataset.exe = sn.exe;
  const send = body => api("/api/mixer/app", "PUT", { exe: sn.exe, ...body });
  const cap = el("div", "mx-cap", (sn.name || "?").slice(0, 2).toUpperCase());
  const name = el("div", "mx-name"), ch = el("span", "chip", ""); name.append(el("span", "", sn.name), ch, el("span", "dim", sn.exe === "hellrider-music" ? "" : sn.exe));
  const meter = el("div", "mx-meter"), mi = document.createElement("i"); meter.appendChild(mi);
  const s = mixSlider(sn.name, volume => send({ volume }));
  const btns = el("div", "mx-mute"), mute = iconBtn("mxmute", UI.vol, `Mute ${sn.name}`, () => send({ mute: !row.classList.contains("muted") }));
  const more = iconBtn("mxmore", MU.dots, `More for ${sn.name}`, () => {
    const now = r.now, items = mx.data.groups.filter(g => g !== now.group).map(g => menuItem(MU.next, `Move to ${g}`, () => send({ group: g })));
    if (now.volume != null && now.running) items.push(menuItem(UI.star(!!(now.rule && now.rule.volume != null)), `Remember ${now.volume} % for the next start`,
      () => api("/api/mixer/rule", "PUT", { exe: sn.exe, volume: now.volume }).then(() => toast(`Remembered ${sn.name} at ${now.volume} %`))));
    openPop(more, sn.name, el("div", "pop-title", sn.name), ...items);
  });
  btns.append(mute, more); row.append(cap, name, meter, s.box, btns);
  const route = sn.routable && d.can_route ? appRoute(sn, send) : null;
  if (route) { row.classList.add("routed"); row.appendChild(route.box); }
  const r = { row, now: sn, update(a, devices) {
    r.now = a;
    mi.style.width = `${Math.min(100, Math.round(100 * dbPos(a.peak)))}%`;
    row.classList.toggle("muted", !!a.mute && a.running); row.classList.toggle("inactive", !a.active); row.classList.toggle("closed", !a.running);
    swapIcon(mute, a.mute ? UI.volOff : UI.vol);
    ch.textContent = !a.running ? "closed" : a.channel || "records"; ch.title = !a.running ? "Not running. Its place is kept" : a.device ? `Playing on ${a.device}` : `Recording from ${a.recording}`;
    for (const n of [s.box, meter]) n.classList.toggle("none", a.volume == null);
    s.r.disabled = mute.disabled = !a.running || a.volume == null; s.set(a.volume);
    if (route) route.update(a, devices);
  } };
  return r;
}
function renderMixer() {
  renderFaders();
  const d = mx.data; const list = $("#mx-list"); if (!d) { if (!list.children.length) list.appendChild(el("div", "set-note", "Loading…")); return; }
  for (const n of [...list.querySelectorAll(":scope > .set-note")]) n.remove();
  for (const g of d.groups) if (!mx.groups.has(g)) { const x = groupRow(g); mx.groups.set(g, x); list.appendChild(x.box); }
  const first = !mx.rows.size, seen = new Set();
  for (const g of d.groups) {
    const apps = d.apps.filter(a => a.group === g), x = mx.groups.get(g);
    let at = null;
    for (const a of apps) {
      seen.add(a.exe);
      let r = mx.rows.get(a.exe);
      if (!r) { r = appRow(a, d); mx.rows.set(a.exe, r); if (first) r.row.classList.remove("fresh"); }
      const next = at ? at.nextSibling : x.list.firstChild;
      if (next !== r.row) x.list.insertBefore(r.row, next);
      at = r.row; r.update(a, d.devices || []);
    }
    x.update(apps);
  }
  for (const [k, r] of mx.rows) if (!seen.has(k)) { r.row.remove(); mx.rows.delete(k); }
  if (d.error && !d.apps.length) list.prepend(el("div", "set-note warn", d.error));
  if (d.route_error) list.prepend(el("div", "set-note warn", d.route_error));
  renderDevices();
  renderRules();
}

/* the four faders of the GoXLR, both ways: a hand on the real one moves the one here */
const CHANNEL_NAME = { LineIn: "Line in", LineOut: "Line out", MicMonitor: "Mic monitor" };
function renderFaders() {
  const g = (state.engine && state.engine.goxlr) || {}, on = !!g.connected && !!g.levels, box = $("#mx-faders");
  $("#mx-faders-panel").classList.toggle("hidden", !on);
  if (!on) return;
  for (const f of ["A", "B", "C", "D"]) {
    const [channel, now] = Object.entries(g.levels).find(([, l]) => l[2] === f) || [];
    let r = mx.faders.get(f);
    if (!r) {
      const row = el("div", "mx-fader"), name = el("span", "", ""), s = mixSlider(`Fader ${f}`, volume => api("/api/goxlr/level", "PUT", { channel: r.channel, volume }));
      const mute = iconBtn("mxmute", UI.vol, `Mute fader ${f}`, () => api("/api/goxlr/level", "PUT", { channel: r.channel, muted: !row.classList.contains("muted") }));
      const head = el("div", "mx-fader-head"); head.append(name, mute); row.append(head, s.box); box.appendChild(row);
      r = { row, name, s, mute }; mx.faders.set(f, r);
    }
    r.row.classList.toggle("hidden", !channel); if (!channel) continue;
    r.channel = channel; r.name.textContent = CHANNEL_NAME[channel] || channel; r.row.dataset.color = { Music: "crimson", Chat: "azure", Game: "moss", Mic: "amber", System: "steel" }[channel] || "teal";
    r.row.classList.toggle("muted", !!now[1]); swapIcon(r.mute, now[1] ? UI.volOff : UI.vol); r.s.set(now[0]);
  }
}

/* ---- one app's own output and input. "" follows Windows' default. An app
   with a device of its own choosing keeps it; the hint then says so. */
function deviceLabel(dev, devices) {
  const twins = devices.filter(x => x.kind === dev.kind && x.channel === dev.channel).length > 1;
  return twins ? dev.name : dev.channel || dev.name;
}
function appRoute(sn, send) {
  const box = el("div", "mx-route"), hint = el("div", "set-note warn hidden");
  const own = sn.exe === "hellrider-music", home = own ? "GoXLR Music" : "Windows’ default";      // app/player.py
  const sides = [["output", "playback", "Plays to"], ["input", "recording", "Listens to"]].slice(0, own ? 1 : 2).map(([what, kind, label]) => {
    const wrap = el("label", "mx-dir"), s = document.createElement("select");
    s.setAttribute("aria-label", `${sn.name}: ${label.toLowerCase()}`);
    s.onchange = async () => {
      const v = s.value, text = s.selectedOptions[0].textContent; s.blur(); side.sent = Date.now();
      const r = await send({ [what]: v });
      if (r && r.ok) toast(`${sn.name}: ${label.toLowerCase()} ${v ? text : home}`, "", 2500); else side.sent = 0;
    };
    wrap.append(el("span", "", label), s); box.appendChild(wrap);
    const side = { what, kind, s, sig: "", sent: 0 };
    return side;
  });
  box.appendChild(hint);
  let since = 0;
  return { box, update(now, devices) {
    let off = "";
    for (const side of sides) {
      const { s, what, kind } = side, mine = devices.filter(x => x.kind === kind), want = now[what] || "";
      const chosen = mine.find(x => x.id === want), def = mine.find(x => x.default);
      const opts = [["", own ? home : `Default${def ? ` (${deviceLabel(def, devices)})` : ""}`],
        ...mine.map(x => [x.id, deviceLabel(x, devices)]).sort((a, b) => a[1].localeCompare(b[1]))];
      if (want && !chosen) opts.push([want, "A device that’s not connected"]);
      if (document.activeElement !== s && Date.now() - side.sent > 1500) {
        const sig = JSON.stringify(opts);
        if (sig !== side.sig) { side.sig = sig; s.textContent = ""; for (const [v, t] of opts) { const o = el("option", "", t); o.value = v; s.appendChild(o); } }
        s.value = want; s.title = chosen ? chosen.name : "";
      }
      const real = what === "output" ? (now.active ? now.device : null) : now.recording;
      if (chosen && real && real !== chosen.name) off = what === "output" ? `Still playing on ${real}.` : `Still listening to ${real}.`;
    }
    if (!off) since = 0; else if (!since) since = Date.now();
    const show = since && Date.now() - since > 4000;
    hint.classList.toggle("hidden", !show);
    if (show) hint.textContent = `${off} Restart ${now.name}, or set its own audio settings to “Default”.`;
  } };
}

/* ---- the devices themselves: which one Windows plays to, which one it gives
   to calls, and their own volume (Hellrider's own three are set in Settings).
   Rows are built once and updated in place, so a push never pulls a slider
   out from under the pointer. */
const CHANNEL_COLOR = { Music: "crimson", Chat: "azure", System: "steel", Game: "moss", Mic: "amber" };
function renderDevices() {
  const box = $("#mx-devices"), d = mx.data, devices = (d && d.devices) || [];
  for (const n of [...box.querySelectorAll(":scope > .set-note, :scope > .mx-group")]) n.remove();
  if (!devices.length) {
    for (const [, r] of mx.devs) r.row.remove();
    mx.devs.clear();
    box.appendChild(el("div", "set-note", (d && d.device_error) || "Reading the device list…"));
    return;
  }
  if (d.device_error) box.insertBefore(el("div", "set-note warn", d.device_error), box.firstChild);
  const seen = new Set();
  let at = null;                                   // insert position: keeps the groups in order
  for (const [kind, label] of [["playback", "Playing to"], ["recording", "Recording from"]]) {
    const mine = devices.filter(x => x.kind === kind).sort((a, b) => (b.default - a.default) || a.name.localeCompare(b.name));
    if (!mine.length) continue;
    const head = el("div", "mx-group", label);
    box.insertBefore(head, at ? at.nextSibling : box.firstChild);
    at = head;
    for (const dev of mine) {
      seen.add(dev.id);
      let r = mx.devs.get(dev.id);
      if (!r) { r = deviceRow(dev); mx.devs.set(dev.id, r); }
      if (at.nextSibling !== r.row) box.insertBefore(r.row, at.nextSibling);   // moving a node blurs it
      at = r.row;
      r.update(dev);
    }
  }
  for (const [id, r] of mx.devs) if (!seen.has(id)) { r.row.remove(); mx.devs.delete(id); }
}
function deviceRow(dev) {
  const row = el("div", "mx-row mx-dev");
  row.dataset.color = CHANNEL_COLOR[dev.channel] || (dev.kind === "recording" ? "violet" : "teal");
  const cap = el("div", "mx-cap", (dev.name || "?").slice(0, 2).toUpperCase());
  const name = el("div", "mx-name"); const nm = el("span", "", dev.name); name.appendChild(nm);
  const chips = el("div", "mx-chips");
  const def = el("button", "mx-chip", "default"), com = el("button", "mx-chip", "calls");
  chips.append(def, com);
  const vol = el("div", "mx-vol");
  const rng = document.createElement("input"); rng.type = "range"; rng.min = 0; rng.max = 100; rng.step = 1;
  rng.setAttribute("aria-label", `${dev.name} volume`);
  const v = el("span", "v", "—");
  const fill = () => rng.style.setProperty("--fill", `${rng.value}%`);
  const push = throttle(val => api("/api/mixer/device", "PUT", { id: dev.id, volume: val }), 80);
  let dragging = false;
  rng.addEventListener("pointerdown", () => { dragging = true; });
  addEventListener("pointerup", () => { dragging = false; });
  addEventListener("pointercancel", () => { dragging = false; });
  rng.addEventListener("input", () => { v.textContent = rng.value; fill(); push(Number(rng.value)); });
  vol.append(rng, v);
  const mute = el("div", "mx-mute");
  const mb = iconBtn("mxmute", UI.vol, "Mute this device", () => api("/api/mixer/device", "PUT", { id: dev.id, mute: !row.classList.contains("muted") }));
  mute.appendChild(mb);
  row.append(cap, name, chips, vol, mute);
  const set = (body, what) => api("/api/mixer/device", "PUT", { id: dev.id, ...body }).then(r => { if (r && r.ok) toast(what, "", 2500); });
  const update = d2 => {
    nm.textContent = d2.name;
    def.classList.toggle("on", !!d2.default);
    com.classList.toggle("on", !!d2.comms);
    def.title = d2.default ? "Windows already uses this one" : `Make “${d2.name}” the device Windows ${d2.kind === "playback" ? "plays to" : "records from"}`;
    com.title = d2.comms ? "Windows already gives calls to this one" : `Give calls (Discord, Teams…) to “${d2.name}”`;
    def.onclick = () => { if (!d2.default) set({ default: true }, `${d2.name} is now the default`); };
    com.onclick = () => { if (!d2.comms) set({ comms: true }, `Calls now use ${d2.name}`); };
    row.classList.toggle("muted", !!d2.mute);
    mb.classList.toggle("on", !!d2.mute);
    mb.title = d2.mute ? "Unmute this device" : "Mute this device";
    rng.disabled = d2.volume == null;
    if (!dragging && document.activeElement !== rng) { rng.value = d2.volume ?? 100; v.textContent = d2.volume == null ? "—" : String(d2.volume); fill(); }
  };
  return { row, update };
}

function renderRules() {
  const d = mx.data; const box = $("#mx-rules"); box.textContent = "";
  const rules = (d && d.rules) || {};
  if (!Object.keys(rules).length) { box.appendChild(el("div", "set-note", "No rules yet.")); return; }
  for (const [exe, rule] of Object.entries(rules)) {
    const row = el("div", "mx-rule");
    row.append(el("span", "pl-title", exe), el("span", "pl-sub", [rule.volume != null ? rule.volume + " %" : "", rule.mute != null ? (rule.mute ? "muted" : "unmuted") : "",
      ...[["output", "plays to"], ["input", "listens to"]].map(([k, t]) => { const x = rule[k] && (d.devices || []).find(y => y.id === rule[k]); return rule[k] ? `${t} ${x ? deviceLabel(x, d.devices) : "a device that’s not connected"}` : ""; })].filter(Boolean).join(" · ")));
    const rm = el("button", "mini-pill", "Remove"); rm.onclick = async () => { await api("/api/mixer/rule", "PUT", { exe, remove: true }); if (mx.data) delete mx.data.rules[exe]; renderRules(); };
    row.appendChild(rm); box.appendChild(row);
  }
}

/* ---- Session page */
const rt = { loaded: false, actions: [] };
function renderPrograms(list) {
  const box = $("#rt-programs"); box.textContent = "";
  if (!list.length) box.appendChild(el("p", "empty-note", "None yet. Approve one, and “Insert an action…” offers it for your routines."));
  for (const p of list) {
    const row = el("div", "mx-rule"), rm = el("button", "mini-pill", "Remove"); rm.setAttribute("aria-label", `Remove ${p.name}`);
    rm.onclick = async () => { const r = await api("/api/programs/" + p.id, "DELETE"); if (r && r.ok) { toast(`Routines can no longer open ${p.name}`); loadSession(); } };
    row.append(el("span", "pl-title", p.name), el("span", "pl-sub", p.there ? p.path : `not there any more: ${p.path}`), rm); box.appendChild(row);
  }
}
async function approveProgram() {
  const b = $("#rt-approve"); b.disabled = true; b.textContent = "Choose it in the Windows window…";
  const r = await api("/api/programs", "POST"); b.disabled = false; b.textContent = "Approve a program…";
  if (r && r.ok && r.added) { toast(`Routines can now open ${r.added}`); loadSession(); }
}
async function loadSession() {
  const [r, mine] = await Promise.all([api("/api/routines"), api("/api/programs")]); if (!r) return;
  const programs = (mine && mine.programs) || [], opens = programs.map(p => `open "${p.name}"`);
  renderPrograms(programs); $("#rt-approve").onclick = approveProgram;
  rt.actions = r.actions;
  if (!rt.loaded) { $("#rt-start").value = r.start; $("#rt-end").value = r.end; rt.loaded = true; }
  const acts = $("#rt-actions"); acts.textContent = "";
  for (const [code, desc] of r.actions) { acts.append(el("code", "", code), el("span", "", desc)); }
  for (const which of ["start", "end"]) {
    const pick = $(`#rt-pick-${which}`); pick.textContent = "";
    const first = el("option", "", "Insert an action…"); first.value = ""; pick.appendChild(first);
    for (const code of [...opens, ...r.actions.map(a => a[0]).filter(a => !a.startsWith("open \""))]) { const o = el("option", "", code); o.value = code; pick.appendChild(o); }
    pick.onchange = () => { if (!pick.value) return; const ta = $(`#rt-${which}`); const v = ta.value.replace(/\s*$/, ""); ta.value = (v ? v + "\n" : "") + pick.value + "\n"; pick.value = ""; ta.focus(); };
    $(`#rt-save-${which}`).onclick = async () => { await api("/api/routines", "PUT", { [which]: $(`#rt-${which}`).value }); toast(`${which === "start" ? "Start" : "End"} routine saved`); };
    $(`#rt-test-${which}`).onclick = () => runRoutine(which, $(`#rt-${which}`).value);
    $(`#rt-run-${which}`).onclick = async () => { await api("/api/routines", "PUT", { [which]: $(`#rt-${which}`).value }); runRoutine(which); };
  }
  renderRoutineLog();
}
async function runRoutine(which, text) {
  const r = await api("/api/routines/run", "POST", text === undefined ? { name: which } : { name: which, text });
  if (r && r.ok) toast(`${which === "start" ? "Start" : "End"} session — running…`, "", 3000);
}
function renderRoutineLog() {
  const st = state.engine && state.engine.routine; if (!st || !st.name) return;
  const box = $(`#rt-log-${st.name}`); if (!box) return;
  const other = $(`#rt-log-${st.name === "start" ? "end" : "start"}`); if (other) other.classList.add("hidden");
  box.classList.remove("hidden"); box.textContent = "";
  for (const s_ of st.steps) { const line = el("div", s_.status, `${s_.status === "ok" ? "✓" : s_.status === "failed" ? "✗" : "…"} ${s_.line}${s_.detail ? "   — " + s_.detail : ""}`); box.appendChild(line); }
  if (!st.steps.length) box.appendChild(el("div", "running", "…"));
  if (!st.running) box.appendChild(el("div", "", `done: ${st.steps.filter(x => x.status === "ok").length}/${st.steps.length} ok`));
}

/* ---------------------------------------------------------------- sheets / tabs / scenes column */

const sheetOpen = () => $$(".sheet").some(s => !s.classList.contains("hidden"));
const closers = [];                                       // what an open sheet has to put back
function openSheet(id) {
  closeSheets();
  document.body.classList.add("sheet-open");
  $("#scrim").classList.remove("hidden"); $(`#${id}`).classList.remove("hidden");
  if (id === "settings") renderSettings();
  if (id === "diag") { renderDiag(); diagTimer = setInterval(renderDiag, 2500); }
}
function closeSheets() {
  for (const f of closers.splice(0)) f();
  document.body.classList.remove("sheet-open");
  $("#scrim").classList.add("hidden"); $$(".sheet").forEach(s => s.classList.add("hidden"));
  if (diagTimer) { clearInterval(diagTimer); diagTimer = null; }
}
function setTab(t) {
  state.tab = t; prefs.set("hr.tab", t);
  $$(".seg").forEach(b => b.classList.toggle("seg-on", b.dataset.tab === t));
  $("#panel-voices").classList.toggle("tab-on", t === "voices");
  $("#panel-sounds").classList.toggle("tab-on", t === "sounds");
  $("#panel-scenes").classList.toggle("tab-on", t === "scenes");
}
function setScenesOpen(on) {
  prefs.set("hr.scenesOpen", on ? "1" : "0");
  $("#main").classList.toggle("scenes-open", on);
}
function toggleScenes() {
  if (isDesktop()) setScenesOpen(!$("#main").classList.contains("scenes-open"));
  else setTab(state.tab === "scenes" ? "voices" : "scenes");
}
function applyTextSize() { document.documentElement.dataset.text = prefs.get("hr.text", ""); }
/* themes.css has the look of each; the swatches here are for the chooser:
   ground, surface, track, text, accent, solo, mute, safe. */
const STYLES = [["clay", "Clay", "soft pastel shapes"], ["neu", "Neumorphic", "one matte surface"],
                ["glass", "Glass", "frosted panels, vivid backdrop"], ["liquid", "Liquid glass", "glass controls, solid content"]];
const THEMES = [["styx", "River Styx", "cold black, cyan"], ["engine", "Infernal Engine", "brass, rust and teal"],
                ["ichor", "Demon Ichor", "neon on violet black"], ["adamantine", "Adamantine", "bare metal, cobalt"],
                ["elturel", "Elturel", "daylight"],
                ["midnight", "Midnight", "blue-black"], ["avernus", "Avernus", "ember and blood"], ["graphite", "Graphite", "neutral grey"]];
const PALETTES = {
  styx: ["#0f1115", "#1a1e24", "#2b313b", "#f3f4f6", "#38bdf8", "#f59e0b", "#ef4444", "#10b981"],
  engine: ["#1e1b18", "#2e2924", "#423b34", "#ede8e2", "#2a8c82", "#d99b26", "#e05a2b", "#4ade80"],
  ichor: ["#0b0914", "#17132b", "#282147", "#f8fafc", "#00f0ff", "#facc15", "#ff2a85", "#b8ff00"],
  adamantine: ["#141414", "#242424", "#383838", "#ffffff", "#3b82f6", "#facc15", "#f97316", "#22c55e"],
  elturel: ["#f4f5f7", "#ffffff", "#d1d5db", "#111827", "#2563eb", "#d97706", "#dc2626", "#16a34a"],
  midnight: ["#1a2230", "#263142", "#3a4960", "#f4f7fb", "#49b4ee", "#d3a83e", "#f5738a", "#3fc97a"],
  avernus: ["#26161a", "#3b2327", "#57353b", "#fbf3ee", "#f58a51", "#dfae4c", "#e5484d", "#3fc97a"],
  graphite: ["#202225", "#303438", "#474d54", "#f5f6f7", "#49b4ee", "#d3a83e", "#f5738a", "#3fc97a"],
};
function themeNow() {
  const theme = prefs.get("hr.theme", ""), style = prefs.get("hr.style", "");
  return { theme: PALETTES[theme] ? theme : "styx", style: STYLES.some(s => s[0] === style) ? style : "clay" };
}
/* The deck's keys follow the icons and the theme of this PC (app/deckplugin.py). A theme
   chosen before the deck could is told once, by Hellrider's own window. */
let toldTheme = false;
function deckLook(deck) {
  if (!deck) return;
  if (!PHONE || !prefs.get("hr.icons", "")) useIcons(deck.icons);
  if (!deck.theme && !toldTheme && window.chrome?.webview) { toldTheme = true; api("/api/settings", "PUT", { deck: { theme: themeNow().theme } }); }
}
function applyTheme() {
  const root = document.documentElement, now = themeNow();
  root.dataset.theme = now.theme; root.dataset.style = now.style;
  meters.ctx.clear(); meters.last.clear();                  // what is drawn on a canvas does not follow by itself
  document.querySelectorAll("canvas").forEach(c => c.repaint && c.repaint());
  syncTopbarHeight();
  /* the browser's bar on a phone, the title bar of Hellrider's own window */
  const ground = PALETTES[now.theme][0];
  document.querySelector('meta[name="theme-color"]').content = ground;
  try { window.chrome?.webview?.postMessage("caption " + (isTestVersion(state.engine && state.engine.update) ? "#1f5fd0" : ground)); } catch {}
}

/* ---------------------------------------------------------------- keyboard */

function initKeys() {
  document.addEventListener("keydown", e => {
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "SELECT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    if (k === "Escape") { e.preventDefault(); if (closePop()) return; if (sheetOpen()) closeSheets(); else api("/api/sounds/stop-all", "POST"); return; }
    if (k === " " && t && t.closest && t.closest("button, [role=button], summary, a")) return;     // it presses that
    if (k === " " && !isLite() && document.body.classList.contains("no-voice")) { e.preventDefault(); playPause(); return; }
    if (k === " ") { e.preventDefault(); api("/api/bypass", "POST"); return; }
    if (!appShown("hellrider")) return;                      // the rest belongs to the voice changer
    const kl = k.toLowerCase();
    if (kl === "p") { api("/api/preview", "POST", { on: !(state.engine?.preview.on) }); return; }
    if (kl === "m") { api("/api/morph", "POST", { on: !(state.engine?.morph) }); return; }
    if (kl === "s") { toggleScenes(); return; }
    if (/^[1-9]$/.test(k)) {
      const p = state.presets.filter(x => x.favourite)[Number(k) - 1];
      if (!p) return;
      const on = state.engine && !state.engine.bypass && state.engine.active_preset === p.id;
      api(`/api/preset/${p.id}/${on ? "deactivate" : "activate"}`, "POST");
    }
  });
}

/* ---------------------------------------------------------------- boot */

function init() {
  useIcons(prefs.get("hr.icons", ""));
  if (location.search) history.replaceState(null, "", location.pathname);
  applyTextSize();
  $$(".seg").forEach(b => b.onclick = () => setTab(b.dataset.tab));
  setTab(prefs.get("hr.tab", "voices"));
  applyTheme();
  $$(".apptab[data-app]").forEach(b => b.onclick = () => setAppTab(b.dataset.app));
  $$("#mu-views .seg").forEach(b => b.onclick = () => setPlayerView(b.dataset.view));
  setPlayerView(prefs.get("hr.playerView", "now"));
  $("#tabs-more").onclick = () => { const b = $("#tabs-more"); openPop(b, "Tabs", el("div", "pop-title", "Show on this device"), ...appSwitches()); };
  initMusic();
  setAppTab(prefs.get("hr.app", "music"));
  applyEdition();
  setScenesOpen(prefs.get("hr.scenesOpen", "0") === "1");
  initUpload();
  initKeys();
  syncTopbarHeight();
  window.addEventListener("resize", syncTopbarHeight);
  new ResizeObserver(syncTopbarHeight).observe($("#topbar"));      // it also grows by itself: a late font, a tab that is switched on

  $("#out-vol").oninput = e => { const v = Number(e.target.value); outSent = Date.now(); showOut(v); pushOut(v); };
  $("#out-mute").onclick = () => api("/api/output", "PUT", { mute: !state.engine?.output?.muted });
  $("#bypass").onclick = () => { buzz(12); api("/api/bypass", "POST"); };
  $("#stopall").onclick = () => { buzz(20); api("/api/sounds/stop-all", "POST"); };
  $("#preview").onclick = () => api("/api/preview", "POST", { on: !(state.engine?.preview.on) });
  $("#morph").onclick = () => api("/api/morph", "POST", { on: !(state.engine?.morph) });
  $("#gear").onclick = () => openSheet("settings");
  $("#statusdot").onclick = $("#health").onclick = () => { if (!PHONE) openSheet("diag"); };
  $("#offline").onclick = reconnectNow; $("#offline").title = "Tap to reconnect now";
  $("#health").onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSheet("diag"); } };
  $("#scrim").onclick = closeSheets;
  $$(".sheet-close").forEach(b => b.onclick = closeSheets);
  $("#open-scenes").onclick = () => setScenesOpen(true);
  $("#close-scenes").onclick = () => setScenesOpen(false);
  $("#addscene").onclick = async () => {
    const r = await api("/api/scenes", "POST", { name: "New scene", preset: state.engine?.active_preset || null });
    if (r && r.ok) { state.openScene = r.scene.id; toast("Scene created — give it a name and pick its sounds"); }
  };

  if (!PHONE) api("/api/state").then(s => { if (s) onState(s); });
  connectWS();
  if (!PHONE) api("/api/deck").then(d => { if (d && d.installed && d.installed !== d.version) toast("Your Ulanzi keys need an update before they work with this Hellrider: gear > System > Ulanzi deck.", "warning", 20000); });
}

init();
