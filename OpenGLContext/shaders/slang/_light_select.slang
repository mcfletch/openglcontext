// The lights a surface point is shaded by when more of them reach it than it can afford to shade: the strongest of them, and a few chosen
// among the rest by their strength.  A module offers each light of a pixel's walk (_light_walk.slang) with its weight, the brightness it
// gives the point without the surface's material, and reads the answer back: SELECT_TOP lights that are shaded as they are, and
// SELECT_PICKS that stand for the others, each scaled by `share` to carry the weight of all of them (the estimate of the sum of the
// rest is unbiased: a light is picked with the chance of its weight in the rest's sum).  The choice is made in one walk, as the
// lights are met (weighted reservoir sampling), so the cost of a pixel is the weights of its lights and the shading of a handful.
//
// The numbers a pixel's choices are made with are hashed from the pixel, the frame's number and the light, so that they differ from pixel to
// pixel and from frame to frame, and the temporal resolve averages them.
#ifndef OGLC_LIGHT_SELECT
#define OGLC_LIGHT_SELECT

// How many lights are shaded as they are and how many stand for the rest.  A module defines them before it includes this.
#ifndef SELECT_TOP
#define SELECT_TOP 8
#endif
#ifndef SELECT_PICKS
#define SELECT_PICKS 4
#endif

// The brightest channel of a surface's reflectance at normal incidence above which it shades every light that reaches it.  A choice among the
// lights weighs them without the material and stands for the rest by a few, which estimates a dielectric well (its specular light is 4 per cent
// of the light) and a metal, whose light is all specular, by a few lights of many: the picture of a rough metal is then grain.
#ifndef SELECT_SPECULAR
#define SELECT_SPECULAR 0.15
#endif

bool selects_from(uint light_info_w, uint count) {
    uint from = light_info_w >> 24u;
    return from > 0u && count > from;
}

uint select_hash(uint v) {
    uint state = v * 747796405u + 2891336453u;
    uint word = ((state >> ((state >> 28u) + 4u)) ^ state) * 277803737u;
    return (word >> 22u) ^ word;
}

struct LightSelection {
    // The sum of the weights offered, and the least weight among the top lights, which a light must exceed to take a place there.
    float total;
    float floor;
    float top_weight[SELECT_TOP];
    uint top_index[SELECT_TOP];
    // The sum of the weights of the lights that are not among the top, and the lights picked from them.
    float rest;
    float pick_weight[SELECT_PICKS];
    uint pick_index[SELECT_PICKS];
    uint seed;
};

// The frame block's `light_info.w` holds the frame's number in its 24 low bits and, in the 8 above them, the length of a walk past which it
// is selected from (webgpulights.SELECT_FROM), 0 for never.
LightSelection begin_selection(uint2 pixel, uint light_info_w) {
    LightSelection s = {};
    s.seed = select_hash(pixel.x + select_hash(pixel.y + select_hash(light_info_w & 0xFFFFFFu)));
    return s;
}

// The chance a light's place among the picks is its weight in the sum of the rest: a number from 0 to 1 for the light and pick.
float pick_noise(uint seed, uint index, uint pick) {
    return float(select_hash(seed ^ (index * 0x9E3779B1u + pick * 0x85EBCA6Bu)) >> 8) * (1.0 / 16777216.0);
}

void offer_to_picks(inout LightSelection s, uint index, float weight) {
    s.rest += weight;
    for (uint p = 0u; p < uint(SELECT_PICKS); p++) {
        if (pick_noise(s.seed, index, p) * s.rest < weight) {
            s.pick_weight[p] = weight;
            s.pick_index[p] = index;
        }
    }
}

// Light `index` of weight `weight` is met: it takes a place among the top lights if it is stronger than the weakest of them, which is then
// offered to the picks in its place.
void offer_to_selection(inout LightSelection s, uint index, float weight) {
    if (weight <= 0.0) return;
    s.total += weight;
    if (weight > s.floor) {
        // Arrays are indexed by the loop counter alone, so that they stay in registers once the loops are unrolled.
        uint displaced_index = 0u;
        float displaced_weight = 0.0;
        bool placed = false;
        for (uint t = 0u; t < uint(SELECT_TOP); t++) {
            if (!placed && s.top_weight[t] <= s.floor) {
                displaced_weight = s.top_weight[t];
                displaced_index = s.top_index[t];
                s.top_weight[t] = weight;
                s.top_index[t] = index;
                placed = true;
            }
        }
        float floor = s.top_weight[0];
        for (uint t = 1u; t < uint(SELECT_TOP); t++) floor = min(floor, s.top_weight[t]);
        s.floor = floor;
        if (displaced_weight <= 0.0) return;
        weight = displaced_weight;
        index = displaced_index;
    }
    offer_to_picks(s, index, weight);
}

// The `slot`th light of the selection, the top lights and then the picks: its index in the view's lights and the share of the sum its
// place stands for, 1 for a top light.  A slot that holds no light has the share 0.
uint selected_light(LightSelection s, uint slot, out float share) {
    share = 0.0;
    uint found = 0u;
    for (uint t = 0u; t < uint(SELECT_TOP); t++) {
        if (slot == t) {
            found = s.top_index[t];
            if (s.top_weight[t] > 0.0) share = 1.0;
        }
    }
    for (uint p = 0u; p < uint(SELECT_PICKS); p++) {
        if (slot == uint(SELECT_TOP) + p) {
            found = s.pick_index[p];
            if (s.pick_weight[p] > 0.0) share = s.rest / (float(SELECT_PICKS) * s.pick_weight[p]);
        }
    }
    return found;
}

#endif
