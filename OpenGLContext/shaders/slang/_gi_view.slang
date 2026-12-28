// What the traced bounce light's passes (passes/device/raybounce.py) are asked for beside the camera's and the frame's blocks, and where a
// texel of the irradiance cache's atlas is in the world.  The atlas has six texels for each probe of a grid about the camera, a cell of the
// grid being a place in the world whose texels are those its coordinates wrap to.
#ifndef OGLC_GI_VIEW
#define OGLC_GI_VIEW

struct GiView {
    // x: the rays a pixel, y: the intensity, z: the side of a cell of the cache in metres, w: the emissive channel from which a shape's lamps give its light, 0 for none
    float4 params;
    // xyz: the first cell of the window of the cache, w: 1 where the cache of the frame before can be read
    float4 window;
    // xyz: the first cell of that window a frame before, w: the weight of a new sample of a probe
    float4 before;
    // xyz: the cells of the window each way, w: the path length of the reference trace, 0 for the cache
    float4 dims;
    // x: the distance in metres beyond which a pixel takes the cache's light in place of rays, 0 for never, y: the frames between the updates of a
    // probe of the cache (1 for every frame), z: which of them this frame is, w: the number of the first ray a pixel sends this frame
    float4 far;
    // x: the frame's number as a lookup marks the probes it reads with, y: the frames a probe counts as in use after such a lookup, 0 where every
    // probe is updated alike, z: the frames between the updates of a probe that is not in use, w: what x wraps at
    float4 marking;
};

// The binding of group 2 the block is at: after the hit bindings of passes/device/rayreflections.py, or where a module that has more of its own
// puts it.
#ifndef GI_VIEW_BINDING
#define GI_VIEW_BINDING 13
#endif
[[vk::binding(GI_VIEW_BINDING, 2)]] ConstantBuffer<GiView> gi_view;

float3 positive_modulo(float3 value, float3 span) {
    return value - span * floor(value / span);
}

// The cell of the window that the texel `texel` of the atlas is of, and the face of its probe.
float3 cell_of_texel(int2 texel, out int face) {
    float3 dims = gi_view.dims.xyz;
    int rows = int(dims.z);
    face = texel.x % 6;
    float3 wrapped = float3(float(texel.x / 6), float(texel.y / rows), float(texel.y % rows));
    float3 first = gi_view.window.xyz;
    return first + positive_modulo(wrapped - first, dims);
}

// Where in its cell a probe is, as a share of the cell on each axis: a centimetre or two off the middle of a cell of 1 m.  The middle of such a
// cell is at a half metre, where walls often are, and whether a ray from a probe in the plane of a wall meets that wall is rounding, which
// differs between devices.  A room with walls at whole metres is lit most evenly from the middle of its cells, so the probes stay near it.
// The three shares differ, so that a plane at 45 degrees through a cell's corners has no probe in it either.
static const float3 PROBE_PLACE = float3(0.5137, 0.5173, 0.5111);

// The place in the world of the probe of `cell`.
float3 probe_centre(float3 cell) {
    return (cell + PROBE_PLACE) * gi_view.params.z;
}

// The axis the face `face` of a probe faces along: +x, -x, +y, -y, +z, -z.
float3 face_axis(int face) {
    float3 axis = float3(0.0);
    axis[face / 2] = (face % 2 == 0) ? 1.0 : -1.0;
    return axis;
}

#endif
