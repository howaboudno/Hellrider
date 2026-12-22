/* The settings page shared by all five keys.
 *
 * Two kinds of setting live here and they must not be mixed up. The <form>
 * holds what belongs to THIS key (what it does, which channel) and
 * UlanziDeck saves it. The "Discord application" block below it is shared
 * by every key - it goes to the plugin, which keeps it in
 * %APPDATA%\Hellrider Discord\settings.json, so it survives a reinstall
 * and you only fill it in once.
 *
 * Everything the page knows about Discord comes from the plugin itself
 * (sendToPlugin -> sendToPropertyInspector): a settings page is a browser
 * tab and cannot open Discord's pipe.
 */

let FORM = null;
let SETTINGS = {};
let STATE = {};

// every key needs the sign-off: the block starts open until it is done,
// then folds away - once, so it never fights somebody opening it again
let LINK_FOLDED = false;

$UD.connect();

$UD.onConnected(() => {
  FORM = document.querySelector("#property-inspector");
  document.querySelector(".uspi-wrapper").classList.remove("hidden");
  FORM.addEventListener("input", Utils.debounce(saveKey, 250));
  wireLink();
  applyForm();
  ask();
  setInterval(ask, 2000);            // the link comes and goes; so does the state
});

/* ---- this key's own settings ---------------------------------------- */

function load(param) {
  SETTINGS = param || {};
  applyForm();
}

function applyForm() {
  if (!FORM) return;
  Utils.setFormValue(SETTINGS, FORM);
  fillChannels();
}

function saveKey() {
  SETTINGS = Utils.getFormValue(FORM);
  $UD.sendParamFromPlugin(SETTINGS);
}

$UD.onAdd(jsn => { if (jsn && jsn.param) load(jsn.param); });
$UD.onParamFromApp(jsn => { if (jsn && jsn.param) load(jsn.param); });

/* ---- what the plugin tells us --------------------------------------- */

function ask() {
  $UD.sendToPlugin({ want: "state" });
}

$UD.onSendToPropertyInspector(jsn => {
  const payload = (jsn && jsn.payload) || {};
  if (!payload.state) return;
  STATE = payload.state;
  render();
});

function text(sel, value) {
  const el = document.querySelector(sel);
  if (el) el.textContent = value;
}

function render() {
  const live = STATE.status === "on";
  const bits = [];
  if (live) {
    bits.push(STATE.user ? `Discord open as ${STATE.user}` : "Discord open");
    if (STATE.mute !== null) bits.push(STATE.mute ? "muted" : "not muted");
    if (STATE.deaf !== null) bits.push(STATE.deaf ? "deafened" : "hearing");
    if (STATE.video) bits.push("camera on");
    if (STATE.channel) bits.push(`in ${STATE.channel.name || "a voice channel"}`);
  } else {
    bits.push(STATE.error || "looking for Discord…");
  }
  const line = document.querySelector("#hr-status");
  if (line) {
    line.textContent = bits.join(" · ");
    line.style.color = live ? "#8a8f98" : "#e05252";
  }

  const idIn = document.querySelector("#hr-client-id");
  if (idIn && document.activeElement !== idIn && !idIn.value) idIn.value = STATE.clientId || "";
  const secIn = document.querySelector("#hr-client-secret");
  if (secIn) {
    secIn.placeholder = STATE.hasSecret
      ? "saved — paste a new one to replace" : "Client Secret";
  }

  const allow = document.querySelector("#hr-allow");
  if (allow) allow.textContent = STATE.linked ? "Allow again" : "Allow this plugin in Discord";

  text("#hr-link-state", STATE.linked
    ? `allowed: ${(STATE.scopes || []).join(", ") || "no scopes listed"}`
    : "not allowed yet — every key will flash red until you do");

  const block = document.querySelector("#hr-link");
  if (block && !LINK_FOLDED && STATE.status) {
    block.open = !STATE.linked;
    LINK_FOLDED = true;
  }

  const camera = (STATE.scopes || []).includes("rpc.video.write");
  const warn = document.querySelector("#hr-camera-note");
  if (warn) {
    warn.style.display = STATE.linked && !camera ? "block" : "none";
  }
  fillChannels();
}

/* ---- the channel picker (the join key) ------------------------------ */

function fillChannels() {
  const sel = document.querySelector("#hr-channel");
  if (!sel) return;
  const want = SETTINGS.channel || "";
  const rows = [];
  for (const g of STATE.guilds || []) {
    for (const c of g.channels) rows.push({ id: c.id, name: g.guild ? `${g.guild} / ${c.name}` : c.name });
  }
  const signature = rows.map(r => r.id).join(",") + "|" + want;
  if (sel.dataset.signature === signature) return;     // do not fight the user's cursor
  sel.dataset.signature = signature;
  sel.innerHTML = "";
  const none = document.createElement("option");
  none.value = "";
  none.textContent = rows.length ? "— pick one —"
    : (STATE.linked ? "Discord offered none" : "allow this plugin first");
  sel.appendChild(none);
  for (const r of rows) {
    const o = document.createElement("option");
    o.value = r.id;
    o.textContent = r.name;
    sel.appendChild(o);
  }
  // a channel saved earlier that is no longer listed stays visible rather
  // than silently becoming "none"
  if (want && !rows.some(r => r.id === want)) {
    const o = document.createElement("option");
    o.value = want;
    o.textContent = `${want} (not listed now)`;
    sel.appendChild(o);
  }
  sel.value = want;
}

/* ---- the shared Discord application block --------------------------- */

function wireLink() {
  const save = document.querySelector("#hr-save");
  if (save) {
    save.onclick = () => {
      const set = { clientId: (document.querySelector("#hr-client-id") || {}).value || "" };
      const secIn = document.querySelector("#hr-client-secret");
      if (secIn && secIn.value.trim()) set.clientSecret = secIn.value.trim();
      $UD.sendToPlugin({ set });
      if (secIn) secIn.value = "";
    };
  }
  const allow = document.querySelector("#hr-allow");
  if (allow) {
    allow.onclick = () => {
      allow.textContent = "Discord is asking you…";
      $UD.sendToPlugin({ allow: true });
    };
  }
  const refresh = document.querySelector("#hr-refresh");
  if (refresh) refresh.onclick = () => $UD.sendToPlugin({ refresh: true });

}
