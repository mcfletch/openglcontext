// Instanced vegetation (scenegraph/vegetation/): tree meshes, grass clumps and camera-facing cards.  The
// per-instance row is six floats (x, y, z, yaw, scale, shade), the layout of instancedgl.INSTANCE_FLOATS.
// veg_mesh.vert, veg_billboard.vert and the veg_*.frag files are the GL shaders these follow.
//
// invariant: position
// The G-buffer pass's draw of a mesh tests depth for equality against the colour pass's.

#include "_layer_display.slang"
#include "_layer_gbuffer.slang"

struct Veg {
    // the node's place and the camera
    float4x4 model_view;
    float4x4 clip;
    // the sun in eye space (the direction to it is the negative), world +Y in eye space
    float4 sun_dir_eye;
    float4 sun_color;
    float4 sky_ambient;
    float4 ground_ambient;
    float4 up_eye;
    // x: a card's width over its height, y: 1 for a tree impostor's cross-fade, z: the distance a grass card dissolves
    // at (0 for none), w: the inner fade-in of a far layer (0 for none)
    float4 card;
    // x: the sun term of a card, y: where a mesh hands off to its impostor, z: where the hand-off ends, w: the target's height in pixels
    float4 levels;
    // x, y: the window a clump dithers out across, z, w: the inner window it dithers in across (w <= 0 for none)
    float4 fades;
    LayerDisplay display;
};

[[vk::binding(0, 0)]] ConstantBuffer<Veg> veg;
[[vk::binding(1, 0)]] Texture2D<float4> atlas;
[[vk::binding(2, 0)]] SamplerState atlas_sampler;

struct VegOutput {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
    float3 eye : TEXCOORD1;
    float3 eye_normal : TEXCOORD2;
    float shade : TEXCOORD3;
    // the height up a card, which the ambient is mixed by
    float height : TEXCOORD4;
};

// A vertex of a mesh placed by an instance: turned about +Y by its yaw, scaled and moved to its base point.
void instance_place(float4 inst, float scale, float3 position, float3 normal, out float3 world, out float3 world_normal) {
    float c = cos(inst.w);
    float s = sin(inst.w);
    float3 lp = position * scale;
    world = float3(c * lp.x + s * lp.z, lp.y, -s * lp.x + c * lp.z) + inst.xyz;
    world_normal = float3(c * normal.x + s * normal.z, normal.y, -s * normal.x + c * normal.z);
}

VegOutput mesh_place(float3 position, float3 normal, float2 uv, float4 inst, float scale, float shade) {
    VegOutput result;
    float3 world, world_normal;
    instance_place(inst, scale, position, normal, world, world_normal);
    float4 eye = mul(veg.model_view, float4(world, 1.0));
    result.eye = eye.xyz;
    result.eye_normal = mul(veg.model_view, float4(world_normal, 0.0)).xyz;
    result.uv = uv;
    result.shade = shade;
    result.height = 0.0;
    result.clip = mul(veg.clip, eye);
    return result;
}

[shader("vertex")]
VegOutput mesh_vertex(float3 position : POSITION, float3 normal : NORMAL, float2 uv : UV,
                      float4 inst : PLACE, float scale : SCALE, float shade : SHADE) {
    return mesh_place(position, normal, uv, inst, scale, shade);
}

// A cylindrical (upright) billboard: the quad's horizontal axis faces the camera.
[shader("vertex")]
VegOutput card_vertex(float3 position : POSITION, float2 uv : UV,
                      float4 inst : PLACE, float scale : SCALE, float shade : SHADE) {
    VegOutput result;
    // The camera's right in the node's frame: the first row of the model-view's rotation.
    float3 camera_right = veg.model_view[0].xyz;
    float3 right = normalize(float3(camera_right.x, 0.0, camera_right.z));
    float3 world = inst.xyz + right * (position.x * veg.card.x * scale) + float3(0.0, 1.0, 0.0) * (position.y * scale);
    float4 eye = mul(veg.model_view, float4(world, 1.0));
    result.eye = eye.xyz;
    result.eye_normal = float3(0.0);
    result.uv = uv;
    result.shade = shade;
    result.height = position.y;
    result.clip = mul(veg.clip, eye);
    return result;
}

// gl_FragCoord of the GL shaders: the pixel's centre counted from the lower left of the target.
float2 gl_fragcoord(float4 position) {
    return float2(position.x, veg.levels.w - position.y);
}

// The R2 dither the GL shaders use to cross-fade between levels of detail.
float dither(float4 position) {
    float2 at = gl_fragcoord(position);
    return frac(at.x * 0.7548776662 + at.y * 0.5698402909);
}

float4 lit_finish(float3 color, float3 eye) {
    return float4(ld_finish(color, length(eye), veg.display), 1.0);
}

// The eye-space normal of a mesh fragment, turned over on a back face.
float3 mesh_normal(VegOutput input, bool front) {
    float3 n = normalize(input.eye_normal);
    return front ? n : -n;
}

// The ambient light a mesh takes: the canopy takes the key light and leaves the ambient it does not block.
float3 mesh_ambient(float3 n, float shade) {
    float3 amb = lerp(veg.ground_ambient.rgb, veg.sky_ambient.rgb, clamp(dot(n, veg.up_eye.xyz) * 0.5 + 0.5, 0.0, 1.0));
    return amb * lerp(0.55, 1.0, shade);
}

float3 mesh_light(float3 albedo, VegOutput input, bool front) {
    float3 n = mesh_normal(input, front);
    float ndl = max(dot(n, -veg.sun_dir_eye.xyz), 0.0);
    return albedo * (mesh_ambient(n, input.shade) + veg.sun_color.rgb * ndl * input.shade);
}

// A tree mesh fragment's colour; the fragment is discarded where the cutout or the cross-fade says so.
float3 mesh_albedo(VegOutput input) {
    float4 t = atlas.Sample(atlas_sampler, input.uv);
    // An alpha cutout, not a blend: depth stays correct and foliage does not bleed.
    if (t.a < 0.33) discard;
    // The near mesh dithers out with distance while the impostor dithers in on the complementary pixels.
    float lod = smoothstep(veg.levels.y, veg.levels.z, length(input.eye));
    if (lod > dither(input.clip)) discard;
    return t.rgb;
}

// A grass clump fragment's colour; the fragment is discarded where the cutout or either cross-fade says so.
float3 clump_albedo(VegOutput input) {
    float4 t = atlas.Sample(atlas_sampler, input.uv);
    if (t.a < 0.33) discard;
    float d = length(input.eye);
    float dth = dither(input.clip);
    // A coarse far clump dithers in across [cut_start, cut_end] on the pixels a full-detail near clump dithers out.
    if (veg.fades.w > 0.0 && (1.0 - smoothstep(veg.fades.z, veg.fades.w, d)) >= dth) discard;
    // Real-geometry clumps fade out across [fade_start, fade_end] while the cards dither in on the complementary pixels.
    float keep = 1.0 - smoothstep(veg.fades.x, veg.fades.y, d);
    if (keep < dth) discard;
    return t.rgb;
}

[shader("fragment")]
float4 mesh_fragment(VegOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return lit_finish(mesh_light(mesh_albedo(input), input, front), input.eye);
}

[shader("fragment")]
float4 clump_fragment(VegOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return lit_finish(mesh_light(clump_albedo(input), input, front), input.eye);
}

// The G-buffer of a tree mesh and of a grass clump (_layer_gbuffer.slang): veg_mesh.frag's and veg_clump.frag's
// writeLayerGBuffer, with roughness 0.9.  Cards write none.
LayerGBuffer mesh_gbuffer(float3 albedo, VegOutput input, bool front) {
    float3 n = mesh_normal(input, front);
    return layer_gbuffer(n, 0.9, albedo, albedo * mesh_ambient(n, input.shade) * veg.display.display.x);
}

[shader("fragment")]
LayerGBuffer mesh_fragment_gbuffer(VegOutput input, bool front : SV_IsFrontFace) {
    return mesh_gbuffer(mesh_albedo(input), input, front);
}

[shader("fragment")]
LayerGBuffer clump_fragment_gbuffer(VegOutput input, bool front : SV_IsFrontFace) {
    return mesh_gbuffer(clump_albedo(input), input, front);
}

[shader("fragment")]
float4 card_fragment(VegOutput input) : SV_Target {
    float4 t = atlas.Sample(atlas_sampler, input.uv);
    if (t.a < 0.4) discard;
    float dth = dither(input.clip);
    if (veg.card.y > 0.5) {
        // A tree impostor: dithered out near the camera, in as the near mesh dithers out.
        float lod = smoothstep(veg.levels.y, veg.levels.z, length(input.eye));
        if (lod < dth) discard;
    } else if (veg.card.z > 0.5) {
        // Grass dissolves across a distance window, so tufts do not pop as the follow disc recentres.
        float dd = length(input.eye);
        float fout = smoothstep(veg.card.z, veg.card.z * 0.85, dd);
        float fin = 1.0;
        if (veg.card.w > 0.5) fin = smoothstep(veg.card.w * 0.6, veg.card.w, dd);
        if (min(fin, fout) < dth) discard;
    }
    float3 amb = lerp(veg.ground_ambient.rgb, veg.sky_ambient.rgb, clamp(input.height, 0.0, 1.0));
    float3 color = t.rgb * (amb * lerp(0.55, 1.0, input.shade) + veg.sun_color.rgb * veg.levels.x * input.shade);
    return lit_finish(color, input.eye);
}

// A shadow map's depth of a tree: the mesh placed by the light, and only the cutout.
[shader("vertex")]
VegOutput mesh_depth_vertex(float3 position : POSITION, float3 normal : NORMAL, float2 uv : UV,
                            float4 inst : PLACE, float scale : SCALE, float shade : SHADE) {
    return mesh_place(position, normal, uv, inst, scale, shade);
}

[shader("fragment")]
void mesh_depth_fragment(VegOutput input) {
    if (atlas.Sample(atlas_sampler, input.uv).a < 0.33) discard;
}
