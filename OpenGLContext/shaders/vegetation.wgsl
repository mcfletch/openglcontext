// Instanced vegetation (scenegraph/vegetation/): tree meshes, grass clumps and camera-facing cards.  The
// per-instance row is six floats (x, y, z, yaw, scale, shade), the layout of instancedgl.INSTANCE_FLOATS.
// veg_mesh.vert, veg_billboard.vert and the veg_*.frag files are the GL shaders these follow.

struct Veg {
    // the node's place and the camera, row-vector matrices as every block here holds them
    model_view: mat4x4<f32>,
    clip: mat4x4<f32>,
    // the sun in eye space (the direction to it is the negative), world +Y in eye space
    sun_dir_eye: vec4<f32>,
    sun_color: vec4<f32>,
    sky_ambient: vec4<f32>,
    ground_ambient: vec4<f32>,
    up_eye: vec4<f32>,
    // x: a card's width over its height, y: 1 for a tree impostor's cross-fade, z: the distance a grass card dissolves
    // at (0 for none), w: the inner fade-in of a far layer (0 for none)
    card: vec4<f32>,
    // x: the sun term of a card, y: where a mesh hands off to its impostor, z: where the hand-off ends, w: the target's height in pixels
    levels: vec4<f32>,
    // x, y: the window a clump dithers out across, z, w: the inner window it dithers in across (w <= 0 for none)
    fades: vec4<f32>,
    display: LayerDisplay,
}

@group(0) @binding(0) var<uniform> veg: Veg;
@group(0) @binding(1) var atlas: texture_2d<f32>;
@group(0) @binding(2) var atlas_sampler: sampler;

struct VegOutput {
    // Invariant, so the G-buffer pass's draw of a mesh tests depth for equality against the colour pass's.
    @builtin(position) @invariant clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
    @location(1) eye: vec3<f32>,
    @location(2) eye_normal: vec3<f32>,
    @location(3) shade: f32,
    // the height up a card, which the ambient is mixed by
    @location(4) height: f32,
}

fn instance_place(inst: vec4<f32>, scale: f32, position: vec3<f32>, normal: vec3<f32>) -> array<vec3<f32>, 2> {
    let c = cos(inst.w);
    let s = sin(inst.w);
    let lp = position * scale;
    let world = vec3<f32>(c * lp.x + s * lp.z, lp.y, -s * lp.x + c * lp.z) + inst.xyz;
    let wn = vec3<f32>(c * normal.x + s * normal.z, normal.y, -s * normal.x + c * normal.z);
    return array<vec3<f32>, 2>(world, wn);
}

fn mesh_place(position: vec3<f32>, normal: vec3<f32>, uv: vec2<f32>, inst: vec4<f32>, scale: f32, shade: f32) -> VegOutput {
    var out: VegOutput;
    let placed = instance_place(inst, scale, position, normal);
    let eye = veg.model_view * vec4<f32>(placed[0], 1.0);
    out.eye = eye.xyz;
    out.eye_normal = (veg.model_view * vec4<f32>(placed[1], 0.0)).xyz;
    out.uv = uv;
    out.shade = shade;
    out.height = 0.0;
    out.clip = veg.clip * eye;
    return out;
}

@vertex
fn mesh_vertex(@location(0) position: vec3<f32>, @location(1) normal: vec3<f32>, @location(2) uv: vec2<f32>,
               @location(3) inst: vec4<f32>, @location(4) scale: f32, @location(5) shade: f32) -> VegOutput {
    return mesh_place(position, normal, uv, inst, scale, shade);
}

// A cylindrical (upright) billboard: the quad's horizontal axis faces the camera.
@vertex
fn card_vertex(@location(0) position: vec3<f32>, @location(1) uv: vec2<f32>,
               @location(2) inst: vec4<f32>, @location(3) scale: f32, @location(4) shade: f32) -> VegOutput {
    var out: VegOutput;
    let camera_right = vec3<f32>(veg.model_view[0][0], veg.model_view[1][0], veg.model_view[2][0]);
    let right = normalize(vec3<f32>(camera_right.x, 0.0, camera_right.z));
    let world = inst.xyz + right * (position.x * veg.card.x * scale) + vec3<f32>(0.0, 1.0, 0.0) * (position.y * scale);
    let eye = veg.model_view * vec4<f32>(world, 1.0);
    out.eye = eye.xyz;
    out.eye_normal = vec3<f32>(0.0);
    out.uv = uv;
    out.shade = shade;
    out.height = position.y;
    out.clip = veg.clip * eye;
    return out;
}

// gl_FragCoord of the GL shaders: the pixel's centre counted from the lower left of the target.
fn gl_fragcoord(position: vec4<f32>) -> vec2<f32> {
    return vec2<f32>(position.x, veg.levels.w - position.y);
}

// The R2 dither the GL shaders use to cross-fade between levels of detail.
fn dither(position: vec4<f32>) -> f32 {
    let at = gl_fragcoord(position);
    return fract(at.x * 0.7548776662 + at.y * 0.5698402909);
}

fn lit_finish(color: vec3<f32>, eye: vec3<f32>) -> vec4<f32> {
    return vec4<f32>(ld_finish(color, length(eye), veg.display), 1.0);
}

// The eye-space normal of a mesh fragment, turned over on a back face.
fn mesh_normal(input: VegOutput, front: bool) -> vec3<f32> {
    let n = normalize(input.eye_normal);
    return select(-n, n, front);
}

// The ambient light a mesh takes: the canopy takes the key light and leaves the ambient it does not block.
fn mesh_ambient(n: vec3<f32>, shade: f32) -> vec3<f32> {
    let amb = mix(veg.ground_ambient.rgb, veg.sky_ambient.rgb, clamp(dot(n, veg.up_eye.xyz) * 0.5 + 0.5, 0.0, 1.0));
    return amb * mix(0.55, 1.0, shade);
}

fn mesh_light(albedo: vec3<f32>, input: VegOutput, front: bool) -> vec3<f32> {
    let n = mesh_normal(input, front);
    let ndl = max(dot(n, -veg.sun_dir_eye.xyz), 0.0);
    return albedo * (mesh_ambient(n, input.shade) + veg.sun_color.rgb * ndl * input.shade);
}

// A tree mesh fragment's colour; the fragment is discarded where the cutout or the cross-fade says so.
fn mesh_albedo(input: VegOutput) -> vec3<f32> {
    let t = textureSample(atlas, atlas_sampler, input.uv);
    // An alpha cutout, not a blend: depth stays correct and foliage does not bleed.
    if (t.a < 0.33) { discard; }
    // The near mesh dithers out with distance while the impostor dithers in on the complementary pixels.
    let lod = smoothstep(veg.levels.y, veg.levels.z, length(input.eye));
    if (lod > dither(input.clip)) { discard; }
    return t.rgb;
}

// A grass clump fragment's colour; the fragment is discarded where the cutout or either cross-fade says so.
fn clump_albedo(input: VegOutput) -> vec3<f32> {
    let t = textureSample(atlas, atlas_sampler, input.uv);
    if (t.a < 0.33) { discard; }
    let d = length(input.eye);
    let dth = dither(input.clip);
    // A coarse far clump dithers in across [cut_start, cut_end] on the pixels a full-detail near clump dithers out.
    if (veg.fades.w > 0.0 && (1.0 - smoothstep(veg.fades.z, veg.fades.w, d)) >= dth) { discard; }
    // Real-geometry clumps fade out across [fade_start, fade_end] while the cards dither in on the complementary pixels.
    let keep = 1.0 - smoothstep(veg.fades.x, veg.fades.y, d);
    if (keep < dth) { discard; }
    return t.rgb;
}

@fragment
fn mesh_fragment(input: VegOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return lit_finish(mesh_light(mesh_albedo(input), input, front), input.eye);
}

@fragment
fn clump_fragment(input: VegOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return lit_finish(mesh_light(clump_albedo(input), input, front), input.eye);
}

// The G-buffer of a tree mesh and of a grass clump (_layer_gbuffer_inc.wgsl): veg_mesh.frag's and veg_clump.frag's
// writeLayerGBuffer, with roughness 0.9.  Cards write none.
fn mesh_gbuffer(albedo: vec3<f32>, input: VegOutput, front: bool) -> LayerGBuffer {
    let n = mesh_normal(input, front);
    return layer_gbuffer(n, 0.9, albedo, mesh_ambient(n, input.shade) * veg.display.display.x);
}

@fragment
fn mesh_fragment_gbuffer(input: VegOutput, @builtin(front_facing) front: bool) -> LayerGBuffer {
    return mesh_gbuffer(mesh_albedo(input), input, front);
}

@fragment
fn clump_fragment_gbuffer(input: VegOutput, @builtin(front_facing) front: bool) -> LayerGBuffer {
    return mesh_gbuffer(clump_albedo(input), input, front);
}

@fragment
fn card_fragment(input: VegOutput) -> @location(0) vec4<f32> {
    let t = textureSample(atlas, atlas_sampler, input.uv);
    if (t.a < 0.4) { discard; }
    let dth = dither(input.clip);
    if (veg.card.y > 0.5) {
        // A tree impostor: dithered out near the camera, in as the near mesh dithers out.
        let lod = smoothstep(veg.levels.y, veg.levels.z, length(input.eye));
        if (lod < dth) { discard; }
    } else if (veg.card.z > 0.5) {
        // Grass dissolves across a distance window, so tufts do not pop as the follow disc recentres.
        let dd = length(input.eye);
        let fout = smoothstep(veg.card.z, veg.card.z * 0.85, dd);
        var fin = 1.0;
        if (veg.card.w > 0.5) { fin = smoothstep(veg.card.w * 0.6, veg.card.w, dd); }
        if (min(fin, fout) < dth) { discard; }
    }
    let amb = mix(veg.ground_ambient.rgb, veg.sky_ambient.rgb, clamp(input.height, 0.0, 1.0));
    let color = t.rgb * (amb * mix(0.55, 1.0, input.shade) + veg.sun_color.rgb * veg.levels.x * input.shade);
    return lit_finish(color, input.eye);
}

// A shadow map's depth of a tree: the mesh placed by the light, and only the cutout.
@vertex
fn mesh_depth_vertex(@location(0) position: vec3<f32>, @location(1) normal: vec3<f32>, @location(2) uv: vec2<f32>,
                     @location(3) inst: vec4<f32>, @location(4) scale: f32, @location(5) shade: f32) -> VegOutput {
    return mesh_place(position, normal, uv, inst, scale, shade);
}

@fragment
fn mesh_depth_fragment(input: VegOutput) {
    if (textureSample(atlas, atlas_sampler, input.uv).a < 0.33) { discard; }
}
