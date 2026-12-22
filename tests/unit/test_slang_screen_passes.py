"""The screen-space passes and the presenter, built from their Slang modules, draw the same on WebGPU and on Vulkan.

Each scene is drawn with the option on, on the CPU rasteriser of each API, and the pictures are compared channel by channel.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import api_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.windowsystem import webgpupresent  # noqa: E402 after the skip
from tests.unit import test_ambient_occlusion_frame as occlusion  # noqa: E402 after the skip
from tests.unit import test_screen_space_gi_frame as bounce  # noqa: E402 after the skip
from tests.unit import test_screen_space_reflections_frame as reflections  # noqa: E402 after the skip
from tests.unit.test_slang_modules import device_of  # noqa: E402 after the skip
from tests.unit.test_webgpu_present import FakeSurface  # noqa: E402 after the skip

APIS = ('webgpu', 'vulkan')

#: The scene, the frames drawn of it, and the options.
CASES = {
    'ambient occlusion': (occlusion.room, 2, {'ambientOcclusion': 'gtao', 'ambientOcclusionRadius': 1.0}),
    'reflections': (reflections.room, 5, {'screenSpaceReflections': True}),
    'reflections and occlusion applied in one draw': (
        reflections.room, 5, {'screenSpaceReflections': True, 'ambientOcclusion': 'gtao', 'ambientOcclusionRadius': 1.0}),
    'bounce light, reflections and occlusion upscaled': (
        bounce.room, 8, {'screenSpaceGI': True, 'screenSpaceReflections': True, 'ambientOcclusion': 'gtao',
                         'temporalAA': 'taau', 'renderScale': 0.5}),
    'temporal anti-aliasing': (occlusion.room, 8, {'temporalAA': 'taa'}),
}


@pytest.fixture(autouse=True)
def both_apis_are_available(monkeypatch, built_at_once):
    for api in APIS:
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')


def pictured(api, room, count, definition):
    with scene_context(room(), size=(96, 96), api=api, software=True, **definition) as context:
        for _ in range(count):
            image = drawn_image(context)
    return image.astype(int)


@pytest.mark.parametrize('name', sorted(CASES))
def test_a_frame_with_the_option_is_the_same_on_each_api(name):
    webgpu, vulkan = (pictured(api, *CASES[name]) for api in APIS)
    assert webgpu.any()
    assert np.abs(webgpu - vulkan).max() <= 2


@pytest.mark.parametrize('format', [TextureFormat.RGBA8_UNORM, TextureFormat.BGRA8_UNORM, TextureFormat.RGBA8_SRGB],
                         ids=lambda format: format.value)
@pytest.mark.parametrize('api', APIS)
def test_a_frame_presented_to_a_surface_holds_the_frames_display_values(api, format):
    device = device_of(api)
    try:
        surface = FakeSurface(device, formats=(format,))
        presenter = webgpupresent.Presenter(device, surface)
        presenter.configure((16, 8))
        frame = device.create_texture(16, 8, TextureFormat.RGBA8_UNORM,
                                      TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        texels = np.full((8, 16, 4), 255, np.uint8)
        texels[..., 0] = np.arange(16)[None, :] * 16
        texels[..., 1] = np.arange(8)[:, None] * 32
        texels[..., 2] = 3
        frame.write(texels)
        assert presenter.present(frame)
        shown = device.read_texture(surface.texture).astype(int)
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    if format is TextureFormat.BGRA8_UNORM:
        shown = shown[..., [2, 1, 0, 3]]
    assert np.abs(shown - texels.astype(int)).max() <= 1
    assert not messages


def test_a_pass_writes_its_blocks_to_buffers_in_turn_a_frame_at_a_time():
    """The runs of one frame write one buffer, and the next frame the next, which a frame still running does not read."""
    from OpenGLContext.passes import webgpureflections
    from OpenGLContext.passes.webgpuscreenpass import COLOUR, SAMPLED, ScreenPass

    device = device_of('vulkan')
    try:
        rgba = TextureFormat.RGBA16_FLOAT
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
        size = webgpureflections.BLOCK_BYTES
        screen = ScreenPass(device, 'ssr_resolve', 'resolve_fragment', (rgba,), (COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), size, filter='linear')
        colours = [device.create_texture(8, 8, rgba, usage) for _ in range(5)]
        output = device.create_texture(8, 8, rgba, usage)
        blocks = [bytes([number]) * size for number in (7, 9, 11)]
        for each in blocks[:2]:
            frame = device.begin_frame()
            screen.run(frame, (output,), each, colours)
            device.submit(frame)
        frame = device.begin_frame()
        screen.run(frame, (output,), bytes(size), colours)
        screen.run(frame, (output,), blocks[2], colours)
        device.submit(frame)
        device.timeline.wait_all()
        held = [buffer.read(size) for buffer, _group in screen._blocks]
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    assert sorted(held) == sorted(blocks)
    assert not messages


def test_the_screen_space_passes_of_a_device_share_one_pyramid_of_each_frames_depth():
    from OpenGLContext.passes import webgpureflections

    device = device_of('vulkan')
    try:
        depth = device.create_texture(32, 32, TextureFormat.DEPTH24, TextureUsage.RENDER | TextureUsage.SAMPLED)
        pair = webgpureflections.hiz_of(device)
        assert webgpureflections.hiz_of(device) is pair
        built = []
        for each in pair._hizs:
            original = each.build
            each.build = lambda frame, drawn, *levels, _original=original: built.append(1) or _original(frame, drawn, *levels)
        first = device.begin_frame()
        pyramid, earlier, levels = pair.step(first, depth)
        assert pair.step(first, depth)[0] is pyramid and earlier is None and levels == pyramid.mip_levels and built == [1]
        device.submit(first)
        second = device.begin_frame()
        again, before, _levels = pair.step(second, depth)
        assert again is not pyramid and before is pyramid and built == [1, 1]
        device.submit(second)
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    assert not messages
