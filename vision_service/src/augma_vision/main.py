"""Entrypoint wiring camera producer -> MediaPipe LIVE_STREAM -> gesture FSM -> UDP."""

from __future__ import annotations

import argparse
import signal
import threading
import time
from pathlib import Path

from augma_vision.capture import CameraProducer
from augma_vision.config import AppConfig, load_config
from augma_vision.gestures import GestureRecognizer, extract_features
from augma_vision.telemetry import LatencyProfiler
from augma_vision.telemetry.debug_view import DebugView
from augma_vision.tracking import HandLandmarkerWorker, OneEuroFilter2D
from augma_vision.transport import (
    FLAG_HAND_PRESENT,
    FLAG_HOLD_ACTIVE,
    FLAG_PINCH_ACTIVE,
    FLAG_TRACKING_FRESH,
    UDPSender,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Augma HUD vision and gesture service")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/default.yaml"),
        help="Path to YAML configuration file",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Show optional OpenCV overlay with landmarks and latency stats",
    )
    return parser.parse_args(argv)


def run(config: AppConfig, *, debug: bool = False) -> None:
    running = True

    def _stop(_sig: int, _frame: object) -> None:
        nonlocal running
        running = False

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _stop)

    cursor_filter = OneEuroFilter2D(
        min_cutoff=config.filter.min_cutoff,
        beta=config.filter.beta,
        d_cutoff=config.filter.d_cutoff,
    )
    recognizer = GestureRecognizer(config.gestures)
    profiler = LatencyProfiler(window_size=config.telemetry.window_size)
    debug_view = DebugView() if debug else None

    last_log_s = time.perf_counter()
    last_cursor = (0.5, 0.5)
    latest_frame = None

    with (
        CameraProducer(config.camera) as camera,
        HandLandmarkerWorker(config.tracking) as landmarker,
        UDPSender(config.transport) as sender,
    ):
        print(
            f"[augma-vision] streaming UDP packets to {sender.target[0]}:{sender.target[1]} "
            f"(debug={debug})",
            flush=True,
        )
        while running:
            frame_pkt = camera.read_latest(only_new=True)
            if frame_pkt is not None:
                latest_frame = frame_pkt.frame_bgr
                landmarker.submit_frame(frame_pkt.frame_bgr, frame_pkt.capture_ns)

            result = landmarker.read_latest(only_new=True)
            if result is None:
                time.sleep(0.0005)
                continue

            ts_s = result.callback_ns / 1_000_000_000.0
            features = (
                extract_features(
                    result.landmarks,
                    min_palm_size=config.gestures.min_palm_size,
                    two_finger_gap_ratio=config.gestures.two_finger_gap_ratio,
                )
                if result.landmarks is not None
                else None
            )
            gesture = recognizer.update(features, ts_s)

            flags = FLAG_TRACKING_FRESH
            raw_x, raw_y = last_cursor
            pinch_ratio = 0.0
            palm_size = 0.0

            if features is not None:
                flags |= FLAG_HAND_PRESENT
                raw_x, raw_y = features.index_x, features.index_y
                cursor_x, cursor_y = cursor_filter.filter(raw_x, raw_y, ts_s)
                last_cursor = (cursor_x, cursor_y)
                pinch_ratio = features.pinch_ratio
                palm_size = features.palm_size
            else:
                cursor_filter.reset()
                cursor_x, cursor_y = last_cursor

            if gesture.pinch_active:
                flags |= FLAG_PINCH_ACTIVE
            if gesture.hold_active:
                flags |= FLAG_HOLD_ACTIVE

            emit_ns = sender.send(
                capture_ns=result.capture_ns,
                flags=flags,
                cursor_x=cursor_x,
                cursor_y=cursor_y,
                raw_x=raw_x,
                raw_y=raw_y,
                pinch_ratio=pinch_ratio,
                palm_size=palm_size,
                dwell_progress=gesture.dwell_progress,
                wrist_vx=gesture.wrist_vx,
                wrist_vy=gesture.wrist_vy,
                event_code=int(gesture.event),
                handedness=result.handedness,
                infer_latency_us=result.infer_latency_us,
                index_angle_rad=features.index_angle_rad if features is not None else -1.5708,
            )

            profiler.record(
                infer_latency_us=result.infer_latency_us,
                total_latency_ns=emit_ns - result.capture_ns,
            )

            now_s = time.perf_counter()
            if (now_s - last_log_s) >= config.telemetry.log_interval_s:
                s = profiler.summary()
                print(
                    f"[telemetry] fps={s.fps:5.1f} | "
                    f"infer={s.infer_ms_avg:4.1f}ms (p95 {s.infer_ms_p95:4.1f}ms) | "
                    f"total={s.total_ms_avg:4.1f}ms (p95 {s.total_ms_p95:4.1f}ms)",
                    flush=True,
                )
                last_log_s = now_s

            if debug_view is not None and latest_frame is not None:
                if gesture.event.value != 0:
                    print(
                        f"[gesture] {gesture.event.name} | pinch={pinch_ratio:.2f} "
                        f"vx={gesture.wrist_vx:+.2f} vy={gesture.wrist_vy:+.2f}",
                        flush=True,
                    )
                keep_open = debug_view.render(
                    latest_frame,
                    result.landmarks,
                    (cursor_x, cursor_y),
                    pinch_ratio,
                    gesture,
                    profiler.summary(),
                )
                if not keep_open:
                    running = False

    if debug_view is not None:
        debug_view.close()


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    config_path = args.config if args.config.exists() else None
    config = load_config(config_path)
    run(config, debug=args.debug)


if __name__ == "__main__":
    main()
