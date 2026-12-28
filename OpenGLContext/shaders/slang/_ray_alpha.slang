// The alpha test of rays (passes/device/rayrecords.py): a placement whose material is alpha-masked (glTF's MASK) is not opaque to a ray
// query, which offers each triangle it meets as a candidate; `alpha_keeps` reads the placement's hit record, interpolates the
// triangle's texture coordinates at the candidate and commits the hit where the base colour map's alpha, times the vertex colours' where the material
// has them, is at least the cutoff, which is the material's over the base colour factor's alpha.
//
// A module declares `ray_scene`, defines RAY_ALPHA_GROUP and RAY_ALPHA_BASE, the group and first binding of the five bindings below, and
// includes this file.  Its pipeline's layout has, from that binding on, the hit records, the vertices and the indices of the hit meshes, the
// table of their textures and the sampler that reads it (rayrecords.FrameRays; rayrecords.alpha_layout and alpha_bindings).
#ifndef OGLC_RAY_ALPHA
#define OGLC_RAY_ALPHA

#define HIT_TEXTURES 1024

// The masks of rays that are samples of an estimate the filters and the frames average (the bounce light, occlusion, the reflections of rough surfaces
// and the soft shadows of sampled lights), by the placements they meet (rayrecords.THINNED_SEEN and THINNED_CASTS).  A scene whose masked meshes
// are placed beside thinned copies of them gives those rays the copies, which are opaque, and the others the meshes; a scene without them gives these
// rays the same as the others.
static const uint THINNED_SEEN = 8u;
static const uint THINNED_CASTS = 16u;

// The flags of a query that meets masked placements: none, which leaves the triangles of a placement flagged not opaque to be offered as candidates.
#ifndef ALPHA_RAY_FLAGS
#define ALPHA_RAY_FLAGS RAY_FLAG_NONE
#endif

// The material and vertices of what a ray met, by the data of its placement (passes/device/rayrecords.py).
struct HitRecord {
    // rgb: the base colour factor, linear, w: 1 for a material the weather does not wet
    float4 base;
    // rgb: the emissive colour at its strength, w: metallic
    float4 emissive;
    // x: roughness, y: 1 for an unlit surface, z: 1 with vertex colours, w: 1 outside the scope of the environment light
    float4 surface;
    // x, y, z: the table's place plus one of the base colour, metallic-roughness and emissive maps, 0 for none; w: the material's diffuse
    // transmission, the factor in the top byte and the tint's red, green and blue below it, 0 for none
    uint4 maps;
    // x: the record's first vertex in `hit_vertices`, y: its first index in `hit_indices`, z: the zones that reach
    // the surface, their place in `zone_states`, w: the lights that do not light it, a bit each
    uint4 geometry;
    // x, y, z: the coordinate set each map reads, in the order of `maps`, w: 0 for an opaque material and for a masked one 1 plus the
    // cutoff in 254ths, the material's cutoff over its base colour factor's alpha, which is over 1 where nothing is kept
    uint4 sets;
    // two rows a map, each (a, b, c) applied to (s, t, 1)
    float4 rows[6];
};

// A vertex of `hit_vertices`: position, normal, first coordinates, colour, second coordinates.
static const uint HIT_VERTEX_FLOATS = 14u;

[[vk::binding(RAY_ALPHA_BASE, RAY_ALPHA_GROUP)]] StructuredBuffer<HitRecord> records;
[[vk::binding(RAY_ALPHA_BASE + 1, RAY_ALPHA_GROUP)]] StructuredBuffer<float> hit_vertices;
[[vk::binding(RAY_ALPHA_BASE + 2, RAY_ALPHA_GROUP)]] StructuredBuffer<uint> hit_indices;
[[vk::binding(RAY_ALPHA_BASE + 3, RAY_ALPHA_GROUP)]] Texture2D<float4> hit_textures[HIT_TEXTURES];
[[vk::binding(RAY_ALPHA_BASE + 4, RAY_ALPHA_GROUP)]] SamplerState hit_sampler;

struct HitVertex {
    float3 position;
    float3 normal;
    float2 uv0;
    float4 colour;
    float2 uv1;
};

float3 hit_floats3(uint at) {
    return float3(hit_vertices[at], hit_vertices[at + 1u], hit_vertices[at + 2u]);
}

HitVertex hit_vertex_at(uint number) {
    uint at = number * HIT_VERTEX_FLOATS;
    HitVertex found;
    found.position = hit_floats3(at);
    found.normal = hit_floats3(at + 3u);
    found.uv0 = float2(hit_vertices[at + 6u], hit_vertices[at + 7u]);
    found.colour = float4(hit_floats3(at + 8u), hit_vertices[at + 11u]);
    found.uv1 = float2(hit_vertices[at + 12u], hit_vertices[at + 13u]);
    return found;
}

// The texture coordinates of vertex `number`, from the first set or the second.
float2 hit_uv(uint number, uint set) {
    uint at = number * HIT_VERTEX_FLOATS + (set == 1u ? 12u : 6u);
    return float2(hit_vertices[at], hit_vertices[at + 1u]);
}

// The masked candidates a shadow ray tests, and a secondary ray (reflection, bounce, occlusion): a ray that meets more is stopped by the next, as a
// thicket of leaves stops it.  Secondary rays are noisy samples that the filters average, and stop earlier.
static const uint ALPHA_BUDGET = 6u;
static const uint ALPHA_BUDGET_SECONDARY = 3u;
// The angle a ray's footprint covers, in radians, and the texels to the metre a masked material's picture is taken to have: the level the alpha is
// read at is the one whose texel is as wide as the footprint at the candidate.
static const float ALPHA_FOOTPRINT = 0.004;
static const float ALPHA_TEXELS = 256.0;

// The hit record of the candidate a ray query offers, and of the hit it committed.  A placement's custom index is the record of its
// geometry; of geometry joined from several meshes (JoinedRayGeometry) it is the record of the first, the records of the others after
// it, and the geometry index of a hit says which of them it met.
uint candidate_record<let flags : RAY_FLAG>(inout RayQuery<flags> query) {
    return query.CandidateInstanceID() + query.CandidateGeometryIndex();
}

uint committed_record<let flags : RAY_FLAG>(inout RayQuery<flags> query) {
    return query.CommittedInstanceID() + query.CommittedGeometryIndex();
}

// Whether the candidate triangle `primitive` of the record `instance`, hit `ray_t` along its ray at barycentric coordinates `weights`, is
// kept by its material's alpha test.  `tested` counts the candidates tested, and `budget` is how many a ray tests.
bool alpha_keeps(uint instance, uint primitive, float2 weights, float ray_t, inout uint tested, uint budget) {
    uint cutoff = records[instance].sets.w;
    uint map = records[instance].maps.x;
    if (cutoff == 0u) return true;
    tested += 1u;
    if (tested > budget) return true;
    uint2 where = records[instance].geometry.xy;
    uint set = records[instance].sets.x;
    uint first = where.y + 3u * primitive;
    uint3 corner = uint3(where.x + hit_indices[first], where.x + hit_indices[first + 1u], where.x + hit_indices[first + 2u]);
    float3 share = float3(1.0 - weights.x - weights.y, weights.x, weights.y);
    float alpha = 1.0;
    if (map != 0u) {
        float2 at = hit_uv(corner.x, set) * share.x + hit_uv(corner.y, set) * share.y + hit_uv(corner.z, set) * share.z;
        float3 st = float3(at, 1.0);
        st.xy = float2(dot(records[instance].rows[0].xyz, st), dot(records[instance].rows[1].xyz, st));
        // SampleLevel keeps a level past the last one to the last one
        float level = log2(1.0 + ALPHA_TEXELS * ALPHA_FOOTPRINT * ray_t);
        alpha = hit_textures[NonUniformResourceIndex(map - 1u)].SampleLevel(hit_sampler, st.xy, level).a;
    }
    if (records[instance].surface.z > 0.5) {
        alpha *= hit_vertices[corner.x * HIT_VERTEX_FLOATS + 11u] * share.x + hit_vertices[corner.y * HIT_VERTEX_FLOATS + 11u] * share.y
                 + hit_vertices[corner.z * HIT_VERTEX_FLOATS + 11u] * share.z;
    }
    return alpha >= float(cutoff - 1u) * (1.0 / 254.0);
}

// Run `query` to its end, committing the masked triangles whose alpha test keeps them, `budget` of them tested at most.
void proceed_masked<let flags : RAY_FLAG>(inout RayQuery<flags> query, uint budget = ALPHA_BUDGET) {
    uint tested = 0u;
    while (query.Proceed()) {
        if (query.CandidateType() == CANDIDATE_NON_OPAQUE_TRIANGLE
            && alpha_keeps(candidate_record(query), query.CandidatePrimitiveIndex(), query.CandidateTriangleBarycentrics(),
                           query.CandidateTriangleRayT(), tested, budget)) {
            query.CommitNonOpaqueTriangleHit();
        }
    }
}

#endif
