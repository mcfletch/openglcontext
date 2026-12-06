// Falling rain (scenegraph/weather.py, passes/webgpurain.py): streaks in a box that follows the camera, placed by the drop's number and
// the clock alone, so a draw has no vertex buffer.  A drop's place in the world is fixed by its number and moves with the fall and the wind;
// it is shown where the box about the camera repeats it.  Each streak is a quad turned to face the eye along its length, lit by the frame's
// lights where it is, and added to the frame.
#include "_frame.slang"
#include "_layer_display.slang"

static const uint RAIN_LIGHTS = 8u;
// How much of a streak's light shows at the centre of its width, and the distances from the eye over which a near streak fades in.
static const float RAIN_OPACITY = 0.45;
static const float2 RAIN_NEAR = float2(0.4, 2.5);

struct Rain {
    // world space to eye space, and eye space to the device's clip space
    float4x4 model_view;
    float4x4 clip;
    // xyz: the camera in the world, w: half the side of the box of rain
    float4 camera;
    // x: the fall speed, y: the streak's length, z: the clock in seconds, w: the number of streaks
    float4 fall;
    // xy: the wind's velocity (x, z), z: the streak's width in metres, w: the least width in pixels
    float4 wind;
    // rgb: the colour of the rain, w: the share of a light that a streak scatters
    float4 colour;
    // x: the size of a pixel at a distance of one metre, in metres; yzw: the sky's light on a streak
    float4 view;
    LayerDisplay display;
    Light lights[8];
};

[[vk::binding(0, 0)]] ConstantBuffer<Rain> rain;

struct RainOutput {
    float4 clip : SV_Position;
    // the radiance lit on the streak, and how much of it shows
    float4 colour : TEXCOORD0;
    // across the streak from -1 to 1, along it from 0 at the head to 1 at the tail
    float2 across : TEXCOORD1;
};

uint rain_hash(uint value) {
    value ^= value >> 16u;
    value *= 0x7feb352du;
    value ^= value >> 15u;
    value *= 0x846ca68bu;
    value ^= value >> 16u;
    return value;
}

float rain_random(uint drop, uint which) {
    return float(rain_hash(drop * 0x9e3779b1u + which * 0x85ebca6bu + 0x1234567u) & 0xffffffu) / 16777216.0;
}

// The light a streak at `eye` scatters toward the eye: the sky's, and each light's by its distance and cone, forward scattering where the
// light is behind the streak.
float3 rain_light(float3 eye) {
    float3 total = rain.view.yzw;
    float3 seen = normalize(eye);
    for (uint i = 0u; i < RAIN_LIGHTS; i++) {
        Light light = rain.lights[i];
        if (int(light.kind.x + 0.5) == 0) continue;
        float3 l;
        float attenuation = light_attenuation(light, eye, l);
        if (attenuation <= 0.0) continue;
        float behind = saturate(dot(l, seen) * 0.5 + 0.5);
        float phase = lerp(0.25, 1.0, pow(behind, 6.0));
        total = total + light.color.rgb * light.kind.y * attenuation * phase;
    }
    return total * rain.colour.w;
}

[shader("vertex")]
RainOutput rain_vertex(uint vertex : SV_VulkanVertexID, uint drop : SV_VulkanInstanceID) {
    RainOutput result;
    float radius = rain.camera.w;
    float side = 2.0 * radius;
    float speed = 0.85 + 0.3 * rain_random(drop, 3u);
    float3 velocity = float3(rain.wind.x * 0.9, -rain.fall.x * speed, rain.wind.y * 0.9);
    float3 start = float3(rain_random(drop, 0u), rain_random(drop, 1u), rain_random(drop, 2u)) * side;
    float3 relative = start + velocity * rain.fall.z - rain.camera.xyz;
    relative = relative - side * floor(relative / side + 0.5);
    float3 head = rain.camera.xyz + relative;
    float3 tail = head - normalize(velocity) * rain.fall.y * lerp(0.7, 1.3, rain_random(drop, 4u));
    float3 edge = abs(relative) / radius;
    float fade = (1.0 - smoothstep(0.7, 1.0, edge.x)) * (1.0 - smoothstep(0.7, 1.0, edge.y)) * (1.0 - smoothstep(0.7, 1.0, edge.z));

    float3 head_eye = mul(rain.model_view, float4(head, 1.0)).xyz;
    float3 tail_eye = mul(rain.model_view, float4(tail, 1.0)).xyz;
    float3 middle = 0.5 * (head_eye + tail_eye);
    float3 along = tail_eye - head_eye;
    float3 across = cross(along, middle);
    float3 crossing = length(across) > 1e-6 ? normalize(across) : float3(1.0, 0.0, 0.0);
    // A streak is no thinner than a pixel and gives up the light of the width it lacks.
    float least = rain.wind.w * rain.view.x * max(-middle.z, 0.1);
    float width = max(rain.wind.z, least);
    bool at_tail = (vertex & 2u) != 0u;
    float sign = (vertex & 1u) != 0u ? 1.0 : -1.0;
    float3 corner = (at_tail ? tail_eye : head_eye) + crossing * (0.5 * width * sign);
    result.clip = mul(rain.clip, float4(corner, 1.0));
    float3 colour = rain_light(middle) * rain.colour.rgb;
    float near = smoothstep(RAIN_NEAR.x, RAIN_NEAR.y, length(middle));
    float variety = lerp(0.5, 1.0, rain_random(drop, 5u));
    result.colour = float4(colour, fade * near * variety * RAIN_OPACITY * rain.wind.z / width * (middle.z < -0.05 ? 1.0 : 0.0));
    result.across = float2(sign, at_tail ? 1.0 : 0.0);
    return result;
}

[shader("fragment")]
float4 rain_fragment(RainOutput input) : SV_Target {
    float edge = 1.0 - input.across.x * input.across.x;
    float taper = lerp(1.0, 0.1, input.across.y);
    float3 shown = ld_finish(input.colour.rgb, 1.0, rain.display);
    return float4(shown, input.colour.a * edge * taper);
}
