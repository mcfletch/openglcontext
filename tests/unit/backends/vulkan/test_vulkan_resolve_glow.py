"""The bloom's bright pass written by the temporal resolve gives the picture the bloom's own draw does."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device import temporalresolve  # noqa: E402 after the skip
from OpenGLContext.passes.device.temporalresolve import HistoryResolve  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip

SIZE = (336, 320)
FRAMES = 6


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(monkeypatch, computed, bloom=True):
    """The picture of a glowing sphere after ``FRAMES`` frames, and how many of them the temporal resolve wrote the bright pass of."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    wrote = []
    resolve = HistoryResolve.resolve

    def spy(self, *args, **kwargs):
        shown = resolve(self, *args, **kwargs)
        wrote.append(self.glowed is not None)
        return shown

    with monkeypatch.context() as patch:
        patch.setattr(HistoryResolve, 'resolve', spy)
        if not computed:
            patch.setattr(temporalresolve, 'computes', lambda device: False)
        with scene_context(scenes.glowing(), size=SIZE, api='vulkan', software=True, ibl='off', bloom=bloom,
                           quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
            for _ in range(FRAMES):
                picture = drawn_image(context)
            assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float), sum(wrote)


def test_the_picture_is_the_one_the_bloom_draws(monkeypatch):
    by_draws, none = drawn(monkeypatch, False)
    by_resolve, some = drawn(monkeypatch, True)
    plain, _wrote = drawn(monkeypatch, True, bloom=False)
    assert none == 0
    assert some >= FRAMES - 1
    assert (by_resolve.sum(axis=2) > plain.sum(axis=2) + 30).sum() > 100, 'the sphere glows past its own edge'
    assert np.abs(by_resolve - by_draws).mean() < 0.3
    assert np.abs(by_resolve - by_draws).max() < 12
