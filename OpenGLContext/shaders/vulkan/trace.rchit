#version 460
// The surface a ray struck: its interpolated normal, turned into the world, and
// its material.  Each instance's record names its normals and indices.
#extension GL_EXT_ray_tracing : require
#extension GL_EXT_buffer_reference2 : require

layout(buffer_reference, std430, buffer_reference_align = 4) readonly buffer Floats { float values[]; };
layout(buffer_reference, std430, buffer_reference_align = 4) readonly buffer Indices { uint values[]; };

struct Instance {
    Floats normals;
    Indices indices;
    vec4 base_metallic;
    vec4 emissive_roughness;
    vec4 flags;  // x: unlit
};
layout(set = 0, binding = 4, std430) readonly buffer Instances { Instance instances[]; };

struct Surface {
    vec3 position;
    float distance;
    vec3 normal;
    float metallic;
    vec3 base;
    float roughness;
    vec3 emissive;
    float unlit;
};
layout(location = 0) rayPayloadInEXT Surface found;

hitAttributeEXT vec2 barycentric;

vec3 normal_of(Instance instance, uint index) {
    return vec3(instance.normals.values[index * 3u], instance.normals.values[index * 3u + 1u],
                instance.normals.values[index * 3u + 2u]);
}

void main() {
    Instance instance = instances[gl_InstanceCustomIndexEXT];
    uint first = uint(gl_PrimitiveID) * 3u;
    vec3 weights = vec3(1.0 - barycentric.x - barycentric.y, barycentric);
    vec3 normal = normal_of(instance, instance.indices.values[first]) * weights.x
                + normal_of(instance, instance.indices.values[first + 1u]) * weights.y
                + normal_of(instance, instance.indices.values[first + 2u]) * weights.z;
    found.position = gl_WorldRayOriginEXT + gl_WorldRayDirectionEXT * gl_HitTEXT;
    found.distance = gl_HitTEXT;
    found.normal = normalize((normal * gl_WorldToObjectEXT).xyz);
    found.base = instance.base_metallic.rgb;
    found.metallic = instance.base_metallic.a;
    found.emissive = instance.emissive_roughness.rgb;
    found.roughness = instance.emissive_roughness.a;
    found.unlit = instance.flags.x;
}
