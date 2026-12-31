"""Scale-invariant Gesture Finite State Machine (FSM).

Uses Schmitt-trigger hysteresis for pinches, two-finger pose gating for
SWIPE_DOWN (open menu) and SWIPE_UP (close menu), and rolling palm-normalized
wrist velocity for horizontal equipment swipes.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import IntEnum

from augma_vision.config import GestureConfig
from augma_vision.gestures.features import HandFeatures


class GestureEvent(IntEnum):
    """Discrete edge events encoded into UDP packet `event_code` (uint16)."""

    NONE = 0
    SWIPE_DOWN = 1
    SWIPE_LEFT = 2
    SWIPE_RIGHT = 3
    PINCH_DOWN = 4
    PINCH_HOLD = 5
    PINCH_UP = 6
    LOGOUT_CONFIRM = 7
    SWIPE_UP = 8


@dataclass(slots=True, frozen=True)
class GestureState:
    """Per-frame gesture output emitted to the transport layer."""

    event: GestureEvent
    pinch_active: bool
    hold_active: bool
    dwell_progress: float
    wrist_vx: float
    wrist_vy: float
    two_finger_active: bool = False


class GestureRecognizer:
    """Maintains hysteresis pinch state, dwell progress, and swipe velocities."""

    def __init__(self, config: GestureConfig | None = None) -> None:
        self._cfg = config or GestureConfig()
        self._pinch_active = False
        self._pinch_start_s: float | None = None
        self._hold_emitted = False
        self._logout_emitted = False
        self._last_pinch_event_s = -1e9
        self._last_swipe_s = -1e9
        self._wrist_history: deque[tuple[float, float, float, float]] = deque(
            maxlen=self._cfg.velocity_window_samples
        )
        self._two_finger_history: deque[tuple[float, float, float, float]] = deque(
            maxlen=self._cfg.velocity_window_samples
        )

    def reset(self) -> None:
        self._pinch_active = False
        self._pinch_start_s = None
        self._hold_emitted = False
        self._logout_emitted = False
        self._wrist_history.clear()
        self._two_finger_history.clear()

    def _push_and_velocity(
        self,
        history: deque[tuple[float, float, float, float]],
        x: float,
        y: float,
        palm_size: float,
        timestamp_s: float,
    ) -> tuple[float, float]:
        if history and (timestamp_s - history[-1][0]) > 0.25:
            history.clear()
        history.append((timestamp_s, x, y, palm_size))
        if len(history) < 2:
            return 0.0, 0.0

        t0, x0, y0, p0 = history[0]
        dt = timestamp_s - t0
        if dt <= 1e-4:
            return 0.0, 0.0

        avg_palm = max(self._cfg.min_palm_size, 0.5 * (p0 + palm_size))
        vx = (x - x0) / (avg_palm * dt)
        vy = (y - y0) / (avg_palm * dt)
        return vx, vy

    def update(self, features: HandFeatures | None, timestamp_s: float) -> GestureState:
        """Advance the FSM using the latest extracted hand features."""
        if features is None:
            event = GestureEvent.PINCH_UP if self._pinch_active else GestureEvent.NONE
            self.reset()
            return GestureState(
                event=event,
                pinch_active=False,
                hold_active=False,
                dwell_progress=0.0,
                wrist_vx=0.0,
                wrist_vy=0.0,
                two_finger_active=False,
            )

        vx, vy = self._push_and_velocity(
            self._wrist_history,
            features.wrist_x,
            features.wrist_y,
            features.palm_size,
            timestamp_s,
        )

        # Track two-finger velocity ONLY while index+middle are extended together
        # and ring+pinky are closed.
        tf_vx, tf_vy = 0.0, 0.0
        if features.two_finger_pose:
            tf_vx, tf_vy = self._push_and_velocity(
                self._two_finger_history,
                features.two_finger_x,
                features.two_finger_y,
                features.palm_size,
                timestamp_s,
            )
        else:
            self._two_finger_history.clear()

        event = GestureEvent.NONE
        hold_active = False
        dwell_progress = 0.0

        pinch_cooldown_s = self._cfg.pinch_cooldown_ms / 1000.0
        swipe_cooldown_s = self._cfg.swipe_cooldown_ms / 1000.0
        hold_s = self._cfg.pinch_hold_ms / 1000.0
        dwell_s = self._cfg.logout_dwell_ms / 1000.0

        # 1. Schmitt-trigger pinch hysteresis (suppressed during explicit two-finger pose)
        if not self._pinch_active:
            if (
                not features.two_finger_pose
                and features.pinch_ratio <= self._cfg.pinch_engage_ratio
                and (timestamp_s - self._last_pinch_event_s) >= pinch_cooldown_s
            ):
                self._pinch_active = True
                self._pinch_start_s = timestamp_s
                self._hold_emitted = False
                self._logout_emitted = False
                self._last_pinch_event_s = timestamp_s
                event = GestureEvent.PINCH_DOWN
        else:
            if features.pinch_ratio >= self._cfg.pinch_release_ratio:
                self._pinch_active = False
                self._pinch_start_s = None
                self._hold_emitted = False
                self._logout_emitted = False
                self._last_pinch_event_s = timestamp_s
                event = GestureEvent.PINCH_UP
            elif self._pinch_start_s is not None:
                held_s = max(0.0, timestamp_s - self._pinch_start_s)
                if held_s >= hold_s:
                    hold_active = True
                    dwell_progress = min(1.0, (held_s - hold_s) / dwell_s)
                    if not self._hold_emitted:
                        self._hold_emitted = True
                        event = GestureEvent.PINCH_HOLD
                    elif dwell_progress >= 1.0 and not self._logout_emitted:
                        self._logout_emitted = True
                        event = GestureEvent.LOGOUT_CONFIRM

        # 2. Swipe detection (cooldown-gated, suppressed while pinching)
        if (
            event is GestureEvent.NONE
            and not self._pinch_active
            and (timestamp_s - self._last_swipe_s) >= swipe_cooldown_s
        ):
            dom = self._cfg.swipe_dominance_ratio

            # 2a. Vertical menu toggle requires TWO-FINGER pose (index+middle together)
            if features.two_finger_pose and len(self._two_finger_history) >= 3:
                abs_tf_vx = abs(tf_vx)
                abs_tf_vy = abs(tf_vy)
                if tf_vy >= self._cfg.swipe_down_velocity and abs_tf_vy >= dom * abs_tf_vx:
                    event = GestureEvent.SWIPE_DOWN
                    self._last_swipe_s = timestamp_s
                    self._two_finger_history.clear()
                    self._wrist_history.clear()
                elif tf_vy <= -self._cfg.swipe_up_velocity and abs_tf_vy >= dom * abs_tf_vx:
                    event = GestureEvent.SWIPE_UP
                    self._last_swipe_s = timestamp_s
                    self._two_finger_history.clear()
                    self._wrist_history.clear()

            # 2b. Horizontal equipment cycling uses wrist swipe
            if event is GestureEvent.NONE and len(self._wrist_history) >= 2:
                abs_vx = abs(vx)
                abs_vy = abs(vy)
                if abs_vx >= self._cfg.swipe_horizontal_velocity and abs_vx >= dom * abs_vy:
                    event = GestureEvent.SWIPE_RIGHT if vx > 0.0 else GestureEvent.SWIPE_LEFT
                    self._last_swipe_s = timestamp_s
                    self._wrist_history.clear()

        return GestureState(
            event=event,
            pinch_active=self._pinch_active,
            hold_active=hold_active,
            dwell_progress=dwell_progress,
            wrist_vx=tf_vx if features.two_finger_pose else vx,
            wrist_vy=tf_vy if features.two_finger_pose else vy,
            two_finger_active=features.two_finger_pose,
        )
