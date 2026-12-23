"""Hellrider's own GoXLR protocol (app/goxlr_native), against a stand-in
device that answers the way the GoXLR Utility's code expects one to."""

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.goxlr_native import protocol as P
from app.goxlr_native.device import GoXLR


class FakeGoXLR:
    """A transport with a GoXLR Mini behind it."""

    def __init__(self, replies=None, skew_once=False):
        self.sent = []                # (command id, body, index)
        self.ready = False
        self.pending = None
        self.replies = replies or {}  # command id -> body
        self.skew_once = skew_once
        self.activated = False
        self.closed = False

    def send_request(self, request, value, index, data):
        if request == 1:              # soft reset
            self.pending = b"\0" * 16
            self.ready = True
            return
        assert request == 2 and self.activated, "commands only after the vendor interface is up"
        cid, length, idx = struct.unpack_from("<IHH", data, 0)
        body = data[16:]
        assert len(body) == length
        self.sent.append((cid, bytes(body), idx))
        reply = self.replies.get(cid, b"")
        if self.skew_once and cid != 0:
            self.skew_once = False
            idx += 7                  # out of step: the reply carries another index
        self.pending = struct.pack("<IHH8x", cid, len(reply), idx) + reply
        self.ready = True

    def read_response(self, request, value, index, length):
        if request == 0:
            self.activated = True
            return b"\0" * 24
        assert request == 3
        out, self.pending = self.pending, None
        return out

    def wait_data(self, timeout):
        r, self.ready = self.ready, False
        return r

    def close(self):
        self.closed = True


def attached(**kw):
    t = FakeGoXLR(**kw)
    return t, GoXLR(t).attach()


def test_commands_are_framed_and_counted():
    t, g = attached()
    g.set_volume("Music", 81)
    g.set_fader("C", "Music")
    assert t.sent == [(P.Cmd.volume("Music"), bytes([81]), 1),
                      (P.Cmd.fader("C"), bytes([P.CHANNEL["Music"], 0, 0, 0]), 2)]
    assert P.Cmd.volume("Music") == (0x806 << 12) | 7


def test_out_of_step_resyncs_once_and_retries():
    t, g = attached(skew_once=True)
    g.set_channel_state("Chat", True)
    ids = [c for c, _, _ in t.sent]
    assert ids == [P.Cmd.channel_state("Chat"), P.Cmd.RESET_COMMAND_INDEX, P.Cmd.channel_state("Chat")]
    assert t.sent[-1][1] == bytes([P.MUTED])


def test_no_reply_means_disconnected():
    t, g = attached()
    t.wait_data = lambda timeout: False
    with pytest.raises(P.Disconnected):
        g.set_volume("Game", 1)


def test_the_command_index_wraps_through_a_reset():
    t, g = attached()
    g.proto.count = 0xFFFF
    g.set_volume("Game", 2)
    assert [(c, i) for c, _, i in t.sent] == [(0, 0), (P.Cmd.volume("Game"), 1)]


def test_firmware_commands_are_refused():
    t, g = attached()
    for cid in ((0x810 << 12) | 0, (0x004 << 12) | 2):
        with pytest.raises(P.ProtocolError):
            g.proto.request(cid)
    assert t.sent == []


def test_reading_firmware_serial_and_buttons():
    fw = struct.pack("<6I", (1 << 12) | (3 << 8) | 1, 50, 0, 1, 50, (1 << 20) | (3 << 12) | 1)
    serial = b"S000000001DI7".ljust(24, b"\0") + b"20200101\0"
    bits = (1 << 4) | (1 << 23)                     # fader 1 mute + mic mute held
    buttons = struct.pack("<I", bits) + bytes([0, 0, 0xFF, 2]) + bytes([255, 143, 81, 102])
    t, g = attached(replies={P.Cmd.hardware_info(0): fw, P.Cmd.hardware_info(1): serial,
                             P.Cmd.GET_BUTTON_STATES: buttons})
    assert g.firmware() == {"firmware": "1.3.1.50", "fpga_count": 1, "dice": "1.3.1.50"}
    assert g.serial() == ("S000000001DI7", "20200101")
    st = g.button_states()
    assert st["pressed"] == {"Fader1Mute", "MicrophoneMute"}
    assert st["volumes"] == [255, 143, 81, 102] and st["encoders"] == [0, 0, -1, 2]


def test_routing_and_mic_params_payloads():
    t, g = attached()
    row = bytearray(22)
    row[P.OUTPUT_POS["Headphones"][0]] = 0x20
    g.set_routing("Music", row, row)
    g.set_mic_params([(0x0B, b"\x01\x00\x00\x00")])
    assert [c for c, _, _ in t.sent] == [P.Cmd.routing(0x0E), P.Cmd.routing(0x0F), P.Cmd.SET_MIC_PARAMETERS]
    assert t.sent[2][1] == struct.pack("<I", 0x0B) + b"\x01\x00\x00\x00"
    with pytest.raises(ValueError):
        g.set_colour_map(b"\0" * 10)


# ---------------------------------------------------------------- profiles (stage 2, reading)

def test_profiles_and_the_utilitys_choice_are_read(tmp_path):
    import json
    import zipfile
    from app.goxlr_native.profile import read_mic_profile, read_profile, utility_choice
    (tmp_path / "config").mkdir()
    (tmp_path / "data" / "profiles").mkdir(parents=True)
    (tmp_path / "data" / "mic-profiles").mkdir(parents=True)
    (tmp_path / "config" / "settings.json").write_text(json.dumps(
        {"profile_directory": None, "mic_profile_directory": None,
         "devices": {"S1": {"profile": "Table", "mic_profile": "Voice"}}}), encoding="utf-8")
    xml = ('<?xml version="1.0" encoding="utf-8"?><ValueTreeRoot version="2" device="36832">'
           '<submixerTree chatLevel="237"><monitorTree headphoneMix="1"/></submixerTree>'
           '<mixerTree musicLevel="81"/><muteChat coughButtonToggleSetting="0"/></ValueTreeRoot>')
    with zipfile.ZipFile(tmp_path / "data" / "profiles" / "Table.goxlr", "w") as z:
        z.writestr("profile.xml", xml)
    (tmp_path / "data" / "mic-profiles" / "Voice.goxlrMicProfile").write_text(
        '<MicProfileTree><dspTreeMicProfile MIC_GATE_THRESOLD="-40"/>'
        '<setupTreeMicProfile MIC_TYPE="0"/></MicProfileTree>', encoding="utf-8")
    c = utility_choice("S1", base=tmp_path)
    assert c["profile"] == "Table" and c["mic_profile"] == "Voice"
    p = read_profile(c["profile_path"])
    assert p["mixerTree"]["musicLevel"] == "81" and p["monitorTree"]["headphoneMix"] == "1"
    assert p["_root"]["device"] == "36832"
    assert read_mic_profile(c["mic_profile_path"])["dspTreeMicProfile"]["MIC_GATE_THRESOLD"] == "-40"
    assert utility_choice("S1", base=tmp_path / "nowhere") == {}


# ---------------------------------------------------------------- stage 3: applying a profile

import xml.etree.ElementTree as ET  # noqa: E402

from app.goxlr_native import apply as A  # noqa: E402
from app.goxlr_native.model import MicProfile, Profile, ProfileError, eq_freq_value  # noqa: E402

FW = (1, 3, 1, 50)


def make_profile(**over):
    """A small profile.xml: faders A mic, B chat, C music, D system."""
    el = {
        "FaderMeter0": {"FaderMeter0listIndex": "0", "FaderMeter0colour0": "FF00FF66", "FaderMeter0colour1": "FFFF0005",
                        "FaderMeter0Display": "GRADIENT_METER"},
        "FaderMeter1": {"FaderMeter1listIndex": "1"}, "FaderMeter2": {"FaderMeter2listIndex": "2"},
        "FaderMeter3": {"FaderMeter3listIndex": "6"},
        "mixerTree": {"micLevel": "255", "musicLevel": "81", "chatLevel": "143", "musicToHP": "8192",
                      "musicToStream": "8192", "musicToVOD": "8192", "gameToStream": "8192", "gameToVOD": "0",
                      "micToStream": "8192", "micToChat": "8192", "micToHP": "0", "micToVOD": "8192"},
        "muteChat": {"coughButtonToggleSetting": "1", "coughButtonIsOn": "0", "blink": "0",
                     "coughButtonMuteSourceSelection": "0", "muteChatoffStyle": "DIMMED"},
        "submixerTree": {"submixMode": "0"},
        "animationTree": {"animationMode": "5", "mod1": "0", "mod2": "0", "mod3": "0"},
        "hardtuneEffectpreset1": {"HARDTUNE_SOURCE": "ALL"},
        "selectedContext": {"selectedEffectBank": "effects1", "selectedSampleStack": "sampleStackA"},
        "pitchEncoder": {"pitchEncodercolour0": "FF112233", "pitchEncodercolour1": "FF445566"},
    }
    for n in "1234":
        el[f"mute{n}"] = {f"mute{n}state": "0", f"mute{n}blink": "0", f"mute{n}Function": "Mute All",
                          f"mute{n}colour0": "FF00FFFF", f"mute{n}colour1": "FFFFFFFF"}
    for k, v in over.items():
        el.setdefault(k, {}).update(v)
    root = ET.Element("ValueTreeRoot", {"version": "2", "device": "36832"})
    for tag, attrs in el.items():
        node = ET.SubElement(root, tag, attrs)
        if tag == "submixerTree":
            ET.SubElement(node, "monitorTree", {"monitoredOutput": "0"})
    return Profile(root, "Test")


def make_mic(**over):
    dsp = {"MIC_GATE_THRESOLD": "-40", "MIC_GATE_ATTEN": "50", "MIC_GATE_ATTACK": "0", "MIC_GATE_RELEASE": "25",
           "MIC_COMP_THRESHOLD": "-15", "MIC_COMP_RATIO": "9", "MIC_COMP_ATTACK": "9", "MIC_COMP_RELEASE": "13",
           "MIC_EQ_2KHZ_F": "2000", "MIC_MINI_EQ_1KHZ_F": "2049", "BLEEP_LEVEL": "-20", "MIC_GATE_MODE": "2"}
    dsp.update(over)
    root = ET.Element("MicProfileTree")
    ET.SubElement(root, "dspTreeMicProfile", dsp)
    ET.SubElement(root, "setupTreeMicProfile", {"MIC_TYPE": "0", "DYNAMIC_MIC_GAIN": "3997696"})
    return MicProfile(root, "Voice")


SETTINGS = A.device_settings({"vod_mode": "StreamNoMusic", "chat_mute_mutes_mic_to_chat": True})


def steps_named(steps, name):
    return [s for s in steps if s[0] == name]


def test_a_plain_start_sets_faders_mutes_volumes_in_the_utilitys_order():
    steps = A.plan(make_profile(), make_mic(), SETTINGS, FW)
    assert [s[1:] for s in steps_named(steps, "set_fader")] == [("A", "Mic"), ("B", "Chat"), ("C", "Music"), ("D", "System")]
    assert all(not s[2] for s in steps_named(steps, "set_channel_state"))
    vols = dict(s[1:] for s in steps_named(steps, "set_volume")[:11])
    assert vols["Mic"] == 255 and vols["Music"] == 81 and vols["Console"] == 128 and vols["LineOut"] == 255
    order = [s[0] for s in steps]
    assert order.index("set_channel_mixes") < order.index("set_colour_map") < order.index("set_button_states") \
        < order.index("set_routing") < order.index("set_effect_values")


def test_mute_all_mutes_the_channel_and_darkens_its_meter():
    p = make_profile(mute1={"mute1blink": "1"})                # fader A (mic) muted to all
    steps = A.plan(p, make_mic(), SETTINGS, FW)
    assert ("set_channel_state", "Mic", True) in steps
    cmap = steps_named(steps, "set_colour_map")[0][1]
    assert cmap[20 * 4:20 * 4 + 8] == bytes(8)                 # FadeMeter1, both colours, dark
    fx = dict(steps_named(steps, "set_effect_values")[0][1])
    assert fx[A.EFFECT["MicInputMute"]] == 1
    left, right = next(s[2:] for s in steps if s[0] == "set_routing" and s[1] == "Microphone")
    assert left == bytes(26) and right == bytes(26)            # the mic goes nowhere
    assert steps_named(steps, "set_button_states")[0][1][4] == "Flashing"


def test_mute_to_stream_only_drops_the_stream_routes():
    p = make_profile(mute3={"mute3state": "1", "mute3Function": "Mute to Stream 1"})    # music
    steps = A.plan(p, make_mic(), SETTINGS, FW)
    assert ("set_channel_state", "Music", False) in steps
    left, _ = next(s[2:] for s in steps if s[0] == "set_routing" and s[1] == "Music")
    assert left[1] == 0x20 and left[5] == 0 and left[21] == 0  # phones yes, stream 1 and 2 no


def test_stream_no_music_keeps_music_off_stream_mix_2():
    steps = A.plan(make_profile(), make_mic(), SETTINGS, FW)
    rows = {s[1]: s[2] for s in steps if s[0] == "set_routing"}
    assert rows["Music"][21] == 0                              # musicToVOD=8192, but not with StreamNoMusic
    assert rows["Game"][21] == 0x20                            # gameToVOD=0, follows the stream instead
    assert rows["Music"][25] == 0x04 and rows["Microphone"][25] == 0   # HardTune "all": music/game/linein/system


def test_a_held_cough_does_not_survive_a_start():
    p = make_profile(muteChat={"coughButtonToggleSetting": "0", "coughButtonIsOn": "1"})
    steps = A.plan(p, make_mic(), SETTINGS, FW)
    assert not any(s[0] == "set_channel_state" and s[1] == "Mic" for s in steps)
    assert steps_named(steps, "set_button_states")[0][1][23] == "DimmedColour1"


def test_colours_are_sent_blue_green_red_alpha_and_encoders_swap_their_first_two():
    cmap = steps_named(A.plan(make_profile(), make_mic(), SETTINGS, FW), "set_colour_map")[0][1]
    assert len(cmap) == 520
    assert cmap[12 * 4:12 * 4 + 4] == bytes([0xFF, 0xFF, 0x00, 0xFF])      # mute1 colour0 FF00FFFF
    assert cmap[89 * 4 + 4:89 * 4 + 8] == bytes([0x33, 0x22, 0x11, 0xFF])  # pitch colour0 -> second slot
    assert cmap[89 * 4:89 * 4 + 4] == bytes([0x66, 0x55, 0x44, 0xFF])


def test_mic_values_match_the_utility():
    """Numbers from the GoXLR Utility's own log for the same settings."""
    fx = dict(steps_named(A.plan(make_profile(), make_mic(), SETTINGS, FW), "set_effect_values")[0][1])
    assert fx[A.EFFECT["GateAttenuation"]] == -18 and fx[A.EFFECT["GateThreshold"]] == -40
    assert fx[0x012C] == 159 and fx[0x0126] == 16 and fx[0x012F] == 231   # 2 kHz, 31.5 Hz, 16 kHz
    assert eq_freq_value(1000) == 135 and eq_freq_value(8000) == 207


def test_old_firmware_gets_no_submix_and_short_routing_rows():
    steps = A.plan(make_profile(), make_mic(), SETTINGS, (1, 2, 0, 40))
    assert not steps_named(steps, "set_channel_mixes")
    assert all(len(s[2]) == 22 for s in steps_named(steps, "set_routing"))


def test_out_of_range_values_are_refused_like_the_utility_does():
    with pytest.raises(ProfileError):
        make_mic(MIC_GATE_THRESOLD="-70")
    with pytest.raises(ProfileError):
        make_profile(FaderMeter0={"FaderMeter0listIndex": "42"})


def test_bring_up_runs_the_plan_on_the_device():
    from app.goxlr_native.startup import bring_up
    fw = struct.pack("<6I", (1 << 12) | (3 << 8) | 1, 50, 0, 1, 50, (1 << 20) | (3 << 12) | 1)
    t = FakeGoXLR(replies={P.Cmd.hardware_info(0): fw, P.Cmd.hardware_info(1): b"S1".ljust(24, b"\0")})
    r = bring_up(t, profiles=(make_profile(), make_mic(), SETTINGS))
    assert r["serial"] == "S1" and r["firmware"] == "1.3.1.50" and r["steps"] > 40
    sent = [c for c, _, _ in t.sent]
    assert P.Cmd.fader("A") in sent and P.Cmd.SET_COLOUR_MAP in sent and P.Cmd.SET_EFFECT_PARAMETERS in sent


def test_a_broken_profile_falls_back_on_the_utilitys_backup(tmp_path):
    import json
    import zipfile
    from app.goxlr_native.startup import load_profiles
    for d in ("config", "data/profiles", "data/mic-profiles", "data/backups"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "config" / "settings.json").write_text(json.dumps(
        {"devices": {"S1": {"profile": "Table", "mic_profile": "Voice", "vod_mode": "StreamNoMusic"}}}))
    (tmp_path / "data" / "profiles" / "Table.goxlr").write_bytes(b"not a zip")
    with zipfile.ZipFile(tmp_path / "data" / "backups" / "Table.goxlr", "w") as z:
        z.writestr("profile.xml", ET.tostring(make_profile().root))
    (tmp_path / "data" / "mic-profiles" / "Voice.goxlrMicProfile").write_text(
        "<MicProfileTree><dspTreeMicProfile/><setupTreeMicProfile MIC_TYPE=\"1\"/></MicProfileTree>")
    p, m, s = load_profiles("S1", base=tmp_path)
    assert p.fader_channel("B") == "Chat" and m.mic_kind() == "Condenser" and s["vod_mode"] == "StreamNoMusic"


# ---------------------------------------------------------------- stage 4: live buttons and faders

from app.goxlr_native.live import Live  # noqa: E402


class Board:
    """The device side of Live: scripted button states, every command recorded."""

    def __init__(self):
        self.pressed, self.volumes = set(), [0, 0, 0, 0]
        self.calls = []

    def button_states(self):
        return {"pressed": set(self.pressed), "volumes": list(self.volumes), "encoders": [0] * 4}

    def __getattr__(self, name):
        if not name.startswith("set_"):
            raise AttributeError(name)
        return lambda *a: self.calls.append((name, *a))

    def named(self, name):
        return [c[1:] for c in self.calls if c[0] == name]


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def live_with(profile=None, **settings):
    board, clock, seen = Board(), Clock(), []
    s = dict(SETTINGS, **settings)
    lv = Live(board, profile or make_profile(), make_mic(), s, FW, save=False, clock=clock,
              on_change=lambda kind, **d: seen.append((kind, d)))
    return lv, board, clock, seen


def HOLD_COUGH():
    return make_profile(muteChat={"coughButtonToggleSetting": "0"})


def tap(lv, board, clock, button, hold=0.0):
    board.pressed.add(button)
    lv.monitor_inputs()
    clock.t += hold
    lv.update_state()
    board.pressed.discard(button)
    lv.monitor_inputs()
    clock.t += 0.1


def routed(board, name):
    return [r[1:] for r in board.named("set_routing") if r[0] == name][-1]


def test_a_tap_on_a_mute_all_button_mutes_and_a_second_tap_unmutes():
    lv, board, clock, seen = live_with()
    tap(lv, board, clock, "Fader1Mute")                       # fader A = mic, "Mute All"
    assert ("Mic", True) in board.named("set_channel_state")
    assert lv.profile.mute_state("A")[0] is True
    assert board.named("set_button_states")[-1][0][4] == "Colour1"
    assert board.named("set_colour_map")[-1][0][20 * 4:20 * 4 + 8] == bytes(8)    # meter dark
    board.calls.clear()
    tap(lv, board, clock, "Fader1Mute")
    assert ("Mic", False) in board.named("set_channel_state")
    assert lv.profile.mute_state("A")[:2] == (False, False)
    fx = dict(board.named("set_effect_values")[-1][0])
    assert fx[A.EFFECT["MicInputMute"]] == 0
    assert [k for k, _ in seen] == ["mute", "mute"]


def test_holding_a_mute_button_mutes_to_all_and_blinks():
    p = make_profile(mute3={"mute3Function": "Mute to Stream 1"})      # music
    lv, board, clock, _ = live_with(p)
    tap(lv, board, clock, "Fader3Mute", hold=0.6)
    assert ("Music", True) in board.named("set_channel_state")
    assert lv.profile.mute_state("C") == (True, True, "ToStream")
    assert board.named("set_button_states")[-1][0][14] == "Flashing"
    board.calls.clear()
    tap(lv, board, clock, "Fader3Mute")                       # a tap undoes it
    assert ("Music", False) in board.named("set_channel_state")
    assert lv.profile.mute_state("C")[:2] == (False, False)


def test_a_short_hold_is_still_a_tap():
    p = make_profile(mute3={"mute3Function": "Mute to Stream 1"})
    lv, board, clock, _ = live_with(p, hold_delay=500)
    tap(lv, board, clock, "Fader3Mute", hold=0.3)
    assert not board.named("set_channel_state")              # muted to stream only
    left, _ = routed(board, "Music")
    assert left[5] == 0 and left[1] == 0x20                  # off stream, still in the phones


def test_muting_chat_takes_the_mic_out_of_chat():
    lv, board, clock, _ = live_with()
    tap(lv, board, clock, "Fader2Mute")                       # fader B = chat
    left, _ = routed(board, "Microphone")
    assert left[9] == 0 and left[5] == 0x20                  # not to chat, still to stream


def test_the_cough_button_held_mutes_only_while_held():
    lv, board, clock, seen = live_with(HOLD_COUGH())
    board.pressed.add("MicrophoneMute")                       # hold-to-mute, "Mute All"
    lv.monitor_inputs()
    assert ("Mic", True) in board.named("set_channel_state")
    assert board.named("set_button_states")[-1][0][23] == "Colour1"
    board.pressed.clear()
    lv.monitor_inputs()
    assert board.named("set_channel_state")[-1] == ("Mic", False)
    assert board.named("set_button_states")[-1][0][23] == "DimmedColour1"


def test_a_toggle_cough_button_latches_and_a_hold_mutes_to_all():
    p = make_profile(muteChat={"coughButtonToggleSetting": "1", "coughButtonMuteSourceSelection": "2"})
    lv, board, clock, _ = live_with(p)                        # toggle, mute to voice chat
    tap(lv, board, clock, "MicrophoneMute")
    assert not board.named("set_channel_state")
    left, _ = routed(board, "Microphone")
    assert left[9] == 0 and left[5] == 0x20
    tap(lv, board, clock, "MicrophoneMute")                   # off again
    left, _ = routed(board, "Microphone")
    assert left[9] == 0x20
    tap(lv, board, clock, "MicrophoneMute", hold=0.6)         # held: everything
    assert ("Mic", True) in board.named("set_channel_state")
    assert lv.profile.cough_blink is True


def test_the_cough_button_does_not_unmute_a_mic_muted_by_its_fader():
    lv, board, clock, _ = live_with(HOLD_COUGH())
    tap(lv, board, clock, "Fader1Mute")                       # mic fader muted to all
    board.calls.clear()
    tap(lv, board, clock, "MicrophoneMute")                   # press + release of hold-to-mute
    assert ("Mic", False) not in board.named("set_channel_state")


def test_bleep_lights_while_held():
    lv, board, clock, seen = live_with()
    board.pressed.add("Bleep")
    lv.monitor_inputs()
    assert board.named("set_button_states")[-1][0][22] == "Colour1"
    board.pressed.clear()
    lv.monitor_inputs()
    assert board.named("set_button_states")[-1][0][22] != "Colour1"
    assert seen == [("bleep", {"on": True}), ("bleep", {"on": False})]


def test_a_moved_fader_changes_the_channel_volume_but_an_unmoved_one_does_not():
    lv, board, clock, seen = live_with()
    lv.monitor_inputs()
    assert not seen                                           # 0 = not reported yet
    board.volumes = [0, 0, 200, 0]                            # fader C = music
    lv.monitor_inputs()
    assert lv.profile.volume("Music") == 200 and seen[-1] == ("volume", {"channel": "Music", "volume": 200})
    assert not board.named("set_volume")                     # the hardware already did it


def test_linked_submix_follows_the_fader():
    p = make_profile(submixerTree={"submixMode": "1", "musicLevel": "40"},
                     linkingTree={"musicLinked": "1", "musicRatio": "0.5"})
    lv, board, clock, _ = live_with(p)
    board.volumes = [0, 0, 100, 0]
    lv.monitor_inputs()
    assert board.named("set_sub_volume") == [("Music", 50)]


def test_changes_are_saved_back_after_a_quiet_spell(tmp_path):
    import zipfile
    path = tmp_path / "Table.goxlr"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("profile.xml", ET.tostring(make_profile().root))
        z.writestr("scribble1.png", b"PNG")
    lv, board, clock, _ = live_with(Profile.load(path))
    lv.save_enabled = True
    tap(lv, board, clock, "Fader4Mute")                       # system muted
    lv.maybe_save()
    assert b'mute4state="0"' in zipfile.ZipFile(path).read("profile.xml")     # not yet
    clock.t += 6
    lv.maybe_save()
    again = Profile.load(path)
    assert again.mute_state("D")[0] is True
    assert zipfile.ZipFile(path).read("scribble1.png") == b"PNG"
    assert again.cough_on is False


def test_a_failing_command_does_not_stop_the_other_buttons():
    lv, board, clock, _ = live_with()

    def broken(*a):
        raise OSError("gone")
    board.set_channel_state = broken
    tap(lv, board, clock, "Fader1Mute")
    board.calls.clear()
    tap(lv, board, clock, "Bleep")
    assert board.named("set_button_states")


# ---------------------------------------------------------------- stage 5: the GoXLR tab

import json  # noqa: E402
import time  # noqa: E402
import zipfile  # noqa: E402

from app.goxlr_native import link as L  # noqa: E402


def utility_folder(tmp_path, serial="SIM"):
    for d in ("config", "data/profiles", "data/mic-profiles"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "config" / "settings.json").write_text(json.dumps(
        {"keep": 1, "devices": {serial: {"profile": "Table", "mic_profile": "Voice", "vod_mode": "StreamNoMusic"}}}))
    for n in ("Table", "Other"):
        with zipfile.ZipFile(tmp_path / "data" / "profiles" / f"{n}.goxlr", "w") as z:
            z.writestr("profile.xml", ET.tostring(make_profile(mixerTree={"musicLevel": "102"}).root))
    (tmp_path / "data" / "mic-profiles" / "Voice.goxlrMicProfile").write_bytes(ET.tostring(make_mic().root))
    return tmp_path


def until(cond, seconds=4):
    end = time.time() + seconds
    while time.time() < end and not cond():
        time.sleep(0.02)
    assert cond()


@pytest.fixture
def link(tmp_path):
    told = []
    lk = L.NativeLink(base=utility_folder(tmp_path), opener=L.SimGoXLR, on_change=lambda: told.append(1))
    lk.told = told
    until(lambda: lk.connected and told)
    yield lk
    lk.stop()


def test_the_levels_of_the_channels_and_setting_one(link):
    assert link.level("Music") == (40, False) and link.snapshot()["levels"]["Music"] == [40, False, "C"]     # 102/255
    n = len(link.told)
    link.set_level("Music", 100)
    assert link.level("Music") == (100, False) and link.live.profile.volume("Music") == 255
    assert link.set_muted("Music", True) and link.level("Music") == (100, True)
    assert link.set_muted("Music", False) and link.level("Music") == (100, False)
    link.do({"do": "mute", "fader": "C"})                     # by its own button, and back on from the screen
    assert link.level("Music")[1] and link.set_muted("Music", False) and not link.level("Music")[1]
    assert not link.set_muted("LineIn", True)                 # on no fader: no mute button
    until(lambda: len(link.told) > n)


def test_the_panel_is_json_and_complete(link):
    d = json.loads(json.dumps(link.panel()))
    assert d["connected"] and d["profiles"] == ["Other", "Table"] and len(d["mic"]["eq"]) == 6
    assert set(d["faders"]) == set("ABCD") and d["routing"]["Music"]["BroadcastMix"] is True


def test_swapping_faders_takes_the_mute_button_along():
    lv, board, _, _ = live_with(make_profile(mute1={"mute1state": "1"}))
    lv.set_fader("B", "Mic")                                  # mic (A, muted) <-> chat (B)
    p = lv.profile
    assert (p.fader_channel("A"), p.fader_channel("B")) == ("Chat", "Mic")
    assert p.mute_state("B")[0] and not p.mute_state("A")[0] and p.mic_fader == "B"
    assert set(board.named("set_fader")) == {("B", "Mic"), ("A", "Chat")}
    assert p.el["mute2"]["mute2Function"] == "Mute All" and "mute1Function" not in p.el["mute2"]


def test_a_muted_channel_leaving_its_fader_is_unmuted():
    lv, board, _, _ = live_with(make_profile(mute3={"mute3state": "1"}))
    lv.set_fader("C", "Game")
    assert ("Music", False) in board.named("set_channel_state")
    assert lv.profile.fader_channel("C") == "Game" and not lv.profile.mute_state("C")[0]


def test_mic_settings_reach_the_device_and_bad_ones_are_refused():
    lv, board, _, _ = live_with()
    lv.set_mic("gate_threshold", -35)
    assert dict(board.named("set_effect_values")[-1][0]) == {A.EFFECT["GateThreshold"]: -35}
    assert lv.mic.gate_threshold == -35
    lv.set_mic("gain", 40)
    assert board.named("set_mic_params")[-1][0][-1] == (A.MIC_PARAM["DynamicGain"], b"\0\0\x28\0")
    n = len(board.calls)
    for name, v in (("gate_threshold", 5), ("gain", 99)):
        with pytest.raises((ValueError, ProfileError)):
            lv.set_mic(name, v)
    with pytest.raises(ValueError):
        lv.set_eq(0, freq=5000)
    assert len(board.calls) == n and lv.mic.gate_threshold == -35 and lv.mic.gains["Dynamic"] == 40


def test_the_on_screen_mic_mute_works_in_both_modes():
    for toggle in ("0", "1"):
        lv, board, _, _ = live_with(make_profile(muteChat={"coughButtonToggleSetting": toggle}))
        lv.toggle_mic_mute()
        assert lv.profile.cough_on and board.named("set_channel_state")[-1] == ("Mic", True)
        lv.toggle_mic_mute()
        assert not lv.profile.cough_on and board.named("set_channel_state")[-1] == ("Mic", False)


def test_chat_is_never_routed_back_into_the_chat():
    lv, board, _, _ = live_with()
    with pytest.raises(ValueError):
        lv.set_route("Chat", "ChatMic", True)
    lv.set_route("Game", "ChatMic", True)
    assert routed(board, "Game")[0][9] == 0x20


def test_lights_go_to_the_device():
    lv, board, _, _ = live_with()
    lv.set_light("mute1", 0, "#ff8800")
    assert board.named("set_colour_map")[-1][0][48:52] == bytes([0x00, 0x88, 0xFF, 0xFF])
    with pytest.raises(ValueError):
        lv.set_light("mute1", 0, "red")


def test_loading_copying_and_putting_back_profiles(link):
    base = link.base
    link.do({"do": "route", "input": "Game", "output": "ChatMic", "on": True})
    link.do({"do": "save_as", "kind": "profile", "name": "My copy"})
    cfg = json.loads((base / "config" / "settings.json").read_text())
    assert cfg["keep"] == 1 and cfg["devices"]["SIM"]["profile"] == "My copy"
    link.do({"do": "profile", "name": "Table"})               # its change was saved before the copy
    assert link.panel()["routing"]["Game"]["ChatMic"] is True
    link.do({"do": "revert", "kind": "profile"})
    assert link.panel()["routing"]["Game"]["ChatMic"] is False
    assert not Profile.load(base / "data" / "profiles" / "Table.goxlr").router("Game")["ChatMic"]
    for bad in ("..\\x", "a/b", "", "Table"):
        with pytest.raises(ValueError):
            link.do({"do": "save_as", "kind": "profile", "name": bad})
    with pytest.raises(ValueError):
        link.do({"do": "profile", "name": "../Table"})


def test_it_keeps_out_while_the_utility_runs(tmp_path):
    lk = L.NativeLink(base=utility_folder(tmp_path), opener=L.SimGoXLR, start=False)
    lk._owner = lambda: "goxlr-daemon.exe"
    with pytest.raises(RuntimeError, match="Utility is running"):
        lk._session()
    assert lk.live is None


def test_a_test_copy_never_gets_the_hardware(monkeypatch):
    monkeypatch.delenv("HELLRIDER_GOXLR_SIM", raising=False)
    monkeypatch.delenv("HELLRIDER_NO_AUDIO", raising=False)
    assert not L.use_native({"native": True})                  # tests run on a scratch data folder
    monkeypatch.setattr(L.paths, "DATA", L.paths.HOME / "data")
    assert L.use_native({}) and not L.use_native({"native": False})
    monkeypatch.setenv("HELLRIDER_NO_AUDIO", "1")
    assert not L.use_native({"native": True})


def test_a_pc_that_never_had_the_utility(tmp_path, monkeypatch):
    """Own folder, default profiles, and what TC-Helicon's app saved; nothing overwritten later."""
    from app.goxlr_native import startup as S
    tc = tmp_path / "tc" / "GoXLR"
    (tc / "Profiles").mkdir(parents=True)
    (tc / "Profiles" / "Mine.goxlr").write_bytes((S.DEFAULTS / "profiles" / "Default.goxlr").read_bytes())
    monkeypatch.setattr(S, "UTILITY_DIR", tmp_path / "none")
    monkeypatch.setattr(S, "tc_folders", lambda: [tc])
    monkeypatch.setattr(S.paths, "DATA", tmp_path / "data")
    base = S.home()
    assert base == tmp_path / "data" / "goxlr"
    lk = L.NativeLink(base=base, opener=L.SimGoXLR, start=False)
    assert "Mine" in lk._names("profile") and "Default" in lk._names("profile")
    p, m, s = S.load_profiles("SIM", base)
    assert p.name == "Default" and m.name == "DEFAULT"
    assert S.bring_up(L.SimGoXLR(), base=base)["steps"] > 30
    lk.serial = "SIM"
    lk._remember(profile="Mine")
    assert S.home() == base and S.load_profiles("SIM", base)[0].name == "Mine"


def test_the_full_size_goxlr_is_left_to_the_utility(monkeypatch):
    from app.goxlr_native import tusb
    for ids, expected in (([0x8FE0], True), ([0x8FE4], False), ([0x8FE0, 0x8FE4], False), ([], False)):
        monkeypatch.setattr(tusb, "TusbApi", lambda ids=ids: type("A", (), {
            "devices": lambda self: [{"product_id": i, "id": str(i)} for i in ids]})())
        assert L.full_size_only() is expected


# ---------------------------------------------------------------- faders stay in step

def test_a_loaded_profile_takes_the_positions_of_the_faders():
    lv, board, _, _ = live_with()
    board.volumes = [0, 0, 61, 0]                             # only C (music) has been moved
    lv.monitor_inputs()
    new = make_profile(mixerTree={"musicLevel": "200", "chatLevel": "143"})
    board.calls.clear()
    lv.use_profiles(profile=new)
    assert new.volume("Music") == 61 and new.volume("Chat") == 143
    assert ("Music", 61) in board.named("set_volume") and ("Music", 200) not in board.named("set_volume")


def test_a_channel_put_under_a_fader_takes_its_position():
    lv, board, _, _ = live_with()
    board.volumes = [0, 0, 61, 0]
    lv.monitor_inputs()
    lv.set_fader("C", "Game")
    assert lv.profile.volume("Game") == 61 and ("Game", 61) in board.named("set_volume")
    assert lv.profile.volume("Music") == 61                   # keeps what it had


def test_an_old_reading_at_the_start_is_not_a_movement():
    lv, board, _, _ = live_with(make_profile(mixerTree={"musicLevel": "200"}))
    board.volumes = [0, 0, 61, 0]
    lv.start()
    try:
        lv.monitor_inputs()
        assert lv.profile.volume("Music") == 200 and lv.fader_pos == [None] * 4
    finally:
        lv.stop()


def test_a_moved_fader_is_saved_within_seconds():
    lv, board, clock, _ = live_with()
    saved = []
    lv.profile.path = "x"
    lv.save_enabled, lv.profile.save = True, lambda: saved.append(lv.profile.volume("Music"))
    board.volumes = [0, 0, 61, 0]
    lv.monitor_inputs()
    clock.t += 2.1
    lv.maybe_save()
    assert saved == [61]
