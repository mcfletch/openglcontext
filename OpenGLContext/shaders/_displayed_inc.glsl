// A colour X3D gives as it is displayed (a line, a point, an unlit or
// vertex-coloured surface, a Background), as a document is drawn: times
// `exposure` and through the frame's tone curve (_tonemap_inc.glsl), as X_ITE
// draws one. Elsewhere, and in the VRML97 pass, which leaves documentDisplay
// false, the colour is written as it is.
#include "_tonemap_inc.glsl"

// A display colour as the bloom composite turns it back into itself: the inverse of its curve and encoding.
vec3 displayedToHdr(vec3 shown) {
    vec3 y = clamp(shown, 0.0, 1.0);
    if (frameLinear()) {
        y = mix(y / 12.92, pow((y + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), y));
    }
    return untoneCurve(y);
}

vec3 displayedX3D(vec3 color) {
    vec3 shown = documentDisplay ? clamp(toneCurve(color * exposure), 0.0, 1.0) : color;
    return frameHdr != 0 ? displayedToHdr(shown) : shown;
}
