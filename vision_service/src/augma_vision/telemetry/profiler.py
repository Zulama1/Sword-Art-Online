"""High-resolution perf_counter_ns stage latency profiler."""

from __future__ import annotations

import statistics
import time
from collections import deque
from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class LatencySummary:
    fps: float
    infer_ms_avg: float
    infer_ms_p95: float
    total_ms_avg: float
    total_ms_p95: float


class LatencyProfiler:
    """Tracks rolling FPS, inference latency, and capture-to-emit latency."""

    def __init__(self, window_size: int = 120) -> None:
        self._infer_ms: deque[float] = deque(maxlen=window_size)
        self._total_ms: deque[float] = deque(maxlen=window_size)
        self._frame_times: deque[float] = deque(maxlen=window_size)

    def record(self, *, infer_latency_us: int, total_latency_ns: int) -> None:
        self._infer_ms.append(infer_latency_us / 1000.0)
        self._total_ms.append(max(0, total_latency_ns) / 1_000_000.0)
        self._frame_times.append(time.perf_counter())

    @staticmethod
    def _p95(values: deque[float]) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
        return ordered[idx]

    def summary(self) -> LatencySummary:
        fps = 0.0
        if len(self._frame_times) >= 2:
            span = self._frame_times[-1] - self._frame_times[0]
            if span > 1e-6:
                fps = (len(self._frame_times) - 1) / span

        infer_avg = statistics.fmean(self._infer_ms) if self._infer_ms else 0.0
        total_avg = statistics.fmean(self._total_ms) if self._total_ms else 0.0
        return LatencySummary(
            fps=fps,
            infer_ms_avg=infer_avg,
            infer_ms_p95=self._p95(self._infer_ms),
            total_ms_avg=total_avg,
            total_ms_p95=self._p95(self._total_ms),
        )
