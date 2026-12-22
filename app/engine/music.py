"""Music tap: what YouTube Music plays on one GoXLR channel goes to Discord.

The user points YouTube Music at an otherwise unused playback channel
(`Game (GoXLR)`); the GoXLR still mixes that channel into the headphones, so
what they HEAR is unchanged. Hellrider opens a WASAPI *loopback* capture of
that same channel (PyAudioWPatch - the PortAudio in sounddevice has no
loopback), downmixes to mono, and the broadcast callback adds it to the
Discord music bot as stereo (v3.6: the only way; the tap is open while the bot
is in a voice channel, or while Hellrider plays the music in the headphones),
with **ducking**: the music dips by `duck_db` while the voice is above
`duck_threshold_db` and recovers with a musical release.

A loopback endpoint only delivers audio while *something* renders to it, so
a silent keep-alive output stream is opened on the same device.

Clocking: the Game channel and the CABLE share no clock. The ring drops a
block (a ~5 ms skip) when it runs more than a few blocks ahead - at the
~14 ppm skew measured on this machine that is one skip every ~25 minutes -
and plays silence for one block if it ever runs dry.
"""

import logging
import math
import threading
import time

import numpy as np

from .. import SR
from .ring import BlockRing

log = logging.getLogger("music")

DEFAULTS = {
    "device": "Game",            # substring of the playback device name
    "duck_enabled": True,
    "duck_db": -8.0,             # how far the music dips under the voice
    "duck_threshold_db": -42.0,  # voice RMS that counts as "speaking"
    "monitor": False,            # Hellrider plays the music into the headphones itself
    "monitor_db": 0.0,           #   ... at this level (the in-app "You hear")
    "monitor_mute": False,       #   ... or not at all (mute for me only)
    "token": None,               # YTMDesktop companion token (paired once)
    "player": "builtin",         # or "desktop": who plays (app/player.py)
}
DUCK_ATTACK_S = 0.03
DUCK_HOLD_S = 0.35
DUCK_RELEASE_S = 0.9
TARGET_FILL = 4                  # blocks of buffering between the two clocks
DROP_ABOVE = 8


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        for k in ("duck_enabled", "monitor", "monitor_mute"):
            if k in cfg:
                out[k] = bool(cfg[k])
        if isinstance(cfg.get("device"), str) and cfg["device"].strip():
            out["device"] = cfg["device"].strip()[:64]
        for k, lo, hi in (("duck_db", -30.0, 0.0),
                          ("duck_threshold_db", -70.0, -10.0), ("monitor_db", -40.0, 6.0)):
            if k in cfg:
                try:
                    out[k] = float(min(hi, max(lo, float(cfg[k]))))
                except (TypeError, ValueError):
                    pass
        if cfg.get("player") in ("builtin", "desktop"):
            out["player"] = cfg["player"]
        if "token" in cfg:
            out["token"] = cfg["token"] if isinstance(cfg["token"], str) and cfg["token"] else None
    return out


def list_loopback_devices() -> list[dict]:
    """Playback devices a loopback can be opened on (WASAPI only)."""
    try:
        import pyaudiowpatch as pa
    except ImportError:
        return []
    p = pa.PyAudio()
    try:
        out = []
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d.get("isLoopbackDevice"):
                out.append({"index": i, "name": d["name"].replace(" [Loopback]", ""),
                            "rate": int(d["defaultSampleRate"])})
        return out
    finally:
        p.terminate()


class MusicTap:
    """Owns the loopback capture + keep-alive streams and the ducking state.
    `mix_into()` is called from the broadcast callback."""

    def __init__(self, block: int, cfg: dict | None = None):
        self.block = block
        self.ring = BlockRing("music", block, capacity_blocks=32)
        self.ring_m = BlockRing("music-mon", block, capacity_blocks=32)   # headphones copy
        self._mono = np.zeros(block, dtype=np.float32)
        self._blk = np.zeros(block, dtype=np.float32)
        self._blk_m = np.zeros(block, dtype=np.float32)
        # YouTube Music's own volume rides on the loopback signal; the copies
        # to Discord (and to the headphones in monitor mode) undo it so the
        # player's volume knob is "what I hear" only. 1 = no compensation.
        self.comp = 1.0
        self.source_volume = None    # 0-100 as reported by YouTube Music
        self.source_muted = False
        self._pa = None
        self._pa_mod = None
        self._ch = 2
        self._cap = None
        self._keep = None
        self._silence = np.zeros(block * 2, dtype=np.float32).tobytes()
        self.device_name: str | None = None
        self.state = "off"           # off | running | missing | error
        self.error = ""
        self.last_cb = 0.0
        self.level = 0.0             # music RMS this block (post gain, pre duck)
        self.duck_gain = 1.0         # current duck envelope (linear)
        self._hold_until = 0.0
        self._lock = threading.Lock()
        # stereo FIFO for the Discord bot (float32 frames x 2). ~1 s deep; the
        # bot pulls 20 ms slices on its own clock (see stereo_read).
        self._st_cap = SR                       # frames
        self._st = np.zeros((self._st_cap, 2), dtype=np.float32)
        self._st_w = 0                          # producer (capture callback)
        self._st_r = 0                          # consumer (bot player thread)
        self.stereo_on = False                  # the bot is playing: keep the FIFO fed
        self.st_underruns = 0
        self.st_drops = 0
        self.configure(cfg)

    # ------------------------------------------------------------ config

    def set_source_volume(self, volume, muted: bool) -> None:
        """Called at 1 Hz from the YouTube Music poll."""
        self.source_volume = volume
        self.source_muted = bool(muted)
        if volume is None or muted or volume <= 0:
            self.comp = 1.0                      # nothing to recover from silence
        else:
            self.comp = min(10.0, 100.0 / float(volume))   # at most +20 dB

    def configure(self, cfg: dict | None) -> None:
        c = clean(cfg)
        self.cfg = c
        self.mon_gain = 0.0 if c["monitor_mute"] else 10.0 ** (c["monitor_db"] / 20.0)
        self.duck_floor = 10.0 ** (c["duck_db"] / 20.0) if c["duck_enabled"] else 1.0
        self.duck_thr = 10.0 ** (c["duck_threshold_db"] / 20.0)
        bs = self.block / SR
        self._ca = math.exp(-bs / DUCK_ATTACK_S)
        self._cr = math.exp(-bs / DUCK_RELEASE_S)

    # ------------------------------------------------------------ streams

    def _find(self, p, name: str):
        """(loopback capture device, matching WASAPI playback device) by name."""
        import pyaudiowpatch as pa
        want = name.lower()
        wasapi = p.get_host_api_info_by_type(pa.paWASAPI)["index"]
        cap = out = None
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d["hostApi"] != wasapi:
                continue
            n = d["name"].lower()
            if d.get("isLoopbackDevice") and want in n and cap is None:
                cap = d
            elif d["maxOutputChannels"] > 0 and want in n and out is None:
                out = d
        return cap, out

    def wanted(self) -> bool:
        """Open while the bot streams it, or while it plays in the headphones."""
        return bool(self.stereo_on or self.cfg["monitor"])

    def start(self) -> bool:
        self.stop()
        try:
            import pyaudiowpatch as pa
        except ImportError:
            self.state, self.error = "error", "PyAudioWPatch is not installed (run install.bat)"
            log.error("music: %s", self.error)
            return False
        p = pa.PyAudio()
        cap, out = self._find(p, self.cfg["device"])
        if cap is None:
            p.terminate()
            self.state, self.error = "missing", f"no playback device matching '{self.cfg['device']}'"
            log.warning("music: %s", self.error)
            return False
        if int(cap["defaultSampleRate"]) != SR:
            p.terminate()
            self.state = "error"
            self.error = (f"{cap['name']} runs at {int(cap['defaultSampleRate'])} Hz; set it to "
                          f"48000 Hz in Windows sound settings")
            log.error("music: %s", self.error)
            return False
        ch = min(2, int(cap["maxInputChannels"]) or 2)
        self._ch = ch
        self._pa_mod = pa                     # callbacks need paContinue before start_stream
        try:
            if out is not None:
                self._keep = p.open(format=pa.paFloat32, channels=2, rate=SR, output=True,
                                    output_device_index=out["index"],
                                    frames_per_buffer=self.block,
                                    stream_callback=self._cb_keepalive)
                self._keep.start_stream()
            self._cap = p.open(format=pa.paFloat32, channels=ch, rate=SR, input=True,
                               input_device_index=cap["index"], frames_per_buffer=self.block,
                               stream_callback=self._cb_capture)
            self._cap.start_stream()
        except Exception as e:
            self.state, self.error = "error", f"could not open {cap['name']}: {e}"
            log.error("music: %s", self.error)
            self._close(p)
            return False
        self._pa = p
        self.ring.clear()
        self.ring_m.clear()
        for _ in range(TARGET_FILL):
            self.ring.write(self._mono * 0.0)
            self.ring_m.write(self._mono * 0.0)
        self.device_name = cap["name"].replace(" [Loopback]", "")
        self.state, self.error = "running", ""
        self.last_cb = time.monotonic()
        log.info("music tap: capturing %s (loopback, %d ch), duck %s",
                 self.device_name, ch,
                 f"{self.cfg['duck_db']:.0f} dB" if self.cfg["duck_enabled"] else "off")
        return True

    def _close(self, p) -> None:
        for s in (self._cap, self._keep):
            if s is not None:
                try:
                    s.stop_stream()
                    s.close()
                except Exception:
                    pass
        self._cap = self._keep = None
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass

    def stop(self) -> None:
        with self._lock:
            p, self._pa = self._pa, None
            self._close(p)
            if self.state == "running":
                self.state = "off"

    def alive(self) -> bool:
        return self._cap is not None and (time.monotonic() - self.last_cb) < 2.0

    # ------------------------------------------------------------ callbacks (PortAudio threads)

    def _cb_keepalive(self, in_data, frames, t, status):
        return (self._silence, 0)          # 0 == paContinue

    def _cb_capture(self, in_data, frames, t, status):
        try:
            x = np.frombuffer(in_data, dtype=np.float32)
            if self._ch == 2:
                x = x.reshape(-1, 2)
                n = min(len(x), self.block)
                np.add(x[:n, 0], x[:n, 1], out=self._mono[:n])
                self._mono[:n] *= 0.5
                if self.stereo_on:
                    self._stereo_write(x[:n])
            else:
                n = min(len(x), self.block)
                self._mono[:n] = x[:n]
                if self.stereo_on:
                    self._stereo_write(np.repeat(x[:n, None], 2, axis=1))
            if n < self.block:
                self._mono[n:] = 0.0
            if self.ring.fill > DROP_ABOVE:       # the two clocks drifted: skip one block
                self.ring.drops += 1
            else:
                self.ring.write(self._mono)
            if self.cfg["monitor"]:
                if self.ring_m.fill > DROP_ABOVE:
                    self.ring_m.drops += 1
                else:
                    self.ring_m.write(self._mono)
            self.last_cb = time.monotonic()
        except Exception:
            pass
        return (None, 0)                   # 0 == paContinue

    # ------------------------------------------------------------ stereo FIFO (bot route)

    def _stereo_write(self, frames: np.ndarray) -> None:
        n = len(frames)
        if self._st_w - self._st_r + n > self._st_cap:
            self.st_drops += 1                  # bot fell behind or clocks drifted: skip
            return
        w = self._st_w % self._st_cap
        first = min(n, self._st_cap - w)
        self._st[w:w + first] = frames[:first]
        if first < n:
            self._st[:n - first] = frames[first:]
        self._st_w += n

    def stereo_read(self, out: np.ndarray) -> bool:
        """Fill `out` (frames x 2) for the bot; silence + underrun when empty.
        Applies the duck envelope (computed in the broadcast callback)."""
        n = len(out)
        avail = self._st_w - self._st_r
        if avail < n:
            out[:] = 0.0
            self.st_underruns += 1
            return False
        if avail > self._st_cap // 2:           # ran ahead: let it catch up by a slice
            self._st_r += n
            self.st_drops += 1
        r = self._st_r % self._st_cap
        first = min(n, self._st_cap - r)
        out[:first] = self._st[r:r + first]
        if first < n:
            out[first:] = self._st[:n - first]
        self._st_r += n
        out *= self.duck_gain * self.comp
        return True

    def stereo_reset(self) -> None:
        self._st_r = self._st_w

    # ------------------------------------------------------------ mixing (broadcast callback)

    def mix_into(self, out: np.ndarray, voice: np.ndarray) -> None:
        """The duck envelope from `voice` (the voice-only signal in `out`); the
        bot applies it. Nothing is added to `out`: the music never rides the mic."""
        if self._cap is None:
            return
        if self.ring.fill <= 0:
            self.ring.underruns += 1
            return
        self.ring.read_into(self._blk)
        b = self._blk
        # sidechain: block RMS of the voice
        v = math.sqrt(float(np.dot(voice, voice)) / max(1, len(voice)))
        now = time.monotonic()
        if v >= self.duck_thr:
            self._hold_until = now + DUCK_HOLD_S
            target = self.duck_floor
        elif now < self._hold_until:
            target = self.duck_floor
        else:
            target = 1.0
        c = self._ca if target < self.duck_gain else self._cr
        self.duck_gain = target + (self.duck_gain - target) * c
        self.level = math.sqrt(float(np.dot(b, b)) / max(1, len(b)))

    def mix_into_monitor(self, out: np.ndarray) -> None:
        """out += music * monitor gain (no ducking: it is for the DM's own ears)."""
        if self._cap is None or not self.cfg["monitor"]:
            return
        if self.ring_m.fill <= 0:
            self.ring_m.underruns += 1
            return
        self.ring_m.read_into(self._blk_m)
        if self.mon_gain <= 0.0:
            return
        np.multiply(self._blk_m, self.mon_gain * self.comp, out=self._blk_m)
        out += self._blk_m

    def snapshot(self) -> dict:
        return {
            "state": self.state, "error": self.error, "device": self.device_name,
            "level": round(self.level, 5),
            "duck_db": round(20.0 * math.log10(max(self.duck_gain, 1e-6)), 1),
            "drops": self.ring.drops, "underruns": self.ring.underruns,
            "comp_db": round(20.0 * math.log10(self.comp), 1),
            "source_volume": self.source_volume, "source_muted": self.source_muted,
            "bot_underruns": self.st_underruns, "bot_drops": self.st_drops,
        }
