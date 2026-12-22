// An X3D volume, drawn by marching each pixel's ray through its voxels: volume.vert and volume.frag in WGSL.
//
// passes/volumewgsl.py makes the module from this file and layer_display.wgsl.  The lines `// #if NAME`, `// #if NAME == n`,
// `// #else` and `// #endif` keep or drop the text between them as the plan's defines say, the way the GLSL's #if lines do,
// and the markers below take the text the plan generates (scenegraph/volumestyles.Plan, the styles as WGSL):
//   // @VOLUME_CONSTANTS@ MAX_LIGHTS, the lights a block has slots for
//   // @VOLUME_BLOCK@     the uniform block `volume`: the members every volume has, then the styles' values
//   // @VOLUME_TEXTURES@  a texture and a sampler for each texture the styles read
//   // @VOLUME_STYLES@    a function for each style and volume_style(s), one sample's colour and opacity
//
// The ray runs from the near plane to the far one through the fragment.  It is clipped to the volume's box and to the first
// opaque surface in the scene's depth (scene_depth, the pass's own depth buffer, bound read-only in the pass that draws the
// volume), so geometry inside or in front of the volume hides what is behind it.  Samples are volume.uStep voxels apart,
// offset by a per-pixel fraction of a step.  The geometry is that of volume.frag: eye-space rays unprojected with the GL
// projection (volume.uInverseProjection), the window's rows counted from the bottom, and the sample positions the same.
//
// Colours are X3D's as displayed: fogged by X3D's fog, not tone-mapped, written as the linear light the bloom composite
// displays as them where bloom is on.  Alpha is straight, for the pass's SRC_ALPHA blend.

const PI = 3.141592653589793;
// @VOLUME_CONSTANTS@

// One light, as pbr_lit.slang holds it (webgpuscene.LightRecord.pack).
struct Light {
    // x: 0 off, 1 directional, 2 point, 3 spot. y: intensity. z: radius (0 for none). w: attenuation floor.
    kind: vec4<f32>,
    // rgb: the colour, w: X3D's ambientIntensity
    color: vec4<f32>,
    position: vec4<f32>,
    direction: vec4<f32>,
    // constant, linear, quadratic, range (0 for none)
    attenuation: vec4<f32>,
    // beam width, cut-off angle (radians)
    spot: vec4<f32>,
}

// @VOLUME_BLOCK@

@group(0) @binding(1) var volume_texture: texture_3d<f32>;
@group(0) @binding(2) var volume_sampler: sampler;
// #if VOLUME_SCENE_DEPTH
@group(0) @binding(3) var scene_depth: texture_depth_2d;
// #endif
// @VOLUME_TEXTURES@

// One sample along the ray: what a style is given.
struct VSample {
    // texture coordinate
    tc: vec3<f32>,
    // the voxel's colour channels (Table 41.6)
    voxel: vec4<f32>,
    // eye space
    position: vec3<f32>,
    // unit vector toward the viewer, eye space
    V: vec3<f32>,
    // unit surface normal, eye space
    normal: vec3<f32>,
    // |grad f|, value per voxel
    gradient: f32,
    // SegmentedVolumeData's identifier
    segment: i32,
    // IsoSurfaceVolumeData's style index
    surface: i32,
}

var<private> normal_matrix: mat3x3<f32>;
// The ray: from the near plane (t 0) away from the viewer, in eye space and in the volume's own coordinates.
var<private> near_eye: vec3<f32>;
var<private> ray_eye: vec3<f32>;
var<private> near_local: vec3<f32>;
var<private> ray_local: vec3<f32>;
var<private> viewer: vec3<f32>;

// Where in its step each pixel's ray starts, in [0, 1): as pixelJitter of volume.frag makes it.
fn pixel_jitter(pixel: vec2<f32>) -> f32 {
    let p = vec2<u32>(pixel);
    var h = (p.x * 0x8da6b343u) ^ (p.y * 0xd8163841u);
    h = h ^ (h >> 16u);
    h = h * 0x7feb352du;
    h = h ^ (h >> 15u);
    h = h * 0x846ca68bu;
    h = h ^ (h >> 16u);
    return f32(h >> 8u) * (1.0 / 16777216.0);
}

fn tex_coord(local: vec3<f32>) -> vec3<f32> {
    return local / volume.uDimensions + vec3<f32>(0.5);
}

// `tc` held half a texel inside the texture, so linear filtering never reaches across to the opposite face of a repeating texture.
fn inside(tex: texture_3d<f32>, tc: vec3<f32>) -> vec3<f32> {
    let half_texel = 0.5 / vec3<f32>(textureDimensions(tex, 0));
    return clamp(tc, half_texel, vec3<f32>(1.0) - half_texel);
}

fn value_at(tex: texture_3d<f32>, smp: sampler, tc: vec3<f32>) -> f32 {
    return textureSampleLevel(tex, smp, inside(tex, tc), 0.0).r;
}

// A direction in the volume's own coordinates, as a unit vector in eye space; `fallback` where it has no length.
fn eye_normal(local: vec3<f32>, fallback: vec3<f32>) -> vec3<f32> {
    let eye = normal_matrix * local;
    let size = length(eye);
    if (size > 1e-6) { return eye / size; }
    return fallback;
}

// The normal and |grad f| at s from the first component of `tex`.
fn gradient_of(sample_in: VSample, tex: texture_3d<f32>, smp: sampler) -> VSample {
    var s = sample_in;
    let size = vec3<f32>(textureDimensions(tex, 0));
    let d = 1.0 / size;
    let g = 0.5 * vec3<f32>(
        value_at(tex, smp, s.tc + vec3<f32>(d.x, 0.0, 0.0)) - value_at(tex, smp, s.tc - vec3<f32>(d.x, 0.0, 0.0)),
        value_at(tex, smp, s.tc + vec3<f32>(0.0, d.y, 0.0)) - value_at(tex, smp, s.tc - vec3<f32>(0.0, d.y, 0.0)),
        value_at(tex, smp, s.tc + vec3<f32>(0.0, 0.0, d.z)) - value_at(tex, smp, s.tc - vec3<f32>(0.0, 0.0, d.z)));
    s.gradient = length(g);
    // Per unit length in the volume's own coordinates; the normal points from higher values to lower.
    let local = g * size / volume.uDimensions;
    s.normal = eye_normal(-local, s.V);
    return s;
}

// A surfaceNormals texture's normal at `tc`: R, G, B as X, Y, Z from -1 to 1.
fn texture_normal(tex: texture_3d<f32>, smp: sampler, tc: vec3<f32>) -> vec3<f32> {
    return eye_normal(textureSampleLevel(tex, smp, inside(tex, tc), 0.0).rgb * 2.0 - vec3<f32>(1.0), vec3<f32>(0.0, 0.0, 1.0));
}

struct Toward {
    lit: bool,
    direction: vec3<f32>,
}

// The unit vector from `position` toward light i; not lit where the light is off, scoped away or out of its radius.
fn toward_light(i: i32, position: vec3<f32>) -> Toward {
    var out = Toward(false, vec3<f32>(0.0, 0.0, 1.0));
    let light = volume.lights[i];
    let kind = i32(light.kind.x + 0.5);
    if (i >= i32(volume.lights_info.x) || (volume.lights_info.y & (1u << u32(i))) != 0u || kind == 0) { return out; }
    if (kind == 1) {
        out.direction = normalize(-light.direction.xyz);
        out.lit = true;
        return out;
    }
    let towards = light.position.xyz - position;
    let distance = length(towards);
    if (light.kind.z > 0.0 && distance > light.kind.z) { return out; }
    out.direction = towards / max(distance, 1e-4);
    out.lit = true;
    return out;
}

// ToneMappedVolumeStyle's Gooch shading: each light's mix of warm and cool.
fn tone_mapped(n: vec3<f32>, position: vec3<f32>, warm: vec3<f32>, cool: vec3<f32>) -> vec3<f32> {
    var colour = vec3<f32>(0.0);
    for (var i = 0; i < MAX_LIGHTS; i = i + 1) {
        let toward = toward_light(i, position);
        if (!toward.lit) { continue; }
        let cc = (1.0 + dot(toward.direction, n)) * 0.5;
        colour = colour + cc * warm + (1.0 - cc) * cool;
    }
    return clamp(colour, vec3<f32>(0.0), vec3<f32>(1.0));
}

// X3D's 1 / max(c0 + c1 d + c2 d^2, floor) (_phong_inc.glsl's calcAttenuation).
fn attenuation_of(light: Light, distance: f32) -> f32 {
    if (light.kind.z > 0.0 && distance > light.kind.z) { return 0.0; }
    let a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * distance + a.z * distance * distance, max(light.kind.w, 1e-4));
}

// Spot cone falloff: a linear ramp in cos-angle from the outer cutoff to the inner beamWidth, X3D's SpotLight.
fn spot_effect(light: Light, light_direction: vec3<f32>) -> f32 {
    let spot_direction = normalize(light.direction.xyz);
    let cos_angle = dot(-light_direction, spot_direction);
    let cutoff = cos(light.spot.y);
    let beam_width = cos(light.spot.x);
    if (cos_angle < cutoff) { return 0.0; }
    if (cos_angle > beam_width) { return 1.0; }
    return (cos_angle - cutoff) / (beam_width - cutoff);
}

// The ambient, diffuse and specular light one light gives a point at the eye-space `position` (_phong_inc.glsl's phongLight).
fn phong_light(light: Light, normal: vec3<f32>, view: vec3<f32>, position: vec3<f32>, diffuse: vec3<f32>, ambient_material: vec3<f32>,
               specular_material: vec3<f32>, shininess: f32) -> vec3<f32> {
    let kind = i32(light.kind.x + 0.5);
    if (kind == 0) { return vec3<f32>(0.0); }
    var to_light: vec3<f32>;
    var attenuation = 1.0;
    if (kind == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        let offset = light.position.xyz - position;
        let distance = length(offset);
        to_light = offset / max(distance, 1e-4);
        attenuation = attenuation_of(light, distance);
        if (kind == 3) { attenuation = attenuation * spot_effect(light, to_light); }
    }
    if (attenuation <= 0.0) { return vec3<f32>(0.0); }
    let color = light.color.rgb * light.kind.y;
    let ambient = light.color.rgb * light.color.w * ambient_material;
    let diffuse_light = diffuse * color * max(dot(normal, to_light), 0.0);
    let half_vector = to_light + view;
    var n_dot_h = 0.0;
    if (dot(half_vector, half_vector) > 1e-12) { n_dot_h = max(dot(normal, normalize(half_vector)), 0.0); }
    var highlight = 1.0;
    if (shininess > 0.0) { highlight = pow(n_dot_h, shininess * 128.0); }
    return attenuation * (ambient + diffuse_light + specular_material * color * highlight);
}

// ShadedVolumeStyle's lights: X3D's Phong terms on the side of the surface the viewer sees.
fn shaded_lights(normal: vec3<f32>, s: VSample, diffuse: vec3<f32>, ambient: vec3<f32>, specular: vec3<f32>, shininess: f32) -> vec3<f32> {
    var n = normal;
    if (dot(n, s.V) < 0.0) { n = -n; }
    var sum = vec3<f32>(0.0);
    for (var i = 0; i < MAX_LIGHTS; i = i + 1) {
        if (i >= i32(volume.lights_info.x)) { break; }
        if ((volume.lights_info.y & (1u << u32(i))) != 0u) { continue; }
        sum = sum + phong_light(volume.lights[i], n, s.V, s.position, diffuse, ambient, specular, shininess);
    }
    return sum;
}

// @VOLUME_STYLES@

fn unproject(ndc: vec2<f32>, z: f32) -> vec3<f32> {
    let eye = volume.uInverseProjection * vec4<f32>(ndc, z, 1.0);
    return eye.xyz / eye.w;
}

// The sample at t with its voxel read; complete() adds what the styles read besides.
fn voxel_at(t: f32) -> VSample {
    var s: VSample;
    s.tc = inside(volume_texture, tex_coord(near_local + ray_local * t));
    s.voxel = textureSampleLevel(volume_texture, volume_sampler, s.tc, 0.0);
    s.position = near_eye + ray_eye * t;
    s.V = viewer;
    s.normal = viewer;
    s.gradient = 0.0;
    s.segment = 0;
    s.surface = 0;
    return s;
}

fn complete(sample_in: VSample) -> VSample {
    var s = sample_in;
// #if VOLUME_GRADIENT
    s = gradient_of(s, volume_texture, volume_sampler);
// #endif
// #if VOLUME_SEGMENTED
    let size = vec3<i32>(textureDimensions(segments, 0));
    let cell = clamp(vec3<i32>(s.tc * vec3<f32>(size)), vec3<i32>(0), size - vec3<i32>(1));
    s.segment = i32(textureLoad(segments, cell, 0).r * 255.0 + 0.5);
// #endif
    return s;
}

fn sample_at(t: f32) -> VSample {
    return complete(voxel_at(t));
}

// One sample's colour as it is composited: fogged by its distance.
fn seen(colour: vec3<f32>, position: vec3<f32>) -> vec3<f32> {
    return ld_fogged(clamp(colour, vec3<f32>(0.0), vec3<f32>(1.0)), length(position), volume.display);
}

struct BoxOut {
    @builtin(position) clip: vec4<f32>,
}

@vertex
fn volume_vertex(@location(0) position: vec3<f32>) -> BoxOut {
    var out: BoxOut;
    out.clip = volume.uClip * volume.uModelView * vec4<f32>(position * volume.uDimensions, 1.0);
    return out;
}

// What a march found: the colour with straight alpha, and the distance along the ray at the first sample where the volume
// was half opaque (a pick's hit), -1 where it never was.
struct March {
    color: vec4<f32>,
    hit: f32,
}

// The march of the pixel at `frag`; the fragment is discarded where the ray meets no part of the volume.
fn march(frag: vec4<f32>) -> March {
    // The window's rows counted from the bottom, as gl_FragCoord counts them.
    let window = vec2<f32>(frag.x, volume.uTarget.y - frag.y);
    normal_matrix = transpose(mat3x3<f32>(volume.uInverseModelView[0].xyz, volume.uInverseModelView[1].xyz, volume.uInverseModelView[2].xyz));
    let ndc = (window - volume.uViewport.xy) / volume.uViewport.zw * 2.0 - vec2<f32>(1.0);
    // The far point is taken half way into the depth range: a projection whose far plane is very far away (or at
    // infinity) unprojects z 1 to no point.
    near_eye = unproject(ndc, -1.0);
    ray_eye = unproject(ndc, 0.0) - near_eye;
    viewer = -normalize(ray_eye);
    near_local = (volume.uInverseModelView * vec4<f32>(near_eye, 1.0)).xyz;
    ray_local = (volume.uInverseModelView * vec4<f32>(ray_eye, 0.0)).xyz;

    // The box's span along the ray.
    let tiny = vec3<f32>(1e-12);
    let safe = select(ray_local, tiny, abs(ray_local) < tiny);
    let t0 = (-0.5 * volume.uDimensions - near_local) / safe;
    let t1 = (0.5 * volume.uDimensions - near_local) / safe;
    let low = min(t0, t1);
    let high = max(t0, t1);
    let enter = max(max(max(low.x, low.y), low.z), 0.0);
    var leave = min(min(high.x, high.y), high.z);
// #if VOLUME_SCENE_DEPTH
    if (volume.uHasSceneDepth != 0u) {
        let depth = textureLoad(scene_depth, vec2<i32>(i32(frag.x), i32(frag.y)), 0);
        if (depth < 1.0) {
            let opaque = unproject(ndc, depth * 2.0 - 1.0);
            leave = min(leave, dot(opaque - near_eye, ray_eye) / dot(ray_eye, ray_eye));
        }
    }
// #endif
    if (leave <= enter) {
        discard;
    }
    let voxel_span = (tex_coord(near_local + ray_local * leave) - tex_coord(near_local + ray_local * enter)) * volume.uVoxels;
    let voxels = length(voxel_span);
    let steps = clamp(i32(ceil(voxels / volume.uStep)), 1, volume.uMaxSteps);
    let dt = (leave - enter) / f32(steps);
    let step_voxels = voxels / f32(steps);
    let jitter = pixel_jitter(floor(window));

    var acc = vec4<f32>(0.0);
    var hit = -1.0;
// #if VOLUME_MODE == 0
    for (var i = 0; i < steps; i = i + 1) {
        let t = enter + (f32(i) + jitter) * dt;
        var s = voxel_at(t);
// #if VOLUME_SKIP_CLEAR
        // A first component of 0 is transparent whatever these styles do.
        if (s.voxel.r <= 0.0) { continue; }
// #endif
        s = complete(s);
        let g = volume_style(s);
        let a = 1.0 - pow(clamp(1.0 - g.a, 0.0, 1.0), step_voxels);
        if (a <= 0.0) { continue; }
        acc = vec4<f32>(acc.rgb + (1.0 - acc.a) * a * seen(g.rgb, s.position), acc.a + (1.0 - acc.a) * a);
        if (hit < 0.0 && acc.a >= 0.5) { hit = t; }
        if (acc.a >= 0.995) { break; }
    }
// #endif
// #if VOLUME_MODE == 1
    var best = -1.0;
    if (volume.projectionType == 1) { best = 2.0; }
    var best_alpha = 1.0;
    var best_t = 0.5 * (enter + leave);
    var local_best = -1.0;
    var local_alpha = 1.0;
    var local_t = best_t;
    var rising = false;
    var peaked = false;
    var sum = 0.0;
    var sum_alpha = 0.0;
    for (var i = 0; i < steps; i = i + 1) {
        let t = enter + (f32(i) + jitter) * dt;
        let voxel = textureSampleLevel(volume_texture, volume_sampler, inside(volume_texture, tex_coord(near_local + ray_local * t)), 0.0);
        let intensity = (voxel.r + voxel.g + voxel.b) / 3.0;
        sum = sum + intensity;
        sum_alpha = sum_alpha + voxel.a;
        var better = intensity > best;
        if (volume.projectionType == 1) { better = intensity < best; }
        if (better) {
            best = intensity;
            best_alpha = voxel.a;
            best_t = t;
        }
        // LMIP: the first maximum past the threshold, once the values fall.
        if (volume.projectionType == 0 && volume.projectionThreshold > 0.0 && !peaked) {
            if (intensity > volume.projectionThreshold && intensity >= local_best) {
                rising = true;
                local_best = intensity;
                local_alpha = voxel.a;
                local_t = t;
            } else if (rising) {
                peaked = true;
            }
        }
    }
    if (volume.projectionType == 2) {
        best = sum / f32(steps);
        best_alpha = sum_alpha / f32(steps);
        best_t = 0.5 * (enter + leave);
    } else if (rising) {
        best = local_best;
        best_alpha = local_alpha;
        best_t = local_t;
    }
    acc = vec4<f32>(seen(vec3<f32>(best), near_eye + ray_eye * best_t) * best_alpha, best_alpha);
    if (best_alpha >= 0.5) { hit = best_t; }
// #endif
// #if VOLUME_MODE == 2
    var t_before = enter + jitter * dt;
    var before = value_at(volume_texture, volume_sampler, tex_coord(near_local + ray_local * t_before));
    for (var i = 1; i < steps + 1; i = i + 1) {
        let t = min(enter + (f32(i) + jitter) * dt, leave);
        let value = value_at(volume_texture, volume_sampler, tex_coord(near_local + ray_local * t));
        var nearest = 2.0;
        var which = -1;
        if (value != before) {
            for (var k = 0; k < volume.isoCount; k = k + 1) {
                let iso = volume.isoValues[k].x;
                if ((before - iso) * (value - iso) < 0.0 || value == iso) {
                    let share = (iso - before) / (value - before);
                    if (share < nearest) {
                        nearest = share;
                        which = k;
                    }
                }
            }
        }
        if (which >= 0) {
            let t_hit = mix(t_before, t, nearest);
            var s = sample_at(t_hit);
// #if VOLUME_GRADIENT_TEXTURE
            s.normal = -texture_normal(gradients, gradients_smp, s.tc);
// #endif
            if (s.gradient > volume.isoTolerance) {
                s.surface = volume.isoStyles[which].x;
                let g = volume_style(s);
                let a = clamp(g.a, 0.0, 1.0);
                acc = vec4<f32>(acc.rgb + (1.0 - acc.a) * a * seen(g.rgb, s.position), acc.a + (1.0 - acc.a) * a);
                if (hit < 0.0 && acc.a >= 0.5) { hit = t_hit; }
                if (acc.a >= 0.995) { break; }
            }
        }
        before = value;
        t_before = t;
    }
// #endif
    var colour = vec3<f32>(0.0);
    if (acc.a > 0.0) { colour = acc.rgb / acc.a; }
    if (volume.hdrOutput != 0u) { colour = ld_untoned(colour, volume.display); }
    return March(vec4<f32>(colour, acc.a), hit);
}

@fragment
fn volume_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    return march(frag).color;
}

struct PickOut {
    @location(0) id: u32,
    @location(1) depth: f32,
    @builtin(frag_depth) z: f32,
}

// A pick's draw: the volume's id and the window depth of the first sample where it is half opaque, nothing where the ray
// never reaches half (19775-1, 41.2.4.3).
@fragment
fn volume_pick_fragment(@builtin(position) frag: vec4<f32>) -> PickOut {
    let found = march(frag);
    if (found.hit < 0.0) { discard; }
    let clip = volume.uProjection * vec4<f32>(near_eye + ray_eye * found.hit, 1.0);
    let z = 0.5 * clip.z / clip.w + 0.5;
    var out: PickOut;
    out.id = volume.objectId;
    out.depth = z;
    out.z = z;
    return out;
}
