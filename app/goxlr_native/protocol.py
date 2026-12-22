"""The GoXLR's command protocol, without any USB - so it can be tested.

Ported from the GoXLR Utility (MIT, Craig McLure & Nathan Adams,
github.com/GoXLR-on-Linux/goxlr-utility v1.2.4: usb/src/commands.rs,
usb/src/device/base.rs, usb/src/device/tusb/device.rs).

Every command is one vendor request OUT (request 2) carrying a 16-byte
header + body, then - once the device signals "response ready" - one vendor
request IN (request 3, up to 1040 bytes) carrying a 16-byte header + body.
Header: u32 command id, u16 body length, u16 command index, 8 bytes zero.
The index counts up per command; a reply with another index means the two
sides got out of step, and a ResetCommandIndex (id 0) puts them back.

There is only one such conversation per device: two programs talking to
one GoXLR at once would read each other's replies. Hellrider (this module)
must therefore never run alongside the GoXLR Utility or TC-Helicon's app.
"""

import struct

# ---------------------------------------------------------------- names -> ids (goxlr-types)

CHANNELS = ["Mic", "LineIn", "Console", "System", "Game", "Chat", "Sample", "Music",
            "Headphones", "MicMonitor", "LineOut"]
CHANNEL = {n: i for i, n in enumerate(CHANNELS)}
FADERS = ["A", "B", "C", "D"]
FADER = {n: i for i, n in enumerate(FADERS)}
ENCODER = {"Pitch": 0, "Gender": 1, "Reverb": 2, "Echo": 3}
SUBMIX_OFFSET = 16          # SetSubChannelVolume = SetChannelVolume id + 16

# input devices for SetRouting, left/right pairs (usb/src/routing.rs)
INPUT_IDS = {"Microphone": (0x02, 0x03), "LineIn": (0x04, 0x05), "Console": (0x06, 0x07),
             "System": (0x08, 0x09), "Game": (0x0A, 0x0B), "Chat": (0x0C, 0x0D),
             "Music": (0x0E, 0x0F), "Samples": (0x10, 0x11)}
# output positions in a routing row (left, right); HardTune is 21 without mix 2, else 25
OUTPUT_POS = {"Headphones": (1, 3), "BroadcastMix": (5, 7), "ChatMic": (9, 11),
              "Sampler": (13, 15), "LineOut": (17, 19), "StreamMix2": (21, 23)}

# GoXLR Mini buttons -> bit in GetButtonStates (usb/src/buttonstate.rs)
MINI_BUTTONS = {"Fader1Mute": 4, "Fader2Mute": 9, "Fader3Mute": 14, "Fader4Mute": 19,
                "Bleep": 22, "MicrophoneMute": 23}
# button light states for SetButtonStates (24 bytes, one per button bit)
LIGHT = {"Colour1": 0x01, "Colour2": 0x00, "DimmedColour1": 0x02, "DimmedColour2": 0x04,
         "Flashing": 0x03}
MUTED, UNMUTED = 0x01, 0x00            # SetChannelState


class Cmd:
    """Command ids (usb/src/commands.rs). Firmware-update commands are left
    out on purpose: one wrong byte there and the device needs recovery."""
    RESET_COMMAND_INDEX = 0
    SYSTEM_INFO_FIRMWARE = 2
    SYSTEM_INFO_SUPPORTS_DCP = 1
    GET_BUTTON_STATES = 0x800 << 12
    SET_EFFECT_PARAMETERS = 0x801 << 12
    SET_COLOUR_MAP = 0x803 << 12
    SET_BUTTON_STATES = 0x808 << 12
    GET_MIC_LEVEL = 0x80C << 12
    SET_MIC_PARAMETERS = 0x80B << 12
    SET_ANIMATION_MODE = 0x816 << 12
    SET_CHANNEL_MIXES = 0x817 << 12
    SET_MONITORED_MIX = 0x818 << 12

    @staticmethod
    def scribble(fader):          return (0x802 << 12) | FADER[fader]
    @staticmethod
    def routing(input_id):        return (0x804 << 12) | input_id
    @staticmethod
    def fader(fader):             return (0x805 << 12) | FADER[fader]
    @staticmethod
    def volume(channel):          return (0x806 << 12) | CHANNEL[channel]
    @staticmethod
    def sub_volume(channel):      return (0x806 << 12) | (CHANNEL[channel] + SUBMIX_OFFSET)
    @staticmethod
    def channel_state(channel):   return (0x809 << 12) | CHANNEL[channel]
    @staticmethod
    def encoder_value(encoder):   return (0x80A << 12) | ENCODER[encoder]
    @staticmethod
    def hardware_info(sub):       return (0x80F << 12) | sub      # 0 firmware, 1 serial
    @staticmethod
    def encoder_mode(encoder):    return (0x811 << 12) | ENCODER[encoder]
    @staticmethod
    def fader_display(fader):     return (0x814 << 12) | FADER[fader]


FIRMWARE_IDS = ((0x810 << 12), (0x004 << 12))      # prefixes never to be sent


def _is_firmware(command_id: int) -> bool:
    return any((command_id & ~0xFFF) == p for p in FIRMWARE_IDS)


def frame(command_id: int, body: bytes, index: int) -> bytes:
    return struct.pack("<IHH8x", command_id, len(body), index) + bytes(body)


def parse(reply: bytes) -> tuple[int, int, bytes]:
    """-> (command index, stated body length, body)"""
    if len(reply) < 16:
        raise ProtocolError(f"reply too short ({len(reply)} bytes)")
    _cid, length, index = struct.unpack_from("<IHH", reply, 0)
    return index, length, bytes(reply[16:])


class ProtocolError(Exception):
    pass


class Disconnected(ProtocolError):
    pass


class Protocol:
    """One conversation with one GoXLR over a transport that offers:
      send_request(request, value, index, data)
      read_response(request, value, index, length) -> bytes
      wait_data(timeout) -> bool     (the "reply is ready" notification)
    """

    REPLY_TIMEOUT = 1.0

    def __init__(self, transport):
        self.t = transport
        self.count = 0

    def handshake(self) -> None:
        """What the Utility does on attach. The first read activates the
        vendor interface - which is also what switches the audio on, on
        Windows - then a soft reset of the command channel."""
        self.t.read_response(0, 0, 0, 24)
        self.t.send_request(1, 0, 0, b"")
        if not self.t.wait_data(self.REPLY_TIMEOUT):
            raise Disconnected("no reply to the initial reset")
        self.t.read_response(3, 0, 0, 1040)
        self.count = 0

    def request(self, command_id: int, body: bytes = b"", _retry: bool = False) -> bytes:
        if _is_firmware(command_id):
            raise ProtocolError("firmware commands are not supported")
        if command_id == Cmd.RESET_COMMAND_INDEX:
            self.count = 0
        else:
            if self.count == 0xFFFF:
                self.request(Cmd.RESET_COMMAND_INDEX)
            self.count += 1
        index = self.count
        self.t.send_request(2, 0, 0, frame(command_id, body, index))
        if not self.t.wait_data(self.REPLY_TIMEOUT):
            raise Disconnected("the GoXLR did not answer")
        got, length, reply = parse(self.t.read_response(3, 0, 0, 1040))
        if got != index:
            if _retry:
                raise Disconnected(f"out of step with the GoXLR (sent {index}, got {got})")
            self.request(Cmd.RESET_COMMAND_INDEX, b"", True)
            return self.request(command_id, body, True)
        return reply[:length]
