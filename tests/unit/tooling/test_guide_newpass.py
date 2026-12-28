"""The new-pass example of the rendering guide (``docs/guide/examples/newpass_tint.py``): a pass from a Slang module of its own."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.render import slang  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from tests.helpers import guide_examples  # noqa: E402 after the skip


@pytest.fixture
def tint():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    if slang.compiler_found() is None:
        pytest.skip('slangc is not installed, and the example module is built where it runs')
    return guide_examples.load('newpass_tint')


def test_the_pass_multiplies_each_channel_by_the_tint(tint):
    picture = tint.main().astype(float)
    assert picture.shape == (4, 8, 4)
    assert picture[0, :, 0] == pytest.approx(np.linspace(0.0, 1.0, 8), abs=1e-3)
    assert picture[..., 1] == pytest.approx(0.25, abs=1e-3)
    assert picture[..., 2] == pytest.approx(0.0, abs=1e-6)
    assert picture[..., 3] == pytest.approx(1.0, abs=1e-6)
