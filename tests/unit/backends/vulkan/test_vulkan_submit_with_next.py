"""Frames that run in the device's next submission (``Device.submit_with_next``)."""

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import submission  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import VULKAN_MEMORY, vulkan_memory_id, vulkan_unavailable  # noqa: E402 after the skip


@pytest.fixture(scope='module', params=VULKAN_MEMORY, ids=vulkan_memory_id)
def shared(request):
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create(validation=True, memory=request.param)
    yield made
    made.close()


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    shared.timeline.wait_all()
    yield shared
    shared.timeline.wait_all()
    assert not shared.messages[before:], 'the validation layer reported errors'


def word(value):
    return np.array([value], dtype=np.uint32).tobytes()


def copied(device, source, destination):
    frame = device.begin_frame()
    frame.copy_buffer(source, destination, 4)
    device.submit_with_next(frame)


def test_it_is_not_submitted_by_itself_and_runs_between_the_writes_around_it(device):
    usage = BufferUsage.COPY_SRC | BufferUsage.COPY_DST
    source, first, second = (device.create_buffer(usage, 4) for _ in range(3))
    device.timeline.wait_all()
    before = device.timeline.submitted
    source.write(word(1))
    copied(device, source, first)
    source.write(word(2))
    copied(device, source, second)
    source.write(word(3))
    assert device.timeline.submitted == before
    # One submission holds both frames and the writes between them; a read of a buffer the host cannot reach is a submission of its own.
    device.timeline.wait_all()
    assert device.timeline.submitted == before + 1
    assert first.read(4) == word(1)
    assert second.read(4) == word(2)
    assert source.read(4) == word(3)


def test_a_frame_submitted_after_it_reads_what_it_wrote(device):
    usage = BufferUsage.COPY_SRC | BufferUsage.COPY_DST
    source, between, last = (device.create_buffer(usage, 4) for _ in range(3))
    source.write(word(7))
    copied(device, source, between)
    frame = device.begin_frame()
    frame.copy_buffer(between, last, 4)
    device.submit(frame)
    assert last.read(4) == word(7)


def test_waiting_for_the_device_runs_it(device):
    usage = BufferUsage.COPY_SRC | BufferUsage.COPY_DST
    source, destination = (device.create_buffer(usage, 4) for _ in range(2))
    source.write(word(5))
    device.timeline.wait_all()
    copied(device, source, destination)
    device.timeline.wait_all()
    assert destination.read(4) == word(5)


def test_frames_with_no_submission_to_ride_with_are_submitted_when_enough_wait(device):
    usage = BufferUsage.COPY_SRC | BufferUsage.COPY_DST
    source, destination = (device.create_buffer(usage, 4) for _ in range(2))
    device.timeline.wait_all()
    before = device.timeline.submitted
    for _ in range(submission.MOST_WAITING + 1):
        copied(device, source, destination)
    assert device.timeline.submitted == before + 1


def test_a_frame_is_taken_once(device):
    frame = device.begin_frame()
    device.submit_with_next(frame)
    with pytest.raises(ValueError, match='submitted'):
        device.submit(frame)
