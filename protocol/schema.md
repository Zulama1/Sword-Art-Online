# Binary UDP Protocol Specification (`v1`)

Transport: UDP over IPv4 loopback (`127.0.0.1:9000` by default).  
Byte order: **Little-endian** (`<`).  
Packet size: **72 bytes** (fixed, zero-allocation via `struct.Struct`).

Python format string:

```python
PACKET_FORMAT = "<4sBBHIQQfffffffffHBBI"
```

## Field Layout

| Offset | Size | Type | Field | Description |
|---:|---:|---|---|---|
| 0 | 4 | `char[4]` | `magic` | Fixed ASCII header `b"AUGM"` |
| 4 | 1 | `uint8` | `version` | Protocol version (`1`) |
| 5 | 1 | `uint8` | `flags` | State bitmask (see below) |
| 6 | 2 | `uint16` | `index_angle_u16` | Index finger angle `[-180°, +180°]` mapped to `0..36000` (`0.01°` step) |
| 8 | 4 | `uint32` | `seq_id` | Monotonic sequence counter (wraps at `2^32`) |
| 12 | 8 | `uint64` | `capture_ns` | `time.perf_counter_ns()` at camera capture |
| 20 | 8 | `uint64` | `emit_ns` | `time.perf_counter_ns()` immediately before UDP send |
| 28 | 4 | `float32` | `cursor_x` | 1€-filtered index fingertip X (`[0.0, 1.0]`, mirrored) |
| 32 | 4 | `float32` | `cursor_y` | 1€-filtered index fingertip Y (`[0.0, 1.0]`) |
| 36 | 4 | `float32` | `raw_x` | Unfiltered index fingertip X (`[0.0, 1.0]`, mirrored) |
| 40 | 4 | `float32` | `raw_y` | Unfiltered index fingertip Y (`[0.0, 1.0]`) |
| 44 | 4 | `float32` | `pinch_ratio` | `dist(thumb_tip, index_tip) / palm_size` |
| 48 | 4 | `float32` | `palm_size` | `dist(wrist, middle_mcp)` in normalized coords |
| 52 | 4 | `float32` | `dwell_progress` | Continuous hold progress `[0.0, 1.0]` |
| 56 | 4 | `float32` | `wrist_vx` | Wrist horizontal velocity (palm-widths / sec) |
| 60 | 4 | `float32` | `wrist_vy` | Wrist vertical velocity (palm-widths / sec) |
| 64 | 2 | `uint16` | `event_code` | Discrete gesture edge event (see below) |
| 66 | 1 | `uint8` | `handedness` | `0` = Unknown, `1` = Left, `2` = Right |
| 67 | 1 | `uint8` | `reserved2` | Reserved (`0`) |
| 68 | 4 | `uint32` | `infer_latency_us` | Capture-to-inference latency in microseconds |

## `flags` Bitmask

| Bit | Value | Name | Meaning |
|---:|---:|---|---|
| 0 | `0x01` | `HAND_PRESENT` | A hand is currently detected |
| 1 | `0x02` | `PINCH_ACTIVE` | Hysteresis pinch state is engaged |
| 2 | `0x04` | `HOLD_ACTIVE` | Pinch hold dwell is currently advancing |
| 3 | `0x08` | `TRACKING_FRESH` | Landmark result is from a fresh inference |

## `event_code` Enum

| Value | Name | UI Action |
|---:|---|---|
| 0 | `NONE` | No discrete transition this packet |
| 1 | `SWIPE_DOWN` | Open Menu |
| 2 | `SWIPE_LEFT` | Previous weapon/armor slot |
| 3 | `SWIPE_RIGHT` | Next weapon/armor slot |
| 4 | `PINCH_DOWN` | Select / Press started |
| 5 | `PINCH_HOLD` | Pinch held past hold threshold |
| 6 | `PINCH_UP` | Pinch released |
| 7 | `LOGOUT_CONFIRM` | Dwell reached `1.0` (confirm Log Out) |
| 8 | `SWIPE_UP` | Close Menu (two-finger upward swipe) |

## Godot 4 Decoding Snippet

```gdscript
const PACKET_SIZE := 72
const MAGIC := "AUGM"

func _decode_packet(bytes: PackedByteArray) -> Dictionary:
    if bytes.size() != PACKET_SIZE:
        return {}
    if bytes.slice(0, 4).get_string_from_ascii() != MAGIC:
        return {}
    var buf := StreamPeerBuffer.new()
    buf.big_endian = false
    buf.data_array = bytes
    buf.seek(4)
    return {
        "version": buf.get_u8(),
        "flags": buf.get_u8(),
        "reserved": buf.get_u16(),
        "seq_id": buf.get_u32(),
        "capture_ns": buf.get_u64(),
        "emit_ns": buf.get_u64(),
        "cursor_x": buf.get_float(),
        "cursor_y": buf.get_float(),
        "raw_x": buf.get_float(),
        "raw_y": buf.get_float(),
        "pinch_ratio": buf.get_float(),
        "palm_size": buf.get_float(),
        "dwell_progress": buf.get_float(),
        "wrist_vx": buf.get_float(),
        "wrist_vy": buf.get_float(),
        "event_code": buf.get_u16(),
        "handedness": buf.get_u8(),
        "reserved2": buf.get_u8(),
        "infer_latency_us": buf.get_u32(),
    }
```
