// Reading a cube map at a level found from the neighbouring directions.
//
// A cube read says its level rather than its gradients: NVIDIA's Vulkan driver reads noise from a cube sampled with
// gradients computed per pixel.  D3D12's FXC accepts either in a loop.

// The unit axis of the face `direction` is read on, pointing out of it.
float3 cube_axis(float3 direction) {
    float3 extent = abs(direction);
    if (extent.x >= extent.y && extent.x >= extent.z) return float3(sign(direction.x), 0.0, 0.0);
    if (extent.y >= extent.z) return float3(0.0, sign(direction.y), 0.0);
    return float3(0.0, 0.0, sign(direction.z));
}

// The mip level a cube map `size` texels across is read at in `direction`, where `across` and `down` are the directions
// of the pixels beside it.  The step between them is measured in texels on the face `direction` is read on, by its largest
// component: the least measure the GL and Vulkan specifications allow an implementation, so the finest level of them.
float cube_level(float3 direction, float3 across, float3 down, float size) {
    float3 face = cube_axis(direction);
    float major = max(dot(direction, face), 1e-6);
    float3 on_face = direction / major;
    float3 step_across = (across - direction) - on_face * dot(across - direction, face);
    float3 step_down = (down - direction) - on_face * dot(down - direction, face);
    float3 widest = max(abs(step_across), abs(step_down));
    float texels = max(widest.x, max(widest.y, widest.z)) / major * 0.5 * size;
    return log2(max(texels, 1e-6));
}

// The level a GPU's own cube read takes, from three pixels of a 2x2 quad: `first` is the top left one's direction, and
// `across` and `down` those of the pixels beside and below it.  The face coordinates of all three on the first's face are
// differenced, and the level is that of the longest axis of the ellipse the two differences span.  An AMD GPU (RDNA 3)
// reads at this level, which is within the range the GL and Vulkan specifications allow.
float cube_quad_level(float3 first, float3 across, float3 down, float size) {
    float3 face = cube_axis(first);
    float3 origin = first / max(dot(first, face), 1e-6);
    float3 step_across = across / max(dot(across, face), 1e-6) - origin;
    float3 step_down = down / max(dot(down, face), 1e-6) - origin;
    float xx = dot(step_across, step_across);
    float yy = dot(step_down, step_down);
    float xy = dot(step_across, step_down);
    float longest = 0.5 * (xx + yy + sqrt((xx - yy) * (xx - yy) + 4.0 * xy * xy));
    float texels = sqrt(longest) * 0.5 * size;
    return log2(max(texels, 1e-6));
}
