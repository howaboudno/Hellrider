"""Hellrider's window is a native program in its own process.

It replaced a window hosted in the Python process, with a title bar the page
drew and drags routed through Python, which could freeze or stick to the
cursor. The test that matters most here freezes a running Hellrider solid and
checks the window does not care.
"""

import ctypes
import json
import socket
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conftest import free_port, spawn_app, way_in  # noqa: E402

from app import paths, window  # noqa: E402

u32 = ctypes.WinDLL("user32", use_last_error=True)
u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
u32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
                                    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.IsWindowVisible.argtypes = [wintypes.HWND]
u32.IsHungAppWindow.argtypes = [wintypes.HWND]

WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_EX_TOPMOST = 0x00020000, 0x00010000, 0x00000008
GWL_STYLE, GWL_EXSTYLE = -16, -20
WM_CLOSE, WM_NULL, WM_SYSCOMMAND, SC_CLOSE = 0x0010, 0x0000, 0x0112, 0xF060
CMD_ON_TOP = 0x1000
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x4, 0x10

pytestmark = pytest.mark.skipif(not window._compiler().exists(), reason="no C# compiler here")


def windows_of(pid: int) -> list[int]:
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        owner = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        title = ctypes.create_unicode_buffer(64)
        u32.GetWindowTextW(hwnd, title, 64)
        if owner.value == pid and title.value == "Hellrider Test":
            found.append(hwnd)
        return True
    u32.EnumWindows(proto(each), 0)
    return found


def rect(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def answers(hwnd, ms=1000) -> bool:
    out = ctypes.c_size_t()
    return bool(u32.SendMessageTimeoutW(hwnd, WM_NULL, 0, 0, 0x0002, ms, ctypes.byref(out)))


def until(cond, seconds=15.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.05)
    return cond()


class Shell:
    def __init__(self, url, folder: Path, debug_port=None):
        self.state = folder / "window.state"
        self.args = [str(window.EXE), "--name", "Hellrider Test", "--url", url, "--state", str(self.state),
                     "--data", str(folder / "webview"), "--log", str(folder / "window.log")]
        if debug_port:
            self.args += ["--debug-port", str(debug_port)]
        self.proc = subprocess.Popen(self.args)
        self.hwnd = until(lambda: next(iter(windows_of(self.proc.pid)), 0))
        assert self.hwnd, "no window appeared"

    def quit(self):
        subprocess.run([str(window.EXE), "--state", str(self.state), "--quit"], timeout=10)
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture(scope="module")
def app():
    if window._stale():
        window.build()
    a = spawn_app()
    yield a
    a.stop()


@pytest.fixture(scope="module")
def shell(app, tmp_path_factory):
    port = free_port()
    s = Shell(way_in(app.url), tmp_path_factory.mktemp("shell"), port)
    s.debug_port = port
    yield s
    s.quit()


def evaluate(port: int, expression: str):
    import asyncio
    import urllib.request

    import websockets

    async def go():
        tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5).read())
        page = next(t for t in tabs if t.get("type") == "page")
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as cdp:
            await cdp.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                "expression": expression, "returnByValue": True}}))
            while True:
                m = json.loads(await cdp.recv())
                if m.get("id") == 1:
                    return m["result"]["result"].get("value")
    return asyncio.run(go())


def test_the_frame_is_the_operating_systems(shell):
    style = u32.GetWindowLongPtrW(shell.hwnd, GWL_STYLE)
    for bit in (WS_CAPTION, WS_THICKFRAME, WS_SYSMENU, WS_MINIMIZEBOX, WS_MAXIMIZEBOX):
        assert style & bit == bit, hex(bit)


def test_the_page_runs_inside_it_with_no_drawn_title_bar(shell):
    def there():
        try:
            return json.loads(evaluate(shell.debug_port, "JSON.stringify(document.readyState === 'complete' && !!document.querySelector('#topbar'))"))
        except (OSError, StopIteration, RuntimeError):      # the browser part takes a moment on a slow PC
            return False
    until(there, 40)
    got = until(lambda: evaluate(shell.debug_port, """JSON.stringify({
        shell: !!window.hellriderShell, cls: document.body && document.body.classList.contains('app-window'),
        bar: !!document.querySelector('#wintitle'), top: !!document.querySelector('#topbar')})"""))
    assert json.loads(got) == {"shell": True, "cls": True, "bar": False, "top": True}


def test_a_frozen_hellrider_cannot_hold_the_window(app, shell):
    """Suspend every thread of the engine: the window must not notice."""
    parent = psutil.Process(app.proc.pid)
    frozen = [parent] + parent.children(recursive=True)
    for p in frozen:
        p.suspend()
    try:
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", int(app.url.rsplit(":", 1)[1])), timeout=0.2).recv(1)
        x, y, w, h = rect(shell.hwnd)
        for step in range(1, 6):
            assert u32.SetWindowPos(shell.hwnd, 0, x + 20 * step, y + 10 * step, 0, 0,
                                    SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
            assert answers(shell.hwnd), "the window stopped answering"
        assert rect(shell.hwnd)[:2] == (x + 100, y + 50)
        assert not u32.IsHungAppWindow(shell.hwnd)
    finally:
        for p in frozen:
            p.resume()


@pytest.mark.parametrize("message,wparam", [(WM_SYSCOMMAND, SC_CLOSE), (WM_CLOSE, 0)],
                         ids=["the X button", "a plain close message"])
def test_closing_hides_and_a_second_launch_brings_it_back(shell, message, wparam):
    u32.PostMessageW(shell.hwnd, message, wparam, 0)
    assert until(lambda: not u32.IsWindowVisible(shell.hwnd)), "closing did not hide the window"
    time.sleep(0.5)
    assert shell.proc.poll() is None, "closing ended the program"
    second = subprocess.run(shell.args, timeout=15)
    assert second.returncode == 0
    assert until(lambda: u32.IsWindowVisible(shell.hwnd)), "the second launch did not show it"
    assert len(windows_of(shell.proc.pid)) == 1


def test_quitting_while_the_page_is_still_starting_is_not_a_failure(app, tmp_path):
    """Exit code 2 means "no WebView2: use the browser" - it must not be
    mistaken for that just because Hellrider quit early."""
    s = Shell(way_in(app.url), tmp_path)
    s.quit()
    assert s.proc.returncode == 0


def test_always_on_top_lives_in_the_system_menu_and_is_remembered(shell):
    u32.PostMessageW(shell.hwnd, WM_SYSCOMMAND, CMD_ON_TOP, 0)
    assert until(lambda: u32.GetWindowLongPtrW(shell.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
    def saved():                    # it may be writing it this very moment
        try:
            return shell.state.read_text()
        except PermissionError:
            return ""
    assert until(lambda: "on_top=1" in saved())
    u32.PostMessageW(shell.hwnd, WM_SYSCOMMAND, CMD_ON_TOP, 0)
    assert until(lambda: "on_top=0" in saved())


def test_only_the_player_small_and_on_top_and_back(shell):
    def ready():
        try:
            return evaluate(shell.debug_port, "typeof music === 'object' && !!music.el && !!music.data")
        except (OSError, StopIteration, RuntimeError):
            return False

    def on_top():
        return bool(u32.GetWindowLongPtrW(shell.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)

    def saved():
        return dict(line.split("=", 1) for line in shell.state.read_text().split() if "=" in line)
    assert until(ready, 40)
    was, top = rect(shell.hwnd), on_top()
    evaluate(shell.debug_port, "setSmallWindow(true)")
    assert until(lambda: rect(shell.hwnd)[3] < 520 and on_top()), rect(shell.hwnd)
    small = rect(shell.hwnd)
    assert small[2] < was[2] and u32.IsWindowVisible(shell.hwnd)
    # the whole window's own place is what a new start gets
    got = until(lambda: saved() if "mini_w" in saved() else None)
    assert (int(got["x"]), int(got["y"]), int(got["w"]), int(got["h"])) == was and int(got["mini_w"]) == small[2]
    u32.SetWindowPos(shell.hwnd, 0, small[0] - 60, small[1] - 40, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
    evaluate(shell.debug_port, "setSmallWindow(false)")
    assert until(lambda: rect(shell.hwnd) == was and on_top() == top), rect(shell.hwnd)
    evaluate(shell.debug_port, "setSmallWindow(true)")                          # it remembers its own place
    assert until(lambda: rect(shell.hwnd) == (small[0] - 60, small[1] - 40, *small[2:]) and on_top()), rect(shell.hwnd)
    # the queue folds out upwards here, in the lower half of the screen, and in again
    x, y, w, h = rect(shell.hwnd)
    evaluate(shell.debug_port, "setSmallList('next')")
    assert until(lambda: rect(shell.hwnd)[3] > h + 100), rect(shell.hwnd)
    out = rect(shell.hwnd)
    assert (out[0], out[1] + out[3], out[2]) == (x, y + h, w) and out[1] >= 0
    got = until(lambda: saved() if "mini_list_h" in saved() else None)
    assert int(got["mini_h"]) == h
    evaluate(shell.debug_port, "setSmallList('')")
    assert until(lambda: rect(shell.hwnd) == (x, y, w, h)), rect(shell.hwnd)
    evaluate(shell.debug_port, "setSmallList('next')")
    assert until(lambda: rect(shell.hwnd) == out)
    evaluate(shell.debug_port, "setSmallWindow(false)")                         # whole again from there too
    assert until(lambda: rect(shell.hwnd) == was)
    got = until(lambda: saved() if saved().get("mini_h") == str(h) else None)
    assert got and int(got["mini_y"]) == y


def test_it_opens_where_it_was_and_never_off_screen(app, tmp_path):
    state = tmp_path / "window.state"
    state.write_text("x=140\ny=120\nw=900\nh=700\nmaximized=0\non_top=0\n")
    s = Shell(way_in(app.url), tmp_path)
    assert rect(s.hwnd) == (140, 120, 900, 700)
    s.quit()
    assert s.proc.returncode == 0
    state.write_text("x=-30000\ny=-30000\nw=900\nh=700\nmaximized=0\non_top=0\n")
    s = Shell(way_in(app.url), tmp_path)
    x, y, _, _ = rect(s.hwnd)
    assert x > -3000 and y > -3000, "a position from an unplugged monitor was kept"
    s.quit()


def test_python_no_longer_hosts_any_window():
    root = Path(__file__).resolve().parent.parent / "app"
    for py in root.glob("*.py"):
        text = py.read_text(encoding="utf-8")
        assert "import webview" not in text and "from webview" not in text, py.name


def test_the_old_position_carries_over(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", tmp_path)
    window.AppWindow("http://x", {"window": {"w": 1000, "h": 800, "x": 10, "y": None,
                                             "on_top": True, "maximized": False}})
    text = (tmp_path / "window.state").read_text()
    assert "w=1000" in text and "x=10" in text and "on_top=1" in text and "y=" not in text
