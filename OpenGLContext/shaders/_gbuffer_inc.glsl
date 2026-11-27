// Reading the G-buffer a lit pass left (passes/gbuffer.py): view-space positions from the scene's depth and
// the shading normal. A pass declares AoBlock-like uniforms `invProjection` (the inverse of the projection the
// frame was drawn with) and the samplers sceneDepth and gNormal before including this.

vec3 viewPositionAt(vec2 uv, float depth) {
    vec4 p = invProjection * vec4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0);
    return p.xyz / p.w;
}

vec3 viewNormalAt(ivec2 pixel) {
    return decodeNormalOctahedral(texelFetch(gNormal, pixel, 0).rg);
}
