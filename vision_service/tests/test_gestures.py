"""Synthetic landmark replay tests for scale-invariant gestures."""

from __future__ import annotations

from augma_vision.config import GestureConfig
from augma_vision.gestures import (
    INDEX_TIP,
    MIDDLE_MCP,
    THUMB_TIP,
    WRIST,
    GestureEvent,
    GestureRecognizer,
    extract_features,
)
from augma_vision.gestures.features import (
    INDEX_PIP,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_PIP,
    PINKY_TIP,
    RING_PIP,
    RING_TIP,
)


def _make_landmarks(
    *,
    wrist: tuple[float, float] = (0.5, 0.6),
    palm_size: float = 0.2,
    pinch_ratio: float = 0.6,
    two_finger: bool = False,
    finger_gap_ratio: float = 0.20,
    ring_open: bool = False,
) -> list[tuple[float, float, float]]:
    wx, wy = wrist
    lms = [(wx, wy, 0.0) for _ in range(21)]
    lms[WRIST] = (wx, wy, 0.0)
    lms[MIDDLE_MCP] = (wx, wy - palm_size, 0.0)
    lms[THUMB_TIP] = (wx, wy - palm_size * 0.5, 0.0)
    lms[INDEX_TIP] = (wx + palm_size * pinch_ratio, wy - palm_size * 0.5, 0.0)

    if two_finger:
        # Index + middle extended straight up & close together
        lms[INDEX_PIP] = (wx - palm_size * 0.08, wy - palm_size * 0.9, 0.0)
        lms[INDEX_TIP] = (wx - palm_size * 0.5 * finger_gap_ratio, wy - palm_size * 1.45, 0.0)
        lms[MIDDLE_PIP] = (wx + palm_size * 0.08, wy - palm_size * 0.95, 0.0)
        lms[MIDDLE_TIP] = (wx + palm_size * 0.5 * finger_gap_ratio, wy - palm_size * 1.50, 0.0)
        # Ring + pinky curled close to wrist (unless ring_open=True)
        lms[RING_PIP] = (wx + palm_size * 0.25, wy - palm_size * 0.8, 0.0)
        lms[RING_TIP] = (
            (wx + palm_size * 0.25, wy - palm_size * 1.35, 0.0)
            if ring_open
            else (wx + palm_size * 0.22, wy - palm_size * 0.55, 0.0)
        )
        lms[PINKY_PIP] = (wx + palm_size * 0.4, wy - palm_size * 0.7, 0.0)
        lms[PINKY_TIP] = (wx + palm_size * 0.38, wy - palm_size * 0.5, 0.0)
    return lms


def test_pinch_ratio_is_scale_invariant() -> None:
    near = extract_features(_make_landmarks(palm_size=0.30, pinch_ratio=0.22))
    far = extract_features(_make_landmarks(palm_size=0.08, pinch_ratio=0.22))
    assert near is not None and far is not None
    assert abs(near.pinch_ratio - far.pinch_ratio) < 1e-6


def test_pinch_hysteresis_prevents_chatter() -> None:
    rec = GestureRecognizer(
        GestureConfig(pinch_engage_ratio=0.25, pinch_release_ratio=0.38, pinch_cooldown_ms=0.0)
    )
    t = 0.0
    dt = 0.016

    s1 = rec.update(extract_features(_make_landmarks(pinch_ratio=0.24)), t)
    assert s1.event is GestureEvent.PINCH_DOWN
    assert s1.pinch_active is True

    # Jitter inside the hysteresis deadband must NOT release the pinch
    for r in (0.30, 0.35, 0.27, 0.37):
        t += dt
        s = rec.update(extract_features(_make_landmarks(pinch_ratio=r)), t)
        assert s.event is GestureEvent.NONE
        assert s.pinch_active is True

    t += dt
    s_rel = rec.update(extract_features(_make_landmarks(pinch_ratio=0.40)), t)
    assert s_rel.event is GestureEvent.PINCH_UP
    assert s_rel.pinch_active is False


def test_pinch_hold_and_logout_dwell() -> None:
    rec = GestureRecognizer(
        GestureConfig(pinch_hold_ms=200.0, logout_dwell_ms=500.0, pinch_cooldown_ms=0.0)
    )
    feat = extract_features(_make_landmarks(pinch_ratio=0.20))

    assert rec.update(feat, 0.0).event is GestureEvent.PINCH_DOWN
    assert rec.update(feat, 0.15).hold_active is False

    hold_state = rec.update(feat, 0.25)
    assert hold_state.event is GestureEvent.PINCH_HOLD
    assert hold_state.hold_active is True
    assert 0.0 < hold_state.dwell_progress < 0.2

    logout_state = rec.update(feat, 0.75)
    assert logout_state.event is GestureEvent.LOGOUT_CONFIRM
    assert logout_state.dwell_progress == 1.0


def test_swipe_down_and_up_require_two_finger_pose() -> None:
    rec = GestureRecognizer(
        GestureConfig(
            swipe_down_velocity=1.6,
            swipe_up_velocity=1.5,
            swipe_horizontal_velocity=2.0,
            swipe_cooldown_ms=200.0,
            velocity_window_samples=4,
        )
    )

    # Full-hand vertical swipe (NOT two-finger) must NOT trigger SWIPE_DOWN
    events = [
        rec.update(
            extract_features(_make_landmarks(wrist=(0.5, 0.3 + i * 0.06), palm_size=0.15)),
            i * 0.02,
        ).event
        for i in range(4)
    ]
    assert GestureEvent.SWIPE_DOWN not in events

    # Two-finger swipe down DOES trigger SWIPE_DOWN
    events = [
        rec.update(
            extract_features(
                _make_landmarks(wrist=(0.5, 0.3 + i * 0.04), palm_size=0.15, two_finger=True)
            ),
            0.5 + i * 0.02,
        ).event
        for i in range(4)
    ]
    assert GestureEvent.SWIPE_DOWN in events

    # Two-finger swipe up DOES trigger SWIPE_UP
    events = [
        rec.update(
            extract_features(
                _make_landmarks(wrist=(0.5, 0.7 - i * 0.04), palm_size=0.15, two_finger=True)
            ),
            1.0 + i * 0.02,
        ).event
        for i in range(4)
    ]
    assert GestureEvent.SWIPE_UP in events

    # Spread fingers or ring finger open must NOT qualify as two-finger pose
    spread = extract_features(_make_landmarks(two_finger=True, finger_gap_ratio=0.75))
    three_up = extract_features(_make_landmarks(two_finger=True, ring_open=True))
    assert spread is not None and spread.two_finger_pose is False
    assert three_up is not None and three_up.two_finger_pose is False


def test_horizontal_swipes() -> None:
    rec = GestureRecognizer(
        GestureConfig(
            swipe_horizontal_velocity=2.0,
            swipe_cooldown_ms=200.0,
            velocity_window_samples=4,
        )
    )

    # Swipe right
    events = [
        rec.update(
            extract_features(_make_landmarks(wrist=(0.3 + i * 0.05, 0.5), palm_size=0.15)),
            i * 0.02,
        ).event
        for i in range(4)
    ]
    assert GestureEvent.SWIPE_RIGHT in events

    # Swipe left after cooldown
    events = [
        rec.update(
            extract_features(_make_landmarks(wrist=(0.7 - i * 0.05, 0.5), palm_size=0.15)),
            0.5 + i * 0.02,
        ).event
        for i in range(4)
    ]
    assert GestureEvent.SWIPE_LEFT in events


def test_hand_loss_emits_pinch_up_if_active() -> None:
    rec = GestureRecognizer()
    assert rec.update(extract_features(_make_landmarks(pinch_ratio=0.18)), 0.0).event is GestureEvent.PINCH_DOWN
    lost = rec.update(None, 0.05)
    assert lost.event is GestureEvent.PINCH_UP
    assert lost.pinch_active is False
