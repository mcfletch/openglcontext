// A light-probe grid: baked or captured irradiance in a regular box of probes, read for the surface
// being shaded. passes/probegrid.py is the same arithmetic in NumPy, and tests/unit/passes/test_probegrid_glsl.py
// holds the two together.
//
// Each probe holds nine spherical-harmonic coefficients of RGB, already convolved with the cosine lobe,
// so the probe's answer for a normal is E / pi. They are the texels of a 3D texture: probe (i, j, k)
// coefficient n is at (i, j, 9 k + n). The visibility record is the probe's 8 x 8 octahedral tile of
// mean distance and mean squared distance, in a 2D atlas: probe (i, j, k) starts at (8 i, 8 (j + ny k)).
//
// The program compiles the grid in where PBR_PROBE_GRID is 1; without it the functions answer nothing.

#ifndef PBR_PROBE_GRID
#define PBR_PROBE_GRID 0
#endif

#if PBR_PROBE_GRID

#include "_octahedral_inc.glsl"
#include "_zone_inc.glsl"

uniform bool hasProbeGrid;
uniform sampler3D probeGridSH;               // RGB16F, (nx, ny, 9 nz)
uniform sampler2D probeGridVisibility;       // RG16F atlas of 8 x 8 tiles, bilinear
uniform bool probeGridHasVisibility;
uniform bool probeGridTetrahedral;           // four probes rather than eight
uniform vec3 probeGridCounts;                // probes along x, y and z, whole numbers
uniform vec3 probeGridMinimum;               // position of probe (0, 0, 0)
uniform vec3 probeGridSpacing;               // zero along an axis with one probe
uniform vec3 probeGridBoxMinimum;            // the box the grid covers
uniform vec3 probeGridBoxMaximum;
uniform float probeGridFade;                 // metres outside the box over which the grid fades out
uniform float probeGridBias;                 // metres a receiver is moved along its normal
uniform float probeGridIntensity;

// The nine spherical-harmonic basis values for the unit direction `n`.
void probeGridBasis(vec3 n, out float basis[9]) {
    float x = n.x, y = n.y, z = n.z;
    basis = float[9](
        0.28209479177387814,
        0.4886025119029199 * y, 0.4886025119029199 * z, 0.4886025119029199 * x,
        1.0925484305920792 * x * y, 1.0925484305920792 * y * z,
        0.31539156525252005 * (3.0 * z * z - 1.0),
        1.0925484305920792 * x * z, 0.5462742152960396 * (x * x - y * y));
}

// The probe's (mean distance, mean squared distance) towards a receiver in unit direction `dir` from it.
vec2 probeGridRecord(ivec3 cell, vec3 dir) {
    vec2 tile = vec2(1.0) + (encodeNormalOctahedral(dir) * 0.5 + 0.5) * 6.0;
    vec2 origin = vec2(8.0 * float(cell.x), 8.0 * (float(cell.y) + probeGridCounts.y * float(cell.z)));
    return texture(probeGridVisibility, (origin + tile) / vec2(textureSize(probeGridVisibility, 0))).rg;
}

// The share of a probe a receiver `distance` from it can see (Chebyshev's bound on its record).
float probeGridVisible(float distance, vec2 record) {
    if (distance <= record.x) return 1.0;
    float variance = abs(record.y - record.x * record.x);
    float gap = distance - record.x;
    float bound = variance / (variance + gap * gap);
    return bound * bound * bound;
}

// The probes a lookup blends and their weights, found before any coefficient is read: a probe the receiver
// cannot see, or that its blend gives nothing, is not read. A probe has a slot of its own, written and read
// by constant index, so the compiler keeps the eight in registers; a slot the lookup does not use weighs nothing.
ivec3 probeGridCell[8];
float probeGridWeight[8];

// Notes probe `cell`, weighted by `spatial`, in `slot` as one the receiver blends.
void probeGridAdd(int slot, ivec3 cell, float spatial, vec3 receiver, vec3 n) {
    probeGridWeight[slot] = 0.0;
    if (spatial <= 0.0) return;
    vec3 toReceiver = receiver - (probeGridMinimum + vec3(cell) * probeGridSpacing);
    float distance = length(toReceiver);
    vec3 dir = distance > 1e-9 ? toReceiver / distance : vec3(0.0, 0.0, 1.0);
    float wrap = (dot(-dir, n) + 1.0) * 0.5;
    float weight = spatial * (wrap * wrap + 0.2);
    if (probeGridHasVisibility) {
        weight *= max(probeGridVisible(distance, probeGridRecord(cell, dir)), 1e-6);
    }
    probeGridCell[slot] = cell;
    probeGridWeight[slot] = weight;
}

// Corner `corner` of the cell `base`, a bit of the number for each axis, weighted by the trilinear shares `f`.
void probeGridCorner(int corner, ivec3 base, ivec3 more, vec3 f, vec3 receiver, vec3 n) {
    ivec3 bits = ivec3(corner & 1, (corner >> 1) & 1, (corner >> 2) & 1);
    vec3 w = mix(vec3(1.0) - f, f, vec3(bits));
    probeGridAdd(corner, base + bits * more, w.x * w.y * w.z, receiver, n);
}

// Adds the weighted irradiance of the probe in `slot` to `sum` and its weight to `kept`, where it weighs `floorWeight` or more.
void probeGridTake(int slot, float basis[9], float floorWeight, inout vec3 sum, inout float kept) {
    float weight = probeGridWeight[slot];
    if (weight > 0.0 && weight >= floorWeight) {
        ivec3 cell = probeGridCell[slot];
        vec3 found = vec3(0.0);
        int layer = 9 * cell.z;
        for (int i = 0; i < 9; ++i) {
            found += basis[i] * texelFetch(probeGridSH, ivec3(cell.xy, layer + i), 0).rgb;
        }
        sum += weight * max(found, 0.0);
        kept += weight;
    }
}

// The grid's E / pi at `world` for a surface facing `n`.
vec3 probeGridDiffuse(vec3 world, vec3 n) {
    vec3 receiver = world + n * probeGridBias;
    ivec3 counts = ivec3(probeGridCounts + 0.5);
    vec3 g = (receiver - probeGridMinimum) / max(probeGridSpacing, vec3(1e-9));
    g = clamp(g * step(vec3(1e-9), probeGridSpacing), vec3(0.0), vec3(counts - 1));
    ivec3 base = clamp(ivec3(floor(g)), ivec3(0), max(counts - 2, ivec3(0)));
    vec3 f = g - vec3(base);
    ivec3 more = ivec3(greaterThan(counts, ivec3(1)));
    if (probeGridTetrahedral) {
        // the tetrahedron of the cell's six that holds the point: the corner path along the axes in
        // order of falling fraction
        int a1 = f.x >= f.y ? (f.x >= f.z ? 0 : 2) : (f.y >= f.z ? 1 : 2);
        int r0 = a1 == 0 ? 1 : 0;
        int r1 = a1 == 2 ? 1 : 2;
        int a2 = f[r0] >= f[r1] ? r0 : r1;
        int a3 = a2 == r0 ? r1 : r0;
        ivec3 c1 = base + more * ivec3(a1 == 0, a1 == 1, a1 == 2);
        ivec3 c2 = c1 + more * ivec3(a2 == 0, a2 == 1, a2 == 2);
        probeGridAdd(0, base, 1.0 - f[a1], receiver, n);
        probeGridAdd(1, c1, f[a1] - f[a2], receiver, n);
        probeGridAdd(2, c2, f[a2] - f[a3], receiver, n);
        probeGridAdd(3, base + more, f[a3], receiver, n);
        probeGridWeight[4] = 0.0;
        probeGridWeight[5] = 0.0;
        probeGridWeight[6] = 0.0;
        probeGridWeight[7] = 0.0;
    } else {
        probeGridCorner(0, base, more, f, receiver, n);
        probeGridCorner(1, base, more, f, receiver, n);
        probeGridCorner(2, base, more, f, receiver, n);
        probeGridCorner(3, base, more, f, receiver, n);
        probeGridCorner(4, base, more, f, receiver, n);
        probeGridCorner(5, base, more, f, receiver, n);
        probeGridCorner(6, base, more, f, receiver, n);
        probeGridCorner(7, base, more, f, receiver, n);
    }
    float heaviest = max(max(max(probeGridWeight[0], probeGridWeight[1]), max(probeGridWeight[2], probeGridWeight[3])),
                         max(max(probeGridWeight[4], probeGridWeight[5]), max(probeGridWeight[6], probeGridWeight[7])));
    // A probe that weighs under a ten thousandth of the heaviest changes the answer by less than that.
    float floorWeight = heaviest * 1e-4;
    float basis[9];
    probeGridBasis(n, basis);
    vec3 sum = vec3(0.0);
    float kept = 0.0;
    probeGridTake(0, basis, floorWeight, sum, kept);
    probeGridTake(1, basis, floorWeight, sum, kept);
    probeGridTake(2, basis, floorWeight, sum, kept);
    probeGridTake(3, basis, floorWeight, sum, kept);
    probeGridTake(4, basis, floorWeight, sum, kept);
    probeGridTake(5, basis, floorWeight, sum, kept);
    probeGridTake(6, basis, floorWeight, sum, kept);
    probeGridTake(7, basis, floorWeight, sum, kept);
    return sum / max(kept, 1e-30);
}

// One inside the box the grid covers, fading to nought over probeGridFade metres outside it.
float probeGridCoverage(vec3 world) {
    vec3 outside = max(max(probeGridBoxMinimum - world, world - probeGridBoxMaximum), vec3(0.0));
    return 1.0 - smoothstep(0.0, probeGridFade, length(outside));
}

// What a zone capture leaves of the grid: a fragment inside a zone with an environment probe of its
// own is lit by that capture, and the grid takes the rest.
float probeGridShare() {
    return clamp(1.0 - zoneOwn, 0.0, 1.0);
}

// `ambient`, the environment's diffuse light for this fragment, with the grid's laid over it where
// the grid covers the fragment and no zone capture does. `reflectance` is what the surface multiplies
// irradiance by: albedo, less metal, times occlusion.
vec3 probeGridBlendWith(vec3 ambient, vec3 world, vec3 gridDiffuse, vec3 reflectance) {
    float share = probeGridCoverage(world) * probeGridShare();
    if (share <= 0.0) return ambient;
    return mix(ambient, gridDiffuse * probeGridIntensity * reflectance, share);
}

vec3 probeGridBlend(vec3 ambient, vec3 world, vec3 n, vec3 reflectance) {
    return probeGridBlendWith(ambient, world, probeGridCoverage(world) > 0.0 ? probeGridDiffuse(world, n) : vec3(0.0), reflectance);
}

// The factor a probe's reflection is scaled by where the grid covers the fragment, channel by channel: the grid's
// light and `direct`, the E / pi the point and spot lights give the fragment, over `probeAlong`, the probe's own,
// held to 0 to 1. Both lights are those from the reflected direction `r`, so a floor in a closed room stops
// reflecting the sky its probe was captured under, and takes the colour of what is there. The probes do not see the
// point and spot lights, and a room lit by them is as bright as the light they give.
vec3 probeGridNormalisationWith(vec3 world, vec3 gridAlong, vec3 probeAlong, vec3 direct) {
    float coverage = probeGridCoverage(world);
    if (coverage <= 0.0) return vec3(1.0);
    vec3 lit = gridAlong * probeGridIntensity + direct;
    vec3 ratio = mix(vec3(1.0), clamp(lit / max(probeAlong, vec3(1e-4)), 0.0, 1.0), greaterThan(probeAlong, vec3(1e-4)));
    return mix(vec3(1.0), ratio, coverage);
}

vec3 probeGridNormalisation(vec3 world, vec3 r, vec3 probeAlong, vec3 direct) {
    return probeGridNormalisationWith(world, probeGridCoverage(world) > 0.0 ? probeGridDiffuse(world, r) : vec3(0.0), probeAlong,
                                      direct);
}

// The light the grid holds from the direction `r` at `world`, as blurred as the probes' cosine lobe, where the grid
// covers the fragment and no zone capture does: the reflection of a surface with no environment to reflect.
vec3 probeGridReflected(vec3 world, vec3 r) {
    float share = probeGridCoverage(world) * probeGridShare();
    return share > 0.0 ? share * probeGridIntensity * probeGridDiffuse(world, r) : vec3(0.0);
}

#else

const bool hasProbeGrid = false;
vec3 probeGridReflected(vec3 world, vec3 r) { return vec3(0.0); }

vec3 probeGridBlend(vec3 ambient, vec3 world, vec3 n, vec3 reflectance) { return ambient; }
vec3 probeGridNormalisation(vec3 world, vec3 r, vec3 probeAlong, vec3 direct) { return vec3(1.0); }
float probeGridCoverage(vec3 world) { return 0.0; }
float probeGridShare() { return 0.0; }
vec3 probeGridDiffuse(vec3 world, vec3 n) { return vec3(0.0); }
vec3 probeGridBlendWith(vec3 ambient, vec3 world, vec3 gridDiffuse, vec3 reflectance) { return ambient; }
vec3 probeGridNormalisationWith(vec3 world, vec3 gridAlong, vec3 probeAlong, vec3 direct) { return vec3(1.0); }

#endif
