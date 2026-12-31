"""Binary UDP packet layout and round-trip alignment tests."""

from __future__ import annotations

import pytest

from augma_vision.gestures import GestureEvent
from augma_vision.transport import (
    FLAG_HAND_PRESENT,
    FLAG_PINCH_ACTIVE,
    PACKET_MAGIC,
    PACKET_SIZE,
    PACKET_VERSION,
    pack_packet,
    unpack_packet,
)


def test_packet_size_matches_spec() -> None:
    assert PACKET_SIZE == 72


def test_round_trip_pack_unpack() -> None:
    flags = FLAG_HAND_PRESENT | FLAG_PINCH_ACTIVE
    raw = pack_packet(
        seq_id=42,
        capture_ns=1_000_000_123,
        emit_ns=1_000_005_456,
        flags=flags,
        cursor_x=0.33,
        cursor_y=0.67,
        raw_x=0.35,
        raw_y=0.65,
        pinch_ratio=0.21,
        palm_size=0.18,
        dwell_progress=0.5,
        wrist_vx=-1.25,
        wrist_vy=2.5,
        event_code=int(GestureEvent.PINCH_DOWN),
        handedness=2,
        infer_latency_us=4200,
    )
    assert len(raw) == PACKET_SIZE

    pkt = unpack_packet(raw)
    assert pkt.magic == PACKET_MAGIC
    assert pkt.version == PACKET_VERSION
    assert pkt.flags == flags
    assert pkt.seq_id == 42
    assert pkt.capture_ns == 1_000_000_123
    assert pkt.emit_ns == 1_000_005_456
    assert pkt.cursor_x == pytest.approx(0.33, abs=1e-6)
    assert pkt.cursor_y == pytest.approx(0.67, abs=1e-6)
    assert pkt.pinch_ratio == pytest.approx(0.21, abs=1e-6)
    assert pkt.dwell_progress == pytest.approx(0.5, abs=1e-6)
    assert pkt.event_code == int(GestureEvent.PINCH_DOWN)
    assert pkt.handedness == 2
    assert pkt.infer_latency_us == 4200


def test_rejects_bad_size_or_magic() -> None:
    with pytest.raises(ValueError):
        unpack_packet(b"short")

    bad = b"NOPE" + b"\x00" * (PACKET_SIZE - 4)
    with pytest.raises(ValueError, match="magic"):
        unpack_packet(bad)
