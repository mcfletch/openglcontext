"""A GL or GLES context that cannot render to RGBA16F draws the options that need it as off, and says so once.

Bloom, the temporal resolve and the screen-space passes draw the scene into a linear RGBA16F target
(``float_render_target``: ``GL_EXT_color_buffer_float`` on an ES 3.0 or 3.1 context). The capability is
faked off here; the context itself can render to the target.
"""
import logging

import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import renderpass
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""

OPTIONS = [
    pytest.param({'bloom': True}, id='bloom'),
    pytest.param({'quality': {'temporalAA': 'taa'}}, id='temporalAA'),
    pytest.param({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, id='taau'),
    pytest.param({'occlusion': {'method': 'screen'}}, id='ambientOcclusion'),
    pytest.param({'reflections': {'method': 'screen'}}, id='screenSpaceReflections'),
]


@pytest.fixture(params=['gl', 'gles'])
def api(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    return request.param


@pytest.fixture
def no_float_targets(monkeypatch):
    real = RenderCapabilities.has
    monkeypatch.setattr(RenderCapabilities, 'has',
                        lambda self, feature: False if feature == 'float_render_target' else real(self, feature))


def drawn(api, frames, **definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=(64, 64), api=api, **definition) as context:
        for _ in range(frames):
            image = drawn_image(context).astype(int)
        # the pass lets go of its targets when the context ends
        return image, renderpass.current_pass()._bloom_pass is not None  # noqa: SLF001 the HDR target is made by the first frame that goes through it


@pytest.mark.parametrize('option', OPTIONS)
class TestWhereTheContextCannotRenderToFloatTargets:
    def test_the_frame_is_drawn_as_it_is_with_the_option_off(self, api, option, no_float_targets):
        image, through_the_target = drawn(api, 3, **option)
        plain, _ = drawn(api, 3)
        assert np.array_equal(image, plain)
        assert image[32, 32].min() > 200
        assert not through_the_target

    def test_the_log_says_once_that_the_options_are_off(self, api, option, no_float_targets, caplog):
        with caplog.at_level(logging.INFO):
            drawn(api, 4, **option)
        assert len([r for r in caplog.records if 'RGBA16F' in r.getMessage()]) == 1

    def test_a_frame_that_asks_for_the_next_one_does_not_while_it_is_not_resolved(self, api, option, no_float_targets):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(64, 64), api=api, **option) as context:
            for _ in range(3):
                drawn_image(context)
            assert context.framesToConverge() == 0


def test_a_context_that_can_render_to_them_draws_the_option(api):
    image, through_the_target = drawn(api, 2, quality={'temporalAA': 'taa'})
    assert through_the_target
    assert image[32, 32].min() > 200


def test_an_option_that_is_off_says_nothing_where_the_context_cannot_render_to_them(api, no_float_targets, caplog):
    with caplog.at_level(logging.INFO):
        drawn(api, 2)
    assert not [r for r in caplog.records if 'RGBA16F' in r.getMessage()]


@pytest.mark.parametrize('limit', ['max_draw_buffers', 'max_color_attachments'])
@pytest.mark.parametrize('option', [{'occlusion': {'method': 'screen'}}, {'reflections': {'method': 'screen'}}],
                         ids=['ambientOcclusion', 'screenSpaceReflections'])
def test_a_context_with_fewer_attachments_than_the_g_buffer_draws_without_the_screen_space_options(api, option, limit, monkeypatch, caplog):
    """An ES 3.0 context guarantees 4 of each; the G-buffer is drawn to 8."""
    real = RenderCapabilities.limit
    monkeypatch.setattr(RenderCapabilities, 'limit',
                        lambda self, name, default=0: 4 if name == limit else real(self, name, default))
    with caplog.at_level(logging.INFO):
        image, through_the_target = drawn(api, 3, **option)
    plain, _ = drawn(api, 3)
    assert np.array_equal(image, plain)
    assert not through_the_target
    assert len([r for r in caplog.records if 'colour attachments' in r.getMessage()]) == 1
