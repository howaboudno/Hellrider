"""PortAudio (WASAPI) stream management: one capture, two playback (§4).

Callbacks are allocation-free: they copy into/out of preallocated buffers,
mix soundboard voices, update meters, and stamp a heartbeat the watchdog
reads (D20).

Two ways to open a device:
  * shared    — through the Windows audio engine (auto-convert on, so a device
                left at 44.1 kHz still works). ~10 ms of engine latency.
  * exclusive — Hellrider owns the endpoint; the Windows mixer is bypassed and
                buffers can be a few ms. Only for the mic and the cable (D-user
                2026-09-16): the headphone channel stays shared so other apps
                can still play through it. Falls back to shared if the driver
                refuses (format, another app holding it, ...).
"""

import logging
import time

import numpy as np
import sounddevice as sd

from .. import SR

log = logging.getLogger("stream")

EXCLUSIVE_ROLES = ("capture", "broadcast")


class StreamSet:
    def __init__(self, engine):
        self.e = engine
        self.input: sd.InputStream | None = None
        self.broadcast: sd.OutputStream | None = None
        self.monitor: sd.OutputStream | None = None
        self.last_cb = {"capture": 0.0, "broadcast": 0.0, "monitor": 0.0}
        self.mode = {"capture": "-", "broadcast": "-", "monitor": "-"}
        b = engine.block
        self._in_mono = np.zeros(b, dtype=np.float32)
        self._b_buf = np.zeros(b, dtype=np.float32)          # the voice: one channel
        self._m_buf = np.zeros(b, dtype=np.float32)
        self._b_out = np.zeros((b, 2), dtype=np.float32)     # with the sounds: two
        self._m_out = np.zeros((b, 2), dtype=np.float32)
        self.cb_errors = 0

    # ------------------------------------------------------------ callbacks

    def _cb_input(self, indata, frames, t, status):
        if status:
            self.cb_errors += 1
        n = min(frames, len(self._in_mono))
        self._in_mono[:n] = indata[:n, 0]   # GoXLR Chat Mic is dual-mono
        self.e.in_ring.write(self._in_mono)
        self.e.meter_in.update(self._in_mono)
        self.last_cb["capture"] = time.monotonic()

    def _cb_broadcast(self, outdata, frames, t, status):
        if status:
            self.cb_errors += 1
        buf = self._b_buf
        self.e.b_ring.read_into(buf)
        buf *= self.e.g_broadcast_voice
        self.e.music.duck(buf)               # the bot's music dips under the voice
        out = self._b_out
        out[:, 0] = out[:, 1] = buf
        self.e.pool_b.mix_into(out, self.e.g_broadcast_sounds)
        np.clip(out, -0.985, 0.985, out=out)
        np.add(out[:, 0], out[:, 1], out=buf)
        buf *= 0.5
        self.e.meter_out.update(buf)
        n = min(frames, len(buf))
        outdata[:n] = out[:n]
        self.last_cb["broadcast"] = time.monotonic()

    def _cb_monitor(self, outdata, frames, t, status):
        if status:
            self.cb_errors += 1
        buf = self._m_buf
        self.e.m_ring.read_into(buf)
        buf *= self.e.g_monitor_voice
        out = self._m_out
        out[:, 0] = out[:, 1] = buf
        self.e.pool_m.mix_into(out, self.e.g_monitor_sounds)
        np.clip(out, -0.985, 0.985, out=out)
        n = min(frames, len(buf))
        outdata[:n] = out[:n]
        self.last_cb["monitor"] = time.monotonic()

    # ------------------------------------------------------------ open/close

    def _attempts(self, role: str):
        """Ordered (label, WasapiSettings) attempts for this role."""
        want_excl = bool(self.e.settings.get("exclusive")) and role in EXCLUSIVE_ROLES
        out = []
        if want_excl:
            out.append(("exclusive", sd.WasapiSettings(exclusive=True)))
        out.append(("shared", sd.WasapiSettings(auto_convert=True)))
        return out

    def _open_input(self, dev: dict):
        block = self.e.block
        last = None
        for label, ws in self._attempts("capture"):
            for ch in (1, 2):
                try:
                    s = sd.InputStream(
                        device=dev["index"], channels=ch, samplerate=SR,
                        dtype="float32", blocksize=block, callback=self._cb_input,
                        extra_settings=ws, latency="low")
                    s.start()
                    self.input = s
                    self.mode["capture"] = label
                    self.last_cb["capture"] = time.monotonic()
                    log.info("opened capture   %-46s %s sr=%d block=%d lat=%.1fms",
                             dev["name"], label, SR, block, s.latency * 1000)
                    return
                except Exception as e:
                    last = e
            if label == "exclusive":
                log.warning("capture: exclusive mode refused (%s) — using shared", last)
        raise last

    def _open_output(self, dev: dict, which: str):
        block = self.e.block
        cb = self._cb_broadcast if which == "broadcast" else self._cb_monitor
        last = None
        for label, ws in self._attempts(which):
            try:
                s = sd.OutputStream(
                    device=dev["index"], channels=2, samplerate=SR, dtype="float32",
                    blocksize=block, callback=cb, extra_settings=ws, latency="low")
                s.start()
                setattr(self, which, s)
                self.mode[which] = label
                self.last_cb[which] = time.monotonic()
                log.info("opened %-9s %-46s %s sr=%d block=%d lat=%.1fms",
                         which, dev["name"], label, SR, block, s.latency * 1000)
                return
            except Exception as e:
                last = e
                if label == "exclusive":
                    log.warning("%s: exclusive mode refused (%s) — using shared",
                                which, e)
        raise last

    def open_role(self, role: str, dev: dict) -> None:
        if role == "capture":
            self._open_input(dev)
        else:
            ring = self.e.b_ring if role == "broadcast" else self.e.m_ring
            ring.clear()
            self._open_output(dev, role)

    def close_role(self, role: str) -> None:
        attr = "input" if role == "capture" else role
        s = getattr(self, attr)
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
            setattr(self, attr, None)
            self.mode[role] = "-"

    def close_all(self) -> None:
        for role in ("capture", "broadcast", "monitor"):
            self.close_role(role)

    def alive(self, role: str) -> bool:
        attr = "input" if role == "capture" else role
        s = getattr(self, attr)
        if s is None or not s.active:
            return False
        return (time.monotonic() - self.last_cb[role]) < 2.0

    def pa_latency_ms(self, role: str) -> float:
        """PortAudio's own estimate of the device buffer for this stream."""
        attr = "input" if role == "capture" else role
        s = getattr(self, attr)
        try:
            return float(s.latency) * 1000.0 if s is not None else 0.0
        except Exception:
            return 0.0
