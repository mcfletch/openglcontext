// Octahedral coding of a unit vector in two numbers in [-1, 1], the G-buffer's normal attachment: _octahedral_inc.glsl
// and passes/normalcoding.py in NumPy. The attachment is read texel by texel only: filtering across the
// square's folds gives directions that belong to neither texel.
#ifndef OGLC_OCTAHEDRAL
#define OGLC_OCTAHEDRAL

float2 octahedral_fold(float2 code) {
    float2 sign = select(code >= float2(0.0), float2(1.0), float2(-1.0));
    return (float2(1.0) - abs(code.yx)) * sign;
}

float2 encode_normal_octahedral(float3 normal) {
    float3 n = normal / (abs(normal.x) + abs(normal.y) + abs(normal.z));
    if (n.z >= 0.0) return n.xy;
    return octahedral_fold(n.xy);
}

float3 decode_normal_octahedral(float2 code) {
    float3 n = float3(code, 1.0 - abs(code.x) - abs(code.y));
    if (n.z < 0.0) n = float3(octahedral_fold(n.xy), n.z);
    return normalize(n);
}

#endif
