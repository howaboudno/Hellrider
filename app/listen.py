"""What the user listens on and how loud: the output and master volume in the
top bar.

With a GoXLR that is its headphones, after everything has been mixed: the
GoXLR's own Headphones volume. Without one, or when Windows plays to another
device (the GoXLR's USB switched to another PC), it is Windows' default output
with the volume from the taskbar. Neither one touches what goes to Discord.
"""

HEADPHONES = "Headphones"


class Listening:
    def __init__(self, mixer, goxlr=None):
        self.mixer = mixer                     # mixer.Mixer
        self.goxlr = goxlr
        self._before = 50                      # the headphones' level from before a mute: they have no mute of their own

    def _on_goxlr(self) -> bool:
        g, out = self.goxlr, self.mixer.listening
        return bool(g is not None and g.connected and g.level(HEADPHONES) is not None and
                    (out is None or "goxlr" in out["name"].lower()))

    def snapshot(self) -> dict | None:
        """{"name", "volume": 0-100, "muted", "goxlr"}; None = there is nothing to listen on."""
        if self._on_goxlr():
            volume = self.goxlr.level(HEADPHONES)[0]
            return {"name": "GoXLR headphones", "volume": volume, "muted": volume == 0, "goxlr": True}
        out = self.mixer.listening
        return out and {"name": out["name"], "volume": out["volume"], "muted": out["mute"], "goxlr": False}

    def set(self, volume=None, mute=None) -> None:
        now = self.snapshot()
        if now is None:
            raise ValueError("there is no sound device to set")
        if volume is not None:
            volume = max(0, min(100, round(float(volume))))
        if now["goxlr"]:
            if mute is not None and bool(mute) != now["muted"]:
                if mute:
                    self._before = now["volume"]
                volume = 0 if mute else self._before
            if volume is not None:
                self.goxlr.set_level(HEADPHONES, volume)
            return
        device = self.mixer.listening["id"]
        if volume is not None:
            self.mixer.set_device_volume(device, volume)
            mute = False if mute is None and now["muted"] and volume else mute
        if mute is not None:
            self.mixer.set_device_mute(device, bool(mute))
