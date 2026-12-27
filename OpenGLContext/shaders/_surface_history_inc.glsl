// The frame before, read from the texels that show the pixel's own surface.  _surface_history.slang and _history_uv.slang
// in GLSL.  A pass includes this after declaring the samplers `previous` (what the frame before wrote) and `previousGuide`
// (the distance in front of the eye of each of its texels, 0 for no surface).

#include "_screen_constants_inc.glsl"

// The texture coordinate in a half-size target `halfSize` texels of the point the frame before drew at `previousUv`, where
// `sceneTexel` is one texel of the scene.  A texel of the target is the sample of the first pixel of its 2 x 2 block, so the
// point is half a scene pixel below and to the left of where the texel holds it.
vec2 historyUv(vec2 previousUv, vec2 sceneTexel, ivec2 halfSize) {
    return (previousUv / sceneTexel + 0.5) / (2.0 * vec2(halfSize));
}

// How far a texel's distance may be from the one expected: what one texel of the surface at its slant (the eye-space normal
// `n`, a texel `footprint` metres wide) moves the distance by, and a share of the distance.
float historyTolerance(float expected, float footprint, vec3 n) {
    float slope = min(length(n.xy) / max(abs(n.z), 0.2), HISTORY_STEEPEST);
    return HISTORY_SHARE * expected + HISTORY_METRES + HISTORY_SLANT * footprint * slope;
}

// The frame before's value at `at`: the bilinear mean of the four texels about it whose distance the frame before was
// within `tolerance` of `expected`.  `found` says whether any texel counted.
vec4 historyAt(vec2 at, float expected, float tolerance, out bool found) {
    ivec2 size = textureSize(previousGuide, 0);
    // An orthographic projection has 1 for every w, which says nothing of the distance.
    bool orthographic = abs(expected - 1.0) < 1e-5;
    vec2 position = at * vec2(size) - 0.5;
    ivec2 base = ivec2(floor(position));
    vec2 fraction = position - vec2(base);
    vec4 sum = vec4(0.0);
    float total = 0.0;
    for (int i = 0; i < 4; ++i) {
        ivec2 offset = ivec2(i & 1, i >> 1);
        ivec2 texel = base + offset;
        if (any(lessThan(texel, ivec2(0))) || any(greaterThanEqual(texel, size))) continue;
        float then = texelFetch(previousGuide, texel, 0).r;
        if (then <= 0.0 || (!orthographic && abs(then - expected) > tolerance)) continue;
        float weight = (offset.x == 1 ? fraction.x : 1.0 - fraction.x) * (offset.y == 1 ? fraction.y : 1.0 - fraction.y) + 1e-4;
        sum += weight * texelFetch(previous, texel, 0);
        total += weight;
    }
    found = total > 0.0;
    return found ? sum / total : vec4(0.0);
}
