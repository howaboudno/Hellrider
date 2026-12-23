"""What one program plays, as Windows hears it: WASAPI process loopback.

Opened on a process id, it hands over the sound of that program and of
everything it started, whichever device they play on, and nothing of any
other program. The device's own volume, and a GoXLR fader, come after this
point, so neither changes it; the program's own slider in Windows' volume
mixer comes before it (measured), so the Mixer keeps that one at 100 % for the
player.

Windows has this since Windows 10 2004. It is activated through a completion
object instead of a device, which no Python audio library offers, hence the
few lines of COM by hand: comtypes would do, but its objects are freed by a
garbage collector that Hellrider keeps switched off.
"""

import ctypes
import logging
import threading
from ctypes import POINTER, byref, c_byte, c_float, c_long, c_uint32, c_uint64, c_ushort, c_void_p, sizeof

import numpy as np

from .. import SR

log = logging.getLogger("music")

DEVICE = "VAD\\Process_Loopback"
SHARED = 0
FLAGS = 0x00020000 | 0x00040000 | 0x80000000 | 0x08000000     # loopback, event driven, convert, convert well
SILENT = 0x2
VT_BLOB = 65
READY_S = 5.0


class _Guid(ctypes.Structure):
    _fields_ = [("a", c_uint32), ("b", c_ushort), ("c", c_ushort), ("d", c_byte * 8)]

    def __init__(self, text: str = ""):
        super().__init__()
        if text:
            import uuid
            ctypes.memmove(byref(self), uuid.UUID(text).bytes_le, 16)


IID_IUNKNOWN = "00000000-0000-0000-C000-000000000046"
IID_AGILE = "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"
IID_HANDLER = "41D949AB-9862-444A-80F6-C261334DA5EB"
IID_CLIENT = "1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"
IID_CAPTURE = "C8ADBD64-E71E-48A0-A4DE-185C395CD317"


class _Params(ctypes.Structure):               # AUDIOCLIENT_ACTIVATION_PARAMS
    _fields_ = [("kind", c_uint32), ("pid", c_uint32), ("mode", c_uint32)]


class _Variant(ctypes.Structure):              # PROPVARIANT holding a blob
    _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort),
                ("size", c_uint32), ("data", c_void_p)]


class _Format(ctypes.Structure):               # WAVEFORMATEX
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", c_ushort), ("channels", c_ushort), ("rate", c_uint32), ("bytes_s", c_uint32),
                ("align", c_ushort), ("bits", c_ushort), ("extra", c_ushort)]


def _failed(hr: int) -> bool:
    return hr < 0


def _call(obj, index: int, types=(), *args) -> int:
    """Method `index` of a COM object."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[index])(obj, *args)


def _need(hr: int, what: str) -> None:
    if _failed(hr):
        raise OSError(f"{what} (0x{hr & 0xFFFFFFFF:08X})")


class _Done:
    """The completion object. One for all, kept for good: Windows may hold on
    to it for as long as it likes."""

    def __init__(self):
        ask = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(_Guid), POINTER(c_void_p))
        count = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)
        done = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p)
        known = [bytes(_Guid(i)) for i in (IID_IUNKNOWN, IID_AGILE, IID_HANDLER)]
        self.event = threading.Event()

        def query(this, iid, out):
            if bytes(iid.contents) in known:
                out[0] = this
                return 0
            out[0] = None
            return -2147467262                 # E_NOINTERFACE

        def completed(this, operation):
            self.event.set()
            return 0
        self._keep = (ask(query), count(lambda this: 2), count(lambda this: 1), done(completed))
        self._table = (c_void_p * 4)(*(ctypes.cast(f, c_void_p).value for f in self._keep))
        self._object = (c_void_p * 1)(ctypes.addressof(self._table))
        self.pointer = ctypes.addressof(self._object)


_done: _Done | None = None
_one = threading.Lock()


def _activate(pid: int):
    """-> an audio client on what `pid` and its children play."""
    global _done
    with _one:
        if _done is None:
            _done = _Done()
        params = _Params(1, pid, 0)            # process loopback; that process and all it started
        variant = _Variant(vt=VT_BLOB, size=sizeof(params), data=ctypes.addressof(params))
        operation, client, result = c_void_p(), c_void_p(), c_long(0)
        _done.event.clear()
        start = ctypes.WinDLL("Mmdevapi.dll").ActivateAudioInterfaceAsync
        start.argtypes = [ctypes.c_wchar_p, POINTER(_Guid), POINTER(_Variant), c_void_p, POINTER(c_void_p)]
        start.restype = c_long
        _need(start(DEVICE, byref(_Guid(IID_CLIENT)), byref(variant), _done.pointer, byref(operation)),
              "Windows cannot record one program")
        try:
            if not _done.event.wait(READY_S):
                raise OSError("Windows did not open the recording")
            _need(_call(operation, 3, (POINTER(c_long), POINTER(c_void_p)), byref(result), byref(client)),
                  "Windows did not open the recording")
            _need(result.value, "Windows cannot record one program")
        finally:
            _call(operation, 2)
    return client


class ProcessTap:
    """Calls `on_sound(frames x 2, float32)` from its own thread for all that
    `pid` plays. The array is only good during the call."""

    def __init__(self, pid: int, on_sound):
        self.pid = pid
        self.error = ""
        self._on_sound = on_sound
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="music-tap", daemon=True)
        self._thread.start()
        if not self._ready.wait(READY_S + 2.0):
            self.error = "Windows did not open the recording"
        if self.error:
            self.close()
            raise OSError(self.error)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not threading.current_thread():
            self._thread.join(3.0)

    def _run(self) -> None:
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateEventW.restype = c_void_p
        k32.WaitForSingleObject.argtypes = [c_void_p, c_uint32]
        k32.CloseHandle.argtypes = [c_void_p]
        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx(None, 0)
        client = capture = event = None
        try:
            client = _activate(self.pid)
            f = _Format(3, 2, SR, SR * 8, 8, 32, 0)
            _need(_call(client, 3, (c_uint32, c_uint32, ctypes.c_int64, ctypes.c_int64, POINTER(_Format), c_void_p),
                        SHARED, FLAGS, 200_000, 0, byref(f), None), "Windows refused the recording")
            event = k32.CreateEventW(None, False, False, None)
            _need(_call(client, 13, (c_void_p,), event), "Windows refused the recording")
            capture = c_void_p()
            _need(_call(client, 14, (POINTER(_Guid), POINTER(c_void_p)), byref(_Guid(IID_CAPTURE)), byref(capture)),
                  "Windows refused the recording")
            _need(_call(client, 10), "Windows did not start the recording")
            self._pump(k32, event, capture)
        except OSError as e:
            self.error = str(e)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            log.exception("music tap")
        finally:
            self._ready.set()
            if client:
                _call(client, 11)
            for o in (capture, client):
                if o:
                    _call(o, 2)
            if event:
                k32.CloseHandle(event)
            ole.CoUninitialize()

    def _pump(self, k32, event, capture) -> None:
        data, frames, flags = c_void_p(), c_uint32(), c_uint32()
        get = (POINTER(c_void_p), POINTER(c_uint32), POINTER(c_uint32), POINTER(c_uint64), POINTER(c_uint64))
        nothing = np.zeros((SR // 10, 2), dtype=np.float32)
        self._ready.set()
        while not self._stop.is_set():
            k32.WaitForSingleObject(event, 200)
            while not self._stop.is_set():
                # ask first: unlike a device's, this buffer hands the same sound out again
                _need(_call(capture, 5, (POINTER(c_uint32),), byref(frames)), "The recording of the music stopped")
                if not frames.value:
                    break
                _need(_call(capture, 3, get, byref(data), byref(frames), byref(flags), None, None),
                      "The recording of the music stopped")
                n = frames.value
                if flags.value & SILENT or not data.value:
                    for i in range(0, n, len(nothing)):
                        self._on_sound(nothing[:n - i])
                else:
                    x = np.ctypeslib.as_array(ctypes.cast(data, POINTER(c_float)), shape=(n, 2))
                    self._on_sound(x)
                _call(capture, 4, (c_uint32,), n)
