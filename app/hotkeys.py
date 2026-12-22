"""Global hotkeys via pynput — present but OFF by default (D54, D6).

Bindings are {"combo": "<ctrl>+<alt>+1", "action": "preset:goblin"}.
Actions: bypass | stop-all | preview:on | preview:off | preview:toggle |
preset:<id> | sound:<id> | scene:<id> | morph:toggle
"""

import logging

log = logging.getLogger("hotkeys")


class HotkeyManager:
    def __init__(self, engine):
        self.engine = engine
        self._listener = None

    def _make_action(self, action: str):
        e = self.engine
        if action == "bypass":
            return e.bypass
        if action == "stop-all":
            return e.stop_all_sounds
        if action == "preview:on":
            return lambda: e.set_preview(True)
        if action == "preview:off":
            return lambda: e.set_preview(False)
        if action == "preview:toggle":
            return lambda: e.set_preview(not e.preview_on)
        if action.startswith("preset:"):
            pid = action.split(":", 1)[1]
            return lambda: e.activate_preset(pid)
        if action.startswith("sound:"):
            sid = action.split(":", 1)[1]
            return lambda: e.play_sound(sid)
        if action.startswith("scene:"):
            sid = action.split(":", 1)[1]
            return lambda: e.trigger_scene(sid)
        if action == "morph:toggle":
            return lambda: e.set_morph(not e.morph_on)
        return None

    def rebuild(self, enabled: bool, bindings: list[dict]) -> str | None:
        """Returns an error string on bad config, None on success."""
        self.stop()
        if not enabled or not bindings:
            log.info("global hotkeys %s", "disabled" if not enabled else "empty")
            return None
        mapping = {}
        for b in bindings:
            combo = (b.get("combo") or "").strip()
            fn = self._make_action((b.get("action") or "").strip())
            if not combo or fn is None:
                return f"invalid hotkey binding: {b!r}"
            mapping[combo] = fn
        try:
            from pynput import keyboard
            self._listener = keyboard.GlobalHotKeys(mapping)
            self._listener.start()
        except Exception as ex:
            self._listener = None
            return f"hotkey registration failed: {ex}"
        log.info("global hotkeys enabled: %d bindings", len(mapping))
        return None

    def stop(self):
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
