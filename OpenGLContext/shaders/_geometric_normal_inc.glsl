// The normal of the triangle a pixel shows, from the depth about it: the shading normal tilts away from it where a
// normal map or a smoothed vertex normal does.  _geometric_normal.slang in GLSL.  A pass includes this after
// _gbuffer_inc.glsl and declares the sampler sceneDepth.

// The step from `p`, the eye-space point of `pixel`, to its neighbour along `step`, from whichever side of the pixel is
// nearer in depth, so that an edge beside it is not taken for the surface.
vec3 surfaceStep(vec2 texel, ivec2 pixel, ivec2 step, vec3 p) {
    ivec2 limit = textureSize(sceneDepth, 0) - 1;
    ivec2 ahead = clamp(pixel + step, ivec2(0), limit);
    ivec2 behind = clamp(pixel - step, ivec2(0), limit);
    vec3 forward = viewPositionAt((vec2(ahead) + 0.5) * texel, texelFetch(sceneDepth, ahead, 0).r) - p;
    vec3 backward = p - viewPositionAt((vec2(behind) + 0.5) * texel, texelFetch(sceneDepth, behind, 0).r);
    if (ahead == pixel) return backward;
    if (behind == pixel) return forward;
    return abs(forward.z) < abs(backward.z) ? forward : backward;
}

// The triangle's normal at `pixel`, turned to the side `shading` is on; `shading` where the depth gives none.
vec3 geometricNormal(vec2 texel, ivec2 pixel, vec3 p, vec3 shading) {
    vec3 found = cross(surfaceStep(texel, pixel, ivec2(1, 0), p), surfaceStep(texel, pixel, ivec2(0, 1), p));
    if (dot(found, found) < 1e-20) return shading;
    found = normalize(found);
    return dot(found, shading) < 0.0 ? -found : found;
}
