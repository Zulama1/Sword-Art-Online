"""Optional --debug OpenCV overlay for landmarks, FPS, and latency telemetry."""

from __future__ import annotations

from typing import Sequence

import cv2
import numpy as np

from augma_vision.gestures.recognizer import GestureEvent, GestureState
from augma_vision.telemetry.profiler import LatencySummary

_HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
)


class DebugView:
    """Lightweight OpenCV window rendered only when --debug is enabled."""

    WINDOW_NAME = "Augma Vision Debug"

    def __init__(self) -> None:
        self._last_event_text = "NONE"

    def render(
        self,
        frame_bgr: np.ndarray,
        landmarks: Sequence[Sequence[float]] | None,
        cursor_xy: tuple[float, float],
        pinch_ratio: float,
        gesture: GestureState,
        summary: LatencySummary,
    ) -> bool:
        """Draw telemetry overlay. Returns False if the user pressed Q or Esc."""
        canvas = frame_bgr.copy()
        h, w = canvas.shape[:2]

        if landmarks is not None and len(landmarks) >= 21:
            pts = [(int(lm[0] * w), int(lm[1] * h)) for lm in landmarks]
            for a, b in _HAND_CONNECTIONS:
                cv2.line(canvas, pts[a], pts[b], (255, 190, 60), 1, cv2.LINE_AA)
            for px, py in pts:
                cv2.circle(canvas, (px, py), 3, (255, 235, 120), -1, cv2.LINE_AA)

            cx = int(cursor_xy[0] * w)
            cy = int(cursor_xy[1] * h)
            color = (0, 220, 255) if not gesture.pinch_active else (80, 255, 120)
            cv2.circle(canvas, (cx, cy), 10, color, 2, cv2.LINE_AA)
            if gesture.dwell_progress > 0.0:
                end_angle = int(360 * gesture.dwell_progress)
                cv2.ellipse(
                    canvas, (cx, cy), (18, 18), -90, 0, end_angle, (60, 120, 255), 3, cv2.LINE_AA
                )

        if gesture.event is not GestureEvent.NONE:
            self._last_event_text = gesture.event.name

        hand_ok = landmarks is not None and len(landmarks) >= 21
        lines = (
            f"FPS: {summary.fps:5.1f}  Infer: {summary.infer_ms_avg:4.1f}ms (p95 {summary.infer_ms_p95:4.1f}ms)",
            f"Total: {summary.total_ms_avg:4.1f}ms (p95 {summary.total_ms_p95:4.1f}ms)  Hand: {'YES' if hand_ok else 'NO'}  2F: {'YES' if gesture.two_finger_active else 'NO'}",
            f"Pinch ratio: {pinch_ratio:4.2f}  Pinch: {gesture.pinch_active}  Dwell: {gesture.dwell_progress:4.2f}",
            f"Vel(pw/s) vx:{gesture.wrist_vx:+5.2f} vy:{gesture.wrist_vy:+5.2f}  Event: {self._last_event_text}",
        )
        y = 24
        for text in lines:
            cv2.putText(canvas, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
            y += 22

        cv2.imshow(self.WINDOW_NAME, canvas)
        key = cv2.waitKey(1) & 0xFF
        return key not in (ord("q"), 27)

    def close(self) -> None:
        cv2.destroyWindow(self.WINDOW_NAME)
