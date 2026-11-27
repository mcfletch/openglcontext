// What the instanced vegetation programs read besides their textures
// (render.blocks.VEG; the node writes a record before each draw). Every vegetation
// program declares the whole block and reads the members it uses.
layout(std140) uniform VegBlock {
    mat4 uModelView;
    mat4 uProjection;
    vec3 sunDirEye;     // the sun in eye space
    vec3 sunColor;
    vec3 skyAmbient;
    vec3 groundAmbient;
    vec3 uUpEye;        // world +Y in eye space: hemisphere-ambient split axis
    float uWidth;       // a card's width/height aspect
    float uNearFade;    // a card's fade-in and fade-out across eye distance
    float uFarFade;
    float uNearCut;
    float uSunLevel;    // flat sun term for a card set; low for grass
    float uLodStart;    // mesh->impostor cross-fade window, shared by the mesh and the card
    float uLodEnd;
    float uFadeStart;   // dither a clump out across this eye-distance window
    float uFadeEnd;
    float uCutStart;    // dither a clump in across this inner window (uCutEnd <= 0 disables)
    float uCutEnd;
    float uDitherShift; // added to the dither pattern's phase: a frame resolved over time moves it each frame
};
