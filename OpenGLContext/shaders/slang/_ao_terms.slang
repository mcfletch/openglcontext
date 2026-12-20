// The terms ambient occlusion scales the image-based light by (ao_apply.slang, screen_apply.slang): Jimenez's multi-bounce approximation of the
// diffuse visibility, and the overlap of the visibility cone with the cone of the specular lobe (Oat and Sander, "Ambient Aperture Lighting", 2007).
#ifndef OGLC_AO_TERMS
#define OGLC_AO_TERMS

static const float AO_PI = 3.14159265;

float multi_bounce(float visibility, float albedo) {
    float a = 2.0404 * albedo - 0.3324;
    float b = -4.7951 * albedo + 0.6417;
    float c = 2.7552 * albedo + 0.6903;
    return max(visibility, ((visibility * a + b) * visibility + c) * visibility);
}

// The area of the overlap of two caps of half-angles a and b, their axes delta apart, as a share of a cap of half-angle b.
float cap_overlap(float a, float b, float delta) {
    float low = abs(a - b);
    float whole = 2.0 * AO_PI * (1.0 - cos(min(a, b)));
    if (delta >= a + b) return 0.0;
    float t = 0.0;
    if (delta > low) t = (delta - low) / max(a + b - low, 1e-4);
    float share = smoothstep(0.0, 1.0, 1.0 - t);
    return share * whole / max(2.0 * AO_PI * (1.0 - cos(b)), 1e-4);
}

#endif
