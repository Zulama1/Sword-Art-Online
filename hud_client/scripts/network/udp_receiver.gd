class_name AugmaUDPReceiver
extends Node

## Non-blocking UDP poller decoding the fixed 72-byte Augma HUD binary packet.
## Must match `protocol/schema.md` exactly.

signal packet_received(packet: Dictionary)
signal gesture_event(event_code: int, packet: Dictionary)

const PACKET_SIZE := 72
const PACKET_MAGIC := "AUGM"
const PACKET_VERSION := 1

# `flags` bitmask
const FLAG_HAND_PRESENT := 0x01
const FLAG_PINCH_ACTIVE := 0x02
const FLAG_HOLD_ACTIVE := 0x04
const FLAG_TRACKING_FRESH := 0x08

# `event_code` enum
enum EventCode {
	NONE = 0,
	SWIPE_DOWN = 1,
	SWIPE_LEFT = 2,
	SWIPE_RIGHT = 3,
	PINCH_DOWN = 4,
	PINCH_HOLD = 5,
	PINCH_UP = 6,
	LOGOUT_CONFIRM = 7,
	SWIPE_UP = 8,
}

@export var bind_host: String = "127.0.0.1"
@export var bind_port: int = 9000

var _udp := PacketPeerUDP.new()
var _buf := StreamPeerBuffer.new()
var _bound: bool = false
var _last_seq_id: int = -1

var latest_packet: Dictionary = {}
var packets_received: int = 0
var packets_dropped: int = 0


func _ready() -> void:
	_buf.big_endian = false
	var err := _udp.bind(bind_port, bind_host)
	if err != OK:
		push_error("AugmaUDPReceiver: failed to bind %s:%d (err=%d)" % [bind_host, bind_port, err])
		return
	_bound = true
	print("[AugmaHUD] Listening for UDP packets on %s:%d" % [bind_host, bind_port])


func _exit_tree() -> void:
	if _bound:
		_udp.close()
		_bound = false


func _process(_delta: float) -> void:
	if not _bound:
		return

	var newest: Dictionary = {}
	while _udp.get_available_packet_count() > 0:
		var bytes := _udp.get_packet()
		var pkt := _decode_packet(bytes)
		if pkt.is_empty():
			continue

		packets_received += 1
		var seq: int = pkt["seq_id"]
		if _last_seq_id >= 0 and seq > _last_seq_id + 1:
			packets_dropped += seq - _last_seq_id - 1
		_last_seq_id = seq
		newest = pkt

		# Forward every discrete gesture edge event so fast swipes are never skipped.
		var ev: int = pkt["event_code"]
		if ev != EventCode.NONE:
			gesture_event.emit(ev, pkt)

	if not newest.is_empty():
		latest_packet = newest
		packet_received.emit(newest)


func _decode_packet(bytes: PackedByteArray) -> Dictionary:
	if bytes.size() != PACKET_SIZE:
		return {}
	if bytes.slice(0, 4).get_string_from_ascii() != PACKET_MAGIC:
		return {}

	_buf.data_array = bytes
	_buf.seek(4)

	var version := _buf.get_u8()
	if version != PACKET_VERSION:
		return {}

	return {
		"version": version,
		"flags": _buf.get_u8(),
		"reserved": _buf.get_u16(),
		"seq_id": _buf.get_u32(),
		"capture_ns": _buf.get_u64(),
		"emit_ns": _buf.get_u64(),
		"cursor_x": _buf.get_float(),
		"cursor_y": _buf.get_float(),
		"raw_x": _buf.get_float(),
		"raw_y": _buf.get_float(),
		"pinch_ratio": _buf.get_float(),
		"palm_size": _buf.get_float(),
		"dwell_progress": _buf.get_float(),
		"wrist_vx": _buf.get_float(),
		"wrist_vy": _buf.get_float(),
		"event_code": _buf.get_u16(),
		"handedness": _buf.get_u8(),
		"reserved2": _buf.get_u8(),
		"infer_latency_us": _buf.get_u32(),
	}
