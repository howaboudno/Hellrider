"""Probe only: write down every thread of Hellrider when it stops answering."""
import faulthandler, http.client, os, sys, threading, time
a = sys.orig_argv
if "--port" in a and os.environ.get("STALLS"):
    port = int(a[a.index("--port") + 1])
    def watch():
        up = False
        while True:
            time.sleep(1)
            t = time.time()
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                c.request("GET", "/api/app/version"); c.getresponse().read(); c.close()
                up = True
            except Exception as e:
                if up:
                    with open(os.path.join(os.environ["STALLS"], f"stall-{os.getpid()}-{int(t)}.txt"), "w") as f:
                        f.write(f"{e!r} after {time.time() - t:.1f} s\n"); f.flush()
                        faulthandler.dump_traceback(f, all_threads=True)
    threading.Thread(target=watch, daemon=True).start()
