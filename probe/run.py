import glob, os, subprocess, sys, time
os.makedirs(os.environ["STALLS"], exist_ok=True)
end, n = time.time() + 14 * 60, 0
while time.time() < end:
    n += 1
    for what in (["tests/test_guard.py", "-k", "rubbish or hostile"], ["tests/test_ui.py"]):
        t = time.time()
        p = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-v", "-o", "faulthandler_timeout=75", *what], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        try:
            out, _ = p.communicate(timeout=240); bad = p.returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            out, bad = p.communicate()[0], "HUNG"
        print(f"round {n} {what[0]} {time.time() - t:.0f} s -> {bad}", flush=True)
        if bad or "Timeout (" in out:
            print(out[-9000:], flush=True)
for f in glob.glob(os.path.join(os.environ["STALLS"], "*")):
    print("=====", f, open(f).read()[:6000], flush=True)
