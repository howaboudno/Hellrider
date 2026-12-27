/* Music: the pop-out player (on every tab) and the Music page.
   Loaded before app.js and uses its helpers ($, el, api, toast, prefs, ...) -
   nothing in here runs before they exist. Player state comes as "music"
   pushes; commands go to Hellrider's own player (app/player.py). Liking any
   song and adding to playlists work with the sign-in in that player. */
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
  pin: stroke("M9 4h6 M10 4v5l-3 4h10l-3-4V4 M12 13v7"),
  grip: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" d="M9 6v.01 M15 6v.01 M9 12v.01 M15 12v.01 M9 18v.01 M15 18v.01"/></svg>`,
  end: stroke("M4 6h16 M4 11h16 M4 16h9 M17 14v6 M14 17h6"),
  person: stroke("M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M5 20c.6-3.4 3.3-5 7-5s6.4 1.6 7 5"),
  disc: stroke("M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z M12 9.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z"),
  small: stroke("M20 10V7a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h4 M13.5 13.5H20V19h-6.5z"),
  bot: stroke("M12 8V4H8 M6 8h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z M2 14h2 M20 14h2 M15 13v2 M9 13v2"),
  whole: stroke("M14.5 5H20v5.5 M20 5l-6.5 6.5 M9.5 19H4v-5.5 M4 19l6.5-6.5"),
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
const account = () => (music.data && music.data.account) || { connected: false };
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
  if (r && r.need === "account") askAccount(anchor, "To like songs, sign in to YouTube Music once.");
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
  const go = el("button", "mini-pill primary", "Sign in"); go.onclick = () => { closePop(); libraryConnect(); };
  openPop(anchor, "Sign in first", el("div", "pop-title", "One step first"), el("div", "pop-text", why), go);
}

/* "Add to playlist": your playlists, or a new one */
function openAddTo(anchor, song) {
  if (!account().connected) { askAccount(anchor, "To add songs to your playlists, sign in to YouTube Music once."); return; }
  const list = el("div", "pop-list");
  const add = async body => {
    const r = await api("/api/music/playlist-add", "POST", { videoId: song.videoId, ...body });
    if (r && r.ok) toast(`Added to ${body.title || body.name}`);
    else if (r && r.need === "account") toast("Sign in to YouTube Music first: gear > Music", "warning");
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

/* Other people's playlists: those in your library, and those added by link (app/ytfollowed.py). */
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

/* To the artist or the album of a song, on the Music tab. What plays often says
   where they are; for the rest YouTube Music is asked. */
async function goFrom(kind, song, name) {
  let to = kind === "album" ? song.album_id && { id: song.album_id, name: song.album } : (song.artists || []).find(a => !name || a.name === name);
  if (!to) {
    const r = await api(`/api/music/about?id=${encodeURIComponent(song.videoId)}`);
    if (!r || !r.ok) return;                                  // api() has said why
    to = kind === "album" ? r.album : r.artists.find(a => a.name === name) || r.artists[0];
  }
  if (!to) { toast(kind === "album" ? "YouTube Music knows no album for this song" : "YouTube Music has no page for this artist", "warning"); return; }
  if (smallWindow()) setSmallList("find");
  else { setAppTab("music"); if (!isDesktop()) setPlayerView("find"); }
  const top = mpage.views[mpage.views.length - 1];
  if (!top || top.id !== to.id) openItem({ type: kind, browseId: to.id, title: to.name });
}
/* "Artist & Artist · Album" with each of them to click */
function paintByline(box, tr) {
  const sig = JSON.stringify([tr.id, tr.artist, tr.album, tr.artists, tr.album_id]);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig; box.textContent = ""; box.title = [tr.artist, tr.album].filter(Boolean).join(" · ");
  const link = (text, kind, name) => {
    const a = el("span", "mu-link", text); a.setAttribute("role", "link"); a.tabIndex = 0; a.title = `Go to ${kind === "album" ? "the album" : "the artist"} ${text}`;
    a.onclick = () => goFrom(kind, { ...tr, videoId: tr.id }, name);
    a.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); a.click(); } };
    return a;
  };
  let rest = tr.artist || "", found = 0;
  for (const { name } of tr.artists || []) {
    const at = name ? rest.indexOf(name) : -1; if (at < 0) continue;
    if (at) box.append(rest.slice(0, at));
    box.append(link(name, "artist", name)); rest = rest.slice(at + name.length); found++;
  }
  if (rest) box.append(found || !tr.id ? rest : link(rest, "artist"));
  if (tr.album) { if (tr.artist) box.append(" · "); box.append(tr.id ? link(tr.album, "album") : tr.album); }
}

/* everything you can do with a song, on its "more" button */
function songMenu(anchor, it, opt = {}) {
  const song = it.videoId ? songOf(it) : null, items = [];
  if (!opt.queueIndex && opt.queueIndex !== 0) items.push(menuItem(UI.play, "Play", () => playItem(it, { from: opt.from })));
  else items.push(menuItem(UI.play, "Play now", () => mcmd("playQueueIndex", opt.queueIndex)));
  if (song) {
    items.push(menuItem(MU.mix, "Start a mix", () => startMix(song)));
    items.push(menuItem(isLiked(song.videoId) ? MU.hearted : MU.heart, isLiked(song.videoId) ? "Remove from liked songs" : "Like", () => toggleLike(song.videoId, anchor)));
    items.push(menuItem(MU.add, "Add to playlist…", () => openAddTo(anchor, song)));
    items.push(menuItem(MU.person, "Go to artist", () => goFrom("artist", song)));
    items.push(menuItem(MU.disc, "Go to album", () => goFrom("album", song)));
  }
  items.push(menuItem(MU.next, "Play next", () => enqueue(it, "next")));
  items.push(menuItem(MU.end, "Add to queue", () => enqueue(it, "end")));
  if (it.type === "playlist" && it.playlistId) {
    const known = knownPlaylist(it.playlistId);
    if (known && known.followed && !known.saved) items.push(menuItem(UI.cross, "Remove from Hellrider", () => unfollowPlaylist(it)));
    else if (canFollow(it.playlistId)) items.push(menuItem(MU.add, "Add to followed playlists", () => followPlaylists({ playlistId: it.playlistId })));
  }
  if (it.type === "playlist" && it.playlistId && knownPlaylist(it.playlistId)) {
    const on = !!knownPlaylist(it.playlistId).pinned;
    items.push(menuItem(MU.pin, on ? "Not on top any more" : "Keep on top", () => api("/api/music/playlists/pin", "POST", { playlistId: it.playlistId, on: !on })));
  }
  if (opt.queueIndex >= 0) items.push(menuItem(UI.cross, "Remove from queue", () => api("/api/music/queue", "POST", { op: "remove", index: opt.queueIndex })));
  openPop(anchor, it.title || "Song", el("div", "pop-title", it.title || "Song"), ...items);
}

/* ---------------------------------------------------------------- the player */

function onMusic(d) {
  const was = music.data && music.data.account && music.data.account.connected;
  const before = music.data && music.data.track && music.data.track.id;
  music.data = d; music.at = performance.now();
  renderMusic(); updateLinks();
  if (d.account && d.account.connected && !was) { likes.clear(); mpage.sig = {}; if (!$("#settings").classList.contains("hidden")) renderSettings(); }
  if (musicListsShown()) renderMusicPage(false, before !== (d.track && d.track.id));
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
const playerMini = () => smallWindow() ? false : !isDesktop() && document.body.dataset.app === "music" ? document.body.dataset.playerView !== "now"
  : music.miniOverride ?? (document.body.dataset.app !== "music");
/* a narrow window has room for one of three: what plays (the whole screen), what is next, finding something */
function setPlayerView(v) {
  document.body.dataset.playerView = v; prefs.set("hr.playerView", v);
  $$("#mu-views .seg").forEach(b => b.classList.toggle("seg-on", b.dataset.view === v));
  window.scrollTo(0, 0); if (music.data) renderMusic();
}
function setPlayerMini(on) { music.miniOverride = on; renderMusic(); }
/* Hellrider's own window as nothing but the player, small and on top of the
   others (app/shell/HellriderWindow.cs does the window). It lasts through a
   reload, not through a new start. */
const smallWindow = () => document.body.classList.contains("small-window");
function setSmallWindow(on) {
  if (!window.hellriderShell) return;
  if (on) { closePop(); closeSheets(); } else delete document.body.dataset.small;
  document.body.classList.toggle("small-window", on);
  try { sessionStorage.setItem("hr.small", on ? "1" : ""); } catch { /* then a reload is whole again */ }
  try { window.chrome?.webview?.postMessage(on ? "mini 1" : "mini 0"); } catch {}
  if (on && prefs.get("hr.smallList", "0") === "1") setSmallList("next"); else renderMusic();
}
/* under the small player, folded out: "next" (the queue), "find" (search and your playlists), "" folds it in.
   The same two lists as on the Music tab; the window grows and shrinks with it. */
const smallList = () => (smallWindow() && document.body.dataset.small) || "";
const musicListsShown = () => smallWindow() ? !!smallList() : document.body.dataset.app === "music";
function setSmallList(what) {
  const was = smallList(); closePop();
  if (what) document.body.dataset.small = what; else delete document.body.dataset.small;
  $$("#mu-small-views .seg").forEach(b => { const on = b.dataset.list === what; b.classList.toggle("seg-on", on); b.setAttribute("aria-pressed", on); });
  if (!!was !== !!what) {
    prefs.set("hr.smallList", what ? "1" : "0");
    try { window.chrome?.webview?.postMessage(what ? "mini 2" : "mini 1"); } catch {}
  }
  renderMusic(); if (what) renderMusicPage(!was);
}
function syncPlayerHeight() {
  const box = $("#music"), gone = box.classList.contains("hidden");
  document.documentElement.style.setProperty("--player-h", gone ? "0px" : `${box.offsetHeight + 14}px`);
}

function buildPlayer(box) {
  box.textContent = "";
  const row = el("div", "mu-row");

  const top = el("div", "mu-top");
  const open = el("div", "mu-open"), toTab = () => { setSmallWindow(false); setAppTab("music"); if (!isDesktop()) setPlayerView("now"); };
  const art = el("button", "mu-art"); art.innerHTML = UI.music; art.title = "Show the Music tab"; art.setAttribute("aria-label", art.title); art.onclick = toTab;
  const meta = el("div", "mu-meta"), title = el("button", "mu-title", "—"), artist = el("div", "mu-artist", ""); title.onclick = toTab;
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
  vr.type = "range"; vr.min = 0; vr.max = 100; vr.step = 1; vr.title = "How loud you hear the music. Discord does not change";
  vr.setAttribute("aria-label", "How loud you hear the music"); vol.append(el("span", "", "You hear"), vr, vv);
  const vFill = () => vr.style.setProperty("--fill", `${(vr.value - vr.min) / (vr.max - vr.min) * 100}%`);
  /* not every pixel is a command, but the last one always is */
  let volLast = 0, volTimer = null, volPending = null;
  const sendVol = v => mcmd("setVolume", v);
  const pushVol = (v, final) => {
    volPending = v;
    const wait = final ? 0 : Math.max(0, 60 - (Date.now() - volLast));
    if (volTimer) { if (!final) return; clearTimeout(volTimer); }
    volTimer = setTimeout(() => { volTimer = null; volLast = Date.now(); const x = volPending; volPending = null; if (x !== null) sendVol(x); }, wait);
  };
  vr.addEventListener("input", () => { vv.textContent = vr.value; vFill(); pushVol(Number(vr.value), false); });
  vr.addEventListener("change", () => pushVol(Number(vr.value), true));
  for (const [ev, on] of [["pointerdown", true], ["pointerup", false], ["pointercancel", false]]) vr.addEventListener(ev, () => { music.seeking = on; });
  const mute = iconBtn("mumute", UI.ear, "Mute the music for you. Discord keeps hearing it", () => mcmd("toggleMute"));
  const disc = el("label", "mu-sl"), dr = document.createElement("input"), dv = el("span", "v", "");
  dr.type = "range"; dr.min = -40; dr.max = 12; dr.step = 1; dr.title = "How loud the music bot plays in Discord"; disc.append(el("span", "", "Discord"), dr, dv);
  const dFill = () => dr.style.setProperty("--fill", `${(Number(dr.value) + 40) / 52 * 100}%`);
  const pushDisc = throttle(v => api("/api/settings", "PUT", { discord: { gain_db: v } }), 120);
  dr.addEventListener("input", () => { dv.textContent = `${dr.value > 0 ? "+" : ""}${dr.value} dB`; dFill(); pushDisc(Number(dr.value)); });
  const duck = el("span", "mu-duck"); duck.append(el("i"), el("span", "", "duck")); duck.title = "Lights up while your voice ducks the music";
  const sliders = el("div", "mu-sliders"); sliders.append(vol, disc);
  side.append(sliders, mute, duck);

  const fold = iconBtn("fold", MU.down, "Make the player small", () => { if (!isDesktop() && document.body.dataset.app === "music") setPlayerView(box.classList.contains("mini") ? "now" : "next"); else setPlayerMini(!box.classList.contains("mini")); });
  /* the music bot: in the voice channel, Discord hears the music; out of it, not.
     On the whole player only - the small one stays small. */
  const bot = el("button", "mini-pill mu-bot"), botCap = el("span", "mu-bot-cap", "music bot"), botAct = el("span", "mu-bot-act", "Join");
  bot.append(botCap, botAct);
  bot.onclick = () => botJoinLeave();
  const small = iconBtn("small", MU.small, "", () => setSmallWindow(!smallWindow()));
  const lists = iconBtn("lists", UI.list, "", () => setSmallList(smallList() ? "" : "next"));       // in the small window only
  const botIcon = iconBtn("bot-icon", MU.bot, "", () => botJoinLeave());                                   // there too: the bot button as an icon
  const ends = el("div", "mu-ends"); if (window.hellriderShell) ends.append(botIcon, lists, small); ends.append(fold);
  row.append(top, mid, side, bot, ends);
  const note = el("div", "mu-note hidden");
  box.append(note, row);
  music.el = { row, art, title, artist, like, add, mix, t0, t1, seek, pp, rep, vr, vv, vFill, dr, dv, dFill, duck, note, mute, vol, fold, small, lists, botIcon, bot, botCap, botAct };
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
  const live = !!(d && d.connected);
  // on every tab while YouTube Music is there; what to do about it when not, on the Music tab only
  const show = !isLite() && (live || smallWindow() || (document.body.dataset.app === "music" && !!d));
  box.classList.toggle("hidden", !show);
  if (!music.el) buildPlayer(box);           // once, then updated in place: a push must not rebuild a slider mid-drag
  const e = music.el, mini = live && playerMini();
  box.classList.toggle("mini", mini); box.classList.toggle("bare", !live);
  if (!show) { syncPlayerHeight(); return; }
  swapIcon(e.small, smallWindow() ? MU.whole : MU.small);
  const st = smallWindow() ? "Back to the whole window" : "Only the player: a small window on top of the others"; e.small.title = st; e.small.setAttribute("aria-label", st);
  const lt = smallList() ? "Hide the queue" : "Show the queue and search"; e.lists.title = lt; e.lists.setAttribute("aria-label", lt); e.lists.setAttribute("aria-expanded", !!smallList()); e.lists.classList.toggle("on", !!smallList());
  swapIcon(e.fold, mini ? MU.up : MU.down);
  const ft = mini ? "Show the whole player" : "Make the player small"; e.fold.title = ft; e.fold.setAttribute("aria-label", ft);

  // what needs saying
  const notes = []; let bad = false;
  if (!live) { notes.push((d && d.error) || "YouTube Music is starting…"); bad = !!(d && d.error); }
  if (live && d.notice) { notes.push(d.notice); bad = true; }
  if (live) {
    const gx = state.engine && state.engine.goxlr;
    if (d.output && (d.output.state === "error" || (d.output.state === "missing" && (d.output.wanted !== "Music" || (gx && gx.connected))))) { notes.push(`The music cannot play on “${d.output.wanted}” (${d.output.error})`); bad = true; }
    else if (!d.signed_in) notes.push("Not signed in to YouTube Music: adverts play, and your playlists are missing (Settings → Music)");
  }
  if (live && d.refused) { notes.push(`YouTube Music does not play this song: ${d.refused}`); bad = true; }
  const bot = d && d.bot;
  if (live && bot) {
    if (bot.status === "joined" && bot.joined) {
      if (tap && tap.state !== "running") { notes.push(tap.error || `Music tap: ${tap.state}`); bad = true; }
      const f = bot.frames || 0, prev = music.botFrames || { f: 0, starved: 0, quiet: 0 };
      if (f - prev.f >= 100) {                       // judge the last ~2 s of frames
        const st = (bot.starved - prev.starved) / (f - prev.f), qu = (bot.quiet - prev.quiet) / (f - prev.f);
        music.botSilent = st > 0.8 ? "starved" : qu > 0.95 ? "quiet" : "";
        music.botFrames = { f, starved: bot.starved, quiet: bot.quiet };
      }
      if (music.botSilent === "starved") { notes.push("The bot is sending silence: the recording of the player gives nothing"); bad = true; }
      else notes.push(`♪ bot in ${bot.joined.channel}` + (music.botSilent === "quiet" ? " (no music right now)" : ""));
    }
    else if (bot.status === "online") notes.push("Discord does not hear the music: the bot is not in a voice channel");
    else if (!bot.configured) notes.push("Discord does not hear the music: set up the music bot in Settings → Music.");
    else if (bot.status === "off") notes.push("The music bot is off (Settings → Music).");
    else if (bot.status === "starting") notes.push("The music bot is starting…");
    else { notes.push(bot.error || `Discord bot: ${bot.status}`); bad = true; }
  }
  e.note.textContent = "";
  e.note.classList.toggle("err", bad);
  e.note.classList.toggle("hidden", !notes.length || ((mini || smallWindow()) && !bad));
  if (notes.length) e.note.append(el("span", "", notes.join("  ·  ")));
  paintBotButton();

  e.row.classList.toggle("hidden", !live);
  syncPlayerHeight();
  if (!live) return;
  const tr = d.track, pl = d.player, song = nowSong();
  if (tr && tr.thumb) { if (e.art.dataset.src !== tr.thumb) { e.art.dataset.src = tr.thumb; e.art.innerHTML = ""; const img = document.createElement("img"); img.src = tr.thumb; img.alt = ""; e.art.appendChild(img); } }
  else if (e.art.dataset.src) { e.art.dataset.src = ""; e.art.innerHTML = UI.music; }
  e.title.textContent = tr ? (tr.title || "—") : "Nothing playing"; e.title.title = e.title.textContent;
  if (tr) paintByline(e.artist, tr); else { e.artist.dataset.sig = ""; e.artist.title = ""; e.artist.textContent = "pick something to play"; }
  for (const b of [e.like, e.add, e.mix]) b.disabled = !song;
  paintLike(e.like, song ? song.videoId : "");
  paintProgress();
  swapIcon(e.pp, pl.playing ? UI.pause : UI.play); const pt = pl.playing ? "Pause" : "Play"; e.pp.title = pt; e.pp.setAttribute("aria-label", pt);
  swapIcon(e.rep, pl.repeat === 2 ? MU.repeat1 : MU.repeat); e.rep.classList.toggle("on", pl.repeat === 1 || pl.repeat === 2);
  const rt = pl.repeat === 2 ? "Repeats this song" : pl.repeat === 1 ? "Repeats the queue" : "Repeat is off"; e.rep.title = rt; e.rep.setAttribute("aria-label", rt);
  e.mute.classList.toggle("on", !!pl.muted); swapIcon(e.mute, !smallWindow() ? UI.ear : pl.muted ? UI.volOff : UI.vol);       // small: in place of "You hear"
  const mt = pl.muted ? "Muted for you, Discord still hears it. Tap to unmute" : "Mute the music for you. Discord keeps hearing it"; e.mute.title = mt; e.mute.setAttribute("aria-label", mt);
  if (!music.seeking && pl.volume != null && document.activeElement !== e.vr) { e.vr.value = pl.volume; e.vv.textContent = pl.muted ? "muted" : pl.volume; e.vFill(); }
  e.vol.title = pl.on ? `How loud Hellrider plays the music. The GoXLR's ${pl.on} fader comes on top, now ${pl.fader} %. Discord does not change` : "How loud you hear the music. Discord does not change";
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
  for (const b of [e.bot, e.botIcon]) b.classList.toggle("hidden", !bot || !bot.configured);
  if (!bot || !bot.configured) return;
  const inside = bot.status === "joined" && !!bot.joined;
  e.bot.classList.toggle("primary", !inside && !busy);
  e.bot.disabled = e.botIcon.disabled = !!busy || bot.status === "starting";
  e.botIcon.classList.toggle("on", inside); e.botIcon.setAttribute("aria-pressed", inside);
  e.botAct.textContent = busy === "join" ? "Joining…" : busy === "leave" ? "Leaving…" : bot.status === "starting" ? "Starting…" : inside ? "Leave" : "Join";
  e.botCap.textContent = inside ? `in ${bot.joined.channel}` : "music bot";
  const tip = inside ? `The music bot leaves ${bot.joined.channel} — Discord stops hearing the music`
    : "The music bot joins the voice channel you are in (or its home channel) — then Discord hears the music";
  for (const b of [e.bot, e.botIcon]) { b.title = tip; b.setAttribute("aria-label", tip); }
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

const mpage = { kind: "all", filter: "", views: [], sig: {}, recent: [], home: { listen_again: [], mixes: [] }, turn: 0 };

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
  const h = mpage.home || {};
  for (const s of [shelf("Listen again", h.listen_again || [], "what you play most"), shelf("Mixes for you", h.mixes || [], "from the artists you play most")]) if (s) box.appendChild(s);
  const grid = (pls, subtitle) => {
    const g = el("div", "mu-grid");
    for (const p of pls) {
      const it = { type: "playlist", title: (p.title || "").trim(), playlistId: p.id, subtitle: subtitle || (p.followed ? "followed playlist" : "your playlist"), thumb: p.thumb };
      const card = el("div", "mu-card"); card.setAttribute("role", "button"); card.tabIndex = 0; card.title = "Open";
      const play = iconBtn("", UI.play, `Play ${it.title}`, () => playItem(it));
      const art = artBox(it); if (p.id === "LM") art.innerHTML = MU.hearted;
      const more = iconBtn("more", MU.dots, "More", () => songMenu(more, it));
      card.dataset.name = it.title.toLowerCase();
      card.append(art, el("span", "mu-card-name", it.title), play, more);
      card.onclick = () => openItem(it);
      card.onkeydown = ev => { if (ev.target === card && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); openItem(it); } };
      card.oncontextmenu = ev => { ev.preventDefault(); songMenu(more, it); };
      g.appendChild(card);
    }
    return g;
  };
  const pinned = (d.playlists || []).filter(p => p.pinned), rest = (d.playlists || []).filter(p => !p.pinned);
  const own = rest.filter(p => !p.followed), followed = rest.filter(p => p.followed);
  if (pinned.length + rest.length > 1) {
    const find = document.createElement("input"), none = el("div", "set-note hidden", "No playlist with that name.");
    find.type = "search"; find.id = "mu-filter"; find.placeholder = "Filter your playlists"; find.setAttribute("aria-label", "Filter your playlists"); find.value = mpage.filter;
    const narrow = () => {
      mpage.filter = find.value; const words = find.value.toLowerCase().split(/\s+/).filter(Boolean), cards = [...box.querySelectorAll(".mu-card")];
      for (const c of cards) c.classList.toggle("hidden", !words.every(w => c.dataset.name.includes(w)));
      none.classList.toggle("hidden", !words.length || cards.some(c => !c.classList.contains("hidden")));
    };
    find.oninput = narrow; box.append(find, none); queueMicrotask(narrow);
  }
  if (pinned.length) { const head = el("div", "mu-head"); head.append(el("h3", "", "Pinned")); box.append(head, grid(pinned)); }
  if (own.length) {
    const head = el("div", "mu-head"); head.append(el("h3", "", "Your playlists"));
    const ref = el("button", "mini-pill", "Refresh"); ref.onclick = async () => { await api("/api/music/playlists/refresh", "POST"); toast("Playlists refreshed"); }; head.appendChild(ref);
    box.append(head, grid(own, "your playlist"));
  }
  if (music.data) {
    const head = el("div", "mu-head"), add = el("button", "mini-pill", "Add"); add.id = "mu-follow"; add.onclick = () => openFollow(add);
    const lib = d.library || {}, acts = el("div", "mu-acts");
    if (!lib.signed_in) { const b = el("button", "mini-pill primary", lib.busy === "signin" ? "Signing in on the PC…" : "Sign in to show them"); b.id = "mu-signin"; b.disabled = !!lib.busy; b.onclick = libraryConnect; acts.appendChild(b); }
    acts.appendChild(add);
    head.append(el("h3", "", "Followed playlists"), acts); box.appendChild(head);
    if (lib.error) box.appendChild(el("div", "set-note warn", lib.error));
    box.appendChild(followed.length ? grid(followed, "followed playlist") : el("div", "set-note", lib.signed_in ? "You have no playlists by other people in your YouTube Music library." : "Sign in once to show the ones in your library, or add one by its link."));
  }
  const head = el("div", "mu-head"); head.append(el("h3", "", "Recently played")); box.appendChild(head);
  const recent = mpage.recent.map(x => ({ type: "song", title: x.title, subtitle: x.artist, thumb: x.thumb, videoId: x.id }));
  if (!recent.length) { box.appendChild(el("div", "set-note", "Nothing played yet.")); return; }
  box.appendChild(listOf(recent.slice(0, mpage.allRecent ? 60 : 8)));
  if (recent.length > 8 && !mpage.allRecent) { const b = el("button", "mini-pill mu-more", `Show all ${recent.length}`); b.onclick = () => { mpage.allRecent = true; mpage.sig.home = ""; drawView(); }; box.appendChild(b); }
}
const KINDS = [["songs", "Songs", ["song", "video"]], ["albums", "Albums", ["album"]], ["artists", "Artists", ["artist"]], ["playlists", "Playlists", ["playlist"]]];
/* everything together: the best hit, then a few of each, each with a way to more */
function drawAll(box, results, q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), said = new Set();
  const mine = ((music.data && music.data.playlists) || []).filter(p => words.every(w => (p.title || "").toLowerCase().includes(w))).slice(0, 5)
    .map(p => ({ type: "playlist", title: p.title, playlistId: p.id, subtitle: p.followed ? "followed playlist" : "your playlist", thumb: p.thumb }));
  const block = (title, items, kind) => {
    items = items.filter(x => { const k = x.videoId && x.type !== "album" ? x.videoId : bareId(x.playlistId) || x.browseId; if (said.has(k)) return false; said.add(k); return true; });
    if (!items.length) return;
    const head = el("div", "mu-head"); head.appendChild(el("h3", "", title));
    if (kind) { const more = el("button", "mini-pill", "Show more"); more.onclick = () => setKind(kind); head.appendChild(more); }
    box.append(head, listOf(items));
  };
  block("Best match", results.slice(0, 1));
  for (const [kind, title, types] of KINDS) block(title, [...(kind === "playlists" ? mine : []), ...results.filter(x => types.includes(x.type))], kind);
}
function setKind(kind) { mpage.kind = kind; $$("#mu-kinds .radio-pill").forEach(x => x.classList.toggle("on", x.dataset.kind === kind)); doSearch(); }
async function doSearch(typing = false) {
  clearTimeout(mpage.wait);
  const q = $("#mu-q").value.trim();
  const top = mpage.views[mpage.views.length - 1];
  if (!q) { mpage.views = []; mpage.turn++; drawView(); return; }
  const kind = mpage.kind, before = top && top.kind === "search" ? top : null;
  if (typing && before && before.q === q && before.type === kind) return;
  /* while you type the last results stay until the new ones are there */
  const v = { kind: "search", q, type: kind, data: null, shown: typing && before ? before.shown || before : null, draw(box) {
    const d = this.data || (this.shown && this.shown.data);
    if (!d) { box.appendChild(el("div", "set-note", "Searching…")); return; }
    if (d.error) box.appendChild(el("div", "set-note warn", d.error));
    else if (!d.results.length) box.appendChild(el("div", "set-note", "Nothing found."));
    if ((this.data ? kind : this.shown.type) === "all") drawAll(box, d.results, this.data ? q : this.shown.q); else box.appendChild(listOf(d.results));
  } };
  if (before) mpage.views.pop();
  showView(v);
  const r = await api(`/api/music/search?q=${encodeURIComponent(q)}&type=${kind}&limit=${kind === "all" ? 40 : 25}${typing ? "&typing=1" : ""}`);
  v.data = r && r.results ? r : { results: [], error: "Search failed" };
  if (mpage.views[mpage.views.length - 1] === v) drawView();
}
async function openItem(it) {
  const id = it.type === "playlist" ? it.playlistId || it.browseId : it.browseId;
  const v = { kind: "inside", id, data: null, draw(box) {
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
      if (priv && !account().connected) { const b = el("button", "mini-pill", "Sign in to see private playlists"); b.onclick = libraryConnect; box.appendChild(b); }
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
  const typing = document.activeElement && document.activeElement.id === "mu-filter";
  const home = JSON.stringify([!!music.data, d.playlists, d.library && [d.library.signed_in, d.library.busy === "signin", d.library.error], mpage.recent.slice(0, 3).map(x => x.id), (mpage.home.listen_again || []).map(x => x.videoId), (mpage.home.mixes || []).map(x => x.videoId)]);
  if (!mpage.views.length && home !== mpage.sig.home) { mpage.sig.home = home; const at = browse().scrollTop; drawView(); browse().scrollTop = at; if (typing) { const f = $("#mu-filter"); if (f) f.focus(); } }
  const items = (d.queue && d.queue.items) || [];
  const own = d.queue && d.queue.own != null ? d.queue.own : items.length;
  const sig = JSON.stringify([own, items.map(i => [i.videoId, i.selected, i.title])]);
  if (sig !== mpage.sig.queue && !mpage.dragging) {
    mpage.sig.queue = sig;
    const q = $("#mu-queue"), at = q.scrollTop; q.textContent = "";
    if (!items.length) q.appendChild(el("div", "set-note", "The queue is empty. Play a song, or start a mix from one."));
    const now = items.findIndex(i => i.selected); q.classList.toggle("songs", !!items.length);
    items.forEach((it, i) => { if (i === own) q.appendChild(el("div", "set-note mu-auto", "After that, chosen by YouTube Music:")); q.appendChild(queueRow(it, i < now)); });
    q.appendChild(el("div", "mu-end")); fillQueue();
    $("#mu-save").classList.toggle("hidden", !items.length);
    q.scrollTop = at;
    const playing = now < 0 ? "" : items[now].videoId;
    if (playing !== mpage.playing) { const first = mpage.playing === undefined; mpage.playing = playing; followQueue(!first); }
    loadLikes(items.map(i => i.videoId));
  }
  markPlaying();
}
/* The queue follows the music: the song that plays is at the top, what was before it a scroll up. While you
   look around yourself it waits until you have let go of it for a moment. */
const LOOKING_MS = 6000;
function fillQueue() {                                          // room under the last song, so that it can be at the top too
  const q = $("#mu-queue"), sel = q.querySelector(".now"), end = q.querySelector(".mu-end"); if (!end) return;
  end.style.height = sel ? `${Math.max(0, q.clientHeight - (end.offsetTop - sel.offsetTop))}px` : "";
}
function followQueue(smooth) {
  clearTimeout(mpage.follow);
  const left = mpage.dragging ? LOOKING_MS : mpage.away ? mpage.away + LOOKING_MS - performance.now() : 0;
  if (left > 0) { mpage.follow = setTimeout(followQueue, left, smooth); return; }
  const q = $("#mu-queue"), sel = q.querySelector(".now"); mpage.away = 0;
  if (!sel || !q.clientHeight) return;
  fillQueue();
  q.scrollTo({ top: sel.offsetTop - q.firstElementChild.offsetTop, behavior: smooth && !matchMedia("(prefers-reduced-motion: reduce)").matches ? "smooth" : "instant" });
}
function initFollow(q) {
  const away = () => { mpage.away = performance.now(); };
  q.addEventListener("wheel", away, { passive: true }); q.addEventListener("touchmove", away, { passive: true });
  q.addEventListener("pointerdown", e => { if (e.target === q) away(); });                       // its scroll bar
  q.addEventListener("keydown", e => { if (/^(Arrow|Page|Home|End|Tab)/.test(e.key)) away(); });
  let was = 0;                                                  // it comes into view, or gets another height
  new ResizeObserver(() => { const h = q.clientHeight; if (h === was) return; if (!was) mpage.away = 0; was = h; if (h && !mpage.away) followQueue(false); else fillQueue(); }).observe(q);
}
function queueRow(it, past) {
  const row = el("div", "pl-row" + (it.selected ? " sel now" : past ? " past" : "")); row.setAttribute("role", "button"); row.tabIndex = 0; row.title = "Play";
  const wrap = el("div", "mu-meta"); wrap.append(el("div", "pl-title", it.title || "—"), el("div", "pl-sub", it.author || ""));
  const tools = el("div", "pl-tools"), like = likeButton(it.videoId); like.classList.add("extra");
  const song = { type: "song", videoId: it.videoId, title: it.title, subtitle: it.author };
  const more = iconBtn("more", MU.dots, "More", () => songMenu(more, song, { queueIndex: it.i }));
  tools.append(like, more);
  const grip = el("div", "mu-grip"); grip.innerHTML = MU.grip; grip.prepend(el("span", "pl-dur pl-n", String(it.i + 1))); grip.title = "Drag to another place";
  row.append(grip, wrap, el("div", "pl-dur", it.duration || ""), tools);
  const go = () => mcmd("playQueueIndex", it.i);
  row.onclick = go;
  row.onkeydown = ev => {
    if (ev.target !== row) return;
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); go(); }
    if (ev.altKey && (ev.key === "ArrowUp" || ev.key === "ArrowDown")) { ev.preventDefault(); const to = it.i + (ev.key === "ArrowUp" ? -1 : 1); moveSong(it.i, to).then(() => { const r = $$("#mu-queue .pl-row")[to]; if (r) r.focus(); }); }
  };
  row.oncontextmenu = ev => { ev.preventDefault(); songMenu(more, song, { queueIndex: it.i }); };
  return row;
}
/* a song to another place in the queue: shown at once, YouTube Music follows */
async function moveSong(from, to) {
  const q = music.data && music.data.queue; if (!q || !q.items[from]) return;
  to = Math.max(0, Math.min(q.items.length - 1, to)); if (to === from) return;
  const [it] = q.items.splice(from, 1); q.items.splice(to, 0, it); if (Math.max(from, to) >= q.own) q.own = q.items.length;
  q.items.forEach((x, i) => { x.i = i; });
  renderMusicPage(false, false);
  const r = await api("/api/music/queue", "POST", { op: "move", from, to, videoId: it.videoId });
  if (!r || !r.ok) { const d = await api("/api/music"); if (d && d.ytm) onMusic({ ...d.ytm, bot: d.bot }); }
}
/* Sorting a list: a mouse drags the whole row, a finger its handle (the rest scrolls). `o`: selectors of a row
   and its handle, move(from, to), redraw() when it was not moved after all, busy(on) while it is dragged. */
function initSort(q, o) {
  let dragging = false; const busy = on => { dragging = on; if (o.busy) o.busy(on); };
  q.addEventListener("pointerdown", e => {
    const row = e.target.closest(o.row), grip = e.target.closest(o.grip); if (!row || e.button || !grip && e.target.closest("button, input, select, label")) return;
    if (e.pointerType !== "mouse" && !grip) return;
    const rows = [...q.querySelectorAll(o.row)], from = rows.indexOf(row), z = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    const scroller = q.scrollHeight > q.clientHeight + 2 ? q : document.scrollingElement, start = e.clientY, scroll0 = scroller.scrollTop, step = row.offsetHeight + (rows[1] ? rows[1].offsetTop - rows[0].offsetTop - rows[0].offsetHeight : 0);
    const mids = rows.map(r => { const b = r.getBoundingClientRect(); return b.top + b.height / 2; });
    let to = from, y = start, frame = 0;
    const paint = () => {
      const by = y - start + (scroller.scrollTop - scroll0) * (scroller === q ? z : 1), at = mids[from] + by;
      to = mids.reduce((n, m, i) => n + (i !== from && m < at ? 1 : 0), 0);
      rows.forEach((r, i) => { r.style.transform = i === from ? `translateY(${by / z}px)` : i > from && i <= to ? `translateY(${-step}px)` : i < from && i >= to ? `translateY(${step}px)` : ""; });
    };
    const edge = () => {                                        // near the edge of the list: it scrolls along
      const b = scroller === q ? q.getBoundingClientRect() : { top: 0, bottom: innerHeight }, d = y < b.top + 48 ? y - b.top - 48 : y > b.bottom - 48 ? y - b.bottom + 48 : 0;
      if (d) { scroller.scrollTop += Math.max(-14, Math.min(14, d / 3)); paint(); }
      frame = requestAnimationFrame(edge);
    };
    const move = ev => {
      if (ev.pointerId !== e.pointerId) return;
      y = ev.clientY;
      if (!dragging) { if (Math.abs(y - start) < 6) return; busy(true); q.classList.add("sorting"); row.classList.add("lifted"); frame = requestAnimationFrame(edge); }
      ev.preventDefault(); paint();
    };
    const end = ev => {
      if (ev.pointerId !== e.pointerId) return;
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); cancelAnimationFrame(frame);
      if (!dragging) return;
      busy(false); q.classList.remove("sorting"); row.classList.remove("lifted"); rows.forEach(r => { r.style.transform = ""; });
      addEventListener("click", stopClick, true); setTimeout(() => removeEventListener("click", stopClick, true));       // letting go is not a click on the song
      if (ev.type === "pointerup") o.move(from, to); else o.redraw();
    };
    addEventListener("pointermove", move, { passive: false }); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  });
}
const stopClick = e => { e.stopPropagation(); e.preventDefault(); };
function openSaveQueue(anchor) {
  if (!account().connected) { askAccount(anchor, "To save the queue as a playlist, sign in to YouTube Music once."); return; }
  const form = el("form", "pop-new"), name = document.createElement("input"); name.type = "text"; name.placeholder = "Name of the playlist"; name.maxLength = 100; name.setAttribute("aria-label", "Name of the playlist");
  const ok = el("button", "mini-pill primary", "Save"); ok.type = "submit"; form.append(name, ok);
  form.onsubmit = async e => {
    e.preventDefault(); const title = name.value.trim(); if (!title) { name.focus(); return; }
    ok.disabled = true; const r = await api("/api/music/queue", "POST", { op: "save", title }); ok.disabled = false;
    if (r && r.ok) { closePop(); toast(`Saved ${r.songs} songs as ${title}`); }
  };
  openPop(anchor, "Save the queue as a playlist", el("div", "pop-title", "Save the queue as a playlist"), el("div", "pop-text", "A new, private playlist in your YouTube Music with these songs in this order."), form);
  name.focus();
}
function initMusic() {
  $("#mu-search").onsubmit = e => { e.preventDefault(); doSearch(); };
  $("#mu-q").addEventListener("search", () => { if (!$("#mu-q").value) doSearch(); });
  $("#mu-q").addEventListener("input", () => { clearTimeout(mpage.wait); const n = $("#mu-q").value.trim().length; if (!n || n > 1) mpage.wait = setTimeout(doSearch, 250, true); });
  initSort($("#mu-queue"), { row: ".pl-row", grip: ".mu-grip", move: moveSong, redraw: () => renderMusicPage(false, false), busy: on => { mpage.dragging = on; } }); $("#mu-save").onclick = () => openSaveQueue($("#mu-save"));
  $("#mu-back").onclick = goBack; initFollow($("#mu-queue"));
  $$("#mu-small-views .seg").forEach(b => b.onclick = () => { setSmallList(b.dataset.list); if (b.dataset.list === "find") $("#mu-q").select(); });
  $$("#mu-kinds .radio-pill").forEach(b => b.onclick = () => setKind(b.dataset.kind));
}

/* ---------------------------------------------------------------- the YouTube Music library */

async function libraryConnect() {
  const r = await api("/api/music/library/connect", "POST");
  if (r && r.ok) toast("Sign in to Google in the window that opens on the PC", "warning", 9000);
}
function settingsLibrary(section) {
  const sec = section("Your YouTube Music"), lib = (music.data && music.data.library) || {};
  const acts = el("div", "ed-actions");
  if (lib.error) sec.appendChild(el("div", "set-note warn", lib.error));
  if (lib.signed_in) {
    const when = lib.at ? ` Last read ${new Date(lib.at * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}.` : "";
    sec.appendChild(el("div", "set-note", `Signed in to YouTube Music. Your library is read when Hellrider starts and every six hours.${when}`));
    const now = el("button", "mini-pill", "Read it now"); now.onclick = async () => { await api("/api/music/playlists/refresh", "POST"); toast("Reading your library"); };
    const out = el("button", "mini-pill", "Sign out"); out.onclick = async () => { const r = await api("/api/music/library/disconnect", "POST"); if (r && r.ok) toast("Signed out of YouTube Music"); renderSettings(); };
    acts.append(now, out);
  } else {
    sec.appendChild(el("div", "set-note", "Sign in to YouTube Music once: no adverts, your playlists and the ones you follow, and liking and adding songs. The sign-in stays on this PC."));
    const b = el("button", "mini-pill primary", "Sign in to YouTube Music"); b.onclick = libraryConnect; acts.appendChild(b);
  }
  sec.appendChild(acts);
}

/* ---------------------------------------------------------------- settings: who plays */

function settingsPlayer(sec, md) {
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
