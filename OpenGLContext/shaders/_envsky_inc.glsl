// The analytic environment the lit shaders use where there is no probe, in the fragment stage (pbr.frag)
// and in the vertex stage of the vertex-lit class (_vertexlit_inc.glsl).

// Cheap analytic environment (a sky/ground gradient) standing in for an IBL
// probe, so metals reflect *something* and read as metal rather than plastic.
// (Full image-based lighting is a later phase.)
vec3 envColor(vec3 dir) {
    // High-contrast neutral studio (matches ibl_env.frag's base gradient): bright
    // top, dark floor, so metals show a bright-on-dark reflection (reads as metal)
    // rather than a flat even tint. Neutral hue keeps gold reading as gold.
    float t = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 sky = vec3(0.55, 0.56, 0.58);
    vec3 horizon = vec3(0.32, 0.32, 0.33);
    vec3 ground = vec3(0.03, 0.03, 0.03);
    vec3 c = mix(horizon, sky, smoothstep(0.45, 1.0, t));
    c = mix(c, ground, smoothstep(0.45, 0.0, t));
    return c;
}
