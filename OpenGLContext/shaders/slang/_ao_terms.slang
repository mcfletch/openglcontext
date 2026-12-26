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

// The light an occluded surface loses.  `seen` is the visibility of the directions about it and `bent` the sum of the unoccluded ones, which
// `n` stands in for where it is nothing; `position` and `n` are the surface's in eye space, `kind` its class, and `diffuse` and `specular` the
// image-based light it reflects.
float3 occluded_light(float seen, float3 bent, float3 n, float3 position, float roughness, float albedo, float kind, float3 diffuse,
                      float3 specular) {
    if (dot(bent, bent) > 1e-8) bent = normalize(bent);
    else bent = n;
    // A surface seen edge on has too little of its area in a pixel for the search to read: its occlusion
    // fades out as the angle between its normal and the view closes to a right angle.
    float visibility = lerp(1.0, seen, smoothstep(0.0, 0.12, dot(n, normalize(-position))));
    // Where nothing occludes, the bent normal is the normal; it leans only as far as the occlusion says.
    bent = normalize(lerp(n, bent, smoothstep(0.0, 0.3, 1.0 - visibility)));

    float diffuse_visible = multi_bounce(visibility, albedo);
    float specular_visible = 1.0;
    if (kind < 4.5) {
        float3 r = reflect(normalize(position), n);
        float lobe = clamp(0.5 * AO_PI * roughness, 0.05, 0.5 * AO_PI);
        float cone = asin(sqrt(clamp(visibility, 0.0, 1.0)));
        float delta = acos(clamp(dot(bent, r), -1.0, 1.0));
        // Against what the lobe overlaps of an open hemisphere: the part of a lobe that points below the
        // surface is not occlusion.
        float open_overlap = cap_overlap(0.5 * AO_PI, lobe, acos(clamp(dot(n, r), -1.0, 1.0)));
        specular_visible = clamp(cap_overlap(cone, lobe, delta) / max(open_overlap, 1e-3), 0.0, 1.0);
    }
    return (1.0 - diffuse_visible) * diffuse + (1.0 - specular_visible) * specular;
}

#endif
