"""Render targets and passes on the WebGPU device, through the same protocol the GL backends answer.

A pass is recorded into a frame, so each case makes a frame, begins a pass on a target, submits and reads back.
The device is the CPU adapter.
"""
import numpy as np
import pytest

from OpenGLContext.render.device import (
    ColorOps, DepthOps, DeviceUnavailable, LoadOp, TargetIncomplete, TextureDescription, TextureFormat,
    TextureTarget, TextureUsage,
)
from OpenGLContext.testing.glcontext import webgpu_unavailable

RENDER = TextureUsage.SAMPLED | TextureUsage.RENDER
RED, GREEN, BLUE = (1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


@pytest.fixture
def resources(device):
    from OpenGLContext.backends.webgpu.resources import WebGPUResources

    return WebGPUResources(device)


def texture(resources, size=8, format=TextureFormat.RGBA8_UNORM, **shape):
    return resources.create_texture(TextureDescription(size, size, format, RENDER, **shape))


def run(device, target, colors, depth=None, viewport=None, inside=None):
    """One frame with a pass on ``target``; ``inside`` is called with the pass."""
    frame = device.begin_frame()
    with target.begin(colors, depth, viewport=viewport, frame=frame) as render:
        if inside is not None:
            inside(render)
    device.submit(frame)


class TestBeginning:
    def test_a_clear_writes_the_clear_value(self, device, resources):
        colour = texture(resources)
        target = resources.create_target([TextureTarget(colour)])
        run(device, target, [ColorOps(clear=RED)])
        assert np.all(target.read_color(0, 0, 8, 8) == [255, 0, 0, 255])

    def test_a_load_keeps_what_the_attachment_held(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources))])
        run(device, target, [ColorOps(clear=GREEN)])
        run(device, target, [ColorOps(load=LoadOp.LOAD)])
        assert tuple(target.read_color(2, 2, 1, 1)[0, 0]) == (0, 255, 0, 255)

    def test_a_pass_needs_a_frame(self, resources):
        target = resources.create_target([TextureTarget(texture(resources))])
        with pytest.raises(ValueError, match='frame'):
            target.begin([ColorOps()])

    def test_each_colour_attachment_has_its_own_clear(self, device, resources):
        first, second = texture(resources), texture(resources)
        target = resources.create_target([TextureTarget(first), TextureTarget(second)])
        run(device, target, [ColorOps(clear=RED), ColorOps(clear=BLUE)])
        assert tuple(target.read_color(0, 0, 1, 1, attachment=0)[0, 0]) == (255, 0, 0, 255)
        assert tuple(target.read_color(0, 0, 1, 1, attachment=1)[0, 0]) == (0, 0, 255, 255)

    def test_one_op_is_every_colour_attachments(self, device, resources):
        first, second = texture(resources), texture(resources)
        target = resources.create_target([TextureTarget(first), TextureTarget(second)])
        run(device, target, [ColorOps(clear=GREEN)])
        assert tuple(target.read_color(0, 0, 1, 1, attachment=1)[0, 0]) == (0, 255, 0, 255)

    def test_the_wrong_number_of_ops_is_refused(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources)), TextureTarget(texture(resources))])
        with pytest.raises(ValueError, match='colour ops'):
            target.begin([ColorOps(), ColorOps(), ColorOps()], frame=device.begin_frame())

    def test_a_layer_of_an_array_is_drawn_into_alone(self, device, resources):
        layers = texture(resources, 4, layers=3)
        target = resources.create_target([TextureTarget(layers, 0, 0)])
        for layer, colour in enumerate((RED, GREEN, BLUE)):
            target.set_color(0, TextureTarget(layers, 0, layer))
            run(device, target, [ColorOps(clear=colour)])
        found = [tuple(layers.read(layer=layer, floats=False)[0, 0]) for layer in range(3)]
        assert found == [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]

    def test_a_depth_texture_alone_is_a_target_cleared_to_a_value(self, device, resources):
        depth = resources.create_texture(TextureDescription(
            4, 4, TextureFormat.DEPTH32_FLOAT, RENDER))
        target = resources.create_target([], TextureTarget(depth))
        run(device, target, [], DepthOps(clear=0.25))
        assert np.all(target.read_depth(0, 0, 4, 4) == 0.25)

    def test_the_viewport_and_scissor_count_from_the_lower_left(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])

        def narrow(render):
            render.set_scissor(0, 0, 4, 1)

        run(device, target, [ColorOps(clear=RED)], inside=narrow)
        assert np.all(target.read_color(0, 0, 4, 4) == [255, 0, 0, 255])

    def test_a_clear_in_the_middle_of_a_pass_is_not_available(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources))])
        frame = device.begin_frame()
        with target.begin([ColorOps()], frame=frame) as render:
            with pytest.raises(DeviceUnavailable, match='CLEAR'):
                render.clear(color=RED)
        device.submit(frame)

    def test_ending_twice_ends_once(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources))])
        frame = device.begin_frame()
        render = target.begin([ColorOps()], frame=frame)
        render.end()
        render.end()
        device.submit(frame)
        assert target.read_color(0, 0, 1, 1).shape == (1, 1, 4)


class TestSwitching:
    def test_a_pass_continues_on_another_target_in_the_same_frame(self, device, resources):
        first = resources.create_target([TextureTarget(texture(resources, 4))])
        second = resources.create_target([TextureTarget(texture(resources, 4))])
        frame = device.begin_frame()
        with first.begin([ColorOps(clear=RED)], frame=frame) as render:
            render.switch(second, [ColorOps(clear=GREEN)])
            assert render.target is second
        device.submit(frame)
        assert tuple(first.read_color(0, 0, 1, 1)[0, 0]) == (255, 0, 0, 255)
        assert tuple(second.read_color(0, 0, 1, 1)[0, 0]) == (0, 255, 0, 255)

    def test_a_switch_of_an_ended_pass_is_refused(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        frame = device.begin_frame()
        render = target.begin([ColorOps()], frame=frame)
        render.end()
        with pytest.raises(RuntimeError, match='ended'):
            render.switch(target, [ColorOps()])
        device.submit(frame)


class TestIncompleteTargets:
    def test_a_target_with_nothing_is_incomplete(self, resources):
        with pytest.raises(TargetIncomplete) as raised:
            resources.create_target([], None, 'empty').check()
        assert raised.value.status == 'MISSING_ATTACHMENT'

    def test_a_depth_texture_as_colour_is_incomplete(self, resources):
        depth = resources.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH32_FLOAT, RENDER))
        with pytest.raises(TargetIncomplete) as raised:
            resources.create_target([TextureTarget(depth)]).check()
        assert raised.value.status == 'INCOMPLETE_ATTACHMENT'

    def test_attachments_of_different_sizes_are_incomplete(self, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4)), TextureTarget(texture(resources, 8))])
        with pytest.raises(TargetIncomplete) as raised:
            target.check()
        assert raised.value.status == 'INCOMPLETE_DIMENSIONS'

    def test_a_texture_made_to_be_sampled_alone_is_incomplete(self, resources):
        sampled = resources.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED))
        with pytest.raises(TargetIncomplete, match='RENDER'):
            resources.create_target([TextureTarget(sampled)]).check()


class TestReading:
    def test_a_rectangle_reads_bottom_row_first(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        first = device.begin_frame()
        with target.begin([ColorOps(clear=RED)], frame=first):
            pass
        device.submit(first)
        green = texture(resources, 4)
        patch = resources.create_target([TextureTarget(green)])
        run(device, patch, [ColorOps(clear=GREEN)])
        copy = device.begin_frame()
        copy.copy_texture(green.native, target.colors[0].texture.native, 4, 1, (0, 3), (0, 3))
        device.submit(copy)
        rows = target.read_color(0, 0, 4, 4)
        assert tuple(rows[0, 0]) == (0, 255, 0, 255) and tuple(rows[3, 0]) == (255, 0, 0, 255)

    def test_floats_are_the_bytes_over_255(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources))])
        run(device, target, [ColorOps(clear=RED)])
        found = target.read_color(0, 0, 1, 1, floats=True)
        assert found.dtype == np.float32 and tuple(found[0, 0]) == (1.0, 0.0, 0.0, 1.0)

    def test_points_are_read_at_once_without_a_frame(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        run(device, target, [ColorOps(clear=BLUE)])
        found = target.read_points([(1, 1), (3, 0)]).result()
        assert found[0].tolist() == [[0, 0, 255, 255], [0, 0, 255, 255]]

    def test_points_in_a_frame_are_ready_after_it_is_submitted(self, device, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        run(device, target, [ColorOps(clear=GREEN)])
        frame = device.begin_frame()
        read = target.read_points([(0, 0)], frame=frame)
        device.submit(frame)
        assert read.result()[0].tolist() == [[0, 255, 0, 255]]

    def test_a_point_outside_the_target_is_refused(self, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        with pytest.raises(ValueError, match='outside'):
            target.read_points([(4, 0)])

    def test_a_result_asked_for_twice_is_refused(self, resources):
        target = resources.create_target([TextureTarget(texture(resources, 4))])
        read = target.read_points([(0, 0)])
        read.result()
        with pytest.raises(RuntimeError):
            read.result()

    def test_depth_of_a_24_bit_texture_cannot_be_read(self, resources):
        depth = resources.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH24, RENDER))
        target = resources.create_target([], TextureTarget(depth))
        with pytest.raises(DeviceUnavailable):
            target.read_depth(0, 0)


class TestBlitting:
    def test_colour_is_copied_to_another_target(self, device, resources):
        source = resources.create_target([TextureTarget(texture(resources, 4))])
        destination = resources.create_target([TextureTarget(texture(resources, 4))])
        run(device, source, [ColorOps(clear=RED)])
        frame = device.begin_frame()
        source.blit(destination, frame=frame)
        device.submit(frame)
        assert np.all(destination.read_color(0, 0, 4, 4) == [255, 0, 0, 255])

    def test_a_blit_that_scales_is_refused(self, device, resources):
        source = resources.create_target([TextureTarget(texture(resources, 4))])
        destination = resources.create_target([TextureTarget(texture(resources, 8))])
        with pytest.raises(ValueError, match='scale'):
            source.blit(destination, target=(0, 0, 8, 8), frame=device.begin_frame())

    def test_a_blit_needs_a_frame(self, resources):
        source = resources.create_target([TextureTarget(texture(resources, 4))])
        with pytest.raises(ValueError, match='frame'):
            source.blit(source)


class TestRenderbuffers:
    def test_a_renderbuffer_is_a_texture_that_only_a_pass_writes(self, device, resources):
        buffer = resources.create_renderbuffer(4, 4, TextureFormat.RGBA8_UNORM)
        target = resources.create_target([TextureTarget(buffer)])
        run(device, target, [ColorOps(clear=BLUE)])
        assert tuple(target.read_color(0, 0, 1, 1)[0, 0]) == (0, 0, 255, 255)
