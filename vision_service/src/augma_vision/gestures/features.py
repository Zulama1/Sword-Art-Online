"""Scale-invariant hand feature extraction from MediaPipe 21-landmark output."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

# Canonical MediaPipe Hand landmark indices
WRIST = 0
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_PIP = 6
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_PIP = 10
MIDDLE_TIP = 12
RING_PIP = 14
RING_TIP = 16
PINKY_PIP = 18
PINKY_TIP = 20


@dataclass(slots=True, frozen=True)
class HandFeatures:
    """Scale-invariant geometric features derived from a single hand frame."""

    palm_size: float
    pinch_ratio: float
    index_x: float
    index_y: float
    wrist_x: float
    wrist_y: float
    two_finger_pose: bool = False
    two_finger_x: float = 0.0
    two_finger_y: float = 0.0
    index_angle_rad: float = -math.pi * 0.5


def _dist2d(a: Sequence[float], b: Sequence[float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _is_finger_extended(
    wrist: Sequence[float],
    pip: Sequence[float],
    tip: Sequence[float],
    ratio: float = 1.12,
) -> bool:
    return _dist2d(wrist, tip) > _dist2d(wrist, pip) * ratio


def _is_finger_closed(
    wrist: Sequence[float],
    pip: Sequence[float],
    tip: Sequence[float],
    ratio: float = 1.10,
) -> bool:
    return _dist2d(wrist, tip) <= _dist2d(wrist, pip) * ratio


def extract_features(
    landmarks: Sequence[Sequence[float]],
    *,
    min_palm_size: float = 0.04,
    two_finger_gap_ratio: float = 0.45,
) -> HandFeatures | None:
    """Compute palm-normalized pinch ratio, anchor coords, and two-finger pose.

    Returns None when the landmark array is incomplete or the palm is too small
    to produce numerically stable ratios.
    """
    if len(landmarks) <= MIDDLE_MCP:
        return None

    wrist = landmarks[WRIST]
    middle_mcp = landmarks[MIDDLE_MCP]
    palm_size = _dist2d(wrist, middle_mcp)
    if palm_size < min_palm_size:
        return None

    thumb_tip = landmarks[THUMB_TIP]
    index_tip = landmarks[INDEX_TIP]
    pinch_dist = _dist2d(thumb_tip, index_tip)

    two_finger_pose = False
    two_finger_x = float(index_tip[0])
    two_finger_y = float(index_tip[1])
    index_mcp = landmarks[INDEX_MCP]
    index_angle_rad = math.atan2(
        float(index_tip[1]) - float(index_mcp[1]),
        float(index_tip[0]) - float(index_mcp[0]),
    )

    if len(landmarks) > PINKY_TIP:
        index_ext = _is_finger_extended(wrist, landmarks[INDEX_PIP], index_tip)
        middle_ext = _is_finger_extended(wrist, landmarks[MIDDLE_PIP], landmarks[MIDDLE_TIP])
        ring_closed = _is_finger_closed(wrist, landmarks[RING_PIP], landmarks[RING_TIP])
        pinky_closed = _is_finger_closed(wrist, landmarks[PINKY_PIP], landmarks[PINKY_TIP])
        gap_ratio = _dist2d(index_tip, landmarks[MIDDLE_TIP]) / palm_size
        two_finger_pose = (
            index_ext
            and middle_ext
            and ring_closed
            and pinky_closed
            and gap_ratio <= two_finger_gap_ratio
        )
        two_finger_x = 0.5 * (float(index_tip[0]) + float(landmarks[MIDDLE_TIP][0]))
        two_finger_y = 0.5 * (float(index_tip[1]) + float(landmarks[MIDDLE_TIP][1]))

    return HandFeatures(
        palm_size=palm_size,
        pinch_ratio=pinch_dist / palm_size,
        index_x=float(index_tip[0]),
        index_y=float(index_tip[1]),
        wrist_x=float(wrist[0]),
        wrist_y=float(wrist[1]),
        two_finger_pose=two_finger_pose,
        two_finger_x=two_finger_x,
        two_finger_y=two_finger_y,
        index_angle_rad=index_angle_rad,
    )
