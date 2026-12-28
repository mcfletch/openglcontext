"""Which programs have a geometry stage is recorded for each context (GL)."""
import pytest

pytest.importorskip('glfw')

from OpenGLContext.passes import shaderpass
from OpenGLContext.testing.glcontext import GLUnavailable, hidden_window
from OpenGLContext.testing.plugin import unavailable

VERTEX = """#version 330 core
void main() { gl_Position = vec4(0.0, 0.0, 0.0, 1.0); }
"""
GEOMETRY = """#version 330 core
layout(points) in;
layout(points, max_vertices = 1) out;
void main() { gl_Position = gl_in[0].gl_Position; EmitVertex(); EndPrimitive(); }
"""
FRAGMENT = """#version 330 core
out vec4 colour;
void main() { colour = vec4(1.0); }
"""


def test_a_torn_down_contexts_names_are_not_read_in_the_next():
    """A new context issues the names a destroyed one had, for other programs."""
    try:
        with hidden_window():
            program = shaderpass.link_program(VERTEX, FRAGMENT, validate=False, geometry_source=GEOMETRY)
            assert shaderpass.has_geometry_stage(program)
        with hidden_window():
            assert not shaderpass.has_geometry_stage(program)
    except GLUnavailable as err:
        unavailable(err)
