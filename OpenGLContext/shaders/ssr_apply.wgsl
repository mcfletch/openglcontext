// Reflections applied to a lit frame: ssr_apply.frag in WGSL (passes/webgpureflections.py). Where the filtered rays cover a pixel, the
// part of its image-based specular light they cover is replaced by what they found, which the specular lobe weights as it weights the
// environment. What is left of the image-based specular light is written for ambient occlusion to scale: a reflection of the scene
// is not occluded.
//
// The module is fullscreen.wgsl and this file. The filtered rays are the scene's size and their rows run from the top, as the other textures' do.

struct Ssr {
    inverse_projection: mat4x4<f32>,
    projection: mat4x4<f32>,
    eye_to_previous: mat4x4<f32>,
    params: vec4<f32>,
    sizes: vec4<f32>,
    history: vec4<f32>,
}

@group(0) @binding(0) var<uniform> ssr: Ssr;
@group(1) @binding(0) var scene: texture_2d<f32>;
@group(1) @binding(1) var g_surface: texture_2d<f32>;
@group(1) @binding(2) var g_specular: texture_2d<f32>;
@group(1) @binding(3) var g_weight: texture_2d<f32>;
@group(1) @binding(4) var reflection: texture_2d<f32>;

struct Applied {
    @location(0) colour: vec4<f32>,
    @location(1) specular: vec4<f32>,
}

@fragment
fn apply_fragment(input: Screen) -> Applied {
    let texel = vec2<i32>(input.clip.xy);
    let colour = textureLoad(scene, texel, 0);
    let surface = textureLoad(g_surface, texel, 0);
    let specular = textureLoad(g_specular, texel, 0).rgb;
    let kind = surface.b * 255.0;
    var out: Applied;
    if (kind < 0.5 || kind > 4.5) {
        out.colour = colour;
        out.specular = vec4<f32>(specular, 1.0);
        return out;
    }
    // Reflections fade out over the last fifth of the roughness they are asked for.
    let fade = 1.0 - smoothstep(0.8 * ssr.params.x, ssr.params.x, surface.r);
    let found = textureLoad(reflection, texel, 0);
    let coverage = clamp(found.a, 0.0, 1.0) * fade;
    let weight = textureLoad(g_weight, texel, 0).rgb;
    let result = colour.rgb - coverage * specular + found.rgb * fade * weight;
    out.colour = vec4<f32>(max(result, vec3<f32>(0.0)), colour.a);
    out.specular = vec4<f32>((1.0 - coverage) * specular, 1.0);
    return out;
}
