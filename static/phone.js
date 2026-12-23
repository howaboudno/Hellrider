/* On a phone Hellrider's page comes from app/phones.py, which wants everything signed
   with the key from the QR code. On the PC this file does nothing. The page comes over
   plain http, where browsers have no crypto.subtle, hence the SHA-256 written out. */
const PHONE = document.documentElement.dataset.phone ? (() => {
  const K = [], H0 = [];
  for (let n = 2, c = 0; c < 64; n++) {
    let prime = true;
    for (let i = 2; i * i <= n; i++) if (n % i === 0) { prime = false; break; }
    if (!prime) continue;
    const part = x => ((x - Math.floor(x)) * 4294967296) | 0;
    if (c < 8) H0.push(part(Math.sqrt(n)));
    K.push(part(Math.cbrt(n))); c++;
  }
  const bytes = s => new TextEncoder().encode(s), hex = b => Array.from(b, x => x.toString(16).padStart(2, "0")).join("");
  const unhex = s => Uint8Array.from(s.match(/../g) || [], x => parseInt(x, 16));
  const join = (a, b) => { const o = new Uint8Array(a.length + b.length); o.set(a); o.set(b, a.length); return o; };
  function sha256(m) {
    const len = m.length, p = new Uint8Array((len + 72) >> 6 << 6), v = new DataView(p.buffer), h = H0.slice(), w = new Int32Array(64);
    p.set(m); p[len] = 128; v.setUint32(p.length - 8, Math.floor(len / 536870912)); v.setUint32(p.length - 4, len << 3);
    const r = (x, n) => (x >>> n) | (x << (32 - n));
    for (let o = 0; o < p.length; o += 64) {
      for (let i = 0; i < 64; i++) w[i] = i < 16 ? v.getInt32(o + i * 4)
        : (r(w[i - 2], 17) ^ r(w[i - 2], 19) ^ (w[i - 2] >>> 10)) + w[i - 7] + (r(w[i - 15], 7) ^ r(w[i - 15], 18) ^ (w[i - 15] >>> 3)) + w[i - 16];
      let [a, b, c, d, e, f, g, q] = h;
      for (let i = 0; i < 64; i++) {
        const t = (q + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
        const u = ((r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        q = g; g = f; f = e; e = (d + t) | 0; d = c; c = b; b = a; a = (t + u) | 0;
      }
      [a, b, c, d, e, f, g, q].forEach((x, i) => { h[i] = (h[i] + x) | 0; });
    }
    const out = new DataView(new ArrayBuffer(32)); h.forEach((x, i) => out.setInt32(i * 4, x));
    return new Uint8Array(out.buffer);
  }
  function mac(key, ...words) {
    const k = new Uint8Array(64); k.set(key.length > 64 ? sha256(key) : key);
    return hex(sha256(join(k.map(x => x ^ 0x5c), sha256(join(k.map(x => x ^ 0x36), bytes(words.join("|")))))));
  }
  const random = () => hex(crypto.getRandomValues(new Uint8Array(16)));

  const plain = window.fetch.bind(window), STORE = "hr.phone";
  let me = null, sid = "", n = 0, ready = null;
  try { me = JSON.parse(localStorage.getItem(STORE)); } catch { /* not paired, then */ }

  function show(title, text, code) {
    let box = document.querySelector("#pairing");
    if (!title) { if (box) box.remove(); return; }
    if (!box) { box = document.createElement("div"); box.id = "pairing"; document.body.appendChild(box); }
    box.textContent = "";
    const line = (tag, t, cls) => { const e = document.createElement(tag); e.textContent = t; if (cls) e.className = cls; box.appendChild(e); };
    line("h1", title); if (code) line("div", code, "pair-code"); line("p", text);
  }
  const post = async (path, body) => {
    const r = await plain(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return [r.status, await r.json().catch(() => ({}))];
  };
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const never = () => new Promise(() => {});

  async function pair(secret) {
    const ua = navigator.userAgent, nonce = random(), key = unhex(secret);
    const name = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android phone" : "Browser";
    const [st, r] = await post("/phone/pair", { nonce, name, mac: mac(key, "pair", nonce, name) });
    if (st !== 200) { show("Not connected", r.error || "Show a new QR code on the PC and scan it again."); return never(); }
    me = { id: r.id, key: mac(key, "key", nonce) };
    const code = String(parseInt(mac(key, "code", nonce).slice(0, 12), 16) % 1000000).padStart(6, "0");
    show("Type this code on your PC", "Hellrider asks for it next to the QR code. This phone then gets in by itself.", code.slice(0, 3) + " " + code.slice(3));
  }
  /* a number for this window, given only to a phone that has the key; and the answer is signed too */
  async function hello() {
    for (;;) {
      const r = random(); let st = 0, d = {};
      try { [st, d] = await post("/phone/hello", { id: me.id, r, mac: mac(bytes(me.key), "hello", me.id, r) }); } catch { /* the PC is off, or another network */ }
      if (st === 200 && d.mac === mac(bytes(me.key), "server", r, d.sid)) { sid = d.sid; n = 0; localStorage.setItem(STORE, JSON.stringify(me)); show(); return; }
      if (d.blocked) show("This phone is blocked", "You can let it in again on the PC: Settings > System > Phones.");
      else if (d.gone) { localStorage.removeItem(STORE); show("This phone is not paired", "On the PC, open Settings > System > Phones, choose Add a phone, and scan the QR code."); return never(); }
      await wait(d.wait ? 1000 : 4000);
    }
  }
  async function enter() {
    const m = /^#p=([0-9a-f]{40})$/.exec(location.hash);
    if (location.hash) history.replaceState(null, "", "/");
    if (m) await pair(m[1]);
    else if (!me) { show("This phone is not paired", "On the PC, open Settings > System > Phones, choose Add a phone, and scan the QR code."); return never(); }
    return hello();
  }
  const again = () => (ready = ready || hello().finally(() => { ready = null; }));
  const sign = (method, target, body) => { const i = ++n; return `${sid}.${i}.${mac(bytes(me.key), method, target, sid, String(i), hex(sha256(bytes(body))))}`; };

  window.fetch = async (path, opt = {}) => {
    const u = new URL(path, location.href), target = u.pathname + u.search;
    for (let turn = 0; ; turn++) {
      if (ready) await ready;
      const r = await plain(target, { ...opt, headers: { ...opt.headers, "X-Hellrider-Phone": sign(opt.method || "GET", target, opt.body || "") } });
      if (r.status !== 403 || turn || (await r.clone().json().catch(() => ({}))).who !== false) return r;
      await again();
    }
  };
  window.addEventListener("DOMContentLoaded", () => document.body.classList.add("on-phone"));
  ready = new Promise(done => window.addEventListener("DOMContentLoaded", done)).then(enter).finally(() => { ready = null; });
  return { address: () => ready || !sid ? null : `ws://${location.host}/ws?p=${sign("WS", "/ws", "")}`, again };
})() : null;
