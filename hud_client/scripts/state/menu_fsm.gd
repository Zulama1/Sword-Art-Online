class_name AugmaMenuFSM
extends Node

## UI state machine: CLOSED -> MAIN -> EQUIPMENT -> SETTINGS -> LOGOUT.

signal state_changed(previous: State, current: State)
signal equipment_changed(index: int, item_name: String)
signal logout_confirmed()

enum State {
	CLOSED,
	MAIN,
	EQUIPMENT,
	SETTINGS,
	LOGOUT,
}

const EQUIPMENT_SLOTS: Array[String] = [
	"Elucidator",
	"Dark Repulser",
	"Lambent Light",
	"Blue Rose Sword",
	"Night Sky Blade",
]

var current_state: State = State.CLOSED
var equipment_index: int = 0


func transition_to(next_state: State) -> void:
	if next_state == current_state:
		return
	var prev := current_state
	current_state = next_state
	state_changed.emit(prev, next_state)


func handle_swipe_down() -> void:
	if current_state == State.CLOSED:
		transition_to(State.MAIN)
	else:
		transition_to(State.CLOSED)


func cycle_equipment(delta_index: int) -> void:
	var count := EQUIPMENT_SLOTS.size()
	equipment_index = (equipment_index + delta_index + count) % count
	equipment_changed.emit(equipment_index, EQUIPMENT_SLOTS[equipment_index])


func handle_gesture_event(event_code: int) -> void:
	match event_code:
		AugmaUDPReceiver.EventCode.SWIPE_DOWN:
			if current_state == State.CLOSED:
				transition_to(State.MAIN)
		AugmaUDPReceiver.EventCode.SWIPE_UP:
			if current_state != State.CLOSED:
				transition_to(State.CLOSED)
		AugmaUDPReceiver.EventCode.SWIPE_LEFT:
			if current_state == State.EQUIPMENT:
				cycle_equipment(-1)
			elif current_state == State.MAIN:
				transition_to(State.EQUIPMENT)
				cycle_equipment(-1)
		AugmaUDPReceiver.EventCode.SWIPE_RIGHT:
			if current_state == State.EQUIPMENT:
				cycle_equipment(1)
			elif current_state == State.MAIN:
				transition_to(State.EQUIPMENT)
				cycle_equipment(1)
		AugmaUDPReceiver.EventCode.LOGOUT_CONFIRM:
			if current_state == State.LOGOUT:
				logout_confirmed.emit()
			elif current_state != State.CLOSED:
				transition_to(State.LOGOUT)


func get_current_equipment_name() -> String:
	return EQUIPMENT_SLOTS[equipment_index]
