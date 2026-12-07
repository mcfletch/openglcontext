// Lines and points of a PBRMesh, lit as the mesh's triangles are by the frame's lights: the stream's vertices carry a normal (a second
// vertex buffer), and the material's factors are in the object block as webgpuscene.stream_tail packs them (base colour, and metallic,
// roughness and 1 for a lit stream in `flags`).  The surface is lit by the lights of its tile and the flat ambient fill; the environment
// is the analytic sky.  A module includes this after _lit_shade.slang.
#ifndef OGLC_LIT_STREAM_SHADE
#define OGLC_LIT_STREAM_SHADE

struct LitStreamOutput {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 color : LOCATION0;
    [[vk::location(1)]] float3 eye : LOCATION1;
    [[vk::location(2)]] float3 local : LOCATION2;
    [[vk::location(3)]] float3 normal : LOCATION3;
};

[shader("vertex")]
LitStreamOutput lit_line_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(1)]] float3 color : LOCATION1,
                                [[vk::location(2)]] float3 normal : LOCATION2) {
    LitStreamOutput result;
    float4 placed = mul(object.model_view, float4(position, 1.0));
    result.clip = mul(frame.projection, placed);
    result.color = color;
    result.eye = placed.xyz;
    result.local = position;
    result.normal = mul(object.normal_matrix, float4(normal, 0.0)).xyz;
    return result;
}

[shader("vertex")]
LitStreamOutput lit_point_vertex(uint corner : SV_VulkanVertexID, [[vk::location(0)]] float3 position : LOCATION0,
                                 [[vk::location(1)]] float3 color : LOCATION1, [[vk::location(2)]] float3 normal : LOCATION2) {
    LitStreamOutput result;
    result.clip = point_square(corner, position);
    result.color = color;
    result.eye = mul(object.model_view, float4(position, 1.0)).xyz;
    result.local = position;
    result.normal = mul(object.normal_matrix, float4(normal, 0.0)).xyz;
    return result;
}

[shader("fragment")]
float4 lit_stream_fragment(LitStreamOutput input) : SV_Target {
    if ((FEATURES & FEATURE_STATE) != 0u) {
        DrawState state = draw_states[uint(object.scope.y + 0.5)];
        if ((FEATURES & FEATURE_PLANES) != 0u) clip_by_planes(state, uint(state.flags.z + 0.5), input.local);
        local_fog_mode = state.flags.x;
        local_fog = state.fog;
    }
    float3 albedo = object.base_color.rgb * input.color;
    float metallic = clamp(object.flags.x, 0.0, 1.0);
    float roughness = clamp(object.flags.y, 0.04, 1.0);
    float3 v = normalize(-input.eye);
    float3 n = dot(input.normal, input.normal) > 1e-10 ? normalize(input.normal) : v;
    float n_dot_v = max(dot(n, v), 1e-4);
    float3 f0 = lerp(float3(0.04), albedo, metallic);
    float alpha = roughness * roughness;
    // The environment is the analytic sky (env_color), which needs no texture: the stream's pipeline binds none.
    float2 table = env_brdf_approx(n_dot_v, roughness);
    float sky = frame.ibl.x > 0.5 ? frame.ibl.y : 0.0;
    float3 sum = frame.ambient.rgb * albedo * (1.0 - metallic)
                 + sky * (env_color(to_world(n)) * albedo * (1.0 - metallic)
                          + env_color(to_world(reflect(-v, n))) * lerp(frame.ibl.z, 1.0, metallic) * (f0 * table.x + float3(table.y)));
    LightWalk walk = walk_lights(input.clip.xy);
    for (uint k = 0u; k < walk.count; k++) {
        uint i = walk_index(walk, k);
        Light light = view_light(i);
        if (int(light.kind.x + 0.5) == 0 || scoped_out(uint(object.scope.x + 0.5), i)) continue;
        float3 l;
        float attenuation = light_attenuation(light, input.eye, l);
        float n_dot_l = max(dot(n, l), 0.0);
        if (attenuation <= 0.0 || n_dot_l <= 0.0) continue;
        float3 h = normalize(l + v);
        float3 f = f_schlick(max(dot(h, v), 0.0), f0, 1.0);
        float3 specular = d_ggx(max(dot(n, h), 0.0), alpha) * v_smith_ggx_correlated(n_dot_v, n_dot_l, alpha) * f;
        float3 diffuse = (float3(1.0) - f) * (1.0 - metallic) * albedo * INV_PI;
        sum += (diffuse + specular) * light.color.rgb * light.kind.y * attenuation * n_dot_l;
    }
    float3 color = sum * frame.display.x;
    return float4(finish(color, true, length(input.eye), frame.display.z > 0.5), 1.0);
}

#endif
