// Octahedral coding of a unit vector in two numbers in [-1, 1], the G-buffer's normal attachment: _octahedral_inc.glsl
// in WGSL, and passes/normalcoding.py in NumPy. The attachment is read with textureLoad only: filtering across the
// square's folds gives directions that belong to neither texel.

fn octahedral_fold(code: vec2<f32>) -> vec2<f32> {
    let sign = select(vec2<f32>(-1.0), vec2<f32>(1.0), code >= vec2<f32>(0.0));
    return (vec2<f32>(1.0) - abs(code.yx)) * sign;
}

fn encode_normal_octahedral(normal: vec3<f32>) -> vec2<f32> {
    let n = normal / (abs(normal.x) + abs(normal.y) + abs(normal.z));
    if (n.z >= 0.0) { return n.xy; }
    return octahedral_fold(n.xy);
}

fn decode_normal_octahedral(code: vec2<f32>) -> vec3<f32> {
    var n = vec3<f32>(code, 1.0 - abs(code.x) - abs(code.y));
    if (n.z < 0.0) { n = vec3<f32>(octahedral_fold(n.xy), n.z); }
    return normalize(n);
}
