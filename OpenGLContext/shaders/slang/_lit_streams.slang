// What is drawn by the module beside the lit surface: a Background's sky, image sides and panorama, and lines and points.
#ifndef OGLC_LIT_STREAMS
#define OGLC_LIT_STREAMS
#include "_lit_frame.slang"
#include "_lit_colour.slang"

// `position` on a cube about the viewer, put at the far plane: `object.model_view` is the view with its move removed.
float4 far_clip(float3 position) {
    float4 clip = mul(mul(frame.projection, object.model_view), float4(position, 1.0));
    return float4(clip.x, clip.y, clip.w, clip.w);
}

struct BackgroundOutput {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 color : LOCATION0;
};

// The sky is drawn at the far plane around the camera.
[shader("vertex")]
BackgroundOutput background_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(1)]] float3 color : LOCATION1) {
    BackgroundOutput result;
    result.clip = far_clip(position);
    result.color = color;
    return result;
}

// A gradient sky is drawn at the opacity of its Background, which `object.base_color.a` holds.
[shader("fragment")]
float4 background_fragment(BackgroundOutput input) : SV_Target {
    return float4(displayed_x3d(input.color), object.base_color.a);
}

// A Background's image sides: a quad for each, its image's texture coordinates as X3D gives them,
// drawn at the far plane over the sky.  The base colour map is the side's image.
struct FaceOutput {
    float4 clip : SV_Position;
    [[vk::location(0)]] float2 uv : LOCATION0;
};

[shader("vertex")]
FaceOutput face_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(1)]] float2 uv : LOCATION1) {
    FaceOutput result;
    result.clip = far_clip(position);
    result.uv = uv;
    return result;
}

[shader("fragment")]
float4 face_fragment(FaceOutput input) : SV_Target {
    float4 texel = base_texture.Sample(base_sampler, input.uv);
    return float4(displayed_x3d(texel.rgb), texel.a);
}

// An equirectangular panorama of linear radiance on a cube about the viewer: the cube's corners are
// the directions, which pbr.frag's dirToEquirect turns into the panorama's longitude and latitude.
// `object.params.x` is the exposure.
struct PanoramaOutput {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 direction : LOCATION0;
};

[shader("vertex")]
PanoramaOutput panorama_vertex([[vk::location(0)]] float3 position : LOCATION0) {
    PanoramaOutput result;
    result.clip = far_clip(position);
    result.direction = position;
    return result;
}

static const float INV_TWO_PI = 0.1591549;

[shader("fragment")]
float4 panorama_fragment(PanoramaOutput input) : SV_Target {
    float3 d = normalize(input.direction);
    float2 uv = float2(atan2(d.z, d.x) * INV_TWO_PI + 0.5, acos(clamp(d.y, -1.0, 1.0)) * INV_PI);
    float3 color = base_texture.Sample(base_sampler, uv).rgb * object.params.x;
    if (frame.extras.w <= 0.5) {
        color = frame_tone_curve(color);
        if (frame.display.z > 0.5) {
            color = srgb_encode(color);
        } else {
            color = clamp(color, 0.0, 1.0);
        }
    }
    return float4(color, 1.0);
}

struct LineOutput {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 color : LOCATION0;
    [[vk::location(1)]] float3 eye : LOCATION1;
    // the vertex in the shape's own space, which the planes of a ClipPlane are in
    [[vk::location(2)]] float3 local : LOCATION2;
};

[shader("vertex")]
LineOutput line_vertex([[vk::location(0)]] float3 position : LOCATION0, [[vk::location(1)]] float3 color : LOCATION1) {
    LineOutput result;
    float4 placed = mul(object.model_view, float4(position, 1.0));
    result.clip = mul(frame.projection, placed);
    result.color = color;
    result.eye = placed.xyz;
    result.local = position;
    return result;
}

static const float2 QUAD_CORNERS[6] = {
    float2(-0.5, -0.5), float2(0.5, -0.5), float2(0.5, 0.5),
    float2(-0.5, -0.5), float2(0.5, 0.5), float2(-0.5, 0.5)};

// The clip position of a corner of the square a point is drawn as: `size` pixels about the point, the size from
// _pointsize_inc.glsl (object.emissive holds the scale, minimum and maximum and object.params the attenuation), on the
// target of `frame.extras.yz` pixels.
float4 point_square(uint corner, float3 position) {
    float4 placed = mul(object.model_view, float4(position, 1.0));
    float4 clip = mul(frame.projection, placed);
    float distance_to = length(placed.xyz);
    float3 a = object.params.xyz;
    float divisor = a.x + a.y * distance_to + a.z * distance_to * distance_to;
    float size = object.emissive.z;
    if (divisor > 0.0) size = object.emissive.x / divisor;
    size = clamp(size, object.emissive.y, object.emissive.z);
    float2 offset = QUAD_CORNERS[corner] * size * 2.0 / frame.extras.yz;
    return float4(clip.xy + offset * clip.w, clip.z, clip.w);
}

[shader("vertex")]
LineOutput point_vertex(uint corner : SV_VulkanVertexID, [[vk::location(0)]] float3 position : LOCATION0,
                        [[vk::location(1)]] float3 color : LOCATION1) {
    LineOutput result;
    result.clip = point_square(corner, position);
    result.color = color;
    result.eye = mul(object.model_view, float4(position, 1.0)).xyz;
    result.local = position;
    return result;
}

// Discards a fragment beyond a plane of the state's ClipPlanes, at `local` in the object's own space.
void clip_by_planes(DrawState state, uint plane_count, float3 local) {
    for (uint plane = 0u; plane < plane_count; plane++) {
        if (dot(state.planes[plane], float4(local, 1.0)) < 0.0) discard;
    }
}

// Lines and points: fogged, then displayed as X3D displays a given colour
// (vrml97_line.frag, vrml97_point.frag).
// A draw that carries a state (`object.scope.y`) is fogged by its LocalFog and cut by the planes of its ClipPlanes, as a lit surface is.
[shader("fragment")]
float4 line_fragment(LineOutput input) : SV_Target {
    if ((FEATURES & FEATURE_STATE) != 0u) {
        DrawState state = draw_states[uint(object.scope.y + 0.5)];
        if ((FEATURES & FEATURE_PLANES) != 0u) clip_by_planes(state, uint(state.flags.z + 0.5), input.local);
        local_fog_mode = state.flags.x;
        local_fog = state.fog;
    }
    return float4(displayed_x3d(x3d_fogged(input.color, length(input.eye))), 1.0);
}

#endif
