"""What a GoXLR profile *means* - the GoXLR Mini's part of it (stage 3).

Ported from the GoXLR Utility 1.2.4 (MIT): profile/src/components/*,
profile/src/microphone/*, daemon/src/profile.rs and daemon/src/mic_profile.rs.
Names follow the Utility's, so a line here can be checked against the line
it came from. Values the Utility refuses (out of range) raise ProfileError,
which makes the caller fall back to the Utility's backup copy - as it does.
"""

import math
import struct
import xml.etree.ElementTree as ET
import zipfile

import numpy as np


class ProfileError(Exception):
    pass


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ProfileError(f"not a number: {v!r}")


def _i8(v) -> int:            # Rust `as i8` on an f32 saturates
    return int(max(-128, min(127, math.trunc(_f(v)))))


def _u8(v) -> int:
    return int(max(0, min(255, math.trunc(_f(v)))))


def _check(ok: bool, what: str):
    if not ok:
        raise ProfileError(what)


# ---------------------------------------------------------------- channel names

# FullChannelList: profile name, faderIndex -> standard ChannelName
FULL_CHANNELS = [("mic", "0", "Mic"), ("chat", "1", "Chat"), ("music", "2", "Music"),
                 ("game", "3", "Game"), ("console", "4", "Console"), ("lineIn", "5", "LineIn"),
                 ("system", "6", "System"), ("sample", "7", "Sample"), ("headphone", "8", "Headphones"),
                 ("mic2headphoneSub", "-1", "MicMonitor"), ("lineOut", "9", "LineOut")]
LEVEL_NAME = {std: name for name, _, std in FULL_CHANNELS}
FADER_INDEX = {idx: std for _, idx, std in FULL_CHANNELS}
FADER_DEFAULT = {"A": "Mic", "B": "Music", "C": "Chat", "D": "System"}

# routing table: profile input / output names <-> standard
INPUTS = [("Microphone", "mic"), ("Chat", "chat"), ("Music", "music"), ("Game", "game"),
          ("Console", "console"), ("LineIn", "lineIn"), ("System", "system"), ("Samples", "sample")]
INPUT_CHANNEL = {"Microphone": "Mic", "Chat": "Chat", "Music": "Music", "Game": "Game",
                 "Console": "Console", "LineIn": "LineIn", "System": "System", "Samples": "Sample"}
# OutputChannels order (as monitoredOutput indexes it) and their profile names
OUTPUT_CHANNELS = [("Headphones", "HP"), ("BroadcastMix", "Stream"), ("LineOut", "LineOut"),
                   ("ChatMic", "Chat"), ("Sampler", "Sampler"), ("StreamMix2", "VOD")]
OUTPUTS = ["Headphones", "BroadcastMix", "ChatMic", "Sampler", "LineOut", "StreamMix2"]  # BasicOutputDevice

DEFAULT_ROUTES = {  # Mixers::new()
    "mic": ["Stream", "VOD", "Chat", "HP", "Sampler", "LineOut"],
    "lineIn": ["HP"], "system": ["HP", "LineOut"], "game": ["Stream", "VOD", "HP", "LineOut"],
    "chat": ["HP", "LineOut"], "music": ["Stream", "HP", "LineOut"],
    "sample": ["Stream", "VOD", "Chat", "HP", "LineOut"], "console": ["Stream", "VOD", "HP", "LineOut"]}

MUTE_FUNCTIONS = ["All", "ToStream", "ToVoiceChat", "ToPhones", "ToLineOut", "ToStream2", "ToStreams"]
MUTE_FUNCTION_VALUE = {"Mute All": "All", "Mute to Stream 1": "ToStream", "Mute to Voice Chat": "ToVoiceChat",
                       "Mute to Phones": "ToPhones", "Mute to Line Out": "ToLineOut",
                       "Mute to Stream 2": "ToStream2", "Mute to Streams 1 + 2": "ToStreams",
                       # legacy values (GoXLR App 1.3, before mix 2)
                       "All": "All", "Mute to Chat Mic": "ToVoiceChat", "Mute to Stream": "ToStream"}

MUTE_FUNCTION_TEXT = {"All": "Mute All", "ToStream": "Mute to Stream 1", "ToVoiceChat": "Mute to Voice Chat",
                      "ToPhones": "Mute to Phones", "ToLineOut": "Mute to Line Out",
                      "ToStream2": "Mute to Stream 2", "ToStreams": "Mute to Streams 1 + 2"}
MUTE_COLOUR_DEFAULTS = (bytes([0xFF, 0xFF, 0x00, 0xFF]), bytes([0, 0, 0, 0xFF]))      # B G R A

SUBMIX_CHANNELS = ["Mic", "LineIn", "Console", "System", "Game", "Chat", "Sample", "Music"]
MIX_ROUTING_NAME = {"Headphones": "headphone", "LineOut": "lineout", "ChatMic": "chat",
                    "Sampler": "sampler", "BroadcastMix": "stream", "StreamMix2": "VOD"}

ANIMATION_MODES = ["RetroRainbow", "RainbowDark", "RainbowBright", "Simple", "Ripple", "None"]
OFF_STYLE = {"DIMMED": "DimmedColour1", "COLOUR2": "Colour2", "DIMMEDCOLOUR2": "DimmedColour2", "": "DimmedColour1"}


# ---------------------------------------------------------------- the main profile

class Profile:
    def __init__(self, root: ET.Element, name: str = ""):
        self.name = name
        self.root = root
        self.el = {}
        for e in root.iter():
            self.el.setdefault(e.tag, e.attrib)
        # mutable state the Utility keeps in its profile object while running
        self.cough_on = self._a("muteChat", "coughButtonIsOn", "0") != "0"
        self.cough_blink = self._a("muteChat", "blink", "0") == "1"
        self.mic_fader = None                               # set by the fader pass
        for f, n in zip("ABCD", "1234"):
            st = self._a(f"mute{n}", f"mute{n}state", "0")
            bl = self._a(f"mute{n}", f"mute{n}blink", "0")
            _check(st in ("0", "1") and bl in ("0", "1"), f"mute{n}: bad state")
        self._validate()

    @classmethod
    def load(cls, path) -> "Profile":
        try:
            with zipfile.ZipFile(path) as z:
                root = ET.fromstring(z.read("profile.xml"))
        except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as e:
            raise ProfileError(f"cannot read {path}: {e}")
        from pathlib import Path
        p = cls(root, Path(path).stem)
        p.path = Path(path)
        return p

    path = None                                             # where it was loaded from

    def _a(self, element, attr, default=None):
        return (self.el.get(element) or {}).get(attr, default)

    def _validate(self):
        for f in "ABCD":
            self.fader_channel(f)
        for name, _, _ in FULL_CHANNELS:
            v = self._a("mixerTree", f"{name}Level")
            if v is not None:
                _check(0 <= int(v) <= 255, f"{name}Level out of range")

    # -- faders, volumes
    def fader_channel(self, fader: str) -> str:
        i = "ABCD".index(fader)
        attrs = self.el.get(f"FaderMeter{i}") or {}
        for k, v in attrs.items():
            if k.endswith("listIndex"):
                _check(v in FADER_INDEX, f"fader {fader}: unknown channel index {v}")
                return FADER_INDEX[v]
        return FADER_DEFAULT[fader]

    def fader_of(self, channel: str):
        return next((f for f in "ABCD" if self.fader_channel(f) == channel), None)

    def volume(self, channel: str) -> int:
        v = self._a("mixerTree", f"{LEVEL_NAME[channel]}Level")
        if v is None:
            return 255 if channel == "LineOut" else 128
        return int(v)

    # -- mute buttons (mute1..4) and the cough button (muteChat)
    def mute_state(self, fader: str) -> tuple[bool, bool, str]:
        n = "ABCD".index(fader) + 1
        to_x = self._a(f"mute{n}", f"mute{n}state", "0") == "1"
        to_all = self._a(f"mute{n}", f"mute{n}blink", "0") == "1"
        attrs = self.el.get(f"mute{n}") or {}
        fn = "All"
        for k, v in attrs.items():
            if k.endswith("Function"):
                fn = MUTE_FUNCTION_VALUE.get(v, fn)
        return to_x, to_all, fn

    @staticmethod
    def fully_muted(state) -> bool:
        to_x, to_all, fn = state
        return to_all or (to_x and fn == "All")

    def cough_toggle(self) -> bool:
        return self._a("muteChat", "coughButtonToggleSetting", "0") != "0"

    def cough_state(self) -> tuple[bool, bool, bool, str]:
        src = int(self._a("muteChat", "coughButtonMuteSourceSelection", "0"))
        _check(0 <= src < len(MUTE_FUNCTIONS), "cough mute source out of range")
        return self.cough_toggle(), self.cough_on, self.cough_blink, MUTE_FUNCTIONS[src]

    # -- routing
    def mixer_route(self, profile_input: str, profile_output: str) -> bool:
        v = self._a("mixerTree", f"{profile_input}To{profile_output}")
        if v is None:
            return profile_output in DEFAULT_ROUTES[profile_input]
        return int(v) > 0

    def router(self, input_name: str) -> dict:
        pin = dict(INPUTS)[input_name]
        return {std: self.mixer_route(pin, pname) for std, pname in OUTPUT_CHANNELS}

    def monitoring_mix(self) -> str:
        i = int(self._a("monitorTree", "monitoredOutput", "0"))
        _check(0 <= i < len(OUTPUT_CHANNELS), "monitoredOutput out of range")
        return OUTPUT_CHANNELS[i][0]

    def fx_enabled(self) -> bool:
        return self._a("fxClear", "fxClearstate", "0") == "1"

    def hardtune_source(self) -> str:
        bank = self._a("selectedContext", "selectedEffectBank", "effects1")
        n = bank[-1] if bank and bank[-1].isdigit() else "1"
        return self._a(f"hardtuneEffectpreset{n}", "HARDTUNE_SOURCE") or "ALL"

    # -- submix
    def submix_enabled(self) -> bool:
        return self._a("submixerTree", "submixMode", "0") == "1"

    def submix_mix(self, output: str) -> int:
        """0 = mix A, 1 = mix B"""
        v = int(self._a("mixRoutingTree", MIX_ROUTING_NAME[output], "1"))
        _check(v in (1, 2), "mix routing out of range")
        return v - 1

    def submix_volume(self, sub: str) -> int:
        return int(self._a("submixerTree", f"{LEVEL_NAME[sub]}Level", "0"))

    def submix_linked(self, sub: str) -> bool:
        return self._a("linkingTree", f"{LEVEL_NAME[sub]}Linked", "1") == "1"

    def submix_ratio(self, sub: str) -> float:
        try:
            return float(self._a("linkingTree", f"{LEVEL_NAME[sub]}Ratio", "1"))
        except ValueError:
            return 1.0

    # -- lights
    def colour(self, prefix: str, i: int, default: bytes = b"\0\0\0\0") -> bytes:
        v = self._a(prefix, f"{prefix}colour{i}")
        if v is None:
            return default
        if v in ("0", ""):
            return b"\0\0\0\0"
        _check(len(v) == 8, f"{prefix}colour{i}: expected AARRGGBB")
        a, r, g, b = (int(v[j:j + 2], 16) for j in (0, 2, 4, 6))
        return bytes([b, g, r, a])

    def has_colour(self, prefix: str, i: int) -> bool:
        v = self._a(prefix, f"{prefix}colour{i}")
        return v is not None

    def button_light(self, prefix: str, sample: bool = False) -> str:
        """sample: a sampler button keeps its own 'state' (Empty/Stopped/...),
        which is not a light state - only its blink counts."""
        if self._a(prefix, f"{prefix}blink") == "1":
            return "Flashing"
        if not sample and self._a(prefix, f"{prefix}state") == "1":
            return "Colour1"
        return OFF_STYLE.get(self._a(prefix, f"{prefix}offStyle", "DIMMED"), "DimmedColour1")

    def cough_light(self) -> str:
        if self.cough_blink:
            return "Flashing"
        if self.cough_on:
            return "Colour1"
        return OFF_STYLE.get(self._a("muteChat", "muteChatoffStyle", "DIMMED"), "DimmedColour1")

    def fader_display(self, fader: str) -> tuple[bool, bool]:
        i = "ABCD".index(fader)
        d = self._a(f"FaderMeter{i}", f"FaderMeter{i}Display")
        return d in ("GRADIENT", "GRADIENT_METER"), d in ("METER", "GRADIENT_METER")

    def sample_button_has_samples(self, element: str) -> bool:
        bank = self._a("selectedContext", "selectedSampleStack", "sampleStackA")
        for e in self.root.iter(element):
            for stack in e.iter(bank):
                return any(k.startswith("track_") for k in stack.attrib)
        return False

    # -- changes while running (stage 4): written into the XML tree itself, so
    #    save() writes them back the way the Utility does on shutdown
    def _set(self, element: str, attr: str, value) -> None:
        if element not in self.el:
            node = ET.SubElement(self.root, element)
            self.el[element] = node.attrib
        self.el[element][attr] = str(value)

    def set_volume(self, channel: str, volume: int) -> None:
        self._set("mixerTree", f"{LEVEL_NAME[channel]}Level", max(0, min(255, int(volume))))

    def set_submix_volume(self, sub: str, volume: int) -> None:
        self._set("submixerTree", f"{LEVEL_NAME[sub]}Level", max(0, min(255, int(volume))))

    def set_mute_on(self, fader: str, on: bool) -> None:
        n = "ABCD".index(fader) + 1
        self._set(f"mute{n}", f"mute{n}state", "1" if on else "0")

    def set_mute_blink(self, fader: str, on: bool) -> None:
        n = "ABCD".index(fader) + 1
        self._set(f"mute{n}", f"mute{n}blink", "1" if on else "0")

    def set_swear_on(self, on: bool) -> None:
        self._set("swear", "swearstate", "1" if on else "0")

    # -- changes from Hellrider's GoXLR tab (stage 5)
    def set_mute_function(self, fader: str, fn: str) -> None:
        n = "ABCD".index(fader) + 1
        self._set(f"mute{n}", f"mute{n}Function", MUTE_FUNCTION_TEXT[fn])

    def set_cough(self, fn: str | None = None, toggle: bool | None = None) -> None:
        if fn is not None:
            self._set("muteChat", "coughButtonMuteSourceSelection", MUTE_FUNCTIONS.index(fn))
        if toggle is not None:
            self._set("muteChat", "coughButtonToggleSetting", "1" if toggle else "0")

    def set_fader_channel(self, fader: str, channel: str) -> None:
        i = "ABCD".index(fader)
        self._set(f"FaderMeter{i}", f"FaderMeter{i}listIndex",
                  next(k for k, std in FADER_INDEX.items() if std == channel))

    def swap_faders(self, a: str, b: str) -> None:
        """profile.rs switch_fader_assignment: the faders, their mute buttons
        and their scribbles trade places, settings and all."""
        i, j = "ABCD".index(a), "ABCD".index(b)
        for one, two in ((f"FaderMeter{i}", f"FaderMeter{j}"), (f"mute{i + 1}", f"mute{j + 1}"),
                         (f"scribble{i + 1}", f"scribble{j + 1}")):
            x, y = dict(self.el.get(one) or {}), dict(self.el.get(two) or {})
            for element, prefix, attrs in ((one, two, y), (two, one, x)):
                node = self.el.get(element)
                if node is None:
                    if not attrs:
                        continue
                    self._set(element, f"{element}selected", "0")
                    node = self.el[element]
                node.clear()
                for k, v in attrs.items():
                    node[element + k[len(prefix):] if k.startswith(prefix) else k] = v

    def set_mic_fader(self) -> None:
        """Which fader carries the mic, kept where the Utility keeps it (4 = none)."""
        self.mic_fader = self.fader_of("Mic")
        self._set("muteChat", "micIsAnActiveFader",
                  "ABCD".index(self.mic_fader) if self.mic_fader else 4)

    def set_route(self, input_name: str, output: str, on: bool) -> None:
        if input_name == "Chat" and output == "ChatMic":
            raise ValueError("the chat channel cannot be sent back into the chat")
        if output == "Headphones" and self.monitoring_mix() != "Headphones":
            raise ValueError("your headphones are set to listen to another mix")
        self._set("mixerTree", f"{dict(INPUTS)[input_name]}To{dict(OUTPUT_CHANNELS)[output]}",
                  8192 if on else 0)

    def set_colour(self, prefix: str, i: int, rgb: str) -> None:
        rgb = rgb.lstrip("#").upper()
        if len(rgb) != 6 or any(c not in "0123456789ABCDEF" for c in rgb):
            raise ValueError("a colour is RRGGBB")
        self._set(prefix, f"{prefix}colour{i}", "FF" + rgb)

    def rgb(self, prefix: str, i: int) -> str:
        default = MUTE_COLOUR_DEFAULTS[i] if prefix.startswith("mute") and prefix != "muteChat" and i < 2 else b"\0" * 4
        b, g, r, _a = self.colour(prefix, i, default)
        return f"#{r:02x}{g:02x}{b:02x}"

    def off_style(self, prefix: str) -> str:
        return self._a(prefix, f"{prefix}offStyle", "DIMMED") or "DIMMED"

    def set_off_style(self, prefix: str, style: str) -> None:
        if style not in ("DIMMED", "COLOUR2", "DIMMEDCOLOUR2"):
            raise ValueError("unknown off style")
        self._set(prefix, f"{prefix}offStyle", style)

    def display_style(self, fader: str) -> str:
        i = "ABCD".index(fader)
        return self._a(f"FaderMeter{i}", f"FaderMeter{i}Display", "TWO COLOR") or "TWO COLOR"

    def set_display_style(self, fader: str, style: str) -> None:
        if style not in ("TWO COLOR", "GRADIENT", "METER", "GRADIENT_METER"):
            raise ValueError("unknown fader style")
        i = "ABCD".index(fader)
        self._set(f"FaderMeter{i}", f"FaderMeter{i}Display", style)

    def set_animation(self, mode=None, mod1=None, mod2=None, waterfall=None) -> None:
        if mode is not None:
            if mode == "Ripple":
                raise ValueError("a GoXLR Mini has no ripple lights")
            self._set("animationTree", "animationMode", ANIMATION_MODES.index(mode))
        for key, v in (("mod1", mod1), ("mod2", mod2)):
            if v is not None:
                self._set("animationTree", key, max(0, min(100, int(v))))
        if waterfall is not None:
            self._set("animationTree", "mod3", max(0, min(2, int(waterfall))))

    def to_xml(self) -> bytes:
        self._set("muteChat", "coughButtonIsOn", "1" if self.cough_on else "0")
        self._set("muteChat", "blink", "1" if self.cough_blink else "0")
        body = ET.tostring(self.root, encoding="unicode")
        return ('<?xml version="1.0" encoding="utf-8"?>\n' + body + "\n").encode("utf-8")

    def save(self, path=None) -> None:
        """Write the profile back (profile.rs save): a new zip next to it,
        then moved over the old one; the scribble images are kept."""
        import os
        from pathlib import Path
        path = Path(path or self.path)
        tmp = path.with_suffix(".tmp")
        others = []
        source = path if path.exists() else self.path
        if source is not None and Path(source).exists():
            try:
                with zipfile.ZipFile(source) as z:
                    others = [(i.filename, z.read(i)) for i in z.infolist() if i.filename != "profile.xml"]
            except (OSError, zipfile.BadZipFile):
                others = []
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("profile.xml", self.to_xml())
            for name, data in others:
                z.writestr(name, data)
        os.replace(tmp, path)

    def animation(self) -> tuple[str, int, int, int]:
        a = self.el.get("animationTree") or {}
        mode = int(a.get("animationMode", "5"))
        mode = ANIMATION_MODES[mode] if 0 <= mode < len(ANIMATION_MODES) else "None"
        wf = int(a.get("mod3", "0"))
        wf = wf if 0 <= wf <= 2 else 0
        return mode, _u8(a.get("mod1", "0")), _u8(a.get("mod2", "0")), wf


# ---------------------------------------------------------------- the mic profile

GATE_ATTENUATION = [-6, -7, -8, -9, -10, -11, -12, -13, -14, -15, -16, -17, -18, -19, -20, -21, -22,
                    -23, -24, -25, -26, -27, -28, -30, -32, -61]
COMP_RATIOS = [1.0, 1.1, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5, 3.2, 4.0, 5.6, 8.0, 16.0, 32.0, 64.0]
MINI_EQ = [("90HZ", 90.0, (30.0, 90.0)), ("250HZ", 160.0, (100.0, 300.0)), ("500HZ", 480.0, (310.0, 800.0)),
           ("1KHZ", 1500.0, (800.0, 2500.0)), ("3KHZ", 4500.0, (2600.0, 5000.0)), ("8KHZ", 7800.0, (5100.0, 18000.0))]
FULL_EQ = [("31.5HZ", 31.5, (30, 300)), ("63HZ", 63.0, (30, 300)), ("125HZ", 125.0, (30, 300)),
           ("250HZ", 250.0, (30, 300)), ("500HZ", 500.0, (300, 2000)), ("1KHZ", 1000.0, (300, 2000)),
           ("2KHZ", 2000.0, (300, 2000)), ("4KHZ", 4000.0, (2000, 18000)), ("8KHZ", 8000.0, (2000, 18000)),
           ("16KHZ", 16000.0, (2000, 18000))]


class MicProfile:
    path = None                                             # where it was loaded from

    def __init__(self, root: ET.Element, name: str = ""):
        self.name = name
        self.root = root
        self.dsp = self.setup = None
        for e in root.iter():
            if e.tag == "dspTreeMicProfile":
                self.dsp = e.attrib
            elif e.tag == "setupTreeMicProfile":
                self.setup = e.attrib
        if self.dsp is None:
            self.dsp = ET.SubElement(root, "dspTreeMicProfile").attrib
        if self.setup is None:
            self.setup = ET.SubElement(root, "setupTreeMicProfile").attrib
        self._parse()

    def change(self, tree: str, attr: str, value) -> None:
        """Write one attribute ("dsp" or "setup") and read everything again; a
        value the Utility would refuse is refused here, and nothing changes."""
        attrs = getattr(self, tree)
        old = attrs.get(attr)
        attrs[attr] = str(value)
        try:
            self._parse()
        except ProfileError:
            if old is None:
                del attrs[attr]
            else:
                attrs[attr] = old
            self._parse()
            raise

    def save(self, path=None) -> None:
        import os
        from pathlib import Path
        path = Path(path or self.path)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(('<?xml version="1.0" encoding="utf-8"?>\n'
                         + ET.tostring(self.root, encoding="unicode") + "\n").encode("utf-8"))
        os.replace(tmp, path)

    def _parse(self) -> None:
        dsp, setup = self.dsp, self.setup
        g = dsp.get
        # gate (Gate::new defaults, then the file)
        self.gate_threshold = -30
        if g("MIC_GATE_THRESOLD") is not None:            # sic: the Utility's spelling
            self.gate_threshold = _i8(g("MIC_GATE_THRESOLD"))
            _check(-59 <= self.gate_threshold <= 0, "gate threshold out of range")
        self.gate_attack = 0 if g("MIC_GATE_ATTACK") is None or _f(g("MIC_GATE_ATTACK")) > 45 else _u8(g("MIC_GATE_ATTACK"))
        self.gate_release = 19 if g("MIC_GATE_RELEASE") is None or _f(g("MIC_GATE_RELEASE")) > 45 else _u8(g("MIC_GATE_RELEASE"))
        self.gate_attenuation = 100 if g("MIC_GATE_ATTEN") is None else _u8(g("MIC_GATE_ATTEN"))
        _check(self.gate_attenuation <= 100, "gate attenuation is a percentage")
        # compressor
        self.comp_threshold = 0
        if g("MIC_COMP_THRESHOLD") is not None:
            self.comp_threshold = _i8(g("MIC_COMP_THRESHOLD"))
            _check(-40 <= self.comp_threshold <= 0, "compressor threshold out of range")
        self.comp_ratio = 9 if g("MIC_COMP_RATIO") is None or _f(g("MIC_COMP_RATIO")) > 14 else _u8(g("MIC_COMP_RATIO"))
        self.comp_attack = 1 if g("MIC_COMP_ATTACK") is None or _f(g("MIC_COMP_ATTACK")) > 19 else _u8(g("MIC_COMP_ATTACK"))
        self.comp_release = 9 if g("MIC_COMP_RELEASE") is None or _f(g("MIC_COMP_RELEASE")) > 19 else _u8(g("MIC_COMP_RELEASE"))
        self.comp_makeup = 0
        if g("MIC_COMP_MAKEUPGAIN") is not None:
            try:
                self.comp_makeup = _i8(g("MIC_COMP_MAKEUPGAIN"))
            except ProfileError:
                self.comp_makeup = 0
            _check(-6 <= self.comp_makeup <= 24, "compressor makeup gain out of range")
        # the rest of the dsp tree
        self.deess = _u8(g("MIC_DEESS_AMOUNT", "0"))
        self.bleep = _i8(g("BLEEP_LEVEL", "-20"))
        self.gate_mode = _u8(g("MIC_GATE_MODE", "2"))
        self.comp_select = _u8(g("MIC_COMP_SELECT", "1"))
        self.mini_eq = []
        for key, freq, (lo, hi) in MINI_EQ:
            gain = _i8(g(f"MIC_MINI_EQ_{key}_GAIN", "0"))
            _check(-9 <= gain <= 9, "EQ gain out of range")
            fq = freq if g(f"MIC_MINI_EQ_{key}_F") is None else _f(g(f"MIC_MINI_EQ_{key}_F"))
            _check(lo <= fq <= hi, f"mini EQ {key} frequency out of range")
            self.mini_eq.append((fq, gain))
        self.full_eq = []
        for key, freq, (lo, hi) in FULL_EQ:
            gain = _i8(g(f"MIC_EQ_{key}_GAIN", "0"))
            _check(-9 <= gain <= 9, "EQ gain out of range")
            fq = freq if g(f"MIC_EQ_{key}_F") is None else _f(g(f"MIC_EQ_{key}_F"))
            _check(lo <= fq <= hi, f"EQ {key} frequency out of range")
            self.full_eq.append((fq, gain))
        # the microphone
        self.mic_type = _u8(setup.get("MIC_TYPE", "0"))
        _check(self.mic_type <= 2, "mic type out of range")
        self.gains = {}
        for kind, attr in (("Dynamic", "DYNAMIC_MIC_GAIN"), ("Condenser", "CONDENSER_MIC_GAIN"), ("Jack", "TRS_MIC_GAIN")):
            v = int(_f(setup.get(attr, "0"))) // 65536 if setup.get(attr) is not None else 0
            _check(0 <= v <= 72, f"{attr} out of range")
            self.gains[kind] = v

    @classmethod
    def load(cls, path) -> "MicProfile":
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as e:
            raise ProfileError(f"cannot read {path}: {e}")
        from pathlib import Path
        m = cls(root, Path(path).stem)
        m.path = Path(path)
        return m

    def mic_kind(self) -> str:
        return {0: "Dynamic", 1: "Condenser", 2: "Jack"}.get(self.mic_type, "Jack")

    def gate_attenuation_db(self) -> int:
        if self.gate_attenuation > 99:
            return GATE_ATTENUATION[25]
        return GATE_ATTENUATION[int(np.float32(self.gate_attenuation) * np.float32(0.24))]   # f32, as the Utility


def f32(x) -> bytes:
    return struct.pack("<f", float(x))


def eq_freq_value(freq: float) -> int:
    """(24 * log2(f / 20)).round() in f32 - Rust rounds halves away from zero."""
    x = float(np.float32(24.0) * np.log2(np.float32(freq) / np.float32(20.0)))
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))
