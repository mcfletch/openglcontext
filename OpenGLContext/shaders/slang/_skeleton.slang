// What the skeleton compute passes are given (_skeleton_inc.glsl's SkeletonBlock): the character
// package writes a record before each dispatch, and each entry point reads its own members.  The
// record is 32 bytes, the stride of a dynamic uniform offset's smallest step.
#ifndef OGLC_SKELETON
#define OGLC_SKELETON

struct Skeleton {
    int joints_per_figure;
    int figures;
    int mask_stride;
    int target_count;
    // the widest skin, so the grid of the palette pass is rectangular
    int joints_per_target;
    int pad0;
    int pad1;
    int pad2;
};

[[vk::binding(0, 0)]] ConstantBuffer<Skeleton> skeleton;

#endif
