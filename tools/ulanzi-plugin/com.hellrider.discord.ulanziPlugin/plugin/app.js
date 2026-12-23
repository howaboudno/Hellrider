/* Hellrider Discord: five keys for the Discord window on this PC.
 *
 *   Mute me            your microphone        lit while you are muted
 *   Deafen me          your ears              lit while you are deafened
 *   Camera             your camera in a call  lit while it is on
 *   Leave voice        drop out of a channel
 *   Join channel       connect to one         lit while you are in it
 *
 * Standalone: UlanziDeck runs this as a Node module, so it opens Discord's
 * own pipe itself. Nothing else has to be installed or running - no helper
 * app, no server, no Hellrider.
 *
 * All five need one click in Discord first (any key's settings page has
 * the fields and the button); Discord refuses them to a program until then.
 * See README.md.
 *
 * The keys are lit by what Discord says it is doing, not by what the key
 * last did - press mute in Discord itself and the key lights too, which is
 * the whole reason a toggle key can be trusted. A change made from here
 * lasts while UlanziDeck is running; Discord undoes it when we go away.
 */

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

import { Deck, decodeContext } from "./deck.js";
import { Discord } from "./rpc.js";
import { HOME, Store } from "./store.js";

const UUID = "com.hellrider.discord.deck";
const A = {};
for (const tail of ["mute", "deafen", "video", "leave", "join"]) A[tail] = `${UUID}.${tail}`;

const LOG = path.join(HOME, "plugin.log");
const LOG_MAX = 256 * 1024;                  // a log nobody reads must not grow forever

function log(line) {
  const stamp = new Date().toISOString().replace("T", " ").slice(0, 19);
  try {
    fs.mkdirSync(HOME, { recursive: true });
    if (fs.existsSync(LOG) && fs.statSync(LOG).size > LOG_MAX) {
      fs.renameSync(LOG, `${LOG}.1`);
    }
    fs.appendFileSync(LOG, `${stamp}  ${line}\n`, "utf8");
  } catch (e) {
    /* a plugin that cannot write its log still has a job to do */
  }
}

process.on("uncaughtException", e => log(`crash: ${e && e.stack || e}`));
process.on("unhandledRejection", e => log(`unhandled: ${e && e.stack || e}`));

const [address, port, language] = process.argv.slice(2);
log(`starting: node ${process.version}, deck at ${address || "127.0.0.1"}:${port || 3906}` +
    `, language ${language || "en"}`);

const store = new Store();
if (store.sealed) log("the saved Discord sign-in was encrypted by another Windows account or PC: fill in the secret again");
const discord = new Discord(store, log);
const deck = new Deck(UUID, { address, port, log });

const KEYS = new Map();          // context -> {uuid, param, drawn}
const PANELS = new Set();        // contexts of settings pages that are open

/* ---- the look: Hellrider's icons and colours ------------------------- */

/* Where Hellrider is on this PC, it writes the look chosen there into
 * look.json; without it the keys keep the manifest's own images. */
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let LOOK = "", pictures = {};

function readLook() {
  let look = "", found = {};
  try {
    look = String(JSON.parse(fs.readFileSync(path.join(ROOT, "look.json"), "utf8")).look);
    if (look === LOOK) return;
    if (/^[a-z]+-[a-z]+$/.test(look)) found = JSON.parse(fs.readFileSync(path.join(ROOT, "assets", "looks", `${look}.json`), "utf8")).pictures;
  } catch (e) {
    if (!LOOK) return;                       // no Hellrider here, or half a file: the next look will tell
    look = LOOK; found = pictures;
  }
  if (look === LOOK) return;
  LOOK = look; pictures = found;
  for (const k of KEYS.values()) k.drawn = null;
  drawAll();
}

/* ---- what each key shows --------------------------------------------- */

function look(k) {
  const p = k.param || {};
  switch (k.uuid) {
    case A.mute:
      return [discord.mute ? 1 : 0, ""];
    case A.deafen:
      return [discord.deaf ? 1 : 0, ""];
    case A.video:
      return [discord.video ? 1 : 0, ""];
    case A.join: {
      const here = discord.channel && p.channel && discord.channel.id === String(p.channel);
      return [here ? 1 : 0, ""];
    }
    default:
      return [0, ""];
  }
}

function draw(context) {
  const k = KEYS.get(context);
  if (!k) return;
  const [state, text] = look(k);
  const mark = `${state}|${text}`;
  if (k.drawn === mark) return;              // the deck keeps the image; only on a change
  k.drawn = mark;
  const name = k.uuid.split(".").pop();
  const picture = pictures[state ? `${name}_live` : name] || pictures[name];
  if (picture) deck.setPicture(context, picture, text);
  else deck.setStateIcon(context, state, text);
}

function drawAll() {
  for (const context of KEYS.keys()) draw(context);
  for (const context of PANELS) tell(context);
}

/* ---- what each key does ---------------------------------------------- */

function how(param, allowed) {
  const want = String((param || {}).how || "");
  return allowed.includes(want) ? want : allowed[0];
}

async function press(context) {
  const k = KEYS.get(context);
  if (!k) return;
  const p = k.param || {};
  try {
    switch (k.uuid) {
      case A.mute:
        return await discord.setMute(how(p, ["toggle", "on", "off"]));
      case A.deafen:
        return await discord.setDeaf(how(p, ["toggle", "on", "off"]));
      case A.video:
        return await discord.toggleVideo();
      case A.leave:
        return await discord.leave();
      case A.join:
        if (!p.channel) throw new Error("no channel picked in this key's settings");
        return await discord.join(p.channel, !!p.navigate);
      default:
        return null;
    }
  } catch (e) {
    log(`${k.uuid.split(".").pop()} key: ${e.message}`);
    deck.showAlert(context);
    return null;
  }
}

/* ---- the settings pages ---------------------------------------------- */

/* What the page shows: the link, the channels, and whether the one-time
 * sign-off has been done. The secret itself is never sent back out. */
function tell(context) {
  const s = discord.snapshot();
  deck.sendToPropertyInspector({
    state: {
      status: s.status, error: s.error, user: s.user, linked: s.linked,
      scopes: s.scopes, mute: s.mute, deaf: s.deaf, video: s.video,
      channel: s.channel, guilds: s.guilds,
      clientId: store.get("clientId"), hasSecret: !!store.get("clientSecret"),
      redirectUri: store.get("redirectUri") || "https://localhost/",
      logFile: LOG,
    },
  }, context);
}

async function fromPanel(jsn) {
  const context = jsn.context;
  const msg = jsn.payload || {};
  PANELS.add(context);

  if (msg.want === "state") return tell(context);

  if (msg.set) {
    const moved = store.set(msg.set);
    log(`settings changed from a key's page: ${Object.keys(msg.set).join(", ")}`);
    if (moved && "clientId" in msg.set) {       // a different application: start over
      discord.stop();
      discord.start();
    }
    return tell(context);
  }

  if (msg.allow) {
    try {
      const scopes = await discord.allow();
      log(`allowed in Discord: ${scopes.join(", ")}`);
    } catch (e) {
      log(`Discord would not allow us: ${e.message}`);
      discord.error = e.message;
      discord.emit("change");
    }
    return tell(context);
  }

  if (msg.refresh) {
    try {
      await discord.listChannels();
    } catch (e) {
      discord.error = e.message;
    }
    return tell(context);
  }
}

/* ---- deck events ----------------------------------------------------- */

function remember(jsn) {
  let k = KEYS.get(jsn.context);
  if (!k) {
    k = { uuid: jsn.uuid, param: {}, drawn: null };
    KEYS.set(jsn.context, k);
  }
  if (jsn.param) k.param = jsn.param;
  return k;
}

function resettle(jsn) {
  const k = remember(jsn);
  k.drawn = null;                 // the settings changed: what is on the key is stale
  draw(jsn.context);
}

deck.on("add", jsn => { remember(jsn); draw(jsn.context); });
deck.on("paramfromapp", resettle);
deck.on("paramfromplugin", resettle);
deck.on("setactive", jsn => { if (KEYS.has(jsn.context)) resettle(jsn); });
deck.on("run", jsn => { remember(jsn); press(jsn.context); });
deck.on("sendToPlugin", jsn => { fromPanel(jsn); });
deck.on("clear", jsn => {
  for (const row of jsn.param || []) {
    KEYS.delete(row.context);
    PANELS.delete(row.context);
  }
});
deck.on("ready", () => {
  for (const context of KEYS.keys()) KEYS.get(context).drawn = null;
  drawAll();
});

/* A key is a push, and a push that holds is still one push: the deck sends
 * keydown and keyup as well as run, and acting on all three would toggle
 * mute three times. Only `run` is acted on. */

discord.on("change", drawAll);

readLook();
setInterval(readLook, 2000).unref();
deck.connect();
discord.start();

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    log(`stopping on ${signal}`);
    discord.stop();
    deck.stop();
    process.exit(0);
  });
}
