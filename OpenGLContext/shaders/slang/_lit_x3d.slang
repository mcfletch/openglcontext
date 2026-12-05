// What X3D asks of a surface: its Phong lighting equation, FillProperties hatches, the MultiTexture stage chain and
// the texture projectors.
#ifndef OGLC_LIT_X3D
#define OGLC_LIT_X3D
#include "_lit_frame.slang"
#include "_lit_colour.slang"
#include "_lit_texgen.slang"
#include "_lit_vertex.slang"

// --- X3D's Phong lighting (19775-1, 17.2.2.5): _phong_inc.glsl ---

// X3D's 1 / max(c0 + c1 d + c2 d^2, floor); nothing past a light's radius is lit.
float x3d_attenuation(Light light, float distance_to) {
    if (light.kind.z > 0.0 && distance_to > light.kind.z) return 0.0;
    float3 a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * distance_to + a.z * distance_to * distance_to, max(light.kind.w, 1e-4));
}

// X3D's spot cone: a linear ramp in the cosine from the cut-off angle to the beam width.
float x3d_spot_effect(Light light, float3 to_light) {
    float cos_angle = dot(-to_light, normalize(light.direction.xyz));
    float cutoff = cos(light.spot.y);
    float beam = cos(light.spot.x);
    if (cos_angle < cutoff) return 0.0;
    if (cos_angle > beam) return 1.0;
    return (cos_angle - cutoff) / (beam - cutoff);
}

// The ambient, diffuse and specular light one light gives the fragment at `eye`, times its shadow factor.
float3 phong_light(Light light, float3 normal, float3 view, float3 eye, float3 diffuse,
                   float3 ambient_material, float3 specular_material, float shininess, float shadow) {
    float3 to_light;
    float attenuation = 1.0;
    if (int(light.kind.x + 0.5) == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        float3 offset = light.position.xyz - eye;
        float dist = length(offset);
        to_light = offset / max(dist, 1e-4);
        attenuation = x3d_attenuation(light, dist);
        if (int(light.kind.x + 0.5) == 3) attenuation = attenuation * x3d_spot_effect(light, to_light);
    }
    if (attenuation <= 0.0) return float3(0.0);
    float3 color = light.color.rgb * light.kind.y;
    float3 ambient = light.color.rgb * light.color.w * ambient_material;
    float3 diffuse_light = diffuse * color * max(dot(normal, to_light), 0.0);
    float3 half_vector = to_light + view;
    float n_dot_h = 0.0;
    if (dot(half_vector, half_vector) > 1e-12) n_dot_h = max(dot(normal, normalize(half_vector)), 0.0);
    float highlight = 1.0;
    if (shininess > 0.0) highlight = pow(n_dot_h, shininess * 128.0);
    return shadow * attenuation * (ambient + diffuse_light + specular_material * color * highlight);
}

// --- X3D's FillProperties hatch (_fill_inc.glsl) ---

static const float HATCH_SPACING = 8.0;

bool hatch_line(float coordinate) {
    return coordinate - HATCH_SPACING * floor(coordinate / HATCH_SPACING) < 1.0;
}

// Whether a window pixel (counted from the top) is on a line of `style`.
bool on_hatch(uint style, float2 pixel) {
    // GL counts the rows of the window from the bottom.
    float2 at = float2(floor(pixel.x), frame.target_size.y - 1.0 - floor(pixel.y));
    bool horizontal = hatch_line(at.y);
    bool vertical = hatch_line(at.x);
    bool rising = hatch_line(at.x - at.y);
    bool falling = hatch_line(at.x + at.y);
    if (style == 1u) return horizontal;
    if (style == 2u) return vertical;
    if (style == 3u) return rising;
    if (style == 4u) return falling;
    if (style == 5u) return horizontal || vertical;
    if (style == 6u) return rising || falling;
    return false;
}

// --- X3D's MultiTexture: the stage chain of _layers_inc.glsl ---

// Layer `i`'s coordinates, transformed: (s, t, r).
float3 layer_coordinate(uint i, uint4 info, VertexOutput input, float3 eye_normal, Object surface) {
    uint coordinate = (info.x >> 2u) & 7u;
    float4 raw;
    if (coordinate == 1u) {
        raw = float4(tex_gen_make((info.x >> 6u) & 15u, mapping.layer_parameters[2u * i], mapping.layer_parameters[2u * i + 1u],
                                  local_frame(input.eye, input.normal, surface), input.eye, eye_normal), 1.0);
    } else if (coordinate == 2u) {
        raw = input.uv3;
    } else if (coordinate == 3u) {
        LocalFrame own = local_frame(input.eye, input.normal, surface);
        raw = float4((own.position - mapping.layer_box_low.xyz) / max(mapping.layer_box_size.xyz, float3(1e-6)), 1.0);
    } else {
        raw = float4(((info.x >> 5u) & 1u) == 1u ? input.uv1 : input.uv, 0.0, 1.0);
    }
    float3 st = float3(dot(mapping.layer_rows[3u * i], raw), dot(mapping.layer_rows[3u * i + 1u], raw),
                       dot(mapping.layer_rows[3u * i + 2u], raw));
    return st / (abs(raw.w) > 1e-6 ? raw.w : 1.0);
}

#if LAYERS
float4 layer_texture_2d(uint slot, float2 uv) {
    if (slot == 0u) return layer_texture0.Sample(layer_sampler0, uv);
    if (slot == 1u) return layer_texture1.Sample(layer_sampler1, uv);
    if (slot == 2u) return layer_texture2.Sample(layer_sampler2, uv);
    return layer_texture3.Sample(layer_sampler3, uv);
}

float4 layer_texture_cube(uint slot, float3 direction) {
    float4 at = float4(direction, 0.0);
    if (slot == 0u) return layer_cube.Sample(layer_sampler0, at);
    if (slot == 1u) return layer_cube.Sample(layer_sampler1, at);
    if (slot == 2u) return layer_cube.Sample(layer_sampler2, at);
    return layer_cube.Sample(layer_sampler3, at);
}

float4 layer_texture_volume(uint slot, float3 at) {
    if (slot == 0u) return layer_volume.Sample(layer_sampler0, at);
    if (slot == 1u) return layer_volume.Sample(layer_sampler1, at);
    if (slot == 2u) return layer_volume.Sample(layer_sampler2, at);
    return layer_volume.Sample(layer_sampler3, at);
}
#else
// A device that binds too few textures to a stage has no texture layers: a chain reads white.
float4 layer_texture_2d(uint slot, float2 uv) {
    return float4(1.0);
}

float4 layer_texture_cube(uint slot, float3 direction) {
    return float4(1.0);
}

float4 layer_texture_volume(uint slot, float3 at) {
    return float4(1.0);
}
#endif

// Layer `i`'s texel, as it is stored.
float4 layer_sample(uint i, uint4 info, VertexOutput input, float3 eye_normal, Object surface) {
    uint kind = info.x & 3u;
    if (kind == 2u) {
        // The environment the surface reflects, in world space.
        return layer_texture_cube(i, to_world(reflect(normalize(input.eye), eye_normal)));
    }
    if (kind == 3u) return layer_texture_volume(i, layer_coordinate(i, info, input, eye_normal, surface));
    return layer_texture_2d(i, layer_coordinate(i, info, input, eye_normal, surface).xy);
}

// One mode applied to the arguments: the rgb is the colour the mode makes, and the alpha the alpha it makes.
float4 layer_operation(uint mode, float4 arg1, float4 arg2, float4 diffuse, float4 factor) {
    if (mode == 2u || mode == 18u) return arg1;
    if (mode == 19u || mode == 20u) return arg2;
    if (mode == 3u) return arg1 * arg2 * 2.0;
    if (mode == 4u) return arg1 * arg2 * 4.0;
    if (mode == 5u) return arg1 + arg2;
    if (mode == 6u) return arg1 + arg2 - 0.5;
    if (mode == 7u) return (arg1 + arg2 - 0.5) * 2.0;
    if (mode == 8u) return arg1 + (1.0 - arg1) * arg2;
    if (mode == 9u) return arg1 - arg2;
    if (mode == 10u) return lerp(arg2, arg1, diffuse.a);
    if (mode == 11u) return lerp(arg2, arg1, arg1.a);
    if (mode == 12u) return lerp(arg2, arg1, factor.a);
    if (mode == 13u) return lerp(arg2, arg1, arg2.a);
    if (mode == 14u) return arg1 + arg1.a * arg2;
    if (mode == 15u) return (1.0 - arg1.a) * arg2 + arg1;
    if (mode == 16u) return float4((1.0 - arg1.rgb) * arg2.rgb + arg1.a, (1.0 - arg1.a) * arg2.a + arg1.a);
    if (mode == 17u) {
        float product = dot(arg1.rgb * 2.0 - 1.0, arg2.rgb * 2.0 - 1.0);
        return float4(product, product, product, product);
    }
    return arg1 * arg2;
}

// The chain applied to `diffuse` (the colour so far as it starts) with `alpha`; `specular` is the colour SPECULAR names.  With
// `decode` the textures and FACTOR's colour are decoded from sRGB.  Called only where the draw has a chain.
float4 texture_layered(float3 diffuse, float alpha, float3 specular, bool decode, float3 eye_normal,
                       VertexOutput input, Object surface) {
    float4 start = float4(diffuse, alpha);
    float4 factor = mapping.layer_factor;
    if (decode) factor = float4(srgb_to_linear(factor.rgb), factor.a);
    float4 current = start;
    uint count = min(mapping.layer_count.x, 4u);
    for (uint i = 0u; i < count; i++) {
        uint4 info = mapping.layer_info[i];
        uint source = info.z & 3u;
        float4 arg1;
        if (source == 1u) {
            arg1 = start;
        } else if (source == 2u) {
            arg1 = float4(specular, alpha);
        } else if (source == 3u) {
            arg1 = factor;
        } else {
            // A layer with no texture to read is left out of the chain.
            if ((info.x & 3u) == 0u) continue;
            arg1 = layer_sample(i, info, input, eye_normal, surface);
            if (decode) arg1 = float4(srgb_to_linear(arg1.rgb), arg1.a);
        }
        uint function_code = (info.z >> 2u) & 3u;
        if (function_code == 1u) {
            arg1 = float4(1.0) - arg1;
        } else if (function_code == 2u) {
            arg1.a = current.a;
        }
        float4 colour = layer_operation(info.y & 31u, arg1, current, start, factor);
        float4 opacity = layer_operation((info.y >> 5u) & 31u, arg1, current, start, factor);
        current = clamp(float4(colour.rgb, opacity.a), float4(0.0), float4(1.0));
    }
    return current;
}

// --- X3D's texture projectors: _projectors_inc.glsl ---

// The colour the projectors cast at the eye-space point `eye_position`, whose eye-space normal is `eye_normal`: white where
// none falls.  A projector is out of reach where its bit (16 and up) of `lights_off` is set.
float3 projected_color(float3 eye_position, float3 eye_normal, uint lights_off) {
    float3 found = float3(1.0);
    float3 world = mul(frame.eye_to_world, float4(eye_position, 1.0)).xyz;
    float3 normal = mul(frame.eye_to_world, float4(eye_normal, 0.0)).xyz;
    uint count = min(frame.projector_count.x, 4u);
    for (uint i = 0u; i < count; i++) {
        if ((lights_off & (1u << (16u + i))) != 0u) continue;
        float4 clip = mul(frame.projector_matrices[i], float4(world, 1.0));
        if (clip.w <= 0.0) continue;
        float3 ndc = clip.xyz / clip.w;
        if (abs(ndc.x) > 1.0 || abs(ndc.y) > 1.0) continue;
        uint bounds = uint(frame.projector_aims[i].w + 0.5);
        if ((bounds & 1u) != 0u && ndc.z < -1.0) continue;
        if ((bounds & 2u) != 0u && ndc.z > 1.0) continue;
        float3 toward = -frame.projector_aims[i].xyz;
        if (frame.projector_places[i].w > 0.5) toward = frame.projector_places[i].xyz - world;
        if (dot(normal, toward) <= 0.0) continue;
        float4 texel = projector_images.Sample(environment_sampler, float3(ndc.xy * 0.5 + float2(0.5), float(i)));
        found = found * lerp(float3(1.0), texel.rgb * frame.projector_colors[i].rgb,
                             clamp(texel.a * frame.projector_colors[i].a, 0.0, 1.0));
    }
    return found;
}

#endif
