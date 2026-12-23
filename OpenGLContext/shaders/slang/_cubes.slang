// Reading a cube map at a level found from the neighbouring directions.
//
// A cube read in the lit shader says its level rather than its gradients: NVIDIA's Vulkan driver reads noise from a
// cube sampled with gradients computed per pixel there.  D3D12's FXC accepts either in a loop.

// The mip level a cube map `size` texels across is read at in `direction`, where `across` and `down` are the directions
// of the pixels beside it.  The step between them is measured in texels on the face `direction` is read on, by its largest
// component: the least measure the GL and Vulkan specifications allow an implementation, so the finest level of them.
float cube_level(float3 direction, float3 across, float3 down, float size) {
    float3 extent = abs(direction);
    float3 face = float3(0.0);
    if (extent.x >= extent.y && extent.x >= extent.z) face.x = sign(direction.x);
    else if (extent.y >= extent.z) face.y = sign(direction.y);
    else face.z = sign(direction.z);
    float major = max(dot(direction, face), 1e-6);
    float3 on_face = direction / major;
    float3 step_across = (across - direction) - on_face * dot(across - direction, face);
    float3 step_down = (down - direction) - on_face * dot(down - direction, face);
    float3 widest = max(abs(step_across), abs(step_down));
    float texels = max(widest.x, max(widest.y, widest.z)) / major * 0.5 * size;
    return log2(max(texels, 1e-6));
}
