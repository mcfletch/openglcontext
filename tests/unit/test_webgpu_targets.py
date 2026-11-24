"""Render passes begun with ``backends.webgpu.targets.begin_pass``: what they clear, keep, draw into and where.

A pass is recorded into a frame, so each case makes a frame, begins a pass, submits and reads back.
The device is the CPU adapter.
"""
import numpy as np
import pytest

from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    PipelineDescription, SourceProgram, TargetIncomplete, TextureFormat, TextureUsage,
)
from OpenGLContext.renderapi import rhi
from OpenGLContext.testing.glcontext import webgpu_unavailable

RENDER = TextureUsage.SAMPLED | TextureUsage.RENDER | TextureUsage.COPY_SRC
RED, GREEN, BLUE = (1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)

#: Fills the whole target with blue where the viewport lets it.
FILL = """
@vertex fn screen(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((i << 1u) & 2u), f32(i & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}
@fragment fn blue() -> @location(0) vec4<f32> { return vec4<f32>(0.0, 0.0, 1.0, 1.0); }
"""


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


def texture(device, size=8, format=TextureFormat.RGBA8_UNORM, **shape):
    return device.create_texture(size, size, format, RENDER, **shape)


def run(device, *attachments, inside=None, **options):
    """One frame with a pass on ``attachments``; ``inside`` is called with the pass's encoder."""
    frame = device.begin_frame()
    with begin_pass(frame, *attachments, **options) as encoder:
        if inside is not None:
            inside(encoder)
    device.submit(frame)


def at(device, target, x=0, y=0, **where):
    return tuple(device.read_texture(target, **where)[y, x])


class TestClearing:
    def test_a_clear_writes_the_clear_value(self, device):
        colour = texture(device)
        run(device, colour, clear=RED)
        assert np.all(device.read_texture(colour) == [255, 0, 0, 255])

    def test_no_clear_keeps_what_the_attachment_held(self, device):
        colour = texture(device)
        run(device, colour, clear=GREEN)
        run(device, colour, clear=None)
        assert at(device, colour, 2, 2) == (0, 255, 0, 255)

    def test_every_colour_attachment_starts_as_the_clear_says(self, device):
        first, second = texture(device), texture(device)
        run(device, first, extra_colors=(second,), clear=GREEN)
        assert at(device, second) == (0, 255, 0, 255)

    def test_a_layer_of_an_array_is_drawn_into_alone(self, device):
        layers = texture(device, 4, layers=3)
        for layer, colour in enumerate((RED, GREEN, BLUE)):
            run(device, layers, clear=colour, color_layer=layer)
        assert [at(device, layers, layer=layer) for layer in range(3)] == [
            (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]

    def test_a_mip_level_is_drawn_into_at_its_own_size(self, device):
        mips = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, RENDER, mip_levels=3)
        run(device, mips, clear=BLUE, color_level=2)
        assert device.read_texture(mips, level=2).shape == (2, 2, 4)
        assert at(device, mips, level=2) == (0, 0, 255, 255)

    def test_a_depth_texture_alone_is_cleared_and_kept_where_asked(self, device):
        depth = texture(device, 4, TextureFormat.DEPTH32_FLOAT)
        run(device, None, depth)
        assert np.all(device.read_texture(depth) == 1.0)
        run(device, None, depth, keep_depth=True)
        assert np.all(device.read_texture(depth) == 1.0)


class TestTheRect:
    def draw(self, device, rect, size=4):
        colour = texture(device, size)
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(FILL, 'screen', 'blue'), color_formats=(TextureFormat.RGBA8_UNORM,)))

        def fill(encoder):
            encoder.set_pipeline(pipeline)
            encoder.draw(3)

        run(device, colour, clear=RED, rect=rect, inside=fill)
        return device.read_texture(colour)

    def test_the_rect_counts_from_the_lower_left(self, device):
        picture = self.draw(device, (0, 0, 4, 1))
        assert np.all(picture[3] == [0, 0, 255, 255]), 'the bottom row is drawn'
        assert np.all(picture[:3] == [255, 0, 0, 255]), 'the rows above it keep the clear'

    def test_a_rect_in_the_middle_leaves_the_rest_cleared(self, device):
        picture = self.draw(device, (1, 1, 2, 2))
        assert np.all(picture[1:3, 1:3] == [0, 0, 255, 255])
        assert picture[0, 0].tolist() == [255, 0, 0, 255] and picture[3, 3].tolist() == [255, 0, 0, 255]


class TestIncompletePasses:
    def test_a_pass_with_nothing_is_incomplete(self, device):
        with pytest.raises(TargetIncomplete) as raised:
            begin_pass(device.begin_frame(), None)
        assert raised.value.status == 'MISSING_ATTACHMENT'

    def test_a_depth_texture_as_colour_is_incomplete(self, device):
        with pytest.raises(TargetIncomplete) as raised:
            begin_pass(device.begin_frame(), texture(device, 4, TextureFormat.DEPTH32_FLOAT))
        assert raised.value.status == 'INCOMPLETE_ATTACHMENT'

    def test_a_colour_texture_as_depth_is_incomplete(self, device):
        with pytest.raises(TargetIncomplete) as raised:
            begin_pass(device.begin_frame(), None, texture(device, 4))
        assert raised.value.status == 'INCOMPLETE_ATTACHMENT'

    def test_attachments_of_different_sizes_are_incomplete(self, device):
        with pytest.raises(TargetIncomplete) as raised:
            begin_pass(device.begin_frame(), texture(device, 4), texture(device, 8, TextureFormat.DEPTH32_FLOAT))
        assert raised.value.status == 'INCOMPLETE_DIMENSIONS'
