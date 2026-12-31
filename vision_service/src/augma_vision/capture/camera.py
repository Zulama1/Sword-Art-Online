"""Dedicated camera producer thread with an atomic latest-frame slot.

Avoids FIFO queue buildup by overwriting stale frames in place.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from augma_vision.config import CameraConfig


@dataclass(slots=True, frozen=True)
class FramePacket:
    """Immutable snapshot of the most recently captured camera frame."""

    frame_bgr: np.ndarray
    capture_ns: int
    frame_id: int


class CameraProducer:
    """Captures webcam frames on a background thread using CAP_DSHOW + MJPG."""

    def __init__(self, config: CameraConfig) -> None:
        self._config = config
        self._cap: cv2.VideoCapture | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._latest: FramePacket | None = None
        self._frame_id = 0
        self._last_read_id = -1

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        backend = cv2.CAP_DSHOW if self._config.use_dshow else cv2.CAP_ANY
        cap = cv2.VideoCapture(self._config.index, backend)
        if not cap.isOpened():
            cap.release()
            raise RuntimeError(
                f"Failed to open camera index {self._config.index} (dshow={self._config.use_dshow})"
            )

        if self._config.use_mjpg:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._config.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._config.height)
        cap.set(cv2.CAP_PROP_FPS, self._config.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, self._config.buffer_size)
        if self._config.auto_exposure is not None:
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, self._config.auto_exposure)
        if self._config.exposure is not None:
            cap.set(cv2.CAP_PROP_EXPOSURE, self._config.exposure)

        fourcc_int = int(cap.get(cv2.CAP_PROP_FOURCC))
        fourcc_str = "".join(chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4))
        print(
            f"[camera] negotiated {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x"
            f"{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))} "
            f"@ {cap.get(cv2.CAP_PROP_FPS):.1f}fps | "
            f"fourcc={fourcc_str!r} | "
            f"auto_exp={cap.get(cv2.CAP_PROP_AUTO_EXPOSURE)} | "
            f"exp={cap.get(cv2.CAP_PROP_EXPOSURE)}",
            flush=True,
        )

        self._cap = cap
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="augma-camera", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        assert self._cap is not None
        while not self._stop_event.is_set():
            ok, frame = self._cap.read()
            capture_ns = time.perf_counter_ns()
            if not ok or frame is None:
                time.sleep(0.001)
                continue

            if self._config.mirror_x:
                frame = cv2.flip(frame, 1)

            self._frame_id += 1
            packet = FramePacket(
                frame_bgr=frame,
                capture_ns=capture_ns,
                frame_id=self._frame_id,
            )
            with self._lock:
                self._latest = packet

    def read_latest(self, *, only_new: bool = True) -> FramePacket | None:
        """Return the latest frame slot without blocking or queueing stale frames."""
        with self._lock:
            packet = self._latest
        if packet is None:
            return None
        if only_new and packet.frame_id == self._last_read_id:
            return None
        self._last_read_id = packet.frame_id
        return packet

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> CameraProducer:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()
