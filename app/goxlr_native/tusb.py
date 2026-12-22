"""TC-Helicon's driver API on Windows (Thesycon TUSBAUDIO), through ctypes.

The GoXLR driver owns the USB device, so commands go through the API DLL it
installs (goxlr_audioapi_x64.dll, found through its COM registration). Ported
from the GoXLR Utility's usb/src/device/tusb/tusbaudio.rs (MIT).

Two handles per device, as the Utility does: one for commands, one that
receives the device's notifications - "your reply is ready" and "a button,
fader or knob changed".
"""

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes

log = logging.getLogger("goxlr.tusb")

CLSID = "{024D0372-641F-4B7B-8140-F4DFE458C982}"
FALLBACK_DLL = r"C:\Program Files\TC-HELICON\GoXLR_Audio_Driver\W10_x64\goxlr_audioapi_x64.dll"
KNOWN_API = {(12, 5), (11, 5), (7, 5)}       # driver 5.68 / 5.57 / 5.12
NO_MORE_EVENTS = 3992977442                   # ReadDeviceNotification: queue empty
WAIT_TIMEOUT = 0x102


class ApiVersion(ctypes.Structure):
    _fields_ = [("major", ctypes.c_uint16), ("minor", ctypes.c_uint16)]


class DriverInfo(ctypes.Structure):
    _fields_ = [("api_major", ctypes.c_uint32), ("api_minor", ctypes.c_uint32),
                ("driver_major", ctypes.c_uint32), ("driver_minor", ctypes.c_uint32),
                ("driver_patch", ctypes.c_uint32), ("flags", ctypes.c_uint32)]


class Properties(ctypes.Structure):
    _fields_ = [("vendor_id", ctypes.c_int32), ("product_id", ctypes.c_int32),
                ("revision", ctypes.c_int32), ("serial", ctypes.c_wchar * 128),
                ("manufacturer", ctypes.c_wchar * 128), ("model", ctypes.c_wchar * 128),
                ("unknown_number", ctypes.c_int32), ("unknown_string", ctypes.c_wchar * 128)]


class TusbError(Exception):
    pass


def locate_dll() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{CLSID}\InprocServer32") as k:
            path = winreg.QueryValue(k, None)
            if path and os.path.exists(path):
                return path
    except OSError:
        pass
    return FALLBACK_DLL


class TusbApi:
    """The DLL, loaded once."""

    def __init__(self, path: str | None = None):
        self.path = path or locate_dll()
        if not os.path.exists(self.path):
            raise TusbError(f"GoXLR driver API not found ({self.path}) - is the GoXLR driver installed?")
        d = ctypes.CDLL(self.path)
        u32, u16, p = ctypes.c_uint32, ctypes.c_uint16, ctypes.POINTER
        self._f = {}

        def fn(name, res, *args):
            f = getattr(d, name)
            f.restype, f.argtypes = res, list(args)
            self._f[name] = f
            return f

        self.get_api_version = fn("TUSBAUDIO_GetApiVersion", ApiVersion)
        self.enumerate_devices = fn("TUSBAUDIO_EnumerateDevices", u32)
        self.get_device_count = fn("TUSBAUDIO_GetDeviceCount", u32)
        self.open_device_by_index = fn("TUSBAUDIO_OpenDeviceByIndex", u32, u32, p(u32))
        self.close_device = fn("TUSBAUDIO_CloseDevice", u32, u32)
        self.get_device_id_string = fn("TUSBAUDIO_GetDeviceInstanceIdString", u32, u32,
                                       ctypes.c_wchar_p, u32)
        self.get_device_properties = fn("TUSBAUDIO_GetDeviceProperties", u32, u32, p(Properties))
        self.vendor_out = fn("TUSBAUDIO_ClassVendorRequestOut", u32, u32, u32, u32, u32, u32,
                             u16, u16, ctypes.c_void_p, ctypes.c_void_p, u32)
        self.vendor_in = fn("TUSBAUDIO_ClassVendorRequestIn", u32, u32, u32, u32, u32, u32,
                            u16, u16, ctypes.c_void_p, ctypes.c_void_p, u32)
        self.register_notification = fn("TUSBAUDIO_RegisterDeviceNotification", u32, u32, u32,
                                        wintypes.HANDLE, u32)
        self.read_notification = fn("TUSBAUDIO_ReadDeviceNotification", u32, u32, p(u32),
                                    ctypes.c_void_p, u32, p(u32))
        self.status_string = fn("TUSBAUDIO_StatusCodeStringA", ctypes.c_char_p, u32)
        try:
            self.get_driver_info = fn("TUSBAUDIO_GetDriverInfo", u32, p(DriverInfo))
        except AttributeError:
            self.get_driver_info = None
        self._found = None                 # what the last devices() saw
        self.enumerate_devices()
        v = self.get_api_version()
        self.api = (v.major, v.minor)
        if self.api not in KNOWN_API:
            log.warning("GoXLR API %d.%d is not one this was written for (12.5, 11.5, 7.5): "
                        "driver 5.68, 5.57 or 5.12 is known to work", *self.api)

    def error(self, code: int) -> str:
        try:
            s = self.status_string(code)
            return s.decode(errors="replace") if s else f"status {code:#x}"
        except Exception:
            return f"status {code:#x}"

    def check(self, code: int, what: str) -> None:
        if code != 0:
            raise TusbError(f"{what}: {self.error(code)}")

    # ------------------------------------------------------------ discovery

    def driver_version(self) -> tuple | None:
        if not self.get_driver_info:
            return None
        info = DriverInfo()
        if self.get_driver_info(ctypes.byref(info)) != 0:
            return None
        return (info.driver_major, info.driver_minor, info.driver_patch)

    def open_index(self, i: int) -> int:
        h = ctypes.c_uint32(0)
        self.check(self.open_device_by_index(i, ctypes.byref(h)), "open device")
        return h.value

    def device_id(self, handle: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self.check(self.get_device_id_string(handle, buf, 256), "device id")
        return buf.value

    def properties(self, handle: int) -> dict:
        p = Properties()
        self.check(self.get_device_properties(handle, ctypes.byref(p)), "device properties")
        return {"vendor_id": p.vendor_id, "product_id": p.product_id,
                "manufacturer": p.manufacturer, "model": p.model, "serial": p.serial}

    def devices(self) -> list[dict]:
        """Every GoXLR the driver sees: [{id, model, ...}] (opens and closes
        a handle on each, the way the Utility's discovery does).

        This re-enumerates, and re-enumerating invalidates every handle that
        is open - so it is for looking for devices (at start, or after a plug
        or unplug), never while one is in use. open_id() works from the list
        it leaves behind."""
        self.enumerate_devices()
        out = []
        for i in range(self.get_device_count()):
            try:
                h = self.open_index(i)
            except TusbError as e:
                log.warning("GoXLR %d: %s", i, e)
                continue
            try:
                out.append({"index": i, "id": self.device_id(h), **self.properties(h)})
            finally:
                self.close_device(h)
        self._found = out
        return out

    def open_id(self, device_id: str) -> int:
        """A new handle on a device found by the last devices() - without
        re-enumerating, which would invalidate the handles already open."""
        if self._found is None:
            self.devices()
        for d in self._found:
            if d["id"] == device_id:
                return self.open_index(d["index"])
        raise TusbError("that GoXLR is not connected")


class TusbTransport:
    """The three operations protocol.Protocol needs, for one device, plus the
    notification thread that feeds them."""

    def __init__(self, api: TusbApi, device_id: str, on_input=None):
        self.api = api
        self.device_id = device_id
        self.on_input = on_input or (lambda: None)     # a button, fader or knob moved
        self.handle = api.open_id(device_id)
        self._data = threading.Event()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._thread = threading.Thread(target=self._events, name="goxlr-events", daemon=True)
        self._thread.start()
        if not self._ready.wait(2.0):
            self.close()
            raise TusbError(self._error or "could not listen to the GoXLR's notifications")

    # ------------------------------------------------------------ requests

    def send_request(self, request: int, value: int, index: int, data: bytes) -> None:
        buf = ctypes.create_string_buffer(bytes(data), max(1, len(data)))
        done = ctypes.create_string_buffer(64)
        self._data.clear()
        self.api.check(self.api.vendor_out(self.handle, 1, 0, request, value, index, len(data),
                                           buf, done, 64), "send")

    def read_response(self, request: int, value: int, index: int, length: int) -> bytes:
        buf = ctypes.create_string_buffer(length)
        got = ctypes.create_string_buffer(64)
        self.api.check(self.api.vendor_in(self.handle, 1, 0, request, value, index, length,
                                          buf, got, 64), "read")
        n = int.from_bytes(got.raw[:4], "little")
        return buf.raw[:min(n, length)]

    def wait_data(self, timeout: float) -> bool:
        ok = self._data.wait(timeout)
        self._data.clear()
        return ok and not self._stop.is_set()

    @property
    def alive(self) -> bool:
        return not self._stop.is_set()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not threading.current_thread():
            self._thread.join(2)             # it holds a handle of its own
        try:
            self.api.close_device(self.handle)
        except Exception:
            pass

    # ------------------------------------------------------------ notifications

    def _events(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateEventW.restype = wintypes.HANDLE
        k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        try:
            handle = self.api.open_id(self.device_id)
        except TusbError as e:
            self._error = str(e)
            return
        event = k32.CreateEventW(None, False, False, None)
        if self.api.register_notification(handle, 0xFFFFFFFF, event, 0) != 0:
            self._error = "could not register for the GoXLR's notifications"
            self.api.close_device(handle)
            return
        self._ready.set()
        buf = ctypes.create_string_buffer(1024)
        n = ctypes.c_uint32(0)
        zero = ctypes.c_uint32(0)
        try:
            while not self._stop.is_set():
                if k32.WaitForSingleObject(event, 500) != WAIT_TIMEOUT:
                    while True:
                        r = self.api.read_notification(handle, ctypes.byref(zero), buf, 1024, ctypes.byref(n))
                        if r != 0:
                            if r != NO_MORE_EVENTS:
                                log.warning("GoXLR notification: %s", self.api.error(r))
                            break
                        ev = buf.raw[:n.value]
                        if len(ev) != 6:
                            continue
                        if ev[0] == 1 and ev[1] == 1 and ev[2] == 1:
                            self._data.set()
                        elif ev[0] == 1 and ev[1] == 1 and ev[2] == 0:
                            try:
                                self.on_input()
                            except Exception:
                                log.exception("GoXLR input handler")
                try:
                    self.api.device_id(handle)
                except TusbError:
                    log.info("GoXLR handle lost - reopening")
                    try:
                        handle = self.api.open_id(self.device_id)
                        self.api.register_notification(handle, 0xFFFFFFFF, event, 0)
                    except TusbError:
                        log.warning("GoXLR gone")
                        self._stop.set()
                        self._data.set()
                        break
        finally:
            try:
                self.api.close_device(handle)
            except Exception:
                pass


def wait_for(cond, seconds: float, step: float = 0.2) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()
