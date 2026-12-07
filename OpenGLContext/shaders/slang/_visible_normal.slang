// The direction a reflection ray of a rough surface leaves in: the view mirrored about a GGX visible normal (Heitz 2018).
// A module defines `PI` and includes _gradient_noise.slang first.
#ifndef OGLC_VISIBLE_NORMAL
#define OGLC_VISIBLE_NORMAL

// A direction from the distribution of the normals visible from `view`, both in the surface's frame (z is the normal).
float3 sample_visible_normal(float3 view, float alpha, float2 u) {
    float3 h = normalize(float3(alpha * view.x, alpha * view.y, view.z));
    float lensq = h.x * h.x + h.y * h.y;
    float3 t1 = float3(1.0, 0.0, 0.0);
    if (lensq > 0.0) t1 = float3(-h.y, h.x, 0.0) * rsqrt(lensq);
    float3 t2 = cross(h, t1);
    float r = sqrt(u.x);
    float phi = 2.0 * PI * u.y;
    float a = r * cos(phi);
    float b = r * sin(phi);
    float s = 0.5 * (1.0 + h.z);
    b = (1.0 - s) * sqrt(max(1.0 - a * a, 0.0)) + s * b;
    float3 n = a * t1 + b * t2 + sqrt(max(1.0 - a * a - b * b, 0.0)) * h;
    return normalize(float3(alpha * n.x, alpha * n.y, max(0.0, n.z)));
}

// A point of the unit square for the pixel at `at` in frame `frame`: a per-pixel offset (interleaved gradient noise, which spreads
// evenly among neighbouring pixels) advanced each frame by the steps of the R2 sequence (Roberts), so the points one pixel takes over
// successive frames cover the square evenly where independent random ones clump.
float2 low_discrepancy_sample(float2 at, float frame) {
    float2 offset = float2(gradient_noise(at), gradient_noise(at.yx * 1.7 + 3.0));
    return frac(offset + float2(0.7548776662, 0.5698402910) * frame);
}

// The reflection of `incident`, a unit eye-space direction toward the surface of normal `n`, about a normal visible to
// it for `roughness`.  `at` and `noise` pick the sample: the pixel's place and the frame's number.
float3 sample_reflection(float3 incident, float3 n, float roughness, float2 at, float noise) {
    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.99) up = float3(0.0, 0.0, 1.0);
    float3 tangent = normalize(cross(up, n));
    float3 bitangent = cross(n, tangent);
    float3 view = float3(dot(-incident, tangent), dot(-incident, bitangent), dot(-incident, n));
    float2 u = low_discrepancy_sample(at, noise);
    float alpha = max(roughness * roughness, 1e-3);
    float3 h = sample_visible_normal(view, alpha, u);
    return reflect(incident, normalize(h.x * tangent + h.y * bitangent + h.z * n));
}

#endif
