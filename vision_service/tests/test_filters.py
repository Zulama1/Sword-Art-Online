"""Unit tests for the 1€ (One Euro) adaptive low-pass filter."""

from __future__ import annotations

import math

import pytest

from augma_vision.tracking.filters import OneEuroFilter, OneEuroFilter2D


def test_stationary_jitter_is_attenuated() -> None:
    filt = OneEuroFilter(min_cutoff=1.0, beta=0.05, d_cutoff=1.0)
    raw_samples = [0.5 + 0.02 * math.sin(i * 1.7) for i in range(120)]
    filtered = [filt.filter(v, i / 60.0) for i, v in enumerate(raw_samples)]

    raw_std = math.sqrt(sum((v - 0.5) ** 2 for v in raw_samples[20:]) / 100)
    filt_std = math.sqrt(sum((v - 0.5) ** 2 for v in filtered[20:]) / 100)
    assert filt_std < raw_std * 0.5


def test_fast_step_response_tracks_with_low_lag() -> None:
    filt = OneEuroFilter(min_cutoff=1.4, beta=0.08, d_cutoff=1.0)
    t = 0.0
    dt = 1.0 / 60.0
    for _ in range(20):
        filt.filter(0.1, t)
        t += dt

    out = 0.1
    for _ in range(6):  # 100 ms after step
        out = filt.filter(0.9, t)
        t += dt

    assert out > 0.65


def test_2d_filter_and_reset() -> None:
    f2d = OneEuroFilter2D()
    x1, y1 = f2d.filter(0.2, 0.3, 0.0)
    assert (x1, y1) == (0.2, 0.3)

    f2d.reset()
    x2, y2 = f2d.filter(0.8, 0.9, 1.0)
    assert (x2, y2) == (0.8, 0.9)


def test_invalid_parameters_raise() -> None:
    with pytest.raises(ValueError):
        OneEuroFilter(min_cutoff=0.0)
    with pytest.raises(ValueError):
        OneEuroFilter(beta=-0.1)
    with pytest.raises(ValueError):
        OneEuroFilter(d_cutoff=0.0)
