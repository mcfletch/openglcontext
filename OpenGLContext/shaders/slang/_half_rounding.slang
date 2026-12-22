// A value about to be stored in a half float, rounded to one of the two half floats about it, the nearer the more often, so that the value is
// kept on average.  An accumulation that blends a frame in at a small weight (the traced filters' history, the irradiance cache) moves its
// texel by less than the half float's step, about 1/1000 of what the texel holds, once what it holds and what the frame finds are close:
// rounded to the nearest half float, the texel stays where it is.  Rounded this way it moves by the blend on average, and an accumulation
// settles on the mean of what its frames find rather than on what its first frames found.  The result is a half float already, so the store
// keeps it whatever rounding the device converts with.
//
// The number each channel is rounded by is a hash of the texel, the frame's number and the channel, the same for the same frame.

uint half_rounding_hash(uint value) {
    value = value * 747796405u + 2891336453u;
    uint word = ((value >> ((value >> 28u) + 4u)) ^ value) * 277803737u;
    return (word >> 22u) ^ word;
}

// The step of a half float at `value`: 2^-10 of the power of two at or below it, and the step of the smallest normal half below that.
float half_step(float value) {
    float exponent = clamp(floor(log2(max(abs(value), 6.103515625e-5))), -14.0, 15.0);
    return exp2(exponent - 10.0);
}

// `value` rounded for the store into a half float of the texel `texel` in the frame `frame`.  A channel that is not finite is left as it is.
float4 rounded_for_half(float4 value, uint2 texel, uint frame) {
    uint seed = half_rounding_hash(texel.x + half_rounding_hash(texel.y + half_rounding_hash(frame)));
    float4 rounded = value;
    for (int channel = 0; channel < 4; channel++) {
        seed = half_rounding_hash(seed + uint(channel));
        float u = float(seed >> 8u) * (1.0 / 16777216.0);
        float step = half_step(value[channel]);
        if (isfinite(value[channel])) rounded[channel] = floor(value[channel] / step + u) * step;
    }
    return rounded;
}
