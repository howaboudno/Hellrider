/* The UlanziDeck half of the protocol, for a plugin that runs in Node.
 *
 * Ulanzi's own SDK (libs/js/ulanziApi.js) is written for the webview kind of
 * plugin - it reads the query string and wants a global WebSocket. A .js
 * CodePath gets Node instead, where the address arrives in argv and the
 * socket is ours (ws.js). The wire format is the same one, so the settings
 * pages can still use the stock SDK and talk to this.
 *
 * Two things here are easy to get wrong and silently break a plugin:
 * UlanziDeck expects the main service to echo every command it sends back
 * with code 0, and a key is addressed by the triple uuid/key/actionid,
 * which the SDK joins into one "context" string with ___ between.
 */

import { EventEmitter } from "events";
import { Socket } from "./ws.js";

const RETRY_MS = 3000;

export function encodeContext(jsn) {
  return `${jsn.uuid}___${jsn.key}___${jsn.actionid}`;
}

export function decodeContext(context) {
  const [uuid, key, actionid] = String(context).split("___");
  return { uuid, key, actionid };
}

export class Deck extends EventEmitter {
  constructor(uuid, { address, port, log } = {}) {
    super();
    this.uuid = uuid;
    this.address = address || "127.0.0.1";
    this.port = port || 3906;
    this.log = log || (() => {});
    this.key = "";
    this.actionid = "";
    this.ws = null;
    this.timer = null;
    this.stopped = false;
  }

  connect() {
    clearTimeout(this.timer);
    this.timer = null;
    if (this.stopped) return;
    const url = `ws://${this.address}:${this.port}`;
    let ws;
    try {
      ws = new Socket(url);
    } catch (e) {
      this.log(`cannot reach UlanziDeck at ${url}: ${e.message}`);
      return this.later();
    }
    this.ws = ws;
    ws.on("open", () => {
      this.log(`UlanziDeck is listening to us on ${url}`);
      this.send("connected", { code: 0 });
      this.emit("ready");
    });
    ws.on("message", text => this.incoming(text));
    ws.on("error", e => this.log(`UlanziDeck socket: ${e.message}`));
    ws.on("close", why => {
      if (this.ws === ws) this.ws = null;
      this.log(`UlanziDeck connection gone (${why})`);
      this.later();
    });
  }

  later() {
    if (this.stopped || this.timer) return;
    this.timer = setTimeout(() => this.connect(), RETRY_MS);
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.timer);
    if (this.ws) this.ws.close();
  }

  incoming(text) {
    let data;
    try {
      data = JSON.parse(text);
    } catch (e) {
      return;
    }
    // an answer to something we sent, not a command for us
    if (!data || (typeof data.code !== "undefined" && data.cmdType !== "REQUEST")) return;

    if (!this.key && data.uuid === this.uuid && data.key) this.key = data.key;
    if (!this.actionid && data.uuid === this.uuid && data.actionid) this.actionid = data.actionid;

    this.send(data.cmd, { code: 0, ...data });     // the acknowledgement it waits for

    if (data.cmd === "clear") {
      for (const row of data.param || []) row.context = encodeContext(row);
    } else {
      data.context = encodeContext(data);
    }
    this.emit(data.cmd, data);
  }

  send(cmd, params) {
    if (!this.ws || !this.ws.open) return;
    try {
      this.ws.send(JSON.stringify({
        cmd, uuid: this.uuid, key: this.key, actionid: this.actionid, ...params,
      }));
    } catch (e) {
      this.log(`could not send ${cmd}: ${e.message}`);
    }
  }

  /* ---- the things a key needs ---------------------------------------- */

  /** Which of the manifest's images to show, and the words on it. */
  setStateIcon(context, state, text) {
    const { uuid, key, actionid } = decodeContext(context);
    this.send("state", {
      param: {
        statelist: [{
          uuid, key, actionid, type: 0, state,
          textData: text || "", showtext: !!text,
        }],
      },
    });
  }

  /** A picture of our own, as a data: URL. */
  setPicture(context, data, text) {
    const { uuid, key, actionid } = decodeContext(context);
    this.send("state", {
      param: { statelist: [{ uuid, key, actionid, type: 1, data, textData: text || "", showtext: !!text }] },
    });
  }

  /** The red flash: something did not work. */
  showAlert(context) {
    const { uuid, key, actionid } = decodeContext(context);
    this.send("showAlert", { uuid, key, actionid });
  }

  /** Per-key settings, saved by UlanziDeck. */
  sendParamFromPlugin(param, context) {
    const { uuid, key, actionid } = decodeContext(context);
    this.send("paramfromplugin", { uuid, key, actionid, param });
  }

  /** Straight to an open settings page (the channel list, the link state). */
  sendToPropertyInspector(payload, context) {
    const { uuid, key, actionid } = decodeContext(context);
    this.send("sendToPropertyInspector", { uuid, key, actionid, payload });
  }
}
