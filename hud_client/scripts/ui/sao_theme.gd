class_name SAOTheme
extends RefCounted

## Authentic Sword Art Online (Aincrad) UI palette, font, and StyleBox helpers.
## Matches `assets/SAO_UI_v1.100_[sample].png` and `SAO_UI-Window_opened.png`.

const COLOR_CARD_BG := Color(0.96, 0.97, 0.98, 0.93)
const COLOR_CARD_FOOTER := Color(0.83, 0.85, 0.87, 0.93)
const COLOR_ALERT_HEADER := Color(0.91, 0.92, 0.93, 0.97)
const COLOR_ALERT_BODY := Color(0.81, 0.82, 0.84, 0.97)
const COLOR_AMBER := Color(0.93, 0.65, 0.0, 0.97)
const COLOR_AMBER_DARK := Color(0.82, 0.54, 0.0, 1.0)
const COLOR_TEXT := Color(0.28, 0.30, 0.32, 1.0)
const COLOR_TEXT_MUTED := Color(0.55, 0.57, 0.60, 1.0)
const COLOR_TEXT_WHITE := Color(1.0, 1.0, 1.0, 1.0)
const COLOR_BORDER := Color(0.75, 0.77, 0.80, 0.8)

const FONT_REGULAR_PATH := "res://assets/fonts/SAOUITT-Regular.ttf"
const FONT_BOLD_PATH := "res://assets/fonts/SAOUITT-Bold.ttf"


static func make_panel_style(bg: Color, border: Color = COLOR_BORDER, shadow_alpha: float = 0.22) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.shadow_color = Color(0.0, 0.0, 0.0, shadow_alpha)
	sb.shadow_size = 8
	sb.shadow_offset = Vector2(0, 3)
	return sb


static func make_row_button_style(bg: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.content_margin_left = 14
	sb.content_margin_right = 14
	sb.content_margin_top = 8
	sb.content_margin_bottom = 8
	return sb


static func apply_row_button(btn: Button, font_bold: Font = null) -> void:
	if btn == null:
		return
	btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	btn.add_theme_stylebox_override("normal", make_row_button_style(Color(0.97, 0.97, 0.98, 0.95)))
	btn.add_theme_stylebox_override("hover", make_row_button_style(COLOR_AMBER))
	btn.add_theme_stylebox_override("pressed", make_row_button_style(COLOR_AMBER_DARK))
	btn.add_theme_stylebox_override("focus", make_row_button_style(COLOR_AMBER))
	btn.add_theme_color_override("font_color", COLOR_TEXT)
	btn.add_theme_color_override("font_hover_color", COLOR_TEXT_WHITE)
	btn.add_theme_color_override("font_pressed_color", COLOR_TEXT_WHITE)
	btn.add_theme_color_override("font_focus_color", COLOR_TEXT_WHITE)
	if font_bold:
		btn.add_theme_font_override("font", font_bold)


static func build_base_theme() -> Theme:
	var theme := Theme.new()
	var reg := load(FONT_REGULAR_PATH) as Font
	var bold := load(FONT_BOLD_PATH) as Font
	if reg:
		theme.default_font = reg
		theme.default_font_size = 18

	theme.set_color("font_color", "Label", COLOR_TEXT)
	if bold:
		theme.set_font("font", "Button", bold)
	theme.set_font_size("font_size", "Button", 18)
	theme.set_color("font_color", "Button", COLOR_TEXT)
	theme.set_color("font_hover_color", "Button", COLOR_TEXT_WHITE)
	theme.set_color("font_pressed_color", "Button", COLOR_TEXT_WHITE)
	theme.set_stylebox("normal", "Button", make_row_button_style(Color(0.97, 0.97, 0.98, 0.94)))
	theme.set_stylebox("hover", "Button", make_row_button_style(COLOR_AMBER))
	theme.set_stylebox("pressed", "Button", make_row_button_style(COLOR_AMBER_DARK))
	theme.set_stylebox("focus", "Button", make_row_button_style(COLOR_AMBER))
	return theme
