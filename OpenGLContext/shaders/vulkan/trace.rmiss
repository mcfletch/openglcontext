#version 460
// A primary or mirror ray that left the scene.
#extension GL_EXT_ray_tracing : require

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

void main() {
    found.distance = -1.0;
}
