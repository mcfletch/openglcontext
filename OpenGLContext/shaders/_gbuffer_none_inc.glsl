// The G-buffer attachments (OpenGLContext.passes.gbuffer) of a fragment that shows no lit surface: class 0, no light and
// no motion of its own. The program draws in the opaque phase, where they are writable, and an output that a fragment
// does not write is undefined. GBUFFER_NONE is 1 where the context has the draw buffers of the G-buffer; a target
// without the attachments drops the writes.
#ifndef GBUFFER_NONE
#define GBUFFER_NONE 0
#endif
#if GBUFFER_NONE
layout(location = 2) out vec4 gNormal;
layout(location = 3) out vec4 gSurface;
layout(location = 4) out vec4 gAmbientDiffuse;
layout(location = 5) out vec4 gAmbientSpecular;
layout(location = 6) out vec4 gSpecularWeight;
layout(location = 7) out vec4 gMotion;
#endif

void writeNoSurface() {
#if GBUFFER_NONE
    gNormal = vec4(0.0);
    gSurface = vec4(0.0);
    gAmbientDiffuse = vec4(0.0);
    gAmbientSpecular = vec4(0.0);
    gSpecularWeight = vec4(0.0);
    gMotion = vec4(0.0);
#endif
}
