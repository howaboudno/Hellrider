/* The plugin's own settings: the Discord application id, its secret and the
 * tokens Discord hands back.
 *
 * Kept OUTSIDE the plugin folder on purpose - installing a new version of
 * the plugin replaces that folder wholesale, and nobody wants to allow
 * Hellrider in Discord again after every update. UlanziDeck's own global
 * settings would be the other way to do it, but a file is one less thing
 * that has to behave.
 *
 * The secret and the tokens are encrypted by Windows for this account
 * (dpapi.js), so a copy of the file is worthless elsewhere. A file from
 * before 1.2 is encrypted when it is first read. Deck keys are per-key
 * settings and belong to UlanziDeck; only what is shared by every key
 * lives here.
 */

import fs from "fs";
import os from "os";
import path from "path";

import * as dpapi from "./dpapi.js";

/* HELLRIDER_DISCORD_HOME moves the whole lot elsewhere, which is how the
 * tests drive the plugin without touching the real settings. */
export const HOME = process.env.HELLRIDER_DISCORD_HOME
  || path.join(process.env.APPDATA || os.homedir(), "Hellrider Discord");
export const FILE = path.join(HOME, "settings.json");

const KEYS = ["clientId", "clientSecret", "accessToken", "refreshToken", "redirectUri"];
const SECRET = ["clientSecret", "accessToken", "refreshToken"];

export class Store {
  constructor(file, box) {
    this.file = file || FILE;
    this.box = box || dpapi;
    this.data = {};
    this.sealed = "";            // what the file holds and nobody here could read
    try {
      const raw = JSON.parse(fs.readFileSync(this.file, "utf8"));
      for (const k of KEYS) if (typeof raw[k] === "string") this.data[k] = raw[k];
      const plain = SECRET.some(k => this.data[k]);
      if (typeof raw.sealed === "string" && raw.sealed && !plain) {
        const text = this.box.unseal(raw.sealed);
        if (text === null) this.sealed = raw.sealed;
        else {
          const got = JSON.parse(text);
          for (const k of SECRET) if (typeof got[k] === "string") this.data[k] = got[k];
        }
      } else if (plain) this.save();
    } catch (e) {
      /* first run, or somebody edited it into nonsense: start clean */
    }
  }

  get(key) {
    return this.data[key] || "";
  }

  /* Only the keys that are actually given; "" removes one. */
  set(patch) {
    let moved = false;
    for (const k of KEYS) {
      if (!(k in patch)) continue;
      const v = typeof patch[k] === "string" ? patch[k].trim() : "";
      if ((this.data[k] || "") === v) continue;
      if (v) this.data[k] = v;
      else delete this.data[k];
      moved = true;
    }
    if (moved) this.save();
    return moved;
  }

  save() {
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const out = {}, secret = {};
    for (const k of KEYS) if (this.data[k]) (SECRET.includes(k) ? secret : out)[k] = this.data[k];
    if (Object.keys(secret).length) {
      const sealed = this.box.seal(JSON.stringify(secret));
      if (sealed) out.sealed = sealed;
      else Object.assign(out, secret);     // Windows would not: better readable than lost, and the next start tries again
      this.sealed = "";
    } else if (this.sealed) out.sealed = this.sealed;
    const tmp = `${this.file}.new`;
    fs.writeFileSync(tmp, JSON.stringify(out, null, 2), "utf8");
    fs.renameSync(tmp, this.file);         // never a half-written settings file
  }
}
