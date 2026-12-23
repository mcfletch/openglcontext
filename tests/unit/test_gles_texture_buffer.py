"""Which entry point attaches a buffer to a buffer texture on an OpenGL ES context."""
import pytest

pytest.importorskip('OpenGL.GLES3')

from OpenGLContext.backends.gles import resources  # noqa: E402 after the skip
from OpenGLContext.render.capabilities import RenderCapabilities  # noqa: E402 after the skip
from OpenGLContext.render.device import DeviceUnavailable  # noqa: E402 after the skip


def device(version, *extensions):
    return RenderCapabilities.from_strings(version, extensions)


@pytest.mark.parametrize(('version', 'extensions', 'name'), [
    ('OpenGL ES 3.2', (), 'glTexBuffer'),
    ('OpenGL ES 3.2', ('GL_EXT_texture_buffer',), 'glTexBuffer'),
    ('OpenGL ES 3.1', ('GL_EXT_texture_buffer', 'GL_OES_texture_buffer'), 'glTexBufferEXT'),
    ('OpenGL ES 3.1', ('GL_OES_texture_buffer',), 'glTexBufferOES'),
])
def test_below_es_32_the_call_is_the_extensions_own(version, extensions, name):
    """``glTexBuffer`` is an ES 3.2 entry point, which a driver refuses on a 3.1 context."""
    assert resources.tex_buffer(device(version, *extensions)).__name__ == name


def test_a_device_without_texture_buffers_is_refused():
    with pytest.raises(DeviceUnavailable, match='ES 3.0'):
        resources.tex_buffer(device('OpenGL ES 3.0'))
