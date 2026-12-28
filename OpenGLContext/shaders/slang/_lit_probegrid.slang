// A light-probe grid: baked or captured irradiance in a regular box of probes, read for the surface being shaded.
// passes/probegrid.py is the same arithmetic in NumPy, shaders/_probegrid_inc.glsl the desktop GL lit surface's, and
// tests/unit/passes/test_probegrid_slang.py holds this to the NumPy.
//
// Each probe holds nine spherical-harmonic coefficients of RGB, already convolved with the cosine lobe, so the probe's
// answer for a normal is E / pi, and an 8 x 8 octahedral tile of mean distance and mean squared distance, its visibility
// record.  They are one storage buffer, PROBE_ROWS float4 a probe: the coefficients, then the tile row by row, two texels
// a float4.  passes/device/probegridbuffers.py makes it.
#ifndef OGLC_LIT_PROBEGRID
#define OGLC_LIT_PROBEGRID
#include "_octahedral.slang"

// The bind group of the grid's block and probes.
#ifndef OGLC_PROBE_GRID_SET
#define OGLC_PROBE_GRID_SET 3
#endif

static const int PROBE_ROWS = 41;

// The grid of the frame, in the world (probegridstate.GridFrame).
struct ProbeGrid {
    // xyz: probes along x, y and z, all 0 where the frame has no grid; w: 1 to blend four probes rather than eight
    float4 counts;
    // xyz: the position of probe (0, 0, 0); w: 1 where the probes have visibility records
    float4 minimum;
    // xyz: the spacing, 0 along an axis with one probe; w: the metres outside the box over which the grid fades out
    float4 spacing;
    // xyz: the box the grid covers; w: the metres a receiver is moved along its normal
    float4 box_minimum;
    // w: the intensity
    float4 box_maximum;
};

[[vk::binding(9, OGLC_PROBE_GRID_SET)]] ConstantBuffer<ProbeGrid> probe_grid;
[[vk::binding(10, OGLC_PROBE_GRID_SET)]] StructuredBuffer<float4> probe_grid_probes;

bool probe_grid_present() {
    return probe_grid.counts.x > 0.0;
}

float probe_grid_intensity() {
    return probe_grid.box_maximum.w;
}

// One inside the box the grid covers, fading to nought over the fade distance outside it.
float probe_grid_coverage(float3 world) {
    if (!probe_grid_present()) return 0.0;
    float3 outside = max(max(probe_grid.box_minimum.xyz - world, world - probe_grid.box_maximum.xyz), float3(0.0));
    return 1.0 - smoothstep(0.0, probe_grid.spacing.w, length(outside));
}

// The nine spherical-harmonic basis values for the unit direction `n`.
void probe_grid_basis(float3 n, out float basis[9]) {
    float x = n.x, y = n.y, z = n.z;
    basis[0] = 0.28209479177387814;
    basis[1] = 0.4886025119029199 * y;
    basis[2] = 0.4886025119029199 * z;
    basis[3] = 0.4886025119029199 * x;
    basis[4] = 1.0925484305920792 * x * y;
    basis[5] = 1.0925484305920792 * y * z;
    basis[6] = 0.31539156525252005 * (3.0 * z * z - 1.0);
    basis[7] = 1.0925484305920792 * x * z;
    basis[8] = 0.5462742152960396 * (x * x - y * y);
}

// The first row of probe `cell` in the buffer.
int probe_grid_row(int3 cell) {
    int3 counts = int3(probe_grid.counts.xyz + 0.5);
    return PROBE_ROWS * (cell.x + counts.x * (cell.y + counts.y * cell.z));
}

// The texel (x, y) of the visibility tile of the probe whose first row is `row`.
float2 probe_grid_texel(int row, int x, int y) {
    int at = 8 * y + x;
    float4 pair = probe_grid_probes[row + 9 + at / 2];
    return (at & 1) == 0 ? pair.xy : pair.zw;
}

// The probe's (mean distance, mean squared distance) towards a receiver in unit direction `dir` from it, read between the
// four texels about it.  The tile's border texels are the clamp's room: the octahedral square is its inner six.
float2 probe_grid_record(int3 cell, float3 dir) {
    float2 at = float2(0.5) + (encode_normal_octahedral(dir) * 0.5 + 0.5) * 6.0;
    int2 low = int2(floor(at));
    float2 f = at - float2(low);
    int row = probe_grid_row(cell);
    float2 bottom = lerp(probe_grid_texel(row, low.x, low.y), probe_grid_texel(row, low.x + 1, low.y), f.x);
    float2 top = lerp(probe_grid_texel(row, low.x, low.y + 1), probe_grid_texel(row, low.x + 1, low.y + 1), f.x);
    return lerp(bottom, top, f.y);
}

// The share of a probe a receiver `distance` from it can see (Chebyshev's bound on its record).
float probe_grid_visible(float distance, float2 record) {
    if (distance <= record.x) return 1.0;
    float variance = abs(record.y - record.x * record.x);
    float gap = distance - record.x;
    float bound = variance / (variance + gap * gap);
    return bound * bound * bound;
}

// The weight of probe `cell`, blended by position as `spatial`, for a receiver facing `n`; 0 for a probe not blended.
float probe_grid_weight(int3 cell, float spatial, float3 receiver, float3 n) {
    if (spatial <= 0.0) return 0.0;
    float3 to_receiver = receiver - (probe_grid.minimum.xyz + float3(cell) * probe_grid.spacing.xyz);
    float distance = length(to_receiver);
    float3 dir = distance > 1e-9 ? to_receiver / distance : float3(0.0, 0.0, 1.0);
    float wrap = (dot(-dir, n) + 1.0) * 0.5;
    float weight = spatial * (wrap * wrap + 0.2);
    if (probe_grid.minimum.w > 0.5) {
        weight *= max(probe_grid_visible(distance, probe_grid_record(cell, dir)), 1e-6);
    }
    return weight;
}

// The grid's E / pi at `world` for a surface facing `n`.  The probes are weighted before any coefficient is read: a probe
// that weighs under a ten thousandth of the heaviest changes the answer by less than that, and is not read.
float3 probe_grid_diffuse(float3 world, float3 n) {
    if (!probe_grid_present()) return float3(0.0);
    float3 receiver = world + n * probe_grid.box_minimum.w;
    int3 counts = int3(probe_grid.counts.xyz + 0.5);
    float3 spacing = probe_grid.spacing.xyz;
    float3 g = (receiver - probe_grid.minimum.xyz) / max(spacing, float3(1e-9));
    g = clamp(g * step(float3(1e-9), spacing), float3(0.0), float3(counts - 1));
    int3 base = clamp(int3(floor(g)), int3(0), max(counts - 2, int3(0)));
    float3 f = g - float3(base);
    int3 more = int3(counts.x > 1 ? 1 : 0, counts.y > 1 ? 1 : 0, counts.z > 1 ? 1 : 0);
    int3 cells[8];
    float weights[8];
    uint used = 8u;
    if (probe_grid.counts.w > 0.5) {
        // the tetrahedron of the cell's six that holds the point: the corner path along the axes in order of falling fraction
        int a1 = f.x >= f.y ? (f.x >= f.z ? 0 : 2) : (f.y >= f.z ? 1 : 2);
        int r0 = a1 == 0 ? 1 : 0;
        int r1 = a1 == 2 ? 1 : 2;
        int a2 = f[r0] >= f[r1] ? r0 : r1;
        int a3 = a2 == r0 ? r1 : r0;
        cells[0] = base;
        cells[1] = base + more * int3(a1 == 0 ? 1 : 0, a1 == 1 ? 1 : 0, a1 == 2 ? 1 : 0);
        cells[2] = cells[1] + more * int3(a2 == 0 ? 1 : 0, a2 == 1 ? 1 : 0, a2 == 2 ? 1 : 0);
        cells[3] = base + more;
        weights[0] = 1.0 - f[a1];
        weights[1] = f[a1] - f[a2];
        weights[2] = f[a2] - f[a3];
        weights[3] = f[a3];
        used = 4u;
    } else {
        for (uint corner = 0u; corner < 8u; corner++) {
            int3 bits = int3(int(corner & 1u), int((corner >> 1u) & 1u), int((corner >> 2u) & 1u));
            float3 share = lerp(float3(1.0) - f, f, float3(bits));
            cells[corner] = base + bits * more;
            weights[corner] = share.x * share.y * share.z;
        }
    }
    float heaviest = 0.0;
    for (uint i = 0u; i < used; i++) {
        weights[i] = probe_grid_weight(cells[i], weights[i], receiver, n);
        heaviest = max(heaviest, weights[i]);
    }
    float floor_weight = heaviest * 1e-4;
    float basis[9];
    probe_grid_basis(n, basis);
    float3 sum = float3(0.0);
    float kept = 0.0;
    for (uint i = 0u; i < used; i++) {
        float weight = weights[i];
        if (weight <= 0.0 || weight < floor_weight) continue;
        float3 found = float3(0.0);
        int row = probe_grid_row(cells[i]);
        for (int k = 0; k < 9; k++) {
            found += basis[k] * probe_grid_probes[row + k].rgb;
        }
        sum += weight * max(found, float3(0.0));
        kept += weight;
    }
    return sum / max(kept, 1e-30);
}

// The factor a probe's reflection is scaled by where the grid covers the fragment, channel by channel: `grid_along`, the
// grid's light from the reflected direction, and `direct`, the E / pi the point and spot lights give the fragment, over
// `probe_along`, the environment probe's own from that direction, held to 0 to 1 (probegrid.specular_normalisation).
float3 probe_grid_normalisation(float3 world, float3 grid_along, float3 probe_along, float3 direct) {
    float coverage = probe_grid_coverage(world);
    if (coverage <= 0.0) return float3(1.0);
    float3 lit = grid_along * probe_grid_intensity() + direct;
    float3 ratio = select(probe_along > float3(1e-4), clamp(lit / max(probe_along, float3(1e-4)), 0.0, 1.0), float3(1.0));
    return lerp(float3(1.0), ratio, coverage);
}

#endif
