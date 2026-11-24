// What the skeleton compute programs are given (render.blocks.SKELETON; the skeleton writes a
// record before each dispatch). Each program declares the whole block and reads its own members.
layout(std140) uniform SkeletonBlock {
    int jointsPerFigure;
    int figures;
    int maskStride;
    int targetCount;
    int jointsPerTarget;    // the widest skin, so the grid is rectangular
};
