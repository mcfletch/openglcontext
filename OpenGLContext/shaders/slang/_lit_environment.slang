// What a lit surface reads of its surroundings: the analytic sky and the probe, planar reflections, zones and the
// backdrop behind a transmissive surface.
#ifndef OGLC_LIT_ENVIRONMENT
#define OGLC_LIT_ENVIRONMENT
#include "_lit_frame.slang"
#include "_lit_colour.slang"

// --- The analytic sky: pbr.frag's envColor, envBRDFApprox and iblMode 1 ----------

// A neutral studio: bright above, dark below, so a metal reflects a bright-on-dark sky.
float3 env_color(float3 dir) {
    float t = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    float3 sky = float3(0.55, 0.56, 0.58);
    float3 horizon = float3(0.32, 0.32, 0.33);
    float3 ground = float3(0.03, 0.03, 0.03);
    float3 c = lerp(horizon, sky, smoothstep(0.45, 1.0, t));
    c = lerp(c, ground, smoothstep(0.45, 0.0, t));
    return c;
}

// Karis' approximation of the split-sum scale and bias.
float2 env_brdf_approx(float n_dot_v, float rough) {
    float4 c0 = float4(-1.0, -0.0275, -0.572, 0.022);
    float4 c1 = float4(1.0, 0.0425, 1.04, -0.04);
    float4 r = rough * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * n_dot_v)) * r.x + r.y;
    return float2(-1.04, 1.04) * a004 + r.zw;
}

// --- The environment a surface reads: pbr.frag's envIrradiance and envRadiance, for a world direction ---

// Whether the draw being shaded is outside the group of an EnvironmentLight whose `global` is false, which
// pbr.frag's `iblMode` reads from the `lightsOff` bit ENVIRONMENT_SCOPE_BIT.  Set at the top of `shade`.
static bool environment_scoped_out = false;

// The environment mode of the draw: the frame's (0 off, 1 the analytic sky, 2 the probe), or 0 where the draw is
// outside the scope of the environment light.
float ibl_mode() {
    if (environment_scoped_out) return 0.0;
    return frame.ibl.x;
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

// --- Zones: _zone_inc.glsl ----------------------------------------------------------------------

// The zones reaching the draw being shaded, and the share of the environment each layer and the scene's own have at the fragment.
static uint zone_slot = 0u;
static uint zone_count = 0u;
static float zone_share[4] = {0.0, 0.0, 0.0, 0.0};
static float zone_scene = 1.0;
static float zone_all = 1.0;

// The signed distance from the shape of layer `i` to `p`, a point in the shape's own frame.
float zone_distance(uint i, float3 p) {
    float4 s = zone_states[zone_slot].shape[i];
    int kind = int(zone_states[zone_slot].kinds[i] + 0.5);
    if (kind == 1) {
        float3 q = abs(p) - s.xyz;
        return length(max(q, float3(0.0))) + min(max(q.x, max(q.y, q.z)), 0.0);
    }
    if (kind == 2) return length(p) - s.x;
    if (kind == 3) {
        float k0 = length(p / s.xyz);
        float k1 = length(p / (s.xyz * s.xyz));
        if (k1 > 1e-6) return k0 * (k0 - 1.0) / k1;
        return -min(s.x, min(s.y, s.z));
    }
    float r1 = s.x;
    float r2 = s.y;
    float h = s.z;
    float2 q = float2(length(p.xz), p.y);
    if (kind == 4) {
        q.y = q.y + 0.5 * h;
        float b = (r1 - r2) / max(h, 1e-6);
        if (abs(b) >= 1.0) return length(q - float2(0.0, r1 >= r2 ? 0.0 : h)) - max(r1, r2);
        float a = sqrt(1.0 - b * b);
        float k = dot(q, float2(-b, a));
        if (k < 0.0) return length(q) - r1;
        if (k > a * h) return length(q - float2(0.0, h)) - r2;
        return dot(q, float2(a, b)) - r1;
    }
    float half_h = 0.5 * h;
    float2 k1 = float2(r2, half_h);
    float2 k2 = float2(r2 - r1, 2.0 * half_h);
    float2 ca = float2(q.x - min(q.x, q.y < 0.0 ? r1 : r2), abs(q.y) - half_h);
    float2 cb = q - k1 + k2 * clamp(dot(k1 - q, k2) / max(dot(k2, k2), 1e-12), 0.0, 1.0);
    float sign_of = cb.x < 0.0 && ca.y < 0.0 ? -1.0 : 1.0;
    return sign_of * sqrt(min(dot(ca, ca), dot(cb, cb)));
}

// A surface within this many metres outside a zone with no blend is in it (`zones.EDGE`): a floor lying on the zone's bottom face
// is at a distance of rounding noise from it.
static const float ZONE_EDGE = 0.002;

// One on and inside the surface of layer `i`, nought `blend` metres out.
float zone_weight(uint i, float3 world) {
    if (zone_states[zone_slot].kinds[i] < 0.5) return 1.0;
    float3 p = mul(zone_states[zone_slot].to_local[i], float4(world, 1.0)).xyz;
    float d = zone_distance(i, p);
    float blend = zone_states[zone_slot].light[i].y;
    if (blend <= 0.0) return d <= ZONE_EDGE ? 1.0 : 0.0;
    return 1.0 - smoothstep(0.0, blend, d);
}

// Every layer's share at this fragment, each laid over the ones below it by its weight.  `probes` says whether a layer's own probe
// can be read; where it cannot, the layer reads the scene's environment at its own intensity.
void zone_shares(float3 world, bool probes) {
    zone_scene = 1.0;
    zone_all = 1.0;
    zone_count = uint(zone_states[zone_slot].count.x + 0.5);
    if (zone_count == 0u) return;
    float left = 1.0;
    float scene = 0.0;
    float own = 0.0;
    for (int k = 3; k >= 0; k--) {
        uint i = uint(k);
        zone_share[i] = 0.0;
        if (i >= zone_count) continue;
        float share = zone_weight(i, world) * left;
        left = left - share;
        float4 light = zone_states[zone_slot].light[i];
        float scaled = share * light.x;
        if (light.z < -1.5) continue;
        if (light.z < -0.5 || !probes) {
            scene = scene + scaled;
        } else {
            zone_share[i] = scaled;
            own = own + scaled;
        }
    }
    zone_scene = scene + left;
    zone_all = zone_scene + own;
}

// The probe layer of zone layer `i`.
float zone_probe(uint i) {
    return float(int(zone_states[zone_slot].light[i].z + 0.5));
}

// The diffuse light arriving from `d`: the probe as the zones this fragment is in make it, the analytic sky, or the flat ambient fill.
float3 env_irradiance(float3 d) {
    if (ibl_mode() > 1.5) {
        float3 c = irradiance_map.SampleLevel(environment_sampler, float4(d, 0.0), 0.0).rgb * zone_scene * frame.ibl.z;
        for (uint i = 0u; i < zone_count; i++) {
            if (zone_share[i] > 0.0) {
                c = c + irradiance_map.SampleLevel(environment_sampler, float4(d, zone_probe(i)), 0.0).rgb * zone_share[i];
            }
        }
        return c * frame.ibl.y;
    }
    if (ibl_mode() > 0.5) return env_color(d) * frame.ibl.y * zone_all * frame.ibl.z;
    return frame.ambient.rgb * zone_all;
}

// The light arriving from `d`, filtered for a surface of perceptual roughness `rough`.
float3 env_radiance(float3 d, float rough) {
    if (ibl_mode() > 1.5) {
        float lod = rough * frame.ibl.w;
        float3 c = prefilter_map.SampleLevel(environment_sampler, float4(d, 0.0), lod).rgb * zone_scene;
        for (uint i = 0u; i < zone_count; i++) {
            if (zone_share[i] > 0.0) {
                c = c + prefilter_map.SampleLevel(environment_sampler, float4(d, zone_probe(i)), lod).rgb * zone_share[i];
            }
        }
        return c * frame.ibl.y;
    }
    if (ibl_mode() > 0.5) return lerp(env_color(d), float3(0.5, 0.52, 0.55), rough * 0.8) * frame.ibl.y * zone_all;
    return frame.ambient.rgb * zone_all;
}

// --- KHR_materials_transmission ---

// The backdrop at the screen position of the eye-space point `at`, as the light the lit side was drawn with.
float3 backdrop_at(float3 at, float mip) {
    float4 clip = mul(frame.projection, float4(at, 1.0));
    float2 ndc = clip.xy / clip.w;
    float2 pixel = frame.area.xy + float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5) * frame.area.zw;
    float2 uv = clamp(pixel / frame.target_size.xy, float2(0.0), float2(1.0));
    float3 texel = backdrop_map.SampleLevel(environment_sampler, uv, mip).rgb;
    if (frame.display.z > 0.5) texel = srgb_to_linear(texel);
    return texel;
}

// What a ray through the surface brings, the backdrop read where the refracted ray leaves a volume of the draw's
// thickness (in world units: the draw's own scale, and the thickness map's share), blurred by roughness and the index of
// refraction, tinted by the albedo and the volume's Beer-Lambert absorption, and weighted by the light the surface did
// not reflect.
float3 transmitted_light(float3 n, float3 v, float3 eye, float3 albedo, float roughness,
                         float3 f0, float f90, float n_dot_v, float thickness_share, Object surface) {
    float ior = mapping.glass.y;
    float thickness = mapping.glass.z * thickness_share * mean_scale(surface.model_view);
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
