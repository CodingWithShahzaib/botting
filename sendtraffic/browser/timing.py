"""Jittered sleeps for browser pacing (authorized load testing)."""

from __future__ import annotations

import random
import time


def jittered_sleep(
    lo: float,
    hi: float,
    *,
    jitter_sec: float = 0.0,
) -> None:
    """Sleep a random duration in ``[lo, hi]`` plus optional uniform jitter ``[0, jitter_sec]``."""
    if hi < lo:
        lo, hi = hi, lo
    base = random.uniform(lo, hi)
    extra = random.uniform(0.0, max(0.0, jitter_sec))
    time.sleep(base + extra)
