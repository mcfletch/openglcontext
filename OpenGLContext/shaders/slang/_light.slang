// A light as every shader that lights reads it (framescene.pack_light), and its flags.  It declares no binding.
#ifndef OGLC_LIGHT
#define OGLC_LIGHT

struct Light {
    // x: 0 off, 1 directional, 2 point, 3 spot. y: intensity. z: radius (0 for none). w: attenuation floor.
    float4 kind;
    // rgb: the colour, w: X3D's ambientIntensity
    float4 color;
    // xyz: where it is; w: the light's flags, LIGHT_FACES and LIGHT_GLOWS
    float4 position;
    float4 direction;
    // constant, linear, quadratic, range (0 for none)
    float4 attenuation;
    // beam width, cut-off angle (radians)
    float4 spot;
};

// The flags of a light (Light.position.w, lighttiles.FLAGS): LIGHT_FACES for a point light that lights only the side `direction` faces, by
// the cosine to it (a glowing panel); LIGHT_GLOWS for a light made from a glowing shape (passes/device/emitterlights.py), whose shadow rays meet the
// shapes that do not glow (light_casts).
static const uint LIGHT_FACES = 1u;
static const uint LIGHT_GLOWS = 2u;

uint light_flags(Light light) {
    return uint(max(light.position.w, 0.0) + 0.5);
}

// The mask a shadow ray toward `light` is traced with, where `casts` is the mask of a ray toward any light (rayrecords.CASTS, 1, or
// THINNED_CASTS, 16): toward a light made from a glowing shape, the same placements less the glowing shapes (rayrecords.DARK_CASTS, 32, and
// THINNED_DARK_CASTS, 64), so that a glowing shape does not shadow its own light.
uint light_casts(Light light, uint casts) {
    if ((light_flags(light) & LIGHT_GLOWS) == 0u) return casts;
    return ((casts & 1u) != 0u ? 32u : 0u) | ((casts & 16u) != 0u ? 64u : 0u);
}

#endif
