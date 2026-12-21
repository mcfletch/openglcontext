// Shared light + shadow enums, the scene light-uniform block, and the selection
// object-id encode -- included by both lit fragment shaders (pbr.frag and
// vrml97_lighting.frag) so the two stay in lock-step with the Python that fills
// these uniforms (VRML97ShaderProgram.set_light). The including shader must
// #define MAX_LIGHTS before pulling this in.

// Light types (matches lightType[] uploaded per light)
#define LIGHT_OFF 0
#define LIGHT_DIRECTIONAL 1
#define LIGHT_POINT 2
#define LIGHT_SPOT 3

// Shadow kinds (matches shadowKind[] in the shadow subsystem)
#define SHADOW_SPOT 0
#define SHADOW_DIR  1
#define SHADOW_POINT 2

// Scene lights, eye space (render.blocks.LIGHTS, passes.frameblocks). w=0 directional /
// w=1 positional in lightPosition. MAX_LIGHTS is the length of the arrays in the block,
// which the backend checks against the block's layout when it links the program.
layout(std140) uniform LightBlock {
    int   numLights;
    int   lightType[MAX_LIGHTS];
    vec3  lightColor[MAX_LIGHTS];
    vec4  lightPosition[MAX_LIGHTS];
    vec3  lightDirection[MAX_LIGHTS];
    vec3  lightAttenuation[MAX_LIGHTS];   // constant, linear, quadratic
    float lightAttenuationFloor[MAX_LIGHTS]; // the least divisor: 1 for X3D's lights, ~0 for glTF's
    float lightRange[MAX_LIGHTS];         // KHR_lights_punctual range; 0 = unbounded
    float lightRadius[MAX_LIGHTS];        // VRML97/X3D radius: no light past it; 0 = unbounded
    float lightBeamWidth[MAX_LIGHTS];     // spot inner cone (radians)
    float lightCutOffAngle[MAX_LIGHTS];   // spot outer cone (radians)
    float lightIntensity[MAX_LIGHTS];
    float lightAmbientIntensity[MAX_LIGHTS]; // X3D's ambientIntensity; 0 for glTF's and the headlight
    float lightFacing[MAX_LIGHTS];        // 1: a spot lit by the cosine to its direction, a glowing panel
    vec3  sceneAmbient;
    int   lightsOff;   // one bit for each slot (and each projector and environment scope) the draw is outside of
};

// One light as the lit shaders shade it, in eye space: the members of LightBlock.
struct SceneLight {
    int   kind;
    vec3  color;
    vec3  position;
    vec3  direction;
    vec3  attenuation;
    float attenuationFloor;
    float range;
    float radius;
    float beamWidth;
    float cutOffAngle;
    float intensity;
    float ambientIntensity;
    float facing;
};

SceneLight slotLight(int i) {
    return SceneLight(lightType[i], lightColor[i], lightPosition[i].xyz, lightDirection[i],
                      lightAttenuation[i], lightAttenuationFloor[i], lightRange[i],
                      lightRadius[i], lightBeamWidth[i], lightCutOffAngle[i],
                      lightIntensity[i], lightAmbientIntensity[i], lightFacing[i]);
}

// What walkLight leaves in `light` when it answers false. An out parameter a path
// does not write keeps its value from the iteration before, which holds all of the
// light's members live across the whole walk; writing it first lets them die at
// the end of each iteration.
SceneLight noLight() {
    return SceneLight(0, vec3(0.0), vec3(0.0), vec3(0.0), vec3(0.0), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
}

// Spot cone falloff: KHR_lights_punctual's ramp between the outer cutoff and the
// inner beam, or a facing light's cosine.
float spotAttenuation(SceneLight light, vec3 L) {
    vec3 spotDir = normalize(light.direction);
    float cosA = dot(-L, spotDir);
    // A glowing panel's light: Lambertian, the cosine to the way it faces.
    if (light.facing > 0.5) return max(cosA, 0.0);
    float cutoff = cos(light.cutOffAngle);   // outer cone (half-angle)
    float beam = cos(light.beamWidth);       // inner cone (half-angle)
    // Reference KHR_lights_punctual angular falloff: a clamped linear ramp squared
    // (t*t), not smoothstep -- a slightly crisper edge that matches the sample viewer.
    float t = clamp((cosA - cutoff) / max(beam - cutoff, 1e-4), 0.0, 1.0);
    return t * t;
}

// How much of a light reaches `position` (eye space): its attenuation, the range and radius windows and
// a spot's cone, and `L`, the direction from the point to the light. 0 where the light does not reach.
float attenuationAt(SceneLight light, vec3 position, out vec3 L) {
    float atten = 1.0;
    if (light.kind == LIGHT_DIRECTIONAL) {
        L = normalize(-light.direction);
    } else {
        vec3 lv = light.position - position;
        float dist = length(lv);
        L = lv / max(dist, 1e-4);
        vec3 a = light.attenuation;
        atten = 1.0 / max(a.x + a.y * dist + a.z * dist * dist,
                          max(light.attenuationFloor, 1e-4));
        // KHR_lights_punctual range window: clamp(1-(d/range)^4,0,1)/d^2, applied
        // ONCE (the reference windows the inverse-square a single time, not w*w).
        if (light.range > 0.0) {
            float ratio = dist / light.range;
            ratio *= ratio;
            atten *= clamp(1.0 - ratio * ratio, 0.0, 1.0);
        }
        // VRML97/X3D radius: nothing past it is lit.
        if (light.radius > 0.0 && dist > light.radius) atten = 0.0;
        if (light.kind == LIGHT_SPOT) atten *= spotAttenuation(light, L);
    }
    return atten;
}

// The lights of a fragment, walked one at a time:
//
//     LightWalk walk = walkLights(position);
//     for (int n = 0; n < walk.count; n++) {
//         SceneLight light;
//         int slot;
//         if (!walkLight(walk, n, position, light, slot)) continue;
//
// `slot` is the light's in LightBlock, which a shadow map is found by, or -1.
// A shader compiled with CLUSTERED_LIGHTS walks the lights listed for the
// fragment's cell as well as the slots (_clusters_inc.glsl).
#ifndef CLUSTERED_LIGHTS
#define CLUSTERED_LIGHTS 0
#endif
#if CLUSTERED_LIGHTS
#include "_clusters_inc.glsl"
#else
struct LightWalk {
    int count;
};

LightWalk walkLights(vec3 position) {
    return LightWalk(min(numLights, MAX_LIGHTS));
}

bool walkLight(LightWalk walk, int n, vec3 position, out SceneLight light, out int slot) {
    light = noLight();
    slot = n;
    if (lightType[n] == LIGHT_OFF || (lightsOff & (1 << n)) != 0) return false;
    light = slotLight(n);
    return true;
}
#endif

// The RGBA8 object-id encode is shared with the unlit/point/line shaders too.
#include "_objectid_inc.glsl"
