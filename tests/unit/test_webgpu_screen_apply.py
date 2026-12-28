"""The reflections, the bounce light and the occlusion applied in one draw give the picture the draws of their own give, and the frame uses the one draw where it can."""
import numpy as np
import pytest

from OpenGLContext.passes.device import screencorrections
from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.screen_space_gi_frame import room as glowing_room
from tests.helpers.screen_space_reflections_frame import SIZE, redness, room
from OpenGLContext.rendersettings import merged

pytestmark = [pytest.mark.needs_api('webgpu'), pytest.mark.usefixtures('built_at_once')]

OPTIONS = dict(reflections={'method': 'screen'}, occlusion={'method': 'screen', 'radius': 1.0})


def frames(count, fuse, monkeypatch, scene=room, **definition):
    monkeypatch.setattr(screencorrections, 'FUSE', fuse)
    with scene_context(scene(), size=(SIZE, SIZE), api='webgpu', **definition) as context:
        images = [drawn_image(context).astype(int) for _ in range(count)]
        return images, device_pass(context).screen.screen_apply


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


def test_the_bounce_light_is_applied_in_the_one_draw_too(monkeypatch):
    one, fused = frames(6, True, monkeypatch, glowing_room, **merged({'gi': {'method': 'screen'}}, OPTIONS))
    two, separate = frames(6, False, monkeypatch, glowing_room, **merged({'gi': {'method': 'screen'}}, OPTIONS))
    without, _ = frames(6, True, monkeypatch, glowing_room, **OPTIONS)
    assert fused is not None and separate is None
    assert np.abs(one[-1] - without[-1]).max() > 8
    assert np.abs(one[-1] - two[-1]).max() <= 4
    assert abs(one[-1].mean() - two[-1].mean()) < 0.5


def test_a_frame_that_applies_the_bounce_light_in_the_one_draw_has_no_targets_for_a_draw_of_its_own(monkeypatch):
    monkeypatch.setattr(screencorrections, 'FUSE', True)
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **merged({'gi': {'method': 'screen'}}, OPTIONS)) as context:
        drawn_image(context)
        assert 'corrected' not in device_pass(context).screen.bounce.debug_textures()
        context.contextDefinition.occlusion.method = 'off'
        drawn_image(context)
        assert 'corrected' in device_pass(context).screen.bounce.debug_textures()


def test_occlusion_alone_and_reflections_alone_draw_with_the_passes_of_their_own(monkeypatch):
    for options in (dict(occlusion={'method': 'screen'}), dict(reflections={'method': 'screen'})):
        _, held = frames(3, True, monkeypatch, **options)
        assert held is None


def test_the_option_stopping_gives_the_draw_back(monkeypatch):
    monkeypatch.setattr(screencorrections, 'FUSE', True)
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **OPTIONS) as context:
        drawn_image(context)
        assert 'screen_apply' in device_pass(context).report().stages
        context.contextDefinition.occlusion.method = 'off'
        drawn_image(context)
        assert 'screen_apply' not in device_pass(context).report().stages


def test_filtered_signals_of_different_sizes_are_not_fused():
    class Sized:
        def __init__(self, width, height):
            self.width, self.height = width, height

    assert screencorrections.can_fuse(Sized(8, 8), Sized(8, 8))
    assert not screencorrections.can_fuse(Sized(8, 8), Sized(16, 8))
    assert not screencorrections.can_fuse(Sized(8, 8), Sized(8, 8), Sized(8, 4))
