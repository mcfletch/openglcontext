"""A frame that fails while it encodes a pass, or is given a stale flag, leaves the next frame the one it would have been."""

import numpy as np
import pytest

from OpenGLContext.passes.webgpupassstate import PassReads
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes
from tests.unit import webgpu_volume_scenes as volume_scenes

SIZE = (48, 48)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def failing_encode(pass_, when):
    """Replace the pass's ``encode`` with one that raises where ``when`` holds of the textures it reads, the first time it does."""
    real = pass_.recorder.encode
    state = {'raised': False}

    def encode(*arguments, **keywords):
        if not state['raised'] and when(next(each for each in arguments if isinstance(each, PassReads))):
            state['raised'] = True
            raise RuntimeError('the pass failed while encoding')
        return real(*arguments, **keywords)

    pass_.recorder.encode = encode
    return state


@pytest.mark.parametrize('children, fields, read', [
    (scenes.sphere_that_scatters, {}, 'scatter'),
    (scenes.clear_glass, {'transmission': 'full'}, 'backdrop'),
    (volume_scenes.SCENES['volume behind an opaque box'], {}, 'depth'),
])
def test_a_frame_that_fails_while_a_pass_reads_leaves_the_next_as_it_was(children, fields, read):
    with scene_context(children(), size=SIZE, api='webgpu', ibl='off', **fields) as context:
        for _ in range(3):
            before = drawn_image(context)
        state = failing_encode(context._webgpuPass, lambda reads: getattr(reads, read) is not None)
        with pytest.raises(RuntimeError, match='while encoding'):
            context.OnDraw(force=1)
        assert state['raised']
        assert np.array_equal(drawn_image(context), before)


class TestFlagsAFrameBeginsWith:
    def test_a_stale_hdr_flag_does_not_reach_the_frame(self):
        with scene_context(scenes.sphere_that_scatters(), size=SIZE, api='webgpu', ibl='off') as context:
            expected = drawn_image(context)
            context._webgpuPass._hdr = True
            assert np.array_equal(drawn_image(context), expected)
