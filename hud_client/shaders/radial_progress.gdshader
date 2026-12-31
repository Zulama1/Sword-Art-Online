shader_type canvas_item;
render_mode blend_add, unshaded;

// GPU radial dwell-to-confirm progress ring (used by Log Out & cursor hold)
uniform float progress : hint_range(0.0, 1.0) = 0.0;
uniform float inner_radius : hint_range(0.0, 0.5) = 0.34;
uniform float outer_radius : hint_range(0.0, 0.5) = 0.45;
uniform vec4 track_color : source_color = vec4(0.15, 0.55, 0.85, 0.28);
uniform vec4 fill_color : source_color = vec4(1.0, 0.42, 0.22, 0.95);
uniform vec4 tip_glow_color : source_color = vec4(1.0, 0.92, 0.65, 1.0);
uniform float softness : hint_range(0.001, 0.05) = 0.015;

void fragment() {
    vec2 p = UV - vec2(0.5);
    float r = length(p);

    float ring_inner = smoothstep(inner_radius - softness, inner_radius + softness, r);
    float ring_outer = 1.0 - smoothstep(outer_radius - softness, outer_radius + softness, r);
    float ring_mask = ring_inner * ring_outer;

    // Angle normalized to [0, 1], starting at 12 o'clock and sweeping clockwise
    float angle = atan(p.x, -p.y);
    float frac = fract(angle / 6.28318530718);

    float filled = step(frac, progress);
    float tip_dist = abs(frac - progress);
    float tip_glow = (progress > 0.01 && progress < 0.999)
        ? exp(-tip_dist * 45.0) * ring_mask
        : 0.0;

    vec4 col = mix(track_color, fill_color, filled);
    col.rgb += tip_glow_color.rgb * tip_glow * 0.9;
    col.a *= ring_mask;

    COLOR = col;
}
