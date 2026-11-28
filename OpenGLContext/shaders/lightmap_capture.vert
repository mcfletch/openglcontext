#version 330 core
// With LAYER_FROM_VERTEX defined the program is given the extension that lets this stage write gl_Layer;
// without it the layer goes to the geometry stage (lightmap_capture.geom).

// A radiance cube's faces drawn together: every instance of a draw is one face, the layer of an array
// texture it lands in. The face's view-projection is four texels of `views` (a row of the engine's
// row-vector matrix each, which read as the columns of the matrix a column-vector product takes).
// passes/lightmapgpu.py describes the pass.

layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec2 texCoord0;
layout(location = 3) in vec2 texCoord1;
layout(location = 4) in vec4 color;

uniform samplerBuffer views;

out vec3 vNormal;
out vec2 vTexCoord0;
out vec2 vTexCoord1;
out vec4 vColor;
#ifdef LAYER_FROM_VERTEX
#else
flat out int vLayer;
#endif

void main() {
    int base = gl_InstanceID * 4;
    mat4 viewProjection = mat4(texelFetch(views, base), texelFetch(views, base + 1),
                               texelFetch(views, base + 2), texelFetch(views, base + 3));
    gl_Position = viewProjection * vec4(position, 1.0);
#ifdef LAYER_FROM_VERTEX
    gl_Layer = gl_InstanceID;
#else
    vLayer = gl_InstanceID;
#endif
    vNormal = normal;
    vTexCoord0 = texCoord0;
    vTexCoord1 = texCoord1;
    vColor = color;
}
