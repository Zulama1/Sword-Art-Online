"""MediaPipe HandLandmarker wrapper running in LIVE_STREAM async mode."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from augma_vision.config import TrackingConfig


@dataclass(slots=True, frozen=True)
class TrackingResult:
    """Normalized hand landmarks produced by an async LIVE_STREAM callback."""

    landmarks: tuple[tuple[float, float, float], ...] | None
    handedness: int  # 0=unknown, 1=Left, 2=Right
    capture_ns: int
    callback_ns: int
    infer_latency_us: int
    result_id: int


class HandLandmarkerWorker:
    """Submits RGB frames to MediaPipe HandLandmarker in LIVE_STREAM mode."""

    def __init__(self, config: TrackingConfig) -> None:
        model_path = Path(config.model_path)
        if not model_path.is_file():
            raise FileNotFoundError(
                f"MediaPipe model not found at '{model_path}'. "
                "Download hand_landmarker.task as described in README.md."
            )

        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        self._mp = mp
        self._lock = threading.Lock()
        self._pending_capture_ns: deque[tuple[int, int]] = deque(maxlen=16)
        self._latest: TrackingResult | None = None
        self._result_id = 0
        self._last_read_id = -1
        self._last_timestamp_ms = -1

        base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.LIVE_STREAM,
            num_hands=config.num_hands,
            min_hand_detection_confidence=config.min_hand_detection_confidence,
            min_hand_presence_confidence=config.min_hand_presence_confidence,
            min_tracking_confidence=config.min_tracking_confidence,
            result_callback=self._on_result,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)

    def _on_result(
        self,
        result: object,
        _output_image: object,
        timestamp_ms: int,
    ) -> None:
        callback_ns = time.perf_counter_ns()
        capture_ns = callback_ns
        with self._lock:
            while self._pending_capture_ns:
                ts_ms, cap_ns = self._pending_capture_ns[0]
                if ts_ms < timestamp_ms:
                    self._pending_capture_ns.popleft()
                elif ts_ms == timestamp_ms:
                    _, capture_ns = self._pending_capture_ns.popleft()
                    break
                else:
                    break

        landmarks_list = getattr(result, "hand_landmarks", None) or []
        handedness_list = getattr(result, "handedness", None) or []

        landmarks: tuple[tuple[float, float, float], ...] | None = None
        handedness_code = 0

        if landmarks_list:
            first_hand = landmarks_list[0]
            landmarks = tuple((lm.x, lm.y, lm.z) for lm in first_hand)
            if handedness_list and handedness_list[0]:
                label = handedness_list[0][0].category_name.lower()
                if label == "left":
                    handedness_code = 1
                elif label == "right":
                    handedness_code = 2

        infer_latency_us = max(0, (callback_ns - capture_ns) // 1000)

        with self._lock:
            self._result_id += 1
            self._latest = TrackingResult(
                landmarks=landmarks,
                handedness=handedness_code,
                capture_ns=capture_ns,
                callback_ns=callback_ns,
                infer_latency_us=infer_latency_us,
                result_id=self._result_id,
            )

    def submit_frame(self, frame_bgr: np.ndarray, capture_ns: int) -> None:
        """Convert BGR frame to RGB and schedule async MediaPipe inference."""
        timestamp_ms = capture_ns // 1_000_000
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        with self._lock:
            self._pending_capture_ns.append((timestamp_ms, capture_ns))

        self._landmarker.detect_async(mp_image, timestamp_ms)

    def read_latest(self, *, only_new: bool = True) -> TrackingResult | None:
        with self._lock:
            result = self._latest
        if result is None:
            return None
        if only_new and result.result_id == self._last_read_id:
            return None
        self._last_read_id = result.result_id
        return result

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> HandLandmarkerWorker:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
