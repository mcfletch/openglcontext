// Particles (scenegraph/particles.py): one instanced draw for a whole system, in one of four shapes.  particle.vert and
// particle.frag are the GL shaders this follows.
//
// shape 0 is a sprite, a quad facing the camera and turned by the particle's rotation, built in eye space; 1 is a quad in the
// system's own XY plane; 2 is a line along the particle's velocity, as long as the size's height; 3 is a point, a square of
// `point_size` pixels, which WebGPU has no point size for, so it is a quad of that many pixels.  A line wider than a pixel is the
// quad's corners as a strip across it.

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

struct Particles {
    // the view for a world-space system (whose particles are in world coordinates) and the full model-view for a local-space one
    model_view: mat4x4<f32>,
    clip: mat4x4<f32>,
    // pixels: scale, least, most
    point_size: vec4<f32>,
    // constant, linear, quadratic in eye distance
    point_attenuation: vec4<f32>,
    // the rows of the texture transform for s and t
    tex_row_s: vec4<f32>,
    tex_row_t: vec4<f32>,
    start_color: vec4<f32>,
    end_color: vec4<f32>,
    // x, y: the width and height in world units, z, w: the size multiplier at birth and at death
    size: vec4<f32>,
    // x, y: the viewport in pixels, z: the line width in pixels, w: fragments at or below this alpha are discarded
    view: vec4<f32>,
    // x: the shape, y: the texture frames (0 for the quad's own coordinates), z: 1 with a texture, w: 1 for a soft round dot
    kind: vec4<f32>,
    // a lit system: the system's frame's normals into eye space, the emissive and the specular colours, then x: the ambient intensity,
    // y: the shininess, z: 1 for a lit system, w: the lights in use
    normal_matrix: mat4x4<f32>,
    emissive: vec4<f32>,
    specular: vec4<f32>,
    material: vec4<f32>,
    // x: how many of the planes clip the system, then up to 8 ClipPlanes in eye space (a*x + b*y + c*z + d is the distance, kept where it is not negative)
    clip_count: vec4<f32>,
    clip_planes: array<vec4<f32>, 8>,
    // lower left, lower right, upper right, upper left of each frame, in xy
    frames: array<vec4<f32>, 64>,
    lights: array<Light, 8>,
}

@group(0) @binding(0) var<uniform> particles: Particles;
@group(0) @binding(1) var sprite_texture: texture_2d<f32>;
@group(0) @binding(2) var sprite_sampler: sampler;

struct ParticleOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) corner: vec2<f32>,
    @location(1) tex_coord: vec2<f32>,
    @location(2) color: vec4<f32>,
    @location(3) eye: vec3<f32>,
    @location(4) eye_normal: vec3<f32>,
    // the distance of the vertex from each of the clip planes, 1 for a plane the system has not got; GL interpolates them as clip distances
    @location(5) clip_low: vec4<f32>,
    @location(6) clip_high: vec4<f32>,
}

fn clip_distance(index: i32, point: vec4<f32>) -> f32 {
    if (index < i32(particles.clip_count.x + 0.5)) { return dot(particles.clip_planes[index], point); }
    return 1.0;
}

// Which of the four frame corners each vertex of the strip is: 0, 1, 3, 2.
fn frame_corner(vertex: u32) -> u32 {
    let k = vertex % 4u;
    return select(k, 5u - k, k >= 2u);
}

@vertex
fn particle_vertex(@builtin(vertex_index) vertex: u32,
                   @location(0) corner: vec2<f32>, @location(1) particle: vec4<f32>, @location(2) params: vec4<f32>,
                   @location(3) particle_color: vec4<f32>, @location(4) velocity: vec3<f32>) -> ParticleOutput {
    var out: ParticleOutput;
    let shape = i32(particles.kind.x + 0.5);
    let life = clamp(params.y, 0.0, 1.0);
    let size = particles.size.xy * particle.w * mix(particles.size.z, particles.size.w, life);
    var centre: vec4<f32>;
    if (shape == 1) {
        centre = particles.model_view * vec4<f32>(particle.xyz + vec3<f32>(corner * size, 0.0), 1.0);
    } else if (shape == 2) {
        let speed = length(velocity);
        var along = vec3<f32>(0.0);
        if (speed > 0.0) { along = velocity / speed; }
        centre = particles.model_view * vec4<f32>(particle.xyz + along * (corner.y * size.y), 1.0);
    } else {
        centre = particles.model_view * vec4<f32>(particle.xyz, 1.0);
        if (shape == 0) {
            let c = cos(params.x);
            let s = sin(params.x);
            let scaled = corner * size;
            centre = vec4<f32>(centre.xy + vec2<f32>(scaled.x * c - scaled.y * s, scaled.x * s + scaled.y * c), centre.zw);
        }
    }
    var position = particles.clip * centre;
    var seen_corner = corner;
    if (shape == 3) {
        let distance = length(centre.xyz);
        let divisor = particles.point_attenuation.x + particles.point_attenuation.y * distance
                    + particles.point_attenuation.z * distance * distance;
        var pixels = particles.point_size.z;
        if (divisor > 0.0) { pixels = particles.point_size.x / divisor; }
        pixels = clamp(pixels, particles.point_size.y, particles.point_size.z);
        // A point is a square of `pixels` across its centre; the quad's corners are half a unit either side.
        position = vec4<f32>(position.xy + corner * pixels * 2.0 / particles.view.xy * position.w, position.zw);
        seen_corner = vec2<f32>(0.0);
    }
    let width = particles.view.z;
    if (shape == 2 && width > 1.0) {
        // Across the line as it lies on the screen, half the width each side.
        let speed = length(velocity);
        var along = vec3<f32>(0.0, 1.0, 0.0);
        if (speed > 0.0) { along = velocity / speed; }
        let start = particles.clip * particles.model_view * vec4<f32>(particle.xyz - along * (0.5 * size.y), 1.0);
        let end = particles.clip * particles.model_view * vec4<f32>(particle.xyz + along * (0.5 * size.y), 1.0);
        let seen = (end.xy / end.w - start.xy / start.w) * particles.view.xy;
        var side = vec2<f32>(1.0, 0.0);
        if (length(seen) > 0.0) { side = normalize(vec2<f32>(-seen.y, seen.x)); }
        position = vec4<f32>(position.xy + side * (corner.x * width * 2.0) / particles.view.xy * position.w, position.zw);
    }
    out.clip = position;
    let at = vec4<f32>(centre.xyz, 1.0);
    out.clip_low = vec4<f32>(clip_distance(0, at), clip_distance(1, at), clip_distance(2, at), clip_distance(3, at));
    out.clip_high = vec4<f32>(clip_distance(4, at), clip_distance(5, at), clip_distance(6, at), clip_distance(7, at));
    out.eye = centre.xyz;
    out.eye_normal = vec3<f32>(0.0, 0.0, 1.0);
    if (shape == 1) { out.eye_normal = normalize((particles.normal_matrix * vec4<f32>(0.0, 0.0, 1.0, 0.0)).xyz); }
    out.corner = seen_corner;
    var st = corner + vec2<f32>(0.5);
    let frame_count = i32(particles.kind.y + 0.5);
    if (frame_count > 0) {
        let frame = u32(clamp(i32(params.w + 0.5), 0, frame_count - 1));
        st = particles.frames[frame * 4u + frame_corner(vertex)].xy;
    }
    out.tex_coord = vec2<f32>(dot(particles.tex_row_s.xyz, vec3<f32>(st, 1.0)), dot(particles.tex_row_t.xyz, vec3<f32>(st, 1.0)));
    out.color = particle_color * mix(particles.start_color, particles.end_color, life);
    return out;
}

// X3D's Phong lighting (_phong_inc.glsl): the attenuation, the spot cone and each light's ambient, diffuse and specular terms.
fn x3d_attenuation(light: Light, distance: f32) -> f32 {
    if (light.kind.z > 0.0 && distance > light.kind.z) { return 0.0; }
    let a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * distance + a.z * distance * distance, max(light.kind.w, 1e-4));
}

fn x3d_spot_effect(light: Light, to_light: vec3<f32>) -> f32 {
    let cos_angle = dot(-to_light, normalize(light.direction.xyz));
    let cutoff = cos(light.spot.y);
    let beam = cos(light.spot.x);
    if (cos_angle < cutoff) { return 0.0; }
    if (cos_angle > beam) { return 1.0; }
    return (cos_angle - cutoff) / (beam - cutoff);
}

fn phong_light(light: Light, normal: vec3<f32>, view: vec3<f32>, eye: vec3<f32>, diffuse: vec3<f32>,
               ambient_material: vec3<f32>, specular_material: vec3<f32>, shininess: f32) -> vec3<f32> {
    var to_light: vec3<f32>;
    var attenuation = 1.0;
    if (i32(light.kind.x + 0.5) == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        let offset = light.position.xyz - eye;
        let dist = length(offset);
        to_light = offset / max(dist, 1e-4);
        attenuation = x3d_attenuation(light, dist);
        if (i32(light.kind.x + 0.5) == 3) { attenuation = attenuation * x3d_spot_effect(light, to_light); }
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

@fragment
fn particle_fragment(input: ParticleOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    if (any(input.clip_low < vec4<f32>(0.0)) || any(input.clip_high < vec4<f32>(0.0))) { discard; }
    let sampled = textureSample(sprite_texture, sprite_sampler, input.tex_coord);
    var sprite = vec4<f32>(1.0);
    if (particles.kind.z > 0.5) {
        sprite = sampled;
    } else if (particles.kind.w > 0.5) {
        // length() of the corner is 0 at the centre and 0.5 at the edge midpoints; scaling by 2 puts the falloff's zero on the
        // inscribed circle, so the quad's corners are fully transparent.
        let radius = clamp(1.0 - length(input.corner) * 2.0, 0.0, 1.0);
        sprite = vec4<f32>(1.0, 1.0, 1.0, radius * radius);
    }
    var color = sprite * input.color;
    if (particles.material.z > 0.5) {
        var n = normalize(input.eye_normal);
        if (!front) { n = -n; }
        let view = normalize(-input.eye);
        let diffuse = color.rgb;
        var sum = vec3<f32>(0.0);
        for (var i = 0; i < 8; i = i + 1) {
            if (i >= i32(particles.material.w + 0.5)) { break; }
            sum = sum + phong_light(particles.lights[i], n, view, input.eye, diffuse, particles.material.x * diffuse,
                                    particles.specular.rgb, particles.material.y);
        }
        color = vec4<f32>(clamp(particles.emissive.rgb + sum, vec3<f32>(0.0), vec3<f32>(1.0)), color.a);
    }
    if (color.a <= particles.view.w) { discard; }
    return color;
}
