// A per-pixel value in [0, 1) whose pattern spreads evenly over a neighbourhood of pixels (Jimenez's interleaved gradient noise).
#ifndef OGLC_GRADIENT_NOISE
#define OGLC_GRADIENT_NOISE

float gradient_noise(float2 p) {
    return frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
}

#endif
