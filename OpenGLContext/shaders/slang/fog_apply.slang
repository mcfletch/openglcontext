// The fog grid over a lit frame (passes/device/fogpasses.py): the light scattered toward the eye and the transmittance along each pixel's
// view ray, read from the integrated grid at the pixel's depth, and the frame's colour as the medium leaves it:
// colour * transmittance + light.  A pixel past the grid's range, and a pixel that shows the sky (to `sky_reach` times the range),
// has the medium integrated to the surface in closed form (aerial_perspective, passes/atmosphere.py): the haze's radiance, read from the
// sky's environment in the direction of the ray or taken from the medium's own colour, is scattered toward the eye, and the sun's
// glow with it, from the last half of the grid's range on.  Where the Fog's `aerialPerspective` is 0 the medium of the last slice
// continues to the surface instead.
//
// The halo lights' scattering is drawn first by `halo_fragment`, at one pixel of each `sizes.z` by `sizes.z` block of the frame, with
// the distance its ray ends at; `apply_fragment` takes it from the blocks about the pixel whose rays end on the pixel's own surface.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;

#include "_fullscreen.slang"
#define OGLC_NO_G_NORMAL
#include "_gbuffer_view.slang"
#include "_fog_grid.slang"

struct FogApply {
    // clip space of the projection the frame was drawn with to eye space, and eye space to the clip space of the grid's projection
    float4x4 inverse_drawn;
    float4x4 grid_projection;
    // columns, rows, slices, exposure
    float4 dims;
    // near, the natural log of the range over it, the range, and how far the sky reaches in ranges
    float4 depths;
    // xy: one texel of the scene, z: the pixels across a texel of the halos' target
    float4 sizes;
    // eye space to world space, for the ray's direction
    float4x4 eye_to_world;
    // x: the extinction beyond the grid in 1/m, y: how fast it falls above the base height in 1/m, z: the base height, w: the strength
    float4 medium;
    // rgb: the colour of the medium, w: 1 where the sky is read for the haze
    float4 tint;
    // rgb: the radiance the medium scatters evenly, w: the scale of the sky's radiance
    float4 ambient;
    // xyz: the direction toward the sun in eye space, w: the anisotropy of its glow
    float4 sun;
    // rgb: the sun's radiance times its glow, w: the level of the environment the sky is read at
    float4 sun_light;
    // xyz: the eye in the world
    float4 eye_position;
    // x: how many halo lights, y: the medium's extinction in 1/m, z: its anisotropy
    float4 halo;
    Light halos[8];
};

[[vk::binding(0, 0)]] ConstantBuffer<FogApply> apply;
// The integrated grid, and the cells of the frame's own injection, whose last slice the medium past the range continues.
[[vk::binding(0, 2)]] StructuredBuffer<float4> integrated;
[[vk::binding(1, 2)]] StructuredBuffer<float4> injected;
// The frame's prefiltered environment, whose blurred levels are the haze's colour.
[[vk::binding(2, 2)]] TextureCubeArray<float4> haze_map;
[[vk::binding(3, 2)]] SamplerState haze_sampler;
// The halo lights' scattering drawn by halo_fragment (rgb) and the distance the ray of each of its texels ends at (a).
[[vk::binding(4, 2)]] Texture2D<float4> halo_texels;

static const float BLEND_START = 0.5;
static const float HORIZON = 0.03;
// The samples a halo light's scattering is integrated at along a ray, and the closest a sample comes to a point light in metres.
static const int HALO_SAMPLES = 8;
static const float HALO_MIN_DISTANCE = 0.3;
// How far, as a share of a pixel's own, the distance a halo texel's ray ends at may differ for the texel to stand for the pixel.
static const float HALO_SAME_SURFACE = 0.05;

float4 read_cell(StructuredBuffer<float4> buffer, int3 cell) {
    int3 size = int3(int(apply.dims.x + 0.5), int(apply.dims.y + 0.5), int(apply.dims.z + 0.5));
    int3 clamped = clamp(cell, int3(0), size - int3(1));
    return buffer[uint((clamped.z * size.y + clamped.y) * size.x + clamped.x)];
}

// The integrated cell at `position` in cell units (centres at whole numbers plus a half in x and y, slice ends at whole numbers in z),
// interpolated linearly: the value at the eye is no light and all of it.
float4 integrated_at(float3 position) {
    float2 low = floor(position.xy - 0.5);
    float2 f = position.xy - 0.5 - low;
    int k = int(floor(position.z));
    float t = position.z - float(k);
    float4 sum = float4(0.0);
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            int2 column = int2(low) + int2(dx, dy);
            float4 above = read_cell(integrated, int3(column, k));
            float4 below = k > 0 ? read_cell(integrated, int3(column, k - 1)) : float4(0.0, 0.0, 0.0, 1.0);
            float w = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            sum += w * lerp(below, above, t);
        }
    }
    return sum;
}

// The last slice of the frame's own cells at `position` (cell units, centres at whole numbers plus a half), interpolated linearly.
float4 last_slice_at(float2 position) {
    float2 low = floor(position - 0.5);
    float2 f = position - 0.5 - low;
    int last = int(apply.dims.z) - 1;
    float4 sum = float4(0.0);
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            sum += (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y) * read_cell(injected, int3(int2(low) + int2(dx, dy), last));
        }
    }
    return sum;
}

// The integral of the medium's extinction along a ray from `near` to `far` metres: `extinction` at and below `base`, falling as
// exp(-falloff (h - base)) above it, for a ray that starts at height `height` and climbs `slope` metres a metre.
float optical_depth(float extinction, float falloff, float base, float height, float slope, float near, float far) {
    far = max(far, near);
    if (falloff <= 0.0) return extinction * (far - near);
    bool flat_ray = abs(slope) < 1e-6;
    float crossing = flat_ray ? 1e30 : (base - height) / slope;
    bool rising = slope > 0.0;
    float low = flat_ray ? (height > base ? near : far) : (rising ? max(near, crossing) : near);
    float high = flat_ray ? far : (rising ? far : min(far, crossing));
    high = max(high, low);
    float above = high - low;
    float below = (far - near) - above;
    float start = max(height + slope * low - base, 0.0);
    float x = falloff * slope * above;
    // (1 - exp(-x)) / x, as a series where x is too small to divide by
    float ratio = abs(x) < 1e-2 ? 1.0 - 0.5 * x + x * x / 6.0 - x * x * x / 24.0 : (1.0 - exp(-x)) / x;
    return extinction * (below + exp(-falloff * start) * above * ratio);
}

float henyey_greenstein(float cosine, float g) {
    float g2 = g * g;
    float x = max(1.0 + g2 - 2.0 * g * cosine, 1e-4);
    return (1.0 - g2) / (4.0 * FOG_PI * x * sqrt(x));
}

// The grid's position, in cell units, of the point of the ray `ray` (one metre of depth long) at `depth` metres of depth.
float3 grid_position(float3 ray, float depth) {
    float4 clip = mul(apply.grid_projection, float4(ray * depth, 1.0));
    float2 uv = clip.xy / clip.w * 0.5 + 0.5;
    return float3(uv * apply.dims.xy, apply.dims.z * log(max(depth, apply.depths.x) / apply.depths.x) / apply.depths.y);
}

// The light aerial perspective adds to the grid's at a pixel whose surface is `reach` metres of depth away, and the share of the
// light behind it that the medium past the grid takes: `transmittance` goes in as the grid's at the end of its range or the
// surface, `position`, and comes out times the transmittance past the grid.  atmosphere.composite is this in NumPy.
float3 aerial_light(float3 ray, float stretch, float reach, float range, float start, inout float transmittance) {
    float3 direction = normalize(ray);
    float3 world = normalize(mul(apply.eye_to_world, float4(direction, 0.0)).xyz);
    float exposure = apply.dims.w;
    float3 amb = apply.ambient.rgb;
    float3 sky = amb;
    if (apply.tint.w > 0.5) {
        float3 toward = world;
        toward.y = max(toward.y, HORIZON);
        sky = haze_map.SampleLevel(haze_sampler, float4(normalize(toward), 0.0), apply.sun_light.w).rgb * apply.ambient.w;
    }
    float3 source = amb + apply.medium.w * (sky - amb);
    float distance = reach * stretch;
    float range_distance = range * stretch;
    float start_distance = start * stretch;
    float t = (distance - start_distance) / max(range_distance - start_distance, 1e-6);
    t = saturate(t);
    float weight = t * t * (3.0 - 2.0 * t);
    float at_start = integrated_at(grid_position(ray, start)).a;
    float3 light = exposure * weight * (source - amb) * max(at_start - transmittance, 0.0);
    if (reach > range) {
        float kept = exp(-optical_depth(apply.medium.x, apply.medium.y, apply.medium.z, apply.eye_position.y, world.y, range_distance, distance));
        float3 glow = apply.sun_light.rgb * apply.tint.rgb * henyey_greenstein(dot(apply.sun.xyz, direction), apply.sun.w);
        light += exposure * transmittance * (source + glow) * (1.0 - kept);
        transmittance *= kept;
    }
    return light;
}

// The part of the ray from the eye along `direction` to the distance `end` that can lie in the cone of the spot light `light`, as
// (near, far); near is far where the ray misses the cone.  A point light has the whole ray.  atmosphere.cone_interval in NumPy.
float2 cone_interval(Light light, float3 direction, float end) {
    if (int(light.kind.x + 0.5) != 3) return float2(0.0, end);
    float3 apex = light.position.xyz;
    float3 axis = normalize(light.direction.xyz);
    float c2 = cos(light.spot.y);
    c2 = c2 * c2;
    float q = dot(direction, axis);
    float r = dot(apex, axis);
    float along = dot(direction, apex);
    float a = q * q - c2;
    float b = -2.0 * q * r + 2.0 * c2 * along;
    float c = r * r - c2 * dot(apex, apex);
    // the pieces of the line where the quadratic is not negative, at most two
    float2 first = float2(1.0, -1.0);
    float2 second = float2(1.0, -1.0);
    const float BIG = 1e30;
    if (abs(a) < 1e-9) {
        if (abs(b) > 1e-12) {
            float root = -c / b;
            first = b > 0.0 ? float2(root, BIG) : float2(-BIG, root);
        } else if (c >= 0.0) {
            first = float2(-BIG, BIG);
        }
    } else {
        float discriminant = b * b - 4.0 * a * c;
        if (discriminant < 0.0) {
            if (a > 0.0) first = float2(-BIG, BIG);
        } else {
            float root = sqrt(discriminant);
            float x0 = (-b - root) / (2.0 * a);
            float x1 = (-b + root) / (2.0 * a);
            float low = min(x0, x1);
            float high = max(x0, x1);
            if (a > 0.0) {
                first = float2(-BIG, low);
                second = float2(high, BIG);
            } else {
                first = float2(low, high);
            }
        }
    }
    // in front of the light
    float2 front = float2(-BIG, BIG);
    if (abs(q) < 1e-9) {
        if (-r < 0.0) return float2(0.0, 0.0);
    } else if (q > 0.0) {
        front = float2(r / q, BIG);
    } else {
        front = float2(-BIG, r / q);
    }
    float near = BIG;
    float far = -BIG;
    float2 pieces[2] = { first, second };
    for (int i = 0; i < 2; i++) {
        float low = max(max(pieces[i].x, front.x), 0.0);
        float high = min(min(pieces[i].y, front.y), end);
        if (low < high) {
            near = min(near, low);
            far = max(far, high);
        }
    }
    return near < far ? float2(near, far) : float2(0.0, 0.0);
}

// The part of the ray from the eye along `direction` to the distance `end` within the reach of `light`, the smaller of its radius and
// its range that is above 0, as (near, far); near is far where the ray passes outside it.  A light with neither has the whole ray.
// atmosphere.reach_interval in NumPy.
float2 reach_interval(Light light, float3 direction, float end) {
    float reach = light.kind.z > 0.0 ? (light.attenuation.w > 0.0 ? min(light.kind.z, light.attenuation.w) : light.kind.z) : light.attenuation.w;
    if (reach <= 0.0) return float2(0.0, end);
    float along = dot(light.position.xyz, direction);
    float half_squared = reach * reach - (dot(light.position.xyz, light.position.xyz) - along * along);
    if (half_squared <= 0.0) return float2(0.0, 0.0);
    float half_chord = sqrt(half_squared);
    float near = max(along - half_chord, 0.0);
    float far = min(along + half_chord, end);
    return near < far ? float2(near, far) : float2(0.0, 0.0);
}

// The light the halo lights scatter toward the eye along a ray of direction `direction` (eye space) to the distance `end`: the medium's
// extinction at each sample, the light's radiance there for its distance and cone, the phase function and the transmittance back to the
// eye, at samples spaced by equal steps of the angle the light sees along the ray, over the part of the ray in the light's cone and
// within its reach.  atmosphere.light_scatter in NumPy.
float3 halo_light(float3 direction, float end, float3 world_direction) {
    int count = min(int(apply.halo.x + 0.5), 8);
    float3 total = float3(0.0);
    float extinction0 = apply.halo.y;
    for (int i = 0; i < count; i++) {
        Light light = apply.halos[i];
        float2 span = reach_interval(light, direction, end);
        if (span.y <= span.x) continue;
        float2 cone = cone_interval(light, direction, end);
        span = float2(max(span.x, cone.x), min(span.y, cone.y));
        if (span.y <= span.x) continue;
        float along = dot(light.position.xyz, direction);
        float closest = max(sqrt(max(dot(light.position.xyz, light.position.xyz) - along * along, 0.0)), HALO_MIN_DISTANCE);
        float angle_near = atan((span.x - along) / closest);
        float angle_far = atan((span.y - along) / closest);
        float3 sum = float3(0.0);
        for (int k = 0; k < HALO_SAMPLES; k++) {
            float angle = angle_near + (float(k) + 0.5) / float(HALO_SAMPLES) * (angle_far - angle_near);
            float t = along + closest * tan(angle);
            float weight = (closest * closest + (t - along) * (t - along)) / closest * (angle_far - angle_near) / float(HALO_SAMPLES);
            float3 point = direction * t;
            float3 toward;
            float attenuation = light_attenuation(light, point, toward);
            if (attenuation <= 0.0) continue;
            float height = apply.eye_position.y + world_direction.y * t;
            float extinction = extinction0 * exp(-apply.medium.y * max(height - apply.medium.z, 0.0));
            float kept = exp(-optical_depth(extinction0, apply.medium.y, apply.medium.z, apply.eye_position.y, world_direction.y, 0.0, t));
            sum += weight * extinction * kept * light.color.rgb * light.kind.y * attenuation * henyey_greenstein(dot(toward, direction), apply.halo.z);
        }
        total += sum;
    }
    return total * apply.tint.rgb;
}

// What a pixel's view ray is: the frame's colour there, the ray one metre of depth long, how far its medium reaches and the depth of
// its surface (the grid's range times its sky reach for the sky).
struct ViewRay {
    float4 colour;
    float3 ray;
    float reach;
};

ViewRay view_ray(int2 texel) {
    ViewRay view;
    int2 pixel = flip_row(texel);
    view.colour = scene.Load(int3(texel, 0));
    float depth = scene_depth.Load(int3(texel, 0));
    float2 uv = (float2(pixel) + 0.5) * apply.sizes.xy;
    float4 unprojected = mul(apply.inverse_drawn, float4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0));
    float3 eye = unprojected.xyz / unprojected.w;
    view.ray = eye / -eye.z;
    view.reach = depth >= 1.0 ? apply.depths.z * apply.depths.w : -eye.z;
    return view;
}

// The distance along the ray of `view` that the halo lights are integrated to.
float halo_end(ViewRay view) {
    return min(view.reach, apply.depths.z) * length(view.ray);
}

// The halo lights' scattering along the ray of the frame's texel at the first pixel of each block, and the distance that ray ends at.
[shader("fragment")]
float4 halo_fragment(Screen input) : SV_Target {
    int2 frame_size = depth_size();
    int2 texel = min(int2(input.clip.xy) * int(apply.sizes.z + 0.5), frame_size - int2(1));
    ViewRay view = view_ray(texel);
    float3 direction = normalize(view.ray);
    float3 world_direction = normalize(mul(apply.eye_to_world, float4(direction, 0.0)).xyz);
    float end = halo_end(view);
    return float4(halo_light(direction, end, world_direction), end);
}

// The halo light at `texel` from the halos' target: the texels of the 2 x 2 blocks about it, weighted by how near each is, of those
// whose rays end on the pixel's own surface (within HALO_SAME_SURFACE of `end`); where none does, the one whose ray ends nearest.
float3 halo_at(int2 texel, float end) {
    float scale = apply.sizes.z;
    uint width, height;
    halo_texels.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 position = float2(texel) / scale;
    int2 low = int2(floor(position));
    float2 f = position - float2(low);
    float3 sum = float3(0.0);
    float total = 0.0;
    float3 nearest = float3(0.0);
    float nearest_gap = 1e30;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            float4 found = halo_texels.Load(int3(min(low + int2(dx, dy), limit), 0));
            float gap = abs(found.a - end);
            float w = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            if (gap <= HALO_SAME_SURFACE * end) {
                sum += w * found.rgb;
                total += w;
            }
            if (gap < nearest_gap) {
                nearest_gap = gap;
                nearest = found.rgb;
            }
        }
    }
    return total > 1e-4 ? sum / total : nearest;
}

[shader("fragment")]
float4 apply_fragment(Screen input) : SV_Target {
    int2 texel = int2(input.clip.xy);
    ViewRay view = view_ray(texel);
    float4 colour = view.colour;
    float3 ray = view.ray;
    float reach = view.reach;
    float range = apply.depths.z;
    float3 at = ray * min(reach, range);
    float4 grid_clip = mul(apply.grid_projection, float4(at, 1.0));
    float2 grid_uv = grid_clip.xy / grid_clip.w * 0.5 + 0.5;
    float slice = apply.dims.z * log(max(min(reach, range), apply.depths.x) / apply.depths.x) / apply.depths.y;
    float3 position = float3(grid_uv * apply.dims.xy, slice);
    float4 fog = integrated_at(position);
    float3 light = fog.rgb;
    float transmittance = fog.a;
    float stretch = length(ray);
    float start = BLEND_START * range;
    if (apply.medium.w > 0.0 && reach > start) {
        light += aerial_light(ray, stretch, reach, range, start, transmittance);
    } else if (reach > range) {
        // Past the grid: the last slice's medium, with its light in radiance per unit of extinction, to the surface.
        float4 last = last_slice_at(position.xy);
        float extinction = max(last.a, 1e-7);
        float kept = exp(-extinction * (reach - range) * stretch);
        light += transmittance * (last.rgb / extinction) * (1.0 - kept) * apply.dims.w;
        transmittance *= kept;
    }
    if (apply.halo.x > 0.5) {
        light += apply.dims.w * halo_at(texel, halo_end(view));
    }
    return float4(colour.rgb * transmittance + light, colour.a);
}
