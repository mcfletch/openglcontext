"""The temporal and screen-space lighting options on a WebGPU context: those it does not apply are drawn as off and said so once."""
import logging

import numpy as np
import pytest

from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""

LOGGER = 'OpenGLContext.passes.webgpupass'


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def drawn(count=1, base=None, **definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=(64, 64), api='webgpu', ibl='off', base=base, **definition) as context:
        for _ in range(count):
            image = drawn_image(context)
    return image.astype(int)


def said(caplog, text):
    return len([record for record in caplog.records if text in record.getMessage()])


class TestDynamicResolution:
    def test_the_frame_is_drawn_at_the_render_scale_and_the_log_says_so_once(self, caplog):
        with caplog.at_level(logging.INFO, logger=LOGGER):
            moving = drawn(4, temporalAA='taau', renderScale=0.667, dynamicResolution=True)
        steady = drawn(4, temporalAA='taau', renderScale=0.667)
        assert np.array_equal(moving, steady)
        assert said(caplog, 'dynamicResolution is off') == 1

    def test_it_says_nothing_where_the_frame_is_not_upscaled(self, caplog):
        with caplog.at_level(logging.INFO, logger=LOGGER):
            drawn(2, temporalAA='taa', dynamicResolution=True)
        assert said(caplog, 'dynamicResolution is off') == 0


class TestTemporalAAWhereItCannotRun:
    def test_a_device_that_cannot_read_depth_texels_draws_as_off_and_says_so_once(self, caplog):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(64, 64), api='webgpu', ibl='off', temporalAA='taa') as context:
            context.windowsystem.liveDevice().depth_texel_reads = False
            with caplog.at_level(logging.INFO, logger=LOGGER):
                images = [drawn_image(context).astype(int) for _ in range(3)]
        plain = drawn(1)
        for image in images:
            assert np.array_equal(image, plain)
        assert said(caplog, 'temporalAA is off: the device cannot read a depth texture texel by texel') == 1

    def test_a_window_of_several_views_draws_as_off_and_says_so_once(self, caplog):
        with caplog.at_level(logging.INFO, logger=LOGGER):
            with scene_context(scenes.views_of_a_lit_scene(), size=(128, 128), api='webgpu', ibl='off',
                               base=scenes.quad_views_context(), temporalAA='taa') as context:
                images = [drawn_image(context).astype(int) for _ in range(3)]
            with scene_context(scenes.views_of_a_lit_scene(), size=(128, 128), api='webgpu', ibl='off',
                               base=scenes.quad_views_context()) as context:
                plain = [drawn_image(context).astype(int) for _ in range(3)]
        for image, expected in zip(images, plain):
            assert np.array_equal(image, expected)
        assert said(caplog, 'a window of several views') == 1

    def test_a_pointer_event_is_drawn_as_off_and_says_so_once(self, caplog):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(64, 64), api='webgpu', ibl='off', temporalAA='taa') as context:
            context.addEventHandler('mousebutton', button=0, state=1, function=lambda event: None)
            with caplog.at_level(logging.INFO, logger=LOGGER):
                for _ in range(3):
                    event = MouseButtonEvent()
                    event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (32, 32)
                    context.addPickEvent(event)
                    image = drawn_image(context).astype(int)
                    context.flushPendingPicks()
                    assert np.array_equal(image, drawn(1))
        assert said(caplog, 'pointer events') == 1


class TestScreenSpaceOptionsWhereTheyCannotRun:
    @pytest.mark.parametrize('option, value', [('ambientOcclusion', 'gtao'), ('screenSpaceReflections', True)])
    def test_a_window_of_several_views_draws_as_off_and_says_so_once(self, option, value, caplog):
        with caplog.at_level(logging.INFO, logger=LOGGER):
            with scene_context(scenes.views_of_a_lit_scene(), size=(128, 128), api='webgpu', ibl='off',
                               base=scenes.quad_views_context(), **{option: value}) as context:
                images = [drawn_image(context).astype(int) for _ in range(3)]
            with scene_context(scenes.views_of_a_lit_scene(), size=(128, 128), api='webgpu', ibl='off',
                               base=scenes.quad_views_context()) as context:
                plain = [drawn_image(context).astype(int) for _ in range(3)]
        for image, expected in zip(images, plain):
            assert np.array_equal(image, expected)
        assert said(caplog, 'ambientOcclusion and screenSpaceReflections correct a window of one view') == 1

    def test_a_pointer_event_does_not_stop_them(self):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(64, 64), api='webgpu', ibl='off', ambientOcclusion='gtao') as context:
            context.addEventHandler('mousebutton', button=0, state=1, function=lambda event: None)
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (32, 32)
            context.addPickEvent(event)
            drawn_image(context)
            context.flushPendingPicks()
            assert webgpu_pass(context).gbuffer_textures is not None
