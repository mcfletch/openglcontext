#version 330 core

// Where a driver cannot write the layer from the vertex stage: the layer the vertex stage chose, written here.

layout(triangles) in;
layout(triangle_strip, max_vertices = 3) out;

in vec3 vNormal[];
in vec2 vTexCoord0[];
in vec2 vTexCoord1[];
in vec4 vColor[];
flat in int vLayer[];

out vec3 fNormal;
out vec2 fTexCoord0;
out vec2 fTexCoord1;
out vec4 fColor;

void main() {
    for (int corner = 0; corner < 3; ++corner) {
        gl_Position = gl_in[corner].gl_Position;
        gl_Layer = vLayer[corner];
        fNormal = vNormal[corner];
        fTexCoord0 = vTexCoord0[corner];
        fTexCoord1 = vTexCoord1[corner];
        fColor = vColor[corner];
        EmitVertex();
    }
    EndPrimitive();
}
