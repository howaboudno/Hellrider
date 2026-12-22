/* A websocket client in 150 lines, because this plugin has no dependencies.
 *
 * UlanziDeck only speaks websocket, and the Node it runs plugins in is not
 * a version we get to choose - newer ones have a global WebSocket, older
 * ones have nothing (Ulanzi's own Discord plugin bundles npm's `ws`, which
 * suggests they did not trust it either). Writing it out means one code
 * path that works on any Node, and one that is actually exercised.
 *
 * Only what the deck protocol needs: text frames, client-side masking (a
 * client must mask, servers must not), continuation frames, ping/pong and
 * a clean close. No extensions, no compression, no binary.
 */

import crypto from "crypto";
import net from "net";
import { EventEmitter } from "events";

const GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";   // RFC 6455
const CONT = 0x0, TEXT = 0x1, BINARY = 0x2, CLOSE = 0x8, PING = 0x9, PONG = 0xa;

export class Socket extends EventEmitter {
  /* Events: open, message(text), close(why), error(Error). */
  constructor(url) {
    super();
    const u = new URL(url);
    this.key = crypto.randomBytes(16).toString("base64");
    this.open = false;
    this.dead = false;
    this.buf = Buffer.alloc(0);
    this.parts = [];                 // a message split over several frames
    this.sock = net.connect({
      host: u.hostname,
      port: Number(u.port) || 80,
    }, () => {
      this.sock.write(
        `GET ${u.pathname || "/"}${u.search} HTTP/1.1\r\n` +
        `Host: ${u.host}\r\n` +
        "Upgrade: websocket\r\n" +
        "Connection: Upgrade\r\n" +
        `Sec-WebSocket-Key: ${this.key}\r\n` +
        "Sec-WebSocket-Version: 13\r\n\r\n");
    });
    this.sock.on("data", chunk => this.feed(chunk));
    this.sock.on("error", e => this.die(e.message, e));
    this.sock.on("close", () => this.die("the connection closed"));
  }

  die(why, err) {
    if (this.dead) return;
    this.dead = true;
    this.open = false;
    this.sock.removeAllListeners();
    this.sock.destroy();
    if (err) this.emit("error", err);
    this.emit("close", why);
  }

  close() {
    if (this.open && !this.dead) {
      try {
        this.frame(CLOSE, Buffer.alloc(0));
      } catch (e) { /* going away regardless */ }
    }
    this.die("closed here");
  }

  feed(chunk) {
    this.buf = Buffer.concat([this.buf, chunk]);
    if (!this.open && !this.handshake()) return;
    this.frames();
  }

  /* The 101 and the hash that proves it is a websocket and not a web page. */
  handshake() {
    const end = this.buf.indexOf("\r\n\r\n");
    if (end < 0) return false;
    const head = this.buf.subarray(0, end).toString("latin1");
    this.buf = this.buf.subarray(end + 4);
    const status = (head.split("\r\n")[0] || "").split(" ")[1];
    if (status !== "101") {
      this.die(`the deck answered HTTP ${status || "?"} instead of a websocket`);
      return false;
    }
    const want = crypto.createHash("sha1").update(this.key + GUID).digest("base64");
    const got = (head.match(/sec-websocket-accept:\s*(\S+)/i) || [])[1];
    if (got !== want) {
      this.die("the deck's websocket handshake did not check out");
      return false;
    }
    this.open = true;
    this.emit("open");
    return true;
  }

  frames() {
    for (;;) {
      if (this.buf.length < 2) return;
      const first = this.buf[0], second = this.buf[1];
      const fin = (first & 0x80) !== 0;
      const opcode = first & 0x0f;
      const masked = (second & 0x80) !== 0;
      let len = second & 0x7f;
      let at = 2;
      if (len === 126) {
        if (this.buf.length < at + 2) return;
        len = this.buf.readUInt16BE(at);
        at += 2;
      } else if (len === 127) {
        if (this.buf.length < at + 8) return;
        const big = this.buf.readBigUInt64BE(at);
        if (big > 64n * 1024n * 1024n) return this.die("the deck sent an absurd frame");
        len = Number(big);
        at += 8;
      }
      if (masked) at += 4;                        // a server should not, but be ready
      if (this.buf.length < at + len) return;     // the rest is still on its way
      let body = this.buf.subarray(at - (masked ? 4 : 0), at + len);
      if (masked) {
        const mask = body.subarray(0, 4);
        body = Buffer.from(body.subarray(4));
        for (let i = 0; i < body.length; i++) body[i] ^= mask[i % 4];
      }
      this.buf = this.buf.subarray(at + len);
      this.handle(fin, opcode, body);
    }
  }

  handle(fin, opcode, body) {
    if (opcode === PING) return this.frame(PONG, body);
    if (opcode === PONG) return;
    if (opcode === CLOSE) {
      const why = body.length > 2 ? body.subarray(2).toString("utf8") : "the deck said goodbye";
      this.close();
      return this.emit("closed", why);
    }
    if (opcode === TEXT || opcode === BINARY || opcode === CONT) {
      this.parts.push(body);
      if (!fin) return;
      const text = Buffer.concat(this.parts).toString("utf8");
      this.parts = [];
      this.emit("message", text);
    }
  }

  send(text) {
    this.frame(TEXT, Buffer.from(text, "utf8"));
  }

  frame(opcode, body) {
    if (this.dead || !this.sock.writable) throw new Error("the deck connection is gone");
    const mask = crypto.randomBytes(4);
    const n = body.length;
    const header = Buffer.alloc(n < 126 ? 6 : n < 65536 ? 8 : 14);
    header[0] = 0x80 | opcode;                    // one frame, never fragmented from here
    if (n < 126) {
      header[1] = 0x80 | n;
      mask.copy(header, 2);
    } else if (n < 65536) {
      header[1] = 0x80 | 126;
      header.writeUInt16BE(n, 2);
      mask.copy(header, 4);
    } else {
      header[1] = 0x80 | 127;
      header.writeBigUInt64BE(BigInt(n), 2);
      mask.copy(header, 10);
    }
    const out = Buffer.allocUnsafe(n);
    for (let i = 0; i < n; i++) out[i] = body[i] ^ mask[i % 4];
    this.sock.write(Buffer.concat([header, out]));
  }
}
