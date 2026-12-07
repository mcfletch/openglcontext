// A water surface, moved on the card.
//
// Included by every vertex shader water is drawn with -- the PBR program and
// the shadow depth program alike, so a wave casts the shadow of the shape it
// is in rather than of the plane it was meshed as. It is the same arrangement
// skinning uses, and for the same reason: the mesh is uploaded once and the
// movement is a handful of uniforms.
//
// The field is a spectrum of SWELL_COUNT waves (Gerstner waves where the style
// has a crest) taken from **the point of the sheet and the time**, which is
// what makes two sheets that meet agree along their seam. The numbers here are
// the numbers OpenGLContext.scenegraph.water.spectrum computes with -- a test
// holds the two together, because a surface that floats a boat at one height
// and draws it at another is worse than one that does neither.
//
// WAVE_STEEPNESS is the ripple that lives in the normal rather than in the
// surface: DETAIL_COUNT waves finer than any mesh a caller will pay for, which
// break the specular highlight into the glitter a still picture reads as water.

#ifndef PBR_WAVE
#define PBR_WAVE 1
#endif

#if PBR_WAVE
uniform bool waveEnabled;
uniform float waveAmplitude;      // metres: the heights' standard deviation is half of it
uniform float waveLength;         // metres between crests of the spectrum's peak
uniform float waveSpeed;          // metres a second the crests of the peak travel
uniform float waveSteepness;      // the ripple in the normal
uniform float waveRippleScale;    // metres the ripple in the normal repeats over
uniform vec2 waveFlow;            // metres a second the surface drifts
uniform float waveTime;           // seconds
uniform float waveSpread;         // radians either side of the wind the swell's headings run
uniform float waveCrest;          // 0 to 1: how far the crests are pulled toward breaking
uniform float waveSeed;           // which way this water's waves line up
uniform float waveWind;           // radians: the wind's heading where the water does not flow
uniform float waveSpacing;        // metres between the mesh's vertices, which the swell is drawn to the limit of; 0 draws every wave

const float WAVE_TWO_PI = 6.283185307179586;
// Metres a second squared: each wave travels as water's own waves of its length do.
const float WAVE_GRAVITY = 9.81;
// The most of the surface's fold the crest may use.
const float WAVE_CREST_LIMIT = 0.95;
// A wave's height is WAVE_GAIN * waveAmplitude * share: the heights' standard deviation is half the amplitude.
const float WAVE_GAIN = 0.7071067811865476;
// A swell wave is drawn whole from this many vertices a wavelength and not at all from this many (spectrum.FULL_SAMPLES, LEAST_SAMPLES).
const float WAVE_FULL_SAMPLES = 4.0;
const float WAVE_LEAST_SAMPLES = 2.0;
// What a seed adds to wave i's phase, in turns, is fract(seed * WAVE_SEED_MIX * (i + 1)).
const float WAVE_SEED_MIX = 0.324717957244746;

// SPECTRUM TABLES BEGIN (written by python -m OpenGLContext.scenegraph.water)
const int SWELL_COUNT = 40;
const int DETAIL_COUNT = 16;
// The steepest slope the swell makes is gain * 2 pi / peak * SWELL_SLOPES.
const float SWELL_SLOPES = 5.35994209;
// Each swell wave: its wavelength over the peak's, its heading in units of waveSpread, its share of the height and its phase.
const vec4 SWELL[SWELL_COUNT] = vec4[SWELL_COUNT](
    vec4(2.43501568, -0.126740962, 0.0228267984, 4.95136358),
    vec4(2.37256121, 0.426667268, 0.0268324296, 2.55140035),
    vec4(2.26150715, -0.0126066375, 0.0352800518, 0.15143712),
    vec4(2.20350292, -0.573779899, 0.0404150801, 4.0346592),
    vec4(2.14698641, 0.0599333091, 0.0459195702, 1.63469597),
    vec4(2.09191946, -0.345526756, 0.0517693361, 5.51791805),
    vec4(1.99400159, 0.22522851, 0.0633650448, 3.11795482),
    vec4(1.94285847, -0.155459264, 0.0700191509, 0.717991586),
    vec4(1.89302709, 0.456786956, 0.0768805414, 4.60121366),
    vec4(1.84447382, -0.0206404789, 0.0839051599, 2.20125043),
    vec4(1.7581383, -0.661727783, 0.0971391417, 6.08447251),
    vec4(1.71304471, 0.0561152527, 0.104375118, 3.68450928),
    vec4(1.66910771, -0.403384807, 0.111595887, 1.28454605),
    vec4(1.62629763, 0.230356568, 0.118756349, 5.16776813),
    vec4(1.55017443, -0.187528843, 0.131665201, 2.7678049),
    vec4(1.5104148, 0.482998991, 0.138425756, 0.36784167),
    vec4(1.47167495, -0.0311313316, 0.14497402, 4.25106375),
    vec4(1.43392872, -0.747862589, 0.151277918, 1.85110052),
    vec4(1.36680986, 0.0508636907, 0.162173876, 5.73432259),
    vec4(1.33175326, -0.465520595, 0.167638933, 3.33435937),
    vec4(1.2975958, 0.234981001, 0.172770087, 0.934396135),
    vec4(1.26431444, -0.221160993, 0.177552886, 4.81761821),
    vec4(1.20513483, 0.505400217, 0.185428264, 2.41765498),
    vec4(1.17422494, -0.044097464, 0.189170936, 0.0176917533),
    vec4(1.14410785, 0.843155964, 0.192540455, 3.90091383),
    vec4(1.11476322, 0.0440542859, 0.195537414, 1.5009506),
    vec4(1.06258375, -0.532025181, 0.200100784, 5.38417268),
    vec4(1.03533009, 0.236868694, 0.202061663, 2.98420945),
    vec4(1.00877544, -0.26012604, 0.203672862, 0.584246219),
    vec4(0.982901879, 0.520012362, 0.204944521, 4.4674683),
    vec4(0.936894534, -0.0596906824, 0.206438737, 2.06750507),
    vec4(0.912864609, 0.884662543, 0.206810215, 5.95072714),
    vec4(0.889451014, 0.0367605338, 0.206891101, 3.55076391),
    vec4(0.866637944, -0.598497181, 0.206695779, 1.15080068),
    vec4(0.826072642, 0.236154279, 0.205660199, 5.03402276),
    vec4(0.80488513, -0.302777578, 0.204760214, 2.63405953),
    vec4(0.784241046, 0.535284372, 0.203641328, 0.234096303),
    vec4(0.764126451, -0.0774983219, 0.20231838, 4.11731838),
    vec4(0.728359474, 0.921766851, 0.199390973, 1.71735515),
    vec4(0.709678157, 0.0288372417, 0.197566398, 5.60057723)
);
// Each ripple wave: its wavelength over waveRippleScale, its heading from the wind in radians, its share of the steepness and its phase.
const vec4 DETAIL[DETAIL_COUNT] = vec4[DETAIL_COUNT](
    vec4(1.96157731, -2.13746033, 0.476797159, 4.31069224),
    vec4(1.62739661, -0.314920651, 0.459315662, 5.79395108),
    vec4(1.4671258, 1.50761902, 0.449889694, 0.994024624),
    vec4(1.32263894, -1.0698413, 0.440657163, 2.47728347),
    vec4(1.19238156, 0.752698372, 0.4316141, 3.96054232),
    vec4(1.07495232, -1.82476195, 0.422756617, 5.44380117),
    vec4(0.891819942, -0.00222227891, 0.407256485, 0.643874708),
    vec4(0.80399089, 1.8203174, 0.398898863, 2.12713356),
    vec4(0.724811502, -0.75714293, 0.390712754, 3.6103924),
    vec4(0.653429933, 1.06539674, 0.382694639, 5.09365125),
    vec4(0.589078231, -1.51206358, 0.374841069, 0.293724792),
    vec4(0.531064073, 0.310476093, 0.367148669, 1.77698364),
    vec4(0.440590268, 2.13301577, 0.353687371, 3.26024249),
    vec4(0.397199642, -0.444444558, 0.346429082, 4.74350133),
    vec4(0.358082253, 1.37809512, 0.339319746, 6.22676018),
    vec4(0.322817259, -1.19936521, 0.332356305, 1.42683372)
);
// SPECTRUM TABLES END

float waveHeading() {
    return (waveFlow.x != 0.0 || waveFlow.y != 0.0)
        ? atan(waveFlow.y, waveFlow.x) : waveWind;
}

float waveSeedPhase(int i) {
    return WAVE_TWO_PI * fract(waveSeed * WAVE_SEED_MIX * float(i + 1));
}

// The sums over the swell at a point of the sheet: the height, the plan's
// displacement toward the crests, the slope, and the bunching of the plan
// (the Jacobian of the displacement) as its xx, xz and zz terms.
struct SwellTerms {
    float height;
    vec2 move;
    vec2 slope;
    vec3 bunch;
};

SwellTerms swellTerms(vec2 sheet) {
    float heading = waveHeading();
    float peak = max(waveLength, 1e-6);
    float gain = waveAmplitude * WAVE_GAIN;
    float crest = clamp(waveCrest, 0.0, WAVE_CREST_LIMIT);
    // Every wave is pulled toward its crest by the same share of its height, which is
    // chosen so that the steepest slope the swell can make is `crest` of vertical.
    float steepest = gain * (WAVE_TWO_PI / peak) * SWELL_SLOPES;
    float bunching = steepest > 0.0 ? crest / steepest : 0.0;
    SwellTerms terms = SwellTerms(0.0, vec2(0.0), vec2(0.0), vec3(0.0));
    for (int i = 0; i < SWELL_COUNT; ++i) {
        vec4 wave = SWELL[i];
        float angle = heading + waveSpread * wave.y;
        vec2 direction = vec2(cos(angle), sin(angle));
        float number = WAVE_TWO_PI / (peak * wave.x);
        float carried = waveSpacing > 0.0
            ? clamp((peak * wave.x / waveSpacing - WAVE_LEAST_SAMPLES) / (WAVE_FULL_SAMPLES - WAVE_LEAST_SAMPLES), 0.0, 1.0) : 1.0;
        if (carried <= 0.0) { continue; }
        float amplitude = gain * wave.z * carried;
        float omega = number * waveSpeed * sqrt(wave.x);
        float phase = number * dot(sheet, direction) - omega * waveTime + wave.w + waveSeedPhase(i);
        float rising = sin(phase);
        float leaning = cos(phase);
        float slope = amplitude * number * leaning;
        terms.height += amplitude * rising;
        terms.slope += slope * direction;
        if (bunching > 0.0) {
            terms.move += bunching * amplitude * leaning * direction;
            float bunch = bunching * amplitude * number * rising;
            terms.bunch += bunch * vec3(direction.x * direction.x, direction.x * direction.y, direction.y * direction.y);
        }
    }
    return terms;
}

// How pinched the surface is at a point of the sheet: 0 where the plan is
// stretched or level, 1 at a crest about to break.
float swellFold(SwellTerms terms) {
    return 1.0 - ((1.0 - terms.bunch.x) * (1.0 - terms.bunch.z) - terms.bunch.y * terms.bunch.y);
}

// The unit normal of the swell at a point of the sheet: the cross product of
// the surface's tangents along the sheet's z and x.
vec3 swellNormal(SwellTerms terms) {
    float dragX = 1.0 - terms.bunch.x;
    float dragZ = 1.0 - terms.bunch.z;
    float cross_ = terms.bunch.y;
    return normalize(vec3(-terms.slope.y * cross_ - dragZ * terms.slope.x,
                          dragZ * dragX - cross_ * cross_,
                          -cross_ * terms.slope.x - terms.slope.y * dragX));
}

// Displace a model-space position and re-derive its normal. Water is meshed in
// the plane its surface stands on, so the field is read from x and z and the
// displacement is in y and, for crests, in x and z -- which is why this runs
// before anything transforms the vertex, exactly as skinning does.
void applyWave(inout vec3 position, inout vec3 normal) {
    if (!waveEnabled) { return; }
    SwellTerms terms = swellTerms(position.xz);
    position.xz += terms.move;
    position.y += terms.height;
    normal = swellNormal(terms);
}

// The gusts the ripple's strength varies with: a turn from the heading and a
// length in multiples of waveRippleScale. Wind comes over water in gusts, so a
// breeze ruffles it in patches that drift.
const vec2 GUST_TRAINS[2] = vec2[2](
    vec2( 0.40, 23.0),
    vec2(-1.30, 37.0)
);
const float GUST_CALM = 0.1;    // the ripple's strength in the calmest patch...
const float GUST_PEAK = 1.6;    // ...and in the gustiest, as shares of waveSteepness
const float GUST_DRIFT = 0.6;   // how fast the gusts drift, as a share of waveSpeed

// A ripple wave fades out as its wavelength falls from this many pixels
// across to half as many: finer than that it cannot be drawn, only aliased.
const float PIXELS_PER_WAVE = 4.0;

// How strongly the wind is ruffling the water at a point, from GUST_CALM to
// GUST_PEAK.
float waveGust(vec2 point, float heading, float when) {
    float scale = max(waveRippleScale, 1e-6);
    float drift = waveSpeed * GUST_DRIFT * when;
    float total = 0.0;
    for (int i = 0; i < 2; ++i) {
        float angle = heading + GUST_TRAINS[i].x;
        float along = point.x * cos(angle) + point.y * sin(angle) - drift;
        total += sin(WAVE_TWO_PI * along / (scale * GUST_TRAINS[i].y));
    }
    return GUST_CALM + (GUST_PEAK - GUST_CALM) * (0.5 + 0.25 * total);
}

// The fine ripple, from a point of the sheet in the plane it was meshed in.
//
// Kept out of applyWave and given to the *fragment* shader: it repeats over
// the style's waveRippleScale, from a hand's breadth on a pond to metres on
// open water, and a sheet of water is meshed across a whole tile. Sampled
// at the vertices it aliases away to nothing and the surface comes out a
// flat plate; sampled per pixel it is the same ripple at any mesh density,
// which is what makes a lake read as water rather than as concrete.
//
// ``footprint`` is the metres of surface one pixel covers, which only the
// fragment stage can measure; a wave too fine for it to show is faded out,
// so far water settles into a smooth mirror rather than a grid.
vec2 waveRipple(vec2 surface, float footprint) {
    if (!waveEnabled || waveSteepness <= 0.0) { return vec2(0.0); }
    // Still water's ripple holds still; water that moves carries its ripple
    // downstream with the flow, each wave at its own speed.
    bool moving = (waveAmplitude != 0.0 && waveSpeed != 0.0)
               || waveFlow.x != 0.0 || waveFlow.y != 0.0;
    float when = moving ? waveTime : 0.0;
    vec2 drift = surface - waveFlow * when;
    float heading = waveHeading();
    float scale = max(waveRippleScale, 1e-6);
    float strength = waveSteepness * waveGust(drift, heading, when);
    vec2 slope = vec2(0.0);
    for (int i = 0; i < DETAIL_COUNT; ++i) {
        vec4 wave = DETAIL[i];
        float wavelength = scale * wave.x;
        float shown = footprint > 0.0
            ? clamp((wavelength / footprint - PIXELS_PER_WAVE * 0.5)
                    / (PIXELS_PER_WAVE * 0.5), 0.0, 1.0)
            : 1.0;
        float angle = heading + wave.y;
        vec2 direction = vec2(cos(angle), sin(angle));
        float number = WAVE_TWO_PI / wavelength;
        float phase = number * dot(drift, direction) - sqrt(WAVE_GRAVITY * number) * when
                    + wave.w + waveSeedPhase(i);
        slope += strength * wave.z * shown * cos(phase) * direction;
    }
    return slope;
}
#else
void applyWave(inout vec3 position, inout vec3 normal) {}
vec2 waveRipple(vec2 surface, float footprint) { return vec2(0.0); }
#endif
