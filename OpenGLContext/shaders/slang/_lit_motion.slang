// The motion pass (motionbuffers.py): how far the surface point moved on the screen since the frame before, in normalised device
// coordinates, with 1 in alpha where a draw wrote it.  The table holds the unjittered projection of this frame and of the frame before,
// then the model-view each draw of one shape had in the frame before; that draw's place in it is its first instance.  An instanced
// draw reads the model-view each instance had from `instance_before`, by the instance's place in `instances`.  The vertex entries place
// the vertex's own position by the matrices of the frame before, and a skinned draw's by the joint palette of the frame before, and
// write the clip position that gives in `previous`.
#ifndef OGLC_LIT_MOTION
#define OGLC_LIT_MOTION
#include "_lit_frame.slang"
#include "_lit_vertex.slang"

[[vk::binding(1, 0)]] StructuredBuffer<float4x4> motion_table;
[[vk::binding(2, 0)]] StructuredBuffer<float4x4> previous_palette;
[[vk::binding(3, 0)]] StructuredBuffer<float4x4> instance_before;

float4 previous_clip(float4x4 model_view, float3 position) {
    return mul(motion_table[1u], mul(model_view, float4(position, 1.0)));
}

// The blend of the four joints a vertex follows in the palette of the frame before (`skin_of` with `previous_palette`).
float4x4 previous_skin(float4 joints, float4 weights, uint first) {
    return weights.x * previous_palette[first + uint(joints.x)] + weights.y * previous_palette[first + uint(joints.y)]
         + weights.z * previous_palette[first + uint(joints.z)] + weights.w * previous_palette[first + uint(joints.w)];
}

// The rest position of a skinned vertex posed by the palette of the frame before (`pose_of` with `previous_palette`).
float3 previous_pose(SkinnedInput input, Object surface) {
    if (surface.scope.w > 0.0) {
        return mul(previous_skin(input.joints, input.weights, uint(surface.scope.w) - 1u), float4(input.position, 1.0)).xyz;
    }
    return input.position;
}

// `placed`, with the clip position of `position` placed by the model-view of the frame before.
VertexOutput with_previous(VertexOutput placed, float4x4 model_view, float3 position) {
    VertexOutput result = placed;
    result.previous = previous_clip(model_view, position);
    return result;
}

[shader("vertex")]
VertexOutput vertex_motion(VertexInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(plain_input(input), object, instance), motion_table[2u + instance], input.position);
}

[shader("vertex")]
VertexOutput vertex_motion_mapped(MappedInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(input, object, instance), motion_table[2u + instance], input.position);
}

[shader("vertex")]
VertexOutput vertex_motion_skinned(SkinnedInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(pose_of(input, object), object, instance), motion_table[2u + instance], previous_pose(input, object));
}

[shader("vertex")]
VertexOutput vertex_motion_instanced(VertexInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(plain_input(input), instances[instance], instance), instance_before[instance], input.position);
}

[shader("vertex")]
VertexOutput vertex_motion_instanced_mapped(MappedInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(input, instances[instance], instance), instance_before[instance], input.position);
}

[shader("vertex")]
VertexOutput vertex_motion_skinned_instanced(SkinnedInput input, uint instance : SV_VulkanInstanceID) {
    return with_previous(place(pose_of(input, instances[instance]), instances[instance], instance), instance_before[instance],
                         previous_pose(input, instances[instance]));
}

// The lines and points of a mesh drawn in the wireframe and point shadings.  The colour pass draws a triangle to each instance; the motion pass
// draws the whole mesh as one instance, whose place in the table is its instance index, and takes the triangle from the vertex index: six
// vertices a triangle for its three edges, three for its three corners.
float3 wire_previous_position(uint face, uint corner) {
    float3 position = wire_position(face, corner);
    if (object.scope.w <= 0.0) return position;
    float4 joints, weights;
    wire_joints(wire_indices[3u * face + corner], joints, weights);
    return mul(previous_skin(joints, weights, uint(object.scope.w) - 1u), float4(position, 1.0)).xyz;
}

uint wire_line_corner(uint index) {
    return (index % 6u / 2u + index % 2u) % 3u;
}

VertexOutput wire_motion(uint face, uint corner, uint instance) {
    return with_previous(wire_vertex(face, corner), motion_table[2u + instance], wire_position(face, corner));
}

VertexOutput wire_skinned_motion(uint face, uint corner, uint instance) {
    return with_previous(wire_posed_vertex(face, corner), motion_table[2u + instance], wire_previous_position(face, corner));
}

[shader("vertex")]
VertexOutput vertex_motion_wire_lines(uint index : SV_VulkanVertexID, uint instance : SV_VulkanInstanceID) {
    return wire_motion(index / 6u, wire_line_corner(index), instance);
}

[shader("vertex")]
VertexOutput vertex_motion_wire_points(uint index : SV_VulkanVertexID, uint instance : SV_VulkanInstanceID) {
    return wire_motion(index / 3u, index % 3u, instance);
}

[shader("vertex")]
VertexOutput vertex_motion_wire_skinned_lines(uint index : SV_VulkanVertexID, uint instance : SV_VulkanInstanceID) {
    return wire_skinned_motion(index / 6u, wire_line_corner(index), instance);
}

[shader("vertex")]
VertexOutput vertex_motion_wire_skinned_points(uint index : SV_VulkanVertexID, uint instance : SV_VulkanInstanceID) {
    return wire_skinned_motion(index / 3u, index % 3u, instance);
}

float4 motion_shift(VertexOutput input) {
    float4 now = mul(motion_table[0u], float4(input.eye, 1.0));
    if (now.w <= 1e-4 || input.previous.w <= 1e-4) return float4(0.0);
    return float4(now.xy / now.w - input.previous.xy / input.previous.w, 0.0, 1.0);
}

#endif
