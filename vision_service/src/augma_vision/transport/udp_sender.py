"""Zero-allocation binary UDP packet encoder and loopback sender."""

from __future__ import annotations

import math
import socket
import struct
import time
from dataclasses import dataclass

from augma_vision.config import TransportConfig

PACKET_MAGIC = b"AUGM"
PACKET_VERSION = 1
PACKET_FORMAT = "<4sBBHIQQfffffffffHBBI"
_PACKET_STRUCT = struct.Struct(PACKET_FORMAT)
PACKET_SIZE = _PACKET_STRUCT.size  # 72 bytes

# `flags` bitmask definitions
FLAG_HAND_PRESENT = 0x01
FLAG_PINCH_ACTIVE = 0x02
FLAG_HOLD_ACTIVE = 0x04
FLAG_TRACKING_FRESH = 0x08


@dataclass(slots=True, frozen=True)
class HudPacket:
    """Decoded representation of a single 72-byte Augma HUD UDP packet."""

    magic: bytes
    version: int
    flags: int
    reserved: int
    seq_id: int
    capture_ns: int
    emit_ns: int
    cursor_x: float
    cursor_y: float
    raw_x: float
    raw_y: float
    pinch_ratio: float
    palm_size: float
    dwell_progress: float
    wrist_vx: float
    wrist_vy: float
    event_code: int
    handedness: int
    reserved2: int
    infer_latency_us: int


def encode_angle_u16(angle_rad: float) -> int:
    """Encode [-pi, pi] radians into uint16 at 0.01-degree precision (0..36000)."""
    deg = math.degrees(angle_rad)
    # Normalize to [-180, 180]
    deg = ((deg + 180.0) % 360.0) - 180.0
    return max(0, min(36000, int(round((deg + 180.0) * 100.0))))


def decode_angle_rad(encoded_u16: int) -> float:
    """Decode uint16 encoded angle back to radians in [-pi, pi]."""
    deg = (encoded_u16 / 100.0) - 180.0
    return math.radians(deg)


def pack_packet(
    *,
    seq_id: int,
    capture_ns: int,
    emit_ns: int,
    flags: int,
    cursor_x: float,
    cursor_y: float,
    raw_x: float,
    raw_y: float,
    pinch_ratio: float,
    palm_size: float,
    dwell_progress: float,
    wrist_vx: float,
    wrist_vy: float,
    event_code: int,
    handedness: int,
    infer_latency_us: int,
    index_angle_rad: float = -math.pi * 0.5,
) -> bytes:
    """Pack a HudPacket into a 72-byte little-endian binary payload."""
    return _PACKET_STRUCT.pack(
        PACKET_MAGIC,
        PACKET_VERSION,
        flags & 0xFF,
        encode_angle_u16(index_angle_rad),
        seq_id & 0xFFFFFFFF,
        capture_ns,
        emit_ns,
        cursor_x,
        cursor_y,
        raw_x,
        raw_y,
        pinch_ratio,
        palm_size,
        dwell_progress,
        wrist_vx,
        wrist_vy,
        event_code & 0xFFFF,
        handedness & 0xFF,
        0,
        infer_latency_us & 0xFFFFFFFF,
    )


def unpack_packet(data: bytes) -> HudPacket:
    """Unpack and validate a 72-byte Augma HUD UDP payload."""
    if len(data) != PACKET_SIZE:
        raise ValueError(f"Expected {PACKET_SIZE} bytes, got {len(data)}")
    unpacked = _PACKET_STRUCT.unpack(data)
    if unpacked[0] != PACKET_MAGIC:
        raise ValueError(f"Invalid packet magic: {unpacked[0]!r}")
    if unpacked[1] != PACKET_VERSION:
        raise ValueError(f"Unsupported protocol version: {unpacked[1]}")
    return HudPacket(*unpacked)


class UDPSender:
    """Non-blocking UDP datagram publisher targeting Godot 4 PacketPeerUDP."""

    def __init__(self, config: TransportConfig) -> None:
        self._addr = (config.host, config.port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setblocking(False)
        self._seq_id = 0
        self._buffer = bytearray(PACKET_SIZE)

    @property
    def target(self) -> tuple[str, int]:
        return self._addr

    def send(
        self,
        *,
        capture_ns: int,
        flags: int,
        cursor_x: float,
        cursor_y: float,
        raw_x: float,
        raw_y: float,
        pinch_ratio: float,
        palm_size: float,
        dwell_progress: float,
        wrist_vx: float,
        wrist_vy: float,
        event_code: int,
        handedness: int,
        infer_latency_us: int,
        index_angle_rad: float = -math.pi * 0.5,
    ) -> int:
        """Pack into a reusable bytearray and transmit via UDP. Returns emit_ns."""
        self._seq_id = (self._seq_id + 1) & 0xFFFFFFFF
        emit_ns = time.perf_counter_ns()
        _PACKET_STRUCT.pack_into(
            self._buffer,
            0,
            PACKET_MAGIC,
            PACKET_VERSION,
            flags & 0xFF,
            encode_angle_u16(index_angle_rad),
            self._seq_id,
            capture_ns,
            emit_ns,
            cursor_x,
            cursor_y,
            raw_x,
            raw_y,
            pinch_ratio,
            palm_size,
            dwell_progress,
            wrist_vx,
            wrist_vy,
            event_code & 0xFFFF,
            handedness & 0xFF,
            0,
            infer_latency_us & 0xFFFFFFFF,
        )
        try:
            self._sock.sendto(self._buffer, self._addr)
        except BlockingIOError:
            pass
        return emit_ns

    def close(self) -> None:
        self._sock.close()

    def __enter__(self) -> UDPSender:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
