"""1€ (One Euro) adaptive low-pass filter for jitter-free, low-lag tracking.

Reference: Casiez, Roussel, Vogel (CHI 2012).
"""

from __future__ import annotations

import math


def _smoothing_factor(dt: float, cutoff: float) -> float:
    r = 2.0 * math.pi * cutoff * dt
    return r / (r + 1.0)


class _LowPassFilter:
    __slots__ = ("_y", "_initialized")

    def __init__(self) -> None:
        self._y = 0.0
        self._initialized = False

    @property
    def last_value(self) -> float:
        return self._y

    def reset(self) -> None:
        self._y = 0.0
        self._initialized = False

    def filter(self, value: float, alpha: float) -> float:
        if not self._initialized:
            self._y = value
            self._initialized = True
            return value
        self._y = alpha * value + (1.0 - alpha) * self._y
        return self._y


class OneEuroFilter:
    """Scalar 1€ Filter operating on monotonic timestamps in seconds."""

    __slots__ = ("min_cutoff", "beta", "d_cutoff", "_x", "_dx", "_last_t")

    def __init__(
        self,
        min_cutoff: float = 1.4,
        beta: float = 0.08,
        d_cutoff: float = 1.0,
    ) -> None:
        if min_cutoff <= 0.0:
            raise ValueError("min_cutoff must be > 0")
        if beta < 0.0:
            raise ValueError("beta must be >= 0")
        if d_cutoff <= 0.0:
            raise ValueError("d_cutoff must be > 0")

        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x = _LowPassFilter()
        self._dx = _LowPassFilter()
        self._last_t: float | None = None

    def reset(self) -> None:
        self._x.reset()
        self._dx.reset()
        self._last_t = None

    def filter(self, value: float, timestamp_s: float) -> float:
        if self._last_t is None:
            self._last_t = timestamp_s
            self._dx.filter(0.0, 1.0)
            return self._x.filter(value, 1.0)

        dt = timestamp_s - self._last_t
        if dt <= 0.0:
            return self._x.last_value
        self._last_t = timestamp_s

        dx = (value - self._x.last_value) / dt
        alpha_d = _smoothing_factor(dt, self.d_cutoff)
        edx = self._dx.filter(dx, alpha_d)

        cutoff = self.min_cutoff + self.beta * abs(edx)
        alpha = _smoothing_factor(dt, cutoff)
        return self._x.filter(value, alpha)


class OneEuroFilter2D:
    """Paired 1€ Filter for 2D normalized cursor coordinates."""

    __slots__ = ("_fx", "_fy")

    def __init__(
        self,
        min_cutoff: float = 1.4,
        beta: float = 0.08,
        d_cutoff: float = 1.0,
    ) -> None:
        self._fx = OneEuroFilter(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)
        self._fy = OneEuroFilter(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)

    def reset(self) -> None:
        self._fx.reset()
        self._fy.reset()

    def filter(self, x: float, y: float, timestamp_s: float) -> tuple[float, float]:
        return (
            self._fx.filter(x, timestamp_s),
            self._fy.filter(y, timestamp_s),
        )
