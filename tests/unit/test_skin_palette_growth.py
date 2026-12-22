"""A palette that outgrows its buffer while the compute passes of a batch are recorded waits for them before it copies what they wrote."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.passes import webgpuskin  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip


class Owner:
    """What a range is reserved for: anything that can be weakly referenced."""


@pytest.fixture
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software')
    yield made
    made.close()


def test_a_palette_made_larger_submits_the_open_batch_before_the_copy_of_the_ranges_it_filled_and_does_not_count_the_copy(device, monkeypatch):
    palette = webgpuskin.SkinPalette(device, capacity=4)
    first, second = Owner(), Owner()
    palette.reserve(first, 4)
    order = []
    submit = device.submit
    monkeypatch.setattr(device, 'submit', lambda frame, **keywords: order.append(('submit', keywords.get('counted', True))) or submit(frame, **keywords))
    monkeypatch.setitem(webgpuskin.OPEN_BATCHES, device, lambda: order.append('batch'))
    old = palette.buffer
    palette.reserve(second, 4)
    assert palette.buffer is not old
    assert order == ['batch', ('submit', False)]


def test_a_palette_with_no_batch_open_grows_as_it_did(device, monkeypatch):
    palette = webgpuskin.SkinPalette(device, capacity=4)
    held = [Owner(), Owner()]
    for each in held:
        palette.reserve(each, 4)
    assert palette.capacity == 8
    assert not webgpuskin.OPEN_BATCHES


def test_the_palette_counts_where_poses_are_written(device):
    palette = webgpuskin.SkinPalette(device, capacity=4)
    first, second = Owner(), Owner()
    one = palette.place(first, [np.eye(4)] * 2, 1)
    before = palette.serial
    assert palette.written_at(np.array([one]))[0] == before, 'a placed pose is a write'
    assert palette.place(first, [np.eye(4)] * 2, 1) == one and palette.serial == before, 'the same version is no write'
    palette.place(first, [np.eye(4)] * 2, 2)
    assert palette.written_at(np.array([one]))[0] == palette.serial > before
    other = palette.reserve(second, 4)
    assert palette.capacity == 8 and palette.written_at(np.array([other]))[0] == palette.serial, 'a reserved range is written, past the growth'
    marked = palette.serial
    palette.note_written(np.array([one]))
    assert palette.written_at(np.array([one, other])).tolist() == [marked + 1, marked]
