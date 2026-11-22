// The grid of a view (multiview/grid.py): lines in world coordinates with a colour at each end, as vrml97_line.vert and vrml97_line.frag draw
// them.  The colour is fogged by its distance from the eye, then displayed as a document's colours are (the exposure and the tone curve),
// as `displayedX3D(x3dFogged(...))` does.

struct GridBlock {
    model_view: mat4x4<f32>,
    // the projection in WebGPU's clip space
    clip: mat4x4<f32>,
    display: LayerDisplay,
}

@group(0) @binding(0) var<uniform> grid: GridBlock;

struct GridOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec3<f32>,
    @location(1) eye: vec3<f32>,
}

@vertex
fn grid_vertex(@location(0) position: vec3<f32>, @location(1) color: vec3<f32>) -> GridOutput {
    var out: GridOutput;
    let eye = grid.model_view * vec4<f32>(position, 1.0);
    out.clip = grid.clip * eye;
    out.color = color;
    out.eye = eye.xyz;
    return out;
}

@fragment
fn grid_fragment(input: GridOutput) -> @location(0) vec4<f32> {
    var color = ld_fogged(input.color, length(input.eye), grid.display);
    if (grid.display.display.w > 0.5) {
        color = clamp(ld_tone_curve(color * grid.display.display.x, grid.display), vec3<f32>(0.0), vec3<f32>(1.0));
    }
    return vec4<f32>(color, 1.0);
}
