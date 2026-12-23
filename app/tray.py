"""System tray launcher (§11): icon colour mirrors engine status."""

import logging
import os
import threading
import time
import webbrowser

from PIL import Image

from . import paths

log = logging.getLogger("tray")

def make_icon(status: str) -> Image.Image:
    """The d20 with a status dot (green ok, amber setup/reconnecting, red error)."""
    from . import icon
    return icon.with_status(icon.base(64), status)


class Tray:
    def __init__(self, engine, url, on_quit, on_safe_mode, on_open=None, on_restart=None):
        self.on_restart = on_restart    # quit everything and start again
        self.engine = engine
        self.url = url                  # fn() -> an address that lets a browser in, once
        self.on_quit = on_quit
        self.on_safe_mode = on_safe_mode
        self.on_open = on_open          # show the app window (None = open a browser)
        self.icon = None

    def tell(self, title: str, text: str) -> None:
        """A notification of Windows itself, wherever the user is."""
        try:
            if self.icon is not None:
                self.icon.notify(text, title)
        except Exception as e:
            log.info("no notification: %s", e)

    def run(self):
        """Blocks on the main thread until Quit."""
        import pystray

        def open_ui(icon, item):
            if self.on_open:
                self.on_open()
            else:
                webbrowser.open(self.url())

        def restart(icon, item):
            threading.Thread(target=self.engine.restart, daemon=True).start()

        def restart_all(icon, item):
            if self.on_restart:
                self.on_restart()

        def safe_mode(icon, item):
            self.on_safe_mode(not self.engine.settings["safe_mode"])

        def is_safe(item):
            return bool(self.engine.settings["safe_mode"])

        def open_data(icon, item):
            os.startfile(paths.DATA)

        def open_log(icon, item):
            if paths.LOG_FILE.exists():
                os.startfile(paths.LOG_FILE)

        def quit_(icon, item):
            icon.stop()

        menu = pystray.Menu(
            pystray.MenuItem("Open UI", open_ui, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Restart engine", restart),
            pystray.MenuItem(f"Restart {paths.name()}", restart_all),
            pystray.MenuItem("Safe mode", safe_mode, checked=is_safe),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Open data folder", open_data),
            pystray.MenuItem("Open log", open_log),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"Quit {paths.name()}", quit_),
        )
        self.icon = pystray.Icon("hellrider", make_icon(self.engine.status),
                                 paths.name(), menu)

        def updater():
            last = None
            while True:
                time.sleep(2.0)
                if self.icon is None:
                    return
                st = self.engine.status
                if st != last:
                    last = st
                    try:
                        self.icon.icon = make_icon(st)
                        self.icon.title = f"{paths.name()} — {st.replace('_', ' ')}"
                    except Exception:
                        pass

        threading.Thread(target=updater, daemon=True).start()
        self.icon.run()          # blocks until Quit
        self.icon = None
        self.on_quit()

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
