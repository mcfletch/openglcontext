"""A depth-only pass records a colour attachment on a device with the ``colour-after-colourless`` quirk, and draws what it did without.

The quirk is forced on lavapipe with ``OPENGLCONTEXT_VULKAN_QUIRKS``; the validation layer watches both devices.
"""
import shutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.quirks import COLOUR_AFTER_COLOURLESS, QUIRKS_VARIABLE  # noqa: E402 after the skip
from OpenGLContext.render.device import (  # noqa: E402 after the skip
    BufferUsage, CompareFunction, DepthState, PipelineDescription, TextureFormat, TextureUsage,
)
from OpenGLContext.testing.glcontext import software_unavailable  # noqa: E402 after the skip
from tests.unit.test_vulkan_device import FLAT, GROUPS, INDICES, LAYOUT, program, quad, tint  # noqa: E402 after the skip

DEPTH_ONLY = """#version 450
void main() { }
"""

SIZE = 8


@pytest.fixture(scope='module')
def software():
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)


def device_with(monkeypatch, quirks):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    monkeypatch.setenv(QUIRKS_VARIABLE, quirks)
    return VulkanDevice.create(validation=True)


@pytest.fixture(params=['', COLOUR_AFTER_COLOURLESS], ids=['no quirk', 'quirk'])
def device(request, software, monkeypatch):
    made = device_with(monkeypatch, request.param or '-' + COLOUR_AFTER_COLOURLESS)
    made.forced = bool(request.param)
    yield made
    made.close()
    assert not made.messages, 'the validation layer reported errors'


def depth_then_colour(device, passes):
    """A depth-only pass that draws a quad, then a colour pass that draws one over it; the picture, and each pass's colour count."""
    depth = device.create_texture(SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
    color = device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    laid = device.create_pipeline(PipelineDescription(
        program=program(DEPTH_ONLY), vertex_layouts=(LAYOUT,), bind_groups=(), color_formats=(), depth_format=TextureFormat.DEPTH32_FLOAT,
        depth=DepthState(write=True, compare=CompareFunction.LESS)))
    shown = device.create_pipeline(PipelineDescription(
        program=program(FLAT), vertex_layouts=(LAYOUT,), bind_groups=GROUPS[:1], color_formats=(TextureFormat.RGBA8_UNORM,)))
    group = tint(device, shown, (0, 1, 0, 1))
    frame = device.begin_frame()
    with frame.render_pass(None, depth) as encoder:
        encoder.set_pipeline(laid)
        encoder.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
        encoder.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
        encoder.draw_indexed(6)
    with frame.render_pass(color, None, clear=(1.0, 0.0, 0.0, 1.0)) as encoder:
        encoder.set_pipeline(shown)
        encoder.set_bind_group(0, group)
        encoder.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
        encoder.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
        encoder.draw_indexed(6)
    device.submit(frame)
    return device.read_texture(color)


def test_the_quirk_is_on_where_it_was_forced_and_off_where_it_was_forced_off(device):
    assert (COLOUR_AFTER_COLOURLESS in device.quirks) is device.forced


def test_a_depth_only_pass_begins_with_one_colour_attachment_under_the_quirk_and_none_without(device, monkeypatch):
    begun = []
    original = vulkan_device.vk.vkCmdBeginRendering
    monkeypatch.setattr(vulkan_device.vk, 'vkCmdBeginRendering', lambda commands, info: (begun.append(int(info.colorAttachmentCount)), original(commands, info))[1])
    depth_then_colour(device, None)
    assert begun == ([1, 1] if device.forced else [0, 1])


def test_the_picture_is_the_same_with_and_without_the_quirk(device):
    assert (depth_then_colour(device, None) == np.array([0, 255, 0, 255], np.uint8)).all()


def test_a_dummy_image_that_a_larger_pass_outgrows_is_replaced(device):
    small = device.create_texture(8, 8, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER)
    large = device.create_texture(40, 24, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER)
    frame = device.begin_frame()
    for target in (small, large, small):
        with frame.render_pass(None, target):
            pass
    device.submit(frame)
