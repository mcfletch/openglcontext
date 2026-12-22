#version 460
// A shadow ray that reached its light.
#extension GL_EXT_ray_tracing : require

layout(location = 1) rayPayloadInEXT float visible;

void main() {
    visible = 1.0;
}
