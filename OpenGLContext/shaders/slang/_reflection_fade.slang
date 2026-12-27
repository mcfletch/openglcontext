// The roughness over which a reflection gives way to the environment's light, as it nears `limit`, the roughness above which there is none
// (reflections.maxRoughness).  Screen-space reflections fade over the last fifth of it.  A traced ray sees what is out of view as well as what is on
// screen, and the environment's light it replaces would otherwise arrive from behind whatever is in the way (the floor under a tyre, whose
// coat is of roughness 0.57), so it is taken whole but for the last twentieth.
#ifndef OGLC_REFLECTION_FADE
#define OGLC_REFLECTION_FADE

// The share of what a ray found that a surface of `roughness` takes.
float reflection_fade(float roughness, float limit, bool traced) {
    return 1.0 - smoothstep((traced ? 0.95 : 0.8) * limit, limit, roughness);
}

// `lit` with the environment's light `specular` replaced by what the rays found: `found` is their mean colour and, in alpha, the share of them
// that met something, `fade` the share of it the surface takes and `weight` how much of it the surface reflects.
float3 reflected_light(float3 lit, float3 specular, float4 found, float fade, float3 weight) {
    return max(lit - clamp(found.a, 0.0, 1.0) * fade * specular + found.rgb * fade * weight, float3(0.0));
}

// The share of the environment's light ambient occlusion may still hide: what no ray found, and where the rays are traced, only the share of
// a surface too rough for one, since a traced ray that found nothing saw the environment.
float unreflected(float4 found, float fade, bool traced) {
    return traced ? 1.0 - fade : 1.0 - clamp(found.a, 0.0, 1.0) * fade;
}

#endif
