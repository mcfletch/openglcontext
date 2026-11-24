// What the terrain splat program reads besides its textures (render.blocks.GROUND;
// the ground writes a record before each patch it draws).
layout(std140) uniform GroundBlock {
    mat4 uModel;            // where the world puts the mesh
    mat4 uModelView;
    mat4 uProjection;
    mat3 uNormalMatrix;     // world-normal -> eye-normal
    vec3 sunDirEye;         // normalized, eye space (the direction from the surface to the sun is its negative)
    vec3 sunColor;
    vec3 skyColor;          // hemispheric ambient (up)
    vec3 groundAmbient;     // hemispheric ambient (down)
    vec2 worldMin;          // terrain XZ origin
    vec2 worldSize;         // terrain XZ size
    int numLayers;
    float detailScale;      // detail-texture repeats per world unit
    float macroScale;       // second, larger tiling to break repetition
    float normalStrength;
};
