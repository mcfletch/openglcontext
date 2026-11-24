// What the particle programs read besides their texture (render.blocks.PARTICLE; the
// renderer writes a record before each system it draws). The vertex and the fragment
// stage declare the whole block.
const int MAX_FRAMES = 16;

layout(std140) uniform ParticleBlock {
    mat4 uModelView;
    mat4 uProjection;
    mat3 uNormalMatrix;               // the system's frame's normals into eye space
    vec3 uPointSize;                  // pixels: scale, least, most
    vec3 uPointAttenuation;           // constant, linear, quadratic in eye distance
    vec3 uEmissive;
    vec3 uSpecular;
    vec3 uTexRows[2];                 // the texture transform's rows for s and t
    vec4 uStartColor;
    vec4 uEndColor;
    vec2 uFrames[MAX_FRAMES * 4];     // lower left, lower right, upper right, upper left
    vec2 uSize;                       // width and height in world units
    vec2 uSizeRange;                  // size multiplier at birth, at death
    vec2 uViewport;                   // pixels, width and height
    int uShape;
    int uFrameCount;                  // 0: the quad's own texture coordinates
    float uLineWidth;                 // pixels; a strip where above 1
    bool uHasTexture;
    bool uRound;
    bool uLit;
    float uCutoff;                    // fragments at or below this alpha are discarded
    float uAmbientIntensity;
    float uShininess;
};
