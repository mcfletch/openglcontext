// What the skeleton compute passes are given (_skeleton_inc.glsl's SkeletonBlock): the character
// package writes a record before each dispatch, and each entry point reads its own members.  The
// record is padded to 32 bytes, the stride of a dynamic uniform offset's smallest step.
struct Skeleton {
    joints_per_figure: i32,
    figures: i32,
    mask_stride: i32,
    target_count: i32,
    // the widest skin, so the grid of the palette pass is rectangular
    joints_per_target: i32,
    pad0: i32,
    pad1: i32,
    pad2: i32,
}

@group(0) @binding(0) var<uniform> skeleton: Skeleton;
