// Splat-textured ground (scenegraph/terrain/ground.py): up to four detail materials blended by a control
// map, lit by a baked sun term.  terrain_splat.frag is the GL shader this follows.
//
// invariant: position
// The G-buffer pass's draw of the ground tests depth for equality against the colour pass's.

#include "_layer_display.slang"
#include "_layer_gbuffer.slang"

struct Terrain {
    // where the world puts the mesh; the blend is read from world XZ
    float4x4 model;
    float4x4 model_view;
    float4x4 clip;
    // world normal to eye normal
    float4x4 normal_matrix;
    // the direction to the sun is the negative of sun_dir_eye
    float4 sun_dir_eye;
    float4 sun_color;
    float4 sky_color;
    float4 ground_ambient;
    // xy: the corner of the square the control map covers, zw: its size
    float4 world;
    // x: the layers in use, y: detail repeats per unit, z: macro repeats per unit, w: normal strength
    float4 params;
    LayerDisplay display;
};

[[vk::binding(0, 0)]] ConstantBuffer<Terrain> terrain;
[[vk::binding(1, 0)]] Texture2DArray<float4> layer_color;
[[vk::binding(2, 0)]] Texture2DArray<float4> layer_normal;
[[vk::binding(3, 0)]] Texture2D<float4> control_map;
[[vk::binding(4, 0)]] Texture2D<float4> sun_shadow;
[[vk::binding(5, 0)]] SamplerState layer_sampler;
[[vk::binding(6, 0)]] SamplerState map_sampler;

struct TerrainOutput {
    float4 clip : SV_Position;
    float3 eye : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 world_normal : TEXCOORD2;
};

[shader("vertex")]
TerrainOutput terrain_vertex(float3 position : POSITION, float3 normal : NORMAL) {
    TerrainOutput result;
    float4 eye = mul(terrain.model_view, float4(position, 1.0));
    result.eye = eye.xyz;
    result.clip = mul(terrain.clip, eye);
    result.world = mul(terrain.model, float4(position, 1.0)).xyz;
    // The model matrix of a ground is a placement without scale, so the normal turns by it as it is.
    result.world_normal = normalize(mul(terrain.model, float4(normal, 0.0)).xyz);
    return result;
}

float3 srgb_to_linear_22(float3 c) {
    return pow(c, float3(2.2));
}

// What a ground fragment is made of: the blended albedo, the eye-space normal, and the light the colour is the sum of.
struct GroundSurface {
    float3 albedo;
    float3 normal;
    float3 ambient;
    float3 direct;
};

GroundSurface ground_surface(TerrainOutput input) {
    int layers = int(terrain.params.x + 0.5);
    float2 world_uv = (input.world.xz - terrain.world.xy) / terrain.world.zw;
    float4 w = control_map.Sample(map_sampler, world_uv);
    float wt[4] = { w.r, w.g, w.b, w.a };
    // Normalised over the active layers only, so unused channels that carry weight do not darken the blend.
    float sum = 0.0;
    for (int k = 0; k < 4; k++) {
        if (k < layers) sum += wt[k];
    }
    float inverse = 1.0 / max(sum, 1e-4);
    float2 uv_detail = input.world.xz * terrain.params.y;
    float2 uv_macro = input.world.xz * terrain.params.z;
    // Said to each sample: D3D12's FXC refuses a loop that takes an implicit derivative (X3511).
    float2 detail_across = ddx(uv_detail);
    float2 detail_down = ddy(uv_detail);
    float2 macro_across = ddx(uv_macro);
    float2 macro_down = ddy(uv_macro);
    float3 albedo = float3(0.0);
    float3 normal_sum = float3(0.0);
    for (int k = 0; k < 4; k++) {
        if (k >= layers) break;
        // Every layer is read, and a layer of negligible weight adds nothing: a read under a condition of the
        // fragment is not uniform control flow.
        float raw = wt[k] * inverse;
        float f = raw > 0.001 ? raw : 0.0;
        float3 c_detail = layer_color.SampleGrad(layer_sampler, float3(uv_detail, k), detail_across, detail_down).rgb;
        float3 c_macro = layer_color.SampleGrad(layer_sampler, float3(uv_macro, k), macro_across, macro_down).rgb;
        albedo += f * srgb_to_linear_22(lerp(c_detail, c_macro, 0.5));
        float3 n_detail = layer_normal.SampleGrad(layer_sampler, float3(uv_detail, k), detail_across, detail_down).rgb * 2.0 - 1.0;
        normal_sum += f * n_detail;
    }
    // A top-down tangent frame (T = +X, B = +Z) perturbs the world normal by the detail normal.
    float3 world_n = normalize(input.world_normal
        + (float3(1.0, 0.0, 0.0) * normal_sum.x + float3(0.0, 0.0, 1.0) * normal_sum.y) * terrain.params.w);
    float3 n = normalize(mul(terrain.normal_matrix, float4(world_n, 0.0)).xyz);
    float3 to_sun = -terrain.sun_dir_eye.xyz;
    float n_dot_l = max(dot(n, to_sun), 0.0);
    float lit = sun_shadow.Sample(map_sampler, world_uv).r;
    float up = clamp(world_n.y * 0.5 + 0.5, 0.0, 1.0);
    GroundSurface result;
    result.albedo = albedo;
    result.normal = n;
    result.direct = albedo * terrain.sun_color.rgb * n_dot_l * lit;
    result.ambient = albedo * lerp(terrain.ground_ambient.rgb, terrain.sky_color.rgb, up) * (0.55 + 0.45 * lit);
    return result;
}

[shader("fragment")]
float4 terrain_fragment(TerrainOutput input) : SV_Target {
    GroundSurface surface = ground_surface(input);
    float3 shown = ld_finish(surface.direct + surface.ambient, length(input.eye), terrain.display);
    return float4(shown, 1.0);
}

// The ground's G-buffer (_layer_gbuffer.slang): terrain_splat.frag's writeLayerGBuffer, with roughness 0.9.
[shader("fragment")]
LayerGBuffer terrain_fragment_gbuffer(TerrainOutput input) {
    GroundSurface surface = ground_surface(input);
    return layer_gbuffer(surface.normal, 0.9, surface.albedo, surface.ambient * terrain.display.display.x);
}

// A shadow map's depth of the ground: the mesh placed by the light's view and projection.
struct GroundDepth {
    float4x4 clip;
};

[[vk::binding(7, 0)]] ConstantBuffer<GroundDepth> depth_block;

[shader("vertex")]
float4 terrain_depth_vertex(float3 position : POSITION, float3 normal : NORMAL) : SV_Position {
    return mul(depth_block.clip, float4(position, 1.0));
}
