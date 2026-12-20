"""The reflections and the occlusion applied in one draw give the picture the two draws give, and the frame uses the one draw where it can."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpuscreenapply
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_screen_space_reflections_frame import SIZE, redness, room

OPTIONS = dict(screenSpaceReflections=True, ambientOcclusion='gtao', ambientOcclusionRadius=1.0)


@pytest.fixture(autouse=True)
def webgpu_is_available(built_at_once):
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def frames(count, fuse, monkeypatch, **definition):
    monkeypatch.setattr(webgpuscreenapply, 'FUSE', fuse)
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **definition) as context:
        images = [drawn_image(context).astype(int) for _ in range(count)]
        return images, webgpu_pass(context)._screen_apply


def test_one_draw_applies_both_where_the_frame_has_reflections_and_occlusion(monkeypatch):
    _, fused = frames(4, True, monkeypatch, **OPTIONS)
    _, separate = frames(4, False, monkeypatch, **OPTIONS)
    assert fused is not None
    assert separate is None


def test_the_picture_of_one_draw_is_the_picture_of_two(monkeypatch):
    one, _ = frames(6, True, monkeypatch, **OPTIONS)
    two, _ = frames(6, False, monkeypatch, **OPTIONS)
    plain, _ = frames(1, False, monkeypatch)
    assert redness(one[-1]) > redness(plain[0]) + 4
    assert np.abs(one[-1] - two[-1]).max() <= 4
    assert abs(one[-1].mean() - two[-1].mean()) < 0.5


def test_occlusion_alone_and_reflections_alone_draw_with_the_passes_of_their_own(monkeypatch):
    for options in (dict(ambientOcclusion='gtao'), dict(screenSpaceReflections=True)):
        _, held = frames(3, True, monkeypatch, **options)
        assert held is None


def test_the_option_stopping_gives_the_draw_back(monkeypatch):
    monkeypatch.setattr(webgpuscreenapply, 'FUSE', True)
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **OPTIONS) as context:
        drawn_image(context)
        assert webgpu_pass(context)._screen_apply is not None
        context.contextDefinition.ambientOcclusion = 'off'
        drawn_image(context)
        assert webgpu_pass(context)._screen_apply is None


def test_filtered_signals_of_different_sizes_are_not_fused():
    class Sized:
        def __init__(self, width, height):
            self.width, self.height = width, height

    assert webgpuscreenapply.can_fuse(Sized(8, 8), Sized(8, 8))
    assert not webgpuscreenapply.can_fuse(Sized(8, 8), Sized(16, 8))
