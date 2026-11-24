// Gaussian splats (scenegraph/gaussiansplats.py): one splat per instance, a screen-space quad around its 3-sigma ellipse.  The instance's splat
// index comes from the back-to-front order the node keeps; the splat is read from two storage buffers of vec4: 3 texels a splat (the centre and
// opacity, then the covariance xx, xy, xz, yy and yz, zz in its own frame) and `harmonic_texels` texels a splat (the spherical-harmonic
// coefficients r, g, b in turn, degree 0 first).  gaussian_splat.vert and gaussian_splat.frag are the GL shaders this follows; the
// covariance is projected with the Jacobian of the perspective (or orthographic) map at the centre, the EWA approximation of Kerbl et al. 2023.

struct Splats {
    model_view: mat4x4<f32>,
    // the projection in WebGPU's clip space: x, y and w are the GL projection's
    clip: mat4x4<f32>,
    // the rotation of the model-view with its columns unit, which turns a view direction back into the splats' frame
    turn: mat4x4<f32>,
    // x, y: the view's size in pixels
    viewport: vec4<f32>,
    // x: the degree 0 to 3, y: the harmonic texels a splat has, z: 1 where the colour is written encoded to sRGB, w: 1 where bloom composites the frame
    shading: vec4<f32>,
    // the frame's display, which bloom inverts the tone curve of (layer_display.wgsl)
    display: LayerDisplay,
}

@group(0) @binding(0) var<uniform> splats: Splats;
@group(0) @binding(1) var<storage, read> geometry: array<vec4<f32>>;
@group(0) @binding(2) var<storage, read> harmonics: array<vec4<f32>>;

struct SplatOutput {
    @builtin(position) clip: vec4<f32>,
    // -1 .. 1 across the quad: 3 deviations
    @location(0) corner: vec2<f32>,
    @location(1) @interpolate(flat) color: vec4<f32>,
}

const DILATION = 0.3;
const MARGIN = 1.3;
const EXTENT = 3.0;

fn culled() -> SplatOutput {
    var out: SplatOutput;
    // beyond the far plane: clipped
    out.clip = vec4<f32>(0.0, 0.0, 2.0, 1.0);
    out.corner = vec2<f32>(2.0);
    out.color = vec4<f32>(0.0);
    return out;
}

// The colour the coefficients give along `dir` (unit, or zero for degree 0 alone), in KHR_gaussian_splatting's basis order and constants.
fn harmonic_color(splat: u32, dir: vec3<f32>) -> vec3<f32> {
    let degree = i32(splats.shading.x + 0.5);
    let count = u32(splats.shading.y + 0.5);
    var texels: array<vec4<f32>, 12>;
    let base = splat * count;
    for (var i = 0u; i < count; i = i + 1u) { texels[i] = harmonics[base + i]; }
    var c: array<vec3<f32>, 16>;
    let terms = (degree + 1) * (degree + 1);
    for (var k = 0; k < terms; k = k + 1) {
        let f = u32(3 * k);
        c[k] = vec3<f32>(texels[f / 4u][f % 4u], texels[(f + 1u) / 4u][(f + 1u) % 4u], texels[(f + 2u) / 4u][(f + 2u) % 4u]);
    }
    var color = 0.2820947917738781 * c[0];
    if (degree >= 1) {
        let x = dir.x; let y = dir.y; let z = dir.z;
        color = color + 0.4886025119029199 * (-y * c[1] + z * c[2] - x * c[3]);
        if (degree >= 2) {
            let xx = x * x; let yy = y * y; let zz = z * z;
            color = color + 1.092548430592079 * x * y * c[4]
                  - 1.092548430592079 * y * z * c[5]
                  + 0.31539156525252005 * (2.0 * zz - xx - yy) * c[6]
                  - 1.092548430592079 * x * z * c[7]
                  + 0.5462742152960395 * (xx - yy) * c[8];
            if (degree >= 3) {
                color = color + -0.5900435899266435 * y * (3.0 * xx - yy) * c[9]
                      + 2.890611442640554 * x * y * z * c[10]
                      - 0.4570457994644657 * y * (4.0 * zz - xx - yy) * c[11]
                      + 0.3731763325901154 * z * (2.0 * zz - 3.0 * xx - 3.0 * yy) * c[12]
                      - 0.4570457994644657 * x * (4.0 * zz - xx - yy) * c[13]
                      + 1.445305721320277 * z * (xx - yy) * c[14]
                      - 0.5900435899266435 * x * (xx - 3.0 * yy) * c[15];
            }
        }
    }
    return clamp(color + vec3<f32>(0.5), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn linear_to_srgb(value: vec3<f32>) -> vec3<f32> {
    let c = clamp(value, vec3<f32>(0.0), vec3<f32>(1.0));
    let low = c * 12.92;
    let high = 1.055 * pow(c, vec3<f32>(1.0 / 2.4)) - vec3<f32>(0.055);
    return select(high, low, c <= vec3<f32>(0.0031308));
}

fn splat_quad(vertex: u32, splat: u32, shaded: bool) -> SplatOutput {
    var corners = array<vec2<f32>, 4>(vec2<f32>(-1.0, -1.0), vec2<f32>(1.0, -1.0), vec2<f32>(-1.0, 1.0), vec2<f32>(1.0, 1.0));
    let centre = geometry[3u * splat];
    let upper = geometry[3u * splat + 1u];
    let lower = geometry[3u * splat + 2u];
    let opacity = centre.w;
    let eye = splats.model_view * vec4<f32>(centre.xyz, 1.0);
    var clip = splats.clip * eye;
    let perspective = splats.clip[3][3] == 0.0;
    if (opacity <= 0.0 || clip.w <= 0.0) { return culled(); }

    // The covariance in eye space: W V W^T.
    let own = mat3x3<f32>(vec3<f32>(upper.x, upper.y, upper.z), vec3<f32>(upper.y, upper.w, lower.x), vec3<f32>(upper.z, lower.x, lower.y));
    let w3 = mat3x3<f32>(splats.model_view[0].xyz, splats.model_view[1].xyz, splats.model_view[2].xyz);
    let v = w3 * own * transpose(w3);

    // The two rows of the Jacobian from eye space to pixels.
    let focal = vec2<f32>(splats.clip[0][0], splats.clip[1][1]) * splats.viewport.xy * 0.5;
    var row_x: vec3<f32>;
    var row_y: vec3<f32>;
    if (perspective) {
        let w = -eye.z;
        let limit = MARGIN / vec2<f32>(splats.clip[0][0], splats.clip[1][1]);
        let t = clamp(eye.xy / w, -limit, limit);
        row_x = vec3<f32>(focal.x / w, 0.0, focal.x * t.x / w);
        row_y = vec3<f32>(0.0, focal.y / w, focal.y * t.y / w);
    } else {
        row_x = vec3<f32>(focal.x, 0.0, 0.0);
        row_y = vec3<f32>(0.0, focal.y, 0.0);
    }
    let a = dot(row_x, v * row_x) + DILATION;
    let b = dot(row_x, v * row_y);
    let c = dot(row_y, v * row_y) + DILATION;

    // The ellipse's axes at three deviations, the major first.
    let middle = 0.5 * (a + c);
    let radius = sqrt(max(middle * middle - (a * c - b * b), 0.0));
    let major = max(middle + radius, 0.0);
    let minor = max(middle - radius, 0.0);
    var along: vec2<f32>;
    if (abs(b) <= 1e-12 * (abs(a) + abs(c))) {
        along = select(vec2<f32>(0.0, 1.0), vec2<f32>(1.0, 0.0), a >= c);
    } else {
        along = normalize(vec2<f32>(b, major - a));
    }
    let axis_major = along * EXTENT * sqrt(major);
    let axis_minor = vec2<f32>(-along.y, along.x) * EXTENT * sqrt(minor);

    // Splats whose whole quad is off screen draw nothing.
    let ndc = clip.xy / clip.w;
    let reach = (abs(axis_major) + abs(axis_minor)) / (splats.viewport.xy * 0.5);
    if (any(abs(ndc) - reach > vec2<f32>(1.0))) { return culled(); }

    let corner = corners[vertex];
    let offset = corner.x * axis_major + corner.y * axis_minor;
    clip = vec4<f32>(clip.xy + offset / (splats.viewport.xy * 0.5) * clip.w, clip.zw);
    var out: SplatOutput;
    out.clip = clip;
    out.corner = corner;
    var color = vec3<f32>(0.0);
    if (shaded) {
        // From the camera to the splat, turned back into the splats' frame by the rotation alone.
        var to_splat = vec3<f32>(0.0, 0.0, -1.0);
        if (perspective) { to_splat = eye.xyz; }
        let distance = length(to_splat);
        var dir = vec3<f32>(0.0);
        if (distance > 0.0) { dir = (splats.turn * vec4<f32>(to_splat / distance, 0.0)).xyz; }
        color = harmonic_color(splat, dir);
        if (splats.shading.z > 0.5) { color = linear_to_srgb(color); }
        if (splats.shading.w > 0.5) { color = ld_untoned(color, splats.display); }
    }
    out.color = vec4<f32>(color, opacity);
    return out;
}

@vertex
fn splat_vertex(@builtin(vertex_index) vertex: u32, @location(0) splat: u32) -> SplatOutput {
    return splat_quad(vertex, splat, true);
}

@vertex
fn splat_depth_vertex(@builtin(vertex_index) vertex: u32, @location(0) splat: u32) -> SplatOutput {
    return splat_quad(vertex, splat, false);
}

// The colour draw writes premultiplied colour for (one, one-minus-source-alpha) blending, back to front.
@fragment
fn splat_fragment(input: SplatOutput) -> @location(0) vec4<f32> {
    let r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) { discard; }
    let alpha = min(0.99, input.color.a * exp(-4.5 * r2));
    if (alpha < 1.0 / 255.0) { discard; }
    return vec4<f32>(input.color.rgb * alpha, alpha);
}

// A shadow map's draw keeps the splat's core, where its opacity reaches one half, and tests depth.
@fragment
fn splat_depth_fragment(input: SplatOutput) {
    let r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) { discard; }
    if (min(0.99, input.color.a * exp(-4.5 * r2)) < 0.5) { discard; }
}

struct SplatPick {
    @location(0) id: u32,
    @location(1) depth: f32,
}

// A pick's draw keeps the splat's core, where its opacity reaches one half, and writes the node's id (viewport.z) and the window depth of the
// fragment, which the pick's depth buffer keeps the nearest of.
@fragment
fn splat_pick_fragment(input: SplatOutput) -> SplatPick {
    let r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) { discard; }
    if (min(0.99, input.color.a * exp(-4.5 * r2)) < 0.5) { discard; }
    var out: SplatPick;
    out.id = u32(splats.viewport.z + 0.5);
    out.depth = input.clip.z;
    return out;
}
