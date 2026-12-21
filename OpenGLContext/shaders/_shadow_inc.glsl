// Shared shadow-map sampling, spliced into vrml97_lighting.frag and pbr.frag at
// their shadow-include marker line so both stay in lock-step.
//
// The including shader must, before the marker, define MAX_LIGHTS,
// MAX_SHADOW_LIGHTS and MAX_CASCADES and SHADOW_SPOT/SHADOW_DIR/SHADOW_POINT,
// declare the varyings vPosition/vNormal, and declare `uniform mat4 eyeToWorld`.
//
// Texture-unit budget: spot maps and directional cascades are
// packed into ONE sampler2DArrayShadow (layer = slot*MAX_CASCADES + cascade;
// spot lights use cascade 0), with one raw view for the PCSS blocker search.
// Point shadows come from a single samplerCubeArrayShadow when SHADOW_CUBE_ARRAY
// is defined (GL 4.0 / ARB_texture_cube_map_array), else from one
// samplerCubeShadow per slot. That holds the lit program to a handful of
// fragment texture image units, where a map per slot would need twenty.

// resolveShadows() below hand-unrolls slots 0..3 with literal indices, because the
// per-slot cube-sampler fallback needs compile-time-constant sampler indices. That
// unroll and this ceiling must move together: if HARD_MAX_SHADOW_LIGHTS (Python)
// is ever raised past 4, slots >=4 would silently never get a shadow factor. Trip
// the compile instead of shipping missing shadows.
#if MAX_SHADOW_LIGHTS > 4
#error "_shadow_inc.glsl unrolls 4 shadow slots; extend resolveShadows() and the per-slot cube-sampler fallback before raising MAX_SHADOW_LIGHTS."
#endif

uniform int   shadowCount;
uniform int   shadowLightIndex[MAX_SHADOW_LIGHTS];
uniform int   shadowKind[MAX_SHADOW_LIGHTS];
uniform float shadowIntensity[MAX_SHADOW_LIGHTS];   // 0 no shadow .. 1 full (X3D shadowIntensity)
uniform vec3  shadowDepthBias[MAX_SHADOW_LIGHTS * MAX_CASCADES];  // world bias -> map depth
uniform float shadowNormalOffset;
uniform float shadowTexel;
uniform int   shadowSoft;
uniform float shadowLightSize;
uniform mat4  shadowMatrix[MAX_SHADOW_LIGHTS * MAX_CASCADES];   // eye -> light clip
uniform int   cascadeCount[MAX_SHADOW_LIGHTS];
uniform float cascadeSplit[MAX_SHADOW_LIGHTS * MAX_CASCADES];   // eye-space -z far per cascade
// 1 in a view the cascades were not fitted to: its eye depth says nothing about
// the fitted camera's splits, so the finest cascade whose map holds the
// fragment is used instead.
uniform int   cascadeByFit;
// Eye depths between which a directional light's shadow fades to none; end 0 is no fade.
uniform vec2  cascadeFade[MAX_SHADOW_LIGHTS];
uniform vec3  cubeLightPos[MAX_SHADOW_LIGHTS];                  // world-space light position
uniform float cubeNear[MAX_SHADOW_LIGHTS];
uniform float cubeFar[MAX_SHADOW_LIGHTS];
// The radius of a point light's source, world units; 0 reads the cube once, more spreads
// cubeSourceReads reads across a disc of that radius about the receiver, facing the light.
uniform float cubeSource[MAX_SHADOW_LIGHTS];
// How many reads are spread across a source: 4 to CUBE_SOURCE_TAPS_MAX, taken in fours.
uniform int   cubeSourceReads;

uniform sampler2DArrayShadow shadowArray;      // spot + directional depth, hardware PCF
uniform sampler2DArray       shadowArrayRaw;   // same texture, raw depth for PCSS

// PCSS and bias tuning constants.
//
// PCSS_SEARCH_SCALE and PCSS_PENUMBRA_SCALE are unit-conversion calibrations, not
// artistic knobs: they map a normalised depth quantity to a texel count for the
// current shadow-map resolution + light projection. They were tuned empirically
// against the default 1024^2 spot/CSM maps so a normal_offset-biased contact
// shadow hardens at the contact and softens with blocker distance at a plausible
// rate; if you change the shadow-map resolution or the light's frustum, these are
// what re-scale. The artist-facing lever is `shadowLightSize` (bigger light ->
// wider penumbra), one uniform for every light; a penumbra per light would be
// shadowLightSize as a per-slot array, here and in the Python, rather than
// these calibrations made per light.
const float PCSS_SEARCH_SCALE   = 300.0;   // blocker-search radius per unit light size (texels)
const float PCSS_PENUMBRA_SCALE = 3000.0;  // penumbra depth -> PCF filter radius (texels)

// PCF kernel bounds. pcfArray caps
// the half-kernel at PCF_MAX_RADIUS taps (5x5); a soft penumbra wider than
// PCF_MAX_RADIUS_TEXELS is spread across those same taps, so very wide penumbrae
// undersample and can band. Raising the cap costs taps quadratically -- tune here.
const float PCF_MAX_RADIUS_TEXELS = 12.0;  // widest PCSS penumbra the soft path spans
const int   PCF_MAX_RADIUS        = 2;     // half-kernel tap cap (2 -> 5x5)

// The depth bias a receiver subtracts is measured in shadow-map texels -- the
// scale of what it has to clear, since the map holds one depth per texel -- and
// shadowmath.depth_bias_terms converts it into each map's own depth units,
// delivered as the three coefficients below. A texel is a fixed width in a
// cascade and grows with distance in a spot or cube map; depth is linear in the
// one and 1/z in the others. One number in depth units is therefore a different
// slack in every map and at every depth within a perspective one, which is what
// detaches a shadow from the object casting it under one light while leaving
// acne under another. This costs a multiply-add per lookup and makes a light's
// shadowBias field mean the same thing wherever it is set.
//
// There is deliberately no slope-scaled bias on top: on steep grazing surfaces
// (and lower-precision depth on integrated GPUs) that can leave faint acne; the
// normal-offset in shadowSamplePos covers the common cases. Add slope-scaling
// here if a target needs it.
float depthBias(int layer, float depth) {
    vec3 k = shadowDepthBias[layer];
    return k.x * (k.y - depth) + k.z;
}

#ifdef SHADOW_CUBE_ARRAY
uniform samplerCubeArrayShadow shadowCubeArray;   // point shadows, cube layer = slot
#else
#if MAX_SHADOW_LIGHTS > 0
uniform samplerCubeShadow shadowCube_0;
#endif
#if MAX_SHADOW_LIGHTS > 1
uniform samplerCubeShadow shadowCube_1;
#endif
#if MAX_SHADOW_LIGHTS > 2
uniform samplerCubeShadow shadowCube_2;
#endif
#if MAX_SHADOW_LIGHTS > 3
uniform samplerCubeShadow shadowCube_3;
#endif
#endif

// Surface position nudged along the normal, on the side being drawn, to combat shadow acne (normal-offset).
vec3 shadowSamplePos() {
    vec3 N = normalize(vNormal);
    return vPosition + (gl_FrontFacing ? N : -N) * shadowNormalOffset;
}

// Variable-radius PCF over one layer of the shared depth array. Both the spot
// and CSM paths funnel through this one function. The integer tap count
// follows the requested filter radius: a hard shadow does a 3x3 (9 taps) and
// only a soft (PCSS) shadow widens to 5x5 (25). The sample spacing is set
// so the kernel still spans +/- radiusTexels either way, so a wider penumbra
// stays soft without paying for taps a hard edge doesn't need.
float pcfArray(vec2 uv, float layer, float ref, float radiusTexels) {
    int r = int(clamp(ceil(radiusTexels * 0.5), 1.0, float(PCF_MAX_RADIUS)));  // 1->3x3, 2->5x5
    float spacing = radiusTexels / float(r);
    float sum = 0.0;
    float cnt = 0.0;
    for (int x = -r; x <= r; x++) {
        for (int y = -r; y <= r; y++) {
            vec2 o = vec2(x, y) * spacing * shadowTexel;
            sum += texture(shadowArray, vec4(uv + o, layer, ref));
            cnt += 1.0;
        }
    }
    return sum / cnt;
}

// PCSS blocker search on the raw (non-comparison) view. Returns -1 if no blockers.
float blockerSearch(vec2 uv, float layer, float receiver, float bias) {
    float searchTexels = max(2.0, shadowLightSize * PCSS_SEARCH_SCALE);
    float sum = 0.0; float count = 0.0;
    for (int x = -2; x <= 2; x++) {
        for (int y = -2; y <= 2; y++) {
            float d = texture(shadowArrayRaw,
                              vec3(uv + vec2(x, y) * (searchTexels * 0.5) * shadowTexel, layer)).r;
            if (d < receiver - bias) { sum += d; count += 1.0; }
        }
    }
    return count > 0.0 ? sum / count : -1.0;
}

// --- Spot light: one array layer (cascade 0 of the slot's block) --------------
float spotFactor(int slot) {
    int index = slot * MAX_CASCADES;
    float layer = float(index);
    vec4 lc = shadowMatrix[slot * MAX_CASCADES] * vec4(shadowSamplePos(), 1.0);
    if (lc.w <= 0.0) return 1.0;
    vec3 p = (lc.xyz / lc.w) * 0.5 + 0.5;
    if (p.z > 1.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    float bias = depthBias(index, p.z);
    float ref = p.z - bias;
    if (shadowSoft == 1) {
        // PCSS: penumbra grows with blocker-to-receiver distance (contact hardening).
        float blocker = blockerSearch(p.xy, layer, p.z, bias);
        if (blocker < 0.0) return 1.0;                 // fully lit, no occluder
        float penumbra = max(p.z - blocker, 0.0);
        float radius = clamp(3.0 + penumbra * shadowLightSize * PCSS_PENUMBRA_SCALE,
                             3.0, PCF_MAX_RADIUS_TEXELS);
        return pcfArray(p.xy, layer, ref, radius);
    }
    return pcfArray(p.xy, layer, ref, 2.0);
}

// --- Directional light: cascaded shadow maps (this slot's layer block) --------
// Whether light-clip position `lc` falls inside its map.
bool inShadowMap(vec4 lc) {
    if (lc.w <= 0.0) return false;
    vec3 p = (lc.xyz / lc.w) * 0.5 + 0.5;
    return all(greaterThanEqual(p, vec3(0.0))) && all(lessThanEqual(p, vec3(1.0)));
}

float csmFactor(int slot) {
    int n = cascadeCount[slot];
    int c = n - 1;
    if (cascadeByFit == 1 || viewCascadesByFit()) {
        c = -1;
        for (int i = 0; i < MAX_CASCADES; i++) {
            if (i >= n) break;
            if (inShadowMap(shadowMatrix[slot * MAX_CASCADES + i] * vec4(shadowSamplePos(), 1.0))) {
                c = i;
                break;
            }
        }
        if (c < 0) return 1.0;                         // outside every cascade: lit
    } else {
        float depth = -vPosition.z;                    // eye-space distance from camera
        for (int i = 0; i < MAX_CASCADES; i++) {
            if (i >= n) break;
            if (depth <= cascadeSplit[slot * MAX_CASCADES + i]) { c = i; break; }
        }
    }
    int index = slot * MAX_CASCADES + c;
    float layer = float(index);
    vec4 lc = shadowMatrix[index] * vec4(shadowSamplePos(), 1.0);
    if (lc.w <= 0.0) return 1.0;
    vec3 p = (lc.xyz / lc.w) * 0.5 + 0.5;
    if (p.z > 1.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    float ref = p.z - depthBias(index, p.z);
    // Same bounded PCF as the spot path: hard -> 3x3, soft -> 5x5.
    // Intentionally a fixed-radius soft kernel, not PCSS contact-hardening like the
    // spot path: a directional light has no finite size / blocker distance to drive
    // penumbra growth, so a constant softening is the right model here.
    float radius = shadowSoft == 1 ? 4.0 : 1.0;
    float lit = pcfArray(p.xy, layer, ref, radius);
    vec2 fade = cascadeFade[slot];
    if (fade.y > 0.0 && cascadeByFit != 1 && !viewCascadesByFit()) {
        lit = mix(lit, 1.0, smoothstep(fade.x, fade.y, -vPosition.z));
    }
    return lit;
}

// --- Point light: omnidirectional cube (array layer, or a per-slot cube) ------
float cubeDepthRef(int slot, out vec3 dir) {
    vec3 worldPos = (eyeToWorld * vec4(shadowSamplePos(), 1.0)).xyz;
    dir = worldPos - cubeLightPos[slot];
    float zc = max(max(abs(dir.x), abs(dir.y)), abs(dir.z));
    if (zc <= 0.0) return -1.0;
    float nearP = cubeNear[slot];
    float farP = cubeFar[slot];
    // Projective depth (0..1) for a fragment at axis-distance zc.
    float ndc = (2.0 * farP * nearP / zc - (farP + nearP)) / (nearP - farP);
    float depth = 0.5 * ndc + 0.5;
    return depth - depthBias(slot * MAX_CASCADES, depth);
}

// The reads across a light's source are on a Vogel disc: each a golden angle round from the one before it, which this
// matrix turns a direction by, at a radius that shares the disc's area equally among them.
const int CUBE_SOURCE_TAPS_MAX = 32;
const mat2 GOLDEN_TURN = mat2(-0.73736888, 0.67549029, -0.67549029, -0.73736888);

// The disc's turn at this pixel, by interleaved gradient noise. One turn for every pixel draws an occluder finer than the
// gap between the reads as stripes, a copy of it for each read; a turn for each pixel spreads the difference as fine grain.
float cubeSourceTurn() {
    return 6.2831853 * fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
}

#ifdef SHADOW_CUBE_ARRAY
#define CUBE_READ(direction) texture(shadowCubeArray, vec4((direction), float(slot)), ref)
float cubeFactor(int slot) {
#else
#define CUBE_READ(direction) texture(smap, vec4((direction), ref))
float cubeFactor(int slot, samplerCubeShadow smap) {
#endif
    vec3 dir; float ref = cubeDepthRef(slot, dir);
    if (ref < 0.0) return 1.0;
    float source = cubeSource[slot];
    if (source <= 0.0) return CUBE_READ(dir);
    // Each read is toward a point of a disc about the receiver, facing the light, of the source's radius: what
    // a point of the source would see of the receiver's surroundings, averaged.
    vec3 axis = normalize(dir);
    vec3 side = normalize(cross(abs(axis.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0), axis));
    vec3 up = cross(axis, side);
    float lit = 0.0;
    float turn = cubeSourceTurn();
    int taps = clamp((cubeSourceReads + 3) / 4 * 4, 4, CUBE_SOURCE_TAPS_MAX);
    float area = source * source / float(taps);                        // of the disc, per read
    vec2 way = vec2(cos(turn), sin(turn));
    // Four to a turn of the loop: a loop of one read a turn costs a quarter more for the same reads.
    for (int i = 0; i < taps; i += 4) {
        lit += CUBE_READ(dir + side * way.x * sqrt((float(i) + 0.5) * area) + up * way.y * sqrt((float(i) + 0.5) * area));
        way = GOLDEN_TURN * way;
        lit += CUBE_READ(dir + side * way.x * sqrt((float(i) + 1.5) * area) + up * way.y * sqrt((float(i) + 1.5) * area));
        way = GOLDEN_TURN * way;
        lit += CUBE_READ(dir + side * way.x * sqrt((float(i) + 2.5) * area) + up * way.y * sqrt((float(i) + 2.5) * area));
        way = GOLDEN_TURN * way;
        lit += CUBE_READ(dir + side * way.x * sqrt((float(i) + 3.5) * area) + up * way.y * sqrt((float(i) + 3.5) * area));
        way = GOLDEN_TURN * way;
    }
    return lit / float(taps);
}
#undef CUBE_READ

// One slot resolved to a shadow factor. The cube sampler is passed by the caller
// with a literal slot so its sampler index stays a compile-time constant (a hard
// requirement of the GLSL 3.30 fallback path).
#ifdef SHADOW_CUBE_ARRAY
float shadowForSlotK(int slot) {
    int kind = shadowKind[slot];
    if (kind == SHADOW_SPOT) return spotFactor(slot);
    else if (kind == SHADOW_DIR) return csmFactor(slot);
    else return cubeFactor(slot);
}
#else
float shadowForSlotK(int slot, samplerCubeShadow scube) {
    int kind = shadowKind[slot];
    if (kind == SHADOW_SPOT) return spotFactor(slot);
    else if (kind == SHADOW_DIR) return csmFactor(slot);
    else return cubeFactor(slot, scube);
}
#endif

// Fill a per-light shadow factor array. Slots are unrolled with literal indices
// so the fallback cube samplers keep constant indices.
void resolveShadows(inout float lightShadow[MAX_LIGHTS]) {
    for (int i = 0; i < MAX_LIGHTS; i++) lightShadow[i] = 1.0;
#if MAX_SHADOW_LIGHTS > 0
    if (0 < shadowCount)
#ifdef SHADOW_CUBE_ARRAY
        lightShadow[shadowLightIndex[0]] = mix(1.0, shadowForSlotK(0), shadowIntensity[0]);
#else
        lightShadow[shadowLightIndex[0]] = mix(1.0, shadowForSlotK(0, shadowCube_0), shadowIntensity[0]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 1
    if (1 < shadowCount)
#ifdef SHADOW_CUBE_ARRAY
        lightShadow[shadowLightIndex[1]] = mix(1.0, shadowForSlotK(1), shadowIntensity[1]);
#else
        lightShadow[shadowLightIndex[1]] = mix(1.0, shadowForSlotK(1, shadowCube_1), shadowIntensity[1]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 2
    if (2 < shadowCount)
#ifdef SHADOW_CUBE_ARRAY
        lightShadow[shadowLightIndex[2]] = mix(1.0, shadowForSlotK(2), shadowIntensity[2]);
#else
        lightShadow[shadowLightIndex[2]] = mix(1.0, shadowForSlotK(2, shadowCube_2), shadowIntensity[2]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 3
    if (3 < shadowCount)
#ifdef SHADOW_CUBE_ARRAY
        lightShadow[shadowLightIndex[3]] = mix(1.0, shadowForSlotK(3), shadowIntensity[3]);
#else
        lightShadow[shadowLightIndex[3]] = mix(1.0, shadowForSlotK(3, shadowCube_3), shadowIntensity[3]);
#endif
#endif
}
