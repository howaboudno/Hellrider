"""Which playback / recording device Windows gives to one app: the per-app
Output and Input of Windows' own Volume mixer page.

Windows documents no way to set this. Its Settings page, EarTrumpet and
SoundSwitch all call Windows.Media.Internal.AudioPolicyConfig, and so does
this: one WinRT factory, three methods. The slots below are those of Windows
10 21H2 and later (Windows 11 included). If a future Windows moves them the
IID changes too, so the call fails with an error rather than doing something
else.

Windows remembers the choice itself, per program file. An app that was given
a device in its own settings (Discord, OBS, games with an audio menu) keeps
using that one, whatever is chosen here.

Use from one thread that has COM initialised (the mixer's worker).
"""

import ctypes
import uuid
from ctypes import wintypes

FLOW = {"playback": 0, "recording": 1}                # EDataFlow
CONSOLE, MULTIMEDIA = 0, 1                            # ERole: what Windows' page sets
CLASS = "Windows.Media.Internal.AudioPolicyConfig"
IIDS = ("ab3d4648-e242-459f-b02f-541c70306324",       # 21H2 (build 21390) and later
        "2a59116d-6c4f-45e0-a74f-707e3fef9258")       # before that
SLOT_SET, SLOT_GET = 25, 26                           # 6 IInspectable + 19 others come first
PREFIX = "\\\\?\\SWD#MMDEVAPI#"
SUFFIX = {"playback": "#{e6327cad-dcec-4949-ae8a-991e976a79d2}",
          "recording": "#{2eef81be-33fa-4800-9670-1cd474972c3f}"}


def to_path(device_id: str, kind: str) -> str:
    """An endpoint id as this interface wants it; "" (Windows' default) stays ""."""
    return PREFIX + device_id + SUFFIX[kind] if device_id else ""


def from_path(path: str) -> str:
    if not path or not path.upper().startswith(PREFIX.upper()):
        return ""
    return path[len(PREFIX):].rsplit("#", 1)[0]


class AppDevices:
    def __init__(self):
        self._c = c = ctypes.WinDLL("combase")
        c.WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        c.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        c.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        c.WindowsGetStringRawBuffer.restype = wintypes.LPCWSTR
        c.RoGetActivationFactory.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
        name, factory, hr = self._string(CLASS), ctypes.c_void_p(), -1
        try:
            for iid in IIDS:
                hr = c.RoGetActivationFactory(name, uuid.UUID(iid).bytes_le, ctypes.byref(factory))
                if hr >= 0:
                    break
        finally:
            c.WindowsDeleteString(name)
        if hr < 0:
            raise OSError(f"this Windows does not offer per-app devices (0x{hr & 0xFFFFFFFF:08x})")
        table = ctypes.cast(ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p))[0],
                            ctypes.POINTER(ctypes.c_void_p))
        head = (ctypes.c_long, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_int)
        self._factory = factory                       # kept for the life of the app
        self._set = ctypes.WINFUNCTYPE(*head, ctypes.c_void_p)(table[SLOT_SET])
        self._get = ctypes.WINFUNCTYPE(*head, ctypes.POINTER(ctypes.c_void_p))(table[SLOT_GET])

    def _string(self, text: str) -> ctypes.c_void_p:
        h = ctypes.c_void_p()
        if text:
            self._c.WindowsCreateString(text, len(text), ctypes.byref(h))
        return h

    def get(self, pid: int, kind: str) -> str:
        """The endpoint id chosen for this process's app; "" = Windows' default."""
        h = ctypes.c_void_p()
        if self._get(self._factory, pid, FLOW[kind], MULTIMEDIA, ctypes.byref(h)) < 0 or not h:
            return ""
        try:
            return from_path(self._c.WindowsGetStringRawBuffer(h, None) or "")
        finally:
            self._c.WindowsDeleteString(h)

    def set(self, pid: int, kind: str, device_id: str) -> None:
        h = self._string(to_path(device_id, kind))
        try:
            for role in (CONSOLE, MULTIMEDIA):
                hr = self._set(self._factory, pid, FLOW[kind], role, h)
                if hr < 0:
                    raise OSError(f"Windows refused (0x{hr & 0xFFFFFFFF:08x})")
        finally:
            if h:
                self._c.WindowsDeleteString(h)
