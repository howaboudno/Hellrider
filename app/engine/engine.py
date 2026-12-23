"""The audio engine: threads, routing, crossfades, drift correction, failure
handling.

Thread map (§4):
  * PortAudio callbacks (input, broadcast out, monitor out) — allocation-free.
  * DSP worker — pulls input ring, runs the current chain (or dry) plus any
    chains still fading out, mixes them equal-power, routes to the
    broadcast/monitor rings per the preview matrix (§9.5).
  * Control loop — 500 ms tick: drift corrector (D27), stream watchdog and
    reconnect (D20), idle GC (D26), undo-trash purge, status bumps.
  * The FastAPI thread only calls the public control methods, which are all
    idempotent (D51) and never touch audio buffers.

Crossfade model: exactly one "current" source (a preset chain, or the dry
input) ramps 0→1 with a sin curve; any number of "fading" sources ramp
down with the same curve, so any pair sums equal-power. Re-activating a
voice that is still fading out just fades it back up — no reset, no click.

Routing matrix (D38/D49):
  dry                       -> broadcast dry;   monitor dry-if-preview
  voice, preview off        -> broadcast wet;   monitor silence
  voice, preview live       -> broadcast wet;   monitor wet
  voice, preview private    -> broadcast DRY;   monitor wet
"""

import gc
import logging
import math
import os
import secrets
import threading
import time
import traceback

import numpy as np

from .. import SR, paths, storage
from .devices import resolve
from .gate import NoiseGate
from .music import MusicTap
from .meters import Meter
from .presets import MAX_FADE_MS, PresetStore, build_chain
from .ring import BlockRing
from .scenes import SceneStore
from .soundboard import TEST_TONE_ID, SoundLibrary, VoicePool, decode_file
from .spectral import LATENCY as SPECTRAL_LATENCY
from .stream import StreamSet

log = logging.getLogger("engine")

RECONNECT_INTERVAL = 2.0   # D20
RECONNECT_ATTEMPTS = 30    # 2 s * 30 = 60 s
UNDO_SECONDS = 45.0
MAX_FADING = 3


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


class Engine:
    def __init__(self, settings: dict):
        self.settings = settings
        self.notify = lambda event: None  # server hook, set by main
        self.ytm = None                   # YTMusic client, set by main (scenes start playlists)
        self.bot = None                   # DiscordMusicBot, set by main
        self.goxlr = None                 # GoXLRLink, set by main
        self.state_extras = {}            # name -> fn() merged into get_state (routines, launcher)
        self._lock = threading.RLock()    # control-side mutations only
        self.state_version = 1
        self.running = False
        self.trash: dict[str, dict] = {}
        self.morph_on = False
        self._init_runtime()

    # ---------------------------------------------------------------- setup

    def _init_runtime(self):
        s = self.settings
        self.block = 1024 if s["safe_mode"] else int(s["block_size"])
        target = 6 if s["safe_mode"] else 3  # D14/D27
        self.ring_target = target
        # Correction window scales with TIME, not block count (VB-Cable's
        # consumption is lumpy; see the 2026-09-11/12 session notes).
        self._win_hi = max(2, round(1024 / self.block))
        self._win_lo = max(1, round(512 / self.block))

        self.in_ring = BlockRing("input", self.block)
        self.b_ring = BlockRing("broadcast", self.block)
        self.m_ring = BlockRing("monitor", self.block)

        self.meter_in = Meter(self.block)
        self.meter_out = Meter(self.block)
        self.gate = NoiseGate(self.block, s.get("gate"))
        if not hasattr(self, "_music_follow"):
            self._music_follow = threading.Lock()
        old_tap = getattr(self, "music", None)
        if old_tap is not None:
            old_tap.stop()
        self.music = MusicTap(self.block, s.get("music"))
        if old_tap is not None:
            self.music.stereo_on = old_tap.stereo_on   # the Discord bot keeps playing across restarts
        self.sample: np.ndarray | None = self._load_sample()   # user's test line
        self._rec_until = 0.0             # > 0 while recording the test line
        self._rec_chunks: list[np.ndarray] = []
        self._gate_learn_until = 0.0      # > now while "Learn room noise" runs
        self._gate_learn_max = -120.0

        self.pool_b = VoicePool(self.block)
        self.pool_m = VoicePool(self.block)

        self.library = SoundLibrary()
        self.presets = PresetStore()
        self.scenes = SceneStore()
        self.chains = {}
        for pid in self.presets.all_ids():
            try:
                ch = build_chain(self.presets.effective(pid), SR, self.block)
                ch.set_intensity(self.presets.intensity.get(pid, 1.0), snap=True)
                self.chains[pid] = ch
            except Exception:
                log.error("failed to build chain %r:\n%s", pid, traceback.format_exc())

        self.active_id: str | None = None      # None = dry (D38)
        self.preview_on = False
        self.preview_mode = s.get("preview_mode", "private")

        g = s["gains"]
        self.g_broadcast_voice = db_to_lin(g["broadcast_voice"])
        self.g_broadcast_sounds = db_to_lin(g["broadcast_sounds"])
        self.g_monitor_voice = db_to_lin(g["monitor_voice"])
        self.g_monitor_sounds = db_to_lin(g["monitor_sounds"])

        self.streams = StreamSet(self)
        self.dev_state = {r: {"name": None, "state": "missing", "attempts": 0}
                          for r in ("capture", "broadcast", "monitor")}

        self._cmd: list = []              # worker commands (append/pop, GIL-atomic)
        self._voice_seq = 0
        b = self.block
        self._in_blk = np.zeros(b, dtype=np.float32)
        self._silence = np.zeros(b, dtype=np.float32)
        # crossfade mixer scratch (worker-owned, allocated once)
        self._lin = np.linspace(0.0, 1.0, b, dtype=np.float32)
        self._g = np.zeros(b, dtype=np.float32)
        self._tmp = np.zeros(b, dtype=np.float32)
        self._acc = np.zeros(b, dtype=np.float32)
        self._cur_g = 1.0
        self._cur_rate = 0.0
        self._fading: list[list] = []     # [pid|None, gain, rate_per_sample]

        self.cpu_ema_ms = 0.0
        self.corrections_log: list[float] = []
        self._last_idle_gc = time.monotonic()
        self._started_at = time.monotonic()
        self._last_underruns = (0, 0)
        self.status = "setup_required"
        self.hard_errors: list[str] = []
        self.content_rev = 1
        self.events: list[dict] = getattr(self, "events", [])   # session log (kept across restarts)

    # ---------------------------------------------------------------- start

    def start(self):
        self.running = True
        self._started_at = time.monotonic()
        for _ in range(self.ring_target):  # prime outputs: no startup underruns
            self.b_ring.write(self._silence)
            self.m_ring.write(self._silence)
        self._open_all_streams()
        self._worker = threading.Thread(target=self._worker_loop, name="dsp",
                                        daemon=True)
        self._worker.start()
        self._control = threading.Thread(target=self._control_loop, name="ctl",
                                         daemon=True)
        self._control.start()
        gc.collect()
        gc.freeze()      # D26
        gc.disable()
        self._bump()
        log.info("engine started: block=%d safe_mode=%s exclusive=%s status=%s",
                 self.block, self.settings["safe_mode"],
                 bool(self.settings.get("exclusive")), self.status)

    def stop(self):
        self.running = False
        for attr in ("_control", "_worker"):
            t = getattr(self, attr, None)
            if t is not None and t.is_alive():
                t.join(timeout=2.0)
        self.streams.close_all()
        self.music.stop()
        gc.enable()

    def restart(self):
        """Full restart (block size / safe mode / devices / recovery)."""
        with self._lock:
            log.info("engine restart requested")
            self.stop()
            active = self.active_id
            time.sleep(0.4)  # let WASAPI release the endpoints fully
            try:
                import sounddevice as sd
                sd._terminate()
                sd._initialize()
            except Exception as e:
                log.warning("PortAudio re-init failed: %s", e)
            self.settings = storage.read_settings(paths.SETTINGS_JSON)
            self._init_runtime()
            self.start()
            if active and active in self.chains:
                self.activate_preset(active, fade=0)

    def _open_all_streams(self):
        if os.environ.get("HELLRIDER_NO_AUDIO"):
            log.warning("HELLRIDER_NO_AUDIO set: running without audio devices")
            return
        for role in ("capture", "broadcast", "monitor"):
            self._try_open(role, log_missing=True)
        self._recompute_status()
        if self.music.wanted():
            self.music.start()

    def _try_open(self, role: str, log_missing=False) -> bool:
        cfg = self.settings["devices"].get(role)
        dev = resolve(role, cfg)
        st = self.dev_state[role]
        if dev is None:
            st.update(name=cfg, state="missing")
            if log_missing:
                log.warning("%s device not found (configured=%r) — setup required",
                            role, cfg)
            return False
        try:
            self.streams.open_role(role, dev)
            st.update(name=dev["name"], state="ok", attempts=0)
            return True
        except Exception as e:
            st.update(name=dev["name"], state="error")
            log.error("failed to open %s (%s): %s", role, dev["name"], e)
            return False

    def _recompute_status(self):
        states = [self.dev_state[r]["state"] for r in ("capture", "broadcast", "monitor")]
        if any(s == "failed" for s in states):
            self.status = "error"
        elif all(s == "ok" for s in states):
            self.status = "running"
        elif any(s == "reconnecting" for s in states):
            self.status = "reconnecting"
        else:
            self.status = "setup_required"

    # ---------------------------------------------------------------- worker

    def _run_chain(self, pid: str | None, inblk: np.ndarray) -> np.ndarray | None:
        """Process one source. None = dry. Returns None if the chain crashed
        (it has been dropped and the user told — D19)."""
        if pid is None:
            return inblk
        chain = self.chains.get(pid)
        if chain is None:
            return None
        try:
            return chain.process(inblk)
        except Exception:
            log.error("DSP chain %r raised — dropping it:\n%s", pid, traceback.format_exc())
            self.notify({"type": "error",
                         "message": f"Voice '{pid}' crashed and was switched off. "
                                    f"You are on dry voice."})
            return None

    def _mix_in(self, src: np.ndarray, g0: float, g1: float) -> None:
        """acc += src * sin(ramp(g0→g1) * π/2)   (equal-power curve)"""
        g = self._g
        np.multiply(self._lin, (g1 - g0), out=g)
        g += g0
        g *= math.pi / 2.0
        np.sin(g, out=g)
        np.multiply(src, g, out=self._tmp)
        self._acc += self._tmp

    def _worker_loop(self):
        inblk = self._in_blk
        b = self.block
        while self.running:
            while self._cmd:
                try:
                    self._handle_cmd(self._cmd.pop(0))
                except Exception:
                    log.error("command failed:\n%s", traceback.format_exc())

            if self.streams.input is None:
                # no microphone: still run the block so fades/switches settle
                time.sleep(b / SR)
                self._process_block(self._silence)
                continue

            if self.in_ring.fill == 0:
                time.sleep(0.0008)
                continue
            self.in_ring.read_into(inblk)
            self._process_block(inblk)

    def _process_block(self, inblk: np.ndarray) -> None:
        """One block: run current + fading sources, mix, route to the rings."""
        b = self.block
        t0 = time.perf_counter()
        if self._rec_until:
            if time.monotonic() < self._rec_until:
                self._rec_chunks.append(inblk.copy())       # raw mic, pre-gate
            else:
                self._finish_record()
        inblk = self.gate.process(inblk)
        if self._gate_learn_until:
            if time.monotonic() < self._gate_learn_until:
                self._gate_learn_max = max(self._gate_learn_max, self.gate.level_db)
            else:
                self._finish_gate_learn()
        cur = self._run_chain(self.active_id, inblk)
        if cur is None:                     # chain crashed / vanished
            self.active_id = None
            self._cur_g = 1.0
            self._bump()
            cur = inblk

        if not self._fading and self._cur_g >= 1.0:
            out = cur
        else:
            self._acc[:] = 0.0
            g1 = min(1.0, self._cur_g + self._cur_rate * b)
            self._mix_in(cur, self._cur_g, g1)
            self._cur_g = g1
            keep = []
            for f in self._fading:
                src = self._run_chain(f[0], inblk)
                if src is None:
                    continue
                g1f = max(0.0, f[1] - f[2] * b)
                self._mix_in(src, f[1], g1f)
                f[1] = g1f
                if g1f > 0.0:
                    keep.append(f)
            self._fading = keep
            out = self._acc
        dt = (time.perf_counter() - t0) * 1000.0
        self.cpu_ema_ms += 0.05 * (dt - self.cpu_ema_ms)

        is_dry = self.active_id is None and not self._fading and self._cur_g >= 1.0
        if is_dry:                                   # bypass: zero added latency
            self.b_ring.write(inblk)
            self.m_ring.write(inblk if self.preview_on else self._silence)
        elif self.preview_on and self.preview_mode == "private":
            self.b_ring.write(inblk)                 # table hears dry (D49)
            self.m_ring.write(out)
        else:
            self.b_ring.write(out)
            self.m_ring.write(out if self.preview_on else self._silence)

    def _switch(self, new_id: str | None, fade_ms: int) -> None:
        """Worker-side: make new_id current, fading the old one out."""
        if new_id == self.active_id:
            return
        n = max(0.0, float(fade_ms)) * SR / 1000.0
        old_id, old_g = self.active_id, self._cur_g

        # the incoming voice may still be fading OUT from a moment ago
        start_g = 0.0
        for f in list(self._fading):
            if f[0] == new_id:
                start_g = max(start_g, f[1])
                self._fading.remove(f)
        if new_id is not None and start_g <= 0.0:
            chain = self.chains.get(new_id)
            if chain is not None:
                chain.reset()                    # D39: no tails between characters

        if n < 1.0:
            self._fading = []
            self._cur_g = 1.0
            self._cur_rate = 0.0
        else:
            rate = 1.0 / n
            if old_g > 0.0005:
                merged = False
                for f in self._fading:
                    if f[0] == old_id:
                        f[1] = max(f[1], old_g)
                        f[2] = max(f[2], rate)
                        merged = True
                if not merged:
                    self._fading.append([old_id, old_g, rate])
            for f in self._fading:               # nothing lingers past this fade
                f[2] = max(f[2], rate)
            while len(self._fading) > MAX_FADING:
                self._fading.pop(0)
            self._cur_g = start_g
            self._cur_rate = rate
        self.active_id = new_id

    def _handle_cmd(self, cmd):
        op = cmd[0]
        if op == "switch":
            self._switch(cmd[1], cmd[2])
            # the control side already bumped when it QUEUED the switch; a
            # state push in between shows the old voice, so bump again now
            # that active_id really changed (seen as a flaky UI test)
            self._bump()
        elif op == "replace_chain":
            _, pid, chain = cmd
            self.chains[pid] = chain
            if self.active_id == pid or any(f[0] == pid for f in self._fading):
                chain.reset()
        elif op == "remove_chain":
            pid = cmd[1]
            if self.active_id == pid:
                self.active_id = None
                self._cur_g = 1.0
            self._fading = [f for f in self._fading if f[0] != pid]
            self.chains.pop(pid, None)

    # ---------------------------------------------------------------- control loop

    def _control_loop(self):
        last_drift = 0.0
        while self.running:
            time.sleep(0.5)
            if not self.running:
                break
            now = time.monotonic()
            if now - last_drift >= 2.0:
                last_drift = now
                self._drift_tick()
                self._watchdog_tick()
                ub, um = self.b_ring.underruns, self.m_ring.underruns
                lb, lm = self._last_underruns
                if ub > lb or um > lm:
                    log.warning("underruns: broadcast +%d (total %d), "
                                "monitor +%d (total %d)", ub - lb, ub, um - lm, um)
                    self._last_underruns = (ub, um)
                    burst = (ub - lb) + (um - lm)
                    if (burst >= 10 and now - self._started_at > 10.0
                            and now - getattr(self, "_last_underrun_toast", 0.0) > 30.0):
                        self._last_underrun_toast = now
                        self.notify({"type": "warning",
                                     "message": f"Audio dropouts: {burst} underruns in 2 s. "
                                                f"If it keeps happening, try Balanced or Safe "
                                                f"in Settings → Latency."})
                self._purge_trash(now)
                if getattr(self, "_recent_dirty", False):
                    self._recent_dirty = False
                    try:
                        self.presets.save()
                    except Exception as e:
                        log.warning("could not save recent voices: %s", e)
            # Garbage collection is manual (D26). A FULL collection now takes
            # >10 ms with the bot/WebView2/YT client loaded - long enough for
            # both output callbacks to miss a period, which showed up as pairs
            # of drift corrections every 30 s. Young generations only, often;
            # the full sweep rarely, and never while the bot streams.
            if now - self._last_idle_gc > 10.0:
                self._last_idle_gc = now
                gc.collect(1)
            if (now - getattr(self, "_last_full_gc", self._started_at) > 900.0
                    and self.active_id is None and not self._state_pool().playing()
                    and not self.music.stereo_on):
                self._last_full_gc = now
                gc.collect()

    def _drift_tick(self):
        if time.monotonic() - self._started_at < 10.0:
            return
        for ring in (self.b_ring, self.m_ring, self.in_ring):
            fill = ring.fill_ema
            if fill > self.ring_target + self._win_hi:
                ring.request_drop()
                self.corrections_log.append(time.monotonic())
                log.info("drift: drop requested on %s ring (fill %.1f)", ring.name, fill)
            elif fill < self.ring_target - self._win_lo and ring is not self.in_ring:
                if self.streams.alive("broadcast" if ring is self.b_ring else "monitor"):
                    ring.request_dup()
                    self.corrections_log.append(time.monotonic())
                    log.info("drift: dup requested on %s ring (fill %.1f)", ring.name, fill)
        cutoff = time.monotonic() - 60.0
        self.corrections_log = [t for t in self.corrections_log if t > cutoff]
        # Each correction is a 5 ms skip nobody hears; only a real storm is
        # worth a toast, at most once per 10 min, and only if the user wants
        # them (settings.notify_corrections).
        n = len(self.corrections_log)
        if (n > 30 and self.settings.get("notify_corrections", True)
                and time.monotonic() - getattr(self, "_last_drift_toast", 0.0) > 600.0):
            self._last_drift_toast = time.monotonic()
            self.notify({"type": "warning",
                         "message": f"{n} clock corrections in the last minute (5 ms skips). "
                                    f"Usually harmless; if you hear crackle, try a larger "
                                    f"block size. You can silence this in Settings → System."})

    def _watchdog_tick(self):
        changed = False
        for role in ("capture", "broadcast", "monitor"):
            st = self.dev_state[role]
            if st["state"] == "ok" and not self.streams.alive(role):
                log.warning("%s stream died (device lost?) — reconnecting", role)
                self.streams.close_role(role)
                st.update(state="reconnecting", attempts=0)
                changed = True
                self.notify({"type": "error", "message": {
                    "capture": "Microphone lost - Discord hears nothing. Reconnecting...",
                    "broadcast": "VB-Cable lost - Discord hears nothing. Reconnecting...",
                    "monitor": "Headphones device lost - reconnecting...",
                }[role]})
            if os.environ.get("HELLRIDER_NO_AUDIO"):
                continue
            if st["state"] in ("reconnecting", "error", "missing"):
                if st["state"] in ("reconnecting", "error"):
                    st["attempts"] += 1
                    if st["attempts"] > RECONNECT_ATTEMPTS:
                        st["state"] = "failed"      # D20: hard error after 60 s
                        msg = (f"{role} device did not come back after 60 s. "
                               f"Fix the device, then Restart engine.")
                        self.hard_errors.append(msg)
                        log.error(msg)
                        self.notify({"type": "error", "message": msg})
                        changed = True
                        continue
                if self._try_open(role):
                    log.info("%s device connected", role)
                    changed = True
                    if st["attempts"] > 0:      # it was lost, now back
                        self.notify({"type": "info", "message": {
                            "capture": "Microphone is back.",
                            "broadcast": "VB-Cable is back - Discord hears you again.",
                            "monitor": "Headphones device is back.",
                        }[role]})
        if changed:
            self._recompute_status()
            self._bump()
        m = self.music
        if (m.wanted() and not os.environ.get("HELLRIDER_NO_AUDIO")
                and m.state in ("running", "missing", "error") and not m.alive()):
            if m.state == "running":
                log.warning("music tap stopped delivering — reopening")
            if time.monotonic() - getattr(self, "_music_retry", 0.0) > 5.0:
                self._music_retry = time.monotonic()
                if m.start():
                    self._bump()

    def _purge_trash(self, now: float):
        for token, entry in list(self.trash.items()):
            if entry["expires"] < now:
                self.trash.pop(token, None)
                if entry["kind"] == "sound":
                    self.library.purge(entry["snap"])

    # ---------------------------------------------------------------- controls
    # All idempotent (D51).

    def _bump(self):
        self.state_version += 1

    def bump_content(self):
        """Preset/sound/scene content changed: clients refetch lists (D50)."""
        self.content_rev += 1
        self._bump()

    def _resolve_fade(self, incoming: str | None, explicit=None) -> int:
        if explicit is not None:
            return int(max(0, min(MAX_FADE_MS, int(explicit))))
        if self.morph_on:
            return int(self.settings.get("morph_ms", 1000))
        pid = incoming if incoming is not None else self.active_id
        per_voice = self.presets.fades.get(pid) if pid else None
        if per_voice is not None:
            return int(per_voice)
        return int(self.settings.get("crossfade_ms", 15))

    def activate_preset(self, pid: str, fade=None) -> bool:
        if pid not in self.chains:
            return False
        if self.active_id == pid:
            return True  # no-op, not a reset (D51)
        ms = self._resolve_fade(pid, fade)
        self._cmd.append(("switch", pid, ms))
        self.presets.touch_recent(pid)
        self._recent_dirty = True         # saved by the control loop, not here
        self._bump()
        eff = self.presets.effective(pid) or {}
        self._event("voice", eff.get("name", pid), f"fade {ms} ms" if ms else "")
        log.info("preset activated: %s (fade %d ms)", pid, ms)
        return True

    def deactivate_preset(self, pid: str | None = None, fade=None) -> None:
        if pid is not None and self.active_id != pid:
            return
        if self.active_id is not None:
            ms = self._resolve_fade(None, fade)
            log.info("dry (was %s, fade %d ms)", self.active_id, ms)
            self._cmd.append(("switch", None, ms))
            self._event("voice", "No filter")
        self._bump()

    def bypass(self, fade=None) -> None:
        self.deactivate_preset(fade=fade)

    def set_morph(self, on: bool) -> None:
        if self.morph_on != bool(on):
            self.morph_on = bool(on)
            self._event("morph", "MORPH on" if on else "MORPH off")
            self._bump()

    def set_preview(self, on: bool) -> None:
        if self.preview_on != bool(on):
            self.preview_on = bool(on)
            self._bump()

    def set_preview_mode(self, mode: str) -> None:
        if mode in ("private", "live") and mode != self.preview_mode:
            self.preview_mode = mode
            self._bump()

    def _live_pools(self) -> list:
        pools = []
        if self.streams.broadcast is not None:
            pools.append(self.pool_b)
        if self.streams.monitor is not None:
            pools.append(self.pool_m)
        return pools

    def _state_pool(self):
        return self.pool_b if self.streams.broadcast is not None else self.pool_m

    def play_sound(self, sid: str, start_s: float = 0.0) -> int | None:
        meta = self.library.meta.get(sid)
        arr = self.library.arrays.get(sid)
        if meta is None or arr is None:
            return None
        pools = self._live_pools()
        if not pools:
            self.notify({"type": "warning",
                         "message": "No output device is running — sound not played."})
            return None
        if meta["retrigger"] == "restart":
            for p in pools:
                p.stop_sound(sid)
        self._voice_seq += 1
        vid = self._voice_seq
        g = db_to_lin(float(meta["gain_db"]))
        loop = bool(meta.get("loop"))
        start = int(max(0.0, float(start_s or 0.0)) * SR)
        for p in pools:                      # D43: both destinations when up
            p.trigger(sid, arr, g, vid, loop=loop, start=start)
        self._bump()
        self._event("sound", meta["name"], f"from {start_s:.1f} s" if start else ("loop" if loop else ""))
        return vid

    def _fade_of_sound(self, sid: str, fade_ms=None) -> float | None:
        """Seconds for a stop: explicit request, else the clip's own setting."""
        if fade_ms is not None:
            return max(0.0, float(fade_ms)) / 1000.0
        meta = self.library.meta.get(sid)
        ms = int(meta.get("fade_out_ms") or 0) if meta else 0
        return ms / 1000.0 if ms > 0 else None

    def stop_sound(self, sid: str, fade_ms=None) -> None:
        f = self._fade_of_sound(sid, fade_ms)
        self.pool_b.stop_sound(sid, f)
        self.pool_m.stop_sound(sid, f)
        self._bump()

    def set_voice(self, vid: int, gain_db=None, loop=None) -> None:
        """Live changes to one playing sound (the now-playing dock)."""
        for p in (self.pool_b, self.pool_m):
            if gain_db is not None:
                p.set_voice_gain(vid, db_to_lin(float(np.clip(float(gain_db), -24.0, 12.0))))
            if loop is not None:
                p.set_voice_loop(vid, bool(loop))

    def stop_voice(self, vid: int, fade_ms=None) -> None:
        """Stop one playing copy: explicit fade, else the clip's own fade-out."""
        sid = self.pool_b.sound_of(vid) or self.pool_m.sound_of(vid)
        f = self._fade_of_sound(sid, fade_ms) if sid else (
            max(0.0, float(fade_ms)) / 1000.0 if fade_ms is not None else None)
        self.pool_b.stop_voice(vid, f)
        self.pool_m.stop_voice(vid, f)
        self._bump()

    def stop_all_sounds(self) -> None:  # D45
        self.pool_b.stop_all()
        self.pool_m.stop_all()
        self._event("stop", "STOP ALL")
        self._bump()

    def trigger_scene(self, sid: str) -> bool:
        sc = self.scenes.get(sid)
        if sc is None:
            return False
        if sc["preset"] and sc["preset"] in self.chains:
            self.activate_preset(sc["preset"], fade=sc["fade_ms"])
        elif sc["preset"] is None:
            self.bypass(fade=sc["fade_ms"])
        for snd in sc["sounds"]:
            self.play_sound(snd)
        if sc.get("playlist") and self.ytm is not None:
            def start(pid=sc["playlist"]):          # not here: it can wait for a player that still starts
                err = self.ytm.play(playlist_id=pid)
                if err:
                    self.notify({"type": "warning", "message": f"Scene music: {err}"})
            threading.Thread(target=start, name="scene-music", daemon=True).start()
        self._event("scene", sc.get("name", sid))
        log.info("scene: %s", sid)
        return True

    def test_tone(self) -> None:
        if self.streams.broadcast is None:
            self.notify({"type": "warning",
                         "message": "No broadcast device — install/select VB-Cable "
                                    "first (Settings → Audio devices)."})
            return
        arr = self.library.arrays[TEST_TONE_ID]
        self._voice_seq += 1
        self.pool_b.trigger(TEST_TONE_ID, arr, 1.0, self._voice_seq)
        log.info("test tone -> broadcast")

    # ---------------------------------------------------------------- session log

    def _event(self, kind: str, label: str, detail: str = "") -> None:
        """What fired when — for "which voice did I use for the innkeeper?"
        Kept in memory (last 1000) and appended to logs/session.log."""
        ev = {"t": time.time(), "kind": kind, "label": label, "detail": detail}
        self.events.append(ev)
        del self.events[:-1000]
        try:
            with open(paths.LOGS / "session.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {kind:<6} {label}"
                        f"{('  ' + detail) if detail else ''}" + chr(10))
        except OSError:
            pass

    def session_events(self, n: int = 200) -> list[dict]:
        return self.events[-n:]

    # ---------------------------------------------------------------- test line / audition

    AUDITION_ID = "__audition__"

    def _load_sample(self):
        try:
            if paths.SAMPLE_WAV.exists():
                return decode_file(paths.SAMPLE_WAV)
        except Exception as e:
            log.warning("could not load the test line: %s", e)
        return None

    def record_sample(self, seconds: float = 3.0) -> bool:
        """Record `seconds` of the raw microphone as the user's test line."""
        if self.streams.input is None:
            return False
        self._rec_chunks = []
        self._rec_until = time.monotonic() + max(1.0, min(10.0, seconds))
        self._bump()
        return True

    def _finish_record(self) -> None:
        chunks, self._rec_chunks, self._rec_until = self._rec_chunks, [], 0.0
        if not chunks:
            return
        x = np.concatenate(chunks).astype(np.float32)
        peak = float(np.max(np.abs(x))) if len(x) else 0.0
        if peak > 1e-4:
            x *= min(8.0, 10 ** (-3 / 20) / peak)      # normalise to -3 dBFS, +18 dB max
        # trim leading/trailing silence a little, keep 100 ms of air
        thr = 10 ** (-45 / 20)
        idx = np.flatnonzero(np.abs(x) > thr)
        if len(idx):
            a = max(0, idx[0] - SR // 10); z = min(len(x), idx[-1] + SR // 10)
            x = x[a:z]
        self.sample = x
        try:
            import soundfile as sf
            sf.write(paths.SAMPLE_WAV, x, SR, subtype="PCM_16")
        except Exception as e:
            log.warning("could not save the test line: %s", e)
        log.info("test line recorded: %.1f s, peak %.1f dBFS", len(x) / SR,
                 20 * math.log10(max(peak, 1e-6)))
        self._bump()
        self.notify({"type": "info",
                     "message": f"Test line recorded ({len(x) / SR:.1f} s). "
                                f"Use the headphone button on any voice to hear it."})

    def audition(self, pid: str | None) -> str | None:
        """Render the test line through `pid` (None = dry) and play it in the
        headphones only. Returns an error string, or None when started."""
        if self.sample is None or len(self.sample) < SR // 4:
            return "Record a test line first (Settings → Microphone)."
        if self.streams.monitor is None:
            return "Headphones device is not running."
        if pid is not None and pid not in self.chains:
            return "unknown preset"
        self.pool_m.stop_sound(self.AUDITION_ID)
        self._voice_seq += 1
        vid = self._voice_seq
        sample = self.sample

        def render():
            try:
                if pid is None:
                    out = sample
                else:
                    chain = build_chain(self.presets.effective(pid), SR, self.block)
                    chain.set_intensity(self.presets.intensity.get(pid, 1.0), snap=True)
                    b = self.block
                    n = (len(sample) + b - 1) // b
                    tail = ((2 * SR + b - 1) // b) * b                     # + 2 s tail, whole blocks
                    padded = np.zeros(n * b + tail, dtype=np.float32)
                    padded[:len(sample)] = sample
                    out = np.empty_like(padded)
                    for i in range(0, len(padded), b):
                        out[i:i + b] = chain.process(padded[i:i + b])
                    # drop the silent tail once the effect has died away
                    idx = np.flatnonzero(np.abs(out) > 10 ** (-60 / 20))
                    out = out[:min(len(out), (idx[-1] if len(idx) else len(sample)) + SR // 5)]
                    peak = float(np.max(np.abs(out))) if len(out) else 0.0
                    if peak > 0.985:
                        out = out * (0.985 / peak)
                # a ~voice-level gain so it sits like the live monitor does
                self.pool_m.trigger(self.AUDITION_ID, out.astype(np.float32),
                                    self.g_monitor_voice / max(self.g_monitor_sounds, 1e-3), vid)
            except Exception:
                log.error("audition failed:\n%s", traceback.format_exc())
                self.notify({"type": "error", "message": "Could not render the test line."})

        threading.Thread(target=render, name="audition", daemon=True).start()
        return None

    # ---------------------------------------------------------------- music

    def set_music(self, cfg: dict) -> dict:
        """Ducking applies live; device/monitor (re)open or close the tap."""
        before = self.music.cfg
        merged = {**before, **(cfg or {})}
        mon = (self.dev_state.get("monitor") or {}).get("name") or ""
        dev = str(merged.get("device") or "")
        if dev and mon and dev.lower() in mon.lower() and dev != before.get("device"):
            # the loopback would pick up Hellrider's own headphone mix (your voice, sounds)
            self.notify({"type": "error",
                         "message": f"The music tap cannot capture '{dev}': that is Hellrider's "
                                    f"own headphones channel ({mon}). Move Headphones to another "
                                    f"GoXLR channel in Settings → Audio, or pick a different "
                                    f"channel for the music."})
            merged["device"] = before["device"]
        self.music.configure(merged)
        self.settings["music"] = dict(self.music.cfg)
        now = self.music.cfg
        if self.ytm is not None:
            self.ytm.pin_volume = 100 if now["monitor"] else None
            if getattr(self.ytm, "player", None) is not None:
                self.ytm.player.set_home(now["device"])          # it plays where the bot listens
        if now["device"] != before["device"] or now["monitor"] != before["monitor"]:
            self.follow_music()
        self._bump()
        return self.settings["music"]

    def follow_music(self) -> None:
        """Open the music tap when something needs it (the bot in a channel, the
        headphones), close it when nothing does. Any thread; idempotent."""
        with self._music_follow:
            m = self.music
            if os.environ.get("HELLRIDER_NO_AUDIO"):
                m.state = "running" if m.wanted() else "off"
            elif m.wanted() and not m.alive():
                m.start()
            elif not m.wanted() and m.state != "off":
                m.stop()
                m.state = "off"
            self._bump()

    # ---------------------------------------------------------------- noise gate

    def set_gate(self, cfg: dict) -> dict:
        """Live update (no restart). Returns the cleaned settings."""
        merged = {**self.settings.get("gate", {}), **(cfg or {})}
        self.gate.configure(merged)
        self.settings["gate"] = dict(self.gate.cfg)
        self._bump()
        return self.settings["gate"]

    def gate_learn(self, seconds: float = 3.0) -> None:
        """Measure the room for `seconds` (be quiet!) and set the threshold
        a safe margin above the loudest thing heard."""
        self._gate_learn_max = -120.0
        self._gate_learn_until = time.monotonic() + max(1.0, min(10.0, seconds))
        self._bump()

    def _finish_gate_learn(self) -> None:
        noise = self._gate_learn_max
        self._gate_learn_until = 0.0
        thr = max(-80.0, min(-10.0, noise + 10.0))
        self.set_gate({"threshold_db": thr, "enabled": True})
        storage.write_settings(paths.SETTINGS_JSON, self.settings)
        log.info("gate learn: room noise %.1f dB -> threshold %.1f dB", noise, thr)
        self.notify({"type": "info",
                     "message": f"Room noise measured at {noise:.0f} dB - gate set to "
                                f"{thr:.0f} dB and switched on."})

    def set_gain(self, which: str, db: float) -> None:
        db = float(np.clip(db, -24.0, 12.0))
        self.settings["gains"][which] = db
        lin = db_to_lin(db)
        if which == "broadcast_voice":
            self.g_broadcast_voice = lin
        elif which == "broadcast_sounds":
            self.g_broadcast_sounds = lin
        elif which == "monitor_voice":
            self.g_monitor_voice = lin
        elif which == "monitor_sounds":
            self.g_monitor_sounds = lin
        self._bump()

    # ----------------------------------------------------- preset management

    def set_preset_param(self, pid: str, node_index: int, name: str, value):
        chain = self.chains.get(pid)
        if chain is None:
            raise KeyError(pid)
        chain.set_param(node_index, name, value)  # live, lock-free (D29)

    def set_intensity(self, pid: str, value: float) -> float:
        chain = self.chains.get(pid)
        if chain is None:
            raise KeyError(pid)
        v = self.presets.set_intensity(pid, value)
        chain.set_intensity(v)
        self._bump()
        return v

    def preset_listing(self) -> list[dict]:
        out = []
        for pdef in self.presets.listing():
            chain = self.chains.get(pdef["id"])
            d = dict(pdef)
            d["nodes"] = chain.describe() if chain else []
            d["has_spectral"] = bool(chain and chain.has_spectral())
            out.append(d)
        return out

    def save_preset(self, pid: str, name: str | None = None) -> None:
        chain = self.chains.get(pid)
        base = self.presets.effective(pid)
        if chain is None or base is None:
            raise KeyError(pid)
        pdef = {
            "id": pid,
            "name": name or base["name"],
            "group": base.get("group", "Custom"),
            "chain": self._chain_def(chain),
        }
        for k in ("color", "icon"):
            if k in base:
                pdef[k] = base[k]
        self.presets.store_edit(pid, pdef)
        self.bump_content()

    def _chain_def(self, chain) -> list[dict]:
        return [{"type": n.TYPE, "params": n.get_params()}
                for n in chain.nodes if n.TYPE != "limiter"]

    def save_preset_as(self, pid: str, name: str) -> dict:
        chain = self.chains.get(pid)
        base = self.presets.effective(pid)
        if chain is None or base is None:
            raise KeyError(pid)
        pdef = {"id": "", "name": name, "group": self.presets.group_of(pid),
                "chain": self._chain_def(chain)}
        new = self.presets.create_custom(pdef, name, after=pid)
        ch = build_chain(new, SR, self.block)
        ch.set_intensity(self.presets.intensity.get(new["id"], 1.0), snap=True)
        self.chains[new["id"]] = ch
        self.bump_content()
        return new

    def reset_preset(self, pid: str) -> bool:
        factory = self.presets.reset_builtin(pid)
        if factory is None:
            return False
        chain = build_chain(factory, SR, self.block)
        chain.set_intensity(self.presets.intensity.get(pid, 1.0), snap=True)
        self._cmd.append(("replace_chain", pid, chain))
        self.bump_content()
        return True

    def rename_preset(self, pid: str, name: str) -> None:
        base = self.presets.effective(pid)
        if base is None:
            raise KeyError(pid)
        pdef = dict(base)
        pdef["name"] = name
        self.presets.store_edit(pid, pdef)
        self.bump_content()

    def delete_preset(self, pid: str) -> str | None:
        snap = self.presets.delete_custom(pid)
        if snap is None:
            return None
        self.scenes.forget_preset(pid)
        chain = self.chains.get(pid)
        self._cmd.append(("remove_chain", pid))
        token = self._trash("preset", {"pid": pid, "snap": snap, "chain": chain},
                            snap["def"].get("name", pid))
        self.bump_content()
        return token

    def set_preset_favourite(self, pid: str, fav: bool) -> None:
        self.presets.set_favourite(pid, fav)
        self.bump_content()

    def set_preset_color(self, pid: str, color: str) -> bool:
        ok = self.presets.set_color(pid, color)
        if ok:
            self.bump_content()
        return ok

    def set_preset_icon(self, pid: str, icon: str) -> bool:
        ok = self.presets.set_icon(pid, icon)
        if ok:
            self.bump_content()
        return ok

    def set_preset_group(self, pid: str, group: str) -> bool:
        ok = self.presets.set_group(pid, group)
        if ok:
            self.bump_content()
        return ok

    def set_preset_fade(self, pid: str, ms) -> None:
        self.presets.set_fade(pid, ms)
        self.bump_content()

    def move_preset(self, pid: str, before=None, delta=0) -> bool:
        ok = self.presets.move(pid, before, delta)
        if ok:
            self.bump_content()
        return ok

    def rename_preset_group(self, group_id: str, name: str) -> bool:
        ok = self.presets.rename_group(group_id, name)
        if ok:
            log.info("voice group renamed: %r -> %r", group_id, name)
            self.bump_content()
        return ok

    # ----------------------------------------------------- sounds / scenes

    def delete_sound(self, sid: str) -> str | None:
        self.stop_sound(sid)
        snap = self.library.delete(sid)
        if snap is None:
            return None
        self.scenes.forget_sound(sid)
        token = self._trash("sound", {"snap": snap}, snap["meta"].get("name", sid))
        self.bump_content()
        return token

    def rename_sound_category(self, old: str, new: str) -> int:
        n = self.library.rename_category(old, new)
        if n:
            self.bump_content()
        return n

    def delete_scene(self, sid: str) -> str | None:
        snap = self.scenes.delete(sid)
        if snap is None:
            return None
        token = self._trash("scene", {"snap": snap}, snap["scene"].get("name", sid))
        self.bump_content()
        return token

    # ----------------------------------------------------- undo

    def _trash(self, kind: str, payload: dict, label: str) -> str:
        token = secrets.token_urlsafe(8)
        self.trash[token] = {"kind": kind, "label": label,
                             "expires": time.monotonic() + UNDO_SECONDS, **payload}
        return token

    def undo(self, token: str) -> str | None:
        entry = self.trash.pop(token, None)
        if entry is None:
            return None
        kind = entry["kind"]
        if kind == "preset":
            pid = entry["pid"]
            self.presets.restore_custom(pid, entry["snap"])
            chain = entry.get("chain")
            if chain is None:
                chain = build_chain(self.presets.effective(pid), SR, self.block)
            chain.set_intensity(self.presets.intensity.get(pid, 1.0), snap=True)
            self._cmd.append(("replace_chain", pid, chain))
        elif kind == "sound":
            self.library.restore(entry["snap"])
        elif kind == "scene":
            self.scenes.restore(entry["snap"])
        self.bump_content()
        log.info("undo: restored %s %r", kind, entry["label"])
        return entry["label"]

    # ---------------------------------------------------------------- state

    def latency(self) -> dict:
        """Estimated mic-to-output delay added by this app, in ms."""
        ms_per_block = 1000.0 * self.block / SR
        pa_in = self.streams.pa_latency_ms("capture")
        pa_b = self.streams.pa_latency_ms("broadcast")
        pa_m = self.streams.pa_latency_ms("monitor")
        in_ring = max(0.5, self.in_ring.fill_ema) * ms_per_block
        out_b = max(1.0, self.b_ring.fill_ema) * ms_per_block
        out_m = max(1.0, self.m_ring.fill_ema) * ms_per_block
        base = pa_in + in_ring + ms_per_block
        chain = self.chains.get(self.active_id) if self.active_id else None
        stft = 1000.0 * SPECTRAL_LATENCY / SR if (chain and chain.has_spectral()) else 0.0
        return {
            "dry": round(base + out_b + pa_b, 1),
            "voice": round(base + out_b + pa_b + stft, 1),
            "monitor": round(base + out_m + pa_m + stft, 1),
            "current": round(base + out_b + pa_b + stft, 1),
            "stft": round(stft, 1),
        }

    def public_settings(self) -> dict:
        """Settings as the UI may see them: secrets replaced by a marker."""
        out = dict(self.settings)
        for sec in ("music", "discord"):
            if isinstance(out.get(sec), dict) and out[sec].get("token"):
                out[sec] = {**out[sec], "token": "***"}
        if storage.lost(paths.SETTINGS_JSON, "discord", "token"):
            out["discord"] = {**out["discord"], "token_lost": True}
        return out

    def get_state(self) -> dict:
        return {
            "version": self.state_version,
            "content_rev": self.content_rev,
            "status": self.status,
            "bypass": self.active_id is None,
            "active_preset": self.active_id,
            "fading": bool(self._fading) or self._cur_g < 1.0,
            "morph": self.morph_on,
            "preview": {"on": self.preview_on, "mode": self.preview_mode},
            "devices": {r: {"name": s["name"], "state": s["state"],
                            "mode": self.streams.mode.get(r, "-")}
                        for r, s in self.dev_state.items()},
            "playing": self._state_pool().playing(),
            "recent": list(self.presets.recent),
            "settings": self.public_settings(),
            "recovered_files": storage.recovered_files,
            "latency": self.latency(),
            "gate_learning": bool(self._gate_learn_until),
            "music_tap": self.music.snapshot(),
            "goxlr": self.goxlr.snapshot() if self.goxlr else None,
            **{k: (fn() if callable(fn) else fn) for k, fn in self.state_extras.items()},
            "sample": {"recording": bool(self._rec_until),
                       "seconds": round(len(self.sample) / SR, 1) if self.sample is not None else 0},
            "diagnostics": self.diagnostics(),
        }

    def diagnostics(self) -> dict:
        return {
            "block": self.block,
            "underruns": {"broadcast": self.b_ring.underruns,
                          "monitor": self.m_ring.underruns,
                          "input": self.in_ring.overflows},
            "drift": {"drops": self.b_ring.drops + self.m_ring.drops + self.in_ring.drops,
                      "dups": self.b_ring.dups + self.m_ring.dups,
                      "last_minute": len(self.corrections_log)},
            "fill": {"broadcast": round(self.b_ring.fill_ema, 2),
                     "monitor": round(self.m_ring.fill_ema, 2),
                     "input": round(self.in_ring.fill_ema, 2)},
            "cpu_ms_per_block": round(self.cpu_ema_ms, 3),
            "cpu_budget_ms": round(1000.0 * self.block / SR, 2),
            "callback_errors": self.streams.cb_errors,
            "hard_errors": self.hard_errors[-5:],
        }

    def meters_frame(self) -> dict:
        return {
            "input": self.meter_in.snapshot(),
            "broadcast": self.meter_out.snapshot(),
            "gate": self.gate.snapshot(),
            "music": self.music.snapshot(),
            "voices": self._state_pool().playing(),
            "health": {"underruns": self.b_ring.underruns + self.m_ring.underruns,
                       "overflows": self.in_ring.overflows,
                       "corrections": len(self.corrections_log)},
        }
