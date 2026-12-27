// The weight of a texel of a half-size traced signal toward a pixel of the frame, for the joint bilateral upsample of the
// passes that apply one: the texel's surface is the pixel's where it lies in the pixel's plane and the triangle it belongs
// to faces as the pixel's does, both from the depth, so that the tilt of a normal map does not tell one surface from two.
// _upsample.slang in GLSL.  A pass includes this after _gbuffer_inc.glsl and declares the sampler sceneDepth.

#include "_geometric_normal_inc.glsl"

// A pixel of the frame as the upsample sees it: where it is in the eye's space, the normal of its triangle and its distance.
struct UpsampleCentre {
    vec3 position;
    vec3 flatNormal;
    float distance;
};

vec3 positionOf(vec2 texel, ivec2 pixel) {
    return viewPositionAt((vec2(pixel) + 0.5) * texel, texelFetch(sceneDepth, pixel, 0).r);
}

UpsampleCentre upsampleCentre(vec2 texel, ivec2 pixel, vec3 shading) {
    vec3 position = positionOf(texel, pixel);
    return UpsampleCentre(position, resolvedNormal(texel, pixel, position, shading), -position.z);
}

// How alike the surface of the frame's pixel `other` is to the centre's: its distance from the centre's plane, and the
// angle between the triangles' normals.
float upsampleWeight(UpsampleCentre centre, vec2 texel, ivec2 other) {
    vec3 position = positionOf(texel, other);
    float offPlane = abs(dot(position - centre.position, centre.flatNormal));
    vec3 otherFlat = resolvedNormal(texel, other, position, viewNormalAt(other));
    float plane = exp(-offPlane / (UPSAMPLE_PLANE_SHARE * centre.distance + UPSAMPLE_PLANE_METRES));
    return plane * pow(max(dot(centre.flatNormal, otherFlat), 0.0), UPSAMPLE_NORMAL_POWER);
}
