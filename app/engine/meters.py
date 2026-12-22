"""Allocation-light level metering, updated from audio callbacks."""

import time

import numpy as np


class Meter:
    __slots__ = ("tmp", "rms", "peak", "clip_until")

    def __init__(self, block: int):
        self.tmp = np.zeros(block, dtype=np.float32)
        self.rms = 0.0
        self.peak = 0.0
        self.clip_until = 0.0

    def update(self, x: np.ndarray) -> None:
        n = len(x)
        if n != len(self.tmp):  # safety only; block size is fixed per run
            self.tmp = np.zeros(n, dtype=np.float32)
        e = float(np.dot(x, x))
        self.rms = (e / n) ** 0.5
        np.abs(x, out=self.tmp)
        p = float(np.max(self.tmp))
        self.peak = p
        if p >= 0.985:
            self.clip_until = time.monotonic() + 1.0

    def snapshot(self) -> dict:
        return {
            "rms": round(self.rms, 5),
            "peak": round(self.peak, 5),
            "clip": time.monotonic() < self.clip_until,
        }
