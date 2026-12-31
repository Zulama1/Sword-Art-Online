shader_type canvas_item;
render_mode blend_add, unshaded;

// Augma / Ordinal Scale holographic glow + scanline shader
uniform vec4 glow_color : source_color = vec4(0.18, 0.86, 1.0, 0.85);
uniform vec4 edge_color : source_color = vec4(0.55, 0.96, 1.0, 1.0);
uniform float scanline_density : hint_range(20.0, 300.0) = 120.0;
uniform float scanline_speed : hint_range(0.0, 10.0) = 2.0;
uniform float scanline_strength : hint_range(0.0, 1.0) = 0.22;
uniform float flicker_strength : hint_range(0.0, 0.3) = 0.04;
uniform float border_width : hint_range(0.0, 0.15) = 0.025;
uniform float intensity : hint_range(0.0, 3.0) = 1.0;

void fragment() {
    vec2 uv = UV;
    vec4 tex = texture(TEXTURE, uv);

    float scan = 0.5 + 0.5 * sin(uv.y * scanline_density * 3.1415926 + TIME * scanline_speed);
    float scan_mod = 1.0 - scanline_strength * scan;
    float flicker = 1.0 - flicker_strength * sin(TIME * 23.0) * sin(TIME * 7.3);

    float dx = min(uv.x, 1.0 - uv.x);
    float dy = min(uv.y, 1.0 - uv.y);
    float edge_dist = min(dx, dy);
    float edge_glow = 1.0 - smoothstep(0.0, border_width, edge_dist);

    vec3 col = mix(glow_color.rgb, edge_color.rgb, edge_glow);
    float base_alpha = max(tex.a * 0.65, edge_glow * 0.9 + 0.18);
    float alpha = clamp(base_alpha * glow_color.a * scan_mod * flicker * intensity, 0.0, 1.0);

    COLOR = vec4(col * intensity * (0.9 + edge_glow * 0.6), alpha);
}
