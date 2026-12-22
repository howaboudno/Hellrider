/* The GoXLR tab when Hellrider runs the GoXLR itself (app/goxlr_native).
   Loaded before app.js and sharing its helpers (el, api, toast, throttle,
   sliderRow, field, makeSwitch, confirmBtn, askRow), which it only uses once
   the page runs. One panel of state comes from /api/goxlr/panel; every change
   goes to /api/goxlr/do. */
"use strict";

const gx = { d: null, rev: -1, sig: "", tab: null, busy: false, updaters: [], open: new Set(), fetching: false, again: false, level: null };

const GX_TABS = [["mixer", "Mixer"], ["mic", "Microphone"], ["routing", "Routing"], ["lights", "Lights"], ["profiles", "Profiles"]];
const GX_CH = { Mic: "Microphone", LineIn: "Line in", Console: "Console", System: "System", Game: "Game", Chat: "Voice chat",
  Sample: "Samples", Music: "Music", Headphones: "Headphones", LineOut: "Line out" };
const GX_IN = { Microphone: "Microphone", Samples: "Samples", Chat: "Voice chat", LineIn: "Line in" };
const GX_FN = { All: "Everywhere", ToStream: "In the stream", ToVoiceChat: "In voice chat", ToPhones: "In my headphones",
  ToLineOut: "On line out", ToStream2: "In stream mix 2", ToStreams: "In both stream mixes" };
const GX_OUT = [["Headphones", "Headphones"], ["ChatMic", "Voice chat"], ["BroadcastMix", "Stream"], ["StreamMix2", "Stream 2"], ["LineOut", "Line out"], ["Sampler", "Sampler"]];
const GX_GATE_MS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180, 190, 200, 250, 300, 350, 400, 450, 500,
  550, 600, 650, 700, 750, 800, 850, 900, 950, 1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900, 2000];
const GX_RATIO = ["1.0", "1.1", "1.2", "1.4", "1.6", "1.8", "2.0", "2.5", "3.2", "4.0", "5.6", "8.0", "16", "32", "64"];
const GX_ATTACK = [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20, 23, 26, 30, 35, 40];
const GX_RELEASE = [0, 15, 25, 35, 45, 55, 65, 75, 85, 100, 115, 140, 170, 230, 340, 680, 1000, 1500, 2000, 3000];
const GX_STYLE = [["GRADIENT_METER", "Gradient, moves with the sound"], ["METER", "Two colours, moves with the sound"], ["GRADIENT", "Gradient"], ["TWO COLOR", "Two colours"]];
const GX_ANIM = { None: "Off", RetroRainbow: "Retro rainbow", RainbowDark: "Rainbow, dark", RainbowBright: "Rainbow, bright", Simple: "Simple" };

const gxDo = (what, args = {}) => api("/api/goxlr/do", "POST", { do: what, ...args });
const gxPct = v => `${Math.round(v * 100 / 255)} %`;
const gxShown = () => document.body.dataset.app === "goxlr" && !document.hidden;

/* ---- data in */

function gxOpen() { gx.rev = -1; gxFetch(); }
function gxOnState(s) {
  if (s && s.native && gxShown() && s.rev !== gx.rev) gxFetch();
}
async function gxFetch() {
  if (gx.fetching) { gx.again = true; return; }
  gx.fetching = true;
  const d = await api("/api/goxlr/panel");
  gx.fetching = false;
  if (d && d.native) { gx.d = d; gx.rev = d.rev; gxRender(); }
  if (gx.again) { gx.again = false; setTimeout(gxFetch, 60); }
}

/* ---- drawing: rebuilt only when something other than a volume changed,
   and never under a finger that is holding a control */

function gxSig(d) {
  return gx.tab + JSON.stringify({ ...d, rev: 0, volumes: 0, faders: Object.fromEntries(Object.entries(d.faders || {}).map(([k, v]) => [k, { ...v, volume: 0 }])) });
}
function gxRender() {
  const box = $("#gx-native"), d = gx.d;
  if (!d) return;
  if (!gx.tab) gx.tab = prefs.get("hr.gx", "mixer");
  if (!GX_TABS.some(t => t[0] === gx.tab)) gx.tab = "mixer";
  const typing = box.contains(document.activeElement) && /^(SELECT|INPUT)$/.test(document.activeElement.tagName)
    && document.activeElement.type !== "range" && document.activeElement.type !== "checkbox";
  if (gx.busy || typing) return;
  const sig = gxSig(d);
  if (sig === gx.sig) { gx.updaters.forEach(f => f(d)); return; }
  gx.sig = sig;
  const focus = box.contains(document.activeElement) ? document.activeElement.dataset.k : null;
  gx.updaters = [];
  clearInterval(gx.level); gx.level = null;
  box.textContent = "";
  if (!d.connected) { box.appendChild(gxAbsent(d)); return; }
  const tabs = el("div", "gx-tabs"); tabs.setAttribute("role", "tablist");
  for (const [id, label] of GX_TABS) {
    const b = el("button", "set-tab" + (id === gx.tab ? " on" : ""), label);
    b.dataset.k = "tab-" + id; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", id === gx.tab);
    b.onclick = () => { gx.tab = id; prefs.set("hr.gx", id); gxRender(); };
    tabs.appendChild(b);
  }
  tabs.appendChild(el("span", "panel-hint", `${d.profile} · ${d.mic_profile}`));
  box.appendChild(tabs);
  ({ mixer: gxMixer, mic: gxMic, routing: gxRouting, lights: gxLights, profiles: gxProfiles })[gx.tab](box, d);
  box.querySelectorAll("input,select,button,summary").forEach((n, i) => { if (!n.dataset.k) n.dataset.k = gx.tab + i; });
  if (focus) { const n = box.querySelector(`[data-k="${focus}"]`); if (n) n.focus({ preventScroll: true }); }
}
document.addEventListener("pointerdown", e => { if (e.target.closest && e.target.closest("#gx-native input[type=range]")) gx.busy = true; });
for (const ev of ["pointerup", "pointercancel"]) document.addEventListener(ev, () => { if (gx.busy) setTimeout(() => { gx.busy = false; gxFetch(); }, 250); });
document.addEventListener("focusout", e => { if (e.target.closest && e.target.closest("#gx-native")) setTimeout(gxRender, 80); });

function gxAbsent(d) {
  const { panel, body } = gxPanel("GoXLR");
  body.append(el("div", "gx-absent", d.error || "The GoXLR is not connected."),
    el("div", "set-note", "Hellrider keeps trying by itself."));
  return panel;
}

/* ---- pieces */

function gxPanel(title, hint) {
  const panel = el("div", "panel"), head = el("div", "panel-head"), body = el("div", "page-body");
  const rail = el("span", "panel-rail"); rail.setAttribute("aria-hidden", "true");
  head.append(rail, el("h2", "", title));
  if (hint) head.appendChild(el("span", "panel-hint", hint));
  panel.append(head, body);
  return { panel, head, body };
}
function gxSelect(options, current, label, onPick) {
  const s = document.createElement("select"); s.setAttribute("aria-label", label);
  for (const [v, text] of options) { const o = el("option", "", text); o.value = v; o.selected = v === current; s.appendChild(o); }
  s.onchange = () => { const v = s.value; s.blur(); onPick(v); };
  return s;
}
function gxMore(id, label, ...children) {
  const m = document.createElement("details"); m.className = "set-more";
  m.open = gx.open.has(id);
  m.ontoggle = () => { m.open ? gx.open.add(id) : gx.open.delete(id); };
  m.append(el("summary", "", label), ...children);
  return m;
}
function gxSlider(label, value, min, max, fmt, send, step = 1) {
  return sliderRow(label, { min, max, step, value, fmt, onInput: throttle(send, 120) });
}
function gxColour(value, label, send) {
  const c = document.createElement("input"); c.type = "color"; c.className = "gx-colour"; c.value = value;
  c.title = label; c.setAttribute("aria-label", label);
  c.onchange = () => { const v = c.value; c.blur(); send(v); };
  return c;
}
function gxRow(label, ...controls) {
  const r = el("div", "set-row"); r.appendChild(el("label", "", label));
  const w = el("div", "gx-ctl"); w.append(...controls); r.appendChild(w);
  return r;
}
function gxVolume(channel, label, value) {
  const row = gxSlider(label, value, 0, 255, gxPct, v => gxDo("volume", { channel, value: v }));
  gx.updaters.push(d => row.set(d.volumes[channel]));
  return row;
}

/* ---- Mixer */

function gxMixer(box, d) {
  const grid = el("div", "gx-strips");
  for (const f of "ABCD") {
    const i = d.faders[f];
    const { panel, head, body } = gxPanel(`Fader ${"ABCD".indexOf(f) + 1}`);
    const mute = el("button", "mini-pill" + (i.muted ? " danger armed" : ""), i.muted ? "Muted" : "Mute");
    mute.setAttribute("aria-pressed", !!i.muted); mute.dataset.k = "mute" + f;
    mute.title = i.muted ? (i.muted === "All" ? "Muted everywhere" : `Muted: ${GX_FN[i.muted].toLowerCase()}`) : `Mutes: ${GX_FN[i.mute_function].toLowerCase()}`;
    mute.onclick = () => gxDo("mute", { fader: f });
    head.appendChild(mute);
    body.append(
      gxSelect(d.fader_channels.map(c => [c, GX_CH[c]]), i.channel, `Channel on fader ${f}`, v => gxDo("fader", { fader: f, channel: v })),
      gxVolume(i.channel, "Volume", i.volume),
      gxMore("fader" + f, "Mute button", field("A tap mutes it", gxSelect(d.mute_functions.map(x => [x, GX_FN[x]]), i.mute_function, `What the mute button on fader ${f} does`, v => gxDo("mute_function", { fader: f, function: v }))),
        el("div", "set-note", "Holding the button always mutes everywhere.")));
    grid.appendChild(panel);
  }
  box.appendChild(grid);

  const low = el("div", "gx-two");
  const mic = gxPanel("Mic mute");
  const mm = el("button", "mini-pill" + (d.cough.muted ? " danger armed" : ""), d.cough.muted ? "Muted" : "Mute");
  mm.setAttribute("aria-pressed", !!d.cough.muted); mm.dataset.k = "micmute"; mm.onclick = () => gxDo("mic_mute");
  mic.head.appendChild(mm);
  mic.body.append(
    gxRow("The button on the GoXLR", gxSelect([["hold", "Mutes while held"], ["toggle", "Switches on and off"]], d.cough.toggle ? "toggle" : "hold", "How the mic mute button works", v => gxDo("cough", { toggle: v === "toggle" }))),
    gxRow("It mutes the mic", gxSelect(d.mute_functions.map(x => [x, GX_FN[x]]), d.cough.mute_function, "Where the mic mute button mutes", v => gxDo("cough", { function: v }))),
    gxRow("Muting voice chat also takes your mic out of it", makeSwitch(d.options.chat_mute_mutes_mic_to_chat, v => gxDo("option", { name: "chat_mute_mutes_mic_to_chat", value: v }))),
    gxMore("hold", "Fine-tune", gxSlider("A hold takes", d.options.hold_delay, 100, 1500, v => `${v} ms`, v => gxDo("option", { name: "hold_delay", value: v }), 50)));
  low.appendChild(mic.panel);

  const onFaders = Object.values(d.faders).map(x => x.channel);
  const rest = gxPanel("Other channels", "not on a fader");
  d.fader_channels.filter(c => !onFaders.includes(c)).forEach(c => rest.body.appendChild(gxVolume(c, GX_CH[c], d.volumes[c])));
  low.appendChild(rest.panel);
  box.appendChild(low);
}

/* ---- Microphone */

function gxMic(box, d) {
  const m = d.mic, set = name => v => gxDo("mic", { name, value: v });
  const col = el("div", "gx-two");

  const mic = gxPanel("Microphone");
  const bar = el("div", "gx-level"), fill = el("i"), txt = el("span", "param-value", "—");
  bar.appendChild(fill);
  const lrow = el("div", "param"); lrow.append(el("span", "param-label", "Level now"), bar, txt);
  mic.body.append(lrow,
    gxSlider("Gain", m.gain, 0, 72, v => `${v} dB`, set("gain")),
    gxRow("Connection", gxSelect([["Dynamic", "XLR, dynamic"], ["Condenser", "XLR, condenser (48 V)"], ["Jack", "3.5 mm jack"]], m.type, "Kind of microphone", v => {
      if (v === "Condenser" && !confirm("This sends 48 volts to the microphone. Only do this with a condenser microphone. Continue?")) { gx.sig = ""; gxRender(); return; }
      gxDo("mic", { name: "type", value: v });
    })),
    gxSlider("De-esser", m.deess, 0, 100, v => v ? `${v} %` : "off", set("deess")),
    gxSlider("Bleep volume", m.bleep, -34, 0, v => `${v} dB`, set("bleep")));
  gx.level = setInterval(async () => {
    if (!gxShown() || gx.tab !== "mic") return;
    const r = await fetch("/api/goxlr/mic-level").then(x => x.json()).catch(() => null);
    if (!r || r.db == null) return;
    fill.style.width = `${Math.max(0, (r.db + 72) / 72 * 100)}%`; txt.textContent = `${Math.round(r.db)} dB`;
    if (gateMark) gateMark.style.left = `${(thr() + 72) / 72 * 100}%`;
  }, 250);
  const gateMark = el("b"); gateMark.title = "The noise gate opens here"; bar.appendChild(gateMark);
  const thr = () => Number(gate.body.querySelector("input[type=range]").value);

  const gate = gxPanel("Noise gate", "silences the mic between words");
  gate.body.append(
    gxSlider("Opens above", m.gate_threshold, -59, 0, v => `${v} dB`, set("gate_threshold")),
    gxSlider("Silences by", m.gate_attenuation, 0, 100, v => `${v} %`, set("gate_attenuation")),
    gxMore("gate", "Fine-tune",
      gxSlider("Opens in", m.gate_attack, 0, 45, v => `${GX_GATE_MS[v]} ms`, set("gate_attack")),
      gxSlider("Closes in", m.gate_release, 0, 45, v => `${GX_GATE_MS[v]} ms`, set("gate_release"))));

  const comp = gxPanel("Compressor", "evens out loud and quiet");
  comp.body.append(
    gxSlider("Starts above", m.comp_threshold, -40, 0, v => `${v} dB`, set("comp_threshold")),
    gxSlider("Strength", m.comp_ratio, 0, 14, v => `${GX_RATIO[v]} : 1`, set("comp_ratio")),
    gxSlider("Make-up gain", m.comp_makeup, -6, 24, v => `${v} dB`, set("comp_makeup")),
    gxMore("comp", "Fine-tune",
      gxSlider("Reacts in", m.comp_attack, 0, 19, v => `${GX_ATTACK[v]} ms`, set("comp_attack")),
      gxSlider("Lets go in", m.comp_release, 0, 19, v => `${GX_RELEASE[v]} ms`, set("comp_release"))));

  const eq = gxPanel("Equaliser");
  const hz = v => v >= 1000 ? `${(v / 1000).toFixed(1)} kHz` : `${Math.round(v)} Hz`;
  m.eq.forEach((b, i) => eq.body.appendChild(gxSlider(hz(b.freq), b.gain, -9, 9, v => `${v > 0 ? "+" : ""}${v} dB`, v => gxDo("eq", { band: i, gain: v }))));
  const fr = gxMore("eq", "Fine-tune");
  m.eq.forEach((b, i) => fr.appendChild(gxSlider(`Band ${i + 1}`, b.freq, b.lo, b.hi, hz, v => gxDo("eq", { band: i, freq: v }))));
  eq.body.appendChild(fr);

  const left = el("div", "gx-col"), right = el("div", "gx-col");
  left.append(mic.panel, eq.panel); right.append(gate.panel, comp.panel);
  col.append(left, right); box.appendChild(col);
}

/* ---- Routing */

function gxRouting(box, d) {
  const { panel, body } = gxPanel("Routing", "who hears what");
  const wrap = el("div", "gx-scroll"), t = document.createElement("table"); t.className = "gx-routes";
  const hr = t.createTHead().insertRow(); hr.appendChild(el("td"));
  for (const [, label] of GX_OUT) { const th = el("th", "", label); th.scope = "col"; hr.appendChild(th); }
  const tb = t.createTBody(), follow = d.options.vod_mode === "StreamNoMusic";
  for (const [inp, outs] of Object.entries(d.routing)) {
    const r = tb.insertRow(), th = el("th", "", GX_IN[inp] || inp); th.scope = "row"; r.appendChild(th);
    for (const [out, label] of GX_OUT) {
      const b = el("button", "gx-route" + (outs[out] ? " on" : ""), outs[out] ? "✓" : ""); b.dataset.color = "azure";
      b.dataset.k = `r-${inp}-${out}`;
      b.setAttribute("aria-pressed", outs[out]); b.setAttribute("aria-label", `${GX_IN[inp] || inp} to ${label}`);
      if (inp === "Chat" && out === "ChatMic") { b.disabled = true; b.title = "Voice chat cannot be sent back to itself"; }
      if (out === "StreamMix2" && follow) {
        const on = inp !== "Music" && outs.BroadcastMix;
        b.disabled = true; b.title = "Follows the stream, without music"; b.classList.toggle("on", on); b.textContent = on ? "✓" : "";
      }
      if (out === "Headphones" && d.monitor !== "Headphones") { b.disabled = true; b.title = "Your headphones listen to another mix"; }
      b.onclick = () => gxDo("route", { input: inp, output: out, on: !outs[out] });
      r.insertCell().appendChild(b);
    }
  }
  wrap.appendChild(t);
  body.append(wrap, el("div", "set-note", "Hellrider listens to your microphone on Voice chat, so leave Microphone → Voice chat on."),
    gxRow("Stream 2 follows the stream, without music", makeSwitch(follow, v => gxDo("option", { name: "vod_mode", value: v ? "StreamNoMusic" : "Routable" }))));
  if (d.submix) body.appendChild(el("div", "set-note", "This profile uses submixes. They work, but cannot be changed here."));
  box.appendChild(panel);
}

/* ---- Lights */

function gxLights(box, d) {
  const col = el("div", "gx-two");
  const fd = gxPanel("Faders");
  for (const f of "ABCD") {
    const i = d.faders[f];
    const all = el("button", "mini-pill", "Use on all"); all.onclick = () => gxDo("fader_light", { faders: "ABCD", top: i.top, bottom: i.bottom, style: i.style });
    fd.body.appendChild(gxRow(GX_CH[i.channel],
      gxColour(i.top, `${GX_CH[i.channel]}: top colour`, v => gxDo("fader_light", { faders: f, top: v })),
      gxColour(i.bottom, `${GX_CH[i.channel]}: bottom colour`, v => gxDo("fader_light", { faders: f, bottom: v })),
      gxSelect(GX_STYLE, i.style, `${GX_CH[i.channel]}: style`, v => gxDo("fader_light", { faders: f, style: v })), all));
  }
  const bt = gxPanel("Buttons", "on, and second colour");
  const rows = [..."ABCD"].map((f, n) => [`mute${n + 1}`, `Mute, ${GX_CH[d.faders[f].channel].toLowerCase()}`]).concat([["muteChat", "Mic mute"], ["swear", "Bleep"]]);
  for (const [t, label] of rows) {
    const l = d.lights[t];
    bt.body.appendChild(gxRow(label,
      gxColour(l.one, `${label}: colour when on`, v => gxDo("light", { target: t, index: 0, colour: v })),
      gxColour(l.two, `${label}: second colour`, v => gxDo("light", { target: t, index: 1, colour: v })),
      gxSelect([["DIMMED", "Off: dimmed"], ["COLOUR2", "Off: second colour"], ["DIMMEDCOLOUR2", "Off: second, dimmed"]], l.off, `${label}: when off`, v => gxDo("off_style", { target: t, style: v }))));
  }
  bt.body.appendChild(gxRow("Logo", gxColour(d.lights.logoX.one, "Logo colour", v => gxDo("light", { target: "logoX", index: 0, colour: v }))));
  const left = el("div", "gx-col"); left.appendChild(fd.panel);
  if (d.animation.supported) {
    const a = d.animation, an = gxPanel("Light effect");
    an.body.appendChild(gxSelect(d.animation_modes.map(m => [m, GX_ANIM[m] || m]).sort((x, y) => (y[0] === "None") - (x[0] === "None")), a.mode, "Light effect", v => gxDo("animation", { mode: v })));
    if (a.mode !== "None") an.body.append(
      gxSlider("Gradient", a.mod1, 0, 100, v => `${v} %`, v => gxDo("animation", { mod1: v })),
      gxSlider("Speed", a.mod2, 0, 100, v => `${v} %`, v => gxDo("animation", { mod2: v })));
    left.appendChild(an.panel);
  }
  col.append(left, bt.panel); box.appendChild(col);
}

/* ---- Profiles */

function gxProfiles(box, d) {
  const col = el("div", "gx-two");
  for (const [kind, title, hint, list, current] of [["profile", "Profile", "faders, routing and lights", d.profiles, d.profile], ["mic_profile", "Mic profile", "how your voice sounds", d.mic_profiles, d.mic_profile]]) {
    const { panel, body } = gxPanel(title, hint);
    body.appendChild(gxSelect(list.map(n => [n, n]), current, title, async v => {
      const r = await gxDo(kind, { name: v }); if (r && r.ok) toast(`Loaded ${v}`); gx.sig = ""; gxFetch();
    }));
    const ask = askRow("Name of the copy", "Save", async v => { const r = await gxDo("save_as", { kind, name: v }); if (r && r.ok) toast(`Saved as ${v}`); gxFetch(); });
    const acts = el("div", "ed-actions"), copy = el("button", "mini-pill", "Save a copy…");
    copy.onclick = () => ask.reveal("");
    acts.append(copy, confirmBtn("Undo changes…", "Undo everything since Hellrider started?", async () => { const r = await gxDo("revert", { kind }); if (r && r.ok) toast("Put back as it was"); gx.sig = ""; gxFetch(); }));
    body.append(acts, ask, el("div", "set-note", "Changes are saved by themselves after a few seconds."));
    col.appendChild(panel);
  }
  box.append(col, el("div", "set-note", `GoXLR Mini ${d.serial} · firmware ${d.firmware}`));
}
