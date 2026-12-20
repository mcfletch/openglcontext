// The diffuse light of the vertex-lit class (passes/shaderfeatures.py, lighting_class), worked out in the
// vertex stage: pbr.vert includes this where the program has the vertex-lit part, and pbr.frag reads
// what it writes (vLitFront and the others) in place of its own light loop.
//
// Each vertex sums, over the lights that reach it, the radiance each light gives a fragment that faces the
// vertex normal and one that faces away, the light on the fragment's own side and the light through the
// surface from behind it, shadow maps read included (at a point nudged to the side being drawn, as
// the fragment stage does), and the environment's diffuse light from both directions. The fragment stage
// picks the side it is drawing and multiplies by the base colour. There is no specular lobe, and the light of a point the vertices do not bound is the
// interpolation of the vertices' (OpenGLContext.passes.shaderfeatures documents what the class is for).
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

// Each is the sum of radiance over pi, for a fragment on the normal's side (Front) or the other (Back),
// of the light that arrives on its own side (Direct) and the light that arrives from behind it (Through).
out vec3 vLitFrontDirect;
out vec3 vLitFrontThrough;
out vec3 vLitBackDirect;
out vec3 vLitBackThrough;
out vec3 vAmbientFront;  // the environment's irradiance from the normal's side
out vec3 vAmbientBack;   // and from the other

// Light the vertex at eye-space `position` with eye-space unit `normal`.
void vertexLight(vec3 position, vec3 normal) {
    litPosition = position;
    litNormal = normal;
    vec3 frontDirect = vec3(0.0);
    vec3 frontThrough = vec3(0.0);
    vec3 backDirect = vec3(0.0);
    vec3 backThrough = vec3(0.0);
    LightWalk walk = walkLights(position);
    for (int n = 0; n < walk.count; n++) {
        SceneLight light;
        int slot;
        if (!walkLight(walk, n, position, light, slot)) continue;
        vec3 L;
        float atten = attenuationAt(light, position, L);
        if (atten <= 0.0) continue;
        float facing = dot(normal, L);
        float shadeFront = 1.0;
        float shadeBack = 1.0;
        if (slot >= 0) {
            litFront = true;
            shadeFront = shadowOfLight(slot);
            litFront = false;
            shadeBack = shadowOfLight(slot);
        }
        vec3 radiance = light.color * light.intensity * atten;
        frontDirect += radiance * shadeFront * max(facing, 0.0);
        frontThrough += radiance * shadeFront * max(-facing, 0.0);
        backDirect += radiance * shadeBack * max(-facing, 0.0);
        backThrough += radiance * shadeBack * max(facing, 0.0);
    }
    vLitFrontDirect = frontDirect * INV_PI;
    vLitFrontThrough = frontThrough * INV_PI;
    vLitBackDirect = backDirect * INV_PI;
    vLitBackThrough = backThrough * INV_PI;
    vec3 world = mat3(eyeToWorld) * normal;
    vAmbientFront = environmentIrradiance(world);
    vAmbientBack = environmentIrradiance(-world);
}
