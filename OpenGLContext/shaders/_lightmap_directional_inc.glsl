// A directional lightmap's texels decoded: ambient irradiance, the dominant light's direction and
// its irradiance (passes/lightmapcoding.py is the same arithmetic in NumPy, and its docstring
// describes the layout). The two images are one texture, the direction image beside the ambient
// one, so the pass binds a single sampler.

const float LIGHTMAP_RANGE = 8.0;

// The ambient and the directional terms at `uv` (0 to 1 across one image, as the texture
// coordinates of a lightmapped surface are). The read is held half a texel inside each image so
// the filter never mixes the two.
void lightmapDirectionalDecode(sampler2D atlas, vec2 uv, out vec3 ambient, out vec3 direction,
                               out vec3 directional) {
    float half_texel = 0.5 / float(textureSize(atlas, 0).x);
    float u = clamp(clamp(uv.x, 0.0, 1.0) * 0.5, half_texel, 0.5 - half_texel);
    vec4 first = texture(atlas, vec2(u, uv.y));
    vec4 second = texture(atlas, vec2(u + 0.5, uv.y));
    ambient = LIGHTMAP_RANGE * first.rgb * first.rgb;
    vec3 vector = (second.rgb * 255.0 - 128.0) / 127.0;
    float length_ = length(vector);
    direction = length_ > 1e-6 ? vector / length_ : vec3(0.0, 1.0, 0.0);
    vec3 share = vec3(first.a, second.a, clamp(1.0 - first.a - second.a, 0.0, 1.0));
    directional = 3.0 * LIGHTMAP_RANGE * length_ * length_ * share;
}

// The light on a surface with unit normal `n`: ambient plus the directional term cosine-weighted.
vec3 lightmapDirectionalIrradiance(sampler2D atlas, vec2 uv, vec3 n) {
    vec3 ambient, direction, directional;
    lightmapDirectionalDecode(atlas, uv, ambient, direction, directional);
    return ambient + directional * max(dot(n, direction), 0.0);
}
