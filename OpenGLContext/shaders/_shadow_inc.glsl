// Shared shadow-map sampling, spliced into pbr.frag and vertex_color.frag at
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

// Where point shadows are not a cube-map array, resolveShadows() below hand-unrolls slots 0..3 with literal indices,
// because the per-slot cube samplers need compile-time-constant indices; a program of more slots there fails to compile
// rather than ship slots with no shadow factor. With a cube-map array the slots are read in a loop, to
// CUBE_ARRAY_MAX_SHADOW_LIGHTS (Python).
// 1 reads the slots in a loop, so that the program holds the lookup of a spot light, a directional light and a point light once and not once a slot;
// 0 writes each slot out with its literal index. The per-slot cube samplers of a driver without cube-map arrays need the literal index.
#ifndef SHADOW_SLOT_LOOP
#define SHADOW_SLOT_LOOP 1
#endif
#if MAX_SHADOW_LIGHTS > 4 && !(SHADOW_SLOT_LOOP && defined(SHADOW_CUBE_ARRAY))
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
// what re-scale. `shadowLightSize` is the light's size relative to these: a bigger
// value gives a wider penumbra. It is one uniform for every light, set from
// ShadowMixin._lightSize() in passes/shadowmixin.py, which returns 0.02. A
// penumbra for each light would take it as a per-slot array, here and in the
// Python.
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
// The fragment stage lights the point and normal it is given by the vertex stage; the vertex stage of the
// vertex-lit class (_vertexlit_inc.glsl) names its own, and the side it lights.
#ifndef SHADOW_FRONT_FACING
#define SHADOW_FRONT_FACING gl_FrontFacing
#define SHADOW_POSITION vPosition
#define SHADOW_NORMAL vNormal
#endif
vec3 shadowSamplePos() {
    vec3 N = normalize(SHADOW_NORMAL);
    return SHADOW_POSITION + (SHADOW_FRONT_FACING ? N : -N) * shadowNormalOffset;
}

// 1 holds the code of soft shadows: the blocker search over the raw depth and the filter that widens with the penumbra. The including
// shader names 0 where the frame has none, which leaves one 3x3 kernel; the lit program of the engine does.
#ifndef SHADOW_SOFT_CODE
#define SHADOW_SOFT_CODE 1
#endif

// 1 writes the 3x3 kernel (the hard shadow's) as straight-line fetches; 0 leaves it to the loop.
#ifndef PCF_UNROLL_3X3
#define PCF_UNROLL_3X3 1
#endif

// Variable-radius PCF over one layer of the shared depth array. Both the spot
// and CSM paths funnel through this one function. The integer tap count
// follows the requested filter radius: a hard shadow does a 3x3 (9 taps) and
// only a soft (PCSS) shadow widens to 5x5 (25). The sample spacing is set
// so the kernel still spans +/- radiusTexels either way, so a wider penumbra
// stays soft without paying for taps a hard edge doesn't need.
#if SHADOW_SOFT_CODE
float pcfArray(vec2 uv, float layer, float ref, float radiusTexels) {
    int r = int(clamp(ceil(radiusTexels * 0.5), 1.0, float(PCF_MAX_RADIUS)));  // 1->3x3, 2->5x5
    float spacing = radiusTexels / float(r);
    float sum = 0.0;
#if PCF_UNROLL_3X3
    if (r == 1) {
        // The kernel of every hard shadow, in loops of constant bounds that the driver unrolls so that its nine
        // fetches are issued together, not one a trip round a loop whose bounds it does not know.
        for (int x = -1; x <= 1; x++) {
            sum += texture(shadowArray, vec4(uv + vec2(x, -1) * spacing * shadowTexel, layer, ref));
            sum += texture(shadowArray, vec4(uv + vec2(x, 0) * spacing * shadowTexel, layer, ref));
            sum += texture(shadowArray, vec4(uv + vec2(x, 1) * spacing * shadowTexel, layer, ref));
        }
        return sum / 9.0;
    }
#endif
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
#else
// Without the code of soft shadows every kernel is 3x3.
float pcfArray(vec2 uv, float layer, float ref, float radiusTexels) {
    float sum = 0.0;
    for (int x = -1; x <= 1; x++) {
        sum += texture(shadowArray, vec4(uv + vec2(x, -1) * radiusTexels * shadowTexel, layer, ref));
        sum += texture(shadowArray, vec4(uv + vec2(x, 0) * radiusTexels * shadowTexel, layer, ref));
        sum += texture(shadowArray, vec4(uv + vec2(x, 1) * radiusTexels * shadowTexel, layer, ref));
    }
    return sum / 9.0;
}
#endif

#if SHADOW_SOFT_CODE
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
#endif

// --- Spot and directional lights: one layer of the depth array -----------------
// Whether light-clip position `lc` falls inside its map.
bool inShadowMap(vec4 lc) {
    if (lc.w <= 0.0) return false;
    vec3 p = (lc.xyz / lc.w) * 0.5 + 0.5;
    return all(greaterThanEqual(p, vec3(0.0))) && all(lessThanEqual(p, vec3(1.0)));
}

// The factor of a spot light (one layer, the first of the slot's block) or of a directional light (the slot's
// cascade for this fragment). Both are read through one filter call, so the program holds that filter once.
// The loops over the cascades take their bounds from the uniform and not from MAX_CASCADES, which keeps a
// driver from writing out a copy of the body for each cascade a light may have.
float mapFactor(int slot, bool directional) {
    int index = slot * MAX_CASCADES;
    vec3 position = shadowSamplePos();
    if (directional) {
        int n = cascadeCount[slot];
        int c = n - 1;
        if (cascadeByFit == 1 || viewCascadesByFit()) {
            c = -1;
            for (int i = 0; i < n; i++) {
                if (inShadowMap(shadowMatrix[index + i] * vec4(position, 1.0))) {
                    c = i;
                    break;
                }
            }
            if (c < 0) return 1.0;                         // outside every cascade: lit
        } else {
            float depth = -SHADOW_POSITION.z;                    // eye-space distance from camera
            for (int i = 0; i < n; i++) {
                if (depth <= cascadeSplit[index + i]) { c = i; break; }
            }
        }
        index += c;
    }
    float layer = float(index);
    vec4 lc = shadowMatrix[index] * vec4(position, 1.0);
    if (lc.w <= 0.0) return 1.0;
    vec3 p = (lc.xyz / lc.w) * 0.5 + 0.5;
    if (p.z > 1.0 || p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
    float bias = depthBias(index, p.z);
    float ref = p.z - bias;
    // A directional light has no finite size or blocker distance to drive a penumbra, so its soft kernel is a
    // fixed radius; a spot light's grows with the blocker's distance (PCSS: contact hardening). A hard shadow of
    // either is the 3x3 kernel.
#if SHADOW_SOFT_CODE
    float radius = directional ? (shadowSoft == 1 ? 4.0 : 1.0) : 2.0;
    if (!directional && shadowSoft == 1) {
        float blocker = blockerSearch(p.xy, layer, p.z, bias);
        if (blocker < 0.0) return 1.0;                 // fully lit, no occluder
        float penumbra = max(p.z - blocker, 0.0);
        radius = clamp(3.0 + penumbra * shadowLightSize * PCSS_PENUMBRA_SCALE,
                       3.0, PCF_MAX_RADIUS_TEXELS);
    }
#else
    float radius = directional ? 1.0 : 2.0;
#endif
    float lit = pcfArray(p.xy, layer, ref, radius);
    if (directional) {
        vec2 fade = cascadeFade[slot];
        if (fade.y > 0.0 && cascadeByFit != 1 && !viewCascadesByFit()) {
            lit = mix(lit, 1.0, smoothstep(fade.x, fade.y, -SHADOW_POSITION.z));
        }
    }
    return lit;
}

float spotFactor(int slot) { return mapFactor(slot, false); }
float csmFactor(int slot) { return mapFactor(slot, true); }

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

// Where the turn is taken: the pixel, or a program that reads the maps in the vertex stage (_vertexlit_inc.glsl) defines
// SHADOW_NOISE_COORD as a value of the point being lit.
#ifndef SHADOW_NOISE_COORD
#define SHADOW_NOISE_COORD gl_FragCoord.xy
#endif

// The disc's turn at this pixel, by interleaved gradient noise. One turn for every pixel draws an occluder finer than the
// gap between the reads as stripes, a copy of it for each read; a turn for each pixel spreads the difference as fine grain.
float cubeSourceTurn() {
    return 6.2831853 * fract(52.9829189 * fract(dot(SHADOW_NOISE_COORD, vec2(0.06711056, 0.00583715))));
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
    if (kind == SHADOW_SPOT || kind == SHADOW_DIR) return mapFactor(slot, kind == SHADOW_DIR);
    return cubeFactor(slot);
}
#else
float shadowForSlotK(int slot, samplerCubeShadow scube) {
    int kind = shadowKind[slot];
    if (kind == SHADOW_SPOT) return spotFactor(slot);
    else if (kind == SHADOW_DIR) return csmFactor(slot);
    else return cubeFactor(slot, scube);
}
#endif

#if SHADOW_SLOT_LOOP && defined(SHADOW_CUBE_ARRAY)
// Fill a per-light shadow factor array, a later slot overwriting an earlier one that names the same light.
void resolveShadows(inout float lightShadow[MAX_LIGHTS]) {
    for (int i = 0; i < MAX_LIGHTS; i++) lightShadow[i] = 1.0;
    for (int k = 0; k < shadowCount; k++) {
        lightShadow[shadowLightIndex[k]] = mix(1.0, shadowForSlotK(k), shadowIntensity[k]);
    }
}

// The shadow factor of the light at index `light`: the slot that shadows it, resolved for this
// fragment alone, or 1.0 where no slot does. Slots are tried from the last, so a light two slots
// name takes the later one, as resolveShadows() leaves it.
float shadowOfLight(int light) {
    for (int k = shadowCount - 1; k >= 0; k--) {
        if (shadowLightIndex[k] == light) return mix(1.0, shadowForSlotK(k), shadowIntensity[k]);
    }
    return 1.0;
}
#else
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

// The shadow factor of the light at index `light`: the slot that shadows it, resolved for this
// fragment alone, or 1.0 where no slot does. Slots are tried from the last, so a light two slots
// name takes the later one, as resolveShadows() leaves it.
float shadowOfLight(int light) {
#if MAX_SHADOW_LIGHTS > 3
    if (3 < shadowCount && shadowLightIndex[3] == light)
#ifdef SHADOW_CUBE_ARRAY
        return mix(1.0, shadowForSlotK(3), shadowIntensity[3]);
#else
        return mix(1.0, shadowForSlotK(3, shadowCube_3), shadowIntensity[3]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 2
    if (2 < shadowCount && shadowLightIndex[2] == light)
#ifdef SHADOW_CUBE_ARRAY
        return mix(1.0, shadowForSlotK(2), shadowIntensity[2]);
#else
        return mix(1.0, shadowForSlotK(2, shadowCube_2), shadowIntensity[2]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 1
    if (1 < shadowCount && shadowLightIndex[1] == light)
#ifdef SHADOW_CUBE_ARRAY
        return mix(1.0, shadowForSlotK(1), shadowIntensity[1]);
#else
        return mix(1.0, shadowForSlotK(1, shadowCube_1), shadowIntensity[1]);
#endif
#endif
#if MAX_SHADOW_LIGHTS > 0
    if (0 < shadowCount && shadowLightIndex[0] == light)
#ifdef SHADOW_CUBE_ARRAY
        return mix(1.0, shadowForSlotK(0), shadowIntensity[0]);
#else
        return mix(1.0, shadowForSlotK(0, shadowCube_0), shadowIntensity[0]);
#endif
#endif
    return 1.0;
}
#endif
