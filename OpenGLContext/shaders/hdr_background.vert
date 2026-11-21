#version 330 core

// Skybox pass for an equirectangular HDR panorama. The cube vertices double as the
// view direction (the background is drawn at infinity, so only orientation matters);
// the fragment shader maps that direction into the panorama.
layout(location = 2) in vec3 aPosition;  // required

out vec3 vDir;

layout(std140) uniform SkyBlock {
    mat4 mvpMatrix;
    float skyExposure;   // the camera's exposure times the display's
    bool hdrOutput;      // bloom pass: emit linear HDR, defer the tone map
};

void main() {
    vDir = aPosition;
    gl_Position = mvpMatrix * vec4(aPosition, 1.0);
}
