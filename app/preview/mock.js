/* The pretend Hellrider behind the preview page. Loaded before the real
   interface (static/), it takes the place of everything that would leave the
   page: fetch, the websocket, new windows. Nothing here can reach a sound
   device, the GoXLR, Discord or the internet, and the page's own rules
   (app/preview/__init__.py) forbid every connection as well.

   RECORDED holds real answers of the server (tests/record_preview.py); the
   apps, songs and people below are made up. An address without a pretend
   answer is counted in HR_PREVIEW.unknown, and tests/test_preview.py fails. */
"use strict";
(() => {
  const R = window.RECORDED, copy = x => JSON.parse(JSON.stringify(x));
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), now = () => performance.now() / 1000;
  const report = window.HR_PREVIEW = { unknown: [], calls: [] };

  /* ---------------------------------------------------------------- the browser's own things */

  let store;
  try { store = window.localStorage; store.setItem("hr.try", "1"); store.removeItem("hr.try"); } catch { store = null; }
  if (!store) {                                       // a page in a sandbox has no storage
    const m = new Map();
    store = { getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k), clear: () => m.clear() };
    Object.defineProperty(window, "localStorage", { value: store, configurable: true });
  }
  if (!(innerWidth < 900 && matchMedia("(pointer: coarse)").matches)) for (const k of ["hr.show.hellrider", "hr.show.session"]) if (store.getItem(k) === null) store.setItem(k, "1");   // every tab, to look at; a phone starts as a phone does
  window.confirm = () => true;
  window.open = () => { note("The preview opens no other pages."); return null; };
  history.replaceState = () => {};
  document.addEventListener("click", e => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (a) { e.preventDefault(); note("There is nothing to download in the preview."); }
  }, true);

  /* the page around this one (claude.ai) writes "dark" or "light" where Hellrider keeps its theme */
  new MutationObserver(() => { if (["dark", "light"].includes(document.documentElement.dataset.theme) && window.applyTheme) window.applyTheme(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  /* ---------------------------------------------------------------- sample data */

  const COVERS = [["#1f5f7a", "#e8c26a"], ["#7a2f3b", "#f0d9c8"], ["#2f6b4f", "#d9e8c2"], ["#4a3f7a", "#e3b7d2"], ["#8a5a22", "#f4e6c3"], ["#30363f", "#7fc4d8"]];
  const cover = text => {
    const n = [...text].reduce((a, c) => a * 31 + c.charCodeAt(0) >>> 0, 7), [back, front] = COVERS[n % COVERS.length];
    const letters = text.split(/\s+/).map(w => w[0]).join("").slice(0, 2).toUpperCase();
    return "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><rect width="120" height="120" fill="${back}"/><text x="60" y="62" fill="${front}" font-family="system-ui,sans-serif" font-size="50" font-weight="700" text-anchor="middle" dominant-baseline="central">${letters}</text></svg>`);
  };
  const SONGS = [["Harbour Lights", "The Paper Boats", "Low Tide", 214], ["Second Floor", "Mara Quill", "Stairwells", 187],
    ["Copper Wire", "Night Tram", "Terminus", 252], ["Slow Orbit", "Field Radio", "Static Garden", 301],
    ["Glasshouse", "Mara Quill", "Stairwells", 199], ["Northbound", "Night Tram", "Terminus", 228],
    ["Salt and Cedar", "The Paper Boats", "Low Tide", 243], ["Window Seat", "Oslo Post", "Letters", 176],
    ["Dim the Hallway", "Field Radio", "Static Garden", 265], ["A Song With a Remarkably Long Title That Does Not Fit on One Line", "Oslo Post", "Letters", 338],
    ["Paper Lanterns", "June Arcade", "Coin Slot", 205], ["High Score", "June Arcade", "Coin Slot", 163]]
    .map(([title, artist, album, duration], i) => ({ id: `sample${String(i + 1).padStart(5, "0")}`, title, artist, album, duration, thumb: cover(album) }));
  const time = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const song = id => SONGS.find(s => s.id === id);
  const PLAYLISTS = [["LM", "Liked music", null, [0, 3, 7]], ["PLsample-evening", "Evening shift", 0, [0, 1, 2, 3, 6, 8]], ["PLsample-workshop", "Workshop", 0, [5, 10, 11, 2]],
    ["PLsample-rain", "Rainy Sunday", 0, [7, 8, 3, 6]], ["PLsample-synths", "Fresh synths", 1, [10, 11, 5, 2]], ["PLsample-focus", "Deep focus, no words", 1, [3, 8, 2]]]
    .map(([id, title, followed, songs]) => ({ id, title, thumb: followed === null ? null : cover(title), ...(followed ? { followed: true, saved: true } : {}), songs }));

  const S = copy(R.state), P = copy(R.panel);
  S.status = "running";
  const DEV = { capture: "Chat Mic (GoXLR sample)", broadcast: "CABLE Input (sample)", monitor: "System (GoXLR sample)" };
  for (const [role, name] of Object.entries(DEV)) { S.devices[role] = { name, state: "ok", mode: "shared" }; S.settings.devices[role] = name; }
  S.settings.discord.token = "saved";
  S.settings.discord.enabled = true;
  S.settings.discord.channel_id = "c1";
  S.settings.hotkeys = { enabled: true, bindings: [{ combo: "<ctrl>+<alt>+<up>", action: "music:up" }, { combo: "<ctrl>+<alt>+<right>", action: "music:next" }, { combo: "<f13>", action: "mic:mute" }] };
  S.sample.seconds = 3;
  S.recent = R.presets.presets.slice(3, 6).map(p => p.id);

  Object.assign(P, { profile: "Evening", mic_profile: "Desk mic", profiles: ["Evening", "Game night", "Quiet"], mic_profiles: ["Desk mic", "Headset"], serial: "SAMPLE" });
  P.volumes = { Mic: 204, LineIn: 128, Console: 90, System: 128, Game: 178, Chat: 191, Sample: 140, Music: 133, Headphones: 153, MicMonitor: 60, LineOut: 128 };
  [["A", "Mic", "#e8a33d"], ["B", "Music", "#d8435a"], ["C", "Chat", "#3d8be8"], ["D", "Game", "#4fb36a"]].forEach(([f, channel, top]) =>
    Object.assign(P.faders[f], { channel, volume: P.volumes[channel], top, bottom: "#14181f", style: "GRADIENT_METER" }));
  Object.assign(P.mic, { gain: 41, gate_threshold: -38, comp_threshold: -18, comp_makeup: 4 });
  const factory = copy(P);

  const CONTENT = { presets: copy(R.presets.presets), groups: copy(R.presets.groups), sounds: copy(R.sounds.sounds), scenes: copy(R.scenes.scenes) };
  const routines = copy(R.routines);
  const HUE = { rooms: [{ name: "Living room", scenes: ["Bright", "Camp fire", "Relax"] }, { name: "Study", scenes: ["Concentrate", "Relax"] }, { name: "Table", scenes: ["Dungeon"] }],
    lamps: [{ name: "Ceiling", color: true }, { name: "Corner lamp", color: true }, { name: "Desk", color: false }] };
  let hue = { paired: true, address: "192.0.2.20", pairing: null }, hueUntil = 0;
  const hueNow = () => { if (hue.pairing && hue.pairing.state === "press") { hue.pairing.left = Math.max(0, Math.round((hueUntil - Date.now()) / 1000)); if (hue.pairing.left < 56) hue = { ...hue, paired: true, pairing: { state: "done", why: "", left: 0 } }; } return hue; };
  routines.start = 'bot join\nhue scene "Living room" "Camp fire"\nhue lamp "Desk" brightness 25\nmusic playlist "Rainy Sunday"\nvoice "Goblin"\n# preview on\n# Tell everybody to roll initiative\nopen "Obsidian"\nwait 2\nsound "Old door"\n';
  routines.end = 'hue back\nmusic pause\nvoice "dry"\nbot off\nclose urls\n';
  let programs = [{ id: "g1", name: "Obsidian", path: "C:\\Program Files\\Obsidian\\Obsidian.exe", there: true }, { id: "g2", name: "Sample map tool", path: "C:\\Sample\\Map tool.lnk", there: false }];
  const events = [];

  const device = (id, kind, name, volume, more = {}) => ({ id, kind, name, channel: name.split(" (")[0], default: false, comms: false, volume, mute: false, ...more });
  const DEVICES = [device("p-system", "playback", "System (GoXLR sample)", 100, { default: true }), device("p-game", "playback", "Game (GoXLR sample)", 100),
    device("p-music", "playback", "Music (GoXLR sample)", 100), device("p-chat", "playback", "Chat (GoXLR sample)", 100, { comms: true }),
    device("p-speakers", "playback", "Speakers (sample)", 62, { mute: true }),
    device("r-mic", "recording", "Chat Mic (GoXLR sample)", 100, { default: true }), device("r-cable", "recording", "CABLE Output (sample)", 100, { comms: true }),
    device("r-webcam", "recording", "Webcam microphone (sample)", 80)];
  const byName = (name, kind) => DEVICES.find(d => d.name === name && d.kind === kind);
  const app = (pid, exe, name, volume, on, loud, more = {}) => {
    const dev = DEVICES.find(d => d.id === on);
    return { pid, exe, name, volume, mute: false, peak: 0, active: loud > 0, device: dev ? dev.name : null, channel: dev ? dev.channel : null, pinned: false, rule: null,
      routable: true, output: "", input: "", recording: null, loud, ...more };
  };
  const APPS = [app(4100, "hellrider-music", "YouTube Music", 52, "p-music", .5, { pinned: true }),
    app(4200, "discord.exe", "Discord", 85, "p-chat", .35, { pinned: true, output: "p-chat", input: "r-cable", recording: "CABLE Output (sample)", rule: { volume: 85, output: "p-chat", input: "r-cable" } }),
    app(4300, "samplegame.exe", "Sample Game", 70, "p-game", .7, { output: "p-game", rule: { output: "p-game" } }),
    app(4400, "firefox.exe", "Firefox", 60, "p-system", .25), app(4500, "steam.exe", "Steam", 40, "p-system", 0),
    app(4600, "system", "System sounds", 50, "p-system", 0, { routable: false }), app(4700, "obs64.exe", "Obs64", null, null, .01, { recording: "Chat Mic (GoXLR sample)" }), app(4800, "oldgame.exe", "Another Game", 55, "p-game", 0, { running: false })];
  const HOME = { "hellrider-music": "Music", "discord.exe": "Chat", "samplegame.exe": "Games", "oldgame.exe": "Games", "steam.exe": "Games", "firefox.exe": "Browser" };
  APPS.forEach(a => { a.group = HOME[a.exe] || "Other"; });

  const M = copy(R.music.ytm);
  const you = { id: "u1", name: "You (sample)" };
  Object.assign(M, { connected: true, signed_in: true, status: "ready", playlistId: "PLsample-evening", output: { wanted: "Music", state: "ok", error: "" } });
  M.account = { connected: true };
  M.library = { signed_in: true, busy: "", error: "", at: Date.now() / 1000 - 1800, count: PLAYLISTS.length };
  const guilds = [{ id: "g1", name: "Sample server", channels: [
    { id: "c1", name: "Living room", bitrate: 96000, members: [you, { id: "u2", name: "Friend A" }, { id: "u3", name: "Friend B" }] },
    { id: "c2", name: "Game night", bitrate: 64000, members: [] }] }];
  const bot = Object.assign(copy(R.music.bot), { configured: true, enabled: true, status: "joined", user: "Sample Bot", guilds, parked: false, channel_id: "c1" });
  const play = { queue: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => SONGS[i].id), at: 0, playing: true, from: 73, since: now(), repeat: 0, level: 52 };
  const likes = new Map([[SONGS[0].id, true], [SONGS[3].id, true], [SONGS[7].id, true]]);
  const recent = [2, 5, 0, 9, 10, 4, 7, 1, 6, 11].map(i => SONGS[i].id);

  /* ---------------------------------------------------------------- the pretend engine */

  let sockets = [], wants = { meters: true, mixer: false }, vid = 1;
  const voices = [], undo = new Map();
  const send = m => sockets.forEach(s => s.take(m));
  function note(message) { send({ t: "info", message }); }
  const later = fn => { let on = false; return () => { if (!on) { on = true; setTimeout(() => { on = false; fn(); }, 15); } }; };
  const position = () => clamp(play.from + (play.playing ? now() - play.since : 0), 0, 1e6);
  const setPosition = s => { play.from = s; play.since = now(); };

  function musicData() {
    const s = song(play.queue[play.at]);
    const joined = bot.status === "joined" ? guilds[0].channels.find(c => c.id === bot.joinedId) || guilds[0].channels[0] : null;
    bot.joined = joined && { guild: guilds[0].name, channel: joined.name, channel_id: joined.id, bitrate: S.settings.discord.bitrate_kbps || joined.bitrate / 1000 };
    Object.assign(bot, { gain_db: S.settings.discord.gain_db, bitrate_kbps: S.settings.discord.bitrate_kbps, channel_id: S.settings.discord.channel_id, follow_user_id: S.settings.discord.follow_user_id });
    return { ...M, bot, playlists: PLAYLISTS.map(({ songs, ...p }) => p),
      track: s ? { id: s.id, title: s.title, artist: s.artist, album: s.album, artists: [{ name: s.artist, id: slug(s.artist) }], album_id: slug(s.album), duration: s.duration, thumb: s.thumb, like: likes.get(s.id) ? 2 : 1 } : null,
      player: { ...M.player, playing: play.playing, state: play.playing ? 1 : 0, progress: position(), volume: play.level, muted: !!(faderOf("Music") || {}).muted, on: "Music", fader: percent("Music"), repeat: play.repeat },
      queue: { index: play.at, items: play.queue.map((id, i) => { const x = song(id); return { i, title: x.title, author: x.artist, duration: time(x.duration), videoId: id, selected: i === play.at }; }) } };
  }
  const faderOf = channel => Object.values(P.faders).find(f => f.channel === channel);
  const percent = channel => Math.round(P.volumes[channel] * 100 / 255);
  function setPlayerLevel(v) { play.level = Math.round(clamp(Number(v) || 0, 0, 100)); APPS[0].volume = play.level; pushMusic(); }       // apart from the fader
  function setChannel(channel, value) {
    P.volumes[channel] = value; const f = faderOf(channel); if (f) f.volume = value;
    if (channel === "Music") pushMusic();
  }
  function muteMusic(on) { const f = faderOf("Music"); if (f) f.muted = on ?? !f.muted ? "All" : null; else setChannel("Music", on ?? percent("Music") ? 0 : 128); APPS[0].mute = !!(f && f.muted); pushPanel(); }
  function stateData() {
    Object.assign(S.goxlr, { connected: P.connected, rev: P.rev, serial: P.serial, profile: P.profile, mic_profile: P.mic_profile,
      levels: Object.fromEntries(Object.keys(P.volumes).map(c => { const f = Object.keys(P.faders).find(k => P.faders[k].channel === c) || null; return [c, [percent(c), !!(f && P.faders[f].muted === "All"), f]]; })),
      faders: Object.fromEntries(Object.entries(P.faders).map(([k, v]) => [k, v.channel])) });
    S.playing = voices.map(voiceRow);
    S.output = { name: "GoXLR headphones", volume: percent("Headphones"), muted: !P.volumes.Headphones, goxlr: true };
    S.music_tap = { ...S.music_tap, state: bot.status === "joined" ? "running" : "off" };
    S.version += 1;
    return S;
  }
  const GROUPS = ["Games", "Chat", "Music", "Browser", "Other"];
  const desk = () => APPS.map(({ loud, pid, pinned, ...a }) => ({ ...a, pids: a.running === false ? [] : [pid], running: a.running !== false }));
  const mixerData = () => ({ apps: desk(), groups: GROUPS, sessions: APPS.map(({ loud, ...a }) => a), devices: DEVICES, can_route: true, error: "", device_error: "", route_error: "",
    rules: Object.fromEntries(APPS.filter(a => a.rule).map(a => [a.exe, a.rule])) });
  const pushState = later(() => send({ t: "state", data: stateData() }));
  const pushMusic = later(() => send({ t: "music", data: musicData() }));
  const pushMixer = later(() => send({ t: "mixer", data: mixerData() }));
  const pushPanel = () => { P.rev += 1; pushState(); };
  const changed = () => { S.content_rev += 1; pushState(); };
  const event = (kind, label, detail = "") => events.push({ t: Date.now() / 1000, kind, label, detail });

  function setApp(a, b) {
    if (a.exe === "hellrider-music" && "volume" in b) setPlayerLevel(b.volume);
    if (a.exe === "hellrider-music" && "mute" in b) muteMusic(b.mute);
    for (const k of ["volume", "mute"]) if (k in b) a[k] = b[k];
    for (const [k, kind, shown] of [["output", "playback", "device"], ["input", "recording", "recording"]]) if (k in b) {
      const d = DEVICES.find(x => b[k] ? x.id === b[k] : x.kind === kind && x.default);
      a[k] = b[k]; if (k === "output") { a.device = d.name; a.channel = d.channel; } else if (a.recording) a[shown] = d.name;
      a.rule = { ...(a.rule || {}), [k]: b[k] }; if (!b[k]) delete a.rule[k]; if (!Object.keys(a.rule).length) a.rule = null;
    }
  }

  /* sounds that are "playing" */
  const voiceRow = v => ({ voice_id: v.id, sound_id: v.sound, pos: Number(((now() - v.start) % (v.loop ? v.length : 1e9)).toFixed(2)), loop: v.loop, fading: v.fading, gain_db: v.gain });
  function startSound(sid, from = 0) {
    const m = CONTENT.sounds.find(x => x.id === sid);
    if (!m) return null;
    if (m.retrigger === "restart") stopVoices(v => v.sound === sid, 0);
    voices.push({ id: vid, sound: sid, start: now() - from, length: m.duration, loop: !!m.loop, fading: false, gain: m.gain_db || 0 });
    event("sound", m.name); pushState();
    return vid++;
  }
  function stopVoices(which, fade) {
    for (const v of voices.filter(which)) {
      const m = CONTENT.sounds.find(x => x.id === v.sound), ms = fade ?? (m && m.fade_out_ms) ?? 0;
      v.fading = true; v.ends = now() + ms / 1000;
    }
    sweep(); pushState();
  }
  function sweep() {
    const before = voices.length;
    for (let i = voices.length - 1; i >= 0; i--) { const v = voices[i]; if ((v.ends && now() >= v.ends) || (!v.loop && now() - v.start >= v.length)) voices.splice(i, 1); }
    if (voices.length !== before) pushState();
  }
  function setVoice(pid) {
    const p = CONTENT.presets.find(x => x.id === pid);
    S.bypass = !p; S.active_preset = p ? pid : null;
    if (p) S.recent = [pid, ...S.recent.filter(x => x !== pid)].slice(0, 8);
    event("voice", p ? p.name : "No filter"); pushState();
  }
  const wave = (n, k) => { const t = now(); return clamp(.5 + .3 * Math.sin(t * n + k) + .25 * Math.sin(t * n * 2.7 + k * 3) + .15 * (Math.random() - .5), 0, 1); };
  function meterFrame() {
    const talk = wave(1.3, 0) > .45 ? .16 * wave(9, 1) : .003, one = r => ({ rms: r, peak: Math.min(1, r * 2.1), clip: false }), g = S.settings.gate;
    const level = 20 * Math.log10(Math.max(talk, 1e-4)), open = !g.enabled || level > g.threshold_db, out = open ? talk : .0002;
    return { t: "meters", input: one(talk), broadcast: one(S.bypass ? out : out * 1.2), gate: { enabled: g.enabled, open, gain_db: open ? 0 : -80, level_db: Number(level.toFixed(1)), threshold_db: g.threshold_db },
      music: { ...S.music_tap, duck_db: play.playing && S.settings.music.duck_enabled && level > S.settings.music.duck_threshold_db ? S.settings.music.duck_db : 0 },
      voices: voices.map(voiceRow), health: { underruns: 0, overflows: 0, corrections: 0 } };
  }
  setInterval(() => { sweep(); if (wants.meters && !document.hidden) send(meterFrame()); }, 60);
  setInterval(() => {
    for (const a of APPS) a.peak = a.active && !a.mute && !(a.exe === "hellrider-music" && !play.playing) && a.volume !== null ? Number((a.loud * wave(3, a.pid) * a.volume / 100).toFixed(3)) : 0;
    if (wants.mixer && !document.hidden) pushMixer();
  }, 160);
  setInterval(() => {
    const s = song(play.queue[play.at]);
    if (play.playing && s && position() >= s.duration) { if (play.repeat === 2) setPosition(0); else step(1); pushMusic(); }
  }, 500);
  setInterval(() => { pushMusic(); pushState(); }, 3000);

  /* music */
  function step(by) {
    const n = play.queue.length; if (!n) return;
    const to = play.at + by;
    if (to >= n && !play.repeat) { play.playing = false; play.at = 0; } else play.at = (to + n) % n;
    setPosition(0); heard();
  }
  function heard() { const id = play.queue[play.at], i = recent.indexOf(id); if (i >= 0) recent.splice(i, 1); if (id) recent.unshift(id); }
  function setQueue(ids, first = 0) { play.queue = ids.slice(); play.at = clamp(first, 0, ids.length - 1); play.playing = true; setPosition(0); heard(); }
  const mixOf = id => [id, ...SONGS.map(s => s.id).filter(x => x !== id).sort((a, b) => (a + id < b + id ? 1 : -1))];
  const bare = id => String(id || "").replace(/^VL/, "").replace(/^RDAMPL/, "");
  function songsOf(b) {
    if (b.videoId && !b.playlistId) return b.radio ? mixOf(b.videoId) : [b.videoId];
    const pl = PLAYLISTS.find(p => p.id === bare(b.playlistId));
    if (pl) return pl.songs.map(i => SONGS[i].id);
    const album = b.browseId || b.playlistId || "";
    return SONGS.filter(s => slug(s.album) === album || slug(s.artist) === album).map(s => s.id);
  }
  const slug = t => "sample-" + t.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  const asSong = s => ({ type: "song", title: s.title, thumb: s.thumb, videoId: s.id, playlistId: null, browseId: null, subtitle: `${s.artist} · ${s.album}`, duration: time(s.duration) });
  const asAlbum = s => ({ type: "album", title: s.album, thumb: s.thumb, videoId: null, playlistId: slug(s.album), browseId: slug(s.album), subtitle: `${s.artist} · 2026`, duration: null });
  const asArtist = s => ({ type: "artist", title: s.artist, thumb: cover(s.artist), videoId: null, playlistId: null, browseId: slug(s.artist), subtitle: "artist", duration: null });
  const asList = p => ({ type: "playlist", title: p.title, thumb: p.thumb, videoId: null, playlistId: p.id, browseId: "VL" + p.id, subtitle: `${p.songs.length} songs`, duration: null });
  const once = (list, key) => list.filter((x, i) => list.findIndex(y => y[key] === x[key]) === i);
  const PLAYER = {
    playPause: () => { setPosition(position()); play.playing = !play.playing; }, play: () => { setPosition(position()); play.playing = true; }, pause: () => { setPosition(position()); play.playing = false; },
    next: () => step(1), previous: () => { if (position() > 5) setPosition(0); else step(-1); }, seekTo: v => setPosition(Number(v) || 0),
    setVolume: v => setPlayerLevel(v), toggleMute: () => muteMusic(), mute: () => muteMusic(true), unmute: () => muteMusic(false), repeatMode: v => { play.repeat = Number(v) || 0; },
    playQueueIndex: i => { play.at = clamp(Number(i) || 0, 0, play.queue.length - 1); play.playing = true; setPosition(0); heard(); },
    shuffle: () => { const [on] = play.queue.splice(play.at, 1); play.queue = [on, ...play.queue.map(x => [Math.random(), x]).sort((a, b) => a[0] - b[0]).map(x => x[1])]; play.at = 0; },
  };

  /* GoXLR */
  const GOXLR = {
    volume: b => setChannel(b.channel, b.value),
    mute: b => { const f = P.faders[b.fader]; f.muted = f.muted ? null : f.mute_function; pushMusic(); },
    mic_mute: () => { P.cough.muted = P.cough.muted ? null : P.cough.mute_function; },
    fader: b => { const f = P.faders[b.fader], other = faderOf(b.channel); if (other && other !== f) Object.assign(other, { channel: f.channel, volume: P.volumes[f.channel] }); Object.assign(f, { channel: b.channel, volume: P.volumes[b.channel] }); },
    mute_function: b => { P.faders[b.fader].mute_function = b.function; },
    cough: b => { if ("function" in b) P.cough.mute_function = b.function; if ("toggle" in b) P.cough.toggle = b.toggle; },
    route: b => { P.routing[b.input][b.output] = b.on; },
    mic: b => { P.mic[b.name] = b.value; },
    eq: b => { for (const k of ["gain", "freq"]) if (k in b) P.mic.eq[b.band][k] = b[k]; },
    light: b => { P.lights[b.target][b.index ? "two" : "one"] = b.colour; },
    off_style: b => { P.lights[b.target].off = b.style; },
    fader_light: b => { for (const f of b.faders) for (const k of ["top", "bottom", "style"]) if (b[k]) P.faders[f][k] = b[k]; },
    animation: b => { for (const k of ["mode", "mod1", "mod2"]) if (k in b) P.animation[k] = b[k]; },
    option: b => { P.options[b.name] = b.value; },
    profile: b => { P.profile = b.name; }, mic_profile: b => { P.mic_profile = b.name; },
    save_as: b => { const l = b.kind === "profile" ? P.profiles : P.mic_profiles; if (!l.includes(b.name)) l.push(b.name); P[b.kind] = b.name; },
    revert: b => { if (b.kind === "profile") for (const k of ["faders", "volumes", "routing", "lights", "animation", "cough"]) P[k] = copy(factory[k]); else P.mic = copy(factory.mic); },
  };

  /* lists: order, delete, undo */
  function move(list, id, b) {
    const i = list.findIndex(x => x.id === id); if (i < 0) return { ok: false };
    const [it] = list.splice(i, 1), before = b.before ? list.findIndex(x => x.id === b.before) : -1;
    list.splice(before >= 0 ? before : b.delta ? clamp(i + b.delta, 0, list.length) : list.length, 0, it);
    changed(); return { ok: true };
  }
  function remove(list, id) {
    const i = list.findIndex(x => x.id === id); if (i < 0) return { ok: false, error: "unknown" };
    const [it] = list.splice(i, 1), token = "u" + Math.random().toString(36).slice(2);
    undo.set(token, () => { list.splice(i, 0, it); return it.name; });
    changed(); return { ok: true, undo: token };
  }
  const find = (list, id) => list.find(x => x.id === id);
  const freeId = (list, name) => { const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "item"; let id = base, n = 1; while (find(list, id)) id = `${base}-${++n}`; return id; };
  function merge(into, from) { for (const [k, v] of Object.entries(from)) if (v && typeof v === "object" && !Array.isArray(v) && into[k] && typeof into[k] === "object") merge(into[k], v); else into[k] = v; }

  /* phones: the pattern in the QR code is made up and leads nowhere */
  let phonePair = null, phoneList = [{ id: "p1", name: "Sample phone", added: Date.now() / 1000 - 8e5, seen: Date.now() / 1000 - 7200, blocked: false, here: false },
    { id: "p2", name: "Old tablet", added: Date.now() / 1000 - 9e6, seen: Date.now() / 1000 - 6e6, blocked: true, here: false }];
  const PHONE_QR = `<svg viewBox="-3 -3 31 31"><path fill="#fff" d="M-3-3h31v31h-31z"/><path fill="#000" d="${Array.from({ length: 625 }, (_, i) => (i * 7919 % 13 < 6 ? `M${i % 25} ${Math.floor(i / 25)}h1v1h-1z` : "")).join("")}"/></svg>`;

  /* ---------------------------------------------------------------- the answers */

  const ok = more => ({ ok: true, ...more }), sorry = error => ({ status: 409, ok: false, error });
  const NO = "That does nothing in the preview.";
  const E = copy(R.eq), eqNow = () => copy(E);
  const quiet = () => { note(NO); return ok(); };
  const ANSWERS = [
    ["GET /api/state", () => stateData()],
    ["GET /api/presets", () => ({ presets: CONTENT.presets, groups: [...new Set(CONTENT.presets.map(p => p.group_id))] })],
    ["GET /api/sounds", () => ({ sounds: CONTENT.sounds, categories: [...new Set(CONTENT.sounds.map(s => s.category).filter(Boolean))].sort() })],
    ["GET /api/scenes", () => ({ scenes: CONTENT.scenes })],

    ["POST /api/bypass", () => { setVoice(null); return ok(); }],
    ["POST /api/preset/:id/activate", id => { setVoice(id); return ok(); }],
    ["POST /api/preset/:id/deactivate", id => { if (S.active_preset === id) setVoice(null); return ok(); }],
    ["POST /api/morph", b => { S.morph = b.on; event("morph", b.on ? "MORPH on" : "MORPH off"); pushState(); return ok(); }],
    ["POST /api/preview", b => { S.preview.on = b.on; pushState(); return ok(); }],
    ["POST /api/audition", () => { note("Your test line would play in your headphones now."); return ok(); }],
    ["POST /api/sample/record", () => { S.sample.recording = true; pushState(); setTimeout(() => { S.sample.recording = false; pushState(); }, 3000); return ok(); }],
    ["POST /api/gate/learn", () => { S.gate_learning = true; pushState(); setTimeout(() => { S.gate_learning = false; S.settings.gate.threshold_db = -48; pushState(); note("Gate threshold set to -48 dB"); }, 3000); return ok(); }],
    ["POST /api/test-tone", () => ok()],

    ["POST /api/sound/:id/play", (id, b) => ok({ voice_id: startSound(id, b.start || 0) })],
    ["POST /api/sound/:id/stop", id => { stopVoices(v => v.sound === id); return ok(); }],
    ["POST /api/sounds/stop-all", () => { event("stop", "Stop all"); stopVoices(() => true, 0); return ok(); }],
    ["POST /api/voice/:id/stop", (id, b) => { stopVoices(v => v.id === Number(id), b.fade); return ok(); }],
    ["PUT /api/voice/:id", (id, b) => { const v = voices.find(x => x.id === Number(id)); if (v) { if ("gain_db" in b) v.gain = b.gain_db; if ("loop" in b) v.loop = b.loop; } return ok(); }],
    ["POST /api/scene/:id/trigger", id => {
      const sc = find(CONTENT.scenes, id); if (!sc) return sorry("unknown scene");
      setVoice(sc.preset); sc.sounds.forEach(s => startSound(s)); event("scene", sc.name);
      if (sc.playlist) { setQueue(songsOf({ playlistId: sc.playlist })); M.playlistId = sc.playlist; pushMusic(); }
      return ok();
    }],

    ["POST /api/presets", b => {
      const src = find(CONTENT.presets, b.from); if (!src) return sorry("unknown source preset");
      const id = freeId(CONTENT.presets, b.name);
      CONTENT.presets.push({ ...copy(src), id, name: b.name, custom: true, modified: false, favourite: false }); changed(); return ok({ id });
    }],
    ["POST /api/presets/group-rename", b => { for (const p of CONTENT.presets) if (p.group_id === b.from) p.group_id = p.group = b.to; changed(); return ok(); }],
    ["POST /api/presets/:id/move", (id, b) => move(CONTENT.presets, id, b)],
    ["POST /api/presets/:id/reset", id => { const i = CONTENT.presets.findIndex(p => p.id === id), was = R.presets.presets.find(p => p.id === id); if (was) CONTENT.presets[i] = { ...copy(was), favourite: CONTENT.presets[i].favourite }; changed(); return ok(); }],
    ["PUT /api/presets/:id", (id, b) => {
      const p = find(CONTENT.presets, id); if (!p) return sorry("unknown preset");
      const { params, commit, save, group, ...rest } = b;
      for (const x of params || []) { const q = p.nodes[x.node].params.find(y => y.name === x.name); if (q) q.value = x.value; p.modified = true; }
      if (group) p.group_id = p.group = group;
      if (save) p.modified = false;
      Object.assign(p, rest);
      if (!params && !("intensity" in b && !commit)) changed();
      return ok();
    }],
    ["DELETE /api/presets/:id", id => remove(CONTENT.presets, id)],
    ["POST /api/sounds", () => { note("The preview keeps no files."); return ok({ imported: [], errors: [] }); }],
    ["POST /api/sounds/category-rename", b => { let n = 0; for (const s of CONTENT.sounds) if (s.category === b.from) { s.category = b.to; n++; } changed(); return ok({ moved: n }); }],
    ["POST /api/sounds/:id/move", (id, b) => move(CONTENT.sounds, id, b)],
    ["PUT /api/sounds/:id", (id, b) => {
      const s = find(CONTENT.sounds, id); if (!s) return sorry("unknown sound");
      const { trim, retrim, ...rest } = b;
      if (retrim) { const was = R.sounds.sounds.find(x => x.id === id); if (was) Object.assign(s, { trim_start: was.trim_start, trim_end: was.trim_end, duration: was.duration }); }
      if (trim) Object.assign(s, { trim_start: trim[0], trim_end: trim[1], duration: Number((trim[1] - trim[0]).toFixed(2)) });
      Object.assign(s, rest); changed(); return ok({ sound: s });
    }],
    ["DELETE /api/sounds/:id", id => remove(CONTENT.sounds, id)],
    ["POST /api/scenes", b => { const sc = { ...copy(R.scenes.scenes[0]), color: "magenta", icon: "bolt", sounds: [], preset: null, ...b, id: freeId(CONTENT.scenes, b.name) }; CONTENT.scenes.push(sc); changed(); return ok({ scene: sc }); }],
    ["POST /api/scenes/:id/move", (id, b) => move(CONTENT.scenes, id, b)],
    ["PUT /api/scenes/:id", (id, b) => { const sc = find(CONTENT.scenes, id); if (!sc) return sorry("unknown scene"); Object.assign(sc, b); changed(); return ok({ scene: sc }); }],
    ["DELETE /api/scenes/:id", id => remove(CONTENT.scenes, id)],
    ["POST /api/undo/:token", t => { const back = undo.get(t); if (!back) return sorry("nothing to undo (expired)"); undo.delete(t); const restored = back(); changed(); return ok({ restored }); }],

    ["GET /api/hotkeys", () => ({ enabled: S.settings.hotkeys.enabled, bindings: S.settings.hotkeys.bindings.map(b => ({ ...b, error: "" })), apps: APPS.map(a => ({ exe: a.exe, name: a.name })) })],
    ["POST /api/hotkeys/listen", () => ok()],
    ["GET /api/settings", () => S.settings],
    ["PUT /api/settings", b => { merge(S.settings, b); if (b.discord && "enabled" in b.discord) bot.status = b.discord.enabled ? "online" : "off"; pushState(); pushMusic(); return ok({ restarting: false }); }],
    ["GET /api/devices", () => ({ capture: DEVICES.filter(d => d.kind === "recording").map(d => ({ name: d.name, max_input_channels: 2, max_output_channels: 0 })),
      playback: [...DEVICES.filter(d => d.kind === "playback").map(d => d.name), DEV.broadcast].map(name => ({ name, max_input_channels: 0, max_output_channels: 2 })), current: S.devices })],

    ["POST /api/music/cmd", b => { const f = PLAYER[b.command]; if (!f) { report.unknown.push("music " + b.command); return sorry("unknown command"); } f(b.data); pushMusic(); return ok(); }],
    ["GET /api/music", () => { const { bot, ...ytm } = musicData(); return { ytm, bot }; }],
    ["GET /api/music/recent", () => ({ recent: recent.map(song).map(s => ({ id: s.id, title: s.title, artist: s.artist, thumb: s.thumb })) })],
    ["GET /api/music/home", () => ({ listen_again: [1, 4, 6, 8, 10, 2].map(i => ({ type: "song", videoId: SONGS[i].id, title: SONGS[i].title, subtitle: SONGS[i].artist, thumb: SONGS[i].thumb })),
      mixes: once(SONGS, "artist").map(s => ({ type: "song", videoId: s.id, title: `${s.artist} mix`, subtitle: `from ${s.title}`, thumb: cover(s.artist), mix: true, song_title: s.title, artist: s.artist })) })],
    ["GET /api/music/search", (b, q) => {
      const kind = q.get("type"), words = q.get("q").toLowerCase();
      if (kind === "all") {
        const has = x => `${x.title} ${x.subtitle}`.toLowerCase().includes(words), some = l => { const hit = l.filter(has); return (hit.length ? hit : l).slice(0, 4); };
        return { results: [...some(SONGS.map(asSong)), ...some(once(SONGS.map(asAlbum), "title")), ...some(once(SONGS.map(asArtist), "title"))], error: "" };
      }
      const all = kind === "albums" ? once(SONGS.map(asAlbum), "title") : kind === "artists" ? once(SONGS.map(asArtist), "title") : kind === "playlists" ? PLAYLISTS.filter(p => p.id !== "LM").map(asList) : SONGS.map(asSong);
      const hit = all.filter(x => `${x.title} ${x.subtitle}`.toLowerCase().includes(words));
      return { results: hit.length ? hit : all, error: "" };                 // whatever you type, there is something to look at
    }],
    ["GET /api/music/about", (b, q) => { const s = song(q.get("id")); return s ? ok({ artists: [{ name: s.artist, id: slug(s.artist) }], album: { name: s.album, id: slug(s.album) } }) : sorry("no such song"); }],
    ["GET /api/music/open", (b, q) => {
      const id = q.get("id"), pl = PLAYLISTS.find(p => p.id === bare(id));
      if (pl) return ok({ title: pl.title, subtitle: pl.followed ? "Someone else" : "your playlist", thumb: pl.thumb, playlistId: pl.id, tracks: pl.songs.map(i => asSong(SONGS[i])), albums: [] });
      const mine = SONGS.filter(s => slug(s.album) === id || slug(s.artist) === id); if (!mine.length) return { ok: false, reason: "private" };
      const artist = q.get("type") === "artist";
      return ok({ title: artist ? mine[0].artist : mine[0].album, subtitle: artist ? "artist" : `${mine[0].artist} · 2026`, thumb: artist ? cover(mine[0].artist) : mine[0].thumb, playlistId: artist ? null : id, tracks: mine.map(asSong), albums: artist ? once(mine.map(asAlbum), "title") : [] });
    }],
    ["POST /api/music/play-item", b => { const ids = songsOf(b); if (!ids.length) return sorry("nothing to play"); setQueue(ids, b.playlistId && b.videoId ? Math.max(0, ids.indexOf(b.videoId)) : 0); M.playlistId = bare(b.playlistId) || null; pushMusic(); return ok(); }],
    ["POST /api/music/queue", b => {
      const plays = play.queue[play.at];
      if (b.op === "move") { const [id] = play.queue.splice(b.from, 1); play.queue.splice(b.to, 0, id); play.at = play.queue.indexOf(plays); }
      else if (b.op === "save") { PLAYLISTS.push({ id: freeId(PLAYLISTS, "PLsample-" + b.title), title: b.title, thumb: cover(b.title), songs: play.queue.map(id => SONGS.findIndex(s => s.id === id)) }); pushMusic(); return ok({ songs: play.queue.length }); }
      else if (b.op === "remove") { play.queue.splice(b.index, 1); if (b.index < play.at) play.at--; else if (b.index === play.at) { play.at = clamp(play.at, 0, Math.max(0, play.queue.length - 1)); setPosition(0); } }
      else play.queue.splice(b.op === "next" ? play.at + 1 : play.queue.length, 0, ...songsOf(b));
      pushMusic(); return ok();
    }],
    ["POST /api/music/like", b => { likes.set(b.videoId, b.like); const l = PLAYLISTS[0].songs, i = SONGS.findIndex(s => s.id === b.videoId); if (b.like && !l.includes(i)) l.unshift(i); else if (!b.like && l.includes(i)) l.splice(l.indexOf(i), 1); pushMusic(); return ok(); }],
    ["POST /api/music/liked", b => ({ liked: Object.fromEntries(b.ids.map(i => [i, !!likes.get(i)])) })],
    ["POST /api/music/playlist-add", b => { let p = find(PLAYLISTS, b.playlistId), made = null; if (!p) { made = freeId(PLAYLISTS, "PLsample-" + b.title); p = { id: made, title: b.title, thumb: cover(b.title), songs: [] }; PLAYLISTS.push(p); } p.songs.push(SONGS.findIndex(s => s.id === b.videoId)); pushMusic(); return ok({ created: made }); }],
    ["POST /api/music/playlists/follow", () => { const title = "A followed playlist", id = freeId(PLAYLISTS, "PLsample-followed"); PLAYLISTS.push({ id, title, thumb: cover(title), followed: true, songs: [1, 4, 9] }); pushMusic(); return ok({ added: [title], have: [], failed: [], left: 0 }); }],
    ["POST /api/music/playlists/pin", b => { const i = PLAYLISTS.findIndex(p => p.id === bare(b.playlistId)); if (i >= 0) PLAYLISTS[i].pinned = !!b.on; pushMusic(); return ok(); }],
    ["POST /api/music/playlists/unfollow", b => { const i = PLAYLISTS.findIndex(p => p.id === bare(b.playlistId)); if (i >= 0) PLAYLISTS.splice(i, 1); pushMusic(); return ok(); }],
    ["POST /api/music/playlists/refresh", () => ok()],
    ["POST /api/music/library/connect", () => { M.signed_in = M.library.signed_in = M.account.connected = true; pushMusic(); return ok(); }],
    ["POST /api/music/library/disconnect", () => { M.signed_in = M.library.signed_in = false; M.account = { connected: false }; pushMusic(); return ok(); }],
    ["POST /api/music/player/check", () => ok({ parts: { "The player": true, "The queue": true, "The sound device": true, "Sign-in": M.signed_in } })],
    ["POST /api/music/player/show", quiet],
    ["POST /api/music/player/restart", () => ok()],

    ["GET /trigger/bot/join", () => { bot.status = "joined"; bot.joinedId = S.settings.discord.channel_id || "c1"; pushMusic(); return "OK"; }],
    ["GET /trigger/bot/leave", () => { bot.status = "online"; pushMusic(); return "OK"; }],
    ["POST /api/discord/join", b => { bot.status = "joined"; bot.joinedId = b.channel_id; pushMusic(); return ok(); }],
    ["POST /api/discord/leave", () => { bot.status = "online"; pushMusic(); return ok(); }],
    ["POST /api/discord/restart", quiet],

    ["PUT /api/mixer/app", b => {
      const a = APPS.find(x => x.exe === b.exe); if (!a) return ok();
      if (b.group) { a.group = b.group; APPS.push(...APPS.splice(APPS.indexOf(a), 1)); }
      setApp(a, b); pushMixer(); return ok();
    }],
    ["PUT /api/mixer/group", b => {
      const mine = APPS.filter(a => a.group === b.group && a.volume != null && a.running !== false), top = Math.max(1, ...mine.map(a => a.volume));
      for (const a of mine) setApp(a, { ...("volume" in b ? { volume: Math.round(b.volume * (a.volume || 1) / top) } : {}), ...("mute" in b ? { mute: b.mute } : {}) });
      pushMixer(); return ok();
    }],
    ["PUT /api/goxlr/level", b => { if ("volume" in b) setChannel(b.channel, Math.round(b.volume * 2.55)); const f = faderOf(b.channel); if ("muted" in b && f) f.muted = b.muted ? "All" : null; pushMusic(); pushPanel(); return ok(); }],
    ["PUT /api/mixer/session", b => {
      const a = APPS.find(x => x.pid === b.pid); if (!a) return ok();
      setApp(a, b); pushMixer(); return ok();
    }],
    ["PUT /api/mixer/device", b => {
      const d = DEVICES.find(x => x.id === b.id); if (!d) return sorry("unknown device");
      for (const k of ["volume", "mute"]) if (k in b) d[k] = b[k];
      for (const k of ["default", "comms"]) if (b[k]) DEVICES.filter(x => x.kind === d.kind).forEach(x => { x[k] = x === d; });
      pushMixer(); return ok();
    }],
    ["GET /api/eq", eqNow],
    ["PUT /api/eq", b => { if ("listen" in b) return eqNow(); if (b.preset) E.preset = b.preset; if ("on" in b) E.on = b.on; return eqNow(); }],
    ["POST /api/eq/preset", b => { if (!String(b.name || "").trim()) return sorry("give it a name"); if (E.presets.some(p => p.name.toLowerCase() === b.name.trim().toLowerCase())) return sorry(`there is already a preset called ${b.name.trim()}`);
      const p = { id: "own-" + (E.n = (E.n || 0) + 1), name: b.name.trim(), gains: b.gains, own: true }; E.presets.push(p); E.preset = p.id; E.on = true; return eqNow(); }],
    ["PUT /api/eq/preset/:id", (id, b) => { Object.assign(E.presets.find(p => p.id === id && p.own) || {}, b); return eqNow(); }],
    ["DELETE /api/eq/preset/:id", id => { E.presets = E.presets.filter(p => p.id !== id || !p.own); if (E.preset === id) { E.preset = E.presets[0].id; E.on = false; } return eqNow(); }],
    ["PUT /api/output", b => { if ("mute" in b) b.volume = b.mute ? 0 : 60; setChannel("Headphones", Math.round(b.volume * 2.55)); pushPanel(); return ok(); }],
    ["PUT /api/mixer/rule", b => { for (const a of APPS) if (a.exe === b.exe) a.rule = b.remove ? null : { ...(a.rule || {}), ...(b.volume != null ? { volume: b.volume } : {}), ...(b.mute != null ? { mute: b.mute } : {}) }; pushMixer(); return ok({ rules: mixerData().rules }); }],

    ["GET /api/goxlr/ui", () => R.goxlr_ui],
    ["GET /api/goxlr/panel", () => P],
    ["GET /api/goxlr/mic-level", () => ({ db: P.cough.muted ? -72 : Math.round(-60 + 48 * wave(4, 2)) })],
    ["POST /api/goxlr/do", b => { const f = GOXLR[b.do]; if (!f) { report.unknown.push("goxlr " + b.do); return sorry("unknown command"); } f(b); pushPanel(); return ok(); }],

    ["GET /api/routines", () => routines],
    ["GET /api/programs", () => ({ programs })],
    ["GET /api/hue", hueNow],
    ["GET /api/hue/things", () => hue.paired ? { ok: true, paired: true, ...HUE } : { ok: false, paired: false, rooms: [], lamps: [] }],
    ["POST /api/hue/pair", b => { if (!/^[\d.]{7,15}$/.test(b.address || "")) return sorry("That is not an IP address, like 192.168.1.20. The Hue app shows it at the bridge's settings"); hueUntil = Date.now() + 60000; hue = { paired: false, address: b.address, pairing: { state: "press", why: "", left: 60 } }; return ok(hue); }],
    ["POST /api/hue/cancel", () => { hue = { ...hue, pairing: null }; return ok(hue); }],
    ["PUT /api/hue", b => { hue = { ...hue, address: b.address }; return ok(hue); }],
    ["DELETE /api/hue", () => { hue = { paired: false, address: "", pairing: null }; return ok(hue); }],
    ["POST /api/programs", () => { const n = programs.length + 1; programs = [...programs, { id: "g" + Date.now(), name: `Sample program ${n}`, path: `C:\\Sample\\Program ${n}.exe`, there: true }]; return ok({ added: `Sample program ${n}`, programs }); }],
    ["DELETE /api/programs/:id", id => { programs = programs.filter(p => p.id !== id); return ok({ programs }); }],
    ["PUT /api/routines", b => { Object.assign(routines, b); return ok(); }],
    ["POST /api/routines/run", b => {
      const lines = String(b.text ?? routines[b.name]).split("\n").map((x, n) => ({ n, line: stepWords(x).words.join(" ") })).filter(x => x.line), r = S.routine = { running: true, name: b.name, steps: [] };
      const next = () => { const last = r.steps[r.steps.length - 1]; if (last) { last.status = last.line.startsWith("sound Old door") ? "failed" : "ok"; last.detail = last.status === "ok" ? "" : "no sound called 'Old door'"; } if (lines.length) { r.steps.push({ ...lines.shift(), status: "running", detail: "" }); setTimeout(next, 350); } else r.running = false; pushState(); };
      next(); return ok();
    }],

    ["GET /api/deck", () => ({ deck: true, installed: R.deck.version, version: R.deck.version })],
    ["POST /api/deck/install", quiet],
    ["GET /api/phones", () => ({ open: true, address: "192.0.2.10", port: 8788, error: "", pairing: phonePair && { ...phonePair, left: 110 }, phones: phoneList })],
    ["POST /api/phones/pair", () => { phonePair = { state: "scan", name: "", why: "", svg: PHONE_QR }; setTimeout(() => { if (phonePair) phonePair = { state: "code", name: "Android phone", why: "" }; }, 5000); return ok(); }],
    ["POST /api/phones/pair/cancel", () => { phonePair = null; return ok(); }],
    ["POST /api/phones/pair/code", b => { phoneList.push({ id: "p" + Date.now(), name: b.name, added: Date.now() / 1000, seen: Date.now() / 1000, blocked: false, here: true }); phonePair = { state: "done", name: b.name }; return ok(); }],
    ["PUT /api/phones/:id", (id, b) => { Object.assign(phoneList.find(x => x.id === id) || {}, b); return ok(); }],
    ["DELETE /api/phones/:id", id => { phoneList = phoneList.filter(x => x.id !== id); return ok(); }],
    ["GET /api/security", () => R.security],
    ["POST /api/security/new-keys", () => ok()],
    ["POST /api/security/close-firewall", () => ok()],
    ["POST /api/update/check", () => ok({ available: null })],
    ["POST /api/update/install", quiet],
    ["POST /api/update/seen", () => ok()],
    ["POST /api/restore", () => sorry("The preview keeps no files.")],
    ["POST /api/ticket", () => ok({ url: "#" })],
    ["POST /api/preview-page", () => { note("This is the preview."); return ok(); }],
    ["POST /api/launcher/start", quiet],
    ["POST /api/engine/restart", quiet],
    ["POST /api/app/restart", quiet],
    ["GET /api/session", () => ({ events })],
    ["GET /api/logs/tail", () => ({ lines: ["20:15:02 INFO    engine started: block=256 status=running", "20:15:03 INFO    GoXLR connected (sample)", "20:15:06 INFO    bot joined Living room (sample)"] })],
  ].map(([where, answer]) => {
    const [method, path] = where.split(" ");
    return { method, path: new RegExp("^" + path.replace(/:\w+/g, "([^/]+)") + "$"), answer, where };
  });
  report.answers = ANSWERS.map(a => a.where);

  window.fetch = async (path, opt = {}) => {
    const [where, query = ""] = String(path).split("?"), method = opt.method || "GET";
    const body = typeof opt.body === "string" ? JSON.parse(opt.body) : {};
    let r = { status: 404, ok: false, error: "The preview has no answer to that." };
    const a = ANSWERS.find(x => x.method === method && x.path.test(where));
    if (a) { const ids = where.match(a.path).slice(1).map(decodeURIComponent); report.calls.push(a.where); r = a.answer(...ids, body, new URLSearchParams(query)); } else report.unknown.push(`${method} ${where}`);
    const text = typeof r === "string" ? r : JSON.stringify(r), status = (r && typeof r.status === "number" && r.status) || 200;
    return { ok: status < 400, status, json: async () => JSON.parse(text), text: async () => text };
  };

  window.WebSocket = class {
    constructor() { this.readyState = 0; setTimeout(() => { this.readyState = 1; sockets.push(this); if (this.onopen) this.onopen(); pushState(); pushMusic(); }, 0); }
    take(m) { if (this.readyState === 1 && this.onmessage) this.onmessage({ data: JSON.stringify(m) }); }
    send(text) { const m = JSON.parse(text); Object.assign(wants, m); if (m.mixer) pushMixer(); }
    close() { this.readyState = 3; sockets = sockets.filter(s => s !== this); if (this.onclose) this.onclose(); }
  };
  Object.assign(window.WebSocket, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
})();
