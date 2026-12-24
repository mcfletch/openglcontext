// The frame's block as every shader that lights reads it (webgpuscene.pack_frame), the zones' environment layers
// (webgpuzones.py), what a punctual light gives a point, the sRGB decode and the analytic sky.  It declares no binding.
#ifndef OGLC_FRAME
#define OGLC_FRAME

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

// The flags of a light (Light.position.w, webgpulights.FLAGS): LIGHT_FACES for a point light that lights only the side `direction` faces, by
// the cosine to it (a glowing panel); LIGHT_GLOWS for a light made from a glowing shape (passes/webgpuemitters.py), whose shadow rays meet the
// shapes that do not glow (light_casts).
static const uint LIGHT_FACES = 1u;
static const uint LIGHT_GLOWS = 2u;

uint light_flags(Light light) {
    return uint(max(light.position.w, 0.0) + 0.5);
}

// The mask a shadow ray toward `light` is traced with, where `casts` is the mask of a ray toward any light (webgpurays.CASTS, 1, or
// THINNED_CASTS, 16): toward a light made from a glowing shape, the same placements less the glowing shapes (webgpurays.DARK_CASTS, 32, and
// THINNED_DARK_CASTS, 64), so that a glowing shape does not shadow its own light.
uint light_casts(Light light, uint casts) {
    if ((light_flags(light) & LIGHT_GLOWS) == 0u) return casts;
    return ((casts & 1u) != 0u ? 32u : 0u) | ((casts & 16u) != 0u ? 64u : 0u);
}

struct Frame {
    float4x4 projection;
    // rgb: the flat ambient fill, w: 1 for a document, whose displayed colours are tone-mapped
    float4 ambient;
    // x: exposure, y: tone curve code, z: 1 where colours are lit in linear light, w: lights in use
    float4 display;
    // rgb: the fog colour, w: its density (the reciprocal of the visibility range)
    float4 fog;
    // x: the fog mode: 0 none, 1 aerial, 2 linear, 3 exponential, yz: the target's size in pixels,
    // w: 1 where the frame is drawn as linear HDR for the bloom composite to tone-map
    float4 extras;
    // x: the environment light, 0 off, 1 the analytic sky or 2 the prefiltered probe, y: its intensity,
    // z: the studio fill of a non-metal, w: the highest mip level of the probe's specular map
    float4 ibl;
    // eye space to world space, which the sky is in
    float4x4 eye_to_world;
    // x: 1 where every face is lit with its own normal, y: 1 where colours X3D gives as displayed are lit in linear
    // light, z: 1 where a document's Material is lit without its textures and the result multiplied by its main texture
    float4 x3d;
    // x: the index in the light buffer of this view's first light, y: the index in the tile buffer of its tile lists (0xFFFFFFFF where
    // a pixel is lit by all its lights), z: tiles across a row of them, w: the frame's number, which varies the choice among a pixel's lights
    uint4 light_info;
    // The texture projectors: world space to each one's clip space; the colour with its intensity in w; the place with
    // 1 in w for a perspective; the direction with the bounds in w (bit 0 near, bit 1 far); x of the count: how many cast
    float4x4 projector_matrices[4];
    float4 projector_colors[4];
    float4 projector_places[4];
    float4 projector_aims[4];
    uint4 projector_count;
    // The rectangle this view or layer is drawn into, in pixels of the target from its top left (x, y, width, height), and
    // the target's size in xy, the level-of-detail bias of the material maps in z, and in w 1 where the view is drawn turned
    // over in y, its first row being what GL's first row holds (a cube face, a mirror's view)
    float4 area;
    float4 target_size;
    // the colour a view is cleared to (ViewStyle.background), which `fill_fragment` draws over the view's area
    float4 fill;
    // The weather (passes/webgpuweather.py; _weather.slang): x the wetness, y the puddles, z the rain, w the clock in seconds; then
    // x the puddles' frequency a metre, yz the wind, w 1 where the frame has weather.
    float4 weather[2];
    // The rows of the turn from a world direction to the direction the scene's environment is read in: the inverse of the
    // rotation the bound background is drawn with
    float4 environment_turn[3];
};

// The environment layers of the zones that reach a draw (_zone_inc.glsl's uniforms), bottom first.
struct ZoneState {
    // x: how many layers are in use
    float4 count;
    // each layer's shape: 0 where the object is wholly inside, so the layer is a constant, 1 box, 2 sphere, 3 ellipsoid, 4 capsule, 5 cylinder
    float4 kinds;
    // world space to the shape's own frame
    float4x4 to_local[4];
    // the shape's dimensions, by kind
    float4 shape[4];
    // each layer's intensity, blend in metres and probe layer (-1 the scene's, -2 none)
    float4 light[4];
};

float spot_attenuation(Light light, float3 to_light) {
    float3 spot_direction = normalize(light.direction.xyz);
    float cos_a = dot(-to_light, spot_direction);
    float cutoff = cos(light.spot.y);
    float beam = cos(light.spot.x);
    float t = clamp((cos_a - cutoff) / max(beam - cutoff, 1e-4), 0.0, 1.0);
    return t * t;
}

// The share of a light that arrives at `at` for its distance and cone, and `l`, the unit vector toward it, both in
// the space the light is given in.  A directional light arrives whole.
float light_attenuation(Light light, float3 at, out float3 l) {
    int kind = int(light.kind.x + 0.5);
    if (kind == 1) {
        l = normalize(-light.direction.xyz);
        return 1.0;
    }
    float3 to_light = light.position.xyz - at;
    float dist = length(to_light);
    l = to_light / max(dist, 1e-4);
    float3 a = light.attenuation.xyz;
    float attenuation = 1.0 / max(a.x + a.y * dist + a.z * dist * dist, max(light.kind.w, 1e-4));
    if (light.attenuation.w > 0.0) {
        float reach = dist / light.attenuation.w;
        reach = reach * reach;
        attenuation = attenuation * clamp(1.0 - reach * reach, 0.0, 1.0);
    }
    if (light.kind.z > 0.0 && dist > light.kind.z) attenuation = 0.0;
    if (kind == 3) attenuation = attenuation * spot_attenuation(light, l);
    else if ((light_flags(light) & LIGHT_FACES) != 0u) attenuation = attenuation * max(dot(-l, normalize(light.direction.xyz)), 0.0);
    return attenuation;
}

float3 srgb_to_linear(float3 c) {
    float3 low = c / 12.92;
    float3 high = pow((c + float3(0.055)) / 1.055, float3(2.4));
    return select(c <= float3(0.04045), low, high);
}

// --- The analytic sky: pbr.frag's envColor, envBRDFApprox and iblMode 1 ----------

// A neutral studio: bright above, dark below, so a metal reflects a bright-on-dark sky.
float3 env_color(float3 dir) {
    float t = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    float3 sky = float3(0.55, 0.56, 0.58);
    float3 horizon = float3(0.32, 0.32, 0.33);
    float3 ground = float3(0.03, 0.03, 0.03);
    float3 c = lerp(horizon, sky, smoothstep(0.45, 1.0, t));
    c = lerp(c, ground, smoothstep(0.45, 0.0, t));
    return c;
}

// Karis' approximation of the split-sum scale and bias.
float2 env_brdf_approx(float n_dot_v, float rough) {
    float4 c0 = float4(-1.0, -0.0275, -0.572, 0.022);
    float4 c1 = float4(1.0, 0.0425, 1.04, -0.04);
    float4 r = rough * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * n_dot_v)) * r.x + r.y;
    return float2(-1.04, 1.04) * a004 + r.zw;
}

#endif
