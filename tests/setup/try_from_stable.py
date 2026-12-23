"""The published 4.2.1 updates itself to this version, on a Windows machine that may be thrown away."""
import http.server, json, os, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import try_setup as T
T.WEB = 8795
from try_setup import DIST, HOME, M, PORT, TOKEN, URL, WEB, Releases, call, key, ps, pythons, step, wait

tmp = Path(tempfile.mkdtemp())
old = tmp / "old one"
(old / "app").mkdir(parents=True); (old / "app" / "main.py").write_text("")
(old / "data").mkdir()
D = old / "data"
(D / "settings.json").write_text(json.dumps({"port": PORT, "autostart": False, "gains": {"broadcast_voice": 3.0},
    "hotkeys": {"enabled": True, "bindings": [{"combo": "<ctrl>+<alt>+1", "action": "preset:goblin"}]},
    "music": {"monitor": True, "monitor_db": -6.0, "device": "Game"}, "discord": {"token": TOKEN, "channel_id": "5"}}))
(D / "routines.json").write_text(json.dumps({"start": 'voice dry\nopen "C:\\Apps\\Map.exe"\nrun "calc"\nopen https://example.com/\n', "end": "voice dry\n"}))
(D / "mixer.json").write_text(json.dumps({"rules": {"game.exe": {"volume": 40}}}))
quiet = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOSTART"]

step("install the published 4.2.1")
urllib.request.urlretrieve("https://github.com/howaboudno/Hellrider/releases/download/stable-b27/Hellrider-Setup.exe", tmp / "Hellrider-Setup.exe")
subprocess.run([str(tmp / "Hellrider-Setup.exe"), *quiet, f"/FROM={old}", f"/LOG={tmp / 's.log'}"], check=True, timeout=600)
os.environ.update(HELLRIDER_NO_AUDIO="1", HELLRIDER_UPDATE_API=f"http://127.0.0.1:{WEB}")
subprocess.Popen([str(HOME / "Hellrider.exe")])
v = wait("4.2.1 runs", 120, lambda: call("/api/app/version"))
assert v["version"] == "4.2.1", v
before = call("/api/settings")
print("open to the network before:", ps(f"(Get-NetTCPConnection -LocalPort {PORT} -State Listen).LocalAddress"))

step("the Update button, with this version as the newest")
Releases.folder = DIST
class R(Releases):
    pass
url = f"http://127.0.0.1:{WEB}/files/"
Releases.releases.append({"tag_name": f"stable-b{M['build']}", "draft": False, "assets": [
    {"name": n, "browser_download_url": url + n} for n in ("update.json", M["program"]["name"], M["runtime"]["name"])]})
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", WEB), R).serve_forever, daemon=True).start()
u = call("/api/update/check", post=True)
assert u["available"] and u["available"]["version"] == M["version"], u
print("size:", u["available"]["size"]); print("notes shown:\n" + u["available"]["notes"])
t = time.time()
assert call("/api/update/install", post=True)["ok"]
wait("updated", 300, lambda: call("/api/app/version")["version"] == M["version"])
r = wait("result told", 60, lambda: call("/api/update")["result"])
assert r["ok"], r
print(f"the whole update took {time.time() - t:.0f} s")

step("what is left of it all")
s = call("/api/settings")
s = s.get("settings", s)
assert s["gains"]["broadcast_voice"] == 3.0 and s["hotkeys"]["bindings"][0]["action"] == "preset:goblin", s
raw = (HOME / "data" / "settings.json").read_text()
print("token encrypted:", '"dpapi:' in raw)
assert '"dpapi:' in raw and TOKEN not in raw
left = [str(f.relative_to(HOME)) for f in HOME.rglob("*.json") if TOKEN in f.read_text(encoding="utf-8", errors="replace")]
print("plain token still in:", left)
rt = call("/api/routines")
print(rt["start"])
assert 'open "C:\\Apps\\Map.exe"' in rt["start"] and "# no longer possible: run" in rt["start"]
assert "game.exe" in call("/api/mixer")["rules"]
assert ps(f"(Get-NetTCPConnection -LocalPort {PORT} -State Listen).LocalAddress").split() == ["127.0.0.1"]
assert ps(f"@(Get-NetTCPConnection -LocalPort {PORT + 1} -State Listen -ErrorAction SilentlyContinue).Count") == "0", "a door for phones without a phone"
try:
    urllib.request.urlopen(URL, timeout=5); raise SystemExit("FAILED: open without a key")
except urllib.error.HTTPError as e:
    assert e.code == 403
assert pythons() == 1
log = (HOME / "logs" / "hellrider.log").read_text(encoding="utf-8", errors="replace")
print("\n".join(l for l in log.splitlines() if " ERROR " in l or " WARNING " in l or "Traceback" in l)[-4000:])

step("and a restart")
call("/api/app/restart", post=True); time.sleep(3)
wait("restarted", 60, lambda: call("/api/app/version")["version"] == M["version"])
print("\nALL GOOD")
