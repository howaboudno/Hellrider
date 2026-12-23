/* Shared settings page for every Hellrider key.
 *
 * Each inspector.html sets HR_KIND to the thing it has to pick
 * ("preset", "sound", "scene", "playlist", or "" for the keys that need no target),
 * and this fills that dropdown from the running Hellrider so you choose a
 * voice by name instead of typing an id. The listing endpoints answer with
 * Access-Control-Allow-Origin, which is what lets this page read them.
 *
 * Every page also carries the "Key style" picker: plain icons or the D&D
 * set, for the whole deck at once. It is not a form field of the key - the
 * choice goes to UlanziDeck's global settings, and onto this key with a
 * time stamp, and the main service draws every key in the newest one.
 */

let FORM = null;
let SETTINGS = {};

function hrBase() {
  const host = (SETTINGS.host || "127.0.0.1").trim().replace(/^https?:\/\//, "").replace(/\/+$/, "");
  const port = String(SETTINGS.port || 8787).trim();
  return host.indexOf(":") > -1 ? `http://${host}` : `http://${host}:${port}`;
}

/* The key that lets this page read the lists (plugin/key.js, see app.js). */
function hrKeyed(url) {
  return new Promise(done => {
    const tag = document.createElement("script");
    tag.src = "../../plugin/key.js?" + Date.now();
    tag.onload = tag.onerror = () => {
      tag.remove();
      const at = new URL(url), key = ["127.0.0.1", "localhost"].includes(at.hostname) && (window.HELLRIDER_KEYS || {})[at.port];
      done(key ? url + "?k=" + encodeURIComponent(key) : url);
    };
    document.head.appendChild(tag);
  });
}

const SOURCES = {
  preset: { path: "/api/presets", list: j => j.presets },
  sound: { path: "/api/sounds", list: j => j.sounds },
  scene: { path: "/api/scenes", list: j => j.scenes },
  playlist: { path: "/api/music/playlists", list: j => j.playlists },
};

function status(text, bad) {
  const el = document.querySelector("#hr-status");
  if (!el) return;
  el.textContent = text || "";
  el.style.color = bad ? "#e05252" : "#8a8f98";
}

async function fillTargets() {
  if (!HR_KIND) return;
  const sel = document.querySelector("#hr-target");
  const src = SOURCES[HR_KIND];
  const want = SETTINGS[HR_KIND] || "";
  status("Looking for Hellrider\u2026");
  let rows;
  try {
    const res = await fetch(await hrKeyed(hrBase() + src.path), { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    rows = src.list(await res.json()) || [];
  } catch (e) {
    status("Hellrider is not answering at " + hrBase() + " \u2014 start it, then reopen this key.", true);
    return;
  }
  sel.innerHTML = "";
  const none = document.createElement("option");
  none.value = "";
  none.textContent = rows.length ? "\u2014 pick one \u2014" : "nothing to pick yet";
  sel.appendChild(none);
  rows.forEach(r => {
    const o = document.createElement("option");
    o.value = r.id;
    o.textContent = r.name || r.id;
    sel.appendChild(o);
  });
  // a target saved earlier that no longer exists stays visible rather than
  // silently becoming "none"
  if (want && !rows.some(r => r.id === want)) {
    const o = document.createElement("option");
    o.value = want;
    o.textContent = want + " (missing)";
    sel.appendChild(o);
  }
  sel.value = want;
  status(rows.length + " to choose from");
}

function save() {
  const keep = { theme: SETTINGS.theme, themeAt: SETTINGS.themeAt };   // not form fields
  SETTINGS = Utils.getFormValue(FORM);
  if (keep.theme) { SETTINGS.theme = keep.theme; SETTINGS.themeAt = keep.themeAt; }
  $UD.sendParamFromPlugin(SETTINGS);
}

/* ---- the look of the keys (all of them) ------------------------------ */

const LOOKS = [["generic", "Plain icons"], ["dnd", "D&D"]];
let GLOBAL_LOOK = null;

function lookNow() {
  const mine = SETTINGS.theme ? { theme: SETTINGS.theme, at: Number(SETTINGS.themeAt) || 0 } : null;
  const best = GLOBAL_LOOK && (!mine || GLOBAL_LOOK.at >= mine.at) ? GLOBAL_LOOK : mine;
  if (best) return best.theme;
  return typeof THEME_DEFAULT === "string" ? THEME_DEFAULT : "generic";
}

function addLookPicker() {
  if (document.querySelector("#hr-theme")) return;
  const item = document.createElement("div");
  item.className = "uspi-item";
  const label = document.createElement("div");
  label.className = "uspi-item-label";
  label.textContent = "Key style";
  const sel = document.createElement("select");
  sel.className = "uspi-item-value select";
  sel.id = "hr-theme";                       // no name: not one of this key's fields
  LOOKS.forEach(([v, text]) => {
    const o = document.createElement("option");
    o.value = v;
    o.textContent = text;
    sel.appendChild(o);
  });
  item.appendChild(label);
  item.appendChild(sel);
  const note = document.createElement("div");
  note.className = "hr-note";
  note.textContent = "Changes every Hellrider key on the deck, not just this one.";
  const wrapper = document.querySelector(".uspi-wrapper");
  wrapper.appendChild(item);
  wrapper.appendChild(note);
  sel.addEventListener("change", ev => {
    ev.stopPropagation();
    const at = Date.now();
    SETTINGS.theme = sel.value;
    SETTINGS.themeAt = at;
    GLOBAL_LOOK = { theme: sel.value, at: at };
    try { $UD.setGlobalSettings({ theme: sel.value, themeAt: at }); } catch (e) { /* older app */ }
    save();
  });
  showLook();
}

function showLook() {
  const sel = document.querySelector("#hr-theme");
  if (sel) sel.value = lookNow();
}

/* the installer's choice of default look lives with the main service */
(function loadDefaultLook() {
  const tag = document.createElement("script");
  tag.src = "../../plugin/themes.js";
  tag.onload = showLook;
  document.head.appendChild(tag);
})();

$UD.connect();

$UD.onConnected(() => {
  FORM = document.querySelector("#property-inspector");
  document.querySelector(".uspi-wrapper").classList.remove("hidden");
  FORM.addEventListener("input", Utils.debounce(() => {
    const before = hrBase();
    save();
    if (hrBase() !== before) fillTargets();
  }, 250));
  addLookPicker();
  applyToForm();
  try { $UD.getGlobalSettings(); } catch (e) { /* older app */ }
});

$UD.onDidReceiveGlobalSettings(jsn => {
  const g = (jsn && (jsn.settings || jsn.param)) || {};
  if (g.theme) GLOBAL_LOOK = { theme: g.theme, at: Number(g.themeAt) || 0 };
  showLook();
});

/* the saved settings can arrive before or after the socket is up, so both
 * paths only store them and whoever runs second draws the form */
function load(param) {
  SETTINGS = param || {};
  applyToForm();
}

function applyToForm() {
  if (!SETTINGS.host) SETTINGS.host = "127.0.0.1";
  if (!SETTINGS.port) SETTINGS.port = "8787";
  if (!FORM) return;
  Utils.setFormValue(SETTINGS, FORM);
  showLook();
  fillTargets();
}

$UD.onAdd(jsn => { if (jsn && jsn.param) load(jsn.param); });
$UD.onParamFromApp(jsn => { if (jsn && jsn.param) load(jsn.param); });
