// Particles (scenegraph/particles.py): one instanced draw for a whole system, in one of four shapes.  particle.vert and
// particle.frag are the GL shaders this follows.
//
// shape 0 is a sprite, a quad facing the camera and turned by the particle's rotation, built in eye space; 1 is a quad in the
// system's own XY plane; 2 is a line along the particle's velocity, as long as the size's height; 3 is a point, a square of
// `point_size` pixels, which WebGPU has no point size for, so it is a quad of that many pixels.  A line wider than a pixel is the
// quad's corners as a strip across it.

struct Light {
    // x: 0 off, 1 directional, 2 point, 3 spot. y: intensity. z: radius (0 for none). w: attenuation floor.
    float4 kind;
    // rgb: the colour, w: X3D's ambientIntensity
    float4 color;
    float4 position;
    float4 direction;
    // constant, linear, quadratic, range (0 for none)
    float4 attenuation;
    // beam width, cut-off angle (radians)
    float4 spot;
};

struct Particles {
    // the view for a world-space system (whose particles are in world coordinates) and the full model-view for a local-space one
    float4x4 model_view;
    float4x4 clip;
    // pixels: scale, least, most
    float4 point_size;
    // constant, linear, quadratic in eye distance
    float4 point_attenuation;
    // the rows of the texture transform for s and t
    float4 tex_row_s;
    float4 tex_row_t;
    float4 start_color;
    float4 end_color;
    // x, y: the width and height in world units, z, w: the size multiplier at birth and at death
    float4 size;
    // x, y: the viewport in pixels, z: the line width in pixels, w: fragments at or below this alpha are discarded
    float4 view;
    // x: the shape, y: the texture frames (0 for the quad's own coordinates), z: 1 with a texture, w: 1 for a soft round dot
    float4 kind;
    // a lit system: the system's frame's normals into eye space, the emissive and the specular colours, then x: the ambient intensity,
    // y: the shininess, z: 1 for a lit system, w: the lights in use
    float4x4 normal_matrix;
    float4 emissive;
    float4 specular;
    float4 material;
    // x: how many of the planes clip the system, then up to 8 ClipPlanes in eye space (a*x + b*y + c*z + d is the distance, kept where it is not negative)
    float4 clip_count;
    float4 clip_planes[8];
    // lower left, lower right, upper right, upper left of each frame, in xy
    float4 frames[64];
    Light lights[8];
};

[[vk::binding(0, 0)]] ConstantBuffer<Particles> particles;
[[vk::binding(1, 0)]] Texture2D<float4> sprite_texture;
[[vk::binding(2, 0)]] SamplerState sprite_sampler;

struct ParticleOutput {
    float4 clip : SV_Position;
    float2 corner : TEXCOORD0;
    float2 tex_coord : TEXCOORD1;
    float4 color : TEXCOORD2;
    float3 eye : TEXCOORD3;
    float3 eye_normal : TEXCOORD4;
    // the distance of the vertex from each of the clip planes, 1 for a plane the system has not got; GL interpolates them as clip distances
    float4 clip_low : TEXCOORD5;
    float4 clip_high : TEXCOORD6;
};

float clip_distance(int index, float4 position) {
    if (index < int(particles.clip_count.x + 0.5)) return dot(particles.clip_planes[index], position);
    return 1.0;
}

// Which of the four frame corners each vertex of the strip is: 0, 1, 3, 2.
uint frame_corner(uint vertex) {
    uint k = vertex % 4u;
    return k >= 2u ? 5u - k : k;
}

[shader("vertex")]
ParticleOutput particle_vertex(uint vertex : SV_VulkanVertexID,
                               float2 corner : CORNER, float4 particle : PARTICLE, float4 params : PARAMS,
                               float4 particle_color : PARTICLE_COLOR, float3 velocity : VELOCITY) {
    ParticleOutput result;
    int shape = int(particles.kind.x + 0.5);
    float life = clamp(params.y, 0.0, 1.0);
    float2 size = particles.size.xy * particle.w * lerp(particles.size.z, particles.size.w, life);
    float4 centre;
    if (shape == 1) {
        centre = mul(particles.model_view, float4(particle.xyz + float3(corner * size, 0.0), 1.0));
    } else if (shape == 2) {
        float speed = length(velocity);
        float3 along = float3(0.0);
        if (speed > 0.0) along = velocity / speed;
        centre = mul(particles.model_view, float4(particle.xyz + along * (corner.y * size.y), 1.0));
    } else {
        centre = mul(particles.model_view, float4(particle.xyz, 1.0));
        if (shape == 0) {
            float c = cos(params.x);
            float s = sin(params.x);
            float2 scaled = corner * size;
            centre = float4(centre.xy + float2(scaled.x * c - scaled.y * s, scaled.x * s + scaled.y * c), centre.zw);
        }
    }
    float4 position = mul(particles.clip, centre);
    float2 seen_corner = corner;
    if (shape == 3) {
        float away = length(centre.xyz);
        float divisor = particles.point_attenuation.x + particles.point_attenuation.y * away
                      + particles.point_attenuation.z * away * away;
        float pixels = particles.point_size.z;
        if (divisor > 0.0) pixels = particles.point_size.x / divisor;
        pixels = clamp(pixels, particles.point_size.y, particles.point_size.z);
        // A point is a square of `pixels` across its centre; the quad's corners are half a unit either side.
        position = float4(position.xy + corner * pixels * 2.0 / particles.view.xy * position.w, position.zw);
        seen_corner = float2(0.0);
    }
    float width = particles.view.z;
    if (shape == 2 && width > 1.0) {
        // Across the line as it lies on the screen, half the width each side.
        float speed = length(velocity);
        float3 along = float3(0.0, 1.0, 0.0);
        if (speed > 0.0) along = velocity / speed;
        float4x4 placed = mul(particles.clip, particles.model_view);
        float4 start = mul(placed, float4(particle.xyz - along * (0.5 * size.y), 1.0));
        float4 end = mul(placed, float4(particle.xyz + along * (0.5 * size.y), 1.0));
        float2 seen = (end.xy / end.w - start.xy / start.w) * particles.view.xy;
        float2 side = float2(1.0, 0.0);
        if (length(seen) > 0.0) side = normalize(float2(-seen.y, seen.x));
        position = float4(position.xy + side * (corner.x * width * 2.0) / particles.view.xy * position.w, position.zw);
    }
    result.clip = position;
    float4 at = float4(centre.xyz, 1.0);
    result.clip_low = float4(clip_distance(0, at), clip_distance(1, at), clip_distance(2, at), clip_distance(3, at));
    result.clip_high = float4(clip_distance(4, at), clip_distance(5, at), clip_distance(6, at), clip_distance(7, at));
    result.eye = centre.xyz;
    result.eye_normal = float3(0.0, 0.0, 1.0);
    if (shape == 1) result.eye_normal = normalize(mul(particles.normal_matrix, float4(0.0, 0.0, 1.0, 0.0)).xyz);
    result.corner = seen_corner;
    float2 st = corner + float2(0.5);
    int frame_count = int(particles.kind.y + 0.5);
    if (frame_count > 0) {
        uint frame = uint(clamp(int(params.w + 0.5), 0, frame_count - 1));
        st = particles.frames[frame * 4u + frame_corner(vertex)].xy;
    }
    result.tex_coord = float2(dot(particles.tex_row_s.xyz, float3(st, 1.0)), dot(particles.tex_row_t.xyz, float3(st, 1.0)));
    result.color = particle_color * lerp(particles.start_color, particles.end_color, life);
    return result;
}

// X3D's Phong lighting (_phong_inc.glsl): the attenuation, the spot cone and each light's ambient, diffuse and specular terms.
float x3d_attenuation(Light light, float away) {
    if (light.kind.z > 0.0 && away > light.kind.z) return 0.0;
    float3 a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * away + a.z * away * away, max(light.kind.w, 1e-4));
}

float x3d_spot_effect(Light light, float3 to_light) {
    float cos_angle = dot(-to_light, normalize(light.direction.xyz));
    float cutoff = cos(light.spot.y);
    float beam = cos(light.spot.x);
    if (cos_angle < cutoff) return 0.0;
    if (cos_angle > beam) return 1.0;
    return (cos_angle - cutoff) / (beam - cutoff);
}

float3 phong_light(Light light, float3 normal, float3 view, float3 eye, float3 diffuse,
                   float3 ambient_material, float3 specular_material, float shininess) {
    float3 to_light;
    float attenuation = 1.0;
    if (int(light.kind.x + 0.5) == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        float3 offset = light.position.xyz - eye;
        float away = length(offset);
        to_light = offset / max(away, 1e-4);
        attenuation = x3d_attenuation(light, away);
        if (int(light.kind.x + 0.5) == 3) attenuation *= x3d_spot_effect(light, to_light);
    }
    if (attenuation <= 0.0) return float3(0.0);
    float3 color = light.color.rgb * light.kind.y;
    float3 ambient = light.color.rgb * light.color.w * ambient_material;
    float3 diffuse_light = diffuse * color * max(dot(normal, to_light), 0.0);
    float3 half_vector = to_light + view;
    float n_dot_h = 0.0;
    if (dot(half_vector, half_vector) > 1e-12) n_dot_h = max(dot(normal, normalize(half_vector)), 0.0);
    float highlight = 1.0;
    if (shininess > 0.0) highlight = pow(n_dot_h, shininess * 128.0);
    return attenuation * (ambient + diffuse_light + specular_material * color * highlight);
}

[shader("fragment")]
float4 particle_fragment(ParticleOutput input, bool front : SV_IsFrontFace) : SV_Target {
    if (any(input.clip_low < float4(0.0)) || any(input.clip_high < float4(0.0))) discard;
    float4 sampled = sprite_texture.Sample(sprite_sampler, input.tex_coord);
    float4 sprite = float4(1.0);
    if (particles.kind.z > 0.5) {
        sprite = sampled;
    } else if (particles.kind.w > 0.5) {
        // length() of the corner is 0 at the centre and 0.5 at the edge midpoints; scaling by 2 puts the falloff's zero on the
        // inscribed circle, so the quad's corners are fully transparent.
        float radius = clamp(1.0 - length(input.corner) * 2.0, 0.0, 1.0);
        sprite = float4(1.0, 1.0, 1.0, radius * radius);
    }
    float4 color = sprite * input.color;
    if (particles.material.z > 0.5) {
        float3 n = normalize(input.eye_normal);
        if (!front) n = -n;
        float3 view = normalize(-input.eye);
        float3 diffuse = color.rgb;
        float3 sum = float3(0.0);
        for (int i = 0; i < 8; i++) {
            if (i >= int(particles.material.w + 0.5)) break;
            sum += phong_light(particles.lights[i], n, view, input.eye, diffuse, particles.material.x * diffuse,
                               particles.specular.rgb, particles.material.y);
        }
        color = float4(clamp(particles.emissive.rgb + sum, float3(0.0), float3(1.0)), color.a);
    }
    if (color.a <= particles.view.w) discard;
    return color;
}
