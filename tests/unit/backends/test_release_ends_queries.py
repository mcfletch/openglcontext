"""A context released in the middle of a query has the query ended first."""
import pytest
from OpenGL import GL

from OpenGLContext.render import api, backend


@pytest.mark.parametrize('name', ['webgpu', 'vulkan'])
def test_an_api_with_no_current_context_takes_the_call(name):
    """A release with a handle ends the queries of whichever API the context draws with."""
    assert api.for_api(name).end_queries() is None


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
