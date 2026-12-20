#version 330 core
#extension GL_ARB_shader_draw_parameters : enable
// Minimal depth-only vertex shader for shadow-map passes. Transforms position
// only -- no normals, texcoords, lighting, or PBR work -- so a shadow pass is
// just a vertex transform + depth write. Position uses the same attribute
// location (2) as pbr.vert so the geometry's cached VAO binds unchanged.
// Also the depth pre-pass's program: pbr.vert computes the same value.
invariant gl_Position;

// SHADOW_LAYERS compiles the program that draws a point light's cube in one pass: each instance is drawn six times,
// copy i into layer shadowLayerBase + i. The instance matrix is the caster's world matrix, and shadowViews[i] the view
// of face i, so the product is what a face's own draw puts in its per-instance modelview.
#ifndef SHADOW_LAYERS
#define SHADOW_LAYERS 0
#endif

// Casters drawn with one multi-draw call read their light-space modelview from a record, found by gl_DrawID
// (OpenGLContext/passes/depthruns.py). The pass defines PBR_DRAW_RECORDS as 1 where the driver has shader draw parameters.
#ifndef PBR_DRAW_RECORDS
#define PBR_DRAW_RECORDS 0
#endif

layout(location = 2) in vec3 aPosition;  // required
// Per-instance light-space modelview (divisor 1), locations 5..8; used only when
// instancingEnabled, so an instanced shadow caster writes depth in one draw.
layout(location = 5) in mat4 aInstanceModelView;

#include "_skinning_inc.glsl"
#include "_wave_inc.glsl"

uniform mat4 modelViewMatrix;
uniform mat4 projectionMatrix;
uniform bool instancingEnabled;
#if SHADOW_LAYERS
uniform mat4 shadowViews[6];
uniform int shadowLayerBase;
#endif
#if PBR_DRAW_RECORDS
// Nine RGBA32F texels to a record (the lit program's layout); the modelview is the first four.
uniform samplerBuffer drawRecords;
uniform bool recordsEnabled;
uniform int recordBase;           // the record of the call's first draw
#endif

#include "_clipplane_inc.glsl"

void main() {
    mat4 mv = instancingEnabled ? aInstanceModelView : modelViewMatrix;
#if PBR_DRAW_RECORDS
    if (recordsEnabled) {
        int recordTexel = (recordBase + gl_DrawIDARB) * 9;
        mv = mat4(texelFetch(drawRecords, recordTexel), texelFetch(drawRecords, recordTexel + 1),
                  texelFetch(drawRecords, recordTexel + 2), texelFetch(drawRecords, recordTexel + 3));
    }
#endif
    vec3 position = aPosition;
    applySkin(position);
    vec3 waveNormal = vec3(0.0, 1.0, 0.0);
    applyWave(position, waveNormal);
    vec4 eyePosition = mv * vec4(position, 1.0);
#if SHADOW_LAYERS
    int face = gl_InstanceID % 6;
    eyePosition = shadowViews[face] * eyePosition;
    gl_Layer = shadowLayerBase + face;
#endif
    gl_Position = projectionMatrix * eyePosition;
    clipByPlanes(position);
}
