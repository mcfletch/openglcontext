"""Programs that write a displayed colour are written as the HDR frame's composite turns back into it.

The bloom composite applies the frame's tone curve and, where the frame is encoded, the sRGB encoding, so a frame written
as linear HDR (bloom, temporal resolve, the G-buffer options) holds ``displayed_to_hdr`` of a colour a layer or a
background gives as displayed. Terrain, vegetation and backgrounds drawn into such a frame keep the colours they have in a
frame drawn straight to the window.
"""
import numpy as np
import pytest

from OpenGLContext.passes import tonemapping
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context

SPACES = ('srgb', 'linear_when_physical_material', 'linear')


def srgb(linear):
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(np.maximum(linear, 0), 1 / 2.4) - 0.055)


@pytest.mark.parametrize('operator', tonemapping.OPERATORS)
@pytest.mark.parametrize('space', SPACES)
def test_the_composite_turns_the_hdr_colour_back_into_the_displayed_one(operator, space):
    display = tonemapping.Display(operator=operator, color_space=space, hdr=True)
    shown = np.array([[0.05, 0.3, 0.6], [0.5, 0.5, 0.5], [0.9, 0.2, 0.1]])
    hdr = tonemapping.displayed_to_hdr(shown, display)
    composite = tonemapping.tone_map(hdr, operator)
    if tonemapping.color_space_code(space) != 0:
        composite = srgb(composite)
    assert np.allclose(composite, shown, atol=2e-3)


def test_a_display_made_by_a_frame_without_hdr_says_so():
    assert tonemapping.Display().hdr is False
    assert tonemapping.display_uniforms(tonemapping.Display(hdr=True))['frameHdr'] == 1


def background_frames(**options):
    children = [basenodes.SimpleBackground(color=(0.58, 0.70, 0.84))]
    with scene_context(children, size=(32, 32), **options) as context:
        for _ in range(3):
            image = drawn_image(context)
    return image.astype(int)


@pytest.mark.parametrize('options', [{'bloom': True}, {'quality': {'temporalAA': 'taa'}}, {'occlusion': {'method': 'screen'}}],
                         ids=['bloom', 'taa', 'occlusion'])
def test_a_background_colour_is_the_same_in_a_frame_written_as_hdr(options):
    plain = background_frames()
    hdr = background_frames(**options)
    assert np.abs(plain - hdr).max() <= 2


def meadow_frames(**options):
    from OpenGLContext.bin.cover_demo import Meadow
    meadow = Meadow(background=False)
    children = list(meadow.children)
    with scene_context(children, size=(64, 64), **options) as context:
        position, orientation = meadow.viewpoint()
        context.getViewPlatform().setPosition(position)
        context.getViewPlatform().setOrientation(orientation)
        for _ in range(4):
            meadow.update(context.getViewPlatform().position)
            image = drawn_image(context)
    return image.astype(float)


@pytest.mark.parametrize('options', [{'bloom': True}, {'quality': {'temporalAA': 'taa'}}, {'occlusion': {'method': 'screen'}}],
                         ids=['bloom', 'taa', 'occlusion'])
def test_terrain_and_vegetation_keep_their_colour_in_a_frame_written_as_hdr(options):
    plain = meadow_frames()
    hdr = meadow_frames(**options)
    assert plain.mean() > 40
    assert np.abs(plain.mean(axis=(0, 1)) - hdr.mean(axis=(0, 1))).max() < 6.0


@pytest.mark.parametrize('options', [{'quality': {'temporalAA': 'taa'}}, {'bloom': True}], ids=['taa', 'bloom'])
def test_terrain_and_vegetation_keep_their_colour_in_a_webgpu_frame_written_as_hdr(options):
    from OpenGLContext.testing.glcontext import api_unavailable  # noqa: PLC0415 kept with its use
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.bin.cover_demo import Meadow  # noqa: PLC0415 kept with its use

    def frame(**definition):
        meadow = Meadow(background=False)
        with scene_context(list(meadow.children), size=(64, 64), api='webgpu', **definition) as context:
            position, orientation = meadow.viewpoint()
            context.getViewPlatform().setPosition(position)
            context.getViewPlatform().setOrientation(orientation)
            for _ in range(4):
                meadow.update(context.getViewPlatform().position)
                image = drawn_image(context)
        return image.astype(float)

    plain = frame()
    hdr = frame(**options)
    assert plain.mean() > 30
    assert np.abs(plain.mean(axis=(0, 1)) - hdr.mean(axis=(0, 1))).max() < 6.0
