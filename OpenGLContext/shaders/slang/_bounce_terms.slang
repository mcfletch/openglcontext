// What the bounce light of a frame replaces of its lit colour (ssgi_apply.slang, _screen_apply.slang): the covered share of the image-based
// diffuse light by the light gathered, and, where the light is traced, the share of the image-based specular light the walls hide.
#ifndef OGLC_BOUNCE_TERMS
#define OGLC_BOUNCE_TERMS

// How much a texel of the half-size estimates counts for a pixel `z` in front of the eye with the normal `n`.
float bounce_weight(float z, float other_z, float3 n, float3 other_n) {
    return exp(-abs(other_z - z) / (0.03 * z + 0.02)) * pow(max(dot(n, other_n), 0.0), 16.0);
}

// An estimate with its alpha as a coverage: the traced estimate's counts the frames it holds (rt_gi_resolve.slang), and any of them covers the pixel.
float4 bounce_estimate(float4 estimate) {
    return float4(estimate.rgb, min(estimate.a, 1.0));
}

float bounce_coverage(float4 found) {
    return clamp(found.a, 0.0, 1.0);
}

// The share of the image-based specular light the surface keeps: the light found over `irradiance`, the environment's on the surface, by
// luminance, eased in by the coverage; all of it where the light is not `traced`.
float bounce_keep(float4 found, float irradiance, bool traced) {
    if (!traced || irradiance <= 1e-4) return 1.0;
    float arriving = dot(found.rgb, float3(0.2126, 0.7152, 0.0722));
    return lerp(1.0, clamp(arriving / irradiance, 0.0, 1.0), bounce_coverage(found));
}

// The colour with the light found. `ambient` is the G-buffer's image-based diffuse light, its alpha the share of the surface's diffuse light
// that comes from in front, and `specular` the image-based specular light left in the colour.
float3 bounce_lit(float3 colour, float4 found, float4 ambient, float3 diffuse_colour, float3 specular, float keep) {
    float3 gathered = diffuse_colour * ambient.a * found.rgb;
    return max(colour - bounce_coverage(found) * ambient.rgb + gathered - (1.0 - keep) * specular, float3(0.0));
}

#endif
