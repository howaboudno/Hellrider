/* Runs inside a music.youtube.com page that Hellrider opened (HellriderWindow.cs,
   --library), signed in as the user. Asks YouTube Music for the library's
   playlists the way its own Library page does, and hands them to the window:
   {signedIn: false, signIn} | {signedIn: true, playlists: [{id, title, by, thumb, owned}]}
   | {error}. The sign-in itself never leaves this page. */
(async () => {
  if (window.__hellrider) return;
  window.__hellrider = true;
  const tell = o => window.chrome.webview.postMessage(JSON.stringify(o));
  const PAGES = 40;
  try {
    const cfg = k => window.ytcfg && window.ytcfg.get ? window.ytcfg.get(k) : undefined;
    for (let i = 0; i < 100 && !cfg("INNERTUBE_CONTEXT"); i++) await new Promise(r => setTimeout(r, 100));
    if (!cfg("INNERTUBE_CONTEXT")) throw new Error("the page did not load");
    if (!cfg("LOGGED_IN")) return tell({ signedIn: false, signIn: cfg("SIGNIN_URL") || "" });

    const cookie = name => { const m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)")); return m && m[1]; };
    const key = cookie("SAPISID") || cookie("__Secure-3PAPISID");
    if (!key) return tell({ signedIn: false, signIn: cfg("SIGNIN_URL") || "" });
    const ask = async (body, query) => {
      const t = Math.floor(Date.now() / 1000);
      const sum = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(`${t} ${key} ${location.origin}`));
      const hash = [...new Uint8Array(sum)].map(b => b.toString(16).padStart(2, "0")).join("");
      const headers = { "Content-Type": "application/json", "X-Origin": location.origin,
                        "X-Goog-AuthUser": String(cfg("SESSION_INDEX") || 0), Authorization: `SAPISIDHASH ${t}_${hash}` };
      if (cfg("DELEGATED_SESSION_ID")) headers["X-Goog-PageId"] = cfg("DELEGATED_SESSION_ID");
      const r = await fetch("/youtubei/v1/browse?prettyPrint=false" + (query || ""), {
        method: "POST", credentials: "include", headers, body: JSON.stringify({ context: cfg("INNERTUBE_CONTEXT"), ...body }) });
      if (!r.ok) throw new Error("YouTube Music answered " + r.status);
      return r.json();
    };

    const text = t => ((t && t.runs) || []).map(r => r.text).join("");
    const found = new Map();
    /* every playlist tile in an answer, and the ticket for its next page */
    const walk = (o, out) => {
      if (Array.isArray(o)) { for (const x of o) walk(x, out); return; }
      if (!o || typeof o !== "object") return;
      const it = o.musicTwoRowItemRenderer;
      if (it) {
        const ep = it.navigationEndpoint || (((it.title || {}).runs || [{}])[0] || {}).navigationEndpoint || {};
        const page = String((ep.browseEndpoint || {}).browseId || "");
        if (!page.startsWith("VL")) return;                       // "New playlist"
        const id = page.slice(2), menu = (((it.menu || {}).menuRenderer || {}).items || []);
        const owned = menu.some(m => { const e = (m.menuNavigationItemRenderer || {}).navigationEndpoint || {}; return (e.playlistEditorEndpoint || {}).playlistId === id; });
        const thumbs = ((((it.thumbnailRenderer || {}).musicThumbnailRenderer || {}).thumbnail || {}).thumbnails) || [];
        found.set(id, { id, title: text(it.title), by: text(it.subtitle), thumb: (thumbs[0] || {}).url || null, owned });
        return;
      }
      if (o.nextContinuationData) out.old = o.nextContinuationData.continuation;
      if (o.continuationCommand) out.token = o.continuationCommand.token;
      for (const k in o) walk(o[k], out);
    };
    let next = {};
    const first = await ask({ browseId: "FEmusic_liked_playlists" });
    if (!first.contents) throw new Error("YouTube Music sent something unexpected");
    walk(first.contents, next);
    for (let n = 0; n < PAGES && (next.old || next.token); n++) {
      const had = found.size, now = next;
      const more = now.old ? await ask({}, `&ctoken=${encodeURIComponent(now.old)}&continuation=${encodeURIComponent(now.old)}&type=next`)
                           : await ask({ continuation: now.token });
      next = {};
      walk(more, next);
      if (found.size === had) break;
    }
    tell({ signedIn: true, playlists: [...found.values()] });
  } catch (e) {
    tell({ error: String((e && e.message) || e) });
  }
})();
