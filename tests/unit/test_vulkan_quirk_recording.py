"""A colour-only pass after a pass with depth and other than one colour is preceded by a reset pass on a device with the quirk, and draws what it did without.

The quirk is forced on lavapipe with ``OPENGLCONTEXT_VULKAN_QUIRKS``; the validation layer watches both devices.
"""
import shutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import quirks  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.quirks import COLOUR_ONLY_AFTER_DEPTH, QUIRKS_VARIABLE  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferUsage, PipelineDescription, TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import software_unavailable  # noqa: E402 after the skip
from tests.unit.test_vulkan_device import FLAT, GROUPS, INDICES, LAYOUT, program, quad, tint  # noqa: E402 after the skip

SIZE = 8


@pytest.fixture(scope='module')
def software():
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)


def device_with(monkeypatch, names):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    monkeypatch.setenv(QUIRKS_VARIABLE, names)
    return VulkanDevice.create(validation=True)


RESET = COLOUR_ONLY_AFTER_DEPTH


def shape_of(info):
    """What a ``VkRenderingInfo`` has: its colour count, whether it has a depth attachment and its render area."""
    return int(info.colorAttachmentCount), bool(info.pDepthAttachment), (int(info.renderArea.extent.width), int(info.renderArea.extent.height))


@pytest.fixture(params=[False, True], ids=['no quirk', 'quirk'])
def reset_device(request, software, monkeypatch):
    made = device_with(monkeypatch, RESET if request.param else '-' + RESET)
    made.forced = request.param
    yield made
    made.close()
    assert not made.messages, 'the validation layer reported errors'


@pytest.fixture
def quirk_device(software, monkeypatch):
    made = device_with(monkeypatch, RESET)
    yield made
    made.close()
    assert not made.messages, 'the validation layer reported errors'


def recorded_passes(device, monkeypatch, sequence, *, submit_between=False):
    """The shape of every rendering begun for ``sequence``, each ``(colours, depth)`` of it a pass with no draws."""
    begun = []
    monkeypatch.setattr(device, 'taped', False)
    original = vulkan_device.vk.vkCmdBeginRendering
    monkeypatch.setattr(vulkan_device.vk, 'vkCmdBeginRendering', lambda commands, info: (begun.append(shape_of(info)), original(commands, info))[1])
    frame = device.begin_frame()
    for number, (colours, depth) in enumerate(sequence):
        if submit_between and number:
            device.submit(frame)
            frame = device.begin_frame()
        targets = [device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER) for _ in range(colours)]
        deep = device.create_texture(SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER) if depth else None
        with frame.render_pass(targets[0] if targets else None, deep, extra_colors=targets[1:]):
            pass
    device.submit(frame)
    return begun


class TestTheResetPass:
    def test_two_colours_and_depth_then_colour_only_is_given_one_reset_pass_between(self, reset_device, monkeypatch):
        begun = recorded_passes(reset_device, monkeypatch, [(2, True), (1, False)])
        assert begun == ([(2, True, (SIZE, SIZE)), (1, True, (SIZE, SIZE)), (1, False, (SIZE, SIZE))] if reset_device.forced
                         else [(2, True, (SIZE, SIZE)), (1, False, (SIZE, SIZE))])

    def test_a_depth_only_pass_then_colour_only_is_given_one_too(self, reset_device, monkeypatch):
        begun = recorded_passes(reset_device, monkeypatch, [(0, True), (1, False)])
        assert [each[:2] for each in begun] == ([(0, True), (1, True), (1, False)] if reset_device.forced else [(0, True), (1, False)])

    @pytest.mark.parametrize('sequence', [
        [(1, True), (1, False)], [(2, False), (1, False)], [(2, True), (1, True), (1, False)], [(1, False), (1, False)],
    ], ids=['one colour and depth', 'two colours without depth', 'a depth pass between', 'colour-only twice'])
    def test_the_other_sequences_are_recorded_as_they_are(self, reset_device, monkeypatch, sequence):
        assert [each[:2] for each in recorded_passes(reset_device, monkeypatch, sequence)] == sequence

    def test_a_submit_between_the_passes_leaves_none(self, reset_device, monkeypatch):
        begun = recorded_passes(reset_device, monkeypatch, [(2, True), (1, False)], submit_between=True)
        assert [each[:2] for each in begun] == [(2, True), (1, False)]

    def test_the_picture_that_follows_a_reset_pass_is_the_one_drawn(self, reset_device):
        color = reset_device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        others = [reset_device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER) for _ in range(2)]
        depth = reset_device.create_texture(SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER)
        shown = reset_device.create_pipeline(PipelineDescription(
            program=program(FLAT), vertex_layouts=(LAYOUT,), bind_groups=GROUPS[:1], color_formats=(TextureFormat.RGBA8_UNORM,)))
        group = tint(reset_device, shown, (0, 0, 1, 1))
        frame = reset_device.begin_frame()
        with frame.render_pass(others[0], depth, extra_colors=others[1:]):
            pass
        with frame.render_pass(color, None, clear=(1.0, 0.0, 0.0, 1.0)) as encoder:
            encoder.set_pipeline(shown)
            encoder.set_bind_group(0, group)
            encoder.set_vertex_buffer(0, reset_device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
            encoder.set_index_buffer(reset_device.create_buffer(BufferUsage.INDEX, data=INDICES))
            encoder.draw_indexed(6)
        reset_device.submit(frame)
        assert (reset_device.read_texture(color) == np.array([0, 0, 255, 255], np.uint8)).all()

    def test_the_reset_pass_follows_the_area_of_the_pass_after_it_and_the_images_grow_with_it(self, quirk_device, monkeypatch):
        begun = recorded_passes(quirk_device, monkeypatch, [(2, True), (1, False)])
        assert begun[1][2] == (SIZE, SIZE)
        held = quirk_device._reset_images
        assert (held[0].width, held[0].height) == (SIZE, SIZE)

    def test_an_area_for_the_reset_pass_named_in_the_table_is_the_area_it_is_given(self, quirk_device, monkeypatch):
        monkeypatch.setattr(quirks, 'RESET_SIZE', (1, 1))
        begun = recorded_passes(quirk_device, monkeypatch, [(2, True), (1, False)])
        assert begun == [(2, True, (SIZE, SIZE)), (1, True, (1, 1)), (1, False, (SIZE, SIZE))]

    def test_the_g_buffer_pass_then_the_occlusion_pass_is_the_sequence_that_is_reset(self, reset_device, monkeypatch):
        """Colour, normal, surface and light attachments with depth, then a pass that writes one colour target."""
        begun = recorded_passes(reset_device, monkeypatch, [(5, True), (1, False)])
        assert [each[:2] for each in begun] == ([(5, True), (1, True), (1, False)] if reset_device.forced else [(5, True), (1, False)])
