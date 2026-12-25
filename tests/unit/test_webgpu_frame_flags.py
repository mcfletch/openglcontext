"""What a frame sets while it encodes (HDR, a depth read) is what the frame says, whatever the frame before did."""

import numpy as np
import pytest

from OpenGLContext.passes.webgpupassstate import PassState
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (48, 48)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def failing_encode(pass_, when):
    """Replace the pass's ``encode`` with one that raises where ``when`` holds of the state it is given, the first time it does."""
    real = pass_.encode
    state = {'raised': False}

    def encode(*arguments, **keywords):
        if not state['raised'] and when(next(each for each in arguments if isinstance(each, PassState))):
            state['raised'] = True
            raise RuntimeError('the pass failed while encoding')
        return real(*arguments, **keywords)

    pass_.encode = encode
    return state


class TestAFrameThatFailsWhileScattering:
    def test_the_next_frame_is_the_one_it_would_have_been(self):
        with scene_context(scenes.sphere_that_scatters(), size=SIZE, api='webgpu', ibl='off') as context:
            before = drawn_image(context)
            pass_ = context._webgpuPass
            state = failing_encode(pass_, lambda each: each.scattering)
            with pytest.raises(RuntimeError, match='while encoding'):
                context.OnDraw(force=1)
            assert state['raised']
            assert np.array_equal(drawn_image(context), before)


class TestAFrameThatFailsReadingDepth:
    def test_the_depth_is_not_left_to_be_read(self):
        with scene_context(scenes.sphere_that_scatters(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            pass_ = context._webgpuPass
            pass_._reading_depth = object()
            context.OnDraw(force=1)
            assert pass_._reading_depth is None


class TestFlagsAFrameBeginsWith:
    @pytest.mark.parametrize('name, stale', [
        ('_hdr', True), ('_reading_depth', object()), ('_reading_atlas', object()),
        ('_reading_backdrop', object()), ('_reading_scatter', object()),
    ])
    def test_a_stale_flag_does_not_reach_the_frame(self, name, stale):
        with scene_context(scenes.sphere_that_scatters(), size=SIZE, api='webgpu', ibl='off') as context:
            expected = drawn_image(context)
            pass_ = context._webgpuPass
            setattr(pass_, name, stale)
            assert np.array_equal(drawn_image(context), expected)
