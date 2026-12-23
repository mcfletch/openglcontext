"""Which stage a GPU lightmap capture writes its layers from, by API and version."""
import pytest

from OpenGLContext.passes import lightmapgpu
from OpenGLContext.render.capabilities import RenderCapabilities


@pytest.mark.parametrize('api, version, extensions, stage', [
    ('gl', (3, 2), [], None),
    ('gl', (3, 3), [], 'geometry'),
    ('gl', (4, 6), ['GL_ARB_shader_viewport_layer_array'], 'vertex'),
    ('gles', (3, 1), [], None),
    ('gles', (3, 2), [], 'geometry'),
])
def test_the_stage_for_a_driver(monkeypatch, api, version, extensions, stage):
    device = RenderCapabilities(api=api, version=version, glsl_version=version, extensions=frozenset(extensions), detected=True)
    monkeypatch.setattr(RenderCapabilities, 'detect', classmethod(lambda cls, *args, **named: device))
    assert lightmapgpu.layer_stage_available() == stage
