// The roughness over which a reflection gives way to the environment's light, as it nears `limit`, the roughness above which there is none
// (ssrMaxRoughness).  Screen-space reflections fade over the last fifth of it.  A traced ray sees what is out of view as well as what is on
// screen, and the environment's light it replaces would otherwise arrive from behind whatever is in the way (the floor under a tyre, whose
// coat is of roughness 0.57), so it is taken whole but for the last twentieth.
#ifndef OGLC_REFLECTION_FADE
#define OGLC_REFLECTION_FADE

// The share of what a ray found that a surface of `roughness` takes.
float reflection_fade(float roughness, float limit, bool traced) {
    return 1.0 - smoothstep((traced ? 0.95 : 0.8) * limit, limit, roughness);
}

#endif
