#version 330 core

// Reflections applied to a lit frame (passes/screenspacereflections.py). Where the filtered rays cover a pixel,
// the part of its image-based specular light they cover is replaced by what they found, which the specular lobe
// weights as it weights the environment. What is left of the image-based specular light is written for
// ambient occlusion to scale: a reflection of the scene is not occluded.

in vec2 uv;
layout(location = 0) out vec4 colourOut;
layout(location = 1) out vec4 specularOut;

layout(std140) uniform SsrBlock {
    mat4 invProjection;
    mat4 projection;
    mat4 eyeToPrevious;
    vec4 params;
    vec4 sizes;
    vec4 history;
};

uniform sampler2D scene;
uniform sampler2D gSurface;
uniform sampler2D gAmbientSpecular;
uniform sampler2D gSpecularWeight;
uniform sampler2D reflection;

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    vec4 colour = texelFetch(scene, pixel, 0);
    vec4 surface = texelFetch(gSurface, pixel, 0);
    vec3 specular = texelFetch(gAmbientSpecular, pixel, 0).rgb;
    float kind = surface.b * 255.0;
    if (kind < 0.5 || kind > 4.5) {
        colourOut = colour;
        specularOut = vec4(specular, 1.0);
        return;
    }
    // Reflections fade out over the last fifth of the roughness they are asked for.
    float fade = 1.0 - smoothstep(0.8 * params.x, params.x, surface.r);
    vec4 found = texelFetch(reflection, pixel, 0);
    float coverage = clamp(found.a, 0.0, 1.0) * fade;
    vec3 weight = texelFetch(gSpecularWeight, pixel, 0).rgb;
    vec3 result = colour.rgb - coverage * specular + found.rgb * fade * weight;
    colourOut = vec4(max(result, vec3(0.0)), colour.a);
    specularOut = vec4((1.0 - coverage) * specular, 1.0);
}
