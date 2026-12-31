"""Pydantic configuration models and YAML loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class CameraConfig(BaseModel):
    index: int = 0
    width: int = Field(default=640, gt=0)
    height: int = Field(default=480, gt=0)
    fps: int = Field(default=60, gt=0)
    use_dshow: bool = True
    use_mjpg: bool = True
    buffer_size: int = Field(default=1, ge=1)
    mirror_x: bool = True
    auto_exposure: float | None = None
    exposure: float | None = None


class TrackingConfig(BaseModel):
    model_path: str = "models/hand_landmarker.task"
    num_hands: int = Field(default=1, ge=1, le=2)
    min_hand_detection_confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    min_hand_presence_confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    min_tracking_confidence: float = Field(default=0.6, ge=0.0, le=1.0)


class FilterConfig(BaseModel):
    min_cutoff: float = Field(default=1.4, gt=0.0)
    beta: float = Field(default=0.08, ge=0.0)
    d_cutoff: float = Field(default=1.0, gt=0.0)


class GestureConfig(BaseModel):
    pinch_engage_ratio: float = Field(default=0.25, gt=0.0)
    pinch_release_ratio: float = Field(default=0.38, gt=0.0)
    pinch_hold_ms: float = Field(default=350.0, ge=0.0)
    logout_dwell_ms: float = Field(default=1500.0, gt=0.0)
    swipe_down_velocity: float = Field(default=1.6, gt=0.0)
    swipe_up_velocity: float = Field(default=1.5, gt=0.0)
    swipe_horizontal_velocity: float = Field(default=1.5, gt=0.0)
    swipe_dominance_ratio: float = Field(default=1.25, gt=1.0)
    swipe_cooldown_ms: float = Field(default=350.0, ge=0.0)
    pinch_cooldown_ms: float = Field(default=120.0, ge=0.0)
    velocity_window_samples: int = Field(default=5, ge=2, le=30)
    min_palm_size: float = Field(default=0.04, gt=0.0)
    two_finger_gap_ratio: float = Field(default=0.45, gt=0.0)


class TransportConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=9000, ge=1, le=65535)


class TelemetryConfig(BaseModel):
    log_interval_s: float = Field(default=2.0, gt=0.0)
    window_size: int = Field(default=120, ge=10)


class AppConfig(BaseModel):
    camera: CameraConfig = Field(default_factory=CameraConfig)
    tracking: TrackingConfig = Field(default_factory=TrackingConfig)
    filter: FilterConfig = Field(default_factory=FilterConfig)
    gestures: GestureConfig = Field(default_factory=GestureConfig)
    transport: TransportConfig = Field(default_factory=TransportConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load and validate YAML config, falling back to defaults if path is omitted."""
    if path is None:
        return AppConfig()
    cfg_path = Path(path)
    raw: dict[str, Any] = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(raw)
