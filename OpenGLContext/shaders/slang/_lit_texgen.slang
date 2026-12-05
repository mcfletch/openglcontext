// X3D's TextureCoordinateGenerator modes (_texgen_inc.glsl), made from a vertex or a fragment in the shape's own space.
#ifndef OGLC_LIT_TEXGEN
#define OGLC_LIT_TEXGEN
#include "_lit_frame.slang"

// The point, normal and camera of a draw in the shape's own space, worked out from the eye-space point and normal and the
// draw's model-view, whose upper 3 by 3 is a rotation with a scale.
struct LocalFrame {
    float3 position;
    float3 normal;
    float3 eye;
};

float3x3 inverse3(float3x3 m) {
    float3x3 columns = transpose(m);
    float3 r0 = cross(columns[1], columns[2]);
    float3 r1 = cross(columns[2], columns[0]);
    float3 r2 = cross(columns[0], columns[1]);
    float det = dot(columns[0], r0);
    return float3x3(r0, r1, r2) * (1.0 / (abs(det) > 1e-12 ? det : 1e-12));
}

float3 local_eye(Object surface) {
    return -mul(inverse3((float3x3)surface.model_view), move_of(surface.model_view));
}

LocalFrame local_frame(float3 eye_position, float3 eye_normal, Object surface) {
    float3x3 turn = (float3x3)surface.model_view;
    LocalFrame result;
    result.position = mul(inverse3(turn), eye_position - move_of(surface.model_view));
    result.normal = mul(eye_normal, turn);
    result.eye = local_eye(surface);
    return result;
}

// A sphere map of `direction`, a view reflected or refracted at the surface.
float2 tex_gen_sphere(float3 direction) {
    float m = 2.0 * sqrt(direction.x * direction.x + direction.y * direction.y
                         + (direction.z + 1.0) * (direction.z + 1.0));
    return direction.xy / max(m, 1e-6) + float2(0.5);
}

// A value in [0, 1) for a lattice cell, from integer arithmetic alone, as texGenHash of _texgen_inc.glsl makes it.
float tex_gen_hash(float3 cell) {
    uint3 c = asuint(int3(cell));
    uint h = (c.x * 0x8da6b343u) ^ (c.y * 0xd8163841u) ^ (c.z * 0xcb1ab31fu);
    h = h ^ (h >> 16u);
    h = h * 0x7feb352du;
    h = h ^ (h >> 15u);
    h = h * 0x846ca68bu;
    h = h ^ (h >> 16u);
    return float(h >> 8u) * (1.0 / 16777216.0);
}

// Value noise in [0, 1], trilinear between the lattice's corners.
float tex_gen_noise(float3 p) {
    float3 cell = floor(p);
    float3 f = frac(p);
    float3 u = f * f * (3.0 - 2.0 * f);
    float x00 = lerp(tex_gen_hash(cell), tex_gen_hash(cell + float3(1.0, 0.0, 0.0)), u.x);
    float x10 = lerp(tex_gen_hash(cell + float3(0.0, 1.0, 0.0)), tex_gen_hash(cell + float3(1.0, 1.0, 0.0)), u.x);
    float x01 = lerp(tex_gen_hash(cell + float3(0.0, 0.0, 1.0)), tex_gen_hash(cell + float3(1.0, 0.0, 1.0)), u.x);
    float x11 = lerp(tex_gen_hash(cell + float3(0.0, 1.0, 1.0)), tex_gen_hash(cell + float3(1.0, 1.0, 1.0)), u.x);
    return lerp(lerp(x00, x10, u.y), lerp(x01, x11, u.y), u.z);
}

// Noise of `p` scaled by p0.xyz (where not zero) and moved by (p0.w, p1.xy): a generator's first six parameters.
float3 tex_gen_noise_at(float3 p, float4 p0, float4 p1) {
    float3 scale = p0.xyz;
    float3 at = p * select(abs(scale) >= float3(1e-6), scale, float3(1.0)) + float3(p0.w, p1.x, p1.y);
    return float3(tex_gen_noise(at), tex_gen_noise(at + float3(17.0, 31.0, 47.0)),
                  tex_gen_noise(at + float3(59.0, 3.0, 23.0)));
}

// The view direction refracted with p0.x as the index (1 where not given), then blended toward its reflection by p0.y.
float3 tex_gen_refracted(float3 view, float3 normal, float4 p0) {
    float eta = p0.x > 0.0 ? p0.x : 1.0;
    float3 bent = refract(view, normal, 1.0 / eta);
    if (dot(bent, bent) < 1e-12) bent = reflect(view, normal);
    return normalize(lerp(bent, reflect(view, normal), clamp(p0.y, 0.0, 1.0)));
}

// The coordinates generator `mode` (texgen.MODES) makes, with its eight parameters in p0 and p1.
float3 tex_gen_make(uint mode, float4 p0, float4 p1, LocalFrame local, float3 eye_position, float3 eye_normal) {
    float3 view = normalize(eye_position);
    float3 local_view = normalize(local.position - local.eye);
    if (mode == 1u) return float3(tex_gen_sphere(reflect(view, eye_normal)), 0.0);
    if (mode == 2u) return eye_normal;
    if (mode == 3u || mode == 7u) return eye_position;
    if (mode == 4u) return reflect(view, eye_normal);
    if (mode == 5u) return float3(tex_gen_sphere(reflect(local_view, normalize(local.normal))), 0.0);
    if (mode == 6u) return local.position;
    if (mode == 8u) return tex_gen_noise_at(local.position, p0, p1);
    if (mode == 9u) return tex_gen_noise_at(eye_position, p0, p1);
    if (mode == 10u) return float3(tex_gen_sphere(tex_gen_refracted(view, eye_normal, p0)), 0.0);
    if (mode == 11u) return float3(tex_gen_sphere(tex_gen_refracted(local_view, normalize(local.normal), p0)), 0.0);
    return float3(0.0);
}

#endif
