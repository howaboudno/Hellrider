"""WASAPI device enumeration and name-based resolution (D7-D10, D15).

Devices are addressed by name, not index: indices shuffle when anything is
plugged or unplugged. Only the WASAPI host API is used — MME truncates device
names to 31 characters, which silently breaks name matching.
"""

import difflib
import logging

import sounddevice as sd

log = logging.getLogger("devices")

CAPTURE_DEFAULT_HINTS = ["chat mic (tc-helicon goxlr", "chat mic"]
BROADCAST_DEFAULT_HINTS = ["cable input (vb-audio virtual cable)", "cable input"]
# D15: preference order Sample -> Music -> System, all GoXLR.
MONITOR_DEFAULT_HINTS = [
    "sample (tc-helicon goxlr",
    "music (tc-helicon goxlr",
    "system (tc-helicon goxlr",
]


def _wasapi_index() -> int | None:
    for i, api in enumerate(sd.query_hostapis()):
        if "wasapi" in api["name"].lower():
            return i
    return None


def list_devices() -> list[dict]:
    """All WASAPI endpoints with the fields the UI and logs need."""
    api = _wasapi_index()
    out = []
    for idx, d in enumerate(sd.query_devices()):
        if api is not None and d["hostapi"] != api:
            continue
        out.append(
            {
                "index": idx,
                "name": d["name"],
                "max_input_channels": d["max_input_channels"],
                "max_output_channels": d["max_output_channels"],
                "default_samplerate": d["default_samplerate"],
            }
        )
    return out


def _pick(devs: list[dict], wanted: str) -> dict | None:
    """Exact -> substring -> fuzzy match on device name."""
    w = wanted.strip().lower()
    for d in devs:
        if d["name"].strip().lower() == w:
            return d
    for d in devs:
        if w in d["name"].strip().lower():
            return d
    scored = [
        (difflib.SequenceMatcher(None, w, d["name"].lower()).ratio(), d) for d in devs
    ]
    scored.sort(key=lambda t: -t[0])
    if scored and scored[0][0] >= 0.75:
        return scored[0][1]
    return None


def _system_default(kind: str) -> dict | None:
    """Windows' own default device for this direction (WASAPI). Used when the
    GoXLR/VB-Cable names are not on this PC at all - a friend's install, where
    "the microphone" and "the headphones" are simply the ones Windows uses."""
    api = _wasapi_index()
    if api is None:
        return None
    try:
        info = sd.query_hostapis(api)
        idx = info["default_input_device"] if kind == "capture" else info["default_output_device"]
    except Exception:
        return None
    if idx is None or idx < 0:
        return None
    for d in list_devices():
        if d["index"] == idx:
            return d
    return None


def resolve(kind: str, configured: str | None) -> dict | None:
    """Resolve one of 'capture' | 'broadcast' | 'monitor' to a device dict.

    `configured` is the user's saved device name or None for auto-detect.
    Auto-detect takes the known names first (this desk: GoXLR + VB-Cable) and,
    for the microphone and the headphones, falls back to whatever Windows uses
    by default. The broadcast device never falls back: it has to be the virtual
    cable Discord listens to, so a missing one means "setup required" (D10) -
    never silently pick a wrong device.
    """
    devs = list_devices()
    if kind == "capture":
        pool = [d for d in devs if d["max_input_channels"] > 0]
        hints = CAPTURE_DEFAULT_HINTS
    else:
        pool = [d for d in devs if d["max_output_channels"] > 0]
        hints = BROADCAST_DEFAULT_HINTS if kind == "broadcast" else MONITOR_DEFAULT_HINTS

    if configured:
        found = _pick(pool, configured)
        if found:
            return found
        log.warning("%s device %r not found; falling back to auto-detect", kind, configured)

    for hint in hints:
        for d in pool:
            if hint in d["name"].strip().lower():
                return d
    if kind in ("capture", "monitor"):
        d = _system_default(kind)
        # the cable is Discord's ear, never our own monitor
        if d is not None and d in pool and "cable input" not in d["name"].strip().lower():
            log.info("%s: no known device - using Windows' default (%s)", kind, d["name"])
            return d
    return None
