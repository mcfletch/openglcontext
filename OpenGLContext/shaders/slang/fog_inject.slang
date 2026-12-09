// What each cell of the fog grid holds this frame (passes/webgpufog.py): the light the medium scatters toward the eye and its
// extinction, from the sun and the local lights with the visibility each has there, and the medium's own light, blended with the
// cell the frame before had at the same place in the world.  A cell samples a point of itself that moves with the frame
// (FogParams.jitter), so the blend averages over the cell.  A point that lies behind the nearest surface of its column is moved
// to just in front of it, so that the light of what is behind a wall or a ceiling (the sun, outside) is not scattered toward a
// pixel that sees the surface.
//
// The visibility of a light is a ray from the point toward it (RAYS 1, where the frame has traced shadows: the ray scene's
// casters) or a read of its shadow map (RAYS 0), the map of the lamp `FogParams.origins` names.  A cell traces the lights
// `FogParams.counts.y` names; the others are not shadowed.  The output holds the scattered light in rgb, per metre and before the frame's exposure, and the extinction in alpha.
//
// variants: RAYS=0|1
// spirv only

#include "_fog_grid.slang"
#include "_gradient_noise.slang"

[[vk::binding(0, 0)]] ConstantBuffer<FogParams> fog;
[[vk::binding(1, 0)]] StructuredBuffer<float4> history;
[[vk::binding(2, 0)]] RWStructuredBuffer<float4> cells;
// The frame's depth, whose nearest surface in the footprint of a column limits how far its cells sample.
[[vk::binding(0, 2)]] DepthTexture2D scene_depth;

#if RAYS
[[vk::binding(0, 1)]] RaytracingAccelerationStructure ray_scene;
// The hit records, vertices, indices and textures and the sampler that reads them, bindings 1 to 5 (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 1
#define RAY_ALPHA_BASE 1
#include "_ray_alpha.slang"

// 1 where nothing that casts is between `eye` and the light, 0 where something is.
float light_visibility(uint index, Light light, float3 eye, float3 toward, float away) {
    RayDesc ray;
    ray.Origin = mul(fog.eye_to_world, float4(eye + toward * fog.reach.x, 1.0)).xyz;
    ray.Direction = normalize(mul(fog.eye_to_world, float4(toward, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = max(away - fog.reach.x, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | ALPHA_RAY_FLAGS> query;
    // The rays are jittered samples of a cell that the history averages: they meet what the rays that are samples of an estimate do (_ray_alpha.slang).
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, THINNED_CASTS, ray);
    proceed_masked(query);
    return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
}
#else
#include "_shadows_block.slang"
[[vk::binding(0, 1)]] ConstantBuffer<Shadows> shadows;
[[vk::binding(1, 1)]] DepthTexture2DArray shadow_maps;
[[vk::binding(2, 1)]] SamplerComparisonState shadow_sampler;
[[vk::binding(3, 1)]] DepthTextureCubeArray shadow_cubes;

float depth_bias(int layer, float depth) {
    float3 k = shadows.biases[layer].xyz;
    return k.x * (k.y - depth) + k.z;
}

float3 light_clip(int layer, float3 eye) {
    float4 lc = mul(shadows.matrices[layer], float4(eye, 1.0));
    if (lc.w <= 0.0) return float3(-1.0);
    return (lc.xyz / lc.w) * 0.5 + 0.5;
}

bool in_map(float3 p) {
    return p.x >= 0.0 && p.x <= 1.0 && p.y >= 0.0 && p.y <= 1.0 && p.z <= 1.0;
}

// The share of light `index` its shadow map lets through to the point `eye`; 1 for a light with no map.  One hardware-filtered
// comparison: the grid is blurred by its own size and the history.
float light_visibility(uint index, Light light, float3 eye, float3 toward, float away) {
    uint slots = uint(shadows.params.x + 0.5);
    for (uint s = 0u; s < slots; s++) {
        if (uint(shadows.info[s].x + 0.5) != index) continue;
        float lit = 1.0;
        if (shadows.info[s].y < 0.5) {
            int layer = int(shadows.fades[s].z + 0.5);
            float3 p = light_clip(layer, eye);
            if (in_map(p)) lit = shadow_maps.SampleCmpLevelZero(shadow_sampler, float3(p.x, 1.0 - p.y, float(layer)), p.z - depth_bias(layer, p.z));
        } else if (shadows.info[s].y < 1.5) {
            int cascades = int(shadows.info[s].w + 0.5);
            int first = int(shadows.fades[s].z + 0.5);
            int cascade = cascades - 1;
            float depth = -eye.z;
            for (int i = 0; i < cascades; i++) {
                if (depth <= shadows.splits[s][i]) {
                    cascade = i;
                    break;
                }
            }
            int layer = first + cascade;
            float3 p = light_clip(layer, eye);
            if (in_map(p)) {
                lit = shadow_maps.SampleCmpLevelZero(shadow_sampler, float3(p.x, 1.0 - p.y, float(layer)), p.z - depth_bias(layer, p.z));
                float2 fade = shadows.fades[s].xy;
                if (fade.y > 0.0) lit = lerp(lit, 1.0, smoothstep(fade.x, fade.y, depth));
            }
        } else {
            uint cube = uint(shadows.fades[s].z + 0.5);
            float4 centre = shadows.cube_centres[cube];
            float4 range = shadows.cube_ranges[cube];
            float3 world = mul(fog.eye_to_world, float4(eye, 1.0)).xyz;
            float3 direction = world - centre.xyz;
            float major = max(max(abs(direction.x), abs(direction.y)), abs(direction.z));
            if (major > 0.0) {
                float near_plane = centre.w;
                float far_plane = range.x;
                float ndc = (2.0 * far_plane * near_plane / major - (far_plane + near_plane)) / (near_plane - far_plane);
                float depth = 0.5 * ndc + 0.5;
                float reference = depth - (range.y * (range.z - depth) + range.w);
                if (reference >= 0.0) lit = shadow_cubes.SampleCmpLevelZero(shadow_sampler, float4(direction, float(cube)), reference);
            }
        }
        return lerp(1.0, lit, shadows.info[s].z);
    }
    return 1.0;
}
#endif

float henyey_greenstein(float cosine, float g) {
    float g2 = g * g;
    return (1.0 - g2) / (4.0 * FOG_PI * pow(max(1.0 + g2 - 2.0 * g * cosine, 1e-4), 1.5));
}

// The history's cell at the grid position `at` (cell centres at whole numbers plus a half), interpolated linearly in all three.
float4 history_at(float3 at) {
    int3 size = grid_size(fog);
    float3 low = floor(at - 0.5);
    float3 f = at - 0.5 - low;
    float4 sum = float4(0.0);
    for (int dz = 0; dz < 2; dz++) {
        for (int dy = 0; dy < 2; dy++) {
            for (int dx = 0; dx < 2; dx++) {
                int3 c = clamp(int3(low) + int3(dx, dy, dz), int3(0), size - int3(1));
                float w = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y) * (dz == 0 ? 1.0 - f.z : f.z);
                sum += w * history[cell_index(fog, c)];
            }
        }
    }
    return sum;
}

// The depth along the view axis of the nearest surface in the pixels the column of cells covers, which a grid of 4 by 4 of them
// stands for, or a large number where they show sky.  FogParams.reach holds the terms that turn a depth buffer value into a depth.
float surface_depth(int2 column) {
    uint width, height;
    scene_depth.GetDimensions(width, height);
    float2 pixels = float2(float(width), float(height));
    float2 footprint = pixels / float2(grid_size(fog).xy);
    float nearest = 1.0;
    for (int j = 0; j < 4; j++) {
        for (int i = 0; i < 4; i++) {
            int2 pixel = clamp(int2((float2(column) + (float2(i, j) + 0.5) / 4.0) * footprint), int2(0), int2(pixels) - int2(1));
            nearest = min(nearest, scene_depth.Load(int3(pixel.x, int(height) - 1 - pixel.y, 0)));
        }
    }
    if (nearest >= 1.0) return 1e30;
    return fog.reach.z / (nearest * 2.0 - 1.0 + fog.reach.w);
}

// A work group is 8 by 8 columns of one slice, and the groups of a column's slices are dispatched one after another (the slices along x of
// the dispatch), so that the depth a column reads and the rays of its cells meet the caches that the slice before filled.
[shader("compute")]
[numthreads(8, 8, 1)]
void inject_cells(uint3 group : SV_GroupID, uint3 lane : SV_GroupThreadID) {
    uint3 id = uint3(group.y * 8u + lane.x, group.z * 8u + lane.y, group.x);
    int3 size = grid_size(fog);
    if (int(id.x) >= size.x || int(id.y) >= size.y || int(id.z) >= size.z) return;
    float3 at = float3(id) + fog.jitter.xyz;
    float depth = min(slice_depth(fog, at.z), max(0.97 * surface_depth(int2(id.xy)), fog.depths.x));
    float3 eye = eye_ray(fog.inverse_projection, at.xy / float2(size.xy)) * depth;
    float3 world = mul(fog.eye_to_world, float4(eye, 1.0)).xyz;
    float extinction = fog.medium.x * exp(-fog.medium.z * max(world.y - fog.medium.w, 0.0));
    float4 current = float4(0.0);
    if (extinction > 1e-7) {
        float3 view = normalize(-eye);
        float3 scattered = fog.ambient.rgb;
        for (uint i = 0u; i < min(fog.counts.x, FOG_LIGHTS); i++) {
            Light light = fog.lights[i];
            if (int(light.kind.x + 0.5) == 0) continue;
            float3 toward;
            float attenuation = light_attenuation(light, eye, toward);
            if (attenuation <= 0.0) continue;
            float3 radiance = light.color.rgb * light.kind.y * attenuation;
            if (all(radiance <= float3(1e-5))) continue;
            float visible = 1.0;
            bool traces = true;
#if RAYS
            traces = (fog.counts.y & (1u << i)) != 0u;
#endif
            if (traces) {
                float away = int(light.kind.x + 0.5) == 1 ? fog.reach.y : max(length(light.position.xyz - eye) - SOURCE_CLEARANCE * light.spot.w, 0.0);
                visible = light_visibility(fog.origins[i >> 2u][i & 3u], light, eye, toward, away);
            }
            scattered += radiance * visible * henyey_greenstein(dot(-toward, view), fog.medium.y);
        }
        current = float4(extinction * fog.colour.rgb * scattered, extinction);
    }
    float4 blended = current;
    if (fog.dims.w > 0.5) {
        float4 clip = mul(fog.world_to_previous, float4(world, 1.0));
        if (clip.w > fog.depths.x) {
            float2 uv = clip.xy / clip.w * 0.5 + 0.5;
            float slice = depth_slice(fog, clip.w);
            if (all(uv >= 0.0) && all(uv <= 1.0) && slice < fog.dims.z) {
                float4 before = history_at(float3(uv * float2(size.xy), slice));
                blended = lerp(before, current, fog.colour.w);
            }
        }
    }
    cells[cell_index(fog, int3(id))] = blended;
}
