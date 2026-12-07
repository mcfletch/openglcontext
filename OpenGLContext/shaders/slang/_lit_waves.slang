// The wave field of _wave_inc.glsl: the swell that moves water's vertices and the fine ripple that tilts its normal.
//
// The swell is SWELL_COUNT waves (Gerstner waves where the style has a crest) read from the point of the sheet in its own x and z, and the
// ripple DETAIL_COUNT waves read per pixel.  The tables are scenegraph/water/spectrum.py's, which writes them below.
#ifndef OGLC_LIT_WAVES
#define OGLC_LIT_WAVES

static const float TWO_PI = 6.283185307179586;
// The most of the surface's fold the crest may use.
static const float WAVE_CREST_LIMIT = 0.95;
// A wave's height is WAVE_GAIN * amplitude * share: the heights' standard deviation is half the amplitude.
static const float WAVE_GAIN = 0.7071067811865476;
// What a seed adds to wave i's phase, in turns, is frac(seed * WAVE_SEED_MIX * (i + 1)).
static const float WAVE_SEED_MIX = 0.324717957244746;
// A swell wave is drawn whole from this many vertices a wavelength and not at all from this many (spectrum.FULL_SAMPLES, LEAST_SAMPLES).
static const float WAVE_FULL_SAMPLES = 4.0;
static const float WAVE_LEAST_SAMPLES = 2.0;
// Metres a second squared: each wave travels as water's own waves of its length do.
static const float WAVE_GRAVITY = 9.81;

// SPECTRUM TABLES BEGIN (written by python -m OpenGLContext.scenegraph.water)
static const uint SWELL_COUNT = 40u;
static const uint DETAIL_COUNT = 16u;
// The steepest slope the swell makes is gain * 2 pi / peak * SWELL_SLOPES.
static const float SWELL_SLOPES = 5.35994209;
// Each swell wave: its wavelength over the peak's, its heading in units of the spread, its share of the height and its phase.
static const float4 SWELL[40] = {
    float4(2.43501568, -0.126740962, 0.0228267984, 4.95136358),
    float4(2.37256121, 0.426667268, 0.0268324296, 2.55140035),
    float4(2.26150715, -0.0126066375, 0.0352800518, 0.15143712),
    float4(2.20350292, -0.573779899, 0.0404150801, 4.0346592),
    float4(2.14698641, 0.0599333091, 0.0459195702, 1.63469597),
    float4(2.09191946, -0.345526756, 0.0517693361, 5.51791805),
    float4(1.99400159, 0.22522851, 0.0633650448, 3.11795482),
    float4(1.94285847, -0.155459264, 0.0700191509, 0.717991586),
    float4(1.89302709, 0.456786956, 0.0768805414, 4.60121366),
    float4(1.84447382, -0.0206404789, 0.0839051599, 2.20125043),
    float4(1.7581383, -0.661727783, 0.0971391417, 6.08447251),
    float4(1.71304471, 0.0561152527, 0.104375118, 3.68450928),
    float4(1.66910771, -0.403384807, 0.111595887, 1.28454605),
    float4(1.62629763, 0.230356568, 0.118756349, 5.16776813),
    float4(1.55017443, -0.187528843, 0.131665201, 2.7678049),
    float4(1.5104148, 0.482998991, 0.138425756, 0.36784167),
    float4(1.47167495, -0.0311313316, 0.14497402, 4.25106375),
    float4(1.43392872, -0.747862589, 0.151277918, 1.85110052),
    float4(1.36680986, 0.0508636907, 0.162173876, 5.73432259),
    float4(1.33175326, -0.465520595, 0.167638933, 3.33435937),
    float4(1.2975958, 0.234981001, 0.172770087, 0.934396135),
    float4(1.26431444, -0.221160993, 0.177552886, 4.81761821),
    float4(1.20513483, 0.505400217, 0.185428264, 2.41765498),
    float4(1.17422494, -0.044097464, 0.189170936, 0.0176917533),
    float4(1.14410785, 0.843155964, 0.192540455, 3.90091383),
    float4(1.11476322, 0.0440542859, 0.195537414, 1.5009506),
    float4(1.06258375, -0.532025181, 0.200100784, 5.38417268),
    float4(1.03533009, 0.236868694, 0.202061663, 2.98420945),
    float4(1.00877544, -0.26012604, 0.203672862, 0.584246219),
    float4(0.982901879, 0.520012362, 0.204944521, 4.4674683),
    float4(0.936894534, -0.0596906824, 0.206438737, 2.06750507),
    float4(0.912864609, 0.884662543, 0.206810215, 5.95072714),
    float4(0.889451014, 0.0367605338, 0.206891101, 3.55076391),
    float4(0.866637944, -0.598497181, 0.206695779, 1.15080068),
    float4(0.826072642, 0.236154279, 0.205660199, 5.03402276),
    float4(0.80488513, -0.302777578, 0.204760214, 2.63405953),
    float4(0.784241046, 0.535284372, 0.203641328, 0.234096303),
    float4(0.764126451, -0.0774983219, 0.20231838, 4.11731838),
    float4(0.728359474, 0.921766851, 0.199390973, 1.71735515),
    float4(0.709678157, 0.0288372417, 0.197566398, 5.60057723)
};
// Each ripple wave: its wavelength over the ripple scale, its heading from the wind in radians, its share of the steepness and its phase.
static const float4 DETAIL[16] = {
    float4(1.96157731, -2.13746033, 0.476797159, 4.31069224),
    float4(1.62739661, -0.314920651, 0.459315662, 5.79395108),
    float4(1.4671258, 1.50761902, 0.449889694, 0.994024624),
    float4(1.32263894, -1.0698413, 0.440657163, 2.47728347),
    float4(1.19238156, 0.752698372, 0.4316141, 3.96054232),
    float4(1.07495232, -1.82476195, 0.422756617, 5.44380117),
    float4(0.891819942, -0.00222227891, 0.407256485, 0.643874708),
    float4(0.80399089, 1.8203174, 0.398898863, 2.12713356),
    float4(0.724811502, -0.75714293, 0.390712754, 3.6103924),
    float4(0.653429933, 1.06539674, 0.382694639, 5.09365125),
    float4(0.589078231, -1.51206358, 0.374841069, 0.293724792),
    float4(0.531064073, 0.310476093, 0.367148669, 1.77698364),
    float4(0.440590268, 2.13301577, 0.353687371, 3.26024249),
    float4(0.397199642, -0.444444558, 0.346429082, 4.74350133),
    float4(0.358082253, 1.37809512, 0.339319746, 6.22676018),
    float4(0.322817259, -1.19936521, 0.332356305, 1.42683372)
};
// SPECTRUM TABLES END

// The state of a wave is four vectors (webgpustate.wave_rows): wave0 is the amplitude, the peak's wavelength, its speed and the steepness of
// the ripple; wave1 the ripple's scale, the flow in x and z, and the time; wave2 the seed, the spread of the headings, the crest and the wind's
// heading; wave3 the metres between the mesh's vertices, which the swell is drawn to the limit of (0 draws every wave).
float wave_heading(float2 flow, float wind) {
    if (flow.x != 0.0 || flow.y != 0.0) return atan2(flow.y, flow.x);
    return wind;
}

float wave_seed_phase(float seed, uint i) {
    return TWO_PI * frac(seed * WAVE_SEED_MIX * float(i + 1u));
}

// The sums over the swell at a point of the sheet: the height, the plan's displacement toward the crests, the slope, and the bunching of the plan
// (the Jacobian of the displacement) as its xx, xz and zz terms.
struct SwellTerms {
    float height;
    float2 move;
    float2 slope;
    float3 bunch;
    // the second derivatives of the height along the sheet: xx, xz and zz
    float3 curvature;
};

SwellTerms swell_terms(float2 sheet, float4 wave0, float4 wave1, float4 wave2, float4 wave3) {
    float heading = wave_heading(wave1.yz, wave2.w);
    float peak = max(wave0.y, 1e-6);
    float gain = wave0.x * WAVE_GAIN;
    float crest = clamp(wave2.z, 0.0, WAVE_CREST_LIMIT);
    // Every wave is pulled toward its crest by the same share of its height, chosen so that the steepest slope the swell can make is `crest` of vertical.
    float steepest = gain * (TWO_PI / peak) * SWELL_SLOPES;
    float bunching = 0.0;
    if (steepest > 0.0) bunching = crest / steepest;
    SwellTerms terms = {0.0, float2(0.0), float2(0.0), float3(0.0), float3(0.0)};
    for (uint i = 0u; i < SWELL_COUNT; i++) {
        float4 wave = SWELL[i];
        float carried = 1.0;
        if (wave3.x > 0.0) carried = clamp((peak * wave.x / wave3.x - WAVE_LEAST_SAMPLES) / (WAVE_FULL_SAMPLES - WAVE_LEAST_SAMPLES), 0.0, 1.0);
        if (carried <= 0.0) continue;
        float angle = heading + wave2.y * wave.y;
        float2 direction = float2(cos(angle), sin(angle));
        float number = TWO_PI / (peak * wave.x);
        float amplitude = gain * wave.z * carried;
        float omega = number * wave0.z * sqrt(wave.x);
        float phase = number * dot(sheet, direction) - omega * wave1.w + wave.w + wave_seed_phase(wave2.x, i);
        float rising = sin(phase);
        float leaning = cos(phase);
        float slope = amplitude * number * leaning;
        terms.height = terms.height + amplitude * rising;
        terms.slope = terms.slope + slope * direction;
        terms.curvature = terms.curvature - amplitude * number * number * rising * float3(direction.x * direction.x, direction.x * direction.y, direction.y * direction.y);
        if (bunching > 0.0) {
            terms.move = terms.move + bunching * amplitude * leaning * direction;
            float bunch = bunching * amplitude * number * rising;
            terms.bunch = terms.bunch + bunch * float3(direction.x * direction.x, direction.x * direction.y, direction.y * direction.y);
        }
    }
    return terms;
}

// How pinched the surface is at a point of the sheet: 0 where the plan is stretched or level, 1 at a crest about to break.
float swell_fold(SwellTerms terms) {
    return 1.0 - ((1.0 - terms.bunch.x) * (1.0 - terms.bunch.z) - terms.bunch.y * terms.bunch.y);
}

// The unit normal of the swell at a point of the sheet: the cross product of the surface's tangents along the sheet's z and x.
float3 swell_normal(SwellTerms terms) {
    float drag_x = 1.0 - terms.bunch.x;
    float drag_z = 1.0 - terms.bunch.z;
    float across = terms.bunch.y;
    return normalize(float3(-terms.slope.y * across - drag_z * terms.slope.x,
                            drag_z * drag_x - across * across,
                            -across * terms.slope.x - terms.slope.y * drag_x));
}

struct Waved {
    float3 position;
    float3 normal;
    // how pinched the surface is here, from 0 to 1 (swell_fold)
    float fold;
};

// A model-space position displaced by the wave, the normal re-derived from the surface's tangents, and how pinched the surface is there.
Waved waved(float3 position, float3 normal, float4 wave0, float4 wave1, float4 wave2, float4 wave3) {
    Waved result = {position, normal, 0.0};
    if (wave0.y <= 0.0) return result;
    SwellTerms terms = swell_terms(position.xz, wave0, wave1, wave2, wave3);
    result.position.xz = position.xz + terms.move;
    result.position.y = position.y + terms.height;
    result.normal = swell_normal(terms);
    result.fold = swell_fold(terms);
    return result;
}

// The gusts the ripple's strength varies with: a turn from the heading and a length in multiples of the ripple scale.
static const float2 GUST_TRAINS[2] = {float2(0.4, 23.0), float2(-1.3, 37.0)};
static const float GUST_CALM = 0.1;
static const float GUST_PEAK = 1.6;
static const float GUST_DRIFT = 0.6;
// A wave fades out as its wavelength falls from this many pixels across to half as many.
static const float PIXELS_PER_WAVE = 4.0;

float wave_gust(float2 at, float heading, float when, float scale, float speed) {
    float drift = speed * GUST_DRIFT * when;
    float total = 0.0;
    for (uint i = 0u; i < 2u; i++) {
        float angle = heading + GUST_TRAINS[i].x;
        float along = at.x * cos(angle) + at.y * sin(angle) - drift;
        total = total + sin(TWO_PI * along / (scale * GUST_TRAINS[i].y));
    }
    return GUST_CALM + (GUST_PEAK - GUST_CALM) * (0.5 + 0.25 * total);
}

// The ripple's slopes at a point of the sheet and their derivatives along it: xx, xz and zz.
struct RippleTerms {
    float2 slope;
    float3 curvature;
};

// The ripple at a point of the sheet, ``footprint`` metres of surface to a pixel.  The curvature leaves out how the gusts vary the strength.
RippleTerms ripple_terms(float2 surface, float footprint, float4 wave0, float4 wave1, float4 wave2) {
    RippleTerms none = {float2(0.0), float3(0.0)};
    if (wave0.y <= 0.0 || wave0.w <= 0.0) return none;
    float2 flow = wave1.yz;
    bool flowing = flow.x != 0.0 || flow.y != 0.0;
    bool moving = (wave0.x != 0.0 && wave0.z != 0.0) || flowing;
    float when = 0.0;
    if (moving) when = wave1.w;
    float2 drift = surface - flow * when;
    float heading = wave_heading(flow, wave2.w);
    float scale = max(wave1.x, 1e-6);
    float strength = wave0.w * wave_gust(drift, heading, when, scale, wave0.z);
    RippleTerms terms = none;
    for (uint i = 0u; i < DETAIL_COUNT; i++) {
        float4 wave = DETAIL[i];
        float wavelength = scale * wave.x;
        float shown = 1.0;
        if (footprint > 0.0) {
            shown = clamp((wavelength / footprint - PIXELS_PER_WAVE * 0.5) / (PIXELS_PER_WAVE * 0.5), 0.0, 1.0);
        }
        float angle = heading + wave.y;
        float2 direction = float2(cos(angle), sin(angle));
        float number = TWO_PI / wavelength;
        float phase = number * dot(drift, direction) - sqrt(WAVE_GRAVITY * number) * when + wave.w + wave_seed_phase(wave2.x, i);
        float share = strength * wave.z * shown;
        terms.slope = terms.slope + share * cos(phase) * direction;
        terms.curvature = terms.curvature - share * number * sin(phase) * float3(direction.x * direction.x, direction.x * direction.y, direction.y * direction.y);
    }
    return terms;
}

// The ripple's slopes at a point of the sheet, ``footprint`` metres of surface to a pixel.
float2 wave_ripple(float2 surface, float footprint, float4 wave0, float4 wave1, float4 wave2) {
    return ripple_terms(surface, footprint, wave0, wave1, wave2).slope;
}

#endif
