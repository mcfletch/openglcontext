// The vertex stage of the lit surface: how a vertex is placed, and the entry points for each way a mesh arrives
// (one draw or instances, mapped, skinned, and the lines and points of the wireframe and point shadings).
#ifndef OGLC_LIT_VERTEX
#define OGLC_LIT_VERTEX
#include "_lit_frame.slang"
#include "_lit_waves.slang"
#include "_lit_texgen.slang"

struct VertexInput {
    [[vk::location(0)]] float3 position : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
    [[vk::location(2)]] float2 uv : LOCATION2;
    [[vk::location(3)]] float4 color : LOCATION3;
};

// The second vertex buffer of a draw with a normal map or a second coordinate set.
struct MappedInput {
    [[vk::location(0)]] float3 position : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
    [[vk::location(2)]] float2 uv : LOCATION2;
    [[vk::location(3)]] float4 color : LOCATION3;
    // xyz: the tangent, w: the handedness of the bitangent (0 for none)
    [[vk::location(4)]] float4 tangent : LOCATION4;
    [[vk::location(5)]] float2 uv1 : LOCATION5;
    // a 3D texture's coordinates (s, t, r, q)
    [[vk::location(6)]] float4 uv3 : LOCATION6;
    // the depth of a FogCoordinate at the vertex (0 for a mesh with none)
    [[vk::location(9)]] float fog_depth : LOCATION9;
};

struct VertexOutput {
    // the module's positions are invariant: the G-buffer and motion passes draw against the depth the colour pass wrote
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 eye : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
    [[vk::location(2)]] float2 uv : LOCATION2;
    [[vk::location(3)]] float4 color : LOCATION3;
    // xyz: the unit tangent in eye space, zero where the vertex has none, w: the handedness
    [[vk::location(4)]] float4 tangent : LOCATION4;
    [[vk::location(5)]] float2 uv1 : LOCATION5;
    // the record of `instances` an instanced draw's fragments read (0 for a draw of one)
    [[vk::location(6)]] nointerpolation uint instance : LOCATION6;
    [[vk::location(7)]] float4 uv3 : LOCATION7;
    // the vertex's own position, which a ClipPlane's planes are in the space of, and a FogCoordinate's depth
    [[vk::location(8)]] float3 local : LOCATION8;
    [[vk::location(9)]] float fog_depth : LOCATION9;
    // where on the water this is, in the plane its sheet was meshed in (0 for a draw that is not water)
    [[vk::location(10)]] float2 surface : LOCATION10;
    // the vertex's clip position in the frame before, which the motion pass's vertex entries write (zero in every other pass)
    [[vk::location(11)]] float4 previous : LOCATION11;
};

// A mesh with positions, normals, coordinates and colours, and nothing in the mapped inputs.
MappedInput unmapped(float3 position, float3 normal, float2 uv, float4 color) {
    MappedInput result = {};
    result.position = position;
    result.normal = normal;
    result.uv = uv;
    result.color = color;
    return result;
}

MappedInput plain_input(VertexInput input) {
    return unmapped(input.position, input.normal, input.uv, input.color);
}

// Where on the unit square a direction's baked view lives (octahedral.direction_to_uv; pbr.vert's octahedralUV).
float2 octahedral_uv(float3 direction, bool hemi) {
    float3 d = normalize(direction);
    if (hemi) d.y = abs(d.y);
    d = d / (abs(d.x) + abs(d.y) + abs(d.z));
    float2 uv;
    if (hemi) {
        uv = float2(d.x + d.z, d.z - d.x);
    } else if (d.y >= 0.0) {
        uv = d.xz;
    } else {
        uv = float2((1.0 - abs(d.z)) * (d.x >= 0.0 ? 1.0 : -1.0), (1.0 - abs(d.x)) * (d.z >= 0.0 ? 1.0 : -1.0));
    }
    return clamp(uv * 0.5 + 0.5, float2(0.0), float2(1.0));
}

static const float2 QUAD_CORNERS[6] = {
    float2(-0.5, -0.5), float2(0.5, -0.5), float2(0.5, 0.5),
    float2(-0.5, -0.5), float2(0.5, 0.5), float2(-0.5, 0.5)};

// The clip position of a corner of the square a point is drawn as, about the point at `clip`, `distance_to` from the eye: the size is
// _pointsize_inc.glsl's (`sizes` the scale, minimum and maximum in pixels), on the target of `frame.extras.yz` pixels.
float4 square_corner(uint corner, float4 clip, float distance_to, float3 sizes, float3 attenuation) {
    float divisor = attenuation.x + attenuation.y * distance_to + attenuation.z * distance_to * distance_to;
    float size = sizes.z;
    if (divisor > 0.0) size = sizes.x / divisor;
    size = clamp(size, sizes.y, sizes.z);
    float2 offset = QUAD_CORNERS[corner] * size * 2.0 / frame.extras.yz;
    return float4(clip.xy + offset * clip.w, clip.z, clip.w);
}

VertexOutput place(MappedInput input_vertex, Object surface, uint instance) {
    MappedInput input = input_vertex;
    VertexOutput result = {};
    if ((FEATURES & FEATURE_WAVES) != 0u) {
        uint state = uint(surface.scope.y + 0.5);
        Waved moved = waved(input.position, input.normal, draw_states[state].wave0, draw_states[state].wave1, draw_states[state].wave2, draw_states[state].wave3);
        // The ripple is read where the point is on the undisturbed sheet: a crest moves the vertex within the sheet's plane.
        result.surface = input.position.xz;
        input.position = moved.position;
        input.normal = moved.normal;
    }
    float4 placed = mul(surface.model_view, float4(input.position, 1.0));
    // Normalised here as pbr.vert does: vertices whose normals the matrix leaves of different lengths (a non-uniform
    // scale) then interpolate the same weights.
    float3 turned = mul(surface.normal_matrix, float4(input.normal, 0.0)).xyz;
    float turned_length = length(turned);
    result.normal = turned_length > 0.0 ? turned / turned_length : turned;
    result.uv = input.uv;
    if ((FEATURES & FEATURE_CARDS) != 0u) {
        float4 card = draw_states[uint(surface.scope.y + 0.5)].card;
        if (card.x > 0.0) {
            // An octahedral impostor: the quad hangs off the object's origin, turned flat to the viewer and as large as the model it stands
            // for, showing the view of the atlas that matches the direction the object is looked at from, half a texel in from the tile's edge.
            float3 origin = move_of(surface.model_view);
            float scale = mean_scale(surface.model_view);
            float3 to_eye = mul(-origin, (float3x3)surface.model_view);
            float views = card.x;
            float2 cell = floor(min(octahedral_uv(to_eye, card.y > 0.5) * views, float2(views - 0.001)));
            float side = 1.0 / views;
            placed = float4(origin + float3(input.position.xy * scale, 0.0), 1.0);
            result.normal = float3(0.0, 0.0, 1.0);
            result.uv = cell * side + card.z + input.uv * (side - 2.0 * card.z);
        }
    }
    result.eye = placed.xyz;
    result.clip = mul(frame.projection, placed);
    if (mapping.layer_generator.x > 0u) {
        // X3D's TextureCoordinateGenerator makes the first coordinate set from the vertex.
        LocalFrame own;
        own.position = input.position;
        own.normal = input.normal;
        own.eye = local_eye(surface);
        result.uv = tex_gen_make(mapping.layer_generator.x, mapping.layer_generator_parameters[0],
                                 mapping.layer_generator_parameters[1], own, placed.xyz, normalize(result.normal)).xy;
    }
    result.color = input.color;
    // A tangent is a direction along the surface: it turns with the model-view, not the normal matrix.
    float3 tangent = mul(surface.model_view, float4(input.tangent.xyz, 0.0)).xyz;
    float length_of = length(tangent);
    float3 unit = float3(0.0);
    if (length_of > 0.0) unit = tangent / length_of;
    result.tangent = float4(unit, input.tangent.w);
    result.uv1 = input.uv1;
    result.uv3 = input.uv3;
    result.instance = instance;
    result.local = input.position;
    result.fog_depth = input.fog_depth;
    return result;
}

// Puts the far depth over the area a pass draws into, where a layer clears the depth buffer.
[shader("vertex")]
float4 depth_reset_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    float2 corner = float2(float((index << 1u) & 2u), float(index & 2u));
    return float4(corner * 2.0 - 1.0, 1.0, 1.0);
}

// Clears the area a pass draws into to the frame's fill colour and the far depth, where a view is styled with a background colour.
[shader("fragment")]
float4 fill_fragment() : SV_Target {
    return frame.fill;
}

[shader("vertex")]
VertexOutput vertex_main(VertexInput input) {
    return place(plain_input(input), object, 0u);
}

[shader("vertex")]
VertexOutput vertex_mapped(MappedInput input) {
    return place(input, object, 0u);
}

// A point of a PBRMesh: a square of the point's size about the vertex, every corner carrying the vertex's own eye position, normal and
// coordinates.  The vertex buffers step once an instance, which is a point.
VertexOutput squared(VertexOutput centre, uint corner) {
    VertexOutput result = centre;
    result.clip = square_corner(corner, centre.clip, length(centre.eye), mapping.point_size.xyz, mapping.point_attenuation.xyz);
    return result;
}

[shader("vertex")]
VertexOutput vertex_sprite(VertexInput input, uint corner : SV_VulkanVertexID) {
    return squared(place(plain_input(input), object, 0u), corner);
}

[shader("vertex")]
VertexOutput vertex_sprite_mapped(MappedInput input, uint corner : SV_VulkanVertexID) {
    return squared(place(input, object, 0u), corner);
}

[shader("vertex")]
VertexOutput vertex_instanced(VertexInput input, uint instance : SV_VulkanInstanceID) {
    return place(plain_input(input), instances[instance], instance);
}

[shader("vertex")]
VertexOutput vertex_instanced_mapped(MappedInput input, uint instance : SV_VulkanInstanceID) {
    return place(input, instances[instance], instance);
}

// A draw into the pick targets: the draw's index in the frame's pick table is its first instance, which
// the fragment writes as the id of the surface it is on, with the surface's window depth.  The fragment shades as a
// lit one does so that it discards where a lit one does (an alpha mask), and the colour is not kept.
[shader("vertex")]
VertexOutput vertex_pick(VertexInput input, uint instance : SV_VulkanInstanceID) {
    return place(plain_input(input), object, instance);
}

[shader("vertex")]
VertexOutput vertex_pick_mapped(MappedInput input, uint instance : SV_VulkanInstanceID) {
    return place(input, object, instance);
}

// A skinned mesh's vertex: the mapped inputs, and the joints (as floats) and weights that pose it (jointpalette.SKIN_LAYOUT).
struct SkinnedInput {
    [[vk::location(0)]] float3 position : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
    [[vk::location(2)]] float2 uv : LOCATION2;
    [[vk::location(3)]] float4 color : LOCATION3;
    [[vk::location(4)]] float4 tangent : LOCATION4;
    [[vk::location(5)]] float2 uv1 : LOCATION5;
    [[vk::location(6)]] float4 uv3 : LOCATION6;
    [[vk::location(9)]] float fog_depth : LOCATION9;
    [[vk::location(7)]] float4 joints : LOCATION7;
    [[vk::location(8)]] float4 weights : LOCATION8;
};

// The blend of the four joints a vertex follows (_skinning_inc.glsl's applySkin).  The draw's first joint is
// `scope.w` less one; 0 there is a mesh with no pose, which keeps its rest pose.
float4x4 skin_of(float4 joints, float4 weights, uint first) {
    return weights.x * joint_palette[first + uint(joints.x)] + weights.y * joint_palette[first + uint(joints.y)]
         + weights.z * joint_palette[first + uint(joints.z)] + weights.w * joint_palette[first + uint(joints.w)];
}

// The normal `normal` carried by the blend of joints `skin`: the cofactor of its upper 3 by 3 matrix, which is the inverse transpose up to a scale, so that
// a joint scaled unevenly turns the normal as it turns the surface.  The sign of the determinant keeps a mirrored joint's normal on the side of its surface.
float3 skin_normal(float4x4 skin, float3 normal) {
    float3 a = skin[0].xyz;
    float3 b = skin[1].xyz;
    float3 c = skin[2].xyz;
    float3x3 cofactor = float3x3(cross(b, c), cross(c, a), cross(a, b));
    float3 turned = mul(cofactor, normal);
    if (dot(a, cofactor[0]) < 0.0) turned = -turned;
    return dot(turned, turned) > 1e-20 ? normalize(turned) : normal;
}

MappedInput pose_of(SkinnedInput input, Object surface) {
    MappedInput posed = {input.position, input.normal, input.uv, input.color, input.tangent, input.uv1, input.uv3, input.fog_depth};
    if (surface.scope.w > 0.0) {
        float4x4 skin = skin_of(input.joints, input.weights, uint(surface.scope.w) - 1u);
        float3x3 rotation = (float3x3)skin;
        posed.position = mul(skin, float4(input.position, 1.0)).xyz;
        posed.normal = skin_normal(skin, input.normal);
        posed.tangent = float4(mul(rotation, input.tangent.xyz), input.tangent.w);
    }
    return posed;
}

[shader("vertex")]
VertexOutput vertex_skinned(SkinnedInput input) {
    return place(pose_of(input, object), object, 0u);
}

// A skinned shape that stands for placements (an InstancedShape): each instance's record is the shape's own block placed, with the shape's first joint.
[shader("vertex")]
VertexOutput vertex_skinned_instanced(SkinnedInput input, uint instance : SV_VulkanInstanceID) {
    return place(pose_of(input, instances[instance]), instances[instance], instance);
}

[shader("vertex")]
VertexOutput vertex_skinned_pick(SkinnedInput input, uint instance : SV_VulkanInstanceID) {
    return place(pose_of(input, object), object, instance);
}

static const uint VERTEX_FLOATS = 12u;

float3 wire_position(uint face, uint corner) {
    uint at = wire_indices[3u * face + corner] * VERTEX_FLOATS;
    return float3(wire_vertices[at], wire_vertices[at + 1u], wire_vertices[at + 2u]);
}

float3 wire_normal(uint at) {
    return float3(wire_vertices[at + 3u], wire_vertices[at + 4u], wire_vertices[at + 5u]);
}

// The vertex at float `at` of the mesh in the storage buffers, at `position` and with `normal`.
MappedInput wire_input(uint at, float3 position, float3 normal) {
    float2 uv = float2(wire_vertices[at + 6u], wire_vertices[at + 7u]);
    float4 color = float4(wire_vertices[at + 8u], wire_vertices[at + 9u], wire_vertices[at + 10u], wire_vertices[at + 11u]);
    return unmapped(position, normal, uv, color);
}

// Corner `corner` (0 to 2) of triangle `face` of the mesh in the storage buffers, placed as any vertex is.
VertexOutput wire_corner(uint face, uint corner) {
    uint at = wire_indices[3u * face + corner] * VERTEX_FLOATS;
    return place(wire_input(at, wire_position(face, corner), wire_normal(at)), object, 0u);
}

// Whether the corners `a`, `b` and `c` of a triangle make one the draw's culling drops: their winding as the eye sees them
// against the draw's (Mapping.x3d.w: 1 culls the back of a counterclockwise triangle, -1 of a clockwise one, 0 nothing).
bool wire_wound_away(float3 a, float3 b, float3 c) {
    float winding = mapping.x3d.w;
    if (winding == 0.0) return false;
    float3 ea = mul(object.model_view, float4(a, 1.0)).xyz;
    float3 eb = mul(object.model_view, float4(b, 1.0)).xyz;
    float3 ec = mul(object.model_view, float4(c, 1.0)).xyz;
    return dot(cross(eb - ea, ec - ea), -ea) * winding <= 0.0;
}

// A culled triangle's corners are all put beyond the far plane, so the primitive made of them is clipped away.
static const float4 CULLED_CLIP = float4(0.0, 0.0, 2.0, 1.0);

VertexOutput wire_vertex(uint face, uint corner) {
    VertexOutput result = wire_corner(face, corner);
    if (wire_wound_away(wire_position(face, 0u), wire_position(face, 1u), wire_position(face, 2u))) result.clip = CULLED_CLIP;
    return result;
}

// The joints and weights of vertex `vertex` of a skinned mesh in the storage buffers.
void wire_joints(uint vertex, out float4 joints, out float4 weights) {
    uint at = 8u * vertex;
    joints = float4(wire_skin[at], wire_skin[at + 1u], wire_skin[at + 2u], wire_skin[at + 3u]);
    weights = float4(wire_skin[at + 4u], wire_skin[at + 5u], wire_skin[at + 6u], wire_skin[at + 7u]);
}

// The same for a skinned mesh: each corner is posed by the draw's range of the palette first, as ``pose_of`` poses a vertex, the winding of
// the posed corners decides the culling, and a draw with no pose yet (`scope.w` 0) keeps the rest pose.
float3 wire_posed_position(uint face, uint corner) {
    float3 position = wire_position(face, corner);
    if (object.scope.w <= 0.0) return position;
    float4 joints, weights;
    wire_joints(wire_indices[3u * face + corner], joints, weights);
    return mul(skin_of(joints, weights, uint(object.scope.w) - 1u), float4(position, 1.0)).xyz;
}

VertexOutput wire_posed_vertex(uint face, uint corner) {
    uint vertex = wire_indices[3u * face + corner];
    uint at = vertex * VERTEX_FLOATS;
    float3 turned = wire_normal(at);
    if (object.scope.w > 0.0) {
        float4 joints, weights;
        wire_joints(vertex, joints, weights);
        float4x4 skin = skin_of(joints, weights, uint(object.scope.w) - 1u);
        turned = skin_normal(skin, turned);
    }
    VertexOutput result = place(wire_input(at, wire_posed_position(face, corner), turned), object, 0u);
    if (wire_wound_away(wire_posed_position(face, 0u), wire_posed_position(face, 1u), wire_posed_position(face, 2u))) {
        result.clip = CULLED_CLIP;
    }
    return result;
}

[shader("vertex")]
VertexOutput vertex_wire_skinned_lines(uint index : SV_VulkanVertexID, uint face : SV_VulkanInstanceID) {
    uint edge = index / 2u;
    return wire_posed_vertex(face, (edge + index % 2u) % 3u);
}

[shader("vertex")]
VertexOutput vertex_wire_skinned_points(uint index : SV_VulkanVertexID, uint face : SV_VulkanInstanceID) {
    return wire_posed_vertex(face, index);
}

// Each instance is a triangle, drawn as its three edges: six vertices, the edge's two corners in turn.
[shader("vertex")]
VertexOutput vertex_wire_lines(uint index : SV_VulkanVertexID, uint face : SV_VulkanInstanceID) {
    uint edge = index / 2u;
    return wire_vertex(face, (edge + index % 2u) % 3u);
}

// Each instance is a triangle, drawn as its three corners.
[shader("vertex")]
VertexOutput vertex_wire_points(uint index : SV_VulkanVertexID, uint face : SV_VulkanInstanceID) {
    return wire_vertex(face, index);
}

#endif
