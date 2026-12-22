"""The GoXLR Mini while it runs (stage 4): faders, mute buttons, the cough
button and the bleep button, the way the GoXLR Utility handles them.

Ported from the GoXLR Utility 1.2.4 (MIT), daemon/src/device.rs:
monitor_inputs, update_state (holds), on_button_down / _hold / _up,
handle_fader_mute, mute_fader_to_x, mute_fader_to_all, unmute_fader,
handle_cough_mute, handle_swear_button, update_volumes_to, update_submix_for,
update_button_states, load_colour_map, apply_routing - the Mini paths only.
Names follow the Utility's so each method can be read next to the one it
came from.

A fader out of step: when a channel's volume is set to something other than
where its fader stands, the GoXLR itself ignores the fader until it is moved
past that volume, and reports nothing meanwhile - not even that it moves
(measured on firmware 1.3.1.50). So volumes are saved soon after a fader
moves, for the next start to find them where the faders stand, and a profile
or channel put under a fader takes the fader's position (fader_pos).

What a Mini does differently from a full GoXLR: muting never moves the
volume (the faders are not motorised), and a fader muted to all goes dark.

The device only says "something changed"; Live then reads the buttons and
faders (GetButtonStates) and works out what was pressed, released or moved.
Changes land in the profile, which is written back a few seconds after the
last change - the Utility writes it at shutdown, but a PC switched off at the
wall never shuts Hellrider down, so waiting for that would lose them.
"""

import logging
import threading
import time

from . import apply as A
from .model import (ANIMATION_MODES, INPUTS, MINI_EQ, OUTPUTS, SUBMIX_CHANNELS, MicProfile, Profile)
from .protocol import CHANNELS

log = logging.getLogger("goxlr.live")

FADER_BUTTONS = {"Fader1Mute": "A", "Fader2Mute": "B", "Fader3Mute": "C", "Fader4Mute": "D"}
CHANNEL_INPUT = {"Mic": "Microphone", "LineIn": "LineIn", "Console": "Console", "System": "System",
                 "Game": "Game", "Chat": "Chat", "Sample": "Samples", "Music": "Music"}
FADER_CHANNELS = [c for c in CHANNELS if c != "MicMonitor"]
LIGHT_TARGETS = ("mute1", "mute2", "mute3", "mute4", "muteChat", "swear", "logoX")
# name: (attribute in the mic profile, lowest, highest, mic parameter, effect)
MIC_SETTINGS = {
    "gate_threshold": ("MIC_GATE_THRESOLD", -59, 0, "GateThreshold", "GateThreshold"),
    "gate_attenuation": ("MIC_GATE_ATTEN", 0, 100, "GateAttenuation", "GateAttenuation"),
    "gate_attack": ("MIC_GATE_ATTACK", 0, 45, "GateAttack", "GateAttack"),
    "gate_release": ("MIC_GATE_RELEASE", 0, 45, "GateRelease", "GateRelease"),
    "comp_threshold": ("MIC_COMP_THRESHOLD", -40, 0, "CompressorThreshold", "CompressorThreshold"),
    "comp_ratio": ("MIC_COMP_RATIO", 0, 14, "CompressorRatio", "CompressorRatio"),
    "comp_attack": ("MIC_COMP_ATTACK", 0, 19, "CompressorAttack", "CompressorAttack"),
    "comp_release": ("MIC_COMP_RELEASE", 0, 19, "CompressorRelease", "CompressorRelease"),
    "comp_makeup": ("MIC_COMP_MAKEUPGAIN", -6, 24, "CompressorMakeUpGain", "CompressorMakeUpGain"),
    "deess": ("MIC_DEESS_AMOUNT", 0, 100, None, "DeEsser"),
    "bleep": ("BLEEP_LEVEL", -34, 0, "BleepLevel", "BleepLevel"),
}
SAVE_AFTER = 2.0            # seconds of quiet before the profile is written back


class Live:
    """One GoXLR Mini, after startup.bring_up has configured it.

    on_change(kind, **data) is told what changed, for the interface and the
    fader -> music volume link: ("volume", channel=, volume=), ("mute",
    fader=, channel=, state=), ("cough", state=), ("bleep", on=).
    """

    def __init__(self, goxlr, profile: Profile, mic: MicProfile, settings: dict, firmware: tuple,
                 on_change=None, save=True, clock=time.monotonic):
        self.goxlr = goxlr
        self.profile = profile
        self.mic = mic
        self.settings = settings
        self.firmware = tuple(firmware)
        self.caps = A.capabilities(firmware)
        self.on_change = on_change or (lambda kind, **data: None)
        self.save_enabled = save
        self.clock = clock
        self.hold_time = settings.get("hold_delay", 500) / 1000.0
        self.last_buttons: set = set()
        self.button_states = {}               # button -> [press time, hold handled]
        self.fader_last_seen = [0, 0, 0, 0]   # EnumMap::default()
        self.fader_pos = [None] * 4           # where each was last moved to, since the start
        self.lock = threading.RLock()
        self._input = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._dirty_since = None
        self._mic_dirty = False
        self.failed = False                   # gave up after repeated errors
        if profile.mic_fader is None:
            profile.mic_fader = next((f for f in "ABCD" if profile.fader_channel(f) == "Mic"), None)

    # ------------------------------------------------------------ running

    def notify(self) -> None:
        """The device's 'input changed' notification (TusbTransport.on_input)."""
        self._input.set()

    def start(self) -> "Live":
        # what the GoXLR last read, perhaps before this start: not a movement
        self.fader_last_seen = list(self.goxlr.button_states()["volumes"])
        self._thread = threading.Thread(target=self._run, name="goxlr-live", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._input.set()
        if self._thread:
            self._thread.join(3)
        self.save_now()

    def _run(self) -> None:
        errors = 0
        while not self._stop.is_set():
            got = self._input.wait(0.05)               # the Utility's 50 ms update tick
            if self._stop.is_set():
                break
            try:
                if got:
                    self._input.clear()
                    self.monitor_inputs()
                self.update_state()
                self.maybe_save()
                errors = 0
            except Exception:
                errors += 1
                log.exception("GoXLR")
                if errors >= 20:
                    log.error("GoXLR: giving up after repeated errors")
                    self.failed = True
                    break
                time.sleep(0.25)

    # ------------------------------------------------------------ reading the hardware

    def monitor_inputs(self) -> bool:
        with self.lock:
            state = self.goxlr.button_states()
            changed = self.update_volumes_to(state["volumes"])
            pressed = set(state["pressed"])
            for button in sorted(pressed - self.last_buttons):
                self.button_states[button] = [self.clock(), False]
                self._guard(self.on_button_down, button)
                changed = True
            for button in sorted(self.last_buttons - pressed):
                held = (self.button_states.get(button) or [None, False])[1]
                self._guard(self.on_button_up, button, held)
                self.button_states[button] = [None, False]
                changed = True
            self.last_buttons = pressed
            return changed

    def update_state(self) -> None:
        """Buttons held past the hold delay (the Utility's 'hold_delay')."""
        with self.lock:
            now = self.clock()
            for button in sorted(self.last_buttons):
                st = self.button_states.get(button)
                if st and not st[1] and st[0] is not None and now - st[0] > self.hold_time:
                    self._guard(self.on_button_hold, button)
                    st[1] = True

    @staticmethod
    def _guard(fn, *args) -> None:
        """'Output errors, but don't throw them up the stack!'"""
        try:
            fn(*args)
        except Exception:
            log.exception("GoXLR %s%s", fn.__name__, args)

    # ------------------------------------------------------------ buttons

    def on_button_down(self, button: str) -> None:
        if button == "MicrophoneMute":
            self.handle_cough_mute(press=True)
        elif button == "Bleep":
            self.handle_swear_button(True)
        self.update_button_states()

    def on_button_hold(self, button: str) -> None:
        if button in FADER_BUTTONS:
            self.handle_fader_mute(FADER_BUTTONS[button], held=True)
            return
        if button == "MicrophoneMute":
            self.handle_cough_mute(held=True)
        self.update_button_states()

    def on_button_up(self, button: str, hold_handled: bool) -> None:
        if button in FADER_BUTTONS:
            if not hold_handled:
                self.handle_fader_mute(FADER_BUTTONS[button], held=False)
                return
        elif button == "MicrophoneMute":
            self.handle_cough_mute(release=True, held_called=hold_handled)
        elif button == "Bleep":
            self.handle_swear_button(False)
        self.update_button_states()

    # ------------------------------------------------------------ fader mute buttons

    def handle_fader_mute(self, fader: str, held: bool) -> None:
        muted_to_x, muted_to_all, fn = self.profile.mute_state(fader)
        if held or (not muted_to_x and fn == "All"):
            if held and muted_to_all:
                return                                   # already muted to all
            self.mute_fader_to_all(fader, held)
        if not held and muted_to_x:
            self.unmute_fader(fader)
        if not held and not muted_to_x and fn != "All":
            self.mute_fader_to_x(fader)

    def mute_fader_to_x(self, fader: str) -> None:
        p = self.profile
        muted_to_x, muted_to_all, fn = p.mute_state(fader)
        if muted_to_all:
            raise RuntimeError("Unable to Transition from MutedToAll to MutedToX")
        if muted_to_x:
            return
        if fn == "All":
            return self.mute_fader_to_all(fader, False)
        channel = p.fader_channel(fader)
        p.set_mute_on(fader, True)
        if channel in CHANNEL_INPUT:
            self.apply_routing(CHANNEL_INPUT[channel])
        self.update_button_states()
        self._changed("mute", fader=fader, channel=channel, state=f"muted {fn}")

    def mute_fader_to_all(self, fader: str, blink: bool) -> None:
        p = self.profile
        muted_to_x, muted_to_all, fn = p.mute_state(fader)
        channel = p.fader_channel(fader)
        if muted_to_all:
            return
        if not (muted_to_x and fn == "All"):
            # a Mini does not drop the volume on mute (the official app stopped doing so)
            self.goxlr.set_channel_state(channel, True)
            p.set_mute_on(fader, True)
        if blink:
            p.set_mute_blink(fader, True)
        self.load_colour_map()                           # the Mini darkens the fader
        if channel in ("Chat", "Mic"):
            self.apply_routing("Microphone")
        self.update_button_states()
        self._changed("mute", fader=fader, channel=channel, state="muted All")

    def unmute_fader(self, fader: str) -> None:
        p = self.profile
        muted_to_x, muted_to_all, fn = p.mute_state(fader)
        channel = p.fader_channel(fader)
        if not muted_to_x and not muted_to_all:
            return
        p.set_mute_on(fader, False)
        p.set_mute_blink(fader, False)
        if muted_to_all or fn == "All":
            if channel != "Mic" or not self.mic_muted_by_cough():
                self.goxlr.set_channel_state(channel, False)
                self.apply_mic_mute_effect()
            self.load_colour_map()
            if channel in ("Chat", "Mic"):
                self.apply_routing("Microphone")
        if fn != "All" and channel in CHANNEL_INPUT:
            self.apply_routing(CHANNEL_INPUT[channel])
        self.update_button_states()
        self._changed("mute", fader=fader, channel=channel, state="unmuted")

    # ------------------------------------------------------------ the cough (mic mute) button

    def mic_muted_by_fader(self) -> bool:
        f = self.profile.mic_fader
        return f is not None and self.profile.fully_muted(self.profile.mute_state(f))

    def mic_muted_by_cough(self) -> bool:
        _t, to_x, to_all, fn = self.profile.cough_state()
        return to_all or (to_x and fn == "All")

    def handle_cough_mute(self, press=False, release=False, held=False, held_called=False) -> None:
        p = self.profile
        toggle, muted_to_x, muted_to_all, fn = p.cough_state()
        if press:
            if toggle:
                return                                   # toggles act on release
            p.cough_on = True
            if fn == "All":
                self.goxlr.set_channel_state("Mic", True)
                self.apply_mic_mute_effect()
            self.apply_routing("Microphone")
            self._changed("cough", state=f"muted {fn}")
            return
        if held:
            if not toggle:
                return                                   # holding a hold-to-mute changes nothing
            p.cough_on = True
            p.cough_blink = True
            self.goxlr.set_channel_state("Mic", True)
            self.apply_mic_mute_effect()
            self.apply_routing("Microphone")
            self._changed("cough", state="muted All")
            return
        if release:
            if toggle:
                if held_called:
                    return
                if muted_to_x or muted_to_all:
                    p.cough_on = False
                    p.cough_blink = False
                    if (muted_to_all or (muted_to_x and fn == "All")) and not self.mic_muted_by_fader():
                        self.goxlr.set_channel_state("Mic", False)
                        self.apply_mic_mute_effect()
                    self.apply_routing("Microphone")
                    self._changed("cough", state="unmuted")
                    return
                p.cough_on = True
                if fn == "All":
                    self.goxlr.set_channel_state("Mic", True)
                    self.apply_mic_mute_effect()
                self.apply_routing("Microphone")
                self._changed("cough", state=f"muted {fn}")
                return
            p.cough_on = False
            if fn == "All" and not self.mic_muted_by_fader():
                self.goxlr.set_channel_state("Mic", False)
                self.apply_mic_mute_effect()
            self.apply_routing("Microphone")
            self._changed("cough", state="unmuted")

    def handle_swear_button(self, press: bool) -> None:
        """The GoXLR bleeps by itself; the button only needs its light."""
        self.profile.set_swear_on(press)
        self.on_change("bleep", on=press)

    # ------------------------------------------------------------ faders

    def update_volumes_to(self, volumes) -> bool:
        changed = False
        for i, fader in enumerate("ABCD"):
            new = volumes[i]
            if new == self.fader_last_seen[i]:           # a Mini: only what moved
                continue
            self.fader_last_seen[i] = self.fader_pos[i] = new
            channel = self.profile.fader_channel(fader)
            if new != self.profile.volume(channel):
                self.profile.set_volume(channel, new)
                self.update_submix_for(channel, new)
                self._changed("volume", channel=channel, volume=new)
                changed = True
        return changed

    def update_submix_for(self, channel: str, volume: int) -> None:
        p = self.profile
        if self.caps["submix"] and p.submix_enabled() and channel in SUBMIX_CHANNELS:
            if not p.submix_linked(channel):
                return
            linked = max(0, min(255, int(volume * p.submix_ratio(channel))))
            if linked != p.submix_volume(channel):
                p.set_submix_volume(channel, linked)
                self.goxlr.set_sub_volume(channel, linked)

    # ------------------------------------------------------------ for Hellrider itself (stage 5)

    def press_mute(self, fader: str, hold: bool = False) -> None:
        """As if the fader's mute button were tapped (or held)."""
        with self.lock:
            self.handle_fader_mute(fader, held=hold)

    def set_volume(self, channel: str, volume: int) -> None:
        """GoXLRCommand::SetVolume - the device and the profile."""
        with self.lock:
            volume = max(0, min(255, int(volume)))
            self.goxlr.set_volume(channel, volume)
            self.profile.set_volume(channel, volume)
            self.update_submix_for(channel, volume)
            self._changed("volume", channel=channel, volume=volume)

    def status(self) -> dict:
        with self.lock:
            p = self.profile
            faders = {}
            for f in "ABCD":
                ch = p.fader_channel(f)
                to_x, to_all, fn = p.mute_state(f)
                faders[f] = {"channel": ch, "volume": p.volume(ch), "mute_function": fn,
                             "muted": "All" if p.fully_muted((to_x, to_all, fn)) else fn if to_x else None}
            toggle, to_x, to_all, fn = p.cough_state()
            return {"profile": p.name, "mic_profile": self.mic.name, "faders": faders,
                    "cough": {"toggle": toggle, "mute_function": fn,
                              "muted": "All" if (to_all or (to_x and fn == "All")) else fn if to_x else None}}

    # ------------------------------------------------------------ sending

    def apply_routing(self, input_name: str) -> None:
        self.goxlr.set_routing(input_name, *A.routing_rows(self.profile, self.settings, self.caps, input_name))

    def apply_mic_mute_effect(self) -> None:
        self.goxlr.set_effect_values([(A.EFFECT["MicInputMute"], 1 if A.mic_muted(self.profile) else 0)])

    def load_colour_map(self) -> None:
        self.goxlr.set_colour_map(A.colour_map(self.profile, True))

    def update_button_states(self) -> None:
        self.goxlr.set_button_states(A.button_states(self.profile))

    # ------------------------------------------------------------ saving

    def _changed(self, kind: str, **data) -> None:
        self._dirty_since = self.clock()
        try:
            self.on_change(kind, **data)
        except Exception:
            log.exception("GoXLR change listener")

    def maybe_save(self) -> None:
        if self._dirty_since is not None and self.clock() - self._dirty_since >= SAVE_AFTER:
            self.save_now()

    def save_now(self) -> None:
        with self.lock:
            if self._dirty_since is None:
                return
            self._dirty_since = None
            mic, self._mic_dirty = self._mic_dirty, False
            if not self.save_enabled:
                return
            for what, prof in (("profile", self.profile), ("mic profile", self.mic if mic else None)):
                if prof is None or prof.path is None:
                    continue
                try:
                    prof.save()
                    log.info("GoXLR %s %s saved", what, prof.name)
                except OSError as e:
                    log.warning("GoXLR %s %s not saved: %s", what, prof.name, e)

    # ------------------------------------------------------------ the GoXLR tab (stage 5)
    # Each is the Utility's command of the same meaning (device.rs perform_command).

    def set_fader(self, fader: str, channel: str) -> None:
        with self.lock:
            p = self.profile
            if channel not in FADER_CHANNELS:
                raise ValueError("that channel cannot go on a fader")
            old = p.fader_channel(fader)
            if old == channel:
                return
            other = p.fader_of(channel)
            if other is None:
                self.unmute_fader(fader)              # its mute can no longer be undone from here
                p.set_fader_channel(fader, channel)
                self.goxlr.set_fader(fader, channel)
                self.goxlr.set_volume(old, p.volume(old))
            else:
                p.swap_faders(fader, other)
                self.goxlr.set_fader(fader, channel)
                self.goxlr.set_fader(other, old)
            for f in (fader, other):
                pos = None if f is None else self.fader_pos["ABCD".index(f)]
                if pos is not None:
                    self.set_volume(p.fader_channel(f), pos)
            p.set_mic_fader()
            self.fader_last_seen = list(self.goxlr.button_states()["volumes"])   # not moved by hand
            for f in "ABCD":
                self.goxlr.set_fader_display(f, *p.fader_display(f))
            self.load_colour_map()
            self.update_button_states()
            self._changed("faders")

    def set_mute_function(self, fader: str, fn: str) -> None:
        with self.lock:
            p = self.profile
            if p.mute_state(fader)[2] == fn:
                return
            p.set_mute_function(fader, fn)
            channel = p.fader_channel(fader)
            muted = p.fully_muted(p.mute_state(fader))
            if channel == "Mic":
                muted = muted or self.mic_muted_by_cough()
            self.goxlr.set_channel_state(channel, muted)
            self.apply_mic_mute_effect()
            if channel in CHANNEL_INPUT:
                self.apply_routing(CHANNEL_INPUT[channel])
            if channel == "Chat":
                self.apply_routing("Microphone")
            self.load_colour_map()
            self.update_button_states()
            self._changed("mute", fader=fader, channel=channel, state="changed")

    def toggle_mic_mute(self) -> None:
        """The mic mute button, pressed on screen: on, or off again."""
        with self.lock:
            toggle, on, blink, _fn = self.profile.cough_state()
            if toggle:
                self.handle_cough_mute(release=True)
            elif on or blink:
                self.handle_cough_mute(release=True)
            else:
                self.handle_cough_mute(press=True)
            self.update_button_states()

    def set_cough(self, fn: str | None = None, toggle: bool | None = None) -> None:
        with self.lock:
            _t, on, blink, _f = self.profile.cough_state()
            if on or blink:                           # unmute before the rules change
                self.profile.cough_on = self.profile.cough_blink = False
                if not self.mic_muted_by_fader():
                    self.goxlr.set_channel_state("Mic", False)
            self.profile.set_cough(fn, toggle)
            self.apply_mic_mute_effect()
            self.apply_routing("Microphone")
            self.update_button_states()
            self._changed("cough", state="changed")

    def set_route(self, input_name: str, output: str, on: bool) -> None:
        with self.lock:
            self.profile.set_route(input_name, output, on)
            self.apply_routing(input_name)
            self._changed("routing")

    def set_mic(self, name: str, value) -> None:
        """One mic setting, by MIC_SETTINGS name; refused when out of range."""
        with self.lock:
            m = self.mic
            if name in ("type", "gain"):
                if name == "type":
                    m.change("setup", "MIC_TYPE", ["Dynamic", "Condenser", "Jack"].index(value))
                else:
                    attr = {"Dynamic": "DYNAMIC_MIC_GAIN", "Condenser": "CONDENSER_MIC_GAIN",
                            "Jack": "TRS_MIC_GAIN"}[m.mic_kind()]
                    m.change("setup", attr, int(value) * 65536)
                kind = m.mic_kind()
                self.goxlr.set_mic_params([(A.MIC_PARAM["MicType"], b"\x01\0\0\0" if kind == "Condenser" else b"\0\0\0\0"),
                                           (A.MIC_PARAM[f"{kind}Gain"], A._gain(m.gains[kind]))])
            else:
                attr, lo, hi, param, effect = MIC_SETTINGS[name]
                value = int(value)
                if not lo <= value <= hi:
                    raise ValueError(f"{name}: {lo} to {hi}")
                m.change("dsp", attr, value)
                if param:
                    key = A.MIC_PARAM[param]
                    self.goxlr.set_mic_params([kv for kv in A.mic_params(m) if kv[0] == key])
                if effect:
                    key = A.EFFECT[effect]
                    self.goxlr.set_effect_values([kv for kv in A.mic_effects(m, self.profile) if kv[0] == key])
            self._mic_changed()

    def set_eq(self, band: int, gain=None, freq=None) -> None:
        """The Mini's 6-band equaliser."""
        with self.lock:
            key, _default, (lo, hi) = MINI_EQ[band]
            f_key, g_key = A.MINI_EQ_PARAMS[band]
            want = []
            if gain is not None:
                if not -9 <= int(gain) <= 9:
                    raise ValueError("equaliser gain: -9 to 9")
                self.mic.change("dsp", f"MIC_MINI_EQ_{key}_GAIN", int(gain))
                want.append(g_key)
            if freq is not None:
                if not lo <= float(freq) <= hi:
                    raise ValueError(f"frequency: {lo:g} to {hi:g} Hz")
                self.mic.change("dsp", f"MIC_MINI_EQ_{key}_F", f"{float(freq):g}")
                want.append(f_key)
            if want:
                self.goxlr.set_mic_params([kv for kv in A.mic_params(self.mic) if kv[0] in want])
                self._mic_changed()

    def set_light(self, target: str, index: int, rgb: str) -> None:
        with self.lock:
            if target not in LIGHT_TARGETS or index not in (0, 1):
                raise ValueError("unknown light")
            self.profile.set_colour(target, index, rgb)
            self._lights_changed()

    def set_off_style(self, target: str, style: str) -> None:
        with self.lock:
            if target not in LIGHT_TARGETS:
                raise ValueError("unknown light")
            self.profile.set_off_style(target, style)
            self._lights_changed()

    def set_fader_light(self, faders, top=None, bottom=None, style=None) -> None:
        with self.lock:
            for f in faders:
                i = "ABCD".index(f)
                if top is not None:
                    self.profile.set_colour(f"FaderMeter{i}", 0, top)
                if bottom is not None:
                    self.profile.set_colour(f"FaderMeter{i}", 1, bottom)
                if style is not None:
                    self.profile.set_display_style(f, style)
                    self.goxlr.set_fader_display(f, *self.profile.fader_display(f))
            self._lights_changed()

    def set_animation(self, **kw) -> None:
        with self.lock:
            if not self.caps["animation"]:
                raise ValueError("this GoXLR's firmware has no light effects")
            self.profile.set_animation(**kw)
            mode, mod1, mod2, wf = self.profile.animation()
            self.goxlr.set_animation(mode != "None", ANIMATION_MODES.index(mode), mod1, mod2, wf)
            if mode in ("None", "Simple"):
                self.load_colour_map()
            self._changed("lights")

    def set_option(self, name: str, value) -> None:
        """hold_delay, chat_mute_mutes_mic_to_chat, vod_mode (the Utility's
        own per-device settings; the caller stores them)."""
        with self.lock:
            if name == "hold_delay":
                value = max(0, min(5000, int(value)))
                self.hold_time = value / 1000.0
            elif name == "chat_mute_mutes_mic_to_chat":
                value = bool(value)
            elif name == "vod_mode":
                if value not in ("Routable", "StreamNoMusic"):
                    raise ValueError("unknown mode")
            else:
                raise ValueError("unknown option")
            self.settings[name] = value
            if name == "chat_mute_mutes_mic_to_chat":
                self.apply_routing("Microphone")
            elif name == "vod_mode":
                for step in A.plan(self.profile, self.mic, self.settings, self.firmware):
                    if step[0] in ("set_routing", "set_channel_mixes"):
                        getattr(self.goxlr, step[0])(*step[1:])
            self._changed("options")

    def use_profiles(self, profile: Profile | None = None, mic: MicProfile | None = None) -> None:
        """Switch to another profile and / or mic profile: saves the old one,
        then sends the whole set-up again (under two seconds)."""
        with self.lock:
            self.save_now()
            if profile is not None:
                self.profile = profile
                for f, pos in zip("ABCD", self.fader_pos):
                    if pos is not None:
                        profile.set_volume(profile.fader_channel(f), pos)
            if mic is not None:
                self.mic = mic
            self.reapply()
            self._changed("profile")
            if profile is None or self.fader_pos == [None] * 4:
                self._dirty_since = None          # nothing to save: it was just read

    def reapply(self) -> None:
        with self.lock:
            # plan() leaves a mic held muted as it was; from a running state it must be let go
            self.goxlr.set_channel_state("Mic", False)
            A.run(self.goxlr, A.plan(self.profile, self.mic, self.settings, self.firmware))
            self.fader_last_seen = list(self.goxlr.button_states()["volumes"])
            self.profile.set_mic_fader()

    def _mic_changed(self) -> None:
        self._mic_dirty = True
        self._changed("mic")

    def _lights_changed(self) -> None:
        self.load_colour_map()
        self.update_button_states()
        self._changed("lights")

    def panel(self) -> dict:
        """Everything the GoXLR tab shows."""
        with self.lock:
            p, m = self.profile, self.mic
            d = self.status()
            for f, info in d["faders"].items():
                i = "ABCD".index(f)
                info.update(top=p.rgb(f"FaderMeter{i}", 0), bottom=p.rgb(f"FaderMeter{i}", 1),
                            style=p.display_style(f))
            d["volumes"] = {ch: p.volume(ch) for ch in CHANNELS}
            d["routing"] = {name: {o: p.router(name)[o] for o in OUTPUTS} for name, _ in INPUTS}
            d["monitor"] = p.monitoring_mix()
            d["submix"] = p.submix_enabled()
            kind = m.mic_kind()
            d["mic"] = {"type": kind, "gain": m.gains[kind],
                        "gate_threshold": m.gate_threshold, "gate_attenuation": m.gate_attenuation,
                        "gate_attack": m.gate_attack, "gate_release": m.gate_release,
                        "comp_threshold": m.comp_threshold, "comp_ratio": m.comp_ratio,
                        "comp_attack": m.comp_attack, "comp_release": m.comp_release,
                        "comp_makeup": m.comp_makeup, "deess": m.deess, "bleep": m.bleep,
                        "eq": [{"gain": g, "freq": fq, "lo": lo, "hi": hi}
                               for (fq, g), (_k, _d, (lo, hi)) in zip(m.mini_eq, MINI_EQ)]}
            d["lights"] = {t: {"one": p.rgb(t, 0), "two": p.rgb(t, 1), "off": p.off_style(t)} for t in LIGHT_TARGETS}
            mode, mod1, mod2, wf = p.animation()
            d["animation"] = {"mode": mode, "mod1": mod1, "mod2": mod2, "waterfall": wf, "supported": self.caps["animation"]}
            d["options"] = {k: self.settings[k] for k in ("hold_delay", "chat_mute_mutes_mic_to_chat", "vod_mode")}
            return d
