// The shadow maps as the lit surface reads them (_shadow_inc.glsl), the entry points that draw the casters into them, and the
// ids of lines and points drawn into the pick targets.  A map is drawn with its rows from the top, so its v is 1 - the GL v.
#ifndef OGLC_LIT_SHADOWS
#define OGLC_LIT_SHADOWS
#include "_lit_frame.slang"
#include "_lit_vertex.slang"
#include "_lit_streams.slang"
#if RAY_SHADOWS
#include "_lit_rays.slang"
#endif

static const float PCSS_SEARCH_SCALE = 300.0;
static const float PCSS_PENUMBRA_SCALE = 3000.0;
static const float PCF_MAX_RADIUS_TEXELS = 12.0;
static const float SHADOW_LIGHT_SIZE = 0.02;

float2 map_uv(float3 p) {
    return float2(p.x, 1.0 - p.y);
}

float depth_bias(int layer, float depth) {
    float3 k = shadows.biases[layer].xyz;
    return k.x * (k.y - depth) + k.z;
}

// A kernel of 3 by 3 taps for a hard shadow and 5 by 5 for a soft one, each a
// hardware-filtered comparison.
float pcf(float2 uv, int layer, float reference, float radius_texels) {
    int r = int(clamp(ceil(radius_texels * 0.5), 1.0, 2.0));
    float spacing = radius_texels / float(r);
    float sum = 0.0;
    float count = 0.0;
    for (int x = -r; x <= r; x++) {
        for (int y = -r; y <= r; y++) {
            float2 offset = float2(float(x), float(y)) * spacing * shadows.params.z;
            sum = sum + shadow_maps.SampleCmpLevelZero(shadow_sampler, float3(uv + offset, float(layer)), reference);
            count = count + 1.0;
        }
    }
    return sum / count;
}

#if BLOCKERS
// The mean depth of what is nearer the light than the receiver, or -1 where nothing is.
float blocker_depth(float2 uv, int layer, float receiver, float bias) {
    uint width, height, layers;
    shadow_maps.GetDimensions(width, height, layers);
    float size = float(width);
    float search = max(2.0, SHADOW_LIGHT_SIZE * PCSS_SEARCH_SCALE);
    float sum = 0.0;
    float count = 0.0;
    for (int x = -2; x <= 2; x++) {
        for (int y = -2; y <= 2; y++) {
            float2 at = uv + float2(float(x), float(y)) * (search * 0.5) * shadows.params.z;
            int2 texel = clamp(int2(floor(at * size)), int2(0), int2(int(size) - 1));
            float d = shadow_maps.Load(int4(texel, layer, 0));
            if (d < receiver - bias) {
                sum = sum + d;
                count = count + 1.0;
            }
        }
    }
    if (count > 0.0) return sum / count;
    return -1.0;
}
#endif

bool in_map(float3 p) {
    return p.x >= 0.0 && p.x <= 1.0 && p.y >= 0.0 && p.y <= 1.0 && p.z <= 1.0;
}

float3 light_clip(int layer, float3 eye) {
    float4 lc = mul(shadows.matrices[layer], float4(eye, 1.0));
    if (lc.w <= 0.0) return float3(-1.0);
    return (lc.xyz / lc.w) * 0.5 + 0.5;
}

float spot_shadow(int layer, float3 eye) {
    float3 p = light_clip(layer, eye);
    if (!in_map(p)) return 1.0;
    float reference = p.z - depth_bias(layer, p.z);
    float2 uv = map_uv(p);
    if (shadows.params.w > 0.5) {
#if BLOCKERS
        float blocker = blocker_depth(uv, layer, p.z, depth_bias(layer, p.z));
        if (blocker < 0.0) return 1.0;
        float penumbra = max(p.z - blocker, 0.0);
        float radius = clamp(3.0 + penumbra * SHADOW_LIGHT_SIZE * PCSS_PENUMBRA_SCALE, 3.0, PCF_MAX_RADIUS_TEXELS);
        return pcf(uv, layer, reference, radius);
#else
        // A device that cannot read a depth texture texel by texel has no blocker search: the radius is the directional light's.
        return pcf(uv, layer, reference, 4.0);
#endif
    }
    return pcf(uv, layer, reference, 2.0);
}

float directional_shadow(uint slot, float3 eye, float3 receiver) {
    int cascades = int(shadows.info[slot].w + 0.5);
    int first = int(shadows.fades[slot].z + 0.5);
    // Cascades fitted to this view are chosen by the depth along it; another view (a capture, a mirror) takes the first whose map holds
    // the receiver.
    bool by_fit = shadows.fades[slot].w > 0.5;
    int cascade = cascades - 1;
    float depth = -eye.z;
    for (int i = 0; i < cascades; i++) {
        if (by_fit ? in_map(light_clip(first + i, receiver)) : depth <= shadows.splits[slot][i]) {
            cascade = i;
            break;
        }
    }
    int layer = first + cascade;
    float3 p = light_clip(layer, receiver);
    if (!in_map(p)) return 1.0;
    float reference = p.z - depth_bias(layer, p.z);
    float radius = 1.0;
    if (shadows.params.w > 0.5) radius = 4.0;
    float lit = pcf(map_uv(p), layer, reference, radius);
    float2 fade = shadows.fades[slot].xy;
    if (fade.y > 0.0 && !by_fit) lit = lerp(lit, 1.0, smoothstep(fade.x, fade.y, depth));
    return lit;
}

// The reads across a light's source are on a Vogel disc (_shadow_inc.glsl's): each a golden angle round from the one before it, at a radius
// that shares the disc's area equally among them.
static const uint SOURCE_TAPS_MAX = 32u;
static const float GOLDEN_ANGLE = 2.39996323;

// The disc's turn at this pixel, by interleaved gradient noise: one turn for every pixel draws an occluder finer than the gap between the
// reads as stripes, a copy of it for each read, and a turn for each pixel spreads the difference as fine grain.  Set by `prepare_shadow_lookup`.
static float source_turn = 0.0;

float cube_read(uint cube, float3 direction, float reference) {
    return shadow_cubes.SampleCmpLevelZero(shadow_sampler, float4(direction, float(cube)), reference);
}

// A point light's shadow: the cube is read along the direction from the light to the receiver, at the depth
// a 90 degree projection over the cube's near and far planes gives that distance along its major axis.
float cube_shadow(uint cube, float3 receiver) {
    float4 centre = shadows.cube_centres[cube];
    float4 range = shadows.cube_ranges[cube];
    float3 world = mul(frame.eye_to_world, float4(receiver, 1.0)).xyz;
    float3 direction = world - centre.xyz;
    float major = max(max(abs(direction.x), abs(direction.y)), abs(direction.z));
    if (major <= 0.0) return 1.0;
    float near_plane = centre.w;
    float far_plane = range.x;
    float ndc = (2.0 * far_plane * near_plane / major - (far_plane + near_plane)) / (near_plane - far_plane);
    float depth = 0.5 * ndc + 0.5;
    float reference = depth - (range.y * (range.z - depth) + range.w);
    if (reference < 0.0) return 1.0;
    float2 source = shadows.cube_sources[cube].xy;
#if RAY_SHADOWS
    // A traced frame fits a cube's far plane to the casters its map holds, so a receiver beyond it is beyond every one of them.
    if (depth > 1.0) return 1.0;
#endif
    if (source.x <= 0.0) return cube_read(cube, direction, reference);
    // A lamp's far plane is fitted to the casters within its reach, so a receiver beyond it is beyond every one of them.
    if (depth > 1.0) return 1.0;
    // Each read is toward a point of a disc about the receiver, facing the light, of the source's radius: what a point of the source
    // would see of the receiver's surroundings, averaged.
    float3 axis = normalize(direction);
    float3 side = normalize(cross(abs(axis.y) < 0.9 ? float3(0.0, 1.0, 0.0) : float3(1.0, 0.0, 0.0), axis));
    float3 up = cross(axis, side);
    uint taps = clamp((uint(source.y + 0.5) + 3u) / 4u * 4u, 4u, SOURCE_TAPS_MAX);
    float area = source.x * source.x / float(taps);
    float lit = 0.0;
    for (uint i = 0u; i < taps; i++) {
        float angle = source_turn + float(i) * GOLDEN_ANGLE;
        float radius = sqrt((float(i) + 0.5) * area);
        lit += cube_read(cube, direction + (side * cos(angle) + up * sin(angle)) * radius, reference);
    }
    return lit / float(taps);
}

// 0 in a pipeline made for a frame with no shadow map, which then has none of the maps' lookups compiled into its light loop.
[[vk::constant_id(7)]] const uint SHADOW_MAPS = 1u;

// How much of light `index` reaches the surface at `eye`: 1 where it casts no shadow.
// Whether any light of the frame casts a shadow the surface is to be asked about.
bool shadows_wanted() {
#if RAY_SHADOWS
    return ray_shadows.casting.x != 0u;
#else
    return shadows.params.x > 0.5;
#endif
}

// Which lights have a shadow map, for a surface to ask about the lights it is lit by without searching the maps for each: a bit for each of the
// first 32 lights, and whether a later one has a map.  `prepare_shadow_lookup` sets them, once for a fragment before its lights.
static uint mapped_lights = 0u;
static bool mapped_late = false;

void prepare_shadow_lookup(float2 pixel) {
    // Counted up from the target's lower edge, as GL counts gl_FragCoord, so that the grain falls on the same pixels under both.
    // A view drawn turned over, into a face or a tile at GL's rectangle, already counts its rows as GL does.
    float row = frame.target_size.w > 0.5 ? pixel.y : frame.extras.z - pixel.y;
    float2 counted = float2(pixel.x, row);
    source_turn = 6.2831853 * frac(52.9829189 * frac(dot(counted, float2(0.06711056, 0.00583715))));
    mapped_lights = 0u;
    mapped_late = false;
    uint slots = uint(shadows.params.x + 0.5);
    for (uint s = 0u; s < 8u; s++) {
        if (s >= slots) break;
        uint held = uint(shadows.info[s].x + 0.5);
        if (held >= 0xFFFFu) continue;
        if (held < 32u) mapped_lights |= 1u << held;
        else mapped_late = true;
    }
}

// The share of light `index` its shadow map lets through to the surface at `eye`; 1 for a light with no map.
float mapped_shadow(uint index, float3 eye, float3 normal) {
    if (index < 32u ? (mapped_lights & (1u << index)) == 0u : !mapped_late) return 1.0;
    float3 receiver = eye + normal * shadows.params.y;
    uint slots = uint(shadows.params.x + 0.5);
    for (uint s = 0u; s < slots; s++) {
        if (uint(shadows.info[s].x + 0.5) != index) continue;
        float lit = 1.0;
        if (shadows.info[s].y < 0.5) {
            lit = spot_shadow(int(shadows.fades[s].z + 0.5), receiver);
        } else if (shadows.info[s].y < 1.5) {
            lit = directional_shadow(s, eye, receiver);
        } else {
            lit = cube_shadow(uint(shadows.fades[s].z + 0.5), receiver);
        }
        return lerp(1.0, lit, shadows.info[s].z);
    }
    return 1.0;
}

// The share of light `index` that reaches the surface at `eye`.  Where rays are traced, what they meet is found by them
// and what they do not (posed and waved shapes, and layer nodes' casters) by the maps, which then hold those; a surface
// takes the darker of the two.
// `normal` is the surface's normal on the side the light arrives from, and `far_side` says that is not the side the eye sees, so that what the
// shadow pass traced for the seen side does not answer for it.
float shadow_factor(uint index, float3 eye, float3 normal, bool far_side = false) {
#if RAY_SHADOWS
    float traced = traced_shadow(index, eye, normal, far_side);
    if (SHADOW_MAPS == 0u || traced <= 0.0 || shadows.params.x <= 0.5) return traced;
    return min(traced, mapped_shadow(index, eye, normal));
#else
    if (SHADOW_MAPS == 0u) return 1.0;
    return mapped_shadow(index, eye, normal);
#endif
}

// `position` placed in the view of the draw's object block, which in a shadow pass is the light's.
float4 caster_clip(float3 position) {
    return mul(mul(frame.projection, object.model_view), float4(position, 1.0));
}

[shader("vertex")]
float4 shadow_vertex([[vk::location(0)]] float3 position : LOCATION0) : SV_Position {
    return caster_clip(position);
}

[shader("vertex")]
float4 shadow_instanced_vertex([[vk::location(0)]] float3 position : LOCATION0, uint instance : SV_VulkanInstanceID) : SV_Position {
    return mul(mul(frame.projection, caster_views[instance].view), float4(position, 1.0));
}

// Instances of a skinned caster, each posed by its own range of the palette.
[shader("vertex")]
float4 shadow_skinned_instanced_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(7)]] float4 joints : LOCATION7,
                                       [[vk::location(8)]] float4 weights : LOCATION8, uint instance : SV_VulkanInstanceID) : SV_Position {
    CasterView record = caster_views[instance];
    float3 posed = position;
    if (record.joint.x > 0.0) posed = mul(skin_of(joints, weights, uint(record.joint.x) - 1u), float4(position, 1.0)).xyz;
    return mul(mul(frame.projection, record.view), float4(posed, 1.0));
}

// The position of a skinned caster in its pose.
float3 posed_position(float3 position, float4 joints, float4 weights) {
    if (object.scope.w > 0.0) return mul(skin_of(joints, weights, uint(object.scope.w) - 1u), float4(position, 1.0)).xyz;
    return position;
}

// A skinned caster: its pose, placed in the light's view.
[shader("vertex")]
float4 shadow_skinned_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(7)]] float4 joints : LOCATION7,
                             [[vk::location(8)]] float4 weights : LOCATION8) : SV_Position {
    return caster_clip(posed_position(position, joints, weights));
}

// A caster that is water: displaced by the wave of its state, placed in the light's view.
[shader("vertex")]
float4 shadow_waved_vertex([[vk::location(0)]] float3 position : LOCATION0) : SV_Position {
    uint state = uint(object.scope.y + 0.5);
    Waved moved = waved(position, float3(0.0, 1.0, 0.0), draw_states[state].wave0, draw_states[state].wave1, draw_states[state].wave2, draw_states[state].wave3);
    return caster_clip(moved.position);
}

// A caster that ClipPlanes clip: the vertex's own position goes to the fragment, which discards beyond a plane.
struct ShadowClipped {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 local : LOCATION0;
};

ShadowClipped shadow_clipped(float3 position) {
    ShadowClipped result;
    result.clip = caster_clip(position);
    result.local = position;
    return result;
}

[shader("vertex")]
ShadowClipped shadow_clipped_vertex([[vk::location(0)]] float3 position : LOCATION0) {
    return shadow_clipped(position);
}

[shader("vertex")]
ShadowClipped shadow_skinned_clipped_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(7)]] float4 joints : LOCATION7,
                                            [[vk::location(8)]] float4 weights : LOCATION8) {
    return shadow_clipped(posed_position(position, joints, weights));
}

[shader("fragment")]
void shadow_clipped_fragment(ShadowClipped input) {
    DrawState state = draw_states[uint(object.scope.y + 0.5)];
    clip_by_planes(state, uint(state.flags.z + 0.5), input.local);
}

// A point that casts a shadow, sized in texels of the shadow map.
[shader("vertex")]
float4 shadow_point_vertex(uint corner : SV_VulkanVertexID, [[vk::location(0)]] float3 position : LOCATION0) : SV_Position {
    return point_square(corner, position);
}

// Lines and points drawn into the pick targets.  The draw's id is in `object.scope.y`, since the instance
// index of a point is its place in the set.
[shader("vertex")]
float4 pick_line_vertex([[vk::location(0)]] float3 position : LOCATION0) : SV_Position {
    return caster_clip(position);
}

[shader("vertex")]
float4 pick_point_vertex(uint corner : SV_VulkanVertexID, [[vk::location(0)]] float3 position : LOCATION0) : SV_Position {
    return point_square(corner, position);
}

#endif
