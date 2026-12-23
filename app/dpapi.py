"""Windows encrypts what must not lie on the disk as plain text (DPAPI).

The key belongs to the Windows account and never leaves Windows. A copy of the
file is worthless on another PC or under another account. It is no shield
against a program that already runs under this account: that one can ask
Windows the same question.
"""

import base64
import ctypes
import logging
import os

log = logging.getLogger("dpapi")

MARK = "dpapi:"
NO_UI = 1


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _call(name: str, raw: bytes) -> bytes | None:
    buf = ctypes.create_string_buffer(raw, len(raw))
    given, got = _Blob(len(raw), ctypes.addressof(buf)), _Blob()
    f = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
    f.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                  ctypes.c_uint32, ctypes.POINTER(_Blob)]
    f.restype = ctypes.c_int
    if not f(ctypes.byref(given), None, None, None, None, NO_UI, ctypes.byref(got)):
        log.error("%s: error %s", name, ctypes.get_last_error())
        return None
    try:
        return ctypes.string_at(got.data, got.size)
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
        free(got.data)


def seal(text: str) -> str:
    """Encrypted for this Windows account. If Windows cannot (or this is not
    Windows) the text as it is: losing it would be worse, and the next write
    tries again."""
    if os.name != "nt" or text.startswith(MARK):
        return text
    raw = _call("CryptProtectData", text.encode())
    return text if raw is None else MARK + base64.b64encode(raw).decode()


def unseal(text: str) -> str | None:
    """The text, or None when it is another account's or another PC's."""
    if not text.startswith(MARK):
        return text
    if os.name != "nt":
        return None
    try:
        raw = _call("CryptUnprotectData", base64.b64decode(text[len(MARK):], validate=True))
        return None if raw is None else raw.decode()
    except ValueError:
        return None
