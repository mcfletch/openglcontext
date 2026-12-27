// The environment a surface reads, for a world direction: pbr.frag's envIrradiance and envRadiance, with the layers
// of the zones that reach the surface (_zone_inc.glsl).  A module declares `frame` (_frame.slang), `zone_states`,
// `irradiance_map`, `prefilter_map` and `environment_sampler` before it includes this.
#ifndef OGLC_ENVIRONMENT
#define OGLC_ENVIRONMENT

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

// --- Zones: _zone_inc.glsl ----------------------------------------------------------------------

// The zones reaching the draw being shaded, and the share of the environment each layer and the scene's own have at the fragment.
static uint zone_slot = 0u;
static uint zone_count = 0u;
static float zone_share[4] = {0.0, 0.0, 0.0, 0.0};
static float zone_scene = 1.0;
static float zone_all = 1.0;

// The state of no zone reaching the surface and an environment that does: what a fragment that sets neither reads.
void clear_zone() {
    environment_scoped_out = false;
    zone_slot = 0u;
    zone_count = 0u;
    zone_scene = 1.0;
    zone_all = 1.0;
}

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

// The probe layer of zone layer `i`: a whole number the table holds exactly, with no half added (_shadows_block.slang, slot_layer).
float zone_probe(uint i) {
    return zone_states[zone_slot].light[i].z;
}

// The diffuse light arriving from `d`: the probe as the zones this fragment is in make it, the analytic sky, or the flat ambient fill.
// The direction the scene's own environment is read in for the world direction `d`; a zone's probe is read unturned.
float3 environment_direction(float3 d) {
    return d.x * frame.environment_turn[0].xyz + d.y * frame.environment_turn[1].xyz + d.z * frame.environment_turn[2].xyz;
}

float3 env_irradiance(float3 d) {
    if (ibl_mode() > 1.5) {
        float3 c = irradiance_map.SampleLevel(environment_sampler, float4(environment_direction(d), 0.0), 0.0).rgb * zone_scene * frame.ibl.z;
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
        float3 c = prefilter_map.SampleLevel(environment_sampler, float4(environment_direction(d), 0.0), lod).rgb * zone_scene;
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

#endif
