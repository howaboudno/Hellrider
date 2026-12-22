"""Offline preset renderer (D34): identical chain code, block-by-block.

    python tools/render.py --in samples/voice_dry.wav --preset goblin --out out.wav
    python tools/render.py --list
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import SR  # noqa: E402
from app.engine.presets import PresetStore, build_chain  # noqa: E402


def load_mono_48k(path: str) -> np.ndarray:
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    x = data.mean(axis=1)
    if sr != SR:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    return x


def render(x: np.ndarray, preset_id: str, block: int = 256) -> np.ndarray:
    store = PresetStore()
    pdef = store.effective(preset_id)
    if pdef is None:
        raise SystemExit(f"unknown preset {preset_id!r} — try --list")
    chain = build_chain(pdef, SR, block)
    chain.reset()
    n = (len(x) // block) * block
    y = np.zeros(n, dtype=np.float32)
    t0 = time.perf_counter()
    for i in range(0, n, block):
        y[i:i + block] = chain.process(x[i:i + block])
    dt = time.perf_counter() - t0
    print(f"rendered {preset_id}: {n / SR:.1f}s audio in {dt:.3f}s "
          f"({n / SR / dt:.1f}x realtime), peak {20 * np.log10(np.max(np.abs(y)) + 1e-9):.1f} dBFS")
    return y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", help="input wav/flac/ogg/mp3")
    ap.add_argument("--preset", help="preset id")
    ap.add_argument("--out", default="out.wav")
    ap.add_argument("--block", type=int, default=256)
    ap.add_argument("--list", action="store_true", help="list preset ids")
    args = ap.parse_args()

    if args.list:
        store = PresetStore()
        for pid in store.all_ids():
            print(f"{pid:14s} {store.effective(pid)['name']}")
        return

    if not args.inp or not args.preset:
        ap.error("--in and --preset are required (or use --list)")
    x = load_mono_48k(args.inp)
    y = render(x, args.preset, args.block)
    sf.write(args.out, y, SR, subtype="FLOAT")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
