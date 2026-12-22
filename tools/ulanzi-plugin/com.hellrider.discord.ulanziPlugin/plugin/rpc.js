/* Discord, straight from the deck.
 *
 * UlanziDeck runs a plugin whose CodePath is a .js file as a Node module
 * (its own Discord plugin does the same), which means this can open
 * \\.\pipe\discord-ipc-N itself: no helper app, no server, nothing else
 * running. Node does the I/O through libuv, so reading and writing at the
 * same time is fine here - unlike a synchronous handle, where a write waits
 * for the pending read and nothing ever answers.
 *
 * Everything here needs the connection AUTHENTICATEd - an application of
 * the user's own (id + secret) and one click in Discord. Until then the
 * commands answer 4006 "Not authenticated or invalid scope".
 *
 * Mute and deafen go through SET_VOICE_SETTINGS and are read back from
 * VOICE_SETTINGS_UPDATE, which is Discord's real state - press mute in
 * Discord itself and the key follows. Two things learned the hard way,
 * measured against the real client by reading GET_VOICE_SETTINGS before
 * and after:
 *
 *   - SET_VOICE_SETTINGS_2 / VOICE_SETTINGS_UPDATE_2 look like the same
 *     thing and work without authorising, but they are a flag Discord keeps
 *     for THIS application. Discord echoes the flag back faithfully and the
 *     microphone never moves. Do not go back to them.
 *   - A mute or deafen set over RPC lasts only while the connection that
 *     set it is open: when UlanziDeck quits, Discord puts it back. That is
 *     Discord's rule for remote control, not ours to change.
 */

import net from "net";
import https from "https";
import { EventEmitter } from "events";
import crypto from "crypto";

const OP_HANDSHAKE = 0, OP_FRAME = 1, OP_CLOSE = 2, OP_PING = 3, OP_PONG = 4;
const PIPES = 10;                 // discord-ipc-0 … discord-ipc-9
const RETRY_MS = 6000;            // Discord not running yet: look again
const ANSWER_MS = 6000;           // a command is answered in milliseconds
const JOIN_MS = 20000;            // joining a channel is a round trip
const ALLOW_MS = 180000;          // a person has to read the dialog and click
const VOICE_TYPES = [2, 13];      // guild voice, stage

// rpc.video.write is private to approved applications: asked for first,
// dropped when Discord refuses, so the other three still work.
const SCOPES = ["rpc", "rpc.voice.read", "rpc.voice.write", "rpc.video.write"];

export class RPCError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;             // 4006 = "authorise first"
  }
}

export class Discord extends EventEmitter {
  constructor(store, log) {
    super();
    this.store = store;           // where the application id and tokens live
    this.log = log || (() => {});
    this.status = "off";          // off | looking | on
    this.error = "";
    this.user = "";
    this.userId = "";
    this.linked = false;          // AUTHENTICATEd: the second tier
    this.scopes = [];
    this.mute = null;             // null: Discord has not said yet
    this.deaf = null;
    this.video = null;
    this.channel = null;          // {id, name} or null
    this.guilds = [];             // filled once authorised, for the join key
    this.sock = null;
    this.buf = Buffer.alloc(0);
    this.waiting = new Map();     // nonce -> {resolve, reject, timer}
    this.timer = null;
    this.stopped = false;
  }

  get clientId() {
    return (this.store.get("clientId") || "").trim();
  }

  /* ---- the pipe ----------------------------------------------------- */

  start() {
    this.stopped = false;
    this.open();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.timer);
    this.drop("stopped");
  }

  open() {
    clearTimeout(this.timer);
    if (this.stopped || this.sock) return;
    if (!this.clientId) {
      this.status = "off";
      this.error = "no Discord application id yet - put one in a key's settings";
      return this.emit("change");
    }
    this.try(0);
  }

  /* Discord numbers its pipes; whichever answers first is ours. */
  try(n) {
    if (this.stopped) return;
    if (n >= PIPES) {
      this.status = "looking";
      this.error = "Discord is not running";
      this.emit("change");
      this.later();
      return;
    }
    const sock = net.connect({ path: `\\\\.\\pipe\\discord-ipc-${n}` });
    sock.once("error", () => { sock.destroy(); this.try(n + 1); });
    sock.once("connect", () => {
      sock.removeAllListeners("error");
      this.adopt(sock);
    });
  }

  adopt(sock) {
    this.sock = sock;
    this.buf = Buffer.alloc(0);
    sock.on("data", chunk => this.feed(chunk));
    sock.on("error", e => this.drop(e.message || "pipe error"));
    sock.on("close", () => this.drop("Discord closed the connection"));
    this.write(OP_HANDSHAKE, { v: 1, client_id: this.clientId });
  }

  later() {
    if (this.stopped || this.timer) return;
    this.timer = setTimeout(() => { this.timer = null; this.open(); }, RETRY_MS);
  }

  drop(why) {
    const sock = this.sock;
    this.sock = null;
    if (sock) {
      sock.removeAllListeners();
      sock.destroy();
    }
    for (const [, box] of this.waiting) {
      clearTimeout(box.timer);
      box.reject(new RPCError("Discord is not connected"));
    }
    this.waiting.clear();
    if (this.status === "on") this.log(`lost Discord: ${why}`);
    this.status = this.stopped ? "off" : "looking";
    this.linked = false;
    this.mute = this.deaf = this.video = null;
    this.channel = null;
    this.error = this.stopped ? "" : why;
    this.emit("change");
    if (!this.stopped) this.later();
  }

  write(op, payload) {
    if (!this.sock) throw new RPCError("Discord is not connected");
    const body = Buffer.from(JSON.stringify(payload), "utf8");
    const head = Buffer.alloc(8);
    head.writeInt32LE(op, 0);
    head.writeInt32LE(body.length, 4);
    this.sock.write(Buffer.concat([head, body]));
  }

  /* A stream, not a sequence of frames: keep what is left over. */
  feed(chunk) {
    this.buf = Buffer.concat([this.buf, chunk]);
    for (;;) {
      if (this.buf.length < 8) return;
      const op = this.buf.readInt32LE(0);
      const len = this.buf.readInt32LE(4);
      if (this.buf.length < 8 + len) return;
      const raw = this.buf.subarray(8, 8 + len).toString("utf8");
      this.buf = this.buf.subarray(8 + len);
      let msg;
      try {
        msg = JSON.parse(raw || "{}");
      } catch (e) {
        this.log(`unreadable frame from Discord: ${raw.slice(0, 120)}`);
        continue;
      }
      this.frame(op, msg);
    }
  }

  frame(op, msg) {
    if (op === OP_PING) return this.write(OP_PONG, msg);
    if (op === OP_CLOSE) return this.drop(msg.message || "Discord closed the connection");
    const box = msg.nonce ? this.waiting.get(msg.nonce) : null;
    if (box) {
      this.waiting.delete(msg.nonce);
      clearTimeout(box.timer);
      const data = msg.data || {};
      if (msg.evt === "ERROR") box.reject(new RPCError(data.message || "Discord said no", data.code));
      else box.resolve(data);
      return;
    }
    if (msg.evt === "READY") return this.ready(msg.data || {});
    if (!msg.nonce) this.event(msg.evt, msg.data || {});
  }

  /* ---- what comes in ------------------------------------------------ */

  async ready(data) {
    const user = data.user || {};
    this.user = user.username || "";
    this.userId = String(user.id || "");
    this.status = "on";
    this.error = "";
    this.log(`Discord is open${this.user ? ` as ${this.user}` : ""}`);
    const token = this.store.get("accessToken");
    if (!token) this.error = "allow this plugin in Discord first (any key's settings)";
    this.emit("change");
    if (token) await this.authenticate();
  }

  event(evt, data) {
    if (evt === "VOICE_SETTINGS_UPDATE") {
      this.voice(data);
    } else if (evt === "VOICE_CHANNEL_SELECT") {
      const id = data.channel_id ? String(data.channel_id) : null;
      this.channel = id ? { id, name: this.nameOf(id) } : null;
      if (id) this.refreshChannel();
    } else if (evt === "VIDEO_STATE_UPDATE") {
      if (!data.user_id || String(data.user_id) === this.userId) this.video = !!data.active;
    } else {
      return;
    }
    this.emit("change");
  }

  nameOf(id) {
    for (const g of this.guilds) {
      for (const c of g.channels) if (c.id === id) return c.name;
    }
    return "";
  }

  async refreshChannel() {
    try {
      const data = await this.ask("GET_SELECTED_VOICE_CHANNEL");
      this.channel = data && data.id
        ? { id: String(data.id), name: data.name || "" } : null;
      this.emit("change");
    } catch (e) {
      /* 4006 until authorised: the id we already have is enough */
    }
  }

  /* ---- commands ----------------------------------------------------- */

  ask(cmd, args, evt, patience) {
    return new Promise((resolve, reject) => {
      if (!this.sock) return reject(new RPCError(this.error || "Discord is not connected"));
      // not randomUUID(): that needs Node 14.17, and the Node UlanziDeck
      // runs plugins in is not ours to choose
      const nonce = crypto.randomBytes(16).toString("hex");
      const body = { cmd, args: args || {}, nonce };
      if (evt) body.evt = evt;
      const timer = setTimeout(() => {
        this.waiting.delete(nonce);
        reject(new RPCError(`Discord did not answer ${cmd}`));
      }, patience || ANSWER_MS);
      this.waiting.set(nonce, { resolve, reject, timer });
      try {
        this.write(OP_FRAME, body);
      } catch (e) {
        this.waiting.delete(nonce);
        clearTimeout(timer);
        reject(e);
      }
    });
  }

  static want(how, now) {
    return how === "toggle" ? !now : how === "on";
  }

  /* Discord's real mute and deafen, from GET_VOICE_SETTINGS, its answer to
   * SET_VOICE_SETTINGS, or a VOICE_SETTINGS_UPDATE push. */
  voice(data) {
    if (!data) return;
    if (typeof data.mute === "boolean") this.mute = data.mute;
    if (typeof data.deaf === "boolean") this.deaf = data.deaf;
  }

  async setFlag(field, how) {
    if (!this.linked) {
      throw new RPCError("allow this plugin in Discord first (any key's settings)", 4006);
    }
    const want = Discord.want(how, field === "mute" ? this.mute : this.deaf);
    // Discord answers with the whole settings object, already changed, so
    // the key lights from Discord's word rather than from our guess
    this.voice(await this.ask("SET_VOICE_SETTINGS", { [field]: want }));
    this.emit("change");
    return want ? "on" : "off";
  }

  setMute(how) { return this.setFlag("mute", how); }
  setDeaf(how) { return this.setFlag("deaf", how); }

  async toggleVideo() {
    await this.ask("TOGGLE_VIDEO");
    if (this.video !== null) this.video = !this.video;   // VIDEO_STATE_UPDATE corrects us
    this.emit("change");
    return "OK";
  }

  async leave() {
    await this.ask("SELECT_VOICE_CHANNEL", { channel_id: null, timeout: 10 }, null, JOIN_MS);
    this.channel = null;
    this.emit("change");
    return "OK";
  }

  /* `force` moves you out of the channel you are already in - which is what
   * pressing a key named after a channel means. */
  async join(channelId, navigate) {
    const data = await this.ask("SELECT_VOICE_CHANNEL", {
      channel_id: String(channelId), force: true, navigate: !!navigate, timeout: 10,
    }, null, JOIN_MS);
    this.channel = data && data.id
      ? { id: String(data.id), name: data.name || "" } : { id: String(channelId), name: "" };
    this.emit("change");
    return this.channel.name || "OK";
  }

  /* The channel list for the join key's settings page. Discord only lists
   * them for an authorised application, and an unapproved one sees ten
   * servers and ten channels of each. */
  async listChannels() {
    const out = [];
    const { guilds } = await this.ask("GET_GUILDS");
    for (const g of guilds || []) {
      let channels = [];
      try {
        const r = await this.ask("GET_CHANNELS", { guild_id: String(g.id) });
        channels = (r.channels || []).filter(c => VOICE_TYPES.includes(c.type))
          .map(c => ({ id: String(c.id), name: c.name || "" }));
      } catch (e) {
        continue;
      }
      if (channels.length) out.push({ guild: g.name || "", channels });
    }
    this.guilds = out;
    if (this.channel && !this.channel.name) this.channel.name = this.nameOf(this.channel.id);
    this.emit("change");
    return out;
  }

  /* ---- authorising -------------------------------------------------- */

  async authenticate() {
    try {
      const data = await this.ask("AUTHENTICATE", { access_token: this.store.get("accessToken") });
      this.afterAuth(data);
      return;
    } catch (first) {
      if (!this.store.get("refreshToken") || !this.store.get("clientSecret")) {
        this.linked = false;
        this.error = `${first.message} - allow Hellrider in Discord again`;
        this.emit("change");
        return;
      }
      this.log(`the stored Discord token did not take (${first.message}) - refreshing`);
    }
    try {
      await this.exchange({
        grant_type: "refresh_token",
        refresh_token: this.store.get("refreshToken"),
      });
      this.afterAuth(await this.ask("AUTHENTICATE", { access_token: this.store.get("accessToken") }));
    } catch (again) {
      this.linked = false;
      this.error = `${again.message} - allow Hellrider in Discord again`;
      this.emit("change");
    }
  }

  async afterAuth(data) {
    this.linked = true;
    this.error = "";
    this.scopes = (data && data.scopes) || [];
    this.log(`Discord authorised: ${this.scopes.join(", ") || "no scopes listed"}`);
    // what lights the keys: the real mute/deafen, the channel, the camera
    for (const evt of ["VOICE_SETTINGS_UPDATE", "VOICE_CHANNEL_SELECT", "VIDEO_STATE_UPDATE"]) {
      try {
        await this.ask("SUBSCRIBE", {}, evt);
      } catch (e) {
        this.log(`no ${evt}: ${e.message}`);
      }
    }
    try {
      this.voice(await this.ask("GET_VOICE_SETTINGS"));   // the pushes only say what changes
    } catch (e) {
      this.log(`could not read mute / deafen: ${e.message}`);
    }
    try {
      await this.listChannels();
      await this.refreshChannel();
    } catch (e) {
      this.log(`could not read the channel list: ${e.message}`);
    }
    this.emit("change");
  }

  /* Node, not a browser: the token endpoint can be called straight out,
   * with no cross-origin rules in the way. */
  exchange(extra) {
    const form = new URLSearchParams({
      client_id: this.clientId,
      client_secret: this.store.get("clientSecret") || "",
      ...extra,
    }).toString();
    return new Promise((resolve, reject) => {
      const req = https.request({
        host: "discord.com", path: "/api/oauth2/token", method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
          "Content-Length": Buffer.byteLength(form),
        },
      }, res => {
        let raw = "";
        res.on("data", d => { raw += d; });
        res.on("end", () => {
          let body = {};
          try {
            body = JSON.parse(raw);
          } catch (e) { /* reported below */ }
          if (res.statusCode !== 200 || !body.access_token) {
            return reject(new RPCError("Discord refused the token exchange: "
              + (body.error_description || body.error || `HTTP ${res.statusCode}`)));
          }
          this.store.set({
            accessToken: body.access_token,
            refreshToken: body.refresh_token || this.store.get("refreshToken"),
          });
          resolve(body);
        });
      });
      req.on("error", e => reject(new RPCError(`could not reach Discord: ${e.message}`)));
      req.end(form);
    });
  }

  /* The one-time dance. Discord puts a dialog in front of the user, so this
   * sits here for as long as they take. */
  async allow() {
    if (!this.clientId || !this.store.get("clientSecret")) {
      throw new RPCError("fill in the application id and secret first");
    }
    if (this.status !== "on") throw new RPCError(this.error || "Discord is not running");
    const ladder = [SCOPES, SCOPES.filter(s => s !== "rpc.video.write")];
    let code = null;
    for (let i = 0; i < ladder.length; i++) {
      try {
        const data = await this.ask("AUTHORIZE",
          { client_id: this.clientId, scopes: ladder[i] }, null, ALLOW_MS);
        code = data.code;
        break;
      } catch (e) {
        const scopeTrouble = /scope/i.test(e.message);
        if (i === ladder.length - 1 || !scopeTrouble) throw e;
        this.log(`Discord would not grant the camera scope (${e.message}) - asking without it`);
      }
    }
    if (!code) throw new RPCError("Discord did not hand back a code");
    await this.exchange({
      grant_type: "authorization_code",
      code,
      redirect_uri: this.store.get("redirectUri") || "https://localhost/",
    });
    await this.authenticate();
    if (!this.linked) throw new RPCError(this.error || "Discord would not accept the token");
    return this.scopes;
  }

  snapshot() {
    return {
      status: this.status, error: this.error, user: this.user, linked: this.linked,
      scopes: this.scopes, mute: this.mute, deaf: this.deaf, video: this.video,
      channel: this.channel, guilds: this.guilds,
      configured: !!this.clientId, secret: !!this.store.get("clientSecret"),
    };
  }
}
