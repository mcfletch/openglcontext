"""A context released in the middle of a query has the query ended first."""
import pytest
from OpenGL import GL

from OpenGLContext.render import backend


@pytest.mark.parametrize('target', ['GL_PRIMITIVES_GENERATED', 'GL_TIME_ELAPSED', 'GL_SAMPLES_PASSED'])
def test_a_running_query_is_ended(gl_context, target):
    target = getattr(GL, target)
    query = GL.glGenQueries(1)[0]
    GL.glBeginQuery(target, query)
    backend.current().end_queries()
    current = GL.GLint()
    GL.glGetQueryiv(target, GL.GL_CURRENT_QUERY, current)
    assert not current.value
    GL.glDeleteQueries(1, [query])
