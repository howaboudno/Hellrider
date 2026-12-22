/* Music: the pop-out player (on every tab) and the Music page.
   Loaded before app.js and uses its helpers ($, el, api, toast, prefs, ...) -
   nothing in here runs before they exist. Player state comes as "music"
   pushes; commands go to YouTube Music Desktop through Hellrider. Liking any
   song and adding to playlists use the user's own account (app/ytaccount.py). */
"use strict";

const stroke = d => `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="${d}"/></svg>`;
const HEART = "M12 20.5S4 15.6 4 9.6A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 8 2.3c0 6-8 10.9-8 10.9z";
const MU = {
  heart: stroke(HEART),
  hearted: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="${HEART}"/></svg>`,
  add: stroke("M4 6h11 M4 11h11 M4 16h6 M17 13v7 M13.5 16.5h7"),
  mix: stroke("M12 10.4a1.6 1.6 0 1 0 0 3.2 1.6 1.6 0 0 0 0-3.2z M8.3 8.3a5.2 5.2 0 0 0 0 7.4 M15.7 8.3a5.2 5.2 0 0 1 0 7.4 M5.4 5.4a9.3 9.3 0 0 0 0 13.2 M18.6 5.4a9.3 9.3 0 0 1 0 13.2"),
  shuffle: stroke("M4 7h3c4 0 6 10 10 10h3 M4 17h3c1.6 0 2.8-1.5 4-3.4 M13.2 10c1.1-1.7 2.3-3 3.8-3h3 M17.5 4.5 20 7l-2.5 2.5 M17.5 14.5 20 17l-2.5 2.5"),
  repeat: stroke("M17 3l3 3-3 3 M7 21l-3-3 3-3 M20 6H8a4 4 0 0 0-4 4v1 M4 18h12a4 4 0 0 0 4-4v-1"),
  repeat1: stroke("M17 3l3 3-3 3 M7 21l-3-3 3-3 M20 6H8a4 4 0 0 0-4 4v1 M4 18h12a4 4 0 0 0 4-4v-1 M11 10.5l1.5-1v5"),
  dots: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 4.2a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6zm0 6a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6zm0 6a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6z"/></svg>`,
  down: stroke("M6 9.5l6 6 6-6"),
  up: stroke("M6 14.5l6-6 6 6"),
  back: stroke("M14.5 6l-6 6 6 6"),
  next: stroke("M4 6h16 M4 11h9 M4 16h7 M16 12.5v7l5-3.5z"),
  end: stroke("M4 6h16 M4 11h16 M4 16h9 M17 14v6 M14 17h6"),
};

/* ---------------------------------------------------------------- pop-overs */

let pop = null;
function closePop() {
  if (!pop) return false;
  pop.remove(); pop = null;
  $$(".open-pop").forEach(n => n.classList.remove("open-pop"));
  document.removeEventListener("pointerdown", popOutside, true);
  return true;
}
function popOutside(e) {
  if (!pop || pop.contains(e.target)) return;
  if (e.target.closest && e.target.closest(".open-pop")) return;      // its own button toggles it
  closePop();
}
function openPop(anchor, label, ...content) {
  if (anchor.classList.contains("open-pop")) { closePop(); return null; }
  closePop();
  const box = el("div", "pop"); box.setAttribute("role", "dialog"); box.setAttribute("aria-label", label);
  const home = anchor.closest("[data-color]"); if (home) box.dataset.color = home.dataset.color;
  box.append(...content);
  document.body.appendChild(box);
  const z = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;     // the text-size setting
  const r = anchor.getBoundingClientRect(), w = box.offsetWidth * z, h = box.offsetHeight * z;   // not its rect: it opens at 85 %
  const x = Math.min(innerWidth - w - 12, Math.max(12, r.right - w));
  const below = r.bottom + 8 + h <= innerHeight - 12;
  const y = below ? r.bottom + 8 : Math.max(12, r.top - h - 8);
  box.style.left = `${x / z}px`; box.style.top = `${y / z}px`;
  pop = box; anchor.classList.add("open-pop");
  setTimeout(() => document.addEventListener("pointerdown", popOutside, true));
  return box;
}
function menuItem(svg, label, fn) {
  const b = el("button", "pop-item"); b.innerHTML = svg; b.appendChild(el("span", "", label));
  b.onclick = e => { e.stopPropagation(); closePop(); fn(); };
  return b;
}

/* ---------------------------------------------------------------- songs: like, add, mix, queue */

const music = { data: null, el: null, seeking: false, scrub: false, at: 0 };
const mcmd = (command, data) => api("/api/music/cmd", "POST", data === undefined ? { command } : { command, data });
const likes = new Map();                           // videoId -> liked, for songs that are not playing
const account = () => (music.data && music.data.account) || { configured: false, connected: false };
const songOf = it => ({ videoId: it.videoId, title: it.title, artist: it.artist || it.subtitle || "", thumb: it.thumb || null });
const nowSong = () => { const t = music.data && music.data.track; return t && t.id ? { videoId: t.id, title: t.title, artist: t.artist, thumb: t.thumb } : null; };

function isLiked(vid) {
  const t = music.data && music.data.track;
  if (t && t.id === vid && [0, 1, 2].includes(t.like)) return t.like === 2;
  return !!likes.get(vid);
}
function paintLike(b, vid) {
  const on = isLiked(vid), t = on ? "Remove from liked songs" : "Like";
  b.dataset.vid = vid || ""; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on));
  b.title = t; b.setAttribute("aria-label", t);
  swapIcon(b, on ? MU.hearted : MU.heart);
}
const paintLikes = () => $$(".like-btn[data-vid]").forEach(b => b.dataset.vid && paintLike(b, b.dataset.vid));
function setLiked(vid, on) {
  likes.set(vid, on);
  const t = music.data && music.data.track;
  if (t && t.id === vid && [0, 1, 2].includes(t.like)) t.like = on ? 2 : 1;
  paintLikes();
}
async function toggleLike(vid, anchor) {
  const on = !isLiked(vid);
  setLiked(vid, on);
  const r = await api("/api/music/like", "POST", { videoId: vid, like: on });
  if (r && r.ok) return;
  setLiked(vid, !on);
  if (r && r.need === "account") askAccount(anchor, "Hellrider can like the song that is playing. For any other song it needs your Google account, once.");
}
function likeButton(vid) {
  const b = iconBtn("like-btn", "", "Like", () => toggleLike(b.dataset.vid, b));
  paintLike(b, vid);
  return b;
}
async function loadLikes(ids) {
  ids = [...new Set(ids.filter(v => v && !likes.has(v)))];
  if (!ids.length || !account().connected) return;
  const r = await api("/api/music/liked", "POST", { ids });
  if (r && r.liked) { for (const [k, v] of Object.entries(r.liked)) likes.set(k, v); paintLikes(); }
}
function askAccount(anchor, why) {
  const go = el("button", "mini-pill primary", "Set it up"); go.onclick = () => { closePop(); openAccountSettings(); };
  openPop(anchor, "Google account needed", el("div", "pop-title", "One step first"), el("div", "pop-text", why), go);
}
function openAccountSettings() {
  prefs.set("hr.settingsTab", "music"); openSheet("settings");
  const t0 = Date.now(), look = () => { const s = $("#account-section"); if (s) s.scrollIntoView({ block: "start" }); else if (Date.now() - t0 < 4000) setTimeout(look, 100); };
  look();
}

/* "Add to playlist": your playlists, or a new one */
function openAddTo(anchor, song) {
  if (!account().connected) { askAccount(anchor, "To add songs to your playlists, Hellrider needs your Google account, once."); return; }
  const list = el("div", "pop-list");
  const add = async body => {
    const r = await api("/api/music/playlist-add", "POST", { videoId: song.videoId, ...body });
    if (r && r.ok) toast(`Added to ${body.title || body.name}`);
    else if (r && r.need === "account") toast("Sign in to Google first: gear > Music", "warning");
  };
  for (const p of ((music.data && music.data.playlists) || []).filter(p => p.id !== "LM" && !p.followed)) {
    const b = el("button", "pop-item", ""); b.appendChild(el("span", "", (p.title || "").trim()));
    b.onclick = () => { closePop(); add({ playlistId: p.id, name: p.title }); };
    list.appendChild(b);
  }
  const form = el("form", "pop-new");
  const name = document.createElement("input"); name.type = "text"; name.placeholder = "New playlist…"; name.maxLength = 100; name.setAttribute("aria-label", "Name of a new playlist");
  const ok = el("button", "mini-pill", "Create"); ok.type = "submit";
  form.append(name, ok);
  form.onsubmit = e => { e.preventDefault(); const t = name.value.trim(); if (!t) { name.focus(); return; } closePop(); add({ title: t }); };
  openPop(anchor, `Add ${song.title || "this song"} to a playlist`, el("div", "pop-title", "Add to playlist"), list, form);
}

/* Other people's playlists. YouTube Music Desktop only tells Hellrider about
   the ones you can edit, so the followed ones are kept here (app/ytfollowed.py). */
const bareId = id => String(id || "").replace(/^VL/, "");
const knownPlaylist = id => ((music.data && music.data.playlists) || []).find(p => bareId(p.id) === bareId(id));
const canFollow = id => /^[\w-]{10,}$/.test(bareId(id)) && !/^RD(?!CLAK)/.test(bareId(id)) && !knownPlaylist(id);
async function followPlaylists(body) {
  const r = await api("/api/music/playlists/follow", "POST", body);
  if (!r || !r.ok) return false;
  const said = [];
  if (r.added.length) said.push(r.added.length === 1 ? `Added ${r.added[0]}` : `Added ${r.added.length} playlists`);
  if (r.have.length) said.push(r.have.length === 1 ? `${r.have[0]} was already there` : `${r.have.length} were already there`);
  if (r.failed.length) said.push(`${r.failed.length} could not be opened (private?)`);
  if (r.left) said.push(`${r.left} left over, paste those again`);
  toast(said.join(". "), r.failed.length || r.left ? "warning" : undefined);
  return true;
}
async function unfollowPlaylist(it) {
  const r = await api("/api/music/playlists/unfollow", "POST", { playlistId: it.playlistId });
  if (r && r.ok) toast(`Removed ${it.title} from Hellrider`);
}
function openFollow(anchor) {
  const form = el("form", "pop-new"), box = document.createElement("input");
  box.type = "text"; box.placeholder = "Paste playlist links"; box.setAttribute("aria-label", "Playlist links");
  box.onpaste = e => { const t = e.clipboardData.getData("text"); if (/\n/.test(t)) { e.preventDefault(); box.setRangeText(t.trim().replace(/\s+/g, " ") + " ", box.selectionStart, box.selectionEnd, "end"); } };   // one line would run the links together
  const ok = el("button", "mini-pill", "Add"); ok.type = "submit"; form.append(box, ok);
  form.onsubmit = async e => { e.preventDefault(); if (!box.value.trim()) { box.focus(); return; } ok.disabled = true; if (await followPlaylists({ text: box.value })) closePop(); else ok.disabled = false; };
  const parts = [el("div", "pop-title", "Add a followed playlist"), el("div", "pop-text", "In YouTube Music: open the playlist, Share, Copy link. You can paste several links at once."), form];
  const now = music.data && music.data.playlistId;
  if (now && canFollow(now)) parts.push(menuItem(MU.add, "Add the playlist that is playing", () => followPlaylists({ playlistId: now })));
  openPop(anchor, "Add a followed playlist", ...parts);
}

function playItem(it, opt = {}) {
  const body = opt.mix ? { videoId: it.videoId, radio: true }
    : it.videoId ? { videoId: it.videoId, ...(opt.from ? { playlistId: opt.from } : {}) }
    : it.playlistId ? { playlistId: it.playlistId } : { browseId: it.browseId };
  api("/api/music/play-item", "POST", body).then(r => { if (r && r.ok) toast(opt.mix ? `Mix from ${it.title}` : `Playing ${it.title}`); });
}
function enqueue(it, op) {
  const body = it.videoId ? { videoId: it.videoId } : it.playlistId ? { playlistId: it.playlistId } : { browseId: it.browseId };
  api("/api/music/queue", "POST", { op, ...body }).then(r => { if (r && r.ok) toast(op === "next" ? "Plays next" : "Added to the queue"); });
}
const startMix = song => playItem(song, { mix: true });

/* everything you can do with a song, on its "more" button */
function songMenu(anchor, it, opt = {}) {
  const song = it.videoId ? songOf(it) : null, items = [];
  if (!opt.queueIndex && opt.queueIndex !== 0) items.push(menuItem(UI.play, "Play", () => playItem(it, { from: opt.from })));
  else items.push(menuItem(UI.play, "Play now", () => mcmd("playQueueIndex", opt.queueIndex)));
  if (song) {
    items.push(menuItem(MU.mix, "Start a mix", () => startMix(song)));
    items.push(menuItem(isLiked(song.videoId) ? MU.hearted : MU.heart, isLiked(song.videoId) ? "Remove from liked songs" : "Like", () => toggleLike(song.videoId, anchor)));
    items.push(menuItem(MU.add, "Add to playlist…", () => openAddTo(anchor, song)));
  }
  items.push(menuItem(MU.next, "Play next", () => enqueue(it, "next")));
  items.push(menuItem(MU.end, "Add to queue", () => enqueue(it, "end")));
  if (it.type === "playlist" && it.playlistId) {
    const known = knownPlaylist(it.playlistId);
    if (known && known.followed && !known.saved) items.push(menuItem(UI.cross, "Remove from Hellrider", () => unfollowPlaylist(it)));
    else if (canFollow(it.playlistId)) items.push(menuItem(MU.add, "Add to followed playlists", () => followPlaylists({ playlistId: it.playlistId })));
  }
  if (opt.queueIndex >= 0) items.push(menuItem(UI.cross, "Remove from queue", () => api("/api/music/queue", "POST", { op: "remove", index: opt.queueIndex })));
  openPop(anchor, it.title || "Song", el("div", "pop-title", it.title || "Song"), ...items);
}

/* ---------------------------------------------------------------- the player */

function onMusic(d) {
  const was = music.data && music.data.account && music.data.account.connected;
  const before = music.data && music.data.track && music.data.track.id;
  music.data = d; music.at = performance.now();
  renderMusic();
  if (d.account && d.account.connected && !was) { likes.clear(); mpage.sig = {}; if (!$("#settings").classList.contains("hidden")) renderSettings(); }
  if (document.body.dataset.app === "music") renderMusicPage(false, before !== (d.track && d.track.id));
}
const progressNow = () => {
  const p = music.data && music.data.player; if (!p) return 0;
  return (p.progress || 0) + (p.playing ? (performance.now() - music.at) / 1000 : 0);
};
function paintProgress() {
  const e = music.el, d = music.data; if (!e || !d || !d.player || music.scrub) return;
  const dur = (d.track && d.track.duration) || 0, now = Math.min(dur || 1e9, progressNow());
  e.t0.textContent = fmtT(now); e.t1.textContent = fmtT(dur);
  e.seek.max = dur || 1; e.seek.value = now; e.seek.disabled = !dur;
  e.seek.style.setProperty("--fill", `${dur ? 100 * now / dur : 0}%`);
}
setInterval(() => { if (!document.hidden && music.data && music.data.player && music.data.player.playing) paintProgress(); }, 500);

/* Whole on the Music tab, small on every other one. The arrow changes that
   until the next change of tab. */
const playerMini = () => music.miniOverride ?? (document.body.dataset.app !== "music");
function setPlayerMini(on) { music.miniOverride = on; renderMusic(); }
function syncPlayerHeight() {
  const box = $("#music"), gone = box.classList.contains("hidden");
  document.documentElement.style.setProperty("--player-h", gone ? "0px" : `${box.offsetHeight + 14}px`);
}

function buildPlayer(box) {
  box.textContent = "";
  const row = el("div", "mu-row");

  const top = el("div", "mu-top");
  const open = el("button", "mu-open"); open.title = "Show the Music tab"; open.onclick = () => setAppTab("music");
  const art = el("div", "mu-art"); art.innerHTML = UI.music;
  const meta = el("div", "mu-meta"), title = el("div", "mu-title", "—"), artist = el("div", "mu-artist", "");
  meta.append(title, artist); open.append(art, meta);
  const like = iconBtn("like-btn", "", "Like", () => { const s = nowSong(); if (s) toggleLike(s.videoId, like); });
  const add = iconBtn("add-btn", MU.add, "Add this song to a playlist", () => { const s = nowSong(); if (s) openAddTo(add, s); });
  const mix = iconBtn("mix-btn", MU.mix, "Start a mix from this song", () => { const s = nowSong(); if (s) startMix(s); });
  top.append(open, like, add, mix);

  const mid = el("div", "mu-mid"), ctl = el("div", "mu-ctl");
  const shuffle = iconBtn("extra", MU.shuffle, "Shuffle what is up next", () => mcmd("shuffle").then(r => { if (r && r.ok) toast("Shuffled"); }));
  const prev = iconBtn("prev", UI.prev, "Previous", () => mcmd("previous"));
  const pp = iconBtn("big", UI.play, "Play", playPause);
  const next = iconBtn("", UI.next, "Next", () => mcmd("next"));
  const rep = iconBtn("extra rep", MU.repeat, "Repeat", () => {
    const p = music.data.player, to = { 0: 1, 1: 2, 2: 0 }[p.repeat] ?? 1;
    p.repeat = to; renderMusic(); mcmd("repeatMode", to);
  });
  ctl.append(shuffle, prev, pp, next, rep);
  const time = el("div", "mu-time"), t0 = el("span", "num", "0:00"), t1 = el("span", "num", "0:00");
  const seek = document.createElement("input"); seek.type = "range"; seek.className = "mu-seek"; seek.min = 0; seek.max = 1; seek.step = 1; seek.setAttribute("aria-label", "Position in the song");
  seek.addEventListener("input", () => { music.scrub = true; t0.textContent = fmtT(Number(seek.value)); seek.style.setProperty("--fill", `${100 * seek.value / (seek.max || 1)}%`); });
  seek.addEventListener("change", () => {
    const to = Math.round(Number(seek.value)); music.scrub = false;
    music.data.player.progress = to; music.at = performance.now(); mcmd("seekTo", to);
  });
  time.append(t0, seek, t1); mid.append(ctl, time);

  const side = el("div", "mu-side");
  const vol = el("label", "mu-sl"), vr = document.createElement("input"), vv = el("span", "v", "");
  vr.type = "range"; vr.min = 0; vr.max = 100; vr.step = 1; vr.title = "YouTube Music volume (what you hear) — Discord is compensated and does not change";
  vol.append(el("span", "", "You hear"), vr, vv);
  const vFill = () => vr.style.setProperty("--fill", `${(vr.value - vr.min) / (vr.max - vr.min) * 100}%`);
  /* YouTube Music's companion server rate-limits commands: while dragging
     send at most one every 900 ms, and always the final value on release */
  let volLast = 0, volTimer = null, volPending = null;
  const sendVol = v => { const mon = state.engine && state.engine.settings.music && state.engine.settings.music.monitor; if (mon) api("/api/settings", "PUT", { music: { monitor_db: v } }); else mcmd("setVolume", v); };
  const pushVol = (v, final) => {
    volPending = v;
    const wait = final ? 0 : Math.max(0, (music.data && music.data.source === "builtin" ? 60 : 900) - (Date.now() - volLast));
    if (volTimer) { if (!final) return; clearTimeout(volTimer); }
    volTimer = setTimeout(() => { volTimer = null; volLast = Date.now(); const x = volPending; volPending = null; if (x !== null) sendVol(x); }, wait);
  };
  vr.addEventListener("input", () => { vv.textContent = vr.max == 6 ? `${vr.value > 0 ? "+" : ""}${vr.value} dB` : vr.value; vFill(); pushVol(Number(vr.value), false); });
  vr.addEventListener("change", () => pushVol(Number(vr.value), true));
  for (const [ev, on] of [["pointerdown", true], ["pointerup", false], ["pointercancel", false]]) vr.addEventListener(ev, () => { music.seeking = on; });
  const mute = iconBtn("mumute", UI.ear, "Mute for me only (monitor mode)", () => { const m = state.engine.settings.music; api("/api/settings", "PUT", { music: { monitor_mute: !m.monitor_mute } }); });
  const disc = el("label", "mu-sl"), dr = document.createElement("input"), dv = el("span", "v", "");
  dr.type = "range"; dr.min = -40; dr.max = 12; dr.step = 1; dr.title = "How loud the music bot plays in Discord"; disc.append(el("span", "", "Discord"), dr, dv);
  const dFill = () => dr.style.setProperty("--fill", `${(Number(dr.value) + 40) / 52 * 100}%`);
  const pushDisc = throttle(v => api("/api/settings", "PUT", { discord: { gain_db: v } }), 120);
  dr.addEventListener("input", () => { dv.textContent = `${dr.value > 0 ? "+" : ""}${dr.value} dB`; dFill(); pushDisc(Number(dr.value)); });
  const duck = el("span", "mu-duck"); duck.append(el("i"), el("span", "", "duck")); duck.title = "Lights up while your voice ducks the music";
  const sliders = el("div", "mu-sliders"); sliders.append(vol, disc);
  side.append(sliders, mute, duck);

  const fold = iconBtn("fold", MU.down, "Make the player small", () => setPlayerMini(!box.classList.contains("mini")));
  /* the music bot: in the voice channel, Discord hears the music; out of it, not.
     On the whole player only - the small one stays small. */
  const bot = el("button", "mini-pill mu-bot"), botCap = el("span", "mu-bot-cap", "music bot"), botAct = el("span", "mu-bot-act", "Join");
  bot.append(botCap, botAct);
  bot.onclick = () => botJoinLeave();
  row.append(top, mid, side, bot, fold);
  const note = el("div", "mu-note hidden");
  box.append(note, row);
  music.el = { row, art, title, artist, like, add, mix, t0, t1, seek, pp, rep, vr, vv, vFill, dr, dv, dFill, duck, note, mute, vol, fold, bot, botCap, botAct };
  new ResizeObserver(syncPlayerHeight).observe(box);
}
function playPause() {
  const p = music.data && music.data.player;
  if (p) { p.progress = progressNow(); music.at = performance.now(); p.playing = !p.playing; renderMusic(); }   // shown at once
  mcmd("playPause");
}

function renderMusic() {
  const box = $("#music"); if (!box) return;
  const d = music.data, ms = (state.engine && state.engine.settings.music) || {};
  const tap = state.engine && state.engine.music_tap;
  const live = !!(d && d.connected && d.authed), pairing = !!(d && d.pairing && (d.pairing.active || d.pairing.error));
  // on every tab while YouTube Music is there; what to do about it when not, on the Music tab only
  const show = !isLite() && (live || ((pairing || document.body.dataset.app === "music") && !!(d && (d.paired || d.connected || pairing))));
  box.classList.toggle("hidden", !show);
  if (!music.el) buildPlayer(box);           // once, then updated in place: a push must not rebuild a slider mid-drag
  const e = music.el, mini = live && playerMini();
  box.classList.toggle("mini", mini); box.classList.toggle("bare", !live);
  if (!show) { syncPlayerHeight(); return; }
  swapIcon(e.fold, mini ? MU.up : MU.down);
  const ft = mini ? "Show the whole player" : "Make the player small"; e.fold.title = ft; e.fold.setAttribute("aria-label", ft);

  // what needs saying
  const notes = []; let bad = false;
  if (!d || !d.paired) notes.push("Not connected to YouTube Music.");
  else if (!d.connected && d.source === "builtin") { notes.push(d.error || "YouTube Music is starting…"); bad = !!d.error; }
  else if (!d.connected) { notes.push(d.error || "YouTube Music Desktop is not running."); bad = true; }
  else if (!d.authed) { notes.push(d.error || "Not authorised — pair again in Settings → Music."); bad = true; }
  if (live && d.notice) { notes.push(d.notice); bad = true; }
  if (live && d.source === "builtin") {
    if (d.output && (d.output.state === "missing" || d.output.state === "error") && d.bot && d.bot.configured) { notes.push(`The music cannot play on “${d.output.wanted}” (${d.output.error}): Discord may hear nothing`); bad = true; }
    else if (!d.signed_in) notes.push("Not signed in to YouTube Music: adverts play, and your playlists are missing (Settings → Music)");
  }
  if (live && d.refused) { notes.push(`YouTube Music does not play this song: ${d.refused}`); bad = true; }
  const bot = d && d.bot;
  if (live && bot) {
    if (bot.status === "joined" && bot.joined) {
      if (tap && tap.state !== "running") { notes.push(tap.error || `Music tap: ${tap.state}`); bad = true; }
      if (tap && tap.source_muted) { notes.push("YouTube Music itself is muted — Discord gets nothing. Unmute it there; mute yourself with the ear button (monitor mode) or the GoXLR fader."); bad = true; }
      const f = bot.frames || 0, prev = music.botFrames || { f: 0, starved: 0, quiet: 0 };
      if (f - prev.f >= 100) {                       // judge the last ~2 s of frames
        const st = (bot.starved - prev.starved) / (f - prev.f), qu = (bot.quiet - prev.quiet) / (f - prev.f);
        music.botSilent = st > 0.8 ? "starved" : qu > 0.95 ? "quiet" : "";
        music.botFrames = { f, starved: bot.starved, quiet: bot.quiet };
      }
      if (music.botSilent === "starved") { notes.push("The bot is sending silence: the music tap is not feeding it (Settings → Music)"); bad = true; }
      else notes.push(`♪ bot in ${bot.joined.channel}` + (music.botSilent === "quiet" ? " — nothing on the Game channel right now" : ""));
    }
    else if (bot.status === "online") notes.push("Discord does not hear the music: the bot is not in a voice channel");
    else if (!bot.configured) notes.push("Discord does not hear the music: set up the music bot in Settings → Music.");
    else if (bot.status === "off") notes.push("The music bot is off (Settings → Music).");
    else if (bot.status === "starting") notes.push("The music bot is starting…");
    else { notes.push(bot.error || `Discord bot: ${bot.status}`); bad = true; }
  }
  e.note.textContent = "";
  e.note.classList.toggle("err", pairing ? !!d.pairing.error : bad);
  e.note.classList.toggle("hidden", !pairing && (!notes.length || (mini && !bad)));
  if (pairing) {
    if (d.pairing.code) e.note.append(el("span", "", "Click Allow in YouTube Music for code"), el("span", "mu-code", d.pairing.code));
    else e.note.append(el("span", "", d.pairing.error || "Asking YouTube Music…"));
  } else if (notes.length) e.note.append(el("span", "", notes.join("  ·  ")));
  paintBotButton();
  if ((!d || !d.paired) && !(d && d.pairing && d.pairing.active)) { const b = el("button", "mini-pill primary", "Connect to YouTube Music"); b.onclick = async () => { const r = await api("/api/music/pair", "POST"); if (r && r.ok) toast("Now click Allow in YouTube Music", "warning", 9000); }; e.note.appendChild(b); }

  e.row.classList.toggle("hidden", !live);
  syncPlayerHeight();
  if (!live) return;
  const tr = d.track, pl = d.player, song = nowSong();
  if (tr && tr.thumb) { if (e.art.dataset.src !== tr.thumb) { e.art.dataset.src = tr.thumb; e.art.innerHTML = ""; const img = document.createElement("img"); img.src = tr.thumb; img.alt = ""; e.art.appendChild(img); } }
  else if (e.art.dataset.src) { e.art.dataset.src = ""; e.art.innerHTML = UI.music; }
  e.title.textContent = tr ? (tr.title || "—") : "Nothing playing"; e.title.title = e.title.textContent;
  e.artist.textContent = tr ? [tr.artist, tr.album].filter(Boolean).join(" · ") : "pick something to play";
  for (const b of [e.like, e.add, e.mix]) b.disabled = !song;
  paintLike(e.like, song ? song.videoId : "");
  paintProgress();
  swapIcon(e.pp, pl.playing ? UI.pause : UI.play); const pt = pl.playing ? "Pause" : "Play"; e.pp.title = pt; e.pp.setAttribute("aria-label", pt);
  swapIcon(e.rep, pl.repeat === 2 ? MU.repeat1 : MU.repeat); e.rep.classList.toggle("on", pl.repeat === 1 || pl.repeat === 2);
  const rt = pl.repeat === 2 ? "Repeats this song" : pl.repeat === 1 ? "Repeats the queue" : "Repeat is off"; e.rep.title = rt; e.rep.setAttribute("aria-label", rt);
  if (ms.monitor) {
    // monitor mode: the slider is Hellrider's headphone level, the button is mute-for-me
    if (e.vr.max != 6) { e.vr.min = -40; e.vr.max = 6; }
    e.mute.classList.remove("hidden"); e.mute.classList.toggle("on", !!ms.monitor_mute); e.mute.title = ms.monitor_mute ? "Muted for you — Discord still hears it. Tap to unmute" : "Mute for me only (Discord keeps hearing it)";
    if (!music.seeking && document.activeElement !== e.vr) { e.vr.value = ms.monitor_db ?? 0; e.vv.textContent = ms.monitor_mute ? "muted" : `${e.vr.value > 0 ? "+" : ""}${e.vr.value} dB`; e.vFill(); }
    e.vol.title = "Your headphone level for the music (Hellrider plays it) — Discord is separate";
  } else {
    if (e.vr.max != 100) { e.vr.min = 0; e.vr.max = 100; }
    e.mute.classList.add("hidden");
    if (!music.seeking && pl.volume != null && document.activeElement !== e.vr) { e.vr.value = pl.volume; e.vv.textContent = pl.muted ? "muted" : pl.volume; e.vFill(); }
  }
  const dc = (state.engine && state.engine.settings.discord) || {};
  if (document.activeElement !== e.dr) { e.dr.value = dc.gain_db ?? 0; e.dv.textContent = `${e.dr.value > 0 ? "+" : ""}${e.dr.value} dB`; e.dFill(); }
  e.duck.classList.toggle("hidden", !ms.duck_enabled || !(d.bot && d.bot.status === "joined"));
}

/* The bot button on the whole player: Join sends the bot into the voice channel
   you are in (or its home channel), switching it on first if it is off - the
   same as a routine's "bot join"; Leave takes it out. */
function paintBotButton() {
  const e = music.el; if (!e) return;
  const bot = music.data && music.data.bot, busy = music.botBusy;
  e.bot.classList.toggle("hidden", !bot || !bot.configured);
  if (!bot || !bot.configured) return;
  const inside = bot.status === "joined" && !!bot.joined;
  e.bot.classList.toggle("primary", !inside && !busy);
  e.bot.disabled = !!busy || bot.status === "starting";
  e.botAct.textContent = busy === "join" ? "Joining…" : busy === "leave" ? "Leaving…" : bot.status === "starting" ? "Starting…" : inside ? "Leave" : "Join";
  e.botCap.textContent = inside ? `in ${bot.joined.channel}` : "music bot";
  const tip = inside ? `The music bot leaves ${bot.joined.channel} — Discord stops hearing the music`
    : "The music bot joins the voice channel you are in (or its home channel) — then Discord hears the music";
  e.bot.title = tip; e.bot.setAttribute("aria-label", tip);
}
async function botJoinLeave() {
  const bot = music.data && music.data.bot;
  if (!bot || music.botBusy) return;
  const how = bot.status === "joined" ? "leave" : "join";
  music.botBusy = how; paintBotButton();
  try {
    const r = await fetch(`/trigger/bot/${how}`), t = await r.text();
    if (!r.ok) toast(t || `The bot could not ${how}`, "error", 8000);
  } catch { toast("Request failed — is Hellrider running?", "error"); }
  music.botBusy = null; paintBotButton();
}

/* ---------------------------------------------------------------- the Music page
   Left: find something (your playlists and recent songs, search results, or the
   inside of a playlist, album or artist). Right: what is up next. */

const mpage = { kind: "songs", q: "", views: [], sig: {}, recent: [], home: { listen_again: [], mixes: [] }, turn: 0 };

function artBox(it) {
  const a = el("div", "pl-art");
  if (it.thumb) a.style.backgroundImage = `url("${it.thumb}")`; else a.innerHTML = UI.music;
  return a;
}
/* one row for anything: a song plays when tapped, the rest opens */
function resultRow(it, opt = {}) {
  const isSong = !!it.videoId && it.type !== "album" && it.type !== "playlist";
  const row = el("div", "pl-row"); row.setAttribute("role", "button"); row.tabIndex = 0;
  if (isSong) row.dataset.song = it.videoId;
  const wrap = el("div", "mu-meta"); wrap.append(el("div", "pl-title", it.title || "—"), el("div", "pl-sub", it.subtitle || it.type || ""));
  const tools = el("div", "pl-tools");
  const go = () => isSong ? playItem(it, { from: opt.from }) : openItem(it);
  row.append(artBox(it), wrap);
  if (it.duration) row.appendChild(el("div", "pl-dur", it.duration));
  const more = iconBtn("more", MU.dots, "More", () => songMenu(more, it, { from: opt.from }));
  if (isSong) {
    const add = iconBtn("extra", MU.add, "Add to playlist", () => openAddTo(add, songOf(it)));
    const like = likeButton(it.videoId); like.classList.add("extra");
    tools.append(like, add, iconBtn("extra", MU.mix, "Start a mix from this song", () => startMix(songOf(it))), more);
  } else if (it.type !== "artist") tools.append(iconBtn("", UI.play, `Play ${it.title}`, () => playItem(it)), more);
  row.appendChild(tools);
  row.title = isSong ? "Play" : "Open";
  row.onclick = go;
  row.onkeydown = ev => { if (ev.target === row && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); go(); } };
  row.oncontextmenu = ev => { if (it.type === "artist") return; ev.preventDefault(); songMenu(more, it, { from: opt.from }); };
  return row;
}
function listOf(items, opt) {
  const box = el("div", "pl-list");
  for (const it of items) box.appendChild(resultRow(it, opt));
  loadLikes(items.map(i => i.videoId)); markPlaying();
  return box;
}
function markPlaying() {
  const id = music.data && music.data.track && music.data.track.id;
  $$(".pl-row[data-song], .mu-tile[data-song]").forEach(r => r.classList.toggle("sel", r.dataset.song === id));
}

/* the browse panel shows the top of a stack of views; Back takes one off */
const browse = () => $("#mu-browse");
function showView(v, push = true) {
  if (push) { const top = mpage.views[mpage.views.length - 1]; if (top) top.scroll = browse().scrollTop; mpage.views.push(v); }
  mpage.turn++;
  drawView();
}
function goBack() { mpage.views.pop(); mpage.turn++; drawView(); browse().scrollTop = (mpage.views[mpage.views.length - 1] || mpage).scroll || 0; }
function drawView() {
  const v = mpage.views[mpage.views.length - 1], box = browse();
  $("#mu-back").classList.toggle("hidden", !v);
  $("#mu-kinds").classList.toggle("hidden", !v || v.kind !== "search");
  box.textContent = ""; box.scrollTop = 0;
  if (!v) drawHome(box); else v.draw(box);
  markPlaying();
}
/* a mix tile is about its song once you open its menu */
const menuSong = it => it.mix ? { ...it, mix: false, title: it.song_title, subtitle: it.artist } : it;
/* a row of covers: tap plays (a mix: the mix), right-click or ⋮ has the rest */
function shelf(title, items, note) {
  if (!items.length) return null;
  const sec = el("section", "mu-shelf"), head = el("div", "mu-head"); head.append(el("h3", "", title));
  if (note) head.appendChild(el("span", "mu-head-note", note));
  const row = el("div", "mu-tiles");
  for (const it of items) {
    const t = el("div", "mu-tile" + (it.mix ? " mix" : "")); t.setAttribute("role", "button"); t.tabIndex = 0;
    if (it.videoId) t.dataset.song = it.videoId;
    const art = artBox(it); art.classList.add("mu-tile-art");
    const go = iconBtn("mu-tile-play", it.mix ? MU.mix : UI.play, it.mix ? `Play ${it.title}` : `Play ${it.title}`, ev => { ev.stopPropagation(); play(); });
    art.appendChild(go);
    const more = iconBtn("more", MU.dots, "More", () => songMenu(more, menuSong(it)));
    const text = el("div", "mu-tile-text"); text.append(el("div", "mu-tile-title", it.title || "—"), el("div", "pl-sub", it.subtitle || ""));
    const foot = el("div", "mu-tile-foot"); foot.append(text, more);
    t.append(art, foot); t.title = `${it.title}${it.subtitle ? " · " + it.subtitle : ""}`;
    const play = () => playItem(it, it.mix ? { mix: true } : {});
    t.onclick = play;
    t.onkeydown = ev => { if (ev.target === t && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); play(); } };
    t.oncontextmenu = ev => { ev.preventDefault(); songMenu(more, menuSong(it)); };
    row.appendChild(t);
  }
  sec.append(head, row);
  return sec;
}
function drawHome(box) {
  const d = music.data || {};
  if (!d.paired) { box.appendChild(el("div", "set-note", "Connect YouTube Music (Settings → Music) to see your playlists.")); }
  const h = mpage.home || {};
  for (const s of [shelf("Listen again", h.listen_again || [], "what you play most"), shelf("Mixes for you", h.mixes || [], "from the artists you play most")]) if (s) box.appendChild(s);
  const grid = (pls, subtitle) => {
    const g = el("div", "mu-grid");
    for (const p of pls) {
      const it = { type: "playlist", title: (p.title || "").trim(), playlistId: p.id, subtitle, thumb: p.thumb };
      const card = el("div", "mu-card"); card.setAttribute("role", "button"); card.tabIndex = 0; card.title = "Open";
      const play = iconBtn("", UI.play, `Play ${it.title}`, () => playItem(it));
      card.append(el("span", "mu-card-name", it.title), play);
      card.onclick = () => openItem(it);
      card.onkeydown = ev => { if (ev.target === card && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); openItem(it); } };
      card.oncontextmenu = ev => { ev.preventDefault(); songMenu(play, it); };
      g.appendChild(card);
    }
    return g;
  };
  const own = (d.playlists || []).filter(p => !p.followed), followed = (d.playlists || []).filter(p => p.followed);
  if (own.length) {
    const head = el("div", "mu-head"); head.append(el("h3", "", "Your playlists"));
    const ref = el("button", "mini-pill", "Refresh"); ref.onclick = async () => { await api("/api/music/playlists/refresh", "POST"); toast("Playlists refreshed"); }; head.appendChild(ref);
    box.append(head, grid(own, "your playlist"));
  }
  if (d.paired) {
    const head = el("div", "mu-head"), add = el("button", "mini-pill", "Add"); add.id = "mu-follow"; add.onclick = () => openFollow(add);
    const lib = d.library || {}, acts = el("div", "mu-acts");
    if (!lib.signed_in) { const b = el("button", "mini-pill primary", lib.busy === "signin" ? "Signing in on the PC…" : "Sign in to show them"); b.id = "mu-signin"; b.disabled = !!lib.busy; b.onclick = libraryConnect; acts.appendChild(b); }
    acts.appendChild(add);
    head.append(el("h3", "", "Followed playlists"), acts); box.appendChild(head);
    if (lib.error) box.appendChild(el("div", "set-note warn", lib.error));
    box.appendChild(followed.length ? grid(followed, "followed playlist") : el("div", "set-note", lib.signed_in ? "You have no playlists by other people in your YouTube Music library." : (d.source === "builtin" ? "" : "YouTube Music Desktop does not pass on playlists by other people. ") + "Sign in once to show the ones in your library, or add one by its link."));
  }
  const head = el("div", "mu-head"); head.append(el("h3", "", "Recently played")); box.appendChild(head);
  const recent = mpage.recent.map(x => ({ type: "song", title: x.title, subtitle: x.artist, thumb: x.thumb, videoId: x.id }));
  if (!recent.length) { box.appendChild(el("div", "set-note", "Nothing played yet.")); return; }
  box.appendChild(listOf(recent.slice(0, mpage.allRecent ? 60 : 8)));
  if (recent.length > 8 && !mpage.allRecent) { const b = el("button", "mini-pill mu-more", `Show all ${recent.length}`); b.onclick = () => { mpage.allRecent = true; mpage.sig.home = ""; drawView(); }; box.appendChild(b); }
}
async function doSearch() {
  const q = $("#mu-q").value.trim();
  const top = mpage.views[mpage.views.length - 1];
  if (!q) { mpage.views = []; mpage.turn++; drawView(); return; }
  const v = { kind: "search", data: null, draw(box) {
    if (!this.data) { box.appendChild(el("div", "set-note", "Searching…")); return; }
    if (this.data.error) box.appendChild(el("div", "set-note warn", this.data.error));
    else if (!this.data.results.length) box.appendChild(el("div", "set-note", "Nothing found."));
    box.appendChild(listOf(this.data.results));
  } };
  if (top && top.kind === "search") mpage.views.pop();
  showView(v);
  const r = await api(`/api/music/search?q=${encodeURIComponent(q)}&type=${mpage.kind}&limit=25`);
  v.data = r && r.results ? r : { results: [], error: "Search failed" };
  if (mpage.views[mpage.views.length - 1] === v) drawView();
}
async function openItem(it) {
  const id = it.type === "playlist" ? it.playlistId || it.browseId : it.browseId;
  const v = { kind: "inside", data: null, draw(box) {
    const d = this.data || {}, whole = { ...it, title: it.title || d.title, playlistId: d.playlistId || it.playlistId || null };
    const head = el("div", "mu-hero"), wrap = el("div", "mu-meta"), acts = el("div", "mu-acts");
    wrap.append(el("div", "mu-hero-title", whole.title || "—"), el("div", "pl-sub", d.subtitle || it.subtitle || ""));
    if (whole.playlistId || (it.type === "album" && it.browseId)) {
      const play = el("button", "mini-pill primary", ""); play.innerHTML = UI.play; play.append("Play"); play.onclick = () => playItem(whole.playlistId ? { playlistId: whole.playlistId, title: whole.title } : whole);
      const mixId = d.mixId || (it.type !== "artist" && whole.playlistId && !["LM", "LL"].includes(whole.playlistId) ? "RDAMPL" + whole.playlistId : null);
      acts.appendChild(play);
      if (mixId) { const m = el("button", "mini-pill", ""); m.innerHTML = MU.mix; m.append("Mix"); m.onclick = () => playItem({ playlistId: mixId, title: `a mix from ${whole.title}` }); acts.appendChild(m); }
      const q = el("button", "mini-pill", ""); q.innerHTML = MU.end; q.append("Add to queue"); q.onclick = () => enqueue(whole.playlistId ? { playlistId: whole.playlistId } : whole, "end"); acts.appendChild(q);
      if (it.type === "playlist") {
        const known = knownPlaylist(whole.playlistId), f = known && known.followed && !known.saved;
        if (f || canFollow(whole.playlistId)) {
          const b = el("button", "mini-pill", f ? "Remove from Hellrider" : "Add to followed playlists");
          b.onclick = async () => { b.disabled = true; if (f) await unfollowPlaylist(whole); else await followPlaylists({ playlistId: whole.playlistId }); b.remove(); };
          acts.appendChild(b);
        }
      }
    }
    wrap.appendChild(acts); head.append(artBox({ thumb: d.thumb || it.thumb }), wrap); box.appendChild(head);
    if (!this.data) { box.appendChild(el("div", "set-note", "Opening…")); return; }
    if (!d.ok) {
      const priv = d.reason === "private";
      box.appendChild(el("div", "set-note", priv ? "This playlist is private, so Hellrider can play it but not list its songs." : d.reason || "Could not open this."));
      if (priv && !account().connected) { const b = el("button", "mini-pill", "Sign in to see private playlists"); b.onclick = openAccountSettings; box.appendChild(b); }
      return;
    }
    if (d.tracks.length) box.appendChild(listOf(d.tracks, { from: d.playlistId }));
    if (d.albums.length) { const h = el("div", "mu-head"); h.append(el("h3", "", "Albums and singles")); box.append(h, listOf(d.albums)); }
    if (!d.tracks.length && !d.albums.length) box.appendChild(el("div", "set-note", "Nothing in here."));
  } };
  showView(v);
  v.data = (await api(`/api/music/open?type=${it.type}&id=${encodeURIComponent(id || "")}`)) || { ok: false };
  if (mpage.views[mpage.views.length - 1] === v) drawView();
}
/* Called on every push, so each part is redrawn only when it is different. */
async function renderMusicPage(full, trackChanged) {
  if (!state.engine && !music.data) return;
  const d = music.data || {};
  if (full || trackChanged) {
    const [r, h] = await Promise.all([api("/api/music/recent"), api("/api/music/home")]);
    if (r && r.recent) mpage.recent = r.recent;
    if (h && h.listen_again) mpage.home = h;
  }
  const home = JSON.stringify([d.paired, d.playlists, d.library && [d.library.signed_in, d.library.busy === "signin", d.library.error], mpage.recent.slice(0, 3).map(x => x.id), (mpage.home.listen_again || []).map(x => x.videoId), (mpage.home.mixes || []).map(x => x.videoId)]);
  if (!mpage.views.length && home !== mpage.sig.home) { mpage.sig.home = home; const at = browse().scrollTop; drawView(); browse().scrollTop = at; }
  const items = (d.queue && d.queue.items) || [];
  const sig = JSON.stringify(items.map(i => [i.videoId, i.selected, i.title]));
  if (sig !== mpage.sig.queue) {
    const first = mpage.sig.queue === undefined;
    mpage.sig.queue = sig;
    const q = $("#mu-queue"), at = q.scrollTop; q.textContent = "";
    if (!items.length) q.appendChild(el("div", "set-note", "The queue is empty. Play a song, or start a mix from one."));
    for (const it of items) q.appendChild(queueRow(it));
    q.scrollTop = at;
    const sel = q.querySelector(".now"); if (sel && first) q.scrollTop = Math.max(0, sel.offsetTop - q.clientHeight / 3);
    loadLikes(items.map(i => i.videoId));
  }
  markPlaying();
}
function queueRow(it) {
  const row = el("div", "pl-row" + (it.selected ? " sel now" : "")); row.setAttribute("role", "button"); row.tabIndex = 0; row.title = "Play";
  const wrap = el("div", "mu-meta"); wrap.append(el("div", "pl-title", it.title || "—"), el("div", "pl-sub", it.author || ""));
  const tools = el("div", "pl-tools"), like = likeButton(it.videoId); like.classList.add("extra");
  const song = { type: "song", videoId: it.videoId, title: it.title, subtitle: it.author };
  const more = iconBtn("more", MU.dots, "More", () => songMenu(more, song, { queueIndex: it.i }));
  tools.append(like, more);
  row.append(el("div", "pl-dur pl-n", String(it.i + 1)), wrap, el("div", "pl-dur", it.duration || ""), tools);
  const go = () => mcmd("playQueueIndex", it.i);
  row.onclick = go;
  row.onkeydown = ev => { if (ev.target === row && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); go(); } };
  row.oncontextmenu = ev => { ev.preventDefault(); songMenu(more, song, { queueIndex: it.i }); };
  return row;
}
function initMusic() {
  $("#mu-search").onsubmit = e => { e.preventDefault(); doSearch(); };
  $("#mu-q").addEventListener("search", () => { if (!$("#mu-q").value) doSearch(); });
  $("#mu-back").onclick = goBack;
  $$("#mu-kinds .radio-pill").forEach(b => b.onclick = () => { mpage.kind = b.dataset.kind; $$("#mu-kinds .radio-pill").forEach(x => x.classList.toggle("on", x === b)); doSearch(); });
}

/* ---------------------------------------------------------------- the YouTube Music library */

async function libraryConnect() {
  const r = await api("/api/music/library/connect", "POST");
  if (r && r.ok) toast("Sign in to Google in the window that opens on the PC", "warning", 9000);
}
function settingsLibrary(section) {
  const sec = section("Followed playlists"), lib = (music.data && music.data.library) || {};
  const acts = el("div", "ed-actions");
  if (lib.error) sec.appendChild(el("div", "set-note warn", lib.error));
  if (lib.signed_in) {
    const when = lib.at ? ` Last read ${new Date(lib.at * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}.` : "";
    sec.appendChild(el("div", "set-note", `Signed in to YouTube Music. Your library is read when Hellrider starts and every six hours.${when}`));
    const now = el("button", "mini-pill", "Read it now"); now.onclick = async () => { await api("/api/music/playlists/refresh", "POST"); toast("Reading your library"); };
    const out = el("button", "mini-pill", "Sign out"); out.onclick = async () => { const r = await api("/api/music/library/disconnect", "POST"); if (r && r.ok) toast("Signed out of YouTube Music"); renderSettings(); };
    acts.append(now, out);
  } else {
    sec.appendChild(el("div", "set-note", "Sign in to YouTube Music once to show the playlists by other people that you saved. The sign-in stays on this PC."));
    const b = el("button", "mini-pill primary", "Sign in to YouTube Music"); b.onclick = libraryConnect; acts.appendChild(b);
  }
  sec.appendChild(acts);
}

/* ---------------------------------------------------------------- settings: who plays */

function settingsPlayer(sec, mu, md) {
  const own = md.source === "builtin", want = mu.player || "builtin";
  const sel = document.createElement("select"); sel.id = "music-player";
  for (const [v, t] of [["builtin", "Hellrider itself"], ["desktop", "the YouTube Music Desktop app"]]) { const o = el("option", "", t); o.value = v; o.selected = v === want; sel.appendChild(o); }
  sel.onchange = async () => { await api("/api/settings", "PUT", { music: { player: sel.value } }); wantRestart("app"); };
  sec.appendChild(field("YouTube Music is played by", sel));
  if (!own) return;
  const out = md.output || {};
  sec.appendChild(el("div", "set-note" + (md.connected ? "" : " warn"), md.connected ? (md.signed_in ? "Ready, signed in." : "Ready, but not signed in: YouTube Music then plays advertisements and does not know your playlists.") : (md.error || "Starting…")));
  if (out.state === "missing" || out.state === "error") sec.appendChild(el("div", "set-note warn", `It cannot play on “${out.wanted}”: ${out.error}. It uses Windows’ default device meanwhile.`));
  const acts = el("div", "ed-actions"), res = el("div", "set-note"); res.id = "player-check";
  const chk = el("button", "mini-pill", "Check the player");
  chk.onclick = async () => {
    chk.disabled = true; res.textContent = "Checking…";
    const r = await api("/api/music/player/check", "POST"); chk.disabled = false; res.textContent = "";
    if (!r || !r.ok) { res.textContent = (r && r.error) || "No answer"; return; }
    for (const [k, v] of Object.entries(r.parts || {})) res.appendChild(el("div", v ? "" : "warn", `${v ? "✓" : "✗"} ${k}`));
    if (r.error || !Object.keys(r.parts || {}).length) res.appendChild(el("div", "warn", r.error || "The player is still starting"));
  };
  const show = el("button", "mini-pill", "Show its window"); show.onclick = () => api("/api/music/player/show", "POST");
  const again = el("button", "mini-pill", "Start it again"); again.onclick = async () => { toast("Starting the player again"); await api("/api/music/player/restart", "POST"); renderSettings(); };
  acts.append(chk, show, again); sec.append(acts, res);
}

/* ---------------------------------------------------------------- settings: the Google account */

function settingsAccount(section) {
  const sec = section("Likes and playlists"); sec.id = "account-section";
  const a = account();
  if (a.by === "page") { sec.appendChild(el("div", "set-note", "Works with your YouTube Music sign-in above. You can like any song and add it to your playlists.")); return; }
  if (a.connected) {
    sec.appendChild(el("div", "set-note", "Signed in to Google. You can like any song and add it to your playlists."));
    const out = el("button", "mini-pill", "Sign out"); out.onclick = async () => { await api("/api/music/account/disconnect", "POST"); toast("Signed out of Google"); renderSettings(); };
    const acts = el("div", "ed-actions"); acts.appendChild(out); sec.appendChild(acts);
    return;
  }
  if (a.error) sec.appendChild(el("div", "set-note warn", a.error));
  sec.appendChild(el("div", "set-note", "To like any song and add songs to playlists, Hellrider needs your Google account. It is free and takes about ten minutes, once."));
  const signIn = async () => { const r = await api("/api/music/account/connect", "POST"); if (r && r.ok) toast("Finish signing in, in the browser on the PC", "warning", 12000); };
  if (a.configured) {
    const acts = el("div", "ed-actions"), b = el("button", "mini-pill primary", "Sign in with Google"); b.onclick = signIn; acts.appendChild(b); sec.appendChild(acts);
  }
  const how = el("details", "acc-how"); how.open = !a.configured;
  how.appendChild(el("summary", "", a.configured ? "Set it up again" : "How to set it up"));
  const ol = el("ol");
  const step = (...parts) => { const li = el("li"); li.append(...parts); ol.appendChild(li); };
  const link = (text, href) => { const x = el("a", "", text); x.href = href; x.target = "_blank"; x.rel = "noopener"; return x; };
  const b = t => el("b", "", t);
  step("Open ", link("Google Cloud", "https://console.cloud.google.com/projectcreate"), " with the account you use for YouTube Music. Name the project ", b("Hellrider"), " and press ", b("Create"), ".");
  step("Open ", link("YouTube Data API v3", "https://console.cloud.google.com/apis/library/youtube.googleapis.com"), " and press ", b("Enable"), ".");
  step("Open ", link("Google Auth Platform", "https://console.cloud.google.com/auth/overview"), ", press ", b("Get started"), ": name Hellrider, your own email, audience ", b("External"), ".");
  step("Under ", link("Audience", "https://console.cloud.google.com/auth/audience"), " press ", b("Publish app"), ". Otherwise Google signs you out every week.");
  step("Under ", link("Clients", "https://console.cloud.google.com/auth/clients"), " press ", b("Create client"), ", type ", b("Desktop app"), ". Copy the client ID and the secret into the boxes below.");
  step("Press ", b("Save and sign in"), ". Google warns that it has not verified the app: that is because it is your own. Choose ", b("Advanced"), ", then ", b("Go to Hellrider"), ".");
  how.appendChild(ol);
  const id = document.createElement("input"); id.type = "text"; id.autocomplete = "off"; id.spellcheck = false; id.placeholder = "….apps.googleusercontent.com";
  const se = document.createElement("input"); se.type = "password"; se.autocomplete = "off"; se.placeholder = "GOCSPX-…";
  how.append(field("Client ID", id), field("Client secret", se));
  const save = el("button", "mini-pill primary", "Save and sign in");
  save.onclick = async () => {
    const r = await api("/api/music/account", "PUT", { client_id: id.value, client_secret: se.value });
    if (r && r.ok) { se.value = ""; await signIn(); }
  };
  const acts = el("div", "ed-actions"); acts.appendChild(save); how.appendChild(acts);
  sec.appendChild(how);
}
