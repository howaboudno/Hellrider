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

from . import APP_NAME, VERSION, deckplugin, guard, oldgoogle, ownlevel, paths, storage
from .logging_setup import attach_ring_log, has_console, setup_logging

log = logging.getLogger("main")


def open_ui(url, port: int, local_clients=None) -> None:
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
    fresh = url()                           # lets it in once (app/guard.py)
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
    return paths.is_test()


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

    plain = storage.has_plain(paths.SETTINGS_JSON)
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
    moved = "device" in (settings.get("music") or {})       # from before 4.6: the music leaves the Game channel
    storage.drop_old(settings)
    storage.write_settings(paths.SETTINGS_JSON, settings)   # fill in new defaults, encrypt the token
    if not plain:                    # else after the update has proved itself (updater.py)
        storage.seal_copies(paths.DATA)
    keys = guard.Keys(paths.DATA)

    # Lite: what a friend without a GoXLR, a music bot or a Stream Deck needs.
    lite = bool(args.lite or os.environ.get("HELLRIDER_LITE")
                or (paths.ROOT / "lite.flag").exists())

    # The GoXLR first: its sound only fully works once something talks to it.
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

    local_url = f"http://127.0.0.1:{port}"

    def way_in() -> str:
        return f"{local_url}/enter?t={keys.ticket()}"

    equalizer = None
    ytm = bot = search = routines = programs = hue = runner = launcher = account = None

    if not lite:
        from .player import HostedMusic, PageAccount, Player
        player = Player(paths.DATA)
        player.set_home(ownlevel.HOME)       # the GoXLR's Music channel; without one, Windows' default
        ytm = HostedMusic(player, on_change=engine._bump,
                          resume_file=str(paths.DATA / "ytm_resume.json"))       # the song a play resumes
        engine.ytm = ytm
        engine.music.pid_of = lambda: player.process      # what the bot's copy is recorded from
        player.on_browser = lambda: threading.Thread(target=engine.follow_music, name="music-follow", daemon=True).start()

        from .discordbot import DiscordMusicBot
        bot = DiscordMusicBot(engine, settings.get("discord"), on_change=engine._bump,
                              resume=take_resume().get("bot"))
        engine.bot = bot

        if not native:
            from .goxlr import GoXLRLink
            goxlr = GoXLRLink(settings.get("goxlr"))
        ytm.own = own = ownlevel.OwnLevel(player, lambda: engine.music, settings.get("music"), goxlr)

        def level_saved():
            engine.settings["music"] = {**engine.settings["music"], **own.saved()}
            engine._bump()
        own.on_change = level_saved
        from .equalizer import Equalizer
        equalizer = Equalizer(paths.DATA / "eq.json", player)
        equalizer.on_change = engine._bump
        ytm.on_eq = lambda said: engine.music.eq.follow(said)
        engine.state_extras["eq"] = lambda: {"on": equalizer.on, "preset": equalizer.preset}

        def goxlr_moved():
            own.keep()
            ytm._touch()                 # the fader is the music's level: the player shows it
            engine._bump()
        goxlr.on_change = goxlr_moved
        own.keep()
        engine.goxlr = goxlr

        # v2.0: search + recents, session routines, startup manager
        from .ytsearch import Search
        from .hue import Hue
        from .programs import Programs
        from .routines import RoutineStore, Runner
        from .launcher import Launcher
        search = Search()
        ytm.on_track = search.note_playing
        ytm.account = account = PageAccount(ytm)
        ytm.pinned = list(settings["music"].get("pinned") or [])
        from .ytfollowed import Followed
        ytm.followed = Followed(paths.DATA / "playlists_followed.json", on_change=ytm._touch)
        from .ytlibrary import Library
        ytm.library = Library(paths.DATA, on_change=ytm._touch, player=player)
        if not os.environ.get("HELLRIDER_NO_AUDIO"):
            ytm.library.start()
        routines, programs, hue = RoutineStore(), Programs(), Hue()
        runner = Runner(engine, ytm=ytm, bot=bot, goxlr=goxlr, search=search, programs=programs, hue=hue)
        launcher = Launcher(settings.get("launcher"), native_goxlr=native)
        engine.state_extras["routine"] = runner.snapshot
        engine.state_extras["launcher"] = launcher.snapshot
        if not os.environ.get("HELLRIDER_NO_AUDIO"):
            launcher.start_all()

    from .mixer import PLAYER, Mixer
    mixer = Mixer(player=getattr(ytm, "player", None), own=getattr(ytm, "own", None))        # both editions
    from .listen import Listening
    listening = Listening(mixer, goxlr)
    mixer.on_listening = engine._bump
    engine.state_extras["output"] = listening.snapshot
    if moved and (mixer.rules().get(PLAYER) or {}).get("output_name", "").startswith("Game ("):
        mixer.set_rule(PLAYER, remove=True)

    from .hotkeys import HotkeyManager
    hotkeys = HotkeyManager(engine, ytm=ytm, mixer=mixer, goxlr=goxlr)
    if not args.no_audio:
        hotkeys.rebuild(settings["hotkeys"]["enabled"], settings["hotkeys"]["bindings"])

    from .updater import Updater
    updater = Updater(on_change=engine._bump)
    engine.state_extras["update"] = updater.snapshot

    holder = {"tray": None}
    from .phones import Phones
    phones = Phones(paths.DATA, port + 1)

    def phone_added(name):
        said = f"“{name}” can now control Hellrider. Not yours? Block it under Settings > System > Phones."
        engine.notify({"type": "phone", "message": said})
        if holder["tray"] is not None:
            holder["tray"].tell("New phone paired", said)
    phones.on_added = phone_added

    from .api import create_app
    extras = {
        "updater": updater,
        "hotkeys": hotkeys,
        "apply_autostart": apply_autostart,
        "port": port, "keys": keys, "phones": phones,
        "ytm": ytm,
        "bot": bot,
        "goxlr": goxlr,
        "search": search, "mixer": mixer, "listening": listening, "equalizer": equalizer, "routines": routines, "runner": runner, "programs": programs, "hue": hue,
        "launcher": launcher, "account": account,
    }
    app = create_app(engine, extras)
    done = threading.Event()                          # shutting down
    import uvicorn
    # log_config=None: uvicorn logs through the root logger (our file), not a
    # handler on sys.stderr - there is no stderr when launched by pythonw.exe.
    # This PC only. Never another address: app/guard.py counts on it.
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None,
                            ws_ping_interval=20, ws_ping_timeout=20, ws_max_size=65536,
                            proxy_headers=False, server_header=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="uvicorn", daemon=True).start()

    if getattr(ytm, "player", None) and (not os.environ.get("HELLRIDER_NO_AUDIO") or os.environ.get("HELLRIDER_PLAYER")):
        # last, and a moment later: the GoXLR, the engine and the page go first
        ytm.player.status = "starting"                # so a key pressed right now waits for it
        threading.Timer(2.0, lambda: None if done.is_set() else ytm.player.start()).start()

    log.info("UI: %s  (%s)", local_url, "console" if has_console() else "background, no console")
    if has_console():
        print(f"{APP_NAME} is running. Open it here: {way_in()}")
    if paths.is_real():
        deckplugin.give_key(keys["deck"], port)
        deckplugin.give_look(settings.get("deck"))
        oldgoogle.later(paths.DATA, revoke=not is_test_version())
        from . import pins
        tidy_pins = threading.Timer(10.0, pins.repair)      # not while everything starts
        tidy_pins.daemon = True
        tidy_pins.start()
        from . import leftovers                             # after the update has checked this version and tidied up
        tidy_old = threading.Timer(40.0, lambda: leftovers.tidy(bool(engine.settings.get("autostart")), apply_autostart))
        tidy_old.daemon = True
        tidy_old.start()
    (paths.DATA / "qr.png").unlink(missing_ok=True)      # the phone's address, up to 4.2

    from . import window as appwindow
    use_window = (not args.browser and not args.no_tray
                  and (args.window or not os.environ.get("HELLRIDER_NO_AUDIO"))
                  and appwindow.available())
    if args.open and not use_window:
        threading.Thread(target=open_ui,
                         args=(way_in, port, app.state.hub.local_clients),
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
            threading.Thread(target=open_ui, args=(way_in, port), name="open-ui",
                             daemon=True).start()

        win = appwindow.AppWindow(way_in, engine.settings,
                                  on_failed=browser_instead)
        extras["show_window"] = win.show
        tray = holder["tray"] = Tray(engine, way_in, on_quit=shutdown, on_safe_mode=set_safe_mode,
                                     on_open=win.show, on_restart=restart_app)
        win.open()
        try:
            tray.run()              # blocks until Quit
        except KeyboardInterrupt:
            shutdown()
        finally:
            win.close()
        return

    tray = holder["tray"] = Tray(engine, way_in, on_quit=shutdown, on_safe_mode=set_safe_mode,
                                 on_restart=restart_app)
    try:
        tray.run()  # blocks until Quit (closing the browser never stops the app)
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
