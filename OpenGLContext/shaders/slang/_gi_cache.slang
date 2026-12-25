// The lookup of the traced bounce light's irradiance cache (passes/webgpuraygi.py), for a module that declares the cache's atlas as
// `cache` and the links between its probes (rt_gi_links.slang) as `links`, and includes _gi_view.slang and _rt_scene_hit.slang.
// rt_gi.slang reads it for its hits and its far pixels, and rt_reflect.slang for the hits of reflections.
#ifndef OGLC_GI_CACHE
#define OGLC_GI_CACHE

// The irradiance cache: a grid of probes about the camera, each six texels of the atlas `cache`, the light that arrives from the cell's
// centre along each of +x, -x, +y, -y, +z and -z (the mean radiance over the cosine-weighted hemisphere of that face, with the probe's
// validity in alpha).  A cell is a place in the world and its texels are those its coordinates wrap to, so a window that follows the
// camera writes only the cells it takes in.  A lookup is valid in the window of the cache it reads.
static float3 lookup_first = float3(0.0);
static bool lookup_usable = false;

// `light` where it is finite, and none where it is not: the cache is read from half float textures.
float3 finite(float3 light) {
    return all(isfinite(light)) ? light : float3(0.0);
}

// The texel of the atlas that holds the face `face` of the probe of `cell` of the window, where the cell is in it.
int2 probe_texel(float3 cell, int face) {
    float3 dims = gi_view.dims.xyz;
    int3 wrapped = int3(positive_modulo(cell, dims));
    return int2(wrapped.x * 6 + face, wrapped.z + int(dims.z) * wrapped.y);
}

// The light that arrives at `position`, a little off a surface facing `normal`, from the eight probes about it: each weighted by
// distance, by whether it is in front of the surface's plane (a probe behind it is on the far side of what the surface is part of), by
// the share of its faces that face along `normal` and by whether it is outside geometry.  One probe is taken to be in the surface's own
// room, the reference: the others count only where the links between the probes (rt_gi_links.slang) join them to it along the edges of
// the cell, so that the light of the room beyond a wall does not reach this side of it.  With `seeing` the reference is the probe that weighs
// most of those a ray from `position` reaches, and the lookup is not valid where the ray reaches none: a probe in front of the surface's
// plane can still be beyond another surface, as one over a ceiling is from the top of a wall below it.  Without it the reference is the
// probe that weighs most, which costs no ray.  A lookup that is not valid has alpha 0 where there are no probes about the point, and -1
// where there are and the ray reaches none.
float4 cache_irradiance(float3 position, float3 normal, bool seeing) {
    if (!lookup_usable) return float4(0.0);
    float3 dims = gi_view.dims.xyz;
    float cell = gi_view.params.z;
    float3 found = position / cell - 0.5;
    float3 base = floor(found);
    float3 across = found - base;
    float3 squared = normal * normal;
    int3 faces = int3(normal.x < 0.0 ? 1 : 0, normal.y < 0.0 ? 3 : 2, normal.z < 0.0 ? 5 : 4);
    float weights[8];
    float3 lights[8];
    float biggest = 0.0;
    int reference = 0;
    for (int corner = 0; corner < 8; corner++) {
        float3 offset = float3(float(corner & 1), float((corner >> 1) & 1), float((corner >> 2) & 1));
        float3 at = base + offset;
        float3 inside = at - lookup_first;
        weights[corner] = 0.0;
        lights[corner] = float3(0.0);
        if (any(inside < float3(0.0)) || any(inside >= dims)) continue;
        float3 shares = lerp(float3(1.0) - across, across, offset);
        float4 x = cache.Load(int3(probe_texel(at, faces.x), 0));
        float4 y = cache.Load(int3(probe_texel(at, faces.y), 0));
        float4 z = cache.Load(int3(probe_texel(at, faces.z), 0));
        float3 centre = (at + 0.5) * cell;
        float3 toward = normalize(centre - position);
        // The surface is on the cell's first 0.3 toward it, the lift at which a hit reads the cache.
        float front = dot(centre - position, normal) + 0.3 * cell;
        float facing = clamp(0.5 + 0.5 * dot(toward, normal), 0.0, 1.0);
        float weight = shares.x * shares.y * shares.z * (facing * facing + 0.02) * clamp((front + 0.1 * cell) / (0.35 * cell), 0.0, 1.0)
                       * (squared.x * x.a + squared.y * y.a + squared.z * z.a);
        weights[corner] = weight;
        lights[corner] = squared.x * x.rgb + squared.y * y.rgb + squared.z * z.rgb;
        if (weight > biggest) {
            biggest = weight;
            reference = corner;
        }
    }
    if (biggest <= 1e-3) return float4(0.0);
    if (seeing) {
        // The probes from the heaviest down, until one is in sight of the point.
        bool tried[8] = { false, false, false, false, false, false, false, false };
        reference = -1;
        for (int attempt = 0; attempt < 8 && reference < 0; attempt++) {
            int next = -1;
            for (int corner = 0; corner < 8; corner++) {
                if (!tried[corner] && weights[corner] > 1e-3 && (next < 0 || weights[corner] > weights[next])) next = corner;
            }
            if (next < 0) break;
            tried[next] = true;
            float3 centre = (base + float3(float(next & 1), float((next >> 1) & 1), float((next >> 2) & 1)) + 0.5) * cell;
            float3 toward = centre - position;
            float distance = length(toward);
            if (distance < 1e-4 || lit_from(position, toward / distance, distance, CASTS)) reference = next;
        }
        if (reference < 0) return float4(0.0, 0.0, 0.0, -1.0);
    }
    // The link of the edge from `corner` along the axis `axis` (0, 1 or 2) to the corner a cell on, which the first of them holds.
    float reach[8];
    for (int corner = 0; corner < 8; corner++) reach[corner] = corner == reference ? 1.0 : 0.0;
    float joined[12];
    int edge = 0;
    for (int axis = 0; axis < 3; axis++) {
        for (int corner = 0; corner < 8; corner++) {
            if (((corner >> axis) & 1) != 0) continue;
            float3 offset = float3(float(corner & 1), float((corner >> 1) & 1), float((corner >> 2) & 1));
            joined[edge] = weights[corner] > 0.0 && weights[corner | (1 << axis)] > 0.0 ? links.Load(int3(probe_texel(base + offset, 2 * axis), 0)).r : 0.0;
            edge++;
        }
    }
    for (int round = 0; round < 3; round++) {
        edge = 0;
        for (int axis = 0; axis < 3; axis++) {
            for (int corner = 0; corner < 8; corner++) {
                if (((corner >> axis) & 1) != 0) continue;
                int other = corner | (1 << axis);
                float link = joined[edge++];
                float both = max(reach[corner], reach[other]) * link;
                reach[corner] = max(reach[corner], both);
                reach[other] = max(reach[other], both);
            }
        }
    }
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int corner = 0; corner < 8; corner++) {
        float weight = weights[corner] * reach[corner];
        sum += weight * lights[corner];
        total += weight;
    }
    return float4(finite(sum / total), 1.0);
}

// The lookup with no ray, which takes the heaviest probe for the surface's own.
float4 cache_irradiance(float3 position, float3 normal) {
    return cache_irradiance(position, normal, false);
}

// The light that arrives at a hit at `position`, on a side facing `normal`, of a ray that came `distance` along `direction`.  The probes are
// read a little off the surface, as a surface is lit a little off its own, and no farther than half way to where the ray came from, measured
// off the surface: that space is open, and past it may be the other side of a wall.  A ray that came from that near has crossed a gap
// narrower than the lift, and asks which probe the point can see, as a caller does with `seeing`.  Where it sees none it is enclosed: the
// lookup is valid and dark, so that the environment does not light it.
float4 cache_at_hit(float3 position, float3 normal, float3 direction, float distance, bool seeing) {
    float lift = 0.3 * gi_view.params.z;
    float across = distance * abs(dot(direction, normal));
    float4 held = cache_irradiance(position + normal * min(lift, 0.5 * across), normal, seeing || across < lift);
    return across < lift && held.a < 0.0 ? float4(0.0, 0.0, 0.0, 1.0) : held;
}

#endif
