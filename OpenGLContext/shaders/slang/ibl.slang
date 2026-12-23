// The environment probe's passes, for a WebGPU or Vulkan device: the shaders ibl_env.frag, ibl_equirect.frag,
// ibl_irradiance.frag, ibl_prefilter.frag, ibl_resample.frag and ibl_brdf.frag are for GL.  Each entry point draws one
// face of one mip level of a cube, or the BRDF table, as a full-screen triangle.
//
// A face texel's row j is the cube map's t of (j + 0.5) / size on both APIs, so the face's direction is worked out from
// the fragment's own position, which counts rows from the top: _cubemap_inc.glsl's faceDir of uv = position / size.

#include "_fullscreen.slang"

static const float PI = 3.14159265358979;
#include "_brdf_terms.slang"
#include "_cubes.slang"

struct Params {
    // The columns of the turn: a direction d reads the environment at (dot(d, turn0), dot(d, turn1), dot(d, turn2)).
    float4 turn0;
    float4 turn1;
    float4 turn2;
    // rgb: what each channel of the environment is multiplied by
    float4 scale;
    // x: the face, y: the perceptual roughness, z: the side of the environment cube in texels, w: the side of the target in texels
    float4 args;
    // x: the level of the environment cube the light's chain is read at
    float4 lod;
};

// Set for a software rasteriser: the irradiance bake then reads the environment at the finest level the specifications
// allow (cube_level), which is what llvmpipe's GL takes, and otherwise at the level a GPU takes (cube_quad_level).
[[vk::constant_id(0)]] const bool FINEST_LEVELS = false;

[[vk::binding(0, 0)]] ConstantBuffer<Params> params;
[[vk::binding(0, 1)]] Texture2D<float4> equirect_map;
[[vk::binding(1, 1)]] SamplerState env_sampler;
[[vk::binding(2, 1)]] TextureCubeArray<float4> env_cube;

// A ceiling on one sample of the environment: an outdoor panorama's sun can be infinite.
static const float RADIANCE_CLAMP = 50.0;
static const float2 INV_ATAN = float2(0.1591549, 0.3183099);

// The direction of the point `at` (in texels from the face's top left) of a face that is `side` texels across.
float3 texel_direction(int face, float2 at, float side) {
    float2 st = at / side * 2.0 - 1.0;
    float3 d;
    if (face == 0) d = float3(1.0, -st.y, -st.x);
    else if (face == 1) d = float3(-1.0, -st.y, st.x);
    else if (face == 2) d = float3(st.x, 1.0, st.y);
    else if (face == 3) d = float3(st.x, -1.0, -st.y);
    else if (face == 4) d = float3(st.x, -st.y, 1.0);
    else d = float3(-st.x, -st.y, -1.0);
    return normalize(d);
}

float3 face_direction(int face, float4 frag) {
    return texel_direction(face, frag.xy, params.args.w);
}

float3 turned(float3 d) {
    return float3(dot(d, params.turn0.xyz), dot(d, params.turn1.xyz), dot(d, params.turn2.xyz));
}

float2 dir_to_equirect(float3 d) {
    return float2(atan2(d.z, d.x) * INV_ATAN.x + 0.5, acos(clamp(d.y, -1.0, 1.0)) * INV_ATAN.y);
}

// A neutral studio: bright above, dark below, with three bright soft panels (ibl_env.frag).
float3 studio_env(float3 d) {
    float t = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
    float3 sky = float3(0.55, 0.56, 0.58);
    float3 horizon = float3(0.32, 0.32, 0.33);
    float3 ground = float3(0.03, 0.03, 0.03);
    float3 c = lerp(horizon, sky, smoothstep(0.45, 1.0, t));
    c = lerp(c, ground, smoothstep(0.45, 0.0, t));
    float3 key = normalize(float3(0.45, 0.75, 0.55));
    float3 fill = normalize(float3(-0.75, 0.35, 0.30));
    float3 rim = normalize(float3(0.15, 0.45, -0.90));
    float k = max(dot(d, key), 0.0);
    float f = max(dot(d, fill), 0.0);
    float r = max(dot(d, rim), 0.0);
    c += 7.0 * pow(k, 60.0) + 1.6 * pow(k, 10.0);
    c += 3.0 * pow(f, 40.0) + 0.7 * pow(f, 8.0);
    c += 4.5 * pow(r, 90.0);
    return c;
}

[shader("fragment")]
float4 studio_fragment(Screen input) : SV_Target {
    return float4(studio_env(face_direction(int(params.args.x), input.clip)), 1.0);
}

[shader("fragment")]
float4 equirect_fragment(Screen input) : SV_Target {
    float3 d = face_direction(int(params.args.x), input.clip);
    return float4(equirect_map.Sample(env_sampler, dir_to_equirect(d)).rgb, 1.0);
}

// A cube drawn on the device (a GeneratedCubeMapTexture) as the environment's first level.
[shader("fragment")]
float4 cube_copy_fragment(Screen input) : SV_Target {
    float3 d = face_direction(int(params.args.x), input.clip);
    return float4(env_cube.Sample(env_sampler, float4(d, 0.0)).rgb, 1.0);
}

float4 level_texel(float3 d) {
    return env_cube.SampleLevel(env_sampler, float4(d, 0.0), 0.0);
}

// A level of a face is the average of the four texels of the level above it that it covers.  The level above is the cube
// bound as env_cube from that level, read by the direction of each texel's centre with a nearest sampler, which answers that texel.
[shader("fragment")]
float4 downsample_fragment(Screen input) : SV_Target {
    int face = int(params.args.x);
    float2 at = floor(input.clip.xy) * 2.0;
    float side = params.args.w * 2.0;
    float4 sum = level_texel(texel_direction(face, at + float2(0.5, 0.5), side))
               + level_texel(texel_direction(face, at + float2(1.5, 0.5), side))
               + level_texel(texel_direction(face, at + float2(0.5, 1.5), side))
               + level_texel(texel_direction(face, at + float2(1.5, 1.5), side));
    return sum * 0.25;
}

// The cosine-weighted hemisphere about each direction of the environment: the diffuse irradiance over pi.
[shader("fragment")]
float4 irradiance_fragment(Screen input) : SV_Target {
    float3 n = face_direction(int(params.args.x), input.clip);
    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.y) < 0.999) up = float3(0.0, 1.0, 0.0);
    float3 right = normalize(cross(up, n));
    up = normalize(cross(n, right));
    float3 irradiance = float3(0.0);
    float samples = 0.0;
    // A sample's gradients are its mix of the basis's, taken before the loops: D3D12's FXC refuses a loop that takes an
    // implicit derivative (X3511).
    float3 n_across = ddx_coarse(n);
    float3 n_down = ddy_coarse(n);
    float3 right_across = ddx_coarse(right);
    float3 right_down = ddy_coarse(right);
    float3 up_across = ddx_coarse(up);
    float3 up_down = ddy_coarse(up);
    const float spacing = 0.025;
    // Where this pixel is in its 2x2 quad, whose derivatives are those of its top left pixel.
    float2 corner = fmod(floor(input.clip.xy), 2.0);
    uint width, height, cubes;
    env_cube.GetDimensions(width, height, cubes);
    for (float phi = 0.0; phi < 2.0 * PI; phi += spacing) {
        for (float theta = 0.0; theta < 0.5 * PI; theta += spacing) {
            float3 tangent = cos(phi) * right + sin(phi) * up;
            float3 sample_vector = cos(theta) * n + sin(theta) * tangent;
            float3 across = cos(theta) * n_across + sin(theta) * (cos(phi) * right_across + sin(phi) * up_across);
            float3 down = cos(theta) * n_down + sin(theta) * (cos(phi) * right_down + sin(phi) * up_down);
            float3 direction = turned(sample_vector);
            float3 step_across = turned(across);
            float3 step_down = turned(down);
            float level;
            if (FINEST_LEVELS) {
                level = cube_level(direction, direction + step_across, direction + step_down, float(width));
            } else {
                float3 first = direction - step_across * corner.x - step_down * corner.y;
                level = cube_quad_level(first, first + step_across, first + step_down, float(width));
            }
            float3 texel = env_cube.SampleLevel(env_sampler, float4(direction, 0.0), level).rgb;
            float3 radiance = min(texel * params.scale.rgb, float3(RADIANCE_CLAMP));
            irradiance += radiance * cos(theta) * sin(theta);
            samples += 1.0;
        }
    }
    return float4(PI * irradiance / max(samples, 1.0), 1.0);
}

float radical_inverse(uint index) {
    return float(reversebits(index)) * 2.3283064365386963e-10;
}

float2 hammersley(uint index, uint count) {
    return float2(float(index) / float(count), radical_inverse(index));
}

// A half vector drawn from the GGX distribution of `alpha` (the roughness squared) about `n`.
float3 importance_sample_ggx(float2 xi, float3 n, float alpha) {
    float phi = 2.0 * PI * xi.x;
    float cos_theta = sqrt((1.0 - xi.y) / (1.0 + (alpha * alpha - 1.0) * xi.y));
    float sin_theta = sqrt(1.0 - cos_theta * cos_theta);
    float3 h = float3(cos(phi) * sin_theta, sin(phi) * sin_theta, cos_theta);
    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.999) up = float3(0.0, 0.0, 1.0);
    float3 tangent = normalize(cross(up, n));
    float3 bitangent = cross(n, tangent);
    return normalize(tangent * h.x + bitangent * h.y + n * h.z);
}

static const uint PREFILTER_SAMPLES = 128u;

// The environment filtered by the GGX lobe of one roughness, the level of the specular chain it is drawn into.
[shader("fragment")]
float4 prefilter_fragment(Screen input) : SV_Target {
    float3 n = face_direction(int(params.args.x), input.clip);
    float3 v = n;
    float roughness = params.args.y;
    float alpha = roughness * roughness;
    float3 prefiltered = float3(0.0);
    float total = 0.0;
    for (uint i = 0u; i < PREFILTER_SAMPLES; i++) {
        float2 xi = hammersley(i, PREFILTER_SAMPLES);
        float3 h = importance_sample_ggx(xi, n, alpha);
        float3 l = normalize(2.0 * dot(v, h) * h - v);
        float n_dot_l = max(dot(n, l), 0.0);
        if (n_dot_l > 0.0) {
            float n_dot_h = max(dot(n, h), 0.0);
            float d = d_ggx(n_dot_h, alpha);
            float pdf = d * n_dot_h / (4.0 * max(dot(h, v), 1e-4)) + 1e-4;
            float texel_solid_angle = 4.0 * PI / (6.0 * params.args.z * params.args.z);
            float sample_solid_angle = 1.0 / (float(PREFILTER_SAMPLES) * pdf);
            float mip = 0.0;
            if (roughness != 0.0) mip = 0.5 * log2(sample_solid_angle / texel_solid_angle);
            float3 radiance = min(env_cube.SampleLevel(env_sampler, float4(turned(l), 0.0), mip).rgb * params.scale.rgb,
                                  float3(RADIANCE_CLAMP));
            prefiltered += radiance * n_dot_l;
            total += n_dot_l;
        }
    }
    return float4(prefiltered / max(total, 1e-4), 1.0);
}

// A level of the specular chain read from an image-based light's own chain at a fractional level.
[shader("fragment")]
float4 resample_fragment(Screen input) : SV_Target {
    float3 n = face_direction(int(params.args.x), input.clip);
    return float4(env_cube.SampleLevel(env_sampler, float4(turned(n), 0.0), params.lod.x).rgb * params.scale.rgb, 1.0);
}

static const uint LUT_SAMPLES = 512u;

// The IBL form of Smith's geometry term: k = alpha / 2.
float geometry_schlick_ggx(float n_dot_v, float roughness) {
    float k = (roughness * roughness) / 2.0;
    return n_dot_v / (n_dot_v * (1.0 - k) + k);
}

// The directional albedo of the sheen lobe of KHR_materials_sheen at a view cosine and a sheen roughness: the lobe
// times the cosine, integrated over the hemisphere by uniform sampling, as ibl_brdf.frag does.
float integrate_charlie(float n_dot_v, float roughness) {
    float3 v = float3(sqrt(1.0 - n_dot_v * n_dot_v), 0.0, n_dot_v);
    float total = 0.0;
    for (uint i = 0u; i < LUT_SAMPLES; i++) {
        float2 xi = hammersley(i, LUT_SAMPLES);
        float cos_t = xi.y;
        float sin_t = sqrt(max(1.0 - cos_t * cos_t, 0.0));
        float phi = 2.0 * PI * xi.x;
        float3 l = float3(cos(phi) * sin_t, sin(phi) * sin_t, cos_t);
        if (l.z > 0.0) {
            float3 h = normalize(v + l);
            total += d_charlie(roughness, max(h.z, 0.0)) * v_sheen(l.z, n_dot_v, roughness) * l.z;
        }
    }
    return total * 2.0 * PI / float(LUT_SAMPLES);
}

// The split-sum scale and bias of F0 for a view cosine (the table's s) and a perceptual roughness (its t).
[shader("fragment")]
float4 brdf_fragment(Screen input) : SV_Target {
    float2 uv = input.clip.xy / params.args.w;
    float n_dot_v = max(uv.x, 1e-3);
    float roughness = max(uv.y, 1e-3);
    float3 v = float3(sqrt(1.0 - n_dot_v * n_dot_v), 0.0, n_dot_v);
    float3 n = float3(0.0, 0.0, 1.0);
    float alpha = roughness * roughness;
    float a = 0.0;
    float b = 0.0;
    for (uint i = 0u; i < LUT_SAMPLES; i++) {
        float2 xi = hammersley(i, LUT_SAMPLES);
        float3 h = importance_sample_ggx(xi, n, alpha);
        float3 l = normalize(2.0 * dot(v, h) * h - v);
        float n_dot_l = max(l.z, 0.0);
        float n_dot_h = max(h.z, 0.0);
        float v_dot_h = max(dot(v, h), 0.0);
        if (n_dot_l > 0.0) {
            float g = geometry_schlick_ggx(n_dot_l, roughness) * geometry_schlick_ggx(n_dot_v, roughness);
            float g_vis = (g * v_dot_h) / max(n_dot_h * n_dot_v, 1e-6);
            float fc = pow(1.0 - v_dot_h, 5.0);
            a += (1.0 - fc) * g_vis;
            b += fc * g_vis;
        }
    }
    return float4(a / float(LUT_SAMPLES), b / float(LUT_SAMPLES), integrate_charlie(n_dot_v, roughness), 1.0);
}
