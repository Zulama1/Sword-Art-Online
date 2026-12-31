class_name AugmaRingAnimator
extends Control

## Authentic SAO swipe-down unfold animation for floating UI panels.

@export var open_duration: float = 0.22
@export var close_duration: float = 0.14
@export var slide_offset_y: float = -28.0

var _tween: Tween = null
var _rest_y: float = 0.0
var _rest_captured: bool = false


func _ready() -> void:
	_capture_rest()
	pivot_offset = size * 0.5
	visible = false
	modulate.a = 0.0
	position.y = _rest_y + slide_offset_y
	scale = Vector2(0.96, 0.96)


func _capture_rest() -> void:
	if not _rest_captured:
		_rest_y = position.y
		_rest_captured = true


func set_panel_visible(should_show: bool) -> void:
	_capture_rest()
	pivot_offset = size * 0.5
	if _tween and _tween.is_valid():
		_tween.kill()

	_tween = create_tween().set_parallel(true)
	if should_show:
		visible = true
		position.y = _rest_y + slide_offset_y
		_tween.set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)
		_tween.tween_property(self, "position:y", _rest_y, open_duration)
		_tween.tween_property(self, "scale", Vector2.ONE, open_duration)
		_tween.tween_property(self, "modulate:a", 1.0, open_duration * 0.85)
	else:
		_tween.set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN)
		_tween.tween_property(self, "position:y", _rest_y + slide_offset_y, close_duration)
		_tween.tween_property(self, "scale", Vector2(0.96, 0.96), close_duration)
		_tween.tween_property(self, "modulate:a", 0.0, close_duration)
		_tween.chain().tween_callback(func(): visible = false)
