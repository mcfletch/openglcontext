"""The 3x3 shadow filter of a hard shadow is written as constant loops, and the frame is the one the variable loop draws."""
import numpy as np
import pytest

from OpenGLContext.passes import pbrpass
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_lazy_shadows import _scene

UNROLLED = '#define PCF_UNROLL_3X3 1'


def _frame(monkeypatch, unrolled, lights):
    real = pbrpass.load_fragment_source

    def edited(filename, *args, **kwargs):
        text = real(filename, *args, **kwargs)
        if filename != 'pbr.frag':
            return text
        assert text.count(UNROLLED) == 1
        return text if unrolled else text.replace(UNROLLED, '#define PCF_UNROLL_3X3 0')
    monkeypatch.setattr(pbrpass, 'load_fragment_source', edited)
    with scene_context(_scene(lights), size=(160, 120), shaderFeatures='all') as context:
        for _ in range(3):
            context.OnDraw(force=1)
        return drawn_image(context).astype(int)


@pytest.mark.parametrize('lights', ['sun and spot', 'point', 'all'])
def test_the_frame_is_the_one_the_variable_loop_draws(monkeypatch, lights):
    unrolled = _frame(monkeypatch, True, lights)
    looped = _frame(monkeypatch, False, lights)
    assert np.array_equal(unrolled, looped), 'the frames differ by up to %d' % np.abs(unrolled - looped).max()


def test_the_shader_holds_the_unrolled_kernel_by_default():
    from OpenGLContext.passes.shadersource import load_fragment_source
    text = load_fragment_source('pbr.frag', 4, True)
    assert UNROLLED in text
    assert text.count('if (r == 1)') == 1


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
