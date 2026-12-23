"""Hellrider's window: a native Windows program in its own process.

app/shell/HellriderWindow.cs is a plain window with the operating system's
own title bar around the WebView2 page. Python only starts it, asks it to show
itself and tells it to quit; moving, resizing, snapping and the page itself
never touch this process, so nothing the audio engine does can hold the window
up, and a window that dies takes no audio with it.

It used to be hosted right here (pywebview on WinForms) with a title bar drawn
by the page, each drag travelling page -> Python bridge -> helper thread ->
Windows. That chain could lose the mouse-up and leave the window stuck.

The program is compiled on first use by the C# compiler that ships with
Windows, against the WebView2 libraries pywebview installs, so there is no
binary in the repository and nothing extra to install. Closing the window only
hides it; the tray brings it back. If it cannot run, Hellrider falls back to
the default browser.
"""

import logging
import os
import platform
import shutil
import subprocess
import threading
from pathlib import Path

from . import paths

log = logging.getLogger("window")

SOURCE = Path(__file__).resolve().parent / "shell" / "HellriderWindow.cs"
MANIFEST = SOURCE.with_suffix(".manifest")
BIN = paths.ROOT / "bin"
EXE = BIN / "HellriderWindow.exe"
NO_WEBVIEW2 = 2                     # the program's exit code when the runtime is missing


def _compiler() -> Path:
    return (Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64"
            / "v4.0.30319" / "csc.exe")


def _libraries() -> Path | None:
    try:
        import importlib.util
        spec = importlib.util.find_spec("webview")
        return Path(spec.origin).parent / "lib" if spec and spec.origin else None
    except Exception:
        return None


def _stale() -> bool:
    if not EXE.exists():
        return True
    if paths.build():               # made together with this version (tools/setup/build.py)
        return False
    built = EXE.stat().st_mtime
    return SOURCE.stat().st_mtime > built or MANIFEST.stat().st_mtime > built


def build() -> None:
    """Compile the window. Raises with the compiler's words if it cannot."""
    from . import icon
    lib = _libraries()
    if lib is None or not (lib / "Microsoft.Web.WebView2.Core.dll").exists():
        raise RuntimeError("the WebView2 libraries are missing (run install.bat)")
    BIN.mkdir(parents=True, exist_ok=True)
    for name in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"):
        shutil.copy2(lib / name, BIN / name)
    arch = "win-arm64" if platform.machine().upper() == "ARM64" else "win-x64"
    shutil.copy2(lib / "runtimes" / arch / "native" / "WebView2Loader.dll", BIN / "WebView2Loader.dll")
    fresh = BIN / "HellriderWindow.new.exe"
    r = subprocess.run([str(_compiler()), "/nologo", "/target:winexe", "/optimize+",
                        "/platform:anycpu", f"/out:{fresh}", f"/win32icon:{icon.write_files()}",
                        f"/win32manifest:{MANIFEST}",
                        f"/reference:{BIN / 'Microsoft.Web.WebView2.Core.dll'}",
                        f"/reference:{BIN / 'Microsoft.Web.WebView2.WinForms.dll'}",
                        "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
                        str(SOURCE)], capture_output=True, text=True, timeout=120,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode:
        fresh.unlink(missing_ok=True)
        raise RuntimeError(f"the window did not compile: {r.stdout.strip()[-600:]}")
    os.replace(fresh, EXE)
    log.info("window program built: %s", EXE)


def available() -> bool:
    """True when the window program is there, building it if it has to."""
    try:
        if not _stale():
            return True
        if not _compiler().exists():
            log.warning("no C# compiler at %s - using the browser", _compiler())
            return EXE.exists()
        if EXE.exists():            # an older build may be running, and holds the file
            subprocess.run([str(EXE), "--state", str(_state()), "--quit"], timeout=10)
            threading.Event().wait(1.0)
        build()
        return True
    except Exception as e:
        log.warning("window program: %s", e)
        return EXE.exists()


def _state() -> Path:
    return paths.DATA / "window.state"


class AppWindow:
    def __init__(self, url, settings: dict, on_failed=None):
        self.url = url                  # fn() -> an address that lets the window in, once (guard.py)
        self.on_failed = on_failed      # no WebView2 runtime: fall back to the browser
        state = _state()
        if not state.exists():          # carry over where the old window was
            w = settings.get("window") or {}
            lines = [f"{k}={int(w[k])}" for k in ("x", "y", "w", "h", "maximized", "on_top")
                     if w.get(k) is not None]
            state.write_text("\n".join(lines) + "\n", encoding="ascii")

    def _args(self) -> list[str]:
        return [str(EXE), "--url", self.url(), "--state", str(_state()),
                "--data", str(paths.DATA / "webview"), "--log", str(paths.LOGS / "window.log"), "--name", paths.name()]

    def _launch(self, extra: list[str]) -> None:
        try:
            p = subprocess.Popen(self._args() + extra, close_fds=True)
        except OSError as e:
            log.warning("could not start the window: %s", e)
            if self.on_failed:
                self.on_failed()
            return

        def watch():
            if p.wait() == NO_WEBVIEW2 and self.on_failed:
                log.warning("no WebView2 runtime - using the browser")
                self.on_failed()
        threading.Thread(target=watch, name="window-watch", daemon=True).start()

    def open(self) -> None:
        """At Hellrider's start. A window that outlived a restart reloads."""
        self._launch(["--reload"])

    def show(self) -> None:
        """Bring it back, whether it is hidden, minimized or gone."""
        self._launch([])

    def close(self) -> None:
        try:
            subprocess.run([str(EXE), "--state", str(_state()), "--quit"], timeout=10)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("could not close the window: %s", e)
