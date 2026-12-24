/* The Session page. A routine is plain text, one step per line (app/routines.py);
   here each line is a box. The text stays what is saved and run: the boxes read it
   and write it, a line that nobody touches keeps every character, and "Edit as
   text" shows it. A line the boxes do not know stays a line. */
"use strict";

const rt = { loaded: false, saved: {}, rows: {}, past: { start: [], end: [] }, programs: [], profiles: null, hue: null };
const RT_BOTH = ["start", "end"];
const rtText = which => $(`#rt-${which}`);
const rtBoxes = () => prefs.get("hr.steps", "boxes") !== "text";

/* ---------------------------------------------------------------- lines */

/* the same reading as WORD in app/routines.py */
function stepWords(line) {
  const words = []; let tail = "";
  for (const m of line.matchAll(/"([^"]*)"(?!\S)|'([^']*)'(?!\S)|(#).*|(\S+)/g)) {
    if (m[3]) { tail = m[0]; break; }
    words.push(m[1] ?? m[2] ?? m[4]);
  }
  return { words, tail };
}
const quoted = s => { s = String(s).replace(/[\r\n]+/g, " ").trim(); return !s.includes('"') ? `"${s}"` : !s.includes("'") ? `'${s}'` : `"${s.replaceAll('"', "")}"`; };
const same = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();
/* how routines.py finds a name: the whole of it, or else a part */
const partly = (name, list) => list.some(x => x.toLowerCase().includes(name.trim().toLowerCase()));
const oneOf = (w, list) => w && list.includes(w.toLowerCase()) ? w.toLowerCase() : null;

/* ---------------------------------------------------------------- what a step can be */

const names = list => list.map(x => ({ v: x.name || x.title }));
const RT_FROM = {
  voices: () => [{ v: "dry", label: "Your own voice" }, ...names(state.presets)],
  sounds: () => names(state.sounds), scenes: () => names(state.scenes),
  playlists: () => names((music.data && music.data.playlists) || []),
  profiles: () => (rt.profiles || []).map(v => ({ v })),
  programs: () => names(rt.programs),
  lights: () => [{ v: "all", label: "Every lamp" }, ...rt.hue.rooms.map(r => ({ v: "room:" + r.name, label: r.name, group: "Rooms and zones" })), ...rt.hue.lamps.map(l => ({ v: "lamp:" + l.name, label: l.name, group: "Lamps" }))],
  rooms: () => rt.hue.rooms.filter(r => r.scenes.length).map(r => ({ v: r.name })),
  hueScenes: v => { const r = rt.hue.rooms.find(r => same(r.name, v.room)); return r ? r.scenes.map(x => ({ v: x })) : []; },
};
const pick = (k, from, label) => ({ k, type: "pick", from: RT_FROM[from], label });
const choice = (k, list, label) => ({ k, type: "pick", from: () => list.map(([v, label]) => ({ v, label })), label });
const onOff = word => ({ read: w => w.length === 2 && oneOf(w[1], ["on", "off"]) && { do: w[1].toLowerCase() }, write: v => `${word} ${v.do}`, fresh: () => ({ do: "on" }), fields: () => [choice("do", [["on", "On"], ["off", "Off"]], "On or off")] });
const named = (what, list, word = what) => ({ read: w => w.length > 1 && { name: w.slice(1).join(" ") }, write: v => `${word} ${quoted(v.name)}`, fresh: () => ({ name: (RT_FROM[list]()[0] || { v: "" }).v }),
  fields: () => [pick("name", list, what)], wrong: v => !v.name.trim() ? `Choose a ${what}` : partly(v.name, RT_FROM[list]().map(x => x.v)) ? "" : `There is no ${what} called “${v.name}” any more` });
const hueWrong = () => !rt.hue || !rt.hue.paired ? "Pair your Hue Bridge first: Settings > System > Philips Hue" : rt.hue.ok ? "" : rt.hue.why ? rt.hue.why[0].toUpperCase() + rt.hue.why.slice(1) : "The Hue Bridge does not answer";
const HUE_DO = [["on", "On"], ["off", "Off"], ["brightness", "Brightness"], ["color", "Colour"]];

/* the first word (and for some the second) says which one a line is; `read` -> its values, or nothing */
const STEPS = {
  bot: { name: "Music bot", icon: "k:bot", group: "Discord and music", read: w => w.length === 2 && oneOf(w[1], ["join", "leave", "on", "off"]) && { do: w[1].toLowerCase() }, write: v => `bot ${v.do}`, fresh: () => ({ do: "join" }),
    fields: () => [choice("do", [["join", "Join my voice channel"], ["leave", "Leave, stay online"], ["on", "Switch on"], ["off", "Leave and switch off"]], "What the bot does")] },
  playlist: { name: "Playlist", icon: "k:playlist", word: "music", group: "Discord and music", ...named("playlist", "playlists", "music playlist"), read: w => w.length > 2 && same(w[1], "playlist") && { name: w.slice(2).join(" ") },
    wrong: v => !v.name.trim() ? "Choose a playlist" : !RT_FROM.playlists().length || partly(v.name, RT_FROM.playlists().map(x => x.v)) ? "" : `You have no playlist called “${v.name}”` },
  search: { name: "Search and play", icon: "note", word: "music", group: "Discord and music", read: w => w.length > 2 && same(w[1], "search") && { text: w.slice(2).join(" ") }, write: v => `music search ${quoted(v.text)}`, fresh: () => ({ text: "" }),
    fields: () => [{ k: "text", type: "text", label: "What to search for; the first result plays", hint: "Song, artist or mood" }], wrong: v => v.text.trim() ? "" : "Type what to search for" },
  volume: { name: "Music volume", icon: "k:volume", word: "music", group: "Discord and music", read: w => w.length === 3 && same(w[1], "volume") && /^\d{1,3}$/.test(w[2]) && +w[2] <= 100 && { n: +w[2] }, write: v => `music volume ${v.n}`, fresh: () => ({ n: 40 }),
    fields: () => [{ k: "n", type: "range", min: 0, max: 100, unit: " %", label: "Volume" }] },
  music: { name: "Music", icon: "k:music", group: "Discord and music", read: w => w.length === 2 && oneOf(w[1], ["play", "pause", "stop", "next", "previous"]) && { do: w[1].toLowerCase() }, write: v => `music ${v.do}`, fresh: () => ({ do: "play" }),
    fields: () => [choice("do", [["play", "Play"], ["pause", "Pause"], ["stop", "Stop"], ["next", "Next song"], ["previous", "Previous song"]], "What the music does")] },
  hueScene: { name: "Light scene", icon: "lamp", word: "hue", group: "Philips Hue", read: w => w.length === 4 && same(w[1], "scene") && { room: w[2], name: w[3] }, write: v => `hue scene ${quoted(v.room)} ${quoted(v.name)}`,
    fresh: () => { const r = rt.hue && rt.hue.rooms.find(r => r.scenes.length); return { room: r ? r.name : "", name: r ? r.scenes[0] : "" }; },
    fields: () => rt.hue && rt.hue.ok ? [{ ...pick("room", "rooms", "Room"), then: v => { const s = RT_FROM.hueScenes(v); if (!s.some(x => same(x.v, v.name))) v.name = s.length ? s[0].v : ""; } }, pick("name", "hueScenes", "Scene")] : [],
    wrong: v => hueWrong() || (!v.room ? "Choose a room" : !rt.hue.rooms.some(r => same(r.name, v.room)) ? `There is no room called “${v.room}”` : RT_FROM.hueScenes(v).some(x => same(x.v, v.name)) ? "" : `${v.room} has no scene called “${v.name}”`) },
  hueBack: { name: "Lights back", icon: "lamp", word: "hue", group: "Philips Hue", about: "as they were before a routine changed them", read: w => w.length === 2 && same(w[1], "back") && {}, write: () => "hue back", fresh: () => ({}), fields: () => [],
    wrong: () => rt.hue && rt.hue.paired ? "" : hueWrong() },
  hueLight: { name: "Lights", icon: "lamp", word: "hue", group: "Philips Hue", read: w => {
      const kind = oneOf(w[1], ["room", "lamp", "all"]); if (!kind) return null;
      const [to, n, more] = kind === "all" ? w.slice(2) : w.slice(3), what = oneOf(to, HUE_DO.map(x => x[0]));
      if (!what || more !== undefined || (what === "brightness" ? !(/^\d{1,3}$/.test(n) && +n >= 1 && +n <= 100) : what === "color" ? !/^#?[0-9a-f]{6}$/i.test(n || "") : n !== undefined)) return null;
      return { who: kind === "all" ? "all" : `${kind}:${w[2]}`, do: what, n: what === "brightness" ? +n : 40, color: what === "color" ? "#" + n.slice(-6).toLowerCase() : "#ffb46b" };
    },
    write: v => { const [kind, ...name] = v.who.split(":"); return `hue ${kind}${kind === "all" ? "" : " " + quoted(name.join(":"))} ${v.do}${v.do === "brightness" ? " " + v.n : v.do === "color" ? " " + v.color.slice(1) : ""}`; },
    fresh: () => ({ who: rt.hue && rt.hue.rooms.length ? "room:" + rt.hue.rooms[0].name : "all", do: "on", n: 40, color: "#ffb46b" }),
    fields: v => [...(rt.hue && rt.hue.ok ? [pick("who", "lights", "Which lights")] : []), choice("do", HUE_DO, "What they do"),
      ...(v.do === "brightness" ? [{ k: "n", type: "range", min: 1, max: 100, unit: " %", label: "Brightness" }] : v.do === "color" ? [{ k: "color", type: "color", label: "Colour" }] : [])],
    wrong: v => hueWrong() || (!RT_FROM.lights().some(x => same(x.v, v.who)) ? `There is no ${v.who.startsWith("room:") ? "room" : "lamp"} called “${v.who.slice(5)}”` : v.do === "color" && v.who.startsWith("lamp:") && !rt.hue.lamps.find(l => same("lamp:" + l.name, v.who)).color ? "This lamp has no colours" : "") },
  voice: { name: "Voice", icon: "k:voice", group: "Voice changer", ...named("voice", "voices"), write: v => `voice ${v.name === "dry" ? "dry" : quoted(v.name)}`, fresh: () => ({ name: "dry" }),
    wrong: v => !v.name.trim() ? "Choose a voice" : oneOf(v.name, ["dry", "off", "none"]) || state.presets.some(p => p.id === v.name.toLowerCase()) || partly(v.name, state.presets.map(p => p.name)) ? "" : `There is no voice called “${v.name}” any more` },
  sound: { name: "Sound", icon: "k:sound", group: "Voice changer", ...named("sound", "sounds") },
  scene: { name: "Scene", icon: "k:scene", group: "Voice changer", ...named("scene", "scenes") },
  preview: { name: "PREVIEW", icon: "k:preview", group: "Voice changer", ...onOff("preview") },
  morph: { name: "MORPH", icon: "k:morph", group: "Voice changer", ...onOff("morph") },
  goxlr: { name: "GoXLR profile", icon: "k:gate", group: "This PC", ...named("GoXLR profile", "profiles", "goxlr profile"), read: w => w.length > 2 && same(w[1], "profile") && { name: w.slice(2).join(" ") },
    wrong: v => !v.name.trim() ? "Choose a profile" : !(rt.profiles || []).length || partly(v.name, rt.profiles) ? "" : `There is no GoXLR profile called “${v.name}” any more` },
  web: { name: "Open a web page", icon: "map", word: "open", group: "This PC", read: w => w.length === 2 && /^https?:\/\//i.test(w[1]) && { url: w[1] }, write: v => { const u = v.url.trim().replace(/\s/g, "%20").replaceAll('"', "%22"); return `open ${/^https?:\/\//i.test(u) || !u ? u || "https://" : "https://" + u}`; }, fresh: () => ({ url: "" }),
    fields: () => [{ k: "url", type: "text", label: "Address", hint: "https://…", max: 2000 }], wrong: v => /^(https?:\/\/)?[^\s/]+\.[^\s]+$/i.test(v.url) || /^https?:\/\/[^\s/]+/i.test(v.url) ? "" : "Type the address of the page" },
  program: { name: "Open a program", icon: "k:join", word: "open", group: "This PC", ...named("program", "programs", "open"),
    wrong: v => { if (!v.name.trim()) return "Approve a program below, then choose it here"; const p = rt.programs.find(p => same(p.name, v.name) || same(p.path, v.name)); return !p ? `“${v.name}” is not an approved program: approve it below` : p.there ? "" : `${p.name} is not on this PC any more: approve it again below`; } },
  closeWeb: { name: "Close the web pages", icon: "door", word: "close", group: "This PC", about: "that a routine opened", read: w => w.length === 2 && same(w[1], "urls") && {}, write: () => "close urls", fresh: () => ({}), fields: () => [] },
  close: { name: "Close a program", icon: "door", group: "This PC", read: w => w.length > 1 && { name: w.slice(1).join(" ") }, write: v => `close ${quoted(v.name)}`, fresh: () => ({ name: "" }),
    fields: () => [{ k: "name", type: "text", label: "Name of the program", hint: "obsidian" }], wrong: v => v.name.trim() ? "" : "Type the name of the program" },
  wait: { name: "Wait", icon: "hourglass", group: "This PC", read: w => w.length === 2 && /^\d+(\.\d+)?$/.test(w[1]) && { n: +w[1] }, write: v => `wait ${v.n}`, fresh: () => ({ n: 2 }),
    fields: () => [{ k: "n", type: "number", min: 0, max: 60, unit: "seconds", label: "Seconds" }] },
  say: { name: "Show a message", icon: "scroll", group: "This PC", read: w => w.length > 1 && { text: w.slice(1).join(" ") }, write: v => `say ${quoted(v.text)}`, fresh: () => ({ text: "" }),
    fields: () => [{ k: "text", type: "text", label: "The message, on every screen", hint: "Roll initiative", max: 200 }], wrong: v => v.text.trim() ? "" : "Type a message" },
};
const stepIcon = name => name.startsWith("k:") ? icon(name.slice(2), "keys") : icon(name);

/* ---------------------------------------------------------------- text <-> rows */

function readStep(line) {
  const { words, tail } = stepWords(line); if (!words.length) return null;
  for (const [kind, s] of Object.entries(STEPS)) {
    const v = same(words[0], s.word || kind) && s.read(words);
    if (v) return { kind, v, tail };
  }
  return null;
}
/* A comment that is exactly a step as the boxes write it is a step that is switched off; any other is a note. */
function readRow(line) {
  const raw = line.trim(), off = raw.match(/^#+\s*(.*)$/);
  if (!off) return { raw, off: false, ...(readStep(raw) || { kind: "text" }) };
  const step = readStep(off[1]);
  return step && [STEPS[step.kind].write(step.v), step.tail].filter(Boolean).join(" ") === off[1].replace(/\s+/g, " ").trim() ? { raw, off: true, ...step } : { raw, kind: "note", v: { text: off[1] } };
}
function readRoutine(text) {
  const rows = []; let gap = 0;
  for (const line of text.replace(/\r/g, "").replace(/\n+$/, "").split("\n")) { if (!line.trim()) { gap++; continue; } rows.push({ gap, ...readRow(line) }); gap = 0; }
  return rows;
}
const writeRoutine = rows => rows.map(r => "\n".repeat(r.gap) + r.raw + "\n").join("");
const stepLine = r => r.kind === "text" ? r.raw : [STEPS[r.kind].write(r.v), r.tail].filter(Boolean).join("   ");
function rewrite(r) { r.raw = r.kind === "note" ? `# ${r.v.text.trim()}` : r.kind === "text" ? r.raw : (r.off ? "# " : "") + stepLine(r); }
/* the number of its line, which is what the runner reports (from 0) */
const lineOf = (rows, i) => rows.slice(0, i + 1).reduce((n, r) => n + r.gap + 1, -1);

/* ---------------------------------------------------------------- one routine on the page */

function rtChanged(which, before) {                       // the text is new: what it was can come back
  const ta = rtText(which); if (before !== undefined && before !== ta.value) { rt.past[which].push(before); if (rt.past[which].length > 50) rt.past[which].shift(); }
  $(`#rt-new-${which}`).classList.toggle("hidden", ta.value === rt.saved[which]);
  $(`#rt-undo-${which}`).disabled = !rt.past[which].length;
}
function rtWrite(which) { const ta = rtText(which), before = ta.value; ta.value = writeRoutine(rt.rows[which]); rtChanged(which, before); }
/* change the rows, then draw them; `focus` = [row, field] or the row's handle */
function rtEdit(which, change, focus) {
  change(rt.rows[which]); rtWrite(which); drawSteps(which);
  if (focus) { const row = $$(`#rt-steps-${which} .rt-step`)[focus[0]], n = row && row.querySelector(focus[1] ? `[data-f="${focus[1]}"]` : ".rt-grip"); if (n) n.focus(); }
}
function moveStep(which, from, to) {
  const n = rt.rows[which].length; to = Math.max(0, Math.min(n - 1, to));
  if (to === from) return drawSteps(which);
  rtEdit(which, rows => { const [r] = rows.splice(from, 1); rows.splice(to, 0, r); }, [to]);
}

function stepField(which, i, r, f) {
  const set = v => rtEdit(which, () => { r.v[f.k] = v; if (f.then) f.then(r.v); rewrite(r); }, [i, f.k]);
  let n;
  if (f.type === "pick") {
    n = document.createElement("select"); const opts = f.from(r.v), cur = r.v[f.k], hit = opts.find(o => same(o.v, cur)); let into = n, group;
    if (!hit) { const o = el("option", "", cur ? cur.replace(/^(room|lamp):/, "") : "Choose…"); o.value = cur; n.appendChild(o); }
    for (const o of opts) {
      if (o.group !== group) { group = o.group; into = n; if (group) { into = document.createElement("optgroup"); into.label = group; n.appendChild(into); } }
      const x = el("option", "", o.label || o.v); x.value = o.v; into.appendChild(x);
    }
    n.value = hit ? hit.v : cur; n.onchange = () => set(n.value);
  } else {
    n = document.createElement("input"); n.type = f.type; n.value = r.v[f.k];
    if (f.type === "text") { n.maxLength = f.max || 200; n.placeholder = f.hint || ""; n.spellcheck = false; }
    if (f.type === "color") n.className = "gx-colour";
    if (f.min !== undefined) { n.min = f.min; n.max = f.max; if (f.type === "number") n.step = "any"; }
    n.onchange = () => { if (f.min === undefined) return set(n.value); const v = parseFloat(n.value); set(Number.isFinite(v) ? Math.max(f.min, Math.min(f.max, v)) : r.v[f.k]); };
    n.onkeydown = e => { if (e.key === "Enter") n.blur(); };
  }
  n.dataset.f = f.k; n.setAttribute("aria-label", f.label);
  if (!f.unit) return [n];
  const unit = el("span", "rt-unit", f.type === "range" ? n.value + f.unit : f.unit);
  if (f.type === "range") { const fill = () => { n.style.setProperty("--fill", `${(n.value - f.min) / (f.max - f.min) * 100}%`); unit.textContent = n.value + f.unit; }; n.oninput = fill; fill(); }
  return [n, unit];
}
function drawStep(which, i, r) {
  const s = STEPS[r.kind], row = el("div", `rt-step ${r.kind === "note" ? "note" : r.off ? "off" : ""}`), title = s ? s.name : r.kind === "note" ? "Note" : "Text";
  const grip = el("button", "rt-grip"); grip.innerHTML = MU.grip; grip.title = "Drag, or use the up and down arrow keys"; grip.setAttribute("aria-label", `Move ${title}, step ${i + 1}`);
  grip.onkeydown = e => { const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (by) { e.preventDefault(); moveStep(which, i, i + by); } };
  const ico = el("span", "rt-ico"); ico.innerHTML = stepIcon(s ? s.icon : r.kind === "note" ? "book" : "scroll"); ico.appendChild(el("i", "rt-mark"));
  const main = el("div", "rt-main"), said = el("div", "rt-said"), fields = el("div", "rt-fields");
  main.append(el("b", "rt-name", title));
  if (s) { if (s.about) fields.appendChild(el("span", "rt-about", s.about)); for (const f of s.fields(r.v)) fields.append(...stepField(which, i, r, f)); }
  else {
    const n = document.createElement("input"); n.type = "text"; n.value = r.kind === "note" ? r.v.text : r.raw; n.dataset.f = "raw"; n.setAttribute("aria-label", title); n.spellcheck = false;
    n.onchange = () => rtEdit(which, rows => { if (r.kind === "note") { r.v.text = n.value; rewrite(r); } else if (n.value.trim()) rows[i] = { gap: r.gap, ...readRow(n.value) }; else rows.splice(i, 1); });
    n.onkeydown = e => { if (e.key === "Enter") n.blur(); };
    fields.appendChild(n);
  }
  main.append(fields, said);
  const wrong = r.off || r.kind === "note" ? "" : s ? (s.wrong ? s.wrong(r.v) : "") : "Hellrider does not know this action";
  if (wrong) { row.classList.add("wrong"); said.textContent = wrong; row.dataset.wrong = wrong; }
  const tools = el("div", "rt-tools");
  if (r.kind !== "note") {
    const sw = makeSwitch(!r.off, on => rtEdit(which, () => { r.off = !on; if (s) rewrite(r); else r.raw = on ? r.raw.replace(/^#\s*/, "") : r.raw; }, [i, "on"]));
    sw.firstChild.dataset.f = "on"; sw.firstChild.setAttribute("aria-label", `${title}: use this step`); sw.title = r.off ? "Skipped" : "Used";
    if (s) tools.appendChild(sw);
    tools.appendChild(iconBtn("", UI.play, `Test only this step: ${title}`, () => runRoutine(which, "\n".repeat(lineOf(rt.rows[which], i)) + stepLine(r), true)));
  }
  tools.appendChild(iconBtn("", UI.cross, `Remove ${title}`, () => rtEdit(which, rows => { rows.splice(i, 1); }, [Math.min(i, rt.rows[which].length - 2)])));
  row.append(grip, ico, main, tools);
  return row;
}
function drawSteps(which) {
  const box = $(`#rt-steps-${which}`), rows = rt.rows[which] = readRoutine(rtText(which).value);
  box.textContent = "";
  rows.forEach((r, i) => box.appendChild(drawStep(which, i, r)));
  if (!rows.length) box.appendChild(el("p", "empty-note", "Nothing happens yet. Add the first step."));
  renderRoutineLog();
}
function addStep(which, anchor) {
  const items = el("div", "pop-list"); let group;
  const add = r => { const n = rt.rows[which].length; rtEdit(which, rows => { rewrite(r); rows.push(r); }, [n]); const row = $$(`#rt-steps-${which} .rt-step`)[n], f = row && row.querySelector(".rt-fields :is(select, input)"); if (f) f.focus(); if (row) row.scrollIntoView({ block: "nearest" }); };
  for (const [kind, s] of Object.entries(STEPS)) {
    if (s.group !== group) { group = s.group; items.appendChild(el("div", "pop-title", group)); }
    items.appendChild(menuItem(stepIcon(s.icon), s.name, () => add({ gap: 0, kind, v: s.fresh(), off: false, tail: "" })));
  }
  items.append(el("div", "pop-title", "Other"), menuItem(stepIcon("book"), "Note for yourself", () => add({ gap: 0, kind: "note", v: { text: "Note" } })));
  openPop(anchor, "Add a step", items);
}
/* boxes or text, for both routines */
function showSteps() {
  const boxes = rtBoxes(); $("#page-session").classList.toggle("as-text", !boxes);
  for (const which of RT_BOTH) { $(`#rt-mode-${which}`).textContent = boxes ? "Edit as text" : "Show as boxes"; if (boxes) drawSteps(which); }
  renderRoutineLog();
}

/* ---------------------------------------------------------------- the page */

function renderPrograms(list) {
  const box = $("#rt-programs"); box.textContent = "";
  if (!list.length) box.appendChild(el("p", "empty-note", "None yet. Approve one, and “Open a program” offers it for your routines."));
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
  const [r, mine, panel] = await Promise.all([api("/api/routines"), api("/api/programs"), api("/api/goxlr/panel")]); if (!r) return;
  rt.programs = (mine && mine.programs) || []; rt.profiles = (panel && panel.profiles) || null;
  renderPrograms(rt.programs); $("#rt-approve").onclick = approveProgram;
  if (!rt.loaded) { for (const which of RT_BOTH) { rtText(which).value = rt.saved[which] = r[which]; } rt.loaded = true; }
  const acts = $("#rt-actions"); acts.textContent = "";
  for (const [code, desc] of r.actions) { acts.append(el("code", "", code), el("span", "", desc)); }
  for (const which of RT_BOTH) {
    const ta = rtText(which), title = which === "start" ? "Start" : "End", box = $(`#rt-steps-${which}`);
    const save = async () => { const text = ta.value, a = await api("/api/routines", "PUT", { [which]: text }); if (!a || !a.ok) return false; rt.saved[which] = text; rtChanged(which); return true; };
    ta.onfocus = () => { ta.dataset.was = ta.value; }; ta.oninput = () => rtChanged(which); ta.onchange = () => { rtChanged(which, ta.dataset.was); ta.dataset.was = ta.value; };
    $(`#rt-add-${which}`).onclick = e => addStep(which, e.currentTarget);
    $(`#rt-undo-${which}`).onclick = () => { ta.value = rt.past[which].pop() ?? ta.value; rtChanged(which); if (rtBoxes()) drawSteps(which); };
    $(`#rt-mode-${which}`).onclick = () => { prefs.set("hr.steps", rtBoxes() ? "text" : "boxes"); showSteps(); };
    $(`#rt-save-${which}`).onclick = async () => { if (await save()) toast(`${title} routine saved`); };
    $(`#rt-test-${which}`).onclick = () => runRoutine(which, ta.value);
    $(`#rt-run-${which}`).onclick = async () => { if (await save()) runRoutine(which); };
    if (!box.dataset.sorts) { box.dataset.sorts = "1"; initSort(box, { row: ".rt-step", grip: ".rt-grip", move: (from, to) => moveStep(which, from, to), redraw: () => drawSteps(which) }); }
    rtChanged(which);
  }
  showSteps();
  const h = await api("/api/hue/things"); rt.hue = h && Array.isArray(h.rooms) ? h : null;      // the bridge may take a moment
  if (rtBoxes() && !document.activeElement?.closest?.(".rt-steps")) showSteps();
}
async function runRoutine(which, text, one) {
  const r = await api("/api/routines/run", "POST", text === undefined ? { name: which } : { name: which, text });
  if (r && r.ok && !one) toast(`${which === "start" ? "Start" : "End"} session — running…`, "", 3000);
}
const rtMark = { ok: "✓", failed: "✗", running: "…" };
function renderRoutineLog() {
  const st = state.engine && state.engine.routine, boxes = rtBoxes();
  for (const which of RT_BOTH) {
    const box = $(`#rt-log-${which}`), mine = st && st.name === which ? st : null; if (!box) continue;
    box.textContent = "";
    const rest = [];
    if (boxes) {
      const rows = rt.rows[which] || [], said = new Map(((mine && mine.steps) || []).map(s => [s.n, s]));
      $$(`#rt-steps-${which} .rt-step`).forEach((row, i) => {
        const r = rows[i], n = lineOf(rows, i), s = r && r.kind !== "note" ? said.get(n) : null, fits = s && stepWords(r.off ? stepLine(r) : r.raw).words.join(" ") === s.line;
        for (const c of ["ok", "failed", "running"]) row.classList.toggle(c, !!fits && s.status === c);
        const mark = row.querySelector(".rt-mark"); mark.textContent = fits ? rtMark[s.status] : ""; mark.title = fits ? s.detail || "" : "";      // on the icon, so that no row moves; only a reason takes a line
        row.querySelector(".rt-said").textContent = fits ? (s.status === "failed" ? s.detail || "It failed" : "") : row.dataset.wrong || "";
        if (fits) said.delete(n);
      });
      rest.push(...said.values());                       // steps of a text that has changed since
    } else rest.push(...((mine && mine.steps) || []));
    for (const s_ of rest) box.appendChild(el("div", s_.status, `${rtMark[s_.status]} ${s_.line}${s_.detail ? "   — " + s_.detail : ""}`));
    if (mine) box.appendChild(el("div", mine.running ? "running" : "", mine.running ? "running…" : `done: ${mine.steps.filter(x => x.status === "ok").length}/${mine.steps.length} ok`));
    box.classList.toggle("hidden", !mine);
  }
}

/* ---------------------------------------------------------------- Settings > System > Philips Hue (app/hue.py) */

let hueTimer = null;
function settingsHue(section) { const sec = section("Philips Hue"); sec.id = "hue-section"; sec.appendChild(el("div")); drawHue(); }
async function drawHue() {
  clearTimeout(hueTimer);
  const sec = $("#hue-section"); if (!sec) return;
  const h = await api("/api/hue"); if (!h || !sec.isConnected) return;
  const box = sec.lastChild, p = h.pairing, acts = el("div", "ed-actions"), now = JSON.stringify([h.paired, h.address, p && p.state, h.lost]);
  if (box.dataset.now !== now) {
    box.dataset.now = now; box.textContent = "";
    const address = document.createElement("input"); address.type = "text"; address.placeholder = "192.168.1.20"; address.maxLength = 15; address.value = h.address || ""; address.setAttribute("aria-label", "IP address of the Hue Bridge");
    const form = (word, path, method) => {
      const f = el("form", "phone-form"), ok = el("button", "mini-pill primary", word); f.append(address, ok);
      f.onsubmit = async e => { e.preventDefault(); ok.disabled = true; const a = await api(path, method, { address: address.value }); ok.disabled = false; if (a && a.ok) { if (method === "PUT") toast("The Hue Bridge answers there"); drawHue(); } };
      return f;
    };
    if (p && p.state === "press") {
      const stop = el("button", "mini-pill", "Cancel"); stop.onclick = async () => { await api("/api/hue/cancel", "POST"); drawHue(); };
      acts.appendChild(stop); box.append(el("div", "phone-say", "Found it. Press the round button on the Hue Bridge now."), el("div", "phone-left", ""), acts);
    } else if (h.paired) {
      const said = el("div", "phone-say"), test = el("button", "mini-pill primary", "Test"), gone = el("button", "mini-pill", "Disconnect"), other = el("button", "mini-pill", "Other address");
      said.textContent = `Connected to the Hue Bridge at ${h.address}.`;
      test.onclick = async () => {
        test.disabled = true; const a = await api("/api/hue/things"); test.disabled = false; if (!a) return;
        toast(a.ok ? `The bridge answers: ${a.lamps.length} lamps, ${a.rooms.length} rooms and zones, ${a.rooms.reduce((n, r) => n + r.scenes.length, 0)} scenes` : a.why ? a.why[0].toUpperCase() + a.why.slice(1) : "The bridge does not answer", a.ok ? "ok" : "error");
      };
      gone.onclick = async () => { if (!confirm("Disconnect the Hue Bridge? Routines can no longer change the lights.")) return; await api("/api/hue", "DELETE"); drawHue(); };
      other.onclick = () => { other.remove(); acts.before(form("Use this address", "/api/hue", "PUT")); address.focus(); };
      acts.append(test, other, gone); box.append(said, acts, el("div", "set-note", "Your rooms, scenes and lamps are on the Session tab: Add step > Philips Hue. Scenes are made in the Hue app."));
      if (h.own_certificate) box.appendChild(el("div", "set-note", "This bridge made its own certificate, as the oldest ones do. Hellrider knows it by that from now on."));
    } else {
      if (p && p.state === "over") box.appendChild(el("div", "phone-say", `${p.why}. Nothing was connected.`));
      if (h.lost) box.appendChild(el("div", "set-note warn", "The key was encrypted by another Windows account or PC. Pair the bridge again."));
      box.append(el("div", "phone-say", "Type the IP address of your Hue Bridge. The Hue app shows it in its settings, at your bridge."), form("Find the bridge", "/api/hue/pair", "POST"),
        el("div", "set-note", "For the square Hue Bridge, on the same network as this PC. Hellrider talks to the bridge itself: no Philips account and nothing over the internet. The key it gets is encrypted on this PC and is in no backup."));
    }
  }
  const left = box.querySelector(".phone-left"); if (left && p) left.textContent = `${p.left} seconds left`;
  if (p && p.state === "press" && !$("#settings").classList.contains("hidden")) hueTimer = setTimeout(drawHue, 1000);
}
