// The G-buffer a layer that draws with a shader of its own (terrain, vegetation) leaves for the screen-space passes
// (passes/webgpugbuffer.py): _layer_gbuffer_inc.glsl in WGSL, written by the layer's `*_gbuffer` fragment entries in the pass
// that draws the frame's opaque surfaces again.  The module this is joined to also joins octahedral.wgsl.
//
// `albedo` is the surface's linear colour, `ambient` the ambient light it was lit with, already multiplied by the frame's
// exposure as it enters the colour, `normal` the eye-space shading normal.  A layer's surface is non-metallic and static and
// has no specular light of its own to occlude.
struct LayerGBuffer {
    @location(0) colour: vec4<f32>,
    @location(1) normal: vec4<f32>,
    @location(2) surface: vec4<f32>,
    @location(3) diffuse: vec4<f32>,
    @location(4) specular: vec4<f32>,
    @location(5) weight: vec4<f32>,
}

// The surface class of an opaque surface: 1, over 255 as the 8-bit attachment holds it.
const LAYER_SURFACE_CLASS = 1.0 / 255.0;

fn layer_gbuffer(normal: vec3<f32>, roughness: f32, albedo: vec3<f32>, ambient: vec3<f32>) -> LayerGBuffer {
    var out: LayerGBuffer;
    out.colour = vec4<f32>(albedo, 1.0);
    out.normal = vec4<f32>(encode_normal_octahedral(normal), 0.0, 1.0);
    out.surface = vec4<f32>(roughness, 0.0, LAYER_SURFACE_CLASS,
                            clamp(dot(albedo, vec3<f32>(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    out.diffuse = vec4<f32>(ambient, 1.0);
    out.specular = vec4<f32>(0.0, 0.0, 0.0, 1.0);
    out.weight = vec4<f32>(0.0, 0.0, 0.0, 1.0);
    return out;
}
