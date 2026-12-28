// A colour that is not finite (a glint from a surface lit far past the range of a half float) is black: a NaN
// or an infinity in the scene would enter the history and the filters that read it, and stay there.
#include "_screen_constants_inc.glsl"

vec3 finiteColour(vec3 c) {
    return mix(clamp(c, 0.0, FINITE_LIMIT), vec3(0.0), bvec3(ivec3(isnan(c)) | ivec3(isinf(c))));
}
