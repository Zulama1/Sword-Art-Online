extends Control

## Root HUD controller implementing the authentic Sword Art Online swipe-down menu.
## Reference: `assets/SAO_UI_v1.100_[sample].png` and `SAO_UI-Window_opened.png`.

const EQUIPMENT_ICONS := [
	"res://assets/icons/skills/One-Handed Straight Sword.png",
	"res://assets/icons/skills/Dual Blades.png",
	"res://assets/icons/skills/Parrying.png",
	"res://assets/icons/skills/Blade Throwing.png",
	"res://assets/icons/skills/Battle Healing.png",
]

const EQUIPMENT_DESCS := [
	"One-Handed Straight Sword — balanced attack speed & guard.",
	"Dual Blades — extra skill bonus, high combo velocity.",
	"Parrying — enhanced deflection window and counter rate.",
	"Blade Throwing — rapid mid-range projectile blades.",
	"Battle Healing — passive HP recovery boost over time.",
]

@onready var _udp: AugmaUDPReceiver = $UDPReceiver
@onready var _fsm: AugmaMenuFSM = $MenuFSM
@onready var _cursor: AugmaCursorController = $HandCursor
@onready var _main_ring: AugmaRingAnimator = $MainRing
@onready var _equipment_panel: AugmaRingAnimator = $EquipmentPanel
@onready var _settings_panel: AugmaRingAnimator = $SettingsPanel
@onready var _logout_modal: AugmaRingAnimator = $LogoutModal
@onready var _status_label: Label = $StatusLabel

var _equipment_label: Label = null
var _equipment_desc: Label = null
var _equipment_icon: TextureRect = null
var _logout_ring: ColorRect = null
var _hovered_btn: BaseButton = null


func _ready() -> void:
	theme = SAOTheme.build_base_theme()

	_equipment_label = _equipment_panel.get_node_or_null("CardTop/VBox/ItemLabel") as Label
	_equipment_desc = _equipment_panel.get_node_or_null("CardFooter/DescLabel") as Label
	_equipment_icon = _equipment_panel.get_node_or_null("CardTop/VBox/ItemIcon") as TextureRect
	_logout_ring = _logout_modal.get_node_or_null("Body/DwellRing") as ColorRect

	_udp.packet_received.connect(_on_packet_received)
	_udp.gesture_event.connect(_on_gesture_event)
	_fsm.state_changed.connect(_on_state_changed)
	_fsm.equipment_changed.connect(_on_equipment_changed)
	_fsm.logout_confirmed.connect(_on_logout_confirmed)

	_apply_sao_styles()
	_wire_panel_buttons()
	_refresh_equipment_view()
	_update_status_label({})


func _apply_sao_styles() -> void:
	var bold := load(SAOTheme.FONT_BOLD_PATH) as Font
	for path in [
		"SubMenu/VBox/EquipButton",
		"SubMenu/VBox/SettingsButton",
		"SubMenu/VBox/LogoutButton",
	]:
		SAOTheme.apply_row_button(_main_ring.get_node_or_null(path) as Button, bold)

	for btn in [
		_equipment_panel.get_node_or_null("CardFooter/NavRow/PrevButton"),
		_equipment_panel.get_node_or_null("CardFooter/NavRow/NextButton"),
		_equipment_panel.get_node_or_null("CardFooter/BackButton"),
		_settings_panel.get_node_or_null("Card/VBox/BackButton"),
	]:
		SAOTheme.apply_row_button(btn as Button, bold)

	_status_label.add_theme_color_override("font_color", Color(0.95, 0.96, 0.98, 0.92))


func _wire_panel_buttons() -> void:
	var btn_equip := _main_ring.get_node_or_null("SubMenu/VBox/EquipButton") as Button
	var btn_settings := _main_ring.get_node_or_null("SubMenu/VBox/SettingsButton") as Button
	var btn_logout := _main_ring.get_node_or_null("SubMenu/VBox/LogoutButton") as Button
	if btn_equip:
		btn_equip.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.EQUIPMENT))
	if btn_settings:
		btn_settings.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.SETTINGS))
	if btn_logout:
		btn_logout.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.LOGOUT))

	# Ringed vertical column shortcuts
	var icon_profile := _main_ring.get_node_or_null("RingColumn/ProfileBtn") as TextureButton
	var icon_config := _main_ring.get_node_or_null("RingColumn/ConfigBtn") as TextureButton
	if icon_profile:
		icon_profile.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.EQUIPMENT))
	if icon_config:
		icon_config.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.SETTINGS))

	var btn_eq_prev := _equipment_panel.get_node_or_null("CardFooter/NavRow/PrevButton") as Button
	var btn_eq_next := _equipment_panel.get_node_or_null("CardFooter/NavRow/NextButton") as Button
	var btn_eq_back := _equipment_panel.get_node_or_null("CardFooter/BackButton") as Button
	if btn_eq_prev:
		btn_eq_prev.pressed.connect(func(): _fsm.cycle_equipment(-1))
	if btn_eq_next:
		btn_eq_next.pressed.connect(func(): _fsm.cycle_equipment(1))
	if btn_eq_back:
		btn_eq_back.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.MAIN))

	var btn_set_back := _settings_panel.get_node_or_null("Card/VBox/BackButton") as Button
	if btn_set_back:
		btn_set_back.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.MAIN))

	# Authentic SAO Alert Yes (O) / No (X) buttons
	var btn_yes := _logout_modal.get_node_or_null("Footer/Buttons/YesButton") as TextureButton
	var btn_no := _logout_modal.get_node_or_null("Footer/Buttons/NoButton") as TextureButton
	if btn_yes:
		btn_yes.pressed.connect(_on_logout_confirmed)
	if btn_no:
		btn_no.pressed.connect(func(): _fsm.transition_to(AugmaMenuFSM.State.MAIN))


func _on_packet_received(packet: Dictionary) -> void:
	_cursor.apply_packet(packet, get_viewport_rect().size)
	_update_hover_highlight()
	_update_status_label(packet)

	if _fsm.current_state == AugmaMenuFSM.State.LOGOUT and _logout_ring:
		var mat := _logout_ring.material as ShaderMaterial
		if mat:
			mat.set_shader_parameter("progress", float(packet["dwell_progress"]))


func _on_gesture_event(event_code: int, _packet: Dictionary) -> void:
	if event_code == AugmaUDPReceiver.EventCode.PINCH_DOWN:
		_trigger_button_under_cursor()
	_fsm.handle_gesture_event(event_code)


func _find_button_under_cursor() -> BaseButton:
	var pt := _cursor.get_screen_position()
	for panel in [_main_ring, _equipment_panel, _settings_panel, _logout_modal]:
		if not panel.visible:
			continue
		for node in panel.find_children("*", "BaseButton", true, false):
			var btn := node as BaseButton
			if btn and btn.visible and btn.get_global_rect().has_point(pt):
				return btn
	return null


func _update_hover_highlight() -> void:
	var btn := _find_button_under_cursor()
	if btn != _hovered_btn:
		if _hovered_btn is Button:
			(_hovered_btn as Button).release_focus()
		_hovered_btn = btn
		if _hovered_btn is Button:
			(_hovered_btn as Button).grab_focus()


func _trigger_button_under_cursor() -> void:
	var btn := _find_button_under_cursor()
	if btn:
		btn.emit_signal("pressed")


func _on_state_changed(_previous: AugmaMenuFSM.State, current: AugmaMenuFSM.State) -> void:
	_main_ring.set_panel_visible(current == AugmaMenuFSM.State.MAIN)
	_equipment_panel.set_panel_visible(current == AugmaMenuFSM.State.EQUIPMENT)
	_settings_panel.set_panel_visible(current == AugmaMenuFSM.State.SETTINGS)
	_logout_modal.set_panel_visible(current == AugmaMenuFSM.State.LOGOUT)

	if current == AugmaMenuFSM.State.LOGOUT and _logout_ring:
		var mat := _logout_ring.material as ShaderMaterial
		if mat:
			mat.set_shader_parameter("progress", 0.0)


func _on_equipment_changed(_index: int, _item_name: String) -> void:
	_refresh_equipment_view()


func _refresh_equipment_view() -> void:
	var idx := _fsm.equipment_index
	if _equipment_label:
		_equipment_label.text = _fsm.get_current_equipment_name()
	if _equipment_desc and idx < EQUIPMENT_DESCS.size():
		_equipment_desc.text = EQUIPMENT_DESCS[idx]
	if _equipment_icon and idx < EQUIPMENT_ICONS.size():
		_equipment_icon.texture = load(EQUIPMENT_ICONS[idx]) as Texture2D


func _on_logout_confirmed() -> void:
	print("[AugmaHUD] Log Out confirmed. Exiting.")
	get_tree().quit()


func _update_status_label(packet: Dictionary) -> void:
	var state_name: String = AugmaMenuFSM.State.keys()[_fsm.current_state]
	if packet.is_empty():
		_status_label.text = "SAO AR HUD | %s | Waiting for UDP :%d" % [state_name, _udp.bind_port]
		return
	var infer_ms := float(packet["infer_latency_us"]) / 1000.0
	_status_label.text = "SAO AR HUD | %s | Infer: %.1f ms | Pkts: %d (drop: %d)" % [
		state_name,
		infer_ms,
		_udp.packets_received,
		_udp.packets_dropped,
	]


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_accept"):
		_fsm.handle_swipe_down()
	elif event.is_action_pressed("ui_left"):
		_fsm.handle_gesture_event(AugmaUDPReceiver.EventCode.SWIPE_LEFT)
	elif event.is_action_pressed("ui_right"):
		_fsm.handle_gesture_event(AugmaUDPReceiver.EventCode.SWIPE_RIGHT)
	elif event.is_action_pressed("ui_cancel"):
		if _fsm.current_state == AugmaMenuFSM.State.CLOSED:
			get_tree().quit()
		else:
			_fsm.transition_to(AugmaMenuFSM.State.CLOSED)
