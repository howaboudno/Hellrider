"""Every connection an installed Hellrider makes, on a Windows machine that may
be thrown away (GitHub Actions; see .github/workflows/outgoing.yml).

Who: Windows' own table of which program holds which port, four times a second,
for Hellrider's programs and everything they start (the browser parts too).
Where to: every packet of the machine (pktmon), for the names behind the
addresses, and for UDP, where that table does not say who is at the other end.
"""

import json
import os
import re
import struct
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

import psutil

TAG = "test-1-security-b28"
MINUTES = {"started, nothing touched": 4, "music and search": 22, "looked for an update": 2, "bot on, with a wrong token": 2}
REPO = "https://github.com/howaboudno/Hellrider"
HOME = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Hellrider Test"
URL = "http://127.0.0.1:8787"

phase = ""
flows = {}                                      # (program, proto, own port, their address) -> phase
listening = set()
stop = threading.Event()


def call(path, body=None, method=None):
    key = json.loads((HOME / "data" / "keys.json").read_text())["local"]
    req = urllib.request.Request(URL + path, None if body is None else json.dumps(body).encode(), {"X-Hellrider-Key": key, "Content-Type": "application/json"},
                                 method=method or ("GET" if body is None else "POST"))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return json.loads(body) if "json" in r.headers["Content-Type"] else {"bytes": len(body)}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "said": e.read()[:200].decode(errors="replace")}
    except OSError as e:
        return {"said": str(e)}


def look():
    home, known = str(HOME).lower(), {}
    while not stop.is_set():
        for p in psutil.process_iter(["pid", "ppid", "name", "exe", "cmdline", "create_time"]):
            i = p.info
            who = (i["pid"], i["create_time"])
            if who in known:
                continue
            line = " ".join([i["exe"] or "", *(i["cmdline"] or [])])
            above = next((k for k in known if k[0] == i["ppid"]), None)
            if home in line.lower() or above and known[above]:
                kind = re.search(r"--utility-sub-type=(\S+)", line) or re.search(r"--type=(\S+)", line)
                part = "player" if "ytmusic" in line else "window" if "webview" in line.lower() else ""
                known[who] = " ".join(x for x in (i["name"], part, kind and kind.group(1)) if x)
            else:
                known[who] = ""
        mine = {k[0]: v for k, v in known.items() if v}
        for c in psutil.net_connections("inet"):
            if c.pid not in mine:
                continue
            proto = "TCP" if c.type == 1 else "UDP"
            if not c.raddr and (proto == "UDP" or c.status == "LISTEN"):
                listening.add((mine[c.pid], proto, c.laddr.ip, c.laddr.port if c.laddr.port < 49152 else "any"))
            if proto == "UDP" or c.raddr and not c.raddr.ip.startswith("127.") and c.raddr.ip != "::1":
                flows.setdefault((mine[c.pid], proto, c.laddr.port, c.raddr.ip if c.raddr else None), phase)
        time.sleep(0.25)


# ---------------------------------------------------------------- the packets

def packets(path):
    raw, at = path.read_bytes(), 0
    while at + 12 <= len(raw):
        kind, size = struct.unpack_from("<II", raw, at)
        if size < 12:
            return
        if kind == 6:
            n = struct.unpack_from("<I", raw, at + 20)[0]
            yield raw[at + 28:at + 28 + n]
        at += size


def name_at(d, i, depth=0):
    out = []
    while i < len(d) and d[i] and depth < 10:
        if d[i] >= 192:
            more, _ = name_at(d, (d[i] & 63) << 8 | d[i + 1], depth + 1)
            return ".".join(x for x in (*out, more) if x), i + 2
        out.append(d[i + 1:i + 1 + d[i]].decode("latin-1"))
        i += 1 + d[i]
    return ".".join(out), i + 1


def read(path):
    names, sni, udp, asked = defaultdict(set), defaultdict(set), defaultdict(set), set()
    for f in packets(path):
        if len(f) < 34 or f[12:14] not in (b"\x08\x00", b"\x86\xdd"):
            continue
        if f[12] == 8:
            proto, src, dst, at = f[23], f[26:30], f[30:34], 14 + (f[14] & 15) * 4
            text = lambda b: ".".join(map(str, b))
        else:
            import ipaddress
            proto, src, dst, at = f[20], f[22:38], f[38:54], 54
            text = lambda b: str(ipaddress.ip_address(bytes(b)))
        if len(f) < at + 8:
            continue
        a, b = struct.unpack_from(">HH", f, at)
        if proto == 17:
            udp[a].add((text(dst), b))
            if a == 53 or b == 53:
                d = f[at + 8:]
                try:
                    n, i = struct.unpack_from(">H", d, 6)[0], 12
                    q, i = name_at(d, i)
                    asked.add(q)
                    i += 4
                    for _ in range(n):
                        _, i = name_at(d, i)
                        t, _, _, size = struct.unpack_from(">HHIH", d, i)
                        i += 10
                        if t in (1, 28):
                            import ipaddress
                            names[str(ipaddress.ip_address(d[i:i + size]))].add(q)
                        i += size
                except (struct.error, IndexError, ValueError):
                    pass
        elif proto == 6 and b == 443:
            d = f[at + (f[at + 12] >> 4) * 4:]
            m = re.search(rb"\x00\x00..\x00.\x00\x00(.)([a-z0-9.-]{4,100})", d, re.S)
            if m and b"." in m.group(2):
                sni[text(dst)].add(m.group(2)[:m.group(1)[0]].decode())
    return names, sni, udp, asked


# ---------------------------------------------------------------- using it

def use():
    global phase
    songs, end = [], 0
    for phase, minutes in MINUTES.items():
        end = time.monotonic() + minutes * 60
        print(f"{time.strftime('%H:%M:%S')} {phase}", flush=True)
        if phase == "looked for an update":
            u = call("/api/update/check", {})
            print(u.get("error") or f"available: {bool(u.get('available'))}")
        elif phase.startswith("bot on"):
            print(call("/api/settings", {"discord": {"token": "not-a-real-token", "enabled": True}}, "PUT"))
        n = 0
        while time.monotonic() < end:
            if phase == "music and search":
                q = ("tavern ambience", "jazz", "metallica", "orchestral battle music", "lofi")[n % 5]
                songs = [s for s in call(f"/api/music/search?q={q.replace(' ', '%20')}").get("results", []) if s.get("videoId")] or songs
                if songs:
                    r = call("/api/music/play-item", {"videoId": songs[n % len(songs)]["videoId"], "radio": n % 2 == 0})
                    time.sleep(15)
                    m = call("/api/music").get("ytm") or {"player": {"playing": None}}
                    call("/api/music/art") if m.get("track") else None
                    if n < 3:
                        print(q, len(songs), r, (m.get("track") or {}).get("title"), m["player"]["playing"], m.get("error"), flush=True)
                n += 1
            time.sleep(5)


def main():
    setup = Path("Hellrider-Test-Setup.exe").resolve()
    urllib.request.urlretrieve(f"{REPO}/releases/download/{TAG}/{setup.name}", setup)
    old = Path("old").resolve()                   # this version's installer refuses an empty "copy from" box
    (old / "data").mkdir(parents=True)
    (old / "data" / "settings.json").write_text("{}")
    (old / "current.txt").write_text("x")
    subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOSTART", f"/FROM={old}"], check=True, timeout=600)
    etl, pcap = Path("net.etl").resolve(), Path("net.pcapng").resolve()
    subprocess.run(["pktmon", "start", "--capture", "--comp", "nics", "--pkt-size", "1600", "--file-name", str(etl), "--file-size", "2048"], check=True)
    threading.Thread(target=look, daemon=True).start()
    subprocess.Popen([str(HOME / "Hellrider.exe")])
    for _ in range(120):
        try:
            urllib.request.urlopen(URL + "/api/app/version", timeout=2)
            break
        except OSError:
            time.sleep(1)
    time.sleep(3)
    try:
        use()
    except Exception:                             # what was seen until then still counts
        traceback.print_exc()
    stop.set()
    subprocess.run(["pktmon", "stop"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["pktmon", "etl2pcap", str(etl), "--out", str(pcap)], check=True, stdout=subprocess.DEVNULL)
    names, sni, udp, asked = read(pcap)

    rows, order = defaultdict(set), list(MINUTES)
    for (who, proto, port, ip), when in flows.items():
        for there, p in ([(ip, None)] if ip else udp.get(port, ())):
            if there.startswith("127.") or p == 53:
                continue
            rows["/".join(sorted(names.get(there, set()) | sni.get(there, set()))) or there].add((who, proto, when))
    out = [f"# Outgoing connections of {TAG}, {sum(MINUTES.values())} minutes", "", "| Name | Program | How | First seen |", "|---|---|---|---|"]
    for name, seen in sorted(rows.items(), key=lambda r: r[0].split("/")[0].split(".")[::-1]):
        first = min((w for _, _, w in seen), key=lambda w: order.index(w) if w in order else -1)
        out.append(f"| {name} | {', '.join(sorted({w for w, _, _ in seen}))} | {', '.join(sorted({p for _, p, _ in seen}))} | {first or 'starting'} |")
    out += ["", "Waiting for connections (own address, port):", ""] + [f"- {a} {b} {c}:{d}" for a, b, c, d in sorted(listening, key=str)]
    print(f"{len(flows)} flows, {len(names)} addresses with a name")
    out += ["", "Names the whole machine asked for: " + ", ".join(sorted(asked))]
    Path("outgoing.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    log = (HOME / "logs" / "hellrider.log").read_text(encoding="utf-8", errors="replace")
    print("--- hellrider.log\n" + log[-3500:])


if __name__ == "__main__":
    main()
