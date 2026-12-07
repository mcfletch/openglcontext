// The record of each 2 x 2 pixels that light_select.slang writes and the lit surface and the sampled shadow pass read: a run of
// RECORD_WORDS words in a storage buffer, a block's record at `(row * blocks across + column) * RECORD_WORDS`.  A module includes
// _light_select.slang before this.
#ifndef OGLC_SELECT_RECORDS
#define OGLC_SELECT_RECORDS

static const uint RECORD_WORDS = 48u;
// A slot that holds no light.
static const uint NONE = 0xFFFFFFFFu;
// SELECT_TOP light indices.
static const uint AT_TOP = 0u;
// SELECT_PICKS light indices, then the share of the rest each stands for.
static const uint AT_PICKS = AT_TOP + uint(SELECT_TOP);
// The irradiance of the rest, rgb, and the eye distance of the block's surface (0 where it has none).
static const uint AT_REST = AT_PICKS + 2u * uint(SELECT_PICKS);
// The part of it that comes from sampled lights (Light.spot.z), rgb.
static const uint AT_REST_SAMPLED = AT_REST + 4u;
// The irradiance of the rest on the far side of the surface, rgb, which a translucent surface lets through, and the part of it that comes
// from sampled lights.
static const uint AT_REST_BACK = AT_REST_SAMPLED + 4u;
static const uint AT_REST_BACK_SAMPLED = AT_REST_BACK + 4u;
// The sampled shadow pass's: the indices of its two strongest lights, their weights, the index and weight of the light chosen among
// the others, the sum of every sampled light's weight and of the others', and the irradiance of all of them, rgb.
static const uint AT_SAMPLED = AT_REST_BACK_SAMPLED + 4u;

float word_float(StructuredBuffer<uint> records, uint at) {
    return asfloat(records[at]);
}

#endif
