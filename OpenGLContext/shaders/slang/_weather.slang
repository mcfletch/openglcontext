// What the weather does to a surface (scenegraph/weather.py, passes/webgpuweather.py): the surface wet, and standing water over
// the parts of it that face up.  A module declares the frame's two weather vectors (`Frame.weather` of _frame.slang) and calls
// `wet_surface` with them, a point of the surface in the world, its geometric normal and what the material gave.
//
// weather0: x wetness, y puddles, z rain, w the clock in seconds.   weather1: x the puddles' frequency per metre, yz the wind, w 1
// where the frame has weather.
#ifndef OGLC_WEATHER
#define OGLC_WEATHER

// Rings of the rain on a puddle: the cell each is kept in, the ring's reach as a share of its cell, and its wave in metres.
static const float2 RIPPLE_CELLS = float2(0.55, 0.9);
static const float RIPPLE_REACH = 0.3;
static const float RIPPLE_WAVELENGTH = 0.045;
static const float RIPPLE_SLOPE = 0.55;

uint weather_hash(uint value) {
    value ^= value >> 16u;
    value *= 0x7feb352du;
    value ^= value >> 15u;
    value *= 0x846ca68bu;
    value ^= value >> 16u;
    return value;
}

// Six numbers in [0, 1) for a cell of the integer lattice and a stream.
float weather_random(int2 cell, uint stream, uint which) {
    uint seed = weather_hash(uint(cell.x) * 0x9e3779b1u ^ weather_hash(uint(cell.y) * 0x85ebca6bu + stream * 0xc2b2ae35u) ^ (which * 0x27d4eb2fu));
    return float(weather_hash(seed) & 0xffffffu) / 16777216.0;
}

float weather_noise(float2 p, uint stream) {
    int2 cell = int2(floor(p));
    float2 at = frac(p);
    float2 smooth_at = at * at * (3.0 - 2.0 * at);
    float a = weather_random(cell, stream, 0u);
    float b = weather_random(cell + int2(1, 0), stream, 0u);
    float c = weather_random(cell + int2(0, 1), stream, 0u);
    float d = weather_random(cell + int2(1, 1), stream, 0u);
    return lerp(lerp(a, b, smooth_at.x), lerp(c, d, smooth_at.x), smooth_at.y);
}

// The depth field of the ground the puddles settle in: two octaves of value noise, about 0.5 on average.
float puddle_field(float2 ground, float frequency) {
    float2 p = ground * frequency;
    float2 warp = float2(weather_noise(p * 0.7 + 5.0, 3u), weather_noise(p * 0.7 + 11.0, 4u)) - 0.5;
    p = p + warp * 0.9;
    return weather_noise(p, 1u) * 0.65 + weather_noise(p * 2.3 + 17.0, 2u) * 0.35;
}

// The puddles' share of the surface, and the damp rim round them, at a point of the ground whose geometric normal is `up_facing`
// (the normal's vertical part).
void puddle_masks(float4 weather0, float4 weather1, float3 world, float up_facing, out float puddle, out float rim) {
    puddle = 0.0;
    rim = 0.0;
    float coverage = weather0.y;
    if (coverage <= 0.0) return;
    float flat_ground = smoothstep(0.8, 0.97, up_facing);
    float height = puddle_field(world.xz, weather1.x);
    float threshold = lerp(0.95, 0.3, sqrt(coverage));
    puddle = flat_ground * smoothstep(threshold, threshold + 0.05, height);
    rim = flat_ground * smoothstep(threshold - 0.12, threshold, height);
}

// The slope of the water's surface at `ground` (metres, in the world) from the rings the rain makes: x and z.
float2 ripple_slope(float2 ground, float clock, float rain) {
    float2 slope = float2(0.0);
    if (rain <= 0.0) return slope;
    for (uint layer = 0u; layer < 2u; layer++) {
        float cell_size = RIPPLE_CELLS[layer];
        float2 scaled = ground / cell_size + float2(float(layer) * 17.3, float(layer) * 9.1);
        int2 cell = int2(floor(scaled));
        float2 inside = frac(scaled) - 0.5;
        // How much of the rain a cell takes: a cell rings where its draw is under the rain.
        if (weather_random(cell, 10u + layer, 0u) > rain * 1.15) continue;
        float period = 0.7 + 0.9 * weather_random(cell, 10u + layer, 1u);
        float age = frac(clock / period + weather_random(cell, 10u + layer, 2u));
        float2 centre = (float2(weather_random(cell, 10u + layer, 3u), weather_random(cell, 10u + layer, 4u)) - 0.5) * 0.4;
        float2 offset = (inside - centre) * cell_size;
        float distance = length(offset);
        float radius = age * RIPPLE_REACH * cell_size;
        float away = distance - radius;
        float envelope = exp(-away * away / (2.0 * 0.018 * 0.018)) * pow(1.0 - age, 1.5);
        float wave = cos(away * 6.2831853 / RIPPLE_WAVELENGTH);
        if (distance > 1e-4) slope = slope + offset / distance * (wave * envelope * RIPPLE_SLOPE);
    }
    return slope;
}

struct WetSurface {
    float3 albedo;
    float roughness;
    // the surface's normal in the world, flattened to the water's where it is a puddle
    float3 normal;
    // how much water film lies over the surface, 0 to 1, and the normal the film has
    float film;
    float3 film_normal;
    float puddle;
};

// The surface `albedo`, `roughness` and `normal` (a world-space vector) of a material with `metallic` at `world`, as the weather leaves them.
// `geometric_normal` is the face's, in the world.  A `dry` surface is returned as it is.
WetSurface wet_surface(float4 weather0, float4 weather1, float3 world, float3 geometric_normal, float3 normal,
                       float3 albedo, float roughness, float metallic, bool dry) {
    WetSurface result;
    result.albedo = albedo;
    result.roughness = roughness;
    result.normal = normal;
    result.film = 0.0;
    result.film_normal = geometric_normal;
    result.puddle = 0.0;
    if (dry || weather1.w < 0.5) return result;
    float puddle;
    float rim;
    puddle_masks(weather0, weather1, world, geometric_normal.y, puddle, rim);
    float wet = max(weather0.x, max(rim, puddle));
    if (wet <= 0.0) return result;
    // Water in the pores darkens a surface and saturates it, which raising the colour to a power does; a metal has no pores.
    float darkening = wet * (1.0 - metallic);
    result.albedo = pow(max(albedo, float3(1e-4)), float3(1.0 + 0.6 * darkening)) * lerp(1.0, 0.7, puddle);
    // Standing water fills the grain, which leaves the surface no rougher than a wet one.
    float wet_roughness = 0.04 + 0.14 * roughness;
    result.roughness = lerp(roughness, min(roughness, wet_roughness), wet);
    result.roughness = lerp(result.roughness, 0.03, puddle);
    result.film = min(wet * 0.5 + puddle * 0.45, 0.95);
    float3 water = float3(0.0, 1.0, 0.0);
    if (puddle > 0.0 && weather0.z > 0.0) {
        float2 slope = ripple_slope(world.xz, weather0.w, weather0.z) * puddle;
        water = normalize(float3(-slope.x, 1.0, -slope.y));
    }
    result.normal = normalize(lerp(normal, water, puddle));
    result.film_normal = normalize(lerp(geometric_normal, water, puddle));
    result.puddle = puddle;
    return result;
}

#endif
