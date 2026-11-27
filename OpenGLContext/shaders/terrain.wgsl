// Splat-textured ground (scenegraph/terrain/ground.py): up to four detail materials blended by a control
// map, lit by a baked sun term.  terrain_splat.frag is the GL shader this follows.

struct Terrain {
    // where the world puts the mesh; the blend is read from world XZ
    model: mat4x4<f32>,
    model_view: mat4x4<f32>,
    clip: mat4x4<f32>,
    // world normal to eye normal
    normal_matrix: mat4x4<f32>,
    // the direction to the sun is the negative of sun_dir_eye
    sun_dir_eye: vec4<f32>,
    sun_color: vec4<f32>,
    sky_color: vec4<f32>,
    ground_ambient: vec4<f32>,
    // xy: the corner of the square the control map covers, zw: its size
    world: vec4<f32>,
    // x: the layers in use, y: detail repeats per unit, z: macro repeats per unit, w: normal strength
    params: vec4<f32>,
    display: LayerDisplay,
}

@group(0) @binding(0) var<uniform> terrain: Terrain;
@group(0) @binding(1) var layer_color: texture_2d_array<f32>;
@group(0) @binding(2) var layer_normal: texture_2d_array<f32>;
@group(0) @binding(3) var control_map: texture_2d<f32>;
@group(0) @binding(4) var sun_shadow: texture_2d<f32>;
@group(0) @binding(5) var layer_sampler: sampler;
@group(0) @binding(6) var map_sampler: sampler;

struct TerrainOutput {
    // Invariant, so the G-buffer pass's draw of the ground tests depth for equality against the colour pass's.
    @builtin(position) @invariant clip: vec4<f32>,
    @location(0) eye: vec3<f32>,
    @location(1) world: vec3<f32>,
    @location(2) world_normal: vec3<f32>,
}

@vertex
fn terrain_vertex(@location(0) position: vec3<f32>, @location(1) normal: vec3<f32>) -> TerrainOutput {
    var out: TerrainOutput;
    let eye = terrain.model_view * vec4<f32>(position, 1.0);
    out.eye = eye.xyz;
    out.clip = terrain.clip * eye;
    out.world = (terrain.model * vec4<f32>(position, 1.0)).xyz;
    // The columns of the upper 3 by 3 of a row-vector matrix are its rows' transpose: the model matrix of a ground
    // is a placement without scale, so the normal turns by it as it is.
    out.world_normal = normalize((terrain.model * vec4<f32>(normal, 0.0)).xyz);
    return out;
}

fn srgb_to_linear_22(c: vec3<f32>) -> vec3<f32> {
    return pow(c, vec3<f32>(2.2));
}

// What a ground fragment is made of: the blended albedo, the eye-space normal, and the light the colour is the sum of.
struct GroundSurface {
    albedo: vec3<f32>,
    normal: vec3<f32>,
    ambient: vec3<f32>,
    direct: vec3<f32>,
}

fn ground_surface(input: TerrainOutput) -> GroundSurface {
    let layers = i32(terrain.params.x + 0.5);
    let world_uv = (input.world.xz - terrain.world.xy) / terrain.world.zw;
    let w = textureSample(control_map, map_sampler, world_uv);
    var wt = array<f32, 4>(w.r, w.g, w.b, w.a);
    // Normalised over the active layers only, so unused channels that carry weight do not darken the blend.
    var sum = 0.0;
    for (var k = 0; k < 4; k = k + 1) {
        if (k < layers) { sum = sum + wt[k]; }
    }
    let inverse = 1.0 / max(sum, 1e-4);
    let uv_detail = input.world.xz * terrain.params.y;
    let uv_macro = input.world.xz * terrain.params.z;
    var albedo = vec3<f32>(0.0);
    var normal_sum = vec3<f32>(0.0);
    for (var k = 0; k < 4; k = k + 1) {
        if (k >= layers) { break; }
        // Every layer is read, and a layer of negligible weight adds nothing: a read under a condition of the
        // fragment is not uniform control flow.
        let raw = wt[k] * inverse;
        let f = select(0.0, raw, raw > 0.001);
        let c_detail = textureSample(layer_color, layer_sampler, uv_detail, k).rgb;
        let c_macro = textureSample(layer_color, layer_sampler, uv_macro, k).rgb;
        albedo = albedo + f * srgb_to_linear_22(mix(c_detail, c_macro, 0.5));
        let n_detail = textureSample(layer_normal, layer_sampler, uv_detail, k).rgb * 2.0 - vec3<f32>(1.0);
        normal_sum = normal_sum + f * n_detail;
    }
    // A top-down tangent frame (T = +X, B = +Z) perturbs the world normal by the detail normal.
    let world_n = normalize(input.world_normal
        + (vec3<f32>(1.0, 0.0, 0.0) * normal_sum.x + vec3<f32>(0.0, 0.0, 1.0) * normal_sum.y) * terrain.params.w);
    let n = normalize((terrain.normal_matrix * vec4<f32>(world_n, 0.0)).xyz);
    let to_sun = -terrain.sun_dir_eye.xyz;
    let n_dot_l = max(dot(n, to_sun), 0.0);
    let lit = textureSample(sun_shadow, map_sampler, world_uv).r;
    let up = clamp(world_n.y * 0.5 + 0.5, 0.0, 1.0);
    var out: GroundSurface;
    out.albedo = albedo;
    out.normal = n;
    out.direct = albedo * terrain.sun_color.rgb * n_dot_l * lit;
    out.ambient = albedo * mix(terrain.ground_ambient.rgb, terrain.sky_color.rgb, up) * (0.55 + 0.45 * lit);
    return out;
}

@fragment
fn terrain_fragment(input: TerrainOutput) -> @location(0) vec4<f32> {
    let surface = ground_surface(input);
    let shown = ld_finish(surface.direct + surface.ambient, length(input.eye), terrain.display);
    return vec4<f32>(shown, 1.0);
}

// The ground's G-buffer (_layer_gbuffer_inc.wgsl): terrain_splat.frag's writeLayerGBuffer, with roughness 0.9.
@fragment
fn terrain_fragment_gbuffer(input: TerrainOutput) -> LayerGBuffer {
    let surface = ground_surface(input);
    return layer_gbuffer(surface.normal, 0.9, surface.albedo, surface.ambient * terrain.display.display.x);
}

// A shadow map's depth of the ground: the mesh placed by the light's view and projection.
struct GroundDepth {
    clip: mat4x4<f32>,
}

@group(0) @binding(7) var<uniform> depth_block: GroundDepth;

@vertex
fn terrain_depth_vertex(@location(0) position: vec3<f32>, @location(1) normal: vec3<f32>) -> @builtin(position) vec4<f32> {
    return depth_block.clip * vec4<f32>(position, 1.0);
}
