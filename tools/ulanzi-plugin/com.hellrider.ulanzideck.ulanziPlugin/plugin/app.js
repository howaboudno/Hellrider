/* Hellrider on the deck: the main service.
 *
 * Two jobs. Every key is one HTTP GET against Hellrider's trigger API, so
 * the deck needs nothing but the address of the machine Hellrider runs on.
 * And one websocket per machine carries Hellrider's state back, so the keys
 * show what is actually happening - MORPH lit because MORPH is on, the
 * voice key lit because that is the voice you are in, the volume knob
 * reading the level you are at - including changes you made in the app, on
 * the phone, or from a routine.
 *
 * The one key that is not a plain tap is "Voice (hold)": UlanziDeck reports
 * a press and a release separately, so the voice goes on at the press and
 * comes off at the release. Two things can go wrong with a held key, and
 * both are handled: a release that never arrives (MAX_HOLD_MS drops the
 * voice anyway, so you are never stuck in it), and a deck that reports only
 * clicks (the key degrades to a toggle instead of doing nothing).
 *
 * The keys come in two looks, plain icons and a D&D set (see "the look"
 * below). The manifest's images are whichever the installer was told to
 * draw; the other set rides along in themes.js and is pushed onto the keys
 * as pictures when you pick it on any key's settings page.
 */

const PLUGIN_UUID = "com.hellrider.ulanzideck.desk";
const A = {};
["hold", "voice", "sound", "scene", "bypass", "stop", "morph", "preview",
 "gate", "music", "playlist", "nowplaying", "nowdial", "session", "bot", "volume",
 "restart"].forEach(k => { A[k] = PLUGIN_UUID + "." + k; });

const MAX_HOLD_MS = 30000;   // a hold nobody released is let go of here
const RETRY_MS = 4000;       // Hellrider not running yet: look again
const KEYS = {};             // context -> { uuid, settings, base, held, timer }
const LINKS = {};            // base url -> { ws, state, music, keys: Set }
let sawKeyDown = false;      // does this deck report press and release at all?

$UD.connect(PLUGIN_UUID);

/* ---- addresses ------------------------------------------------------- */

function baseOf(s) {
  const host = (s.host || "127.0.0.1").trim().replace(/^https?:\/\//, "").replace(/\/+$/, "");
  const port = String(s.port || 8787).trim();
  return host.indexOf(":") > -1 ? "http://" + host : "http://" + host + ":" + port;
}

function fadeSuffix(s, sep) {
  const ms = parseInt(s.fade, 10);
  return ms > 0 ? sep + "fade=" + ms : "";
}

/* Hellrider only answers those who have a key. It writes the deck's into
 * key.js, by port, when it starts; reading that file again is all it takes when
 * the key has changed. It goes to this PC and nowhere else. */
function readKey() {
  return new Promise(done => {
    const tag = document.createElement("script");
    tag.src = "./key.js?" + Date.now();
    tag.onload = tag.onerror = () => { tag.remove(); done(); };
    document.head.appendChild(tag);
  });
}

function keyed(url) {
  const at = new URL(url);
  const key = ["127.0.0.1", "localhost"].includes(at.hostname) && (window.HELLRIDER_KEYS || {})[at.port];
  return key ? url + (url.indexOf("?") > -1 ? "&" : "?") + "k=" + encodeURIComponent(key) : url;
}

/* A failure here is either "Hellrider is not running" or "wrong address" -
 * both deserve the same red flash on the key. */
async function hit(context, path) {
  const k = KEYS[context];
  if (!k) return null;
  const url = k.base + path;
  try {
    const ask = () => fetch(keyed(url), { method: "GET", cache: "no-store" });
    let res;
    try { res = await ask(); } catch (e) { res = null; }     // refused looks the same as not there
    if (!res || res.status === 403) { const had = keyed(url); await readKey(); if (keyed(url) === had) throw new Error("no answer"); res = await ask(); }
    if (!res.ok) throw new Error("HTTP " + res.status);
    return await res.text();
  } catch (e) {
    Utils.warn("[hellrider] " + url + " -> " + e);
    $UD.showAlert(context);
    return null;
  }
}

/* ---- the live state -------------------------------------------------- */

function link(base) {
  let l = LINKS[base];
  if (l) return l;
  l = LINKS[base] = { base: base, ws: null, state: null, music: null, keys: new Set(), timer: 0 };
  open(l);
  return l;
}

async function open(l) {
  clearTimeout(l.timer);
  l.timer = 0;
  await readKey();
  if (LINKS[l.base] !== l) return;          // no key uses it any more
  let ws;
  try {
    ws = new WebSocket(keyed(l.base.replace(/^http/, "ws") + "/ws"));
  } catch (e) {
    return later(l);
  }
  l.ws = ws;
  ws.onopen = () => ws.send(JSON.stringify({ meters: false }));   // 20 Hz meters are not our business
  ws.onmessage = ev => {
    let m;
    try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.t === "state") l.state = m.data;
    else if (m.t === "music") l.music = m.data;
    else return;
    drawAll(l);
  };
  ws.onclose = () => { l.ws = null; l.state = null; l.music = null; drawAll(l); later(l); };
  ws.onerror = () => { try { ws.close(); } catch (e) { /* onclose follows */ } };
}

function later(l) {
  if (!l.timer) l.timer = setTimeout(() => open(l), RETRY_MS);
}

function rebase(context) {
  const k = KEYS[context];
  const want = baseOf(k.settings);
  if (k.base === want) return;
  if (k.base && LINKS[k.base]) LINKS[k.base].keys.delete(context);
  k.base = want;
  link(want).keys.add(context);
}

function drawAll(l) {
  l.keys.forEach(draw);
}

/* ---- what each key shows --------------------------------------------- */

function look(context) {
  /* -> [state, text]: which of the manifest's images, and the words on it */
  const k = KEYS[context];
  const s = k.settings || {};
  const l = LINKS[k.base];
  const st = l && l.state;
  const mu = l && l.music;

  switch (k.uuid) {
    case A.hold:
      return [k.held || (st && st.active_preset === s.preset) ? 1 : 0, ""];
    case A.voice:
      return [st && st.active_preset === s.preset ? 1 : 0, ""];
    case A.sound:
      return [st && (st.playing || []).some(v => v.sound_id === s.sound) ? 1 : 0, ""];
    case A.bypass:
      return [st && !st.active_preset ? 1 : 0, ""];
    case A.morph:
      return [st && st.morph ? 1 : 0, ""];
    case A.preview:
      return [st && st.preview && st.preview.on ? 1 : 0, ""];
    case A.gate:
      return [st && st.settings.gate.enabled ? 1 : 0, ""];
    case A.music: {
      const p = (mu && mu.player) || {};
      const on = { toggle: p.playing, like: mu && mu.track && mu.track.like === 2, shuffle: p.shuffle, repeat: p.repeat > 0, mute: p.muted }[pick(s, "music")];
      const word = trouble(mu);
      const title = s.showtitle && mu && mu.track ? (mu.track.title || "") : "";
      return [on ? 1 : 0, word ? word.key : title.slice(0, 22)];
    }
    case A.playlist: {
      const pl = (mu && mu.playlists || []).find(p => samePlaylist(p.id, s.playlist));
      const on = mu && mu.player && mu.player.playing && samePlaylist(mu.playlistId, s.playlist);
      return [on ? 1 : 0, s.label === "none" || !pl ? "" : (pl.title || "").slice(0, 14)];
    }
    case A.session:
      return [st && st.routine && st.routine.running ? 1 : 0, ""];
    case A.bot:
      return [mu && mu.bot && mu.bot.status === "joined" ? 1 : 0, ""];
    case A.volume:
      return [0, volumeText(l, s)];
    default:
      return [0, ""];
  }
}

/* What stands between you and the music, in a word or two for a key and a
 * line for the displays; null when all is well. Hellrider 4 says these; an
 * older one does not, and then only "connected" counts. */
function trouble(mu) {
  if (!mu) return null;                                   // Hellrider is not running: the displays say so
  if (mu.notice) return { key: "restarting", line: mu.notice };
  if (!mu.connected) {
    return mu.source === "builtin" && !mu.error ? { key: "starting", line: "The music is starting" }
      : { key: "no music", line: mu.error || "YouTube Music is not connected" };
  }
  if (mu.refused) return { key: "won't play", line: mu.refused };
  const out = mu.output || {};
  const plays = mu.player && mu.player.playing;             // on Windows' default device then: the song is the news
  if (!plays && (out.state === "missing" || out.state === "error")) return { key: "no device", line: "No sound device: " + (out.wanted || "?") };
  if (mu.source === "builtin" && mu.signed_in === false && !mu.track) return { key: "sign in", line: "Sign in to YouTube Music in Hellrider" };
  return null;
}

/* YouTube Music spells one playlist "PLxyz" in the library and "VLPLxyz"
 * when it is browsed to; both are the same list. */
function samePlaylist(a, b) {
  const norm = x => { x = String(x || ""); return x.indexOf("VL") === 0 ? x.slice(2) : x; };
  return !!a && !!b && norm(a) === norm(b);
}

function volumeText(l, s) {
  if (!l || !l.state) return "";
  const target = s.target || "music";
  if (target === "music") {
    const cfg = l.state.settings.music || {};
    if (cfg.monitor) return Math.round(cfg.monitor_db || 0) + " dB";
    const v = l.music && l.music.player ? l.music.player.volume : null;
    return v == null ? "" : v + "%";
  }
  const db = (l.state.settings.gains || {})[target];
  return db == null ? "" : Math.round(db) + " dB";
}

function draw(context) {
  const k = KEYS[context];
  if (!k) return;
  if (k.uuid === A.nowplaying) return paint(context);
  if (k.uuid === A.nowdial) return feedback(context);
  const shown = look(context);
  const mark = shown[0] + "|" + shown[1] + "|" + theme() + (k.uuid === A.music ? pick(k.settings || {}, "music") : "");
  if (k.drawn === mark) return;        // the deck redraws the key itself, so only on a change
  k.drawn = mark;
  setIcon(context, shown[0], shown[1]);
}

/* ---- the look -------------------------------------------------------- */
/*
 * Two sets of key images: "generic" (a plain icon for what the key does)
 * and "dnd" (the same icons in gold on dark leather, the session key a
 * d20). The installer draws one of them as the manifest's images - that is
 * THEME_BASE - and writes the other into themes.js as data: URLs. Picking
 * the other look pushes those pictures onto the keys (setBaseDataIcon);
 * picking the base look goes back to the manifest's own (setStateIcon).
 *
 * Where the choice lives: in UlanziDeck's global settings for this plugin,
 * and, in case that UlanziDeck does not keep those, also on the key it was
 * picked on, stamped with the time. The newest stamp wins, so the deck
 * comes back in the look you picked last even after a restart.
 */

const THEME_BASE = typeof THEME_DEFAULT === "string" ? THEME_DEFAULT : "generic";
const PICS = typeof THEME_ICONS === "object" ? THEME_ICONS : {};
let GLOBAL_LOOK = null;               // { theme, at } from the global settings
let LOOK = null;                      // the look the keys were last drawn in
let askedGlobal = false;

function validTheme(t) {
  return t === THEME_BASE || !!PICS[t];
}

function theme() {
  let best = GLOBAL_LOOK && validTheme(GLOBAL_LOOK.theme) ? GLOBAL_LOOK : null;
  Object.keys(KEYS).forEach(c => {
    const s = KEYS[c].settings || {};
    const at = Number(s.themeAt) || 0;
    if (validTheme(s.theme) && at > (best ? best.at : -1)) best = { theme: s.theme, at: at };
  });
  return best ? best.theme : THEME_BASE;
}

/* After anything that may have moved the choice: redraw every key if it did. */
function relook() {
  const t = theme();
  if (t === LOOK) return;
  LOOK = t;
  Object.keys(KEYS).forEach(c => { KEYS[c].drawn = null; draw(c); });
}

/* A Music key has a picture for each thing it can do; the manifest only
 * knows the first one, so the others are always pushed as pictures. */
const EXTRA = typeof EXTRA_ICONS === "object" ? EXTRA_ICONS : {};

function setIcon(context, state, text) {
  const k = KEYS[context];
  const t = theme();
  let tail = k ? String(k.uuid).slice(PLUGIN_UUID.length + 1) : "";
  let set = t !== THEME_BASE ? PICS[t] : null;
  if (k && k.uuid === A.music && pick(k.settings || {}, "music") !== "toggle") {
    const own = "music_" + pick(k.settings || {}, "music");
    if ((set || EXTRA)[own]) { tail = own; set = set || EXTRA; }
  }
  const pic = set && (set[state ? tail + "_live" : tail] || set[tail]);
  try {
    if (pic) $UD.setBaseDataIcon(context, pic, text);
    else $UD.setStateIcon(context, state, text);
  } catch (e) { /* older app */ }
}

/* ---- the wide key: what is playing, and what is next ----------------- */
/*
 * This one is not an icon with a word on it, it is a little display: the
 * cover, the track, the artist, what is next in the queue and how far
 * through we are. UlanziDeck takes a whole image for a key
 * (setBaseDataIcon, a data: URL), so it is drawn on a canvas here.
 *
 * Hellrider sends a music frame about once a second while something plays,
 * because the progress moves - redrawing that often would be silly, so a
 * key is only repainted when something a viewer could SEE has changed: the
 * track, the queue, play/pause, or the progress bar by a whole step.
 */

const BARS = 26;                    // steps of the progress bar = redraws per track
const ART = {};                     // track id -> Image (or null while loading)

function fit(ctx, text, width) {
  let s = String(text || "");
  if (ctx.measureText(s).width <= width) return s;
  while (s.length > 1 && ctx.measureText(s + "…").width > width) s = s.slice(0, -1);
  return s + "…";
}

/* Track names are longer than any key; wrap once, then give up gracefully. */
function wrap(ctx, text, width, max) {
  const words = String(text || "").split(/\s+/).filter(Boolean);
  const out = [];
  let line = "";
  for (let i = 0; i < words.length; i++) {
    const next = line ? line + " " + words[i] : words[i];
    if (!line || ctx.measureText(next).width <= width) {
      line = next;
      continue;
    }
    out.push(line);
    line = words[i];
    if (out.length === max - 1) break;
  }
  const used = out.join(" ").split(/\s+/).filter(Boolean).length;
  out.push(fit(ctx, words.slice(used).join(" "), width));   // the tail, cut to fit
  return out;
}

function cover(context, track) {
  /* The cover comes from Hellrider, not from Google: an image fetched
   * cross-origin would taint the canvas and the drawing could not be read
   * back out of it. */
  const id = track && track.id;
  if (!id) return null;
  if (ART[id] !== undefined) return ART[id] || null;   // loaded, loading, or no good
  if (!track.thumb) return null;
  ART[id] = null;
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = () => { ART[id] = img; const k = KEYS[context]; if (k) { k.drawn = null; paint(context); } };
  img.onerror = () => { ART[id] = false; };
  img.src = keyed(KEYS[context].base + "/api/music/art?v=" + encodeURIComponent(id));
  Object.keys(ART).slice(0, -6).forEach(old => { if (old !== id) delete ART[old]; });
  return null;
}

/* YouTube Music hands out 16:9 thumbnails as often as square covers;
 * stretching one into a square makes everybody look wide. Crop instead. */
function square(ctx, img, x, y, side) {
  const s = Math.min(img.width, img.height);
  ctx.drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, x, y, side, side);
}

function paint(context) {
  const k = KEYS[context];
  const s = k.settings || {};
  const l = LINKS[k.base];
  const mu = l && l.music;
  const track = (mu && mu.track) || null;
  const player = (mu && mu.player) || {};
  const queue = (mu && mu.queue) || {};
  const items = queue.items || [];
  const next = items[(queue.index == null ? -1 : queue.index) + 1] || null;

  const wrong = trouble(mu);
  const total = (track && track.duration) || 0;
  const step = total ? Math.floor((player.progress || 0) / total * BARS) : 0;
  const mark = [track && track.id, track && track.title, next && next.title,
                player.playing, step, ART[track && track.id] ? 1 : 0, wrong && wrong.line, !!mu].join("|");
  if (k.drawn === mark) return;
  k.drawn = mark;

  const wide = (s.shape || "wide") === "wide";
  const pad = 12;
  const w = wide ? 392 : 196;
  const h = 196;
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#141110";
  ctx.fillRect(0, 0, w, h);

  if (!mu || wrong) {
    ctx.fillStyle = wrong && mu.connected ? "#e0963a" : "#6c6660";
    ctx.font = "600 20px 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "center";
    const lines = wrap(ctx, mu ? wrong.line : "Hellrider is not running", w - 2 * pad, 4);
    lines.forEach((line, i) => ctx.fillText(line, w / 2, h / 2 + 7 + (i - (lines.length - 1) / 2) * 26));
    return push(context, c);
  }

  // the cover: the left square of a wide key, a wash behind a square one
  const art = cover(context, track);
  let x = pad;
  if (art) {
    if (wide) {
      const side = 150;
      square(ctx, art, pad, (h - side) / 2, side);
      x = pad + side + 14;
    } else {
      ctx.globalAlpha = 0.25;
      ctx.drawImage(art, 0, 0, w, h);
      ctx.globalAlpha = 1;
    }
  }
  const right = w - pad;
  const room = right - x;

  ctx.textAlign = "left";
  if (!track) {
    ctx.fillStyle = "#6c6660";
    ctx.font = "600 20px 'Segoe UI', system-ui, sans-serif";
    ctx.fillText("Nothing playing", x, h / 2);
    return push(context, c);
  }

  ctx.fillStyle = player.playing ? "#f2eeea" : "#9a948e";
  ctx.font = "700 23px 'Segoe UI', system-ui, sans-serif";
  const title = wrap(ctx, track.title, room, 2);
  let y = title.length > 1 ? 40 : 50;
  title.forEach(line => { ctx.fillText(line, x, y); y += 27; });

  ctx.fillStyle = "#9a948e";
  ctx.font = "400 18px 'Segoe UI', system-ui, sans-serif";
  ctx.fillText(fit(ctx, track.artist || "", room), x, y + 2);

  if (next) {
    ctx.fillStyle = "#6c6660";
    ctx.font = "400 16px 'Segoe UI', system-ui, sans-serif";
    ctx.fillText(fit(ctx, "next  " + (next.title || ""), room), x, 142);
  }
  if (!player.playing) {
    ctx.fillStyle = "#6c6660";
    ctx.font = "600 14px 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.fillText("PAUSED", right, 142);
    ctx.textAlign = "left";
  }

  const by = h - 24;
  ctx.fillStyle = "#2a2422";
  ctx.fillRect(x, by, room, 6);
  ctx.fillStyle = player.playing ? "#ec621c" : "#6c6660";
  ctx.fillRect(x, by, room * (total ? Math.min(1, (player.progress || 0) / total) : 0), 6);
  push(context, c);
}

function push(context, canvas) {
  try { $UD.setBaseDataIcon(context, canvas.toDataURL("image/png"), ""); } catch (e) { Utils.warn("[hellrider] " + e); }
}

/* ---- the same thing on the dial strip -------------------------------- */
/*
 * A D200X's long strip is the dial area: three slots of 126x140, one above
 * each knob, and a plugin may fill its own slot through a built-in layout
 * ($UA1 is a 100x100 picture with a line of text under it; $UA2 is two
 * lines of text). That picture is ours to draw, so the cover, the progress
 * and the paused state go into it and the title goes in the text - and the
 * knob under it rides the music volume.
 */

function feedback(context) {
  const k = KEYS[context];
  const s = k.settings || {};
  const l = LINKS[k.base];
  const mu = l && l.music;
  const track = (mu && mu.track) || null;
  const player = (mu && mu.player) || {};
  const queue = (mu && mu.queue) || {};
  const next = (queue.items || [])[(queue.index == null ? -1 : queue.index) + 1] || null;
  const total = (track && track.duration) || 0;
  const step = total ? Math.floor((player.progress || 0) / total * BARS) : 0;

  const layout = s.layout === "$UA2" ? "$UA2" : "$UA1";
  if (k.layout !== layout) {
    k.layout = layout;
    k.drawn = null;
    try { $UD.setFeedbackLayout(context, layout); } catch (e) { Utils.warn("[hellrider] " + e); }
  }

  const wrong = trouble(mu);
  const title = wrong ? wrong.line : track ? track.title || "" : (mu ? "Nothing playing" : "Hellrider is not running");
  const under = s.second === "next" && next ? "next  " + (next.title || "")
    : (track && track.artist) || "";
  const mark = [layout, title, under, player.playing, step,
                ART[track && track.id] ? 1 : 0].join("|");
  if (k.drawn === mark) return;
  k.drawn = mark;

  if (layout === "$UA2") {
    return send(context, { text2: { text: cut(title, 22) }, title: { text: cut(under, 22) } });
  }
  send(context, { icon: { value: slotArt(context, track, player, total) },
                  title: { text: cut(title, 20) } });
}

function cut(text, n) {
  const s = String(text || "");
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

function slotArt(context, track, player, total) {
  /* the 100x100 picture of $UA1, drawn at twice the size so the panel has
   * something to scale down rather than up */
  const n = 200;
  const c = document.createElement("canvas");
  c.width = c.height = n;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#141110";
  ctx.fillRect(0, 0, n, n);

  const art = cover(context, track);
  if (art) {
    ctx.globalAlpha = player.playing ? 1 : 0.45;
    square(ctx, art, 0, 0, n);
    ctx.globalAlpha = 1;
  } else {
    ctx.strokeStyle = "#2a2422";
    ctx.lineWidth = 6;
    ctx.strokeRect(3, 3, n - 6, n - 6);
    ctx.fillStyle = !track ? "#3a3330" : player.playing ? "#ec621c" : "#7a4a28";
    ctx.font = "120px 'Segoe UI Symbol', 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("♪", n / 2, n / 2 - 6);
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
  }

  // the two bars only make sense over a cover; without one the note is
  // already dim, and both together is a muddle
  if (!player.playing && track && art) {
    ctx.fillStyle = "rgba(20,17,16,0.55)";
    ctx.fillRect(0, 0, n, n);
    ctx.fillStyle = "#f2eeea";
    ctx.fillRect(n / 2 - 26, n / 2 - 30, 18, 60);
    ctx.fillRect(n / 2 + 8, n / 2 - 30, 18, 60);
  }

  const bh = 12;
  ctx.fillStyle = "rgba(12,10,9,0.75)";
  ctx.fillRect(0, n - bh, n, bh);
  ctx.fillStyle = player.playing ? "#ec621c" : "#6c6660";
  ctx.fillRect(0, n - bh, n * (total ? Math.min(1, (player.progress || 0) / total) : 0), bh);
  return c.toDataURL("image/png");
}

function send(context, layout) {
  try { $UD.setFeedback(context, layout); } catch (e) { Utils.warn("[hellrider] " + e); }
}

/* ---- the held voice -------------------------------------------------- */

function holdOn(context) {
  const k = KEYS[context];
  if (!k || k.held) return;
  const s = k.settings || {};
  if (!s.preset) return $UD.showAlert(context);
  k.held = true;
  draw(context);
  hit(context, "/trigger/preset/" + encodeURIComponent(s.preset) + "/hold/down" + fadeSuffix(s, "?"));
  clearTimeout(k.timer);
  k.timer = setTimeout(() => {
    Utils.warn("[hellrider] hold released by the watchdog");
    holdOff(context);
  }, MAX_HOLD_MS);
}

function holdOff(context) {
  const k = KEYS[context];
  if (!k || !k.held) return;
  const s = k.settings || {};
  k.held = false;
  clearTimeout(k.timer);
  draw(context);
  if (s.preset) {
    hit(context, "/trigger/preset/" + encodeURIComponent(s.preset) + "/hold/up" + fadeSuffix(s, "?"));
  }
}

/* ---- the plain taps -------------------------------------------------- */

const ONE_OF = {                       // field name -> what it may say
  music: ["cmd", ["toggle", "next", "previous", "like", "shuffle", "repeat", "mute"]],
  nowplaying: ["cmd", ["toggle", "next", "previous", "nothing"]],
  nowdial: ["cmd", ["toggle", "next", "previous"]],
  session: ["which", ["start", "end"]],
  bot: ["how", ["toggle", "join", "leave", "on", "off"]],
};

function pick(s, action) {
  const field = ONE_OF[action][0];
  const allowed = ONE_OF[action][1];
  return allowed.indexOf(s[field]) > -1 ? s[field] : allowed[0];
}

function tap(context) {
  const k = KEYS[context];
  const s = k.settings || {};
  switch (k.uuid) {
    case A.voice:
      if (!s.preset) return $UD.showAlert(context);
      return hit(context, "/trigger/preset/" + encodeURIComponent(s.preset) + fadeSuffix(s, "?"));
    case A.sound:
      if (!s.sound) return $UD.showAlert(context);
      return hit(context, "/trigger/sound/" + encodeURIComponent(s.sound));
    case A.scene:
      if (!s.scene) return $UD.showAlert(context);
      return hit(context, "/trigger/scene/" + encodeURIComponent(s.scene));
    case A.bypass:
      return hit(context, "/trigger/bypass" + fadeSuffix(s, "?"));
    case A.stop:
      return hit(context, "/trigger/sounds/stop-all");
    case A.morph:
      return hit(context, "/trigger/morph/toggle");
    case A.preview:
      return hit(context, "/trigger/preview/toggle");
    case A.gate:
      return hit(context, "/trigger/gate/toggle");
    case A.music:
      return hit(context, "/trigger/music/" + pick(s, "music"));
    case A.playlist: {
      if (!s.playlist) return $UD.showAlert(context);
      const again = ["next", "toggle", "restart"].indexOf(s.again) > -1 ? s.again : "next";
      return hit(context, "/trigger/playlist/" + encodeURIComponent(s.playlist) +
                 "?again=" + again + (s.shuffle ? "&shuffle=1" : ""));
    }
    case A.nowplaying: {
      const cmd = pick(s, "nowplaying");
      return cmd === "nothing" ? null : hit(context, "/trigger/music/" + cmd);
    }
    case A.session:
      return hit(context, "/trigger/session/" + pick(s, "session"));
    case A.bot:
      return hit(context, "/trigger/bot/" + pick(s, "bot"));
    case A.restart:
      return hit(context, "/trigger/engine/restart");
    case A.volume:
      return nudge(context, Number(s.to));     // a key sets a level, a knob rides it
    default:
      return null;
  }
}

/* ---- the knob -------------------------------------------------------- */
/*
 * A quick turn is twenty detents in a fraction of a second. The first
 * version fired one request per detent, all at once, and twenty clicks moved
 * the music by two: Hellrider added each one to a reading that was a second
 * old (fixed there, app/dial.py), and they arrived in whatever order the
 * network liked. So each knob now keeps ONE request in flight. Detents that
 * arrive meanwhile are added up and leave together the moment the answer is
 * back - nothing dropped, nothing reordered, and a fast spin costs a few
 * requests instead of twenty.
 *
 * Every detent, every send and every answer goes to UlanziDeck's log for
 * this plugin (logs\com.hellrider.ulanzideck.log, millisecond timestamps),
 * and the send carries its detent numbers and the time of the first one, so
 * Hellrider's logs\dial.log can be read side by side with it.
 */

/* Speed-up: the gap since the previous detent -> how many steps this one is
 * worth. A slow turn is fine control, a flick crosses the range. */
const SPEED = {
  off: [],
  gentle: [[120, 1.5], [70, 2], [35, 3]],
  strong: [[120, 2], [70, 4], [35, 6]],
};
const MOST = 10;                     // never more than ten steps for one detent

/* Fields UlanziDeck is known to send with a turn. Anything else is logged,
 * in case a future version starts reporting several detents in one event. */
const DIAL_FIELDS = new Set(["cmd", "uuid", "key", "actionid", "context", "param",
  "rotateEvent", "code", "cmdType", "controller", "device"]);
let DETENT = 0;                      // a running number for every detent seen

function plog(text) {
  try { $UD.logMessage(`${new Date().toISOString().slice(11, 23)} ${text}`, "info"); }
  catch (e) { /* an older app without logMessage */ }
  Utils.log("[hellrider] " + text);
}

function fmt(n) {
  return (n > 0 ? "+" : "") + (Math.round(n * 100) / 100);
}

function step(s) {
  const n = Math.abs(parseFloat(s.step));
  return isFinite(n) && n > 0 ? n : 1;
}

function speedUp(s, gap) {
  let m = 1;
  for (const [ms, x] of SPEED[s.accel] || SPEED.gentle) if (gap < ms) m = x;
  return m;
}

/* How many detents one event stands for. Today it is always one; if a deck
 * ever coalesces, it will say so in a field and we will honour it. */
function detentsIn(jsn) {
  for (const f of ["ticks", "count", "steps"]) {
    const n = parseInt(jsn[f], 10);
    if (n > 1 && n < 100) return n;
  }
  return 1;
}

function turned(jsn) {
  const k = remember(jsn);
  const s = k.settings || {};
  const now = Date.now();
  const how = jsn.rotateEvent || "";
  const sign = how.indexOf("left") > -1 ? -1 : 1;
  const held = how.indexOf("hold-") === 0;                // hold and turn: coarse
  const many = detentsIn(jsn);
  const d = k.dial || (k.dial = { pending: 0, busy: false, last: 0, first: 0, detents: [] });
  const gap = d.last ? now - d.last : Infinity;
  d.last = now;
  const mult = Math.min(MOST, speedUp(s, gap) * (held ? 3 : 1));
  const by = sign * step(s) * mult * many;
  const n = ++DETENT;
  d.pending += by;
  d.detents.push(n);
  if (!d.first) d.first = now;

  const odd = Object.keys(jsn).filter(f => !DIAL_FIELDS.has(f))
    .map(f => `${f}=${JSON.stringify(jsn[f])}`);
  plog(`dial ${jsn.key} detent #${n} ${how || "(no rotateEvent)"}` +
       `${many > 1 ? ` x${many}` : ""} gap=${gap === Infinity ? "-" : gap + "ms"}` +
       ` speed x${mult} -> ${fmt(by)}  pending ${fmt(d.pending)}` +
       `${d.busy ? " (a send is out)" : ""}${odd.length ? "  other fields: " + odd.join(" ") : ""}`);
  flush(jsn.context);
}

async function flush(context) {
  const k = KEYS[context];
  if (!k || !k.dial) return;
  const d = k.dial;
  if (d.busy || !d.pending) return;
  const delta = Math.round(d.pending * 100) / 100;
  const nums = d.detents.splice(0);
  const first = d.first;
  d.pending = 0;
  d.first = 0;
  d.busy = true;

  const target = k.uuid === A.nowdial ? "music" : ((k.settings || {}).target || "music");
  const label = nums.length > 1 ? `${nums[0]}-${nums[nums.length - 1]}` : String(nums[0]);
  const t0 = Date.now();
  plog(`dial ${decode(context)} send #${label} (${nums.length} detent${nums.length > 1 ? "s" : ""})` +
       ` delta=${fmt(delta)} -> ${target}`);
  const answer = await hit(context, `/trigger/volume/${encodeURIComponent(target)}` +
    `?delta=${delta}&seq=${encodeURIComponent(label)}&n=${nums.length}&pt=${first}`);
  plog(`dial ${decode(context)} answer #${label}: ${answer === null ? "FAILED" : answer} in ${Date.now() - t0}ms`);
  d.busy = false;

  if (answer !== null && k.uuid === A.volume) show(context, k, answer);
  if (d.pending) flush(context);          // what was turned while we waited
}

function decode(context) {
  return String(context).split("___")[1] || "?";
}

/* The websocket brings the real value along in a moment; this is so the key
 * moves under your fingers rather than a tick later. */
function show(context, k, answer) {
  k.drawn = null;
  const target = (k.settings || {}).target || "music";
  const text = answer + (target === "music" && !monitorMix(k) ? "%" : " dB");
  setIcon(context, 0, text);
}

/* A key (or a pushed knob) jumps to the value in its settings. */
async function nudge(context, to) {
  const k = KEYS[context];
  const target = (k.settings || {}).target || "music";
  const answer = await hit(context, `/trigger/volume/${encodeURIComponent(target)}` +
    `?to=${isFinite(to) ? to : 0}`);
  if (answer !== null) show(context, k, answer);
}

function monitorMix(k) {
  const l = LINKS[k.base];
  return !!(l && l.state && l.state.settings.music && l.state.settings.music.monitor);
}

/* ---- deck events ----------------------------------------------------- */

function remember(jsn) {
  const context = jsn.context;
  let k = KEYS[context];
  if (!k) k = KEYS[context] = { uuid: jsn.uuid, settings: {}, base: "", held: false, timer: 0, drawn: null };
  if (jsn.param) k.settings = jsn.param;
  rebase(context);
  if (!askedGlobal) {                 // the main service may only ask once it knows a key
    askedGlobal = true;
    try { $UD.getGlobalSettings(context); } catch (e) { /* older app */ }
  }
  return k;
}

function resettle(jsn) {
  const k = remember(jsn);
  k.drawn = null;                     // settings changed: whatever is on the key is stale
  draw(jsn.context);
  relook();
}

$UD.onAdd(jsn => { remember(jsn); draw(jsn.context); relook(); });

$UD.onDidReceiveGlobalSettings(jsn => {
  const g = (jsn && (jsn.settings || jsn.param)) || {};
  if (validTheme(g.theme)) GLOBAL_LOOK = { theme: g.theme, at: Number(g.themeAt) || 0 };
  relook();
});
$UD.onParamFromApp(resettle);
$UD.onParamFromPlugin(resettle);
$UD.onSetActive(jsn => { if (KEYS[jsn.context]) resettle(jsn); });

$UD.onKeyDown(jsn => {
  sawKeyDown = true;
  remember(jsn);
  if (jsn.uuid === A.hold) holdOn(jsn.context);
});

$UD.onKeyUp(jsn => {
  remember(jsn);
  if (jsn.uuid === A.hold) holdOff(jsn.context);
});

/* "run" is the click. For the hold key it is the press we already acted on,
 * unless this deck never sent one - then it is all we have, so toggle. */
$UD.onRun(jsn => {
  const k = remember(jsn);
  if (jsn.uuid === A.hold) {
    if (sawKeyDown) return;
    return k.held ? holdOff(jsn.context) : holdOn(jsn.context);
  }
  tap(jsn.context);
});

/* The knob under the track rides the music; a Volume knob rides its level. */
$UD.onDialRotate(jsn => {
  if (jsn.uuid !== A.volume && jsn.uuid !== A.nowdial) return;
  turned(jsn);
});

$UD.onDialDown(jsn => {
  const k = remember(jsn);
  if (k.uuid === A.volume) nudge(jsn.context, Number(k.settings.to));
  if (k.uuid === A.nowdial) hit(jsn.context, "/trigger/music/" + pick(k.settings, "nowdial"));
});

$UD.onClear(jsn => {
  const list = jsn.param || [];
  for (let i = 0; i < list.length; i++) {
    const context = list[i].context;
    const k = KEYS[context];
    if (!k) continue;
    holdOff(context);
    clearTimeout(k.timer);
    if (k.base && LINKS[k.base]) LINKS[k.base].keys.delete(context);
    delete KEYS[context];
  }
  // a machine nobody watches any more should not be reconnected to forever
  Object.keys(LINKS).forEach(base => {
    const l = LINKS[base];
    if (l.keys.size) return;
    clearTimeout(l.timer);
    if (l.ws) { l.ws.onclose = null; try { l.ws.close(); } catch (e) { /* already gone */ } }
    delete LINKS[base];
  });
});
