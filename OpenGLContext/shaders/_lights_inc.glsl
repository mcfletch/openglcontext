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
    vec3  sceneAmbient;
    int   lightsOff;   // one bit for each slot (and each projector and environment scope) the draw is outside of
};

// The RGBA8 object-id encode is shared with the unlit/point/line shaders too.
#include "_objectid_inc.glsl"
