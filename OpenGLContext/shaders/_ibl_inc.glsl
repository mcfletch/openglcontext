// What the image-based-light convolutions read besides their textures
// (render.blocks.IBL; OpenGLContext.passes.ibl writes a record before each face).
//   envTurn, envScale  the environment cube read turned and scaled
//   faceIndex          the output face: 0=+X 1=-X 2=+Y 3=-Y 4=+Z 5=-Z
//   roughness          the prefilter's perceptual roughness
//   envResolution      face size of envMap, for the prefilter's mip selection
//   envLod             the light's mip level a resample reads
layout(std140) uniform IblBlock {
    mat3 envTurn;
    vec3 envScale;
    int faceIndex;
    float roughness;
    float envResolution;
    float envLod;
};
