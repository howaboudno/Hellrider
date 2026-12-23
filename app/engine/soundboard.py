"""Soundboard: import/decode/cache and polyphonic playback (§7).

Import path (control thread): decode via libsndfile -> 48 kHz float32, two
channels where the file has two that differ, then:
  * auto-trim leading/trailing silence (so a tap fires the sound, not the
    half-second of nothing in front of it) — overridable per clip,
  * loudness-match: every clip's loudest 400 ms lands at the same K-weighted
    level, peak-capped at -1 dBFS, so impacts and drones sit together,
  * keep a 200-point peak envelope for the waveform thumbnail.
The processed clip is cached as data/sounds/<id>.npy; the original stays in
data/sounds/orig/ so trims can be redone losslessly (D40).

Playback: two VoicePools (broadcast + monitor, D43) with 8 slots each (D41).
"""

import logging
import math
import re
import threading
import time
import unicodedata
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter, resample_poly

from .. import SR, paths, storage
from .icons import guess

log = logging.getLogger("soundboard")

MAX_VOICES = 8
FADE_S = 0.020  # D45: stop fade
DEFAULT_COLOR = "ember"
DEFAULT_ICON = "play"
MAX_BYTES = 20 * 1024 * 1024
MAX_SECONDS = 60.0
ACCEPTED = {".wav", ".flac", ".ogg", ".mp3"}

TEST_TONE_ID = "__testtone__"

TARGET_LUFS = -16.0        # loudest 400 ms of every clip lands here
PEAK_CEILING = 10 ** (-1.0 / 20.0)
TRIM_THRESHOLD_DB = -48.0
TRIM_PRE_S = 0.010
TRIM_POST_S = 0.040
STEREO_AFTER = 20.0         # seconds after the start: old clips get their second channel back
PEAK_BINS = 200

# ITU-R BS.1770 K-weighting at 48 kHz (stage 1 shelf, stage 2 high-pass)
_K1_B = np.array([1.53512485958697, -2.69169618940638, 1.19839281085285])
_K1_A = np.array([1.0, -1.69065929318241, 0.73248077421585])
_K2_B = np.array([1.0, -2.0, 1.0])
_K2_A = np.array([1.0, -1.99004745483398, 0.99007225036621])


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:40] or "sound"


def _plain(name) -> bool:
    """A bare file name, that stays in its folder."""
    return isinstance(name, str) and re.fullmatch(r"\w[\w .()-]*", name) is not None


def make_test_tone() -> np.ndarray:
    """1 s of -18 dBFS pink noise (§9.6 Test tone)."""
    rng = np.random.default_rng(42)
    white = rng.standard_normal(SR).astype(np.float32)
    b = np.zeros(7, dtype=np.float64)
    out = np.zeros(SR, dtype=np.float32)
    for i, w in enumerate(white):
        b[0] = 0.99886 * b[0] + w * 0.0555179
        b[1] = 0.99332 * b[1] + w * 0.0750759
        b[2] = 0.96900 * b[2] + w * 0.1538520
        b[3] = 0.86650 * b[3] + w * 0.3104856
        b[4] = 0.55000 * b[4] + w * 0.5329522
        b[5] = -0.7616 * b[5] - w * 0.0168980
        out[i] = b.sum() + b[6] + w * 0.5362
        b[6] = w * 0.115926
    out /= np.sqrt(np.mean(out ** 2))
    out *= 10 ** (-18 / 20)
    np.clip(out, -0.9, 0.9, out=out)
    e = int(0.005 * SR)
    ramp = np.linspace(0, 1, e, dtype=np.float32)
    out[:e] *= ramp
    out[-e:] *= ramp[::-1]
    return out


# ---------------------------------------------------------------- analysis

class TooLong(Exception):
    pass


def decode_file(path: Path, stereo: bool = False) -> np.ndarray:
    """48 kHz: one column of samples, or (stereo=True) frames x 2 if left and right differ."""
    if sf.info(path).duration > MAX_SECONDS + 1:     # before it fills the memory: silence packs very small
        raise TooLong
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    if stereo and data.shape[1] >= 2 and not np.array_equal(data[:, 0], data[:, 1]):
        x = data[:, :2]
    else:
        x = data.mean(axis=1)
    if sr != SR:
        g = gcd(SR, int(sr))
        x = resample_poly(x, SR // g, int(sr) // g, axis=0)
    return x.astype(np.float32)


def _power(x: np.ndarray) -> np.ndarray:
    """Per sample; of two channels the mean, so that both alike count as one."""
    return x * x if x.ndim == 1 else (x * x).mean(axis=1)


def find_trim(x: np.ndarray) -> tuple[float, float]:
    """Seconds of silence to cut from the front and the end."""
    if len(x) < SR // 10:
        return 0.0, len(x) / SR
    win = int(0.005 * SR)
    n = len(x) // win
    env = np.sqrt(np.mean(_power(x[: n * win]).reshape(n, win), axis=1))
    thr = 10 ** (TRIM_THRESHOLD_DB / 20.0)
    loud = np.flatnonzero(env > thr)
    if len(loud) == 0:
        return 0.0, len(x) / SR
    start = max(0.0, loud[0] * win / SR - TRIM_PRE_S)
    end = min(len(x) / SR, (loud[-1] + 1) * win / SR + TRIM_POST_S)
    return round(start, 3), round(end, 3)


def short_term_max_lufs(x: np.ndarray) -> float:
    """Loudest 400 ms window, K-weighted (BS.1770 without gating)."""
    if len(x) == 0:
        return -70.0
    y = lfilter(_K1_B, _K1_A, x.astype(np.float64), axis=0)
    y = lfilter(_K2_B, _K2_A, y, axis=0)
    sq = _power(y)
    win = int(0.400 * SR)
    hop = int(0.100 * SR)
    if len(sq) <= win:
        ms = float(np.mean(sq))
    else:
        cs = np.concatenate([[0.0], np.cumsum(sq)])
        starts = np.arange(0, len(sq) - win + 1, hop)
        ms = float(np.max((cs[starts + win] - cs[starts]) / win))
    return -0.691 + 10.0 * math.log10(ms + 1e-12)


def peak_envelope(x: np.ndarray, bins: int = PEAK_BINS) -> list[float]:
    if len(x) == 0:
        return [0.0] * bins
    n = int(math.ceil(len(x) / bins))
    pad = n * bins - len(x)
    a = np.abs(x) if x.ndim == 1 else np.abs(x).max(axis=1)
    a = np.concatenate([a, np.zeros(pad, dtype=np.float32)])
    return [round(float(v), 3) for v in a.reshape(bins, n).max(axis=1)]


def process_clip(full: np.ndarray, trim_start: float, trim_end: float) -> tuple[np.ndarray, dict]:
    i0 = max(0, int(trim_start * SR))
    i1 = min(len(full), int(trim_end * SR))
    if i1 - i0 < int(0.02 * SR):
        i0, i1 = 0, len(full)
    x = full[i0:i1].astype(np.float32)
    # short fade at the cut points so a trim never clicks
    e = min(int(0.003 * SR), len(x) // 4)
    if e > 0:
        ramp = np.linspace(0, 1, e, dtype=np.float32)
        ramp = ramp if x.ndim == 1 else ramp[:, None]
        x[:e] *= ramp
        x[-e:] *= ramp[::-1]
    lufs = short_term_max_lufs(x)
    gain = 10 ** ((TARGET_LUFS - lufs) / 20.0)
    peak = float(np.max(np.abs(x))) or 1e-6
    gain = min(gain, PEAK_CEILING / peak)          # never above -1 dBFS
    x = (x * gain).astype(np.float32)
    info = {
        "duration": round(len(x) / SR, 2),
        "lufs": round(lufs + 20 * math.log10(gain), 1),
        "norm_db": round(20 * math.log10(gain), 1),
        "peaks": peak_envelope(x),
        "channels": x.ndim,
    }
    return x, info


# ---------------------------------------------------------------- library

class SoundLibrary:
    def __init__(self):
        data = storage.load_json(paths.SOUNDS_JSON, {"sounds": []})
        # these names become file names, and the list may have come with a backup
        rows = [s for s in data["sounds"] if _plain(s.get("id")) and (not s.get("orig") or _plain(s["orig"]))]
        self.meta: dict[str, dict] = {s["id"]: s for s in rows}
        self.order: list[str] = [s["id"] for s in rows]
        if "icons" not in data:                  # before 4.11 a sound nobody chose an icon for had the default
            for m in rows:
                if m.get("icon", DEFAULT_ICON) == DEFAULT_ICON:
                    m["icon"] = guess(m.get("name", ""), DEFAULT_ICON)
        self.arrays: dict[str, np.ndarray] = {TEST_TONE_ID: make_test_tone()}
        changed = False
        for sid in list(self.order):
            m = self.meta[sid]
            try:
                if "lufs" not in m and m.get("orig"):
                    # clip from before auto-trim/loudness existed: bring it up to date
                    self._reprocess(sid)
                    changed = True
                    log.info("upgraded clip %s (trim + loudness)", sid)
                else:
                    self.arrays[sid] = np.load(paths.SOUNDS_DIR / f"{sid}.npy").astype(np.float32)
            except Exception as e:
                log.error("failed to load cached sound %s (%s) — removing entry", sid, e)
                self.order.remove(sid)
                del self.meta[sid]
                changed = True
        if changed:
            self.save()
        old = [sid for sid in self.order if "channels" not in self.meta[sid]]
        if old:                                  # not at the start: the GoXLR goes first
            threading.Thread(target=self._to_stereo, args=(old,), name="sounds-stereo", daemon=True).start()

    def _to_stereo(self, ids: list[str]) -> None:
        """Clips from before 4.6, kept as one channel: bring back the second where
        the original has one. They play on meanwhile, as they were."""
        time.sleep(STEREO_AFTER)
        for sid in ids:
            m = self.meta.get(sid)
            if m is None:
                continue
            orig = paths.SOUNDS_ORIG_DIR / (m.get("orig") or "")
            try:
                if m.get("orig") and orig.is_file() and sf.info(orig).channels >= 2:
                    self._reprocess(sid)
                else:
                    m["channels"] = 1
            except Exception as e:
                m["channels"] = 1
                log.warning("clip %s stays as it is: %s", sid, e)
        self.save()
        n = sum(self.meta[s].get("channels") == 2 for s in ids if s in self.meta)
        log.info("sounds: %d of %d clips play in stereo now", n, len(ids))

    def save(self) -> None:
        storage.atomic_write_json(
            paths.SOUNDS_JSON,
            {"icons": 2, "sounds": [self.meta[s] for s in self.order if s in self.meta]},
        )

    def listing(self) -> list[dict]:
        out = []
        for sid in self.order:
            m = self.meta.get(sid)
            if m is None:
                continue
            m.setdefault("color", DEFAULT_COLOR)
            m.setdefault("icon", DEFAULT_ICON)
            m.setdefault("loop", False)
            m.setdefault("fade_out_ms", 0)
            out.append(m)
        return out

    def categories(self) -> list[str]:
        return sorted({m["category"] for m in self.meta.values() if m.get("category")})

    # ------------------------------------------------------------ import

    def _reprocess(self, sid: str, trim: tuple[float, float] | None = None) -> dict:
        m = self.meta[sid]
        full = decode_file(paths.SOUNDS_ORIG_DIR / m["orig"], stereo=True)
        m["orig_duration"] = round(len(full) / SR, 2)
        m["peaks_full"] = peak_envelope(full)      # for the trim editor
        if trim is None:
            if "trim_start" in m and "trim_end" in m:
                trim = (float(m["trim_start"]), float(m["trim_end"]))
            else:
                trim = find_trim(full)
                m["auto_trim"] = True
        x, info = process_clip(full, *trim)
        np.save(paths.SOUNDS_DIR / f"{sid}.npy", x)
        self.arrays[sid] = x
        m["trim_start"], m["trim_end"] = trim
        m.update(info)
        return m

    def import_bytes(self, filename: str, blob: bytes) -> dict:
        ext = Path(filename).suffix.lower()
        if ext not in ACCEPTED:
            raise ValueError(f"unsupported format {ext} (wav/flac/ogg/mp3 only)")
        if len(blob) > MAX_BYTES:
            raise ValueError("file larger than 20 MB")

        base = _slug(Path(filename).stem)
        sid = base
        n = 1
        while sid in self.meta or (paths.SOUNDS_ORIG_DIR / f"{sid}{ext}").exists():
            n += 1
            sid = f"{base}-{n}"

        orig = paths.SOUNDS_ORIG_DIR / f"{sid}{ext}"
        orig.write_bytes(blob)
        try:
            full = decode_file(orig, stereo=True)
        except TooLong:
            orig.unlink(missing_ok=True)
            raise ValueError(f"{filename} is longer than 60 s") from None
        except Exception as e:
            orig.unlink(missing_ok=True)
            log.info("could not decode a clip: %s", e)
            raise ValueError(f"{filename} is not a sound file Hellrider can read") from None
        if len(full) / SR > MAX_SECONDS:
            orig.unlink(missing_ok=True)
            raise ValueError(f"{filename} is longer than 60 s")

        self.meta[sid] = {
            "id": sid,
            "name": Path(filename).stem[:48],
            "category": "",
            "gain_db": 0.0,
            "favourite": False,
            "color": DEFAULT_COLOR,
            "icon": guess(Path(filename).stem, DEFAULT_ICON),
            "retrigger": "overlap",  # D41
            "loop": False,           # ambience: play until stopped
            "fade_out_ms": 0,        # stop = fade over this (0 = instant, 20 ms anti-click)
            "orig": orig.name,
            "added": time.time(),
        }
        self.order.append(sid)
        meta = self._reprocess(sid)
        self.save()
        log.info("imported sound %s (%.1fs, trimmed %.2fs/%.2fs, norm %+.1f dB) from %s",
                 sid, meta["duration"], meta["trim_start"],
                 meta["orig_duration"] - meta["trim_end"], meta["norm_db"], filename)
        return meta

    # ------------------------------------------------------------ edit

    def update(self, sid: str, fields: dict) -> dict:
        from .icons import ICONS
        from .presets import COLORS

        m = self.meta[sid]
        for k in ("name", "category", "gain_db", "favourite", "retrigger", "color", "icon",
                  "loop", "fade_out_ms"):
            if k in fields and fields[k] is not None:
                m[k] = fields[k]
        m["gain_db"] = float(np.clip(float(m["gain_db"]), -24.0, 12.0))
        m["loop"] = bool(m.get("loop"))
        try:
            m["fade_out_ms"] = int(np.clip(int(m.get("fade_out_ms") or 0), 0, 10000))
        except (TypeError, ValueError):
            m["fade_out_ms"] = 0
        if m["retrigger"] not in ("overlap", "restart"):
            m["retrigger"] = "overlap"
        if m.get("color") not in COLORS:
            m["color"] = DEFAULT_COLOR
        if m.get("icon") not in ICONS:
            m["icon"] = DEFAULT_ICON
        if isinstance(m.get("name"), str):
            m["name"] = m["name"].strip()[:48] or sid
        if isinstance(m.get("category"), str):
            m["category"] = m["category"].strip()[:32]
        if "trim" in fields and fields["trim"] is not None and m.get("orig"):
            a, b = float(fields["trim"][0]), float(fields["trim"][1])
            total = float(m.get("orig_duration", b))
            a = max(0.0, min(a, total))
            b = max(a + 0.02, min(b, total))
            m.pop("auto_trim", None)
            self._reprocess(sid, (round(a, 3), round(b, 3)))
        if fields.get("retrim"):
            m.pop("trim_start", None)
            m.pop("trim_end", None)
            self._reprocess(sid)
        self.save()
        return m

    def rename_category(self, old: str, new: str) -> int:
        """Move every clip in `old` to `new`. Empty `new` un-sorts them."""
        new = (new or "").strip()[:32]
        old = (old or "").strip()
        n = 0
        for m in self.meta.values():
            if (m.get("category") or "") == old:
                m["category"] = new
                n += 1
        if n:
            self.save()
            log.info("category renamed: %r -> %r (%d clips)", old, new, n)
        return n

    def move(self, sid: str, before: str | None = None, delta: int = 0) -> bool:
        if sid not in self.order:
            return False
        cur = self.order.index(sid)
        self.order.remove(sid)
        if before is not None and before in self.order:
            self.order.insert(self.order.index(before), sid)
        elif delta:
            self.order.insert(max(0, min(len(self.order), cur + delta)), sid)
        else:
            self.order.append(sid)
        self.save()
        return True

    # ------------------------------------------------------------ delete / undo

    def delete(self, sid: str) -> dict | None:
        """Soft delete: drops the clip from the list, keeps files for undo."""
        if sid not in self.meta:
            return None
        snap = {"meta": self.meta.pop(sid), "arr": self.arrays.pop(sid, None),
                "index": self.order.index(sid)}
        self.order.remove(sid)
        self.save()
        return snap

    def restore(self, snap: dict) -> None:
        m = snap["meta"]
        self.meta[m["id"]] = m
        if snap["arr"] is not None:
            self.arrays[m["id"]] = snap["arr"]
        self.order.insert(min(snap["index"], len(self.order)), m["id"])
        self.save()

    def purge(self, snap: dict) -> None:
        m = snap["meta"]
        (paths.SOUNDS_DIR / f"{m['id']}.npy").unlink(missing_ok=True)
        if m.get("orig"):
            (paths.SOUNDS_ORIG_DIR / m["orig"]).unlink(missing_ok=True)


# ---------------------------------------------------------------- playback

class VoicePool:
    """8-slot polyphonic mixer for one destination. Audio-callback safe."""

    def __init__(self, block: int):
        self.block = block
        n = MAX_VOICES
        self.arr: list[np.ndarray | None] = [None] * n
        self.pos = [0] * n
        self.gain = [1.0] * n
        self.fade = [1.0] * n
        self.fading = [False] * n
        self.active = [False] * n
        self.voice_id = [0] * n
        self.sound_id = [""] * n
        self.started = [0.0] * n
        self.loop = [False] * n
        self.fade_step_v = [0.0] * n   # per voice: set when the stop is requested
        self.ramp = np.linspace(0.0, 1.0, block, dtype=np.float32)[:, None]
        self.seg = np.zeros((block, 2), dtype=np.float32)
        self.fade_step = block / (FADE_S * SR)

    def _begin_fade(self, i: int, seconds: float | None) -> None:
        sec = FADE_S if seconds is None else max(FADE_S, float(seconds))
        step = self.block / (sec * SR)
        if self.fading[i]:                        # already fading: keep the faster one
            step = max(step, self.fade_step_v[i])
        self.fade_step_v[i] = step
        self.fading[i] = True

    def sound_of(self, voice_id: int) -> str | None:
        for i in range(MAX_VOICES):
            if self.active[i] and self.voice_id[i] == voice_id:
                return self.sound_id[i]
        return None

    def set_voice_gain(self, voice_id: int, gain_lin: float) -> None:
        for i in range(MAX_VOICES):
            if self.active[i] and self.voice_id[i] == voice_id:
                self.gain[i] = gain_lin

    def set_voice_loop(self, voice_id: int, loop: bool) -> None:
        for i in range(MAX_VOICES):
            if self.active[i] and self.voice_id[i] == voice_id:
                self.loop[i] = bool(loop)

    def trigger(self, sound_id: str, arr: np.ndarray, gain_lin: float,
                voice_id: int, loop: bool = False, start: int = 0) -> bool:
        slot = -1
        for i in range(MAX_VOICES):
            if not self.active[i]:
                slot = i
                break
        if slot < 0:
            slot = min(range(MAX_VOICES), key=lambda i: self.started[i])
        self.active[slot] = False
        self.arr[slot] = arr if arr.ndim == 2 else arr[:, None]     # one channel goes to both sides
        self.pos[slot] = max(0, min(int(start), max(0, len(arr) - 1)))
        self.gain[slot] = gain_lin
        self.fade[slot] = 1.0
        self.fading[slot] = False
        self.voice_id[slot] = voice_id
        self.sound_id[slot] = sound_id
        self.loop[slot] = bool(loop)
        self.fade_step_v[slot] = self.fade_step
        self.started[slot] = time.monotonic()
        self.active[slot] = True
        return True

    def stop_voice(self, voice_id: int, fade_s: float | None = None) -> None:
        for i in range(MAX_VOICES):
            if self.active[i] and self.voice_id[i] == voice_id:
                self._begin_fade(i, fade_s)

    def stop_sound(self, sound_id: str, fade_s: float | None = None) -> None:
        for i in range(MAX_VOICES):
            if self.active[i] and self.sound_id[i] == sound_id:
                self._begin_fade(i, fade_s)

    def stop_all(self) -> None:  # D45
        for i in range(MAX_VOICES):
            if self.active[i]:
                self._begin_fade(i, None)

    def playing(self) -> list[dict]:
        out = []
        for i in range(MAX_VOICES):
            if self.active[i] and self.arr[i] is not None:
                out.append({
                    "voice_id": self.voice_id[i],
                    "sound_id": self.sound_id[i],
                    "pos": round(self.pos[i] / SR, 2),
                    "loop": self.loop[i],
                    "fading": self.fading[i],
                    "gain_db": round(20 * np.log10(max(self.gain[i], 1e-6)), 1),
                })
        return out

    def mix_into(self, out: np.ndarray, master_gain: float) -> None:
        """out (frames x 2) += everything that plays."""
        b = self.block
        for i in range(MAX_VOICES):
            if not self.active[i]:
                continue
            arr = self.arr[i]
            if arr is None:
                self.active[i] = False
                continue
            p = self.pos[i]
            if p >= len(arr) and self.loop[i] and len(arr) > 0:
                p = self.pos[i] = 0
            n = min(b, len(arr) - p)
            if n <= 0:
                self.active[i] = False
                continue
            g = self.gain[i] * master_gain
            if self.fading[i]:
                f0 = self.fade[i]
                f1 = max(0.0, f0 - self.fade_step_v[i])
                self.fade[i] = f1
                np.multiply(self.ramp[:n], (f1 - f0), out=self.seg[:n])
                self.seg[:n] += f0
                self.seg[:n] *= arr[p:p + n]
                self.seg[:n] *= g
                out[:n] += self.seg[:n]
                if f1 <= 0.0:
                    self.active[i] = False
                    continue
            else:
                np.multiply(arr[p:p + n], g, out=self.seg[:n])
                out[:n] += self.seg[:n]
            self.pos[i] = p + n
            if self.pos[i] >= len(arr):
                if self.loop[i]:
                    self.pos[i] = 0
                    if n < b:                     # wrap inside this block
                        m = min(b - n, len(arr))
                        np.multiply(arr[:m], g * (self.fade[i] if self.fading[i] else 1.0),
                                    out=self.seg[:m])
                        out[n:n + m] += self.seg[:m]
                        self.pos[i] = m
                else:
                    self.active[i] = False
