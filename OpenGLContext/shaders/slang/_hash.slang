// A word whose bits each depend on every bit of `value`, for the shaders that draw random numbers from an index.
#ifndef OGLC_HASH
#define OGLC_HASH

uint hashed(uint value) {
    value ^= value >> 16u;
    value *= 0x7feb352du;
    value ^= value >> 15u;
    value *= 0x846ca68bu;
    value ^= value >> 16u;
    return value;
}

#endif
