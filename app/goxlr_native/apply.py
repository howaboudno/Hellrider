"""Applying a profile to a GoXLR Mini at start (stage 3).

`plan(...)` turns a profile, a mic profile and the Utility's device settings
into the exact list of commands the GoXLR Utility sends when it configures a
device (daemon/src/device.rs: Device::new -> apply_profile + apply_mic_profile,
Mini paths), in its order. `run(goxlr, steps)` sends them. Keeping the two
apart lets the plan be checked without hardware - against the Utility's own
log, line for line.

Ported from the GoXLR Utility 1.2.4 (MIT).
"""

import logging
import struct

from .model import (COMP_RATIOS, INPUT_CHANNEL, INPUTS, OUTPUTS, SUBMIX_CHANNELS, MicProfile, Profile,
                    eq_freq_value, f32)
from .protocol import CHANNELS, OUTPUT_POS

log = logging.getLogger("goxlr.apply")

# ---------------------------------------------------------------- what this firmware can do

def _ge(v, ref) -> bool:
    return tuple(v) >= tuple(ref)


def capabilities(firmware: tuple) -> dict:
    """GoXLR Mini firmware -> features (device.rs device_supports_*)."""
    return {"submix": _ge(firmware, (1, 2, 0, 46)), "mix2": _ge(firmware, (1, 3, 0, 0)),
            "animation": _ge(firmware, (1, 1, 8, 0))}


def device_settings(utility_device: dict | None) -> dict:
    """The Utility's per-device settings that change what is sent (with its defaults)."""
    d = utility_device or {}
    return {"vod_mode": d.get("vod_mode") or "Routable",
            "chat_mute_mutes_mic_to_chat": d.get("chat_mute_mutes_mic_to_chat", True) is not False,
            "lock_faders": d.get("lock_faders", True) is not False,
            "enable_monitor_with_fx": bool(d.get("enable_monitor_with_fx", False)),
            "hold_delay": int(d.get("hold_delay") or 500)}


# ---------------------------------------------------------------- the light map

# ColourTargets, in order: (profile element, colours, start in the 1.3.40 layout, kind)
COLOUR_TARGETS = [
    ("mute1", 2, 12, "plain"), ("mute2", 2, 14, "plain"), ("mute3", 2, 16, "plain"), ("mute4", 2, 18, "plain"),
    ("swear", 2, 126, "plain"), ("muteChat", 2, 128, "plain"),
    ("effects1", 2, 77, "plain"), ("effects2", 2, 79, "plain"), ("effects3", 2, 81, "plain"),
    ("effects4", 2, 83, "plain"), ("effects5", 2, 85, "plain"), ("effects6", 2, 87, "plain"),
    ("fxClear", 2, 124, "plain"), ("megaphoneEffect", 2, 118, "plain"), ("robotEffect", 2, 120, "plain"),
    ("hardtuneEffect", 2, 122, "plain"),
    ("sampleBankA", 2, 102, "plain"), ("sampleBankB", 2, 104, "plain"), ("sampleBankC", 2, 106, "plain"),
    ("sampleTopLeft", 2, 110, "sample"), ("sampleTopRight", 2, 112, "sample"),
    ("sampleBottomLeft", 2, 116, "sample"), ("sampleBottomRight", 2, 114, "sample"),
    ("sampleClear", 2, 108, "plain"),
    ("FaderMeter0", 2, 20, "fader"), ("FaderMeter1", 2, 34, "fader"), ("FaderMeter2", 2, 48, "fader"),
    ("FaderMeter3", 2, 62, "fader"),
    ("scribble1", 1, 0, "plain"), ("scribble2", 1, 2, "plain"), ("scribble3", 1, 4, "plain"),
    ("scribble4", 1, 6, "plain"),
    ("pitchEncoder", 3, 89, "encoder"), ("genderEncoder", 3, 92, "encoder"), ("reverbEncoder", 3, 95, "encoder"),
    ("echoEncoder", 3, 98, "encoder"),
    ("logoX", 2, 10, "plain"), ("logoX", 2, 8, "plain"),            # LogoX, InternalLight
]
MUTE_DEFAULT_COLOURS = {0: bytes([0xFF, 0xFF, 0x00, 0xFF]), 1: bytes([0, 0, 0, 0xFF])}


def colour_map(p: Profile, blank_mute: bool) -> bytes:
    """The 520-byte map (firmware with animations). blank_mute: a muted
    fader's meter goes dark - always so on a Mini."""
    out = bytearray(520)
    for element, count, start, kind in COLOUR_TARGETS:
        for i in range(count):
            if kind == "encoder":
                pos = start * 4 + (4 if i == 0 else 0 if i == 1 else i * 4)
            else:
                pos = start * 4 + i * 4
            default = MUTE_DEFAULT_COLOURS[i] if element.startswith("mute") and element != "muteChat" else b"\0" * 4
            if kind == "sample" and not p.sample_button_has_samples(element):
                j = 1 if i == 0 else 0 if i == 1 else i
                c = p.colour(element, j)
            elif kind == "fader" and blank_mute:
                fader = "ABCD"[int(element[-1])]
                c = b"\0" * 4 if p.fully_muted(p.mute_state(fader)) else p.colour(element, i)
            else:
                c = p.colour(element, i, default)
            out[pos:pos + 4] = c
    return bytes(out)


# button bit -> element whose state lights it (buttonstate.rs + profile.rs)
BUTTON_ELEMENTS = {4: "mute1", 9: "mute2", 14: "mute3", 19: "mute4", 22: "swear", 23: "muteChat",
                   0: "effects1", 5: "effects2", 10: "effects3", 15: "effects4", 1: "effects5", 6: "effects6",
                   21: "fxClear", 20: "megaphoneEffect", 11: "robotEffect", 16: "hardtuneEffect",
                   2: "sampleBankA", 7: "sampleBankB", 12: "sampleBankC", 3: "sampleTopLeft",
                   8: "sampleTopRight", 17: "sampleBottomLeft", 13: "sampleBottomRight", 18: "sampleClear"}


def button_states(p: Profile) -> list[str]:
    out = ["DimmedColour1"] * 24
    for bit, element in BUTTON_ELEMENTS.items():
        out[bit] = p.button_light(element, sample=element.startswith("sample") and element != "sampleClear"
                                  and not element.startswith("sampleBank"))
    out[23] = p.cough_light()
    return out


# ---------------------------------------------------------------- routing

def _transient(p: Profile, s: dict, router: dict, channel: str, to_x, to_all, fn, caps) -> None:
    """device.rs apply_transient_channel_routing"""
    if not to_x or to_all or fn == "All":
        if channel == "Mic" and (to_all or (to_x and fn == "All")):
            for o in router:
                router[o] = False
        return
    if fn == "ToStream":
        router["BroadcastMix"] = False
        if s["vod_mode"] == "StreamNoMusic":
            router["StreamMix2" if caps["mix2"] else "Sampler"] = False
    elif fn == "ToVoiceChat":
        router["ChatMic"] = False
    elif fn == "ToPhones":
        router["Headphones"] = False
    elif fn == "ToLineOut":
        router["LineOut"] = False
    elif fn == "ToStream2":
        router["StreamMix2"] = False
    elif fn == "ToStreams":
        router["BroadcastMix"] = False
        router["StreamMix2"] = False


def routing_rows(p: Profile, s: dict, caps: dict, input_name: str) -> tuple[bytes, bytes]:
    """device.rs apply_routing + apply_channel_routing, for one input."""
    router = p.router(input_name)
    if input_name == "Microphone" and s["enable_monitor_with_fx"] and p.fx_enabled():
        router["Headphones"] = True
    if s["vod_mode"] == "StreamNoMusic":
        ch = "StreamMix2" if caps["mix2"] else "Sampler"
        router[ch] = False if input_name == "Music" else router["BroadcastMix"]
    channel = INPUT_CHANNEL[input_name]
    for f in "ABCD":
        if p.fader_channel(f) == channel:
            _transient(p, s, router, channel, *p.mute_state(f), caps)
    if channel == "Mic":
        for f in "ABCD":                                   # apply_transient_chat_mic_mute
            if p.fader_channel(f) == "Chat" and p.fully_muted(p.mute_state(f)) and s["chat_mute_mutes_mic_to_chat"]:
                router["ChatMic"] = False
        _toggle, to_x, to_all, fn = p.cough_state()
        _transient(p, s, router, "Mic", to_x, to_all, fn, caps)
    monitor = p.monitoring_mix()
    if monitor != "Headphones":
        router["Headphones"] = router[monitor]
    size = 26 if caps["mix2"] else 22
    left, right = bytearray(size), bytearray(size)
    for out in OUTPUTS:
        if out == "StreamMix2" and not caps["mix2"]:
            continue
        if router[out]:
            lp, rp = OUTPUT_POS[out]
            left[lp] = right[rp] = 0x20
    ht = 25 if caps["mix2"] else 21
    src = p.hardtune_source()
    if src == "ALL":
        if input_name in ("Music", "Game", "LineIn", "System"):
            left[ht] = right[ht] = 0x04
    elif input_name == {"MUSIC": "Music", "GAME": "Game", "LINEIN": "LineIn", "SYSTEM": "System"}.get(src, "Music"):
        left[ht] = right[ht] = 0x10
    return bytes(left), bytes(right)


# ---------------------------------------------------------------- the mic

MIC_PARAM = {"MicType": 0x000, "DynamicGain": 0x001, "CondenserGain": 0x002, "JackGain": 0x003,
             "GateThreshold": 0x30200, "GateAttack": 0x30400, "GateRelease": 0x30600, "GateAttenuation": 0x30900,
             "CompressorThreshold": 0x60200, "CompressorRatio": 0x60300, "CompressorAttack": 0x60400,
             "CompressorRelease": 0x60600, "CompressorMakeUpGain": 0x60700, "BleepLevel": 0x70100}
MINI_EQ_PARAMS = [(0x40000, 0x40001), (0x40003, 0x40004), (0x40006, 0x40007),
                  (0x50000, 0x50001), (0x50003, 0x50004), (0x50006, 0x50007)]
EFFECT = {"DeEsser": 0x000B, "GateThreshold": 0x0011, "GateAttack": 0x0016, "GateRelease": 0x0017,
          "GateAttenuation": 0x0015, "CompressorThreshold": 0x013D, "CompressorRatio": 0x013C,
          "CompressorAttack": 0x013E, "CompressorRelease": 0x013F, "CompressorMakeUpGain": 0x0140,
          "GateEnabled": 0x0014, "BleepLevel": 0x0073, "GateMode": 0x0010, "MicInputMute": 0x0158}
FULL_EQ_EFFECTS = [(0x0126, 0x0127), (0x00F8, 0x00F9), (0x0113, 0x0114), (0x0129, 0x012A), (0x0116, 0x0117),
                   (0x011D, 0x011E), (0x012C, 0x012D), (0x0120, 0x0121), (0x0109, 0x010A), (0x012F, 0x0130)]


def _gain(v: int) -> bytes:
    return b"\0\0" + struct.pack("<H", v)


def mic_muted(p: Profile) -> bool:
    _t, to_x, to_all, fn = p.cough_state()
    by_fader = p.mic_fader is not None and p.fully_muted(p.mute_state(p.mic_fader))
    return to_all or (to_x and fn == "All") or by_fader


def mic_params(m: MicProfile) -> list[tuple[int, bytes]]:
    kind = m.mic_kind()
    gain_key = {"Dynamic": "DynamicGain", "Condenser": "CondenserGain", "Jack": "JackGain"}[kind]
    params = [(MIC_PARAM["MicType"], b"\x01\0\0\0" if kind == "Condenser" else b"\0\0\0\0"),
              (MIC_PARAM[gain_key], _gain(m.gains[kind])),
              (MIC_PARAM["GateThreshold"], f32(m.gate_threshold)),
              (MIC_PARAM["GateAttack"], f32(m.gate_attack)),
              (MIC_PARAM["GateRelease"], f32(m.gate_release)),
              (MIC_PARAM["GateAttenuation"], f32(m.gate_attenuation_db())),
              (MIC_PARAM["CompressorThreshold"], f32(m.comp_threshold)),
              (MIC_PARAM["CompressorRatio"], f32(COMP_RATIOS[m.comp_ratio] if m.comp_ratio < len(COMP_RATIOS) else 1.0)),
              (MIC_PARAM["CompressorAttack"], f32(m.comp_attack)),
              (MIC_PARAM["CompressorRelease"], f32(m.comp_release)),
              (MIC_PARAM["CompressorMakeUpGain"], f32(m.comp_makeup)),
              (MIC_PARAM["BleepLevel"], f32(m.bleep * 65536.0))]
    for (fk, gk), (freq, gain) in zip(MINI_EQ_PARAMS, m.mini_eq):
        params += [(fk, f32(freq)), (gk, f32(gain))]
    return params


def mic_effects(m: MicProfile, p: Profile) -> list[tuple[int, int]]:
    fx = [(EFFECT["DeEsser"], m.deess), (EFFECT["GateThreshold"], m.gate_threshold),
          (EFFECT["GateAttack"], m.gate_attack), (EFFECT["GateRelease"], m.gate_release),
          (EFFECT["GateAttenuation"], m.gate_attenuation_db()),
          (EFFECT["CompressorThreshold"], m.comp_threshold), (EFFECT["CompressorRatio"], m.comp_ratio),
          (EFFECT["CompressorAttack"], m.comp_attack), (EFFECT["CompressorRelease"], m.comp_release),
          (EFFECT["CompressorMakeUpGain"], m.comp_makeup), (EFFECT["GateEnabled"], 1),
          (EFFECT["BleepLevel"], m.bleep), (EFFECT["GateMode"], m.gate_mode),
          (EFFECT["MicInputMute"], 1 if mic_muted(p) else 0)]
    for (fk, gk), (freq, gain) in zip(FULL_EQ_EFFECTS, m.full_eq):
        fx += [(fk, eq_freq_value(freq)), (gk, gain)]
    return fx


# ---------------------------------------------------------------- the whole start-up

def plan(p: Profile, m: MicProfile, settings: dict, firmware: tuple) -> list[tuple]:
    """[(method name on device.GoXLR, *args)] - Device::new for a Mini, no
    previous state (a fresh start)."""
    caps = capabilities(firmware)
    s = settings
    steps = []
    # faders
    p.mic_fader = None
    for f in "ABCD":
        ch = p.fader_channel(f)
        steps.append(("set_fader", f, ch))
        if ch == "Mic":
            p.mic_fader = f
    # mute states (apply_cough_from_profile / apply_mute_from_profile)
    for ch in CHANNELS:
        if ch == "Mic":
            toggle, to_x, to_all, fn = p.cough_state()
            if not toggle and to_x:                        # a held cough cannot outlive a restart
                p.cough_on = False
                p.cough_blink = False
                continue
            by_fader = p.mic_fader is not None and p.fully_muted(p.mute_state(p.mic_fader))
            steps.append(("set_channel_state", "Mic", bool(to_all or (to_x and fn == "All") or by_fader)))
        elif p.fader_of(ch):
            steps.append(("set_channel_state", ch, p.fully_muted(p.mute_state(p.fader_of(ch)))))
        else:
            steps.append(("set_channel_state", ch, False))
    # volumes, in channel order (no previous volumes to smooth from)
    for ch in CHANNELS:
        steps.append(("set_volume", ch, p.volume(ch)))
    # submix
    if caps["submix"]:
        enabled = p.submix_enabled()
        n = 5 if caps["mix2"] else 4
        mix_a, mix_b = [0xFF] * n, [0xFF] * n
        i = 0
        for out_index, out in enumerate(OUTPUTS):
            if out == "Headphones":
                steps.append(("set_monitored_mix", p.submix_mix("Headphones") if enabled else 0))
                continue
            if out == "StreamMix2" and not caps["mix2"]:
                continue
            if enabled:
                if s["vod_mode"] == "StreamNoMusic" and out in ("Sampler", "StreamMix2"):
                    mix = p.submix_mix("BroadcastMix")
                else:
                    mix = p.submix_mix(out)
                (mix_a if mix == 0 else mix_b)[i] = out_index * 2
            else:
                mix_a[i] = out_index * 2
            i += 1
        steps.append(("set_channel_mixes", bytes(mix_a + mix_b)))
        if enabled:
            for ch in CHANNELS:
                if ch in SUBMIX_CHANNELS:
                    vol = (int(p.volume(ch) * p.submix_ratio(ch)) if p.submix_linked(ch)
                           else p.submix_volume(ch))
                    steps.append(("set_sub_volume", ch, max(0, min(255, vol))))
        steps.append(("set_volume", "MicMonitor", 255 if enabled else p.volume("MicMonitor")))
    # lights
    blank_mute = True                                     # a Mini (or locked faders)
    if caps["animation"]:
        steps.append(("set_colour_map", colour_map(p, blank_mute)))
        mode, mod1, mod2, wf = p.animation()
        steps.append(("set_animation", mode != "None", ["RetroRainbow", "RainbowDark", "RainbowBright",
                                                        "Simple", "Ripple", "None"].index(mode), mod1, mod2, wf))
    else:
        steps.append(("set_colour_map", _old_layout(colour_map(p, blank_mute))))
    for f in "ABCD":
        steps.append(("set_fader_display", f, *p.fader_display(f)))
    steps.append(("set_button_states", button_states(p)))
    # routing
    for name, _ in INPUTS:
        steps.append(("set_routing", name, *routing_rows(p, s, caps, name)))
    # the mic profile (apply_mic_profile)
    kind = m.mic_kind()
    gain_key = {"Dynamic": 0x001, "Condenser": 0x002, "Jack": 0x003}[kind]
    steps.append(("set_mic_params", [(0x000, b"\x01\0\0\0" if kind == "Condenser" else b"\0\0\0\0"),
                                     (gain_key, _gain(m.gains[kind]))]))
    steps.append(("set_mic_params", mic_params(m)))
    steps.append(("set_effect_values", mic_effects(m, p)))
    return steps


def _old_layout(_map520: bytes) -> bytes:
    raise NotImplementedError("GoXLR Mini firmware older than 1.1.8 uses the 328-byte light map - "
                              "update the firmware with TC-Helicon's app first")


def run(goxlr, steps: list[tuple]) -> None:
    for name, *args in steps:
        getattr(goxlr, name)(*args)


def describe(steps: list[tuple]) -> list[str]:
    """One line per step, in the Utility's log wording where it has one."""
    out = []
    for name, *a in steps:
        if name == "set_fader":
            out.append(f"Setting Fader {a[0]} to {a[1]}")
        elif name == "set_volume":
            out.append(f"Setting volume for {a[0]} to {a[1]}")
        elif name == "set_channel_state":
            out.append(f"Channel {a[0]} {'Muted' if a[1] else 'Unmuted'}")
        else:
            out.append(name + (f" {a[0]}" if a and isinstance(a[0], str) else ""))
    return out
