/* Hellrider's own YouTube Music player: runs inside the music.youtube.com page
   of the hidden player window (HellriderWindow.cs, --player), before the page's
   own scripts. Orders come in and news goes out as JSON:

     in   {id, cmd, data}          one of ORDERS below
     out  {reply: id, ok, error}   how it went
          {state: {...}}           whenever something changed
          {ready: true}            once, when the page can take orders

   `state` has the shape app/ytmusic.py reads.

   What this leans on, all of it the page's own:
     #movie_player   the YouTube player (play, pause, seek, volume, times)
     ytmusic-app     getState() / dispatch(): the queue, repeat, likes
     yt-navigate     the page's event to open something
     /youtubei/v1    the page's own server calls, with its own sign-in
   Every one is looked up when needed and may be missing: then that order fails
   with a sentence, and check() (Settings > Music > Check the player) names it. */
(() => {
  if (window.top !== window || location.origin !== "https://music.youtube.com" && !window.__hellriderTest) return;
  if (window.__hellriderPlayer) return;
  const LOOK_MS = 250, LAST_SEEN_MS = 60000, QUEUE_MAX = 200;
  const tell = o => window.chrome.webview.postMessage(JSON.stringify(o));
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = q => document.querySelector(q);

  /* This page gets the right to see sound devices, to play on one of them. It
     has no business with the microphone, so it cannot open it. */
  try {
    const no = () => Promise.reject(new DOMException("Hellrider keeps the microphone closed here", "NotAllowedError"));
    if (window.MediaDevices) MediaDevices.prototype.getUserMedia = no;
    if (window.Navigator) Navigator.prototype.getUserMedia = (a, b, fail) => fail && no().catch(fail);
  } catch { /* an older engine */ }

  class Sorry extends Error {}
  const player = () => { const p = $("#movie_player"); return p && p.getPlayerState && p.playVideo ? p : null; };
  const needPlayer = () => { const p = player(); if (!p) throw new Sorry("The YouTube Music page is still loading"); return p; };
  const store = () => { const a = $("ytmusic-app"); try { return a && a.getState && a.dispatch && a.getState().queue ? a : null; } catch { return null; } };
  const needStore = () => { const s = store(); if (!s) throw new Sorry("YouTube Music has changed and its queue cannot be reached"); return s; };
  const cfg = k => window.ytcfg && window.ytcfg.get ? window.ytcfg.get(k) : undefined;
  const text = t => t ? t.simpleText || (t.runs || []).map(r => r.text).join("") : "";

  /* ---------------------------------------------------------------- the page's own server calls */

  const cookie = name => { const m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)")); return m && m[1]; };
  const signKey = () => cfg("LOGGED_IN") && (cookie("SAPISID") || cookie("__Secure-3PAPISID"));
  async function ask(path, body) {
    const headers = { "Content-Type": "application/json", "X-Origin": location.origin };
    const key = signKey();
    if (key) {
      const t = Math.floor(Date.now() / 1000);
      const sum = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(`${t} ${key} ${location.origin}`));
      headers.Authorization = `SAPISIDHASH ${t}_${[...new Uint8Array(sum)].map(b => b.toString(16).padStart(2, "0")).join("")}`;
      headers["X-Goog-AuthUser"] = String(cfg("SESSION_INDEX") || 0);
      if (cfg("DELEGATED_SESSION_ID")) headers["X-Goog-PageId"] = cfg("DELEGATED_SESSION_ID");
    }
    const r = await fetch(`/youtubei/v1/${path}?prettyPrint=false`, { method: "POST", credentials: "include", headers,
      body: JSON.stringify({ context: cfg("INNERTUBE_CONTEXT"), ...body }) });
    if (!r.ok) throw new Sorry(`YouTube Music answered ${r.status}`);
    return r.json();
  }

  /* ---------------------------------------------------------------- what plays */

  const songIn = it => (it && (it.playlistPanelVideoRenderer
    || ((it.playlistPanelVideoWrapperRenderer || {}).primaryRenderer || {}).playlistPanelVideoRenderer)) || null;
  const seconds = s => String(s || "").split(":").reduce((a, b) => a * 60 + (parseInt(b, 10) || 0), 0);
  const likes = new Map();                                 // videoId -> 0 | 1 | 2, once known better than the page
  const LIKE = { DISLIKE: 0, INDIFFERENT: 1, LIKE: 2 };

  function likeOf(st, id) {
    if (likes.has(id)) return likes.get(id);
    const known = st && st.likeStatus && (st.likeStatus.videos || {})[id];
    if (known in LIKE) return LIKE[known];
    /* the buttons under the song: found by name, wherever this month's layout has them */
    let hit = null;
    const look = (o, d) => {
      if (hit !== null || !o || typeof o !== "object" || d > 9) return;
      if (typeof o.likeStatus === "string" && o.likeStatus in LIKE) { hit = LIKE[o.likeStatus]; return; }
      for (const k in o) look(o[k], d + 1);
    };
    try { look(st.playerPage.playerOverlay, 0); } catch { /* not there */ }
    return hit === null ? (signKey() ? 1 : -1) : hit;
  }
  /* the line under a song says who made it and what it is on, with a link to each */
  function links(song) {
    const out = { artists: [], album: null, albumId: null };
    for (const r of ((song && song.longBylineText) || {}).runs || []) {
      const id = String(((r.navigationEndpoint || {}).browseEndpoint || {}).browseId || "");
      if (id.startsWith("MPRE")) { out.album = r.text; out.albumId = id; }
      else if (id.startsWith("UC")) out.artists.push({ name: r.text, id });
    }
    return out;
  }

  let output = { wanted: "", state: "default", error: "" };
  let trouble = "";
  let listId = null;                                       // what the last play order asked for

  function look() {
    const p = player(), s = store(), st = s ? s.getState() : null;
    const q = (st && st.queue) || {}, all = flat(q);
    const items = []; let index = -1;
    for (const it of all.slice(0, QUEUE_MAX)) {
      const v = songIn(it); if (!v) continue;
      if (v.selected && index < 0) index = items.length;
      items.push({ title: text(v.title), author: text(v.shortBylineText), duration: text(v.lengthText), videoId: v.videoId,
                   selected: !!v.selected, thumbnails: ((v.thumbnail || {}).thumbnails) || [] });
    }
    const d = p ? (p.getVideoData ? p.getVideoData() : {}) || {} : {}, id = d.video_id || null;
    const ad = !!(st && st.player && st.player.adPlaying) || !!(p && p.classList && p.classList.contains("ad-showing"));
    const raw = p ? p.getPlayerState() : -1, tag = $("video");
    const track = ad ? (tag && !tag.paused ? 1 : 0) : raw === 1 ? 1 : raw === 3 ? 2 : raw === 2 || raw === 0 || raw === 5 ? 0 : -1;
    let video = null;
    if (id) {
      const here = all.map(songIn).find(v => v && v.videoId === id) || null;
      const more = (((p.getPlayerResponse && p.getPlayerResponse()) || {}).videoDetails) || {};
      const thumbs = ((here && here.thumbnail) || more.thumbnail || {}).thumbnails || [];
      video = { id, title: (here && text(here.title)) || d.title || "", author: (here && text(here.shortBylineText)) || String(d.author || "").replace(/ - Topic$/, ""),
                ...links(here), likeStatus: likeOf(st, id), thumbnails: thumbs,
                durationSeconds: Math.round((p.getDuration && p.getDuration()) || 0) || seconds(here && text(here.lengthText)) || parseInt(more.lengthSeconds, 10) || 0 };
    }
    /* a song YouTube will not play says why: age, country, "sign in" */
    const may = track === -1 && id ? (((p.getPlayerResponse && p.getPlayerResponse()) || {}).playabilityStatus) || {} : {};
    const refused = may.status && may.status !== "OK" ? may.reason || may.status : "";
    const playing = (p && p.getPlaylistId && p.getPlaylistId()) || new URLSearchParams(location.search).get("list") || (id ? listId : null);
    return { player: { trackState: track, videoProgress: p && p.getCurrentTime && !ad ? p.getCurrentTime() || 0 : 0,
                       volume: p ? Math.round(p.getVolume()) : null, muted: !!(p && p.isMuted && p.isMuted()), adPlaying: ad,
                       queue: { items, own: Math.min(items.length, (q.items || []).length), selectedItemIndex: index, repeatMode: { NONE: 0, ALL: 1, ONE: 2 }[q.repeatMode] ?? 0,
                                shuffleEnabled: !!q.shuffleEnabled } },
             video, playlistId: playing || null, signedIn: !!signKey(), output, eq, trouble: refused || trouble };
  }

  let said = "", saidAt = 0, readySaid = false;
  function report(force) {
    let s;
    try { s = look(); } catch (e) { trouble = String((e && e.message) || e); return; }
    if (!readySaid && player() && store()) { readySaid = true; tell({ ready: true }); }
    const whole = Math.floor(s.player.videoProgress), key = JSON.stringify([{ ...s, player: { ...s.player, videoProgress: whole } }]);
    if (!force && key === said && Date.now() - saidAt < 5000) return;
    said = key; saidAt = Date.now();
    tell({ state: s });
  }

  /* ---------------------------------------------------------------- the sound device */

  const plain = s => String(s || "").trim().toLowerCase();
  async function applyOutput(extra) {
    const tags = [...new Set([...document.querySelectorAll("video, audio"), ...(extra instanceof HTMLMediaElement ? [extra] : [])])];
    if (!tags.length) return;
    try {
      let sink = "";
      if (output.wanted) {
        const all = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "audiooutput" && !["default", "communications"].includes(d.deviceId));
        const hit = all.find(d => plain(d.label) === plain(output.wanted)) || all.find(d => plain(d.label).startsWith(plain(output.wanted)));
        if (!hit) { output = { ...output, state: "missing", error: all.some(d => d.label) ? "That sound device is not connected" : "The page may not see the sound devices" }; return; }
        sink = hit.deviceId;
      }
      for (const t of tags) if (t.setSinkId && t.sinkId !== sink) await t.setSinkId(sink);
      if (desk && desk.ctx.sinkId !== sink) await desk.ctx.setSinkId(sink);
      output = { ...output, state: sink ? "ok" : "default", error: "" };
    } catch (e) { output = { ...output, state: "error", error: String((e && e.message) || e) }; }
  }
  /* the device first and the sound after: a stream that has started does not always move */
  const start = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    if (level !== 1) this.volume = this.volume;
    wire(this);
    if (!output.wanted || !this.setSinkId || (output.state === "ok" && this.sinkId)) return start.call(this);
    return applyOutput(this).then(() => start.call(this));
  };
  document.addEventListener("play", e => { if (e.target instanceof HTMLMediaElement && e.target.sinkId !== undefined) applyOutput(); }, true);
  try { navigator.mediaDevices.addEventListener("devicechange", () => applyOutput()); } catch { /* none */ }

  /* ---------------------------------------------------------------- the user's own level
     YouTube Music's volume stays at 100 %; this comes on top of it, finer than its
     whole percents, so that the listeners' copy can be brought back whole */

  let level = 1;
  const loud = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "volume"), asked = new WeakMap();
  Object.defineProperty(HTMLMediaElement.prototype, "volume", { ...loud,
    get() { return asked.has(this) ? asked.get(this) : loud.get.call(this); },
    set(v) { loud.set.call(this, v); asked.set(this, Number(v)); loud.set.call(this, v * level); } });
  function setLevel(v) {
    level = Math.max(0, Math.min(1, Number(v))); if (Number.isNaN(level)) level = 1;
    for (const t of document.querySelectorAll("video, audio")) t.volume = t.volume;
  }

  /* ---------------------------------------------------------------- the EQ
     Ten bands behind the player's sound, for the user alone: app/engine/eq.py takes
     them out of the listeners' copy again, with the same filters the other way
     round. So the numbers here and there belong together, and every change is
     announced: when it begins, how long it takes, from what to what. */

  const BANDS = [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000], EQ_Q = 1.41, RAMP_S = 1, AHEAD_S = .15;
  const FLAT = { gains: BANDS.map(() => 0), pre: 1 };
  let desk = null;                                         // {ctx, pre, bands, wired}: only made once an EQ is wanted
  let eq = null;                                           // what was announced last; null = no EQ yet

  function wire(t) {
    if (!desk) return;
    if (!desk.wired.has(t)) { desk.ctx.createMediaElementSource(t).connect(desk.pre); desk.wired.add(t); }
    if (desk.ctx.state === "suspended") desk.ctx.resume();
  }
  /* where the last change has got to */
  function eqNow() {
    if (!eq) return FLAT;
    const x = eq.ramp ? Math.max(0, Math.min(1, (Date.now() / 1000 - eq.start) / eq.ramp)) : 1, mix = (a, b) => a + (b - a) * x;
    return { gains: eq.from[0].map((g, i) => mix(g, eq.to[0][i])), pre: mix(eq.from[1], eq.to[1]) };
  }
  async function setEq(d) {
    const gains = d && Array.isArray(d.gains) && d.gains.length === BANDS.length ? d.gains.map(Number) : null, pre = Number(d && d.pre);
    if (!gains || !gains.every(g => Math.abs(g) <= 12) || !(pre > 0 && pre <= 1)) throw new Sorry("That is not an EQ");
    if (!desk) {
      if (gains.every(g => !g)) return;                    // nothing to do, and nothing in the way of the sound
      const tag = $("video, audio"), sink = tag && tag.sinkId;
      const ctx = new AudioContext({ sampleRate: 48000, latencyHint: "playback", ...(sink ? { sinkId: sink } : {}) });
      const gain = new GainNode(ctx, { gain: 1 }), bands = BANDS.map(f => new BiquadFilterNode(ctx, { type: "peaking", frequency: f, Q: EQ_Q, gain: 0 }));
      [gain, ...bands].reduce((a, b) => (a.connect(b), b)).connect(ctx.destination);
      desk = { ctx, pre: gain, bands, wired: new WeakSet() };
      document.querySelectorAll("video, audio").forEach(wire);
      await applyOutput();
    }
    const { ctx } = desk, from = eqNow(), runs = ctx.state === "running", t = ctx.currentTime + (runs ? AHEAD_S : 0), ramp = runs ? RAMP_S : 0;
    const slide = (p, a, b) => { p.cancelScheduledValues(0); if (ramp) { p.setValueAtTime(a, ctx.currentTime); p.setValueAtTime(a, t); p.linearRampToValueAtTime(b, t + ramp); } else p.setValueAtTime(b, t); };
    slide(desk.pre.gain, from.pre, pre);
    desk.bands.forEach((b, i) => slide(b.gain, from.gains[i], gains[i]));
    eq = { start: Date.now() / 1000 + (runs ? AHEAD_S + (ctx.baseLatency || 0) : 0), ramp, from: [from.gains, from.pre], to: [gains, pre] };
  }
  /* no sound, no work: a graph that runs keeps the sound device busy */
  let rest = 0;
  document.addEventListener("pause", () => { clearTimeout(rest); rest = setTimeout(() => {
    if (desk && [...document.querySelectorAll("video, audio")].every(t => t.paused)) desk.ctx.suspend(); }, 5000); }, true);

  /* ---------------------------------------------------------------- orders */

  const open = endpoint => document.dispatchEvent(new CustomEvent("yt-navigate", { detail: { endpoint } }));
  function setVolume(p, v) {
    v = Math.max(0, Math.min(100, Math.round(Number(v)))); if (Number.isNaN(v)) throw new Sorry("That is not a volume");
    p.setVolume(v); const s = store(); if (s) s.dispatch({ type: "SET_VOLUME", payload: v });
  }
  function setMuted(p, on) { if (on) p.mute(); else p.unMute(); const s = store(); if (s) s.dispatch({ type: "SET_MUTED", payload: on }); }
  async function like(status) {
    const p = needPlayer(), id = (p.getVideoData() || {}).video_id;
    if (!id) throw new Sorry("No song is playing");
    if (!signKey()) throw new Sorry("Sign in to YouTube Music first: gear > Music");
    await ask(status === 2 ? "like/like" : status === 0 ? "like/dislike" : "like/removelike", { target: { videoId: id } });
    likes.set(id, status);
    const s = store(); if (s) try { s.dispatch({ type: "SET_VIDEO_LIKE_STATUS", payload: { videoId: id, likeStatus: Object.keys(LIKE).find(k => LIKE[k] === status) } }); } catch { /* only its own buttons */ }
  }
  async function rate(id, on) {
    if (!signKey()) throw new Sorry("Sign in to YouTube Music first: gear > Music");
    await ask(on ? "like/like" : "like/removelike", { target: { videoId: id } });
    likes.set(id, on ? 2 : 1);
  }
  /* which of these are liked: the queue answer carries each song's own like button */
  async function liked(ids) {
    const out = {};
    if (!signKey() || !ids.length) return out;
    const r = await ask("music/get_queue", { videoIds: ids.slice(0, 50) });
    for (const x of r.queueDatas || []) {
      const v = songIn(x.content); if (!v) continue;
      let hit = null;
      const seek = (o, d) => { if (hit !== null || !o || typeof o !== "object" || d > 8) return; if (o.likeStatus in LIKE) { hit = LIKE[o.likeStatus]; return; } for (const k in o) seek(o[k], d + 1); };
      seek(v.menu, 0);
      if (likes.has(v.videoId)) hit = likes.get(v.videoId);
      if (hit !== null) out[v.videoId] = hit === 2;
    }
    return out;
  }
  async function playlistAdd(d) {
    if (!signKey()) throw new Sorry("Sign in to YouTube Music first: gear > Music");
    const r = await ask("browse/edit_playlist", { playlistId: String(d.playlistId).replace(/^VL/, ""), actions: [{ action: "ACTION_ADD_VIDEO", addedVideoId: d.videoId, dedupeOption: "DEDUPE_OPTION_SKIP" }] });
    if (r.status && r.status !== "STATUS_SUCCEEDED") throw new Sorry("YouTube Music did not add the song");
  }
  async function playlistCreate(d) {
    if (!signKey()) throw new Sorry("Sign in to YouTube Music first: gear > Music");
    const r = await ask("playlist/create", { title: String(d.title).slice(0, 150), privacyStatus: "PRIVATE", ...(d.videoIds ? { videoIds: d.videoIds } : {}) });
    if (!r.playlistId) throw new Sorry("YouTube Music did not make the playlist");
    return { id: r.playlistId };
  }
  /* the songs of a playlist, the private ones and "Liked music" included */
  async function tracks(d) {
    const out = [], want = Math.min(500, d.limit || 200);
    let r = await ask("browse", { browseId: "VL" + String(d.playlistId).replace(/^VL/, "") });
    for (let page = 0; page < 6; page++) {
      let more = null;
      const walk = (o, depth) => {
        if (!o || typeof o !== "object" || depth > 24) return;
        const v = o.musicResponsiveListItemRenderer;
        if (v) {
          const id = (v.playlistItemData || {}).videoId, col = i => (((v.flexColumns || [])[i] || {}).musicResponsiveListItemFlexColumnRenderer || {}).text;
          const pics = (((v.thumbnail || {}).musicThumbnailRenderer || {}).thumbnail || {}).thumbnails || [];
          const fixed = (((v.fixedColumns || [])[0] || {}).musicResponsiveListItemFixedColumnRenderer || {}).text;
          if (id) out.push({ type: "song", videoId: id, title: text(col(0)), subtitle: text(col(1)), duration: text(fixed) || null, thumb: pics.length ? pics[pics.length - 1].url : null });
          return;
        }
        if (o.continuationCommand && o.continuationCommand.token) more = o.continuationCommand.token;
        else if (o.nextContinuationData) more = o.nextContinuationData.continuation;
        for (const k in o) if (k !== "suggestions" && k !== "menu") walk(o[k], depth + 1);
      };
      walk(r.contents || r.onResponseReceivedActions || r.continuationContents, 0);
      if (!more || out.length >= want) break;
      r = await ask("browse", { continuation: more });
    }
    return { tracks: out.slice(0, want) };
  }
  /* The queue as the user sees it: their own songs (items), then what YouTube Music plays after those by itself
     (automixItems). It lets nobody touch the second part, so to sort or remove in there all of it joins the user's own
     first; its copy is hidden from then on. Every order's number counts in this list. */
  const gone = new Set(), idOf = x => (songIn(x) || {}).videoId;
  function flat(q) {
    const own = q.items || [], auto = q.automixItems || [], has = new Set(own.map(idOf));
    return auto.some(x => (songIn(x) || {}).selected) ? [...own, ...auto] : [...own, ...auto.filter(x => !has.has(idOf(x)) && !gone.has(idOf(x)))];
  }
  const queueNow = () => needStore().getState().queue;
  const added = (items, index) => { const q = queueNow(); return { type: "ADD_ITEMS", payload: { nextQueueItemId: q.nextQueueItemId, index, items, shuffleEnabled: q.shuffleEnabled, shouldAssignIds: true } }; };
  function owned(i) {                                      // -> is it in the user's own part? From here on it is
    const n = (queueNow().items || []).length;
    if (i >= n) needStore().dispatch(added(flat(queueNow()).slice(n), n));
  }
  /* from and to: its place now, and the one it gets; videoId is what the user saw there */
  function queueMove(d) {
    const from = Number(d.from), list = flat(queueNow()), to = Math.max(0, Math.min(list.length - 1, Number(d.to) || 0));
    if (!list[from] || idOf(list[from]) !== d.videoId) throw new Sorry("The queue changed meanwhile. Try again");
    if (to === from) return;
    owned(Math.max(from, to));
    needStore().dispatch({ type: "MOVE_ITEM", payload: { fromIndex: from, toIndex: to } });
    if (idOf((queueNow().items || [])[to]) !== d.videoId) throw new Sorry("YouTube Music has changed and its queue cannot be sorted from here");
  }
  function queueRemove(i) {
    const it = flat(queueNow())[Number(i)]; if (!it) throw new Sorry("That song is not in the queue any more");
    owned(Number(i)); gone.add(idOf(it));
    needStore().dispatch({ type: "REMOVE_ITEM", payload: Number(i) });
  }
  async function queueSave(d) {
    const ids = flat(queueNow()).map(idOf).filter(Boolean);
    if (!ids.length) throw new Sorry("The queue is empty");
    return { ...await playlistCreate({ title: d.title, videoIds: ids }), songs: ids.length };
  }
  const likedNow = () => { const p = needPlayer(), id = (p.getVideoData() || {}).video_id, s = store(); return id ? likeOf(s && s.getState(), id) : -1; };

  const ORDERS = {
    play: () => needPlayer().playVideo(),
    pause: () => needPlayer().pauseVideo(),
    playPause: () => { const p = needPlayer(); if (p.getPlayerState() === 1) p.pauseVideo(); else p.playVideo(); },
    next: () => needPlayer().nextVideo(),
    previous: () => needPlayer().previousVideo(),
    seekTo: s => needPlayer().seekTo(Math.max(0, Number(s) || 0), true),
    setVolume: v => setVolume(needPlayer(), v),
    volumeUp: () => { const p = needPlayer(); setVolume(p, p.getVolume() + 10); },
    volumeDown: () => { const p = needPlayer(); setVolume(p, p.getVolume() - 10); },
    mute: () => setMuted(needPlayer(), true),
    unmute: () => setMuted(needPlayer(), false),
    toggleMute: () => { const p = needPlayer(); setMuted(p, !p.isMuted()); },
    repeatMode: m => needStore().dispatch({ type: "SET_REPEAT", payload: ["NONE", "ALL", "ONE"][m] || (["NONE", "ALL", "ONE"].includes(m) ? m : "NONE") }),
    shuffle: () => { const q = $("ytmusic-app").queue || ($("#queue") || {}).queue; if (!q || !q.shuffle) throw new Sorry("YouTube Music has changed and cannot be shuffled from here"); q.shuffle(); },
    toggleLike: () => like(likedNow() === 2 ? 1 : 2),
    toggleDislike: () => like(likedNow() === 0 ? 1 : 0),
    changeVideo: d => {
      if (!d || !(d.videoId || d.playlistId)) throw new Sorry("Nothing to play");
      gone.clear();
      listId = d.playlistId ? String(d.playlistId).replace(/^VL/, "") : null;
      const watchEndpoint = {}; if (d.videoId) watchEndpoint.videoId = d.videoId; if (listId) watchEndpoint.playlistId = listId;
      if (player() && store()) open({ watchEndpoint });
      else location.href = "/watch?" + new URLSearchParams({ ...(d.videoId ? { v: d.videoId } : {}), ...(listId ? { list: listId } : {}) });
    },
    playQueueIndex: i => {
      const v = songIn(flat(queueNow())[Number(i)]);
      if (!v) throw new Sorry("That song is not in the queue any more");
      open(v.navigationEndpoint && v.navigationEndpoint.watchEndpoint ? { watchEndpoint: v.navigationEndpoint.watchEndpoint } : { watchEndpoint: { videoId: v.videoId } });
    },
    queueAdd: async d => {
      const s = needStore();
      const r = await ask("music/get_queue", d.videoId ? { videoIds: [d.videoId] } : { playlistId: String(d.playlistId).replace(/^VL/, "") });
      const items = (r.queueDatas || []).map(x => x.content).filter(Boolean);
      if (!items.length) throw new Sorry("YouTube Music has nothing to add there");
      items.forEach(x => gone.delete(idOf(x)));
      const q = s.getState().queue, n = (q.items || []).length;
      s.dispatch(added(items, Math.min(n, d.index ?? n)));
    },
    queueRemove, queueMove, queueSave,
    rate: d => rate(d.videoId, !!d.like),
    liked: d => liked(d.ids || []),
    playlistAdd, playlistCreate, tracks,
    level: setLevel,
    eq: setEq,
    output: async name => { output = { wanted: String(name || ""), state: "default", error: "" }; await applyOutput(); },
    check: () => check(),
  };

  async function check() {
    const s = store(), p = player(), app = $("ytmusic-app"), st = s && s.getState();
    let server = false; try { server = !!(await ask("music/get_search_suggestions", { input: "a" })); } catch { /* false */ }
    let seen = []; try { seen = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "audiooutput").map(d => d.label); } catch { /* none */ }
    return { "The page loads": !!app, "The player answers": !!p, "The queue can be read": !!(st && Array.isArray(st.queue.items)),
             "Shuffle is there": !!(app && app.queue && app.queue.shuffle), "Its server answers": server, "Signed in": !!signKey(),
             "Sound devices are visible": seen.some(Boolean), "The chosen sound device works": !output.wanted || output.state === "ok" };
  }

  window.chrome.webview.addEventListener("message", async e => {
    let m; try { m = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch { return; }
    if (!m || !m.cmd) return;
    try {
      const f = Object.prototype.hasOwnProperty.call(ORDERS, m.cmd) && ORDERS[m.cmd];
      if (!f) throw new Sorry(`The player does not know "${m.cmd}"`);
      const value = await f(m.data);
      tell({ reply: m.id, ok: true, value: value && typeof value === "object" ? value : undefined });
    } catch (err) { tell({ reply: m.id, ok: false, error: String((err && err.message) || err) }); }
    report(true); setTimeout(report, 120); setTimeout(report, 600);
  });

  /* "Are you still there?" stops the music after an hour or two of no clicks */
  function stillHere() {
    window._lact = Date.now();
    const d = $("ytmusic-you-there-renderer"), b = d && d.offsetParent && d.querySelector("button, yt-button-renderer, tp-yt-paper-button");
    if (b) b.click();
  }
  setInterval(report, LOOK_MS);
  setInterval(stillHere, 5000);
  setInterval(() => { if (output.wanted && output.state !== "ok") applyOutput(); }, 5000);
  window.__hellriderPlayer = { look, check, ORDERS };
  tell({ hello: location.pathname });
})();
