class_name AugmaCursorController
extends Control

## Smoothly interpolated fingertip reticle styled with the SAO amber-gold palette.

@export var follow_speed: float = 28.0
@export var pinch_scale: float = 0.72
@export var normal_color: Color = Color(1.0, 1.0, 1.0, 0.92)
@export var pinch_color: Color = Color(0.93, 0.65, 0.0, 1.0)
@export var hold_color: Color = Color(0.86, 0.20, 0.36, 1.0)

@onready var _reticle: ColorRect = $Reticle
@onready var _dwell_ring: ColorRect = $DwellRing

var _target_pos: Vector2 = Vector2.ZERO
var _hand_present: bool = false
var _pinch_active: bool = false
var _dwell_progress: float = 0.0
var _initialized: bool = false


func _ready() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	modulate.a = 0.0


func apply_packet(packet: Dictionary, viewport_size: Vector2) -> void:
	var flags: int = packet["flags"]
	_hand_present = (flags & AugmaUDPReceiver.FLAG_HAND_PRESENT) != 0
	_pinch_active = (flags & AugmaUDPReceiver.FLAG_PINCH_ACTIVE) != 0
	_dwell_progress = float(packet["dwell_progress"])

	if _hand_present:
		_target_pos = Vector2(
			clampf(float(packet["cursor_x"]), 0.0, 1.0) * viewport_size.x,
			clampf(float(packet["cursor_y"]), 0.0, 1.0) * viewport_size.y
		)
		if not _initialized:
			position = _target_pos
			_initialized = true


func get_screen_position() -> Vector2:
	return position


func _process(delta: float) -> void:
	if _hand_present:
		var weight := 1.0 - exp(-follow_speed * delta)
		position = position.lerp(_target_pos, weight)

	var target_alpha := 1.0 if _hand_present else 0.0
	modulate.a = lerpf(modulate.a, target_alpha, 1.0 - exp(-14.0 * delta))

	var target_scale := pinch_scale if _pinch_active else 1.0
	scale = scale.lerp(Vector2.ONE * target_scale, 1.0 - exp(-22.0 * delta))

	if _reticle:
		var col := normal_color
		if _dwell_progress > 0.01:
			col = hold_color
		elif _pinch_active:
			col = pinch_color
		_reticle.color = col

	if _dwell_ring and _dwell_ring.material is ShaderMaterial:
		var mat := _dwell_ring.material as ShaderMaterial
		mat.set_shader_parameter("progress", _dwell_progress)
		_dwell_ring.visible = _dwell_progress > 0.01
