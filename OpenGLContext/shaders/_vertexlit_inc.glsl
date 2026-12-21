// The diffuse light of the vertex-lit class (passes/shaderfeatures.py, lighting_class), worked out in the
// vertex stage: pbr.vert includes this where the program has the vertex-lit part, and pbr.frag reads
// what it writes (vLitOnNormal and the others) in place of its own light loop.
//
// Each vertex sums, over the lights that reach it, the radiance each light gives a face on the side of
// the vertex normal and on the other side, shadow maps read included (once a light, at a point nudged toward
// the light), and the environment's diffuse light from both directions. The fragment stage picks the side it
// is drawing, takes the light on that side as direct light and the light on the other as diffuse transmission,
// and multiplies by the base colour. There is no specular lobe, and the light of a point the vertices do not
// bound is the interpolation of the vertices' (docs/renderpasses.rst#vertex-lit documents what the class is for).
//
// The lights, the shadow maps and the environment are the fragment stage's own declarations, so a
// uniform is declared here as pbr.frag declares it.

#ifndef MAX_LIGHTS
#define MAX_LIGHTS 8
#endif
#ifndef MAX_SHADOW_LIGHTS
#define MAX_SHADOW_LIGHTS 4
#endif
#ifndef MAX_CASCADES
#define MAX_CASCADES 4
#endif
#ifndef PBR_ZONE_PROBES
#define PBR_ZONE_PROBES 0
#endif

#include "_lights_inc.glsl"
#include "_common_inc.glsl"
#include "_envsky_inc.glsl"

uniform mat4 eyeToWorld;

// The point and normal being lit and the side of the surface, which the shadow maps are read at (_shadow_inc.glsl).
vec3 litPosition = vec3(0.0);
vec3 litNormal = vec3(0.0, 0.0, 1.0);
bool litFront = true;
#define SHADOW_FRONT_FACING litFront
#define SHADOW_POSITION litPosition
#define SHADOW_NORMAL litNormal
#define SHADOW_NOISE_COORD (litPosition.xy * 64.0)
bool viewCascadesByFit() { return false; }
#include "_shadow_inc.glsl"

// The environment, as pbr.frag reads it (zones are not read by this class).
uniform int iblModeSet;
#define ENVIRONMENT_SCOPE_BIT 24
#define iblMode (((lightsOff >> ENVIRONMENT_SCOPE_BIT) & 1) != 0 ? 0 : iblModeSet)
uniform float iblIntensity;
uniform float iblFill;
uniform mat4 envTurn;
#if PBR_ZONE_PROBES
uniform samplerCubeArray irradianceMap;
vec3 probeIrradiance(vec3 d) { return texture(irradianceMap, vec4(mat3(envTurn) * d, 0.0)).rgb; }
#else
uniform samplerCube irradianceMap;
vec3 probeIrradiance(vec3 d) { return texture(irradianceMap, mat3(envTurn) * d).rgb; }
#endif

// The environment's diffuse irradiance from world direction `d`, as pbr.frag's envIrradiance gives it
// where no zone is in play.
vec3 environmentIrradiance(vec3 d) {
    if (iblMode == 2) return probeIrradiance(d) * iblFill * iblIntensity;
    if (iblMode == 1) return envColor(d) * iblIntensity * iblFill;
    return sceneAmbient;
}

// The sum of radiance over pi of the lights on the normal's side (vLitOnNormal) and on the other (vLitOnOther). A
// fragment on the normal's side is lit directly by the first and through the face by the second; a fragment on the
// other side by the reverse. A light's shadow map is read once, at the vertex offset toward the light, which is the
// side the light's energy enters the face by whichever side the fragment is on.
out vec3 vLitOnNormal;
out vec3 vLitOnOther;
out vec3 vAmbientFront;  // the environment's irradiance from the normal's side
out vec3 vAmbientBack;   // and from the other

// Light the vertex at eye-space `position` with eye-space unit `normal`.
void vertexLight(vec3 position, vec3 normal) {
    litPosition = position;
    litNormal = normal;
    vec3 onNormal = vec3(0.0);
    vec3 onOther = vec3(0.0);
    LightWalk walk = walkLights(position);
    for (int n = 0; n < walk.count; n++) {
        SceneLight light;
        int slot;
        if (!walkLight(walk, n, position, light, slot)) continue;
        vec3 L;
        float atten = attenuationAt(light, position, L);
        if (atten <= 0.0) continue;
        float facing = dot(normal, L);
        float shade = 1.0;
        if (slot >= 0) {
            litFront = facing >= 0.0;
            shade = shadowOfLight(slot);
        }
        vec3 radiance = light.color * light.intensity * atten * shade;
        onNormal += radiance * max(facing, 0.0);
        onOther += radiance * max(-facing, 0.0);
    }
    vLitOnNormal = onNormal * INV_PI;
    vLitOnOther = onOther * INV_PI;
    vec3 world = mat3(eyeToWorld) * normal;
    vAmbientFront = environmentIrradiance(world);
    vAmbientBack = environmentIrradiance(-world);
}
