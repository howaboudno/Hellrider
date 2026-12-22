"""Hellrider bootstrap: engine, integrations, uvicorn, tray, own window.

    python -m app.main [--port 8787] [--open] [--browser] [--no-tray]
                       [--no-audio] [--data DIR] [--window] [--background] [--root DIR]

run.bat starts this with pythonw.exe (--background): no console window, only
the tray icon and Hellrider's own window. Everything that used to go to the
console is in logs/hellrider.log, which the UI serves at /logs/hellrider.log
(Diagnostics -> Open full log). See docs/architecture.md for the start-up
sequence and the object graph built here.
"""

import argparse
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from . import APP_NAME, VERSION, paths, storage
from .logging_setup import attach_ring_log, has_console, setup_logging

log = logging.getLogger("main")


def lan_ip() -> str:
    """Best-effort LAN IP; no packets are sent (UDP connect only routes)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.168.255.255", 1))
            ip = s.getsockname()[0]
        finally:
            s.close()
        if not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 53))
            ip = s.getsockname()[0]
        finally:
            s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def write_qr(url: str) -> None:
    try:
        import qrcode
        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(url)
        qr.make(fit=True)
        qr.make_image(fill_color="#e8edf2", back_color="#161a1f").save(paths.QR_PNG)
    except Exception as e:
        log.warning("QR PNG generation failed: %s", e)
        return
    if not has_console():
        return                      # background launch: the PNG is the only output
    try:
        qr.print_ascii(invert=True)  # needs a UTF-8 console; PNG is the fallback
    except Exception:
        print(f"(console cannot draw the QR — open Settings in the UI or scan "
              f"data\\qr.png; the phone URL is {url})")


def open_ui(url: str, port: int, local_clients=None) -> None:
    """Open the UI in a NEW window of the default browser once the server is
    answering. Runs on its own thread so the tray is never held up.

    If a tab from before the restart reconnects within a few seconds, no new
    window is opened: every run.bat used to add one, and a browser with a
    dozen Hellrider tabs each streaming meters is how the RAM went."""
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.15)
    if local_clients is not None:
        settle = time.monotonic() + 4.0     # old tabs retry within 1-5 s
        while time.monotonic() < settle:
            if local_clients() > 0:
                log.info("a Hellrider tab from before the restart is back - "
                         "not opening another window")
                return
            time.sleep(0.25)
    fresh = f"{url}/?t={int(time.time())}"  # a new URL is never a cached page
    from .winutil import default_browser
    browser = default_browser()
    if browser:
        try:
            subprocess.Popen(browser + [fresh], close_fds=True,
                             creationflags=subprocess.DETACHED_PROCESS
                             | subprocess.CREATE_NEW_PROCESS_GROUP)
            log.info("opened UI in a new %s window", os.path.basename(browser[0]))
            return
        except OSError as e:
            log.warning("could not launch %s (%s) - using the default handler",
                        browser[0], e)
    import webbrowser
    webbrowser.open(fresh, new=1)


def late_devices(engine, tries: int = 6, every: float = 10.0) -> None:
    """Started with Windows: a sound device that was not there yet is not in
    PortAudio's list either, and only restarting the engine reads that again."""
    for _ in range(tries):
        time.sleep(every)
        if all(st["state"] == "ok" for st in engine.dev_state.values()):
            return
        log.info("not every sound device was there yet - looking again")
        engine.restart()


def detach_console() -> None:
    """Background launch: make sure no console window belongs to us. The venv
    launcher of Python 3.13.0 starts the console interpreter even for
    pythonw.exe, so a window can appear although run.bat asked for none.

    Call this AFTER the log file is open. Freeing the console recycles its
    (low) handle values, and PortAudio's initialisation then closes one of
    them - if the log file had been given that value it died with it
    ("Bad file descriptor" on every later record; reproduced 2 runs in 3).
    Loading PortAudio right here, before anything else is opened, makes that
    stray close land on nothing."""
    os.environ["HELLRIDER_BACKGROUND"] = "1"
    sys.stdout = sys.stderr = None  # print() becomes a no-op, nothing writes to a dead handle
    try:
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        nul = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):        # C runtime fds must not keep console handles
            try:
                os.dup2(nul, fd)
            except OSError:
                pass
        os.close(nul)
        if k32.GetConsoleWindow():
            k32.FreeConsole()       # the window closes if we were its only process
        hnul = msvcrt.get_osfhandle(1)
        for sh in (-10, -11, -12):  # STD_INPUT/OUTPUT/ERROR_HANDLE -> NUL as well
            k32.SetStdHandle(ctypes.c_uint(sh & 0xFFFFFFFF), ctypes.c_void_p(hnul))
    except Exception:
        pass
    try:
        import sounddevice  # noqa: F401  (see docstring)
    except Exception:
        pass


def startup_folder() -> Path:
    return (Path(os.environ["APPDATA"]) / "Microsoft" / "Windows"
            / "Start Menu" / "Programs" / "Startup")


TASK = "Hellrider"
TASK_KEPT = "logon-task-before.xml"      # in data/: whose task a test version took over


def starter(boot: bool = True) -> tuple[str, str, str]:
    """(program, arguments, folder) that start this Hellrider with no console."""
    if paths.INSTALLED and (paths.HOME / "Hellrider.exe").exists():
        return str(paths.HOME / "Hellrider.exe"), "--boot" if boot else "", str(paths.HOME)
    return str(Path(sys.base_prefix) / "pythonw.exe"), f'"{paths.ROOT / "tools" / "boot.pyw"}"', str(paths.ROOT)


def is_test_version() -> bool:
    return paths.build().get("channel", "stable") != "stable"


def logon_task(enabled: bool) -> bool:
    """A Task Scheduler task at logon. Windows runs it at once, while it holds
    the Startup folder back (48-77 s measured). Needs no administrator.
    -> whether it is as asked."""
    kept = paths.DATA / TASK_KEPT
    remove = "Unregister-ScheduledTask -TaskName $env:HR_TASK -Confirm:$false -ErrorAction SilentlyContinue;"
    keep = ""
    if is_test_version():                # borrow the task; give it back when switched off
        keep = ("$old = Get-ScheduledTask -TaskPath '\\' -TaskName $env:HR_TASK -ErrorAction SilentlyContinue;"
                "if ($old -and -not (Test-Path -LiteralPath $env:HR_KEPT) -and"
                " \"$(@($old.Actions)[0].Execute)\" -ne $env:HR_TARGET) {"
                " [IO.File]::WriteAllText($env:HR_KEPT, (Export-ScheduledTask -TaskPath '\\' -TaskName $env:HR_TASK)) };")
        remove = ("$now = Get-ScheduledTask -TaskPath '\\' -TaskName $env:HR_TASK -ErrorAction SilentlyContinue;"
                  "if ($now -and \"$(@($now.Actions)[0].Execute)\" -ne $env:HR_TARGET) { exit 0 };"   # not ours
                  + remove +
                  "if (Test-Path -LiteralPath $env:HR_KEPT) {"
                  " Register-ScheduledTask -TaskName $env:HR_TASK -Xml ([IO.File]::ReadAllText($env:HR_KEPT)) -Force | Out-Null;"
                  " Remove-Item -LiteralPath $env:HR_KEPT };")
    target, arguments, folder = starter()
    create = (keep + "$ErrorActionPreference = 'Stop';"
              "$u = \"$env:USERDOMAIN\\$env:USERNAME\";"
              "$a = New-ScheduledTaskAction -Execute $env:HR_TARGET -Argument $env:HR_ARGS -WorkingDirectory $env:HR_ROOT;"
              "$t = New-ScheduledTaskTrigger -AtLogOn -User $u;"
              # -Priority 4: a task is otherwise run at below-normal priority, and what it starts inherits that
              "$s = New-ScheduledTaskSettingsSet -Priority 4 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries"
              " -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew;"
              "$p = New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Limited;"
              "Register-ScheduledTask -TaskName $env:HR_TASK -Action $a -Trigger $t -Settings $s -Principal $p"
              " -Description 'Starts Hellrider, which runs the GoXLR' -Force | Out-Null")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", create if enabled else remove],
                       capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
                       env=dict(os.environ, HR_TASK=TASK, HR_TARGET=target, HR_ARGS=arguments,
                                HR_ROOT=folder, HR_KEPT=str(kept)))
    if enabled and r.returncode:
        log.warning("no logon task (%s) - using the Startup folder", (r.stderr or "").strip()[:200])
        return False
    return True


def apply_autostart(enabled: bool) -> None:
    """Start with Windows: the logon task, or the Startup folder where Windows
    refuses one. Only the real install makes a task (never a dev or test copy)."""
    real = paths.is_real()
    if real and logon_task(enabled) and enabled:
        startup_entry(False)
        log.info("starts with Windows (logon task)")
        return
    startup_entry(enabled)


def startup_entry(enabled: bool) -> None:
    """A Startup-folder shortcut to pythonw.exe running
    tools/boot.pyw, so a boot opens no console. It used to be a batch file with
    `start "" /min run.bat`, which runs under `cmd /K` and leaves the prompt
    open; that file is removed here whichever way the switch goes."""
    startup = startup_folder()
    (startup / "Hellrider.bat").unlink(missing_ok=True)
    link = startup / "Hellrider.lnk"
    if not enabled:
        link.unlink(missing_ok=True)
        log.info("autostart disabled")
        return
    target, arguments, folder = starter()
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:HR_LINK);"
              "$s.TargetPath = $env:HR_TARGET; $s.Arguments = $env:HR_ARGS;"
              "$s.WorkingDirectory = $env:HR_ROOT; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW,
                   env=dict(os.environ, HR_LINK=str(link), HR_TARGET=target, HR_ARGS=arguments, HR_ROOT=folder))
    log.info("autostart enabled (%s)", link)


RESUME_S = 120          # a restart that takes longer than this is a new start


def take_resume() -> dict:
    """What a restart of Hellrider left for the next run (the bot's channel)."""
    f = paths.DATA / "restart.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        f.unlink()
        return d if time.time() - float(d.get("t", 0)) < RESUME_S else {}
    except (OSError, ValueError, TypeError):
        return {}


# Waits until the old Hellrider has gone (ending it after 25 s), then starts the new one.
_RELAUNCH = (
    "import ctypes, subprocess, sys, time\n"
    "k = ctypes.windll.kernel32\n"
    "h = k.OpenProcess(0x00100001, False, int(sys.argv[1]))\n"
    "if h:\n"
    "    if k.WaitForSingleObject(h, 25000):\n"
    "        k.TerminateProcess(h, 1); k.WaitForSingleObject(h, 5000)\n"
    "    k.CloseHandle(h)\n"
    "time.sleep(1.0)\n"
    "subprocess.Popen(sys.argv[2:], close_fds=True, creationflags=0x08000000)\n")


def relaunch_command() -> list[str]:
    """This very Hellrider again: same interpreter, same arguments (data folder,
    port, edition), minus "Windows has only just started"."""
    return [sys.executable, "-m", "app.main"] + [a for a in sys.argv[1:] if a != "--boot"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-tray", action="store_true")
    ap.add_argument("--open", action="store_true", help="open the UI on start")
    ap.add_argument("--no-audio", action="store_true",
                    help="dev: never open audio devices (UI/API only)")
    ap.add_argument("--data", default=None, help="dev: use another data folder")
    ap.add_argument("--browser", action="store_true",
                    help="use the default browser instead of Hellrider's own window")
    ap.add_argument("--window", action="store_true",
                    help="force the own window even in dev (--no-audio) mode")
    ap.add_argument("--background", action="store_true",
                    help="run.bat: no console; detach from one if we were given it")
    ap.add_argument("--boot", action="store_true",
                    help="tools/boot.pyw: Windows has only just started")
    ap.add_argument("--root", default=None,
                    help="run.bat: install folder, so tools/stop.ps1 can recognise "
                         "the process by its command line (otherwise ignored)")
    ap.add_argument("--lite", action="store_true",
                    help="Lite edition: the voice changer, the soundboard and the Windows "
                         "mixer only - no YouTube Music, no Discord bot, no GoXLR link, no "
                         "session routines (a file named lite.flag beside run.bat does the same)")
    args = ap.parse_args()
    if args.no_audio:
        os.environ["HELLRIDER_NO_AUDIO"] = "1"
    if args.data:
        paths.use_data_dir(args.data)
    if args.background:
        os.environ["HELLRIDER_BACKGROUND"] = "1"   # no console handler, even now

    # Audio callbacks are Python: a thread hogging the GIL holds them up for
    # a whole switch interval (default 5 ms - one 256-sample block). Make it
    # 1 ms so the callbacks get the GIL promptly under load (bot, WebView2).
    sys.setswitchinterval(0.001)

    paths.ensure_dirs()
    setup_logging()                 # the log must be open BEFORE the console goes
    try:
        from . import icon
        icon.write_files()          # static/icon.png + .ico (favicon, window, tray)
    except Exception as e:
        log.warning("icon files: %s", e)
    attach_ring_log()
    if args.background:
        detach_console()
    log.info("%s v%s starting", APP_NAME, VERSION)

    settings = storage.read_settings(paths.SETTINGS_JSON)
    port = int(args.port or settings["port"])                # --port never persists
    from . import single
    if not single.first(port, show=args.open and not args.boot):
        return
    if settings.get("autostart") and (startup_folder() / "Hellrider.bat").exists():
        try:
            apply_autostart(True)        # replace the old batch file: no prompt at the next boot
        except Exception as e:
            log.warning("could not update the autostart entry: %s", e)
    storage.write_settings(paths.SETTINGS_JSON, settings)   # fill in new defaults

    # Lite: what a friend without a GoXLR, a music bot or a Stream Deck needs.
    lite = bool(args.lite or os.environ.get("HELLRIDER_LITE")
                or (paths.ROOT / "lite.flag").exists())

    # The GoXLR first: its sound only fully works once something talks to it.
    # (What its Music fader does to YouTube Music is filled in further down.)
    goxlr, native = None, False
    if not lite:
        from .goxlr_native.link import NativeLink, full_size_only, sim_folder, use_native
        native = use_native(settings.get("goxlr"))
        if native and not sim_folder() and full_size_only():
            native = False
            log.info("full-size GoXLR: the GoXLR Utility runs it")
        if native:
            goxlr = NativeLink(settings.get("goxlr"))

    from .engine.engine import Engine
    engine = Engine(settings)
    engine.state_extras["edition"] = "lite" if lite else "full"
    engine.start()
    if args.boot and not args.no_audio:
        threading.Thread(target=late_devices, args=(engine,), name="late-devices", daemon=True).start()
    if lite:
        log.info("Lite edition: music, bot, GoXLR link and session routines are off")

    from .hotkeys import HotkeyManager
    hotkeys = HotkeyManager(engine)
    hk = settings["hotkeys"]
    err = hotkeys.rebuild(hk["enabled"], hk["bindings"])
    if err:
        log.error("hotkeys: %s", err)

    ip = lan_ip()
    lan_url = f"http://{ip}:{port}"
    local_url = f"http://127.0.0.1:{port}"

    ytm = bot = search = routines = runner = launcher = account = None

    if not lite:
        from .ytmusic import YTMusic

        def save_token(tok):
            engine.settings.setdefault("music", {})["token"] = tok
            engine.music.cfg["token"] = tok
            storage.write_settings(paths.SETTINGS_JSON, engine.settings)

        own_player = engine.music.cfg["player"] == "builtin" and not lite
        from .ytmusic import unlock_play
        resume_file = str(paths.DATA / "ytm_resume.json")      # the song a play resumes
        try:
            if paths.is_real() and not own_player:           # the real install, not a --data dev/test copy
                unlock_play(resume_file=resume_file)
        except Exception as e:
            log.warning("could not check YouTube Music Desktop's settings: %s", e)
        player = None
        if own_player:
            from .player import HostedMusic, PageAccount, Player
            player = Player(paths.DATA)
            player.set_home(engine.music.cfg["device"])       # where the bot listens
            ytm = HostedMusic(player, on_change=engine._bump, resume_file=resume_file)
        else:
            ytm = YTMusic(settings.get("music", {}).get("token"), save_token, on_change=engine._bump,
                          resume_file=resume_file)
        engine.ytm = ytm
        ytm.on_volume = lambda vol, muted: engine.music.set_source_volume(vol, muted)
        ytm.pin_volume = 100 if settings.get("music", {}).get("monitor") else None

        from .discordbot import DiscordMusicBot
        bot = DiscordMusicBot(engine, settings.get("discord"), on_change=engine._bump,
                              resume=take_resume().get("bot"))
        engine.bot = bot

        # GoXLR Utility: the Music fader / its mute button drive YouTube Music
        from .goxlr import GoXLRLink
        _vol_last = {"t": 0.0, "pending": None, "timer": None}

        def fader_volume(pct: int):
            """Coalesce fader moves: the companion server rate-limits commands."""
            _vol_last["pending"] = pct
            if _vol_last["timer"] is not None:
                return
            wait = max(0.0, (0.35 if ytm.source == "desktop" else 0.05) - (time.monotonic() - _vol_last["t"]))

            def fire():
                _vol_last["timer"] = None
                _vol_last["t"] = time.monotonic()
                v = _vol_last["pending"]
                _vol_last["pending"] = None
                if v is not None and ytm.token:
                    ytm.command("setVolume", int(v))
            _vol_last["timer"] = threading.Timer(wait, fire)
            _vol_last["timer"].daemon = True
            _vol_last["timer"].start()

        def fader_mute(muted: bool):
            if ytm.token:
                # not on the GoXLR's own thread: the answer can take a while
                threading.Thread(target=ytm.command, args=("mute" if muted else "unmute",), daemon=True).start()

        if native:
            goxlr.on_volume, goxlr.on_mute, goxlr.on_change = fader_volume, fader_mute, engine._bump
            goxlr.configure({})          # have it report where the fader is
        else:
            goxlr = GoXLRLink(settings.get("goxlr"), on_volume=fader_volume, on_mute=fader_mute,
                              on_change=engine._bump)
        engine.goxlr = goxlr

        # v2.0: search + recents, session routines, startup manager
        from .ytsearch import Search
        from .routines import RoutineStore, Runner
        from .launcher import Launcher
        search = Search()
        ytm.on_track = search.note_playing
        from .ytaccount import Account
        account = Account(paths.DATA / "google.json", on_change=ytm._touch)
        if player is not None:
            account = PageAccount(ytm, account)
        ytm.account = account
        from .ytfollowed import Followed
        ytm.followed = Followed(paths.DATA / "playlists_followed.json", on_change=ytm._touch)
        from .ytlibrary import Library
        ytm.library = Library(paths.DATA, on_change=ytm._touch, player=player)
        if not os.environ.get("HELLRIDER_NO_AUDIO"):
            ytm.library.start()
        routines = RoutineStore()
        runner = Runner(engine, ytm=ytm, bot=bot, goxlr=goxlr, search=search)
        launcher = Launcher(settings.get("launcher"), native_goxlr=native, own_player=own_player)
        engine.state_extras["routine"] = runner.snapshot
        engine.state_extras["launcher"] = launcher.snapshot
        if not os.environ.get("HELLRIDER_NO_AUDIO"):
            launcher.start_all()

    from .mixer import Mixer
    mixer = Mixer(player=getattr(ytm, "player", None))        # both editions: the Windows mixer
    engine.state_extras["urls"] = {"lan": lan_url, "local": local_url, "port": port}   # phone / Stream Deck base

    from .updater import Updater
    updater = Updater(on_change=engine._bump)
    engine.state_extras["update"] = updater.snapshot

    from .api import create_app
    extras = {
        "updater": updater,
        "hotkeys": hotkeys,
        "apply_autostart": apply_autostart,
        "lan_url": lan_url,
        "ytm": ytm,
        "bot": bot,
        "goxlr": goxlr,
        "search": search, "mixer": mixer, "routines": routines, "runner": runner,
        "launcher": launcher, "lan_ip": ip, "account": account,
    }
    app = create_app(engine, extras)
    if ip.startswith("127."):            # no network yet: the phone's address comes later
        def late_network():
            for _ in range(60):
                time.sleep(5)
                now = lan_ip()
                if not now.startswith("127."):
                    url = f"http://{now}:{port}"
                    extras.update(lan_url=url, lan_ip=now)
                    engine.state_extras["urls"] = {"lan": url, "local": local_url, "port": port}
                    write_qr(url)
                    log.info("phone: %s", url)
                    return
        threading.Thread(target=late_network, name="late-network", daemon=True).start()

    done = threading.Event()                          # shutting down
    import uvicorn
    # log_config=None: uvicorn logs through the root logger (our file), not a
    # handler on sys.stderr - there is no stderr when launched by pythonw.exe.
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning",
                            log_config=None, ws_ping_interval=20, ws_ping_timeout=20)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="uvicorn", daemon=True).start()

    if getattr(ytm, "player", None) and (not os.environ.get("HELLRIDER_NO_AUDIO") or os.environ.get("HELLRIDER_PLAYER")):
        # last, and a moment later: the GoXLR, the engine and the page go first
        ytm.player.status = "starting"                # so a key pressed right now waits for it
        threading.Timer(2.0, lambda: None if done.is_set() else ytm.player.start()).start()

    log.info("UI: %s  phone: %s  (%s)", local_url, lan_url,
             "console" if has_console() else "background, no console")
    if has_console():
        print()
        print("=" * 60)
        print(f"  {APP_NAME} is running")
        print(f"  This PC:  {local_url}")
        print(f"  Phone:    {lan_url}   (same Wi-Fi, scan the QR below)")
        print("=" * 60)
        print()
    write_qr(lan_url)

    from . import window as appwindow
    use_window = (not args.browser and not args.no_tray
                  and (args.window or not os.environ.get("HELLRIDER_NO_AUDIO"))
                  and appwindow.available())
    if args.open and not use_window:
        threading.Thread(target=open_ui,
                         args=(local_url, port, app.state.hub.local_clients),
                         name="open-ui", daemon=True).start()

    def shutdown():
        if done.is_set():           # tray Quit and the window loop's finally both call this
            return
        done.set()
        log.info("shutting down")
        mixer.stop()
        updater.stop()
        for part in (goxlr, bot, ytm, ytm and ytm.library):            # None in the Lite edition
            if part is not None:
                part.stop()
        hotkeys.stop()
        engine.stop()
        server.should_exit = True

    holder = {"tray": None}

    def restart_app(relaunch: bool = True):
        """Quit everything - engine, bot, server, window, tray - and start again.
        The bot goes back into the channel it was in. relaunch=False: something
        else starts the next one (tools/apply_update.py)."""
        def go():
            log.info("restarting Hellrider" if relaunch else "quitting for the update")
            back = bot.wanted if (bot is not None and not bot.parked and bot.joined) else None
            try:
                storage.atomic_write_json(paths.DATA / "restart.json", {"bot": back, "t": time.time()})
            except Exception as e:
                log.warning("restart: %s", e)
            env = dict(os.environ)
            if sys.prefix != sys.base_prefix and "__PYVENV_LAUNCHER__" not in env:
                env["__PYVENV_LAUNCHER__"] = str(Path(sys.prefix) / "Scripts" / Path(sys.executable).name)
            if relaunch:
                subprocess.Popen([sys.executable, "-c", _RELAUNCH, str(os.getpid()), *relaunch_command()],
                                 cwd=str(paths.ROOT), env=env, close_fds=True,
                                 creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
            time.sleep(0.5)                 # the answer to the button still has to get out
            if holder["tray"] is not None:
                holder["tray"].stop()       # the main thread then quits as with tray > Quit
            else:
                shutdown()
                time.sleep(1.0)
                os._exit(0)
        threading.Thread(target=go, name="restart-app", daemon=True).start()

    extras["restart_app"] = restart_app
    if paths.is_real() or os.environ.get("HELLRIDER_UPDATE_API"):
        updater.start()

    def set_safe_mode(on: bool):
        engine.settings["safe_mode"] = bool(on)
        storage.write_settings(paths.SETTINGS_JSON, engine.settings)
        threading.Thread(target=engine.restart, daemon=True).start()

    if args.no_tray:
        try:
            while True:
                threading.Event().wait(3600)
        except KeyboardInterrupt:
            shutdown()
        return

    from .tray import Tray
    if use_window:
        # The window is its own program: it stays responsive whatever happens
        # here. Closing it hides it (tray -> Open UI brings it back); Quit ends both.
        def browser_instead():
            threading.Thread(target=open_ui, args=(local_url, port), name="open-ui",
                             daemon=True).start()

        win = appwindow.AppWindow(f"{local_url}/?t={int(time.time())}", engine.settings,
                                  on_failed=browser_instead)
        extras["show_window"] = win.show
        tray = holder["tray"] = Tray(engine, local_url, on_quit=shutdown, on_safe_mode=set_safe_mode,
                                     on_open=win.show, on_restart=restart_app)
        win.open()
        try:
            tray.run()              # blocks until Quit
        except KeyboardInterrupt:
            shutdown()
        finally:
            win.close()
        return

    tray = holder["tray"] = Tray(engine, local_url, on_quit=shutdown, on_safe_mode=set_safe_mode,
                                 on_restart=restart_app)
    try:
        tray.run()  # blocks until Quit (closing the browser never stops the app)
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
