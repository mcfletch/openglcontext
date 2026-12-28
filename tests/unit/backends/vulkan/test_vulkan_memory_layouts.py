"""A device places its buffers by the memory layout of a discrete card it is given, whatever memory it has.

``VulkanDevice.create(memory=...)`` stands the types of a layout made by hand in front of the device's own (``placement.Backing``).  On a
device that shares its memory with the host this makes the host-unreachable memory a card with VRAM of its own has, and the copies that
reach it, which a GPU without that memory never takes.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan import audit as auditing  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import MEMORY_VARIABLE, VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.placement import DISCRETE_RESIZABLE, DISCRETE_WINDOW, Kind  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip


def made_with(**named):
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    return VulkanDevice.create(ray_tracing=False, **named)


@pytest.fixture(params=['window', 'resizable'])
def device(request):
    made = made_with(memory=request.param, audit='on', validation=True)
    yield made
    made.close()
    assert not made.messages


@pytest.fixture
def window():
    made = made_with(memory='window', audit='on')
    yield made
    made.close()


@pytest.fixture
def resizable():
    made = made_with(memory='resizable', audit='on')
    yield made
    made.close()


def word(value):
    return np.array([value], dtype=np.uint32).tobytes()


def used_by_a_submission(device, buffer):
    """Submit a frame that copies out of ``buffer``."""
    target = device.create_buffer(BufferUsage.COPY_DST, 64)
    frame = device.begin_frame()
    vk.vkCmdCopyBuffer(frame.recording(), buffer.handle, target.handle, 1, [vk.VkBufferCopy(0, 0, 4)])
    frame.kept[buffer] = frame.kept[target] = None
    device.submit(frame, counted=False)


class TestTheLayoutIsChosen:
    def test_a_layout_is_taken_by_name_or_by_value(self):
        for given in ('window', DISCRETE_WINDOW):
            made = made_with(memory=given)
            try:
                assert made.memory_layout is DISCRETE_WINDOW
            finally:
                made.close()

    def test_the_variable_names_the_layout(self, monkeypatch):
        monkeypatch.setenv(MEMORY_VARIABLE, 'resizable')
        made = made_with()
        try:
            assert made.memory_layout is DISCRETE_RESIZABLE
        finally:
            made.close()

    def test_a_name_that_is_no_layout_is_refused(self):
        with pytest.raises(ValueError, match="'cheap'"):
            VulkanDevice.create(memory='cheap')

    def test_a_layout_places_as_a_discrete_card_unless_the_placement_says_otherwise(self):
        for placement, discrete in (('auto', True), ('discrete', True), ('unified', False)):
            made = made_with(memory='window', placement=placement)
            try:
                assert made.discrete is discrete
            finally:
                made.close()

    def test_a_device_with_no_layout_given_keeps_the_memory_it_has(self, monkeypatch):
        monkeypatch.delenv(MEMORY_VARIABLE, raising=False)
        made = made_with()
        try:
            assert made.memory_layout.types and made.memory_layout is not DISCRETE_WINDOW
        finally:
            made.close()


class TestWhatTheHostReaches:
    @pytest.mark.parametrize('usage, hint, kind', [
        (BufferUsage.STORAGE, None, Kind.DEVICE), (BufferUsage.VERTEX | BufferUsage.COPY_DST, None, Kind.DEVICE),
        (BufferUsage.COPY_SRC, None, Kind.STAGING), (BufferUsage.COPY_DST, None, Kind.READBACK)])
    def test_only_a_buffer_in_the_vram_is_out_of_reach_in_either_layout(self, device, usage, hint, kind):
        made = device.create_buffer(usage, 64, hint=hint)
        assert made.kind is kind
        assert (made._view is not None) is kind.mapped  # noqa: SLF001 whether the host reads and writes the bytes in place

    @pytest.mark.parametrize('usage, hint', [(BufferUsage.UNIFORM, None), (BufferUsage.STORAGE, BufferHint.STREAM), (BufferUsage.VERTEX, BufferHint.DYNAMIC)])
    def test_a_stream_buffer_is_out_of_reach_where_the_window_is_smaller_than_a_gigabyte(self, window, usage, hint):
        made = window.create_buffer(usage, 64, hint=hint)
        assert made.kind is Kind.STREAM
        assert made._view is None  # noqa: SLF001 whether the host reads and writes the bytes in place

    @pytest.mark.parametrize('usage, hint', [(BufferUsage.UNIFORM, None), (BufferUsage.STORAGE, BufferHint.STREAM)])
    def test_a_stream_buffer_is_in_reach_where_the_window_is_the_vram(self, resizable, usage, hint):
        made = resizable.create_buffer(usage, 64, hint=hint)
        assert made.kind is Kind.STREAM
        assert made._view is not None  # noqa: SLF001 whether the host reads and writes the bytes in place

    def test_a_new_buffer_out_of_reach_holds_its_data_and_zeros_after_it(self, window):
        made = window.create_buffer(BufferUsage.UNIFORM, 32, data=np.full(8, 7, np.uint8))
        assert made.read(32) == bytes([7] * 8) + bytes(24)

    def test_a_texture_is_written_and_read_back(self, device):
        picture = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
        texture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        texture.write(picture)
        assert np.array_equal(device.read_texture(texture), picture)


class TestWritesToAStreamBuffer:
    def test_one_out_of_reach_is_written_by_a_copy_behind_a_submission_that_has_yet_to_run(self, window, monkeypatch):
        buffer = window.create_buffer(BufferUsage.UNIFORM, 64, data=np.array([1], np.uint32))
        used_by_a_submission(window, buffer)
        monkeypatch.setattr(window.timeline, 'finished', lambda number: number == 0)
        buffer.write(word(2))
        monkeypatch.undo()
        assert not window.audit.violations
        assert buffer.read(4) == word(2)

    def test_one_in_reach_is_written_in_place_once_the_submission_has_run(self, resizable):
        buffer = resizable.create_buffer(BufferUsage.UNIFORM, 64, data=np.array([1], np.uint32))
        used_by_a_submission(resizable, buffer)
        resizable.wait_idle()
        before = resizable.timeline.next_number
        buffer.write(word(2))
        assert resizable.timeline.next_number == before
        assert buffer.read(4) == word(2)

    def test_one_in_reach_is_written_behind_a_submission_that_has_yet_to_run(self, resizable, monkeypatch):
        buffer = resizable.create_buffer(BufferUsage.UNIFORM, 64, data=np.array([1], np.uint32))
        used_by_a_submission(resizable, buffer)
        monkeypatch.setattr(resizable.timeline, 'finished', lambda number: number == 0)
        buffer.write(word(2))
        monkeypatch.undo()
        assert not resizable.audit.violations
        assert buffer.read(4) == word(2)


class TestWhatAFrameHolds:
    """A frame keeps what its commands name, whatever uploads of the same submission keep the buffer for their own copies."""

    @pytest.mark.parametrize('usage, hint', [(BufferUsage.STORAGE, None), (BufferUsage.UNIFORM, None), (BufferUsage.VERTEX, BufferHint.STREAM)])
    def test_a_buffer_the_uploads_keep_is_not_held_for_a_frame_that_names_it(self, device, usage, hint):
        buffer = device.create_buffer(usage, 64, hint=hint)
        device.timeline.keep(buffer)
        target = device.create_buffer(BufferUsage.COPY_DST, 64)
        frame = device.begin_frame()
        vk.vkCmdCopyBuffer(frame.recording(), buffer.handle, target.handle, 1, [vk.VkBufferCopy(0, 0, 4)])
        frame.kept[target] = None
        with pytest.raises(auditing.LifetimeError, match=r'uses what it does not hold: buffer 64 bytes'):
            device.submit(frame, counted=False)

    def test_a_buffer_the_frame_keeps_is_held(self, device):
        buffer = device.create_buffer(BufferUsage.STORAGE, 64)
        device.timeline.keep(buffer)
        used_by_a_submission(device, buffer)
        device.wait_idle()
        assert not device.audit.violations

    def test_a_frame_that_follows_the_uploads_is_held_to_its_own_keeping(self, device):
        buffer = device.create_buffer(BufferUsage.STORAGE, 64)
        target = device.create_buffer(BufferUsage.COPY_DST, 64)
        frame = device.begin_frame()
        vk.vkCmdCopyBuffer(frame.recording(), buffer.handle, target.handle, 1, [vk.VkBufferCopy(0, 0, 4)])
        frame.kept[target] = None
        device.submit_with_next(frame)
        with pytest.raises(auditing.LifetimeError, match=r'uses what it does not hold'):
            device.timeline.submit([])
