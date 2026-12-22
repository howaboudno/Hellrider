"""One GoXLR: the commands Hellrider needs, in plain Python.

Ported from the GoXLR Utility's usb/src/device/base.rs (MIT). Firmware
update commands are deliberately not here.
"""

import struct
import threading

from .protocol import (CHANNEL, FADER, INPUT_IDS, LIGHT, MINI_BUTTONS, MUTED, UNMUTED, Cmd,
                       Protocol)


def _version_firmware(packed: int, build: int) -> str:
    return f"{packed >> 12}.{(packed >> 8) & 0xF}.{packed & 0xFF}.{build}"


def _version_dice(packed: int, build: int) -> str:
    return f"{(packed >> 20) & 0xF}.{(packed >> 12) & 0xFF}.{packed & 0xFFF}.{build}"


class GoXLR:
    """Serialised: the device takes one command at a time."""

    def __init__(self, transport):
        self.transport = transport
        self.proto = Protocol(transport)
        self.lock = threading.RLock()

    def attach(self) -> "GoXLR":
        with self.lock:
            self.proto.handshake()
        return self

    def close(self) -> None:
        self.transport.close()

    def _req(self, command_id: int, body: bytes = b"") -> bytes:
        with self.lock:
            return self.proto.request(command_id, body)

    # ------------------------------------------------------------ reading

    def firmware(self) -> dict:
        r = self._req(Cmd.hardware_info(0))
        fw_packed, fw_build, _unknown, fpga, dice_build, dice_packed = struct.unpack_from("<6I", r)
        return {"firmware": _version_firmware(fw_packed, fw_build), "fpga_count": fpga,
                "dice": _version_dice(dice_packed, dice_build)}

    def serial(self) -> tuple[str, str]:
        r = self._req(Cmd.hardware_info(1))
        serial = r[:24].split(b"\0", 1)[0].decode(errors="replace")
        made = r[24:].split(b"\0", 1)[0].decode(errors="replace")
        return serial, made

    def button_states(self) -> dict:
        """{pressed: set of Mini button names, volumes: [A, B, C, D] 0-255, encoders: [4]}"""
        r = self._req(Cmd.GET_BUTTON_STATES)
        bits = struct.unpack_from("<I", r, 0)[0]
        return {"pressed": {n for n, b in MINI_BUTTONS.items() if bits & (1 << b)},
                "volumes": list(r[8:12]),
                "encoders": [x - 256 if x > 127 else x for x in r[4:8]]}

    def mic_level(self) -> int:
        return struct.unpack_from("<H", self._req(Cmd.GET_MIC_LEVEL), 0)[0]

    # ------------------------------------------------------------ writing

    def set_fader(self, fader: str, channel: str) -> None:
        self._req(Cmd.fader(fader), bytes([CHANNEL[channel], 0, 0, 0]))

    def set_volume(self, channel: str, volume: int) -> None:
        self._req(Cmd.volume(channel), bytes([max(0, min(255, int(volume)))]))

    def set_sub_volume(self, channel: str, volume: int) -> None:
        self._req(Cmd.sub_volume(channel), bytes([max(0, min(255, int(volume)))]))

    def set_channel_state(self, channel: str, muted: bool) -> None:
        self._req(Cmd.channel_state(channel), bytes([MUTED if muted else UNMUTED]))

    def set_button_states(self, states: list[str]) -> None:
        """24 light states, indexed by button bit (protocol.MINI_BUTTONS)."""
        if len(states) != 24:
            raise ValueError("24 button states")
        self._req(Cmd.SET_BUTTON_STATES, bytes(LIGHT[s] for s in states))

    def set_colour_map(self, data: bytes) -> None:
        if len(data) not in (328, 520):         # 520 from firmware 1.3.40 on
            raise ValueError("a colour map is 328 or 520 bytes")
        self._req(Cmd.SET_COLOUR_MAP, data)

    def set_routing(self, input_name: str, left_row: bytes, right_row: bytes) -> None:
        """Each row: 22 bytes (26 when the firmware has stream mix 2) - the
        output positions of protocol.OUTPUT_POS set to 0x20 where the input
        should be heard (HardTune's position takes 0x04 / 0x10 instead)."""
        left, right = INPUT_IDS[input_name]
        self._req(Cmd.routing(left), bytes(left_row))
        self._req(Cmd.routing(right), bytes(right_row))

    def set_mic_params(self, params: list[tuple[int, bytes]]) -> None:
        body = b"".join(struct.pack("<I", key) + bytes(value) for key, value in params)
        self._req(Cmd.SET_MIC_PARAMETERS, body)

    def set_effect_values(self, values: list[tuple[int, int]]) -> None:
        body = b"".join(struct.pack("<Ii", key, value) for key, value in values)
        self._req(Cmd.SET_EFFECT_PARAMETERS, body)

    def set_fader_display(self, fader: str, gradient: bool, meter: bool) -> None:
        self._req(Cmd.fader_display(fader), bytes([int(gradient), int(meter)]))

    def set_monitored_mix(self, mix: int) -> None:
        self._req(Cmd.SET_MONITORED_MIX, bytes([mix]))

    def set_channel_mixes(self, data: bytes) -> None:
        self._req(Cmd.SET_CHANNEL_MIXES, bytes(data))

    def set_animation(self, enabled: bool, mode: int, mod1: int, mod2: int, waterfall: int) -> None:
        if mod1 > 100 or mod2 > 100:
            raise ValueError("modifiers are 0-100")
        self._req(Cmd.SET_ANIMATION_MODE, bytes([int(enabled), mode, mod1, mod2, waterfall]))


FADER_NAMES = list(FADER)
