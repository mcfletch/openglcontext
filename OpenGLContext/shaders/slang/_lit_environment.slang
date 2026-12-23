// What a lit surface reads of its surroundings: the analytic sky and the probe, planar reflections, zones and the
// backdrop behind a transmissive surface.
#ifndef OGLC_LIT_ENVIRONMENT
#define OGLC_LIT_ENVIRONMENT
#include "_lit_frame.slang"
#include "_lit_colour.slang"
#include "_environment.slang"
#include "_lit_probegrid.slang"
#include "_lit_scatter.slang"

// --- The light-probe grid: _probegrid_inc.glsl's use of it -------------------------------------------

// The share of the diffuse light the grid may replace: a zone's captured probe keeps its own part.
float probe_grid_share() {
    return clamp(1.0 - (zone_all - zone_scene), 0.0, 1.0);
}

// The grid's light from the direction `r`, as blurred as the probes' cosine lobe, by the share of the fragment the grid covers: what a
// surface reflects where there is no environment.
float3 probe_grid_reflected(float3 world, float3 r) {
    float share = probe_grid_coverage(world) * probe_grid_share();
    return share > 0.0 ? share * probe_grid_intensity() * probe_grid_diffuse(world, r) : float3(0.0);
}

// --- Planar reflections: pbr.frag's planarSample and planarReflected ----------------------------------

// The mirror the draw being shaded reads, 0 for a draw that is not one.
static uint mirror_slot = 0u;

// The roughness that reads the most blurred level (reflection.ROUGHEST).
static const float PLANAR_ROUGHEST = 0.6;

// The mirrored scene at this fragment, alpha 0 where there was nothing to mirror or the fragment falls outside the tile.  The lookup
// is pushed by how far `n` tilts from the mirror's plane, and read from a blurred level for a rough surface.
float4 planar_sample(float3 eye, float3 n, float rough) {
    if (mirror_slot == 0u) return float4(0.0);
    MirrorState mirror = mirror_states[mirror_slot];
    float4 clip = mul(mirror.to_clip, mul(frame.eye_to_world, float4(eye, 1.0)));
    if (clip.w <= 0.0) return float4(0.0);
    float2 uv = (clip.xy / clip.w) * mirror.tile.xy + mirror.tile.zw;
    if (any(uv < mirror.bounds.xy) || any(uv > mirror.bounds.zw)) return float4(0.0);
    // the plane's normal from world to eye space, by the transpose of the eye-to-world rotation
    float3 level = normalize(mul(mirror.normal.xyz, (float3x3)frame.eye_to_world));
    if (dot(level, n) < 0.0) level = -level;
    uv = clamp(uv + (n - level).xy * mirror.normal.w * 2.0 * mirror.tile.xy, mirror.bounds.xy, mirror.bounds.zw);
    float lod = mirror.flags.z * clamp(rough / PLANAR_ROUGHEST, 0.0, 1.0);
    return planar_atlas.SampleLevel(environment_sampler, uv, lod);
}

// The environment a surface reflects: the mirrored scene where there was something to mirror and `probe` where there was not, less what
// a mirror does not reflect; any other surface, the probe.  The atlas holds colour already multiplied by the exposure.
float3 planar_reflected(float3 eye, float3 probe, float3 n, float rough) {
    if (mirror_slot == 0u) return probe;
    float4 mirrored = planar_sample(eye, n, rough);
    return mirror_states[mirror_slot].flags.y * lerp(probe, mirrored.rgb / max(frame.display.x, 1e-6), mirrored.a);
}

// The specular light a surface reflects, where `surroundings` is what it reflects of the environment, a lightmap and the light grid, and
// `weight` its split-sum reflectance: a mirror's picture of the scene, and `surroundings` where the picture has nothing; any other surface,
// `surroundings`.  The atlas holds colour already multiplied by the exposure.
float3 mirror_reflected(float3 eye, float3 surroundings, float3 weight, float3 n, float rough) {
    if (mirror_slot == 0u) return surroundings;
    float4 mirrored = planar_sample(eye, n, rough);
    return mirror_states[mirror_slot].flags.y * lerp(surroundings, mirrored.rgb / max(frame.display.x, 1e-6) * weight, mirrored.a);
}

// --- KHR_materials_transmission ---

// The backdrop at the screen position of the eye-space point `at`, as light before the exposure, which the lit surface
// multiplies its colour by.  A frame drawn as linear HDR for the bloom composite holds the exposed light; a frame drawn
// for the display holds it through the tone curve and encoded, which untoned() takes back out.
float3 backdrop_at(float3 at, float mip) {
    float4 clip = mul(frame.projection, float4(at, 1.0));
    float2 ndc = clip.xy / clip.w;
    float2 pixel = frame.area.xy + float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5) * frame.area.zw;
    float2 uv = clamp(pixel / frame.target_size.xy, float2(0.0), float2(1.0));
    float3 texel = backdrop_map.SampleLevel(environment_sampler, uv, mip).rgb;
    float3 light = frame.extras.w > 0.5 ? texel : untoned(texel);
    return light / max(frame.display.x, 1e-6);
}

// KHR_materials_volume thickness as drawn by a front-facing glass fragment at `eye`: the declared thickness, or the distance to the
// nearest back face of the frame's glass behind the fragment where that is less (webgpuglass.measured_thickness).  The back faces
// are in the scatter buffer's binding; a pixel where none was drawn, and one whose recorded face is nearer than the fragment, keep
// the declared thickness.
float measured_thickness(float declared, float3 eye) {
    float4 clip = mul(frame.projection, float4(eye, 1.0));
    float4 back = scatter_load(clip.xy / clip.w * 0.5 + float2(0.5));
    if (back.w <= 0.0 || back.z >= eye.z) return declared;
    return min(declared, distance(back.xyz, eye));
}

// What a ray through the surface brings, the backdrop read where the refracted ray leaves a volume `thickness` deep (in world
// units), blurred by roughness and the index of refraction, tinted by the albedo and the volume's Beer-Lambert absorption, and
// weighted by the light the surface did not reflect.
float3 transmitted_light(float3 n, float3 v, float3 eye, float3 albedo, float roughness,
                         float3 f0, float f90, float n_dot_v, float thickness) {
    float ior = mapping.glass.y;
    float3 absorption = float3(1.0);
    if (mapping.attenuation.w > 0.0) {
        float3 sigma = -log(clamp(mapping.attenuation.rgb, float3(1e-4), float3(1.0))) / mapping.attenuation.w;
        absorption = exp(-sigma * thickness);
    }
    uint width, height, levels;
    backdrop_map.GetDimensions(0, width, height, levels);
    float mip = roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * float(levels - 1u);
    float3 behind;
    float dispersion = mapping.glass.w;
    if (dispersion > 0.0) {
        float half_spread = (ior - 1.0) * 0.025 * dispersion;
        float3 iors = float3(ior - half_spread, ior, ior + half_spread);
        for (int c = 0; c < 3; c++) {
            float3 refracted = refract(-v, n, 1.0 / max(iors[c], 1.0001));
            behind[c] = backdrop_at(eye + refracted * max(thickness, 1e-3), mip)[c];
        }
    } else {
        float3 refracted = refract(-v, n, 1.0 / max(ior, 1.0001));
        behind = backdrop_at(eye + refracted * max(thickness, 1e-3), mip);
    }
    float2 table = env_brdf_approx(n_dot_v, roughness);
    float3 reflected = f0 * table.x + f90 * table.y;
    return behind * albedo * absorption * (float3(1.0) - reflected);
}

#endif
