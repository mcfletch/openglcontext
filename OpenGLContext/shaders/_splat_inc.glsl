// What the Gaussian splat program reads besides its textures (render.blocks.SPLAT;
// the node writes a record before each draw).
layout(std140) uniform SplatBlock {
    mat4 uModelView;
    mat4 uProjection;
    mat3 uTurn;                        // the modelview's rotation, its columns unit
    vec2 uViewport;                    // the view's size in pixels
    int uDegree;                       // 0 to 3
    int uHarmonicTexels;
    bool uLinearColour;                // colorSpace LIN_REC709_DISPLAY
    bool uHdrOutput;                   // bloom composites the frame afterwards
    bool uShadeColour;                 // false for the id and depth draws
    uint uObjectId;
};
