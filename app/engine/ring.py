"""Lock-free SPSC block ring buffer with consumer-side drift correction.

Concurrency contract (D25/D27):
  * Exactly one producer thread calls write(); exactly one consumer thread
    calls read_into(). Python ints are updated atomically under the GIL.
  * The control thread only *reads* fill statistics and *requests* corrections
    via one-shot flags. The consumer executes the correction at a block
    boundary, so ring indices are only ever mutated by their owner.

Correction policy (D27):
  * drop: remove the lowest-RMS block currently buffered.
  * dup:  emit one block twice, with a 64-sample equal-power crossfade
          splicing the repeat so there is no seam click.
"""

import numpy as np


class BlockRing:
    def __init__(self, name: str, block: int, capacity_blocks: int = 32):
        self.name = name
        self.block = block
        self.cap = capacity_blocks
        self.buf = np.zeros((self.cap, block), dtype=np.float32)
        self.r = 0  # consumer-owned
        self.w = 0  # producer-owned

        # statistics (plain ints/floats; written by owners, read anywhere)
        self.underruns = 0
        self.overflows = 0
        self.drops = 0
        self.dups = 0
        self.fill_ema = 0.0
        # ~1 s averaging time constant regardless of block size, so the
        # corrector sees the same smoothness at 256 as at 1024
        self._ema_alpha = block / 48000.0
        self._ema_started = False

        # one-shot correction requests (set by control thread, cleared by consumer)
        self._req_drop = False
        self._req_dup = False
        self._skip_abs = -1          # absolute read index to skip (drop)
        self._dup_buf = np.zeros(block, dtype=np.float32)
        self._dup_pending = False

        # 64-sample equal-power crossfade ramps
        t = np.linspace(0.0, np.pi / 2.0, 64, dtype=np.float32)
        self._fade_in = np.sin(t)
        self._fade_out = np.cos(t)

    # ---------------------------------------------------------------- producer

    def write(self, x: np.ndarray) -> bool:
        """Copy one block in. Returns False (and counts an overflow) if full."""
        if self.w - self.r >= self.cap:
            self.overflows += 1
            return False
        np.copyto(self.buf[self.w % self.cap], x)
        self.w += 1  # publish after the data is in place
        return True

    # ---------------------------------------------------------------- consumer

    def read_into(self, out: np.ndarray) -> bool:
        """Copy one block out. Fills with silence on underrun (D28)."""
        # A pending duplicate is served before touching the ring.
        if self._dup_pending:
            self._dup_pending = False
            np.copyto(out, self._dup_buf)
            self.dups += 1
            self._update_fill()
            return True

        if self._req_drop:
            self._req_drop = False
            self._plan_drop()
        if self._req_dup:
            self._req_dup = False
            if self.w - self.r >= 1:
                self._plan_dup()

        # Execute a planned skip when the read pointer reaches it.
        if self.r == self._skip_abs:
            self._skip_abs = -1
            if self.w - self.r >= 2:  # never skip into an underrun
                self.r += 1
                self.drops += 1

        if self.w - self.r <= 0:
            out[:] = 0.0
            self.underruns += 1
            self._update_fill()
            return False

        np.copyto(out, self.buf[self.r % self.cap])
        self.r += 1
        self._update_fill()
        return True

    def _plan_drop(self) -> None:
        fill = self.w - self.r
        if fill < 3:
            return
        # Lowest-RMS block among those currently buffered (D27). Uses energy;
        # monotonic with RMS and allocation-free via np.dot on views.
        best_abs, best_e = -1, np.inf
        r = self.r
        for i in range(fill):
            blk = self.buf[(r + i) % self.cap]
            e = float(np.dot(blk, blk))
            if e < best_e:
                best_e, best_abs = e, r + i
        self._skip_abs = best_abs

    def _plan_dup(self) -> None:
        """Duplicate the head block. The repeat's first 64 samples crossfade
        from the block's ending into its start, so both seams are continuous."""
        head = self.buf[self.r % self.cap]
        np.copyto(self._dup_buf, head)
        n = self.block
        self._dup_buf[:64] = head[n - 64:] * self._fade_out + head[:64] * self._fade_in
        self._dup_pending = True

    def _update_fill(self) -> None:
        fill = self.w - self.r
        if not self._ema_started:  # first read: start at truth, not at zero
            self._ema_started = True
            self.fill_ema = float(fill)
            return
        self.fill_ema += self._ema_alpha * (fill - self.fill_ema)

    # ---------------------------------------------------------------- control

    @property
    def fill(self) -> int:
        return self.w - self.r

    def request_drop(self) -> None:
        self._req_drop = True

    def request_dup(self) -> None:
        self._req_dup = True

    def clear(self) -> None:
        """Consumer-side reset (only call when streams are stopped)."""
        self.r = self.w
        self._dup_pending = False
        self._skip_abs = -1
        self._ema_started = False
