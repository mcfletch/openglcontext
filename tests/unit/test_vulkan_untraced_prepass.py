"""The depth prepass of a frame with no shadows traced (``depthPrepass``): the opaque surfaces' depth first, then each pixel lit once.

A device with no ray queries draws the frame's lit surfaces and then its G-buffer in a pass of their own.  With ``depthPrepass`` on and a
screen-space option wanting the G-buffer, the depth is written first and the lit pass writes the G-buffer as it shades.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (96, 72)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(monkeypatch, count=3, **definition):
    """The last of ``count`` frames of lit floor under 30 lamps, and how many times the frames drew a prepass."""
    prepasses = []
    kept = WebGPUPass.encode_prepass

    def encode(self, *given):
        prepasses.append(self.frame_state.traced)
        return kept(self, *given)

    monkeypatch.setattr(WebGPUPass, 'encode_prepass', encode)
    fields = dict(shadowing={'method': 'maps'}, quality={'temporalAA': 'off'}, bloom=False)
    fields = merged(fields, definition)
    with scene_context(scenes.lit_floor(scenes.lamps(30, side=10.0, radius=5.0, intensity=1.0)), size=SIZE, api='vulkan', software=True, ibl='off',
                       **fields) as context:
        for _ in range(count):
            picture = drawn_image(context).astype(float)
        assert not context.windowsystem.device.messages
    return picture, prepasses


def test_a_frame_with_the_prepass_on_and_screen_space_options_draws_one(monkeypatch):
    _picture, prepasses = drawn(monkeypatch, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'cutouts'})
    assert prepasses == [False] * 3


def test_a_frame_draws_no_prepass_where_the_definition_leaves_it_off(monkeypatch):
    _picture, prepasses = drawn(monkeypatch, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'off'})
    assert prepasses == []


def test_a_frame_with_no_screen_space_option_draws_no_prepass_for_the_g_buffer_it_would_write(monkeypatch):
    _picture, prepasses = drawn(monkeypatch, drawing={'depthPrepass': 'cutouts'})
    assert prepasses == []


def test_the_prepass_changes_the_picture_by_less_than_a_level(monkeypatch):
    ahead, _ = drawn(monkeypatch, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'cutouts'})
    inline, _ = drawn(monkeypatch, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'off'})
    assert inline.mean() > 20.0
    assert np.abs(ahead - inline).mean() < 1.0, np.abs(ahead - inline).mean()


def test_a_frame_with_screen_space_options_draws_the_prepass_where_the_definition_names_none(monkeypatch):
    _picture, prepasses = drawn(monkeypatch, occlusion={'method': 'screen'})
    assert prepasses == [False] * 3


def test_the_prepass_draws_the_picture_of_a_frame_whose_tiles_list_many_lights_without_it(monkeypatch):
    """Thirty lamps are tiled, and the lights behind each tile's surfaces are left out of its list once the depth is known."""
    ahead, prepasses = drawn(monkeypatch, count=4, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'cutouts'})
    inline, _ = drawn(monkeypatch, count=4, occlusion={'method': 'screen'}, drawing={'depthPrepass': 'off'})
    assert prepasses
    assert np.abs(ahead - inline).mean() < 1.0, np.abs(ahead - inline).mean()
