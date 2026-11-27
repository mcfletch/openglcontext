// Octahedral coding of a unit vector in two numbers in [-1, 1], the G-buffer's normal
// attachment (passes/normalcoding.py is the same arithmetic in NumPy). The attachment is sampled
// with nearest filtering only: filtering across the square's folds gives directions that belong
// to neither texel.

vec2 octahedralFold(vec2 code) {
    return (1.0 - abs(code.yx)) * vec2(code.x >= 0.0 ? 1.0 : -1.0, code.y >= 0.0 ? 1.0 : -1.0);
}

vec2 encodeNormalOctahedral(vec3 n) {
    n /= abs(n.x) + abs(n.y) + abs(n.z);
    return n.z >= 0.0 ? n.xy : octahedralFold(n.xy);
}

vec3 decodeNormalOctahedral(vec2 code) {
    vec3 n = vec3(code, 1.0 - abs(code.x) - abs(code.y));
    if (n.z < 0.0) {
        n.xy = octahedralFold(n.xy);
    }
    return normalize(n);
}
