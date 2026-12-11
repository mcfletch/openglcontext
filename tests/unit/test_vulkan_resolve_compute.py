"""The temporal resolve as a compute shader: the history it writes is the history the draw writes.

A Vulkan device resolves with ``taa_compute.slang``, whose groups of 8 by 8 pixels read the scene into shared memory, and a WebGPU
device with the draw of ``taa_resolve.slang``.  Both are run here on one Vulkan device over the same frames: a noisy HDR scene with
steps in its depth, a camera that moves, and motion of its own over part of the picture.
"""
import dataclasses

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.passes import shadowmath, temporalaa  # noqa: E402 after the skip
from OpenGLContext.passes.webgputemporal import HDR_FORMAT, WebGPUResolve  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


@pytest.fixture(scope='module')
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software', validation=True)
    yield made
    made.close()
    assert not made.messages


class Scene:
    """The textures of ``frames`` frames of a scene ``size`` pixels across and high."""

    def __init__(self, device, size, frames):
        width, height = size
        random = np.random.default_rng(7)
        self.colour = device.create_texture(width, height, HDR_FORMAT, _USAGE)
        self.depth = device.create_texture(width, height, TextureFormat.DEPTH24, _USAGE)
        self.motion = device.create_texture(width, height, HDR_FORMAT, _USAGE)
        base = random.uniform(0.0, 2.0, (height, width, 4))
        base[height // 3:height // 2, width // 4:width // 2] *= 20.0
        self.colours = [(base * random.uniform(0.9, 1.1, (height, width, 4))).astype(np.float16) for _ in range(frames)]
        depth = np.full((height, width), 0.99, np.float32)
        depth[:, width // 2:] = 0.9
        depth[height // 2:, :] -= random.uniform(0.0, 0.05, (height - height // 2, width)).astype(np.float32)
        self.depth.write(depth[:, :, None])
        motion = np.zeros((height, width, 4), np.float16)
        motion[height // 4:height // 2, :, :] = (0.02, -0.01, 0.0, 1.0)
        self.motion.write(motion)


def resolved(device, compute, output, mode, scale, frames=6):
    """The history after each of ``frames`` frames, resolved with the compute shader or the draw."""
    plan = temporalaa.TemporalPlan(mode=mode, scale=scale)
    resolve = WebGPUResolve(device, compute=compute)
    projection = shadowmath.perspective_matrix(1.0, output[0] / output[1], 0.1, 50.0).astype('d')
    scene = None
    found = []
    for number in range(frames):
        planned = plan.begin_frame(size=output, fov=1.0, layout='one', scene=1)
        if scene is None:
            scene = Scene(device, planned.internal_size, frames)
        scene.colour.write(scene.colours[number])
        view = np.identity(4)
        view[3, 0], view[3, 2] = -0.02 * number, -3.0
        frame = device.begin_frame()
        resolve.begin(frame)
        shown = resolve.resolve(scene.colour, scene.depth, planned, view @ projection, plan.accumulation, scene.motion)
        device.submit(frame)
        found.append((shown, device.read_texture(shown).astype(np.float64)))
    return found


#: An output whose sides are no multiple of the group's 8, at the scales a frame is upscaled by and at its own size.
@pytest.mark.parametrize('mode,scale', [('taau', 0.5), ('taau', 0.67), ('taau', 0.85), ('taa', 1.0)])
def test_the_compute_shader_writes_the_history_the_draw_writes(device, mode, scale):
    drawn = resolved(device, False, (75, 43), mode, scale)
    computed = resolved(device, True, (75, 43), mode, scale)
    assert computed[-1][0].usage & TextureUsage.STORAGE, 'the history was not written by a compute shader'
    for number, ((_, expected), (_, found)) in enumerate(zip(drawn, computed, strict=True)):
        # A half float holds 11 bits, and a render target and an image store may round the twelfth differently, frame on frame.
        np.testing.assert_allclose(found, expected, rtol=4e-3, atol=2e-3, err_msg='frame %d' % number)


def test_a_vulkan_device_resolves_with_the_compute_shader_unless_asked_not_to(device):
    plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
    planned = plan.begin_frame(size=(32, 32), fov=1.0, layout='one', scene=1)
    scene = Scene(device, planned.internal_size, 1)
    resolve = WebGPUResolve(device)
    frame = device.begin_frame()
    resolve.begin(frame)
    shown = resolve.resolve(scene.colour, scene.depth, planned, np.identity(4), plan.accumulation)
    device.submit(frame)
    assert shown.usage & TextureUsage.STORAGE


def test_a_scene_larger_than_the_picture_is_resolved_by_the_draw(device):
    """A group holds the scene pixels of 8 output pixels at most one for one."""
    plan = temporalaa.TemporalPlan(mode='taa', scale=1.0)
    planned = plan.begin_frame(size=(32, 32), fov=1.0, layout='one', scene=1)
    larger = dataclasses.replace(planned, internal_size=(64, 64))
    scene = Scene(device, (64, 64), 1)
    resolve = WebGPUResolve(device)
    frame = device.begin_frame()
    resolve.begin(frame)
    shown = resolve.resolve(scene.colour, scene.depth, larger, np.identity(4), plan.accumulation)
    device.submit(frame)
    assert np.isfinite(device.read_texture(shown)).all()
    assert not resolve.computed


def glowing(device, output, glow_size, compute=True, threshold=1.0, usage=_USAGE | TextureUsage.STORAGE):
    """The resolved picture of one frame, the glow target given to the resolve and what the resolve says it wrote there."""
    plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
    planned = plan.begin_frame(size=output, fov=1.0, layout='one', scene=1)
    scene = Scene(device, planned.internal_size, 1)
    scene.colour.write(scene.colours[0])
    glow = device.create_texture(*glow_size, HDR_FORMAT, usage)
    resolve = WebGPUResolve(device, compute=compute)
    resolve.glow = (glow, threshold)
    frame = device.begin_frame()
    resolve.begin(frame)
    shown = resolve.resolve(scene.colour, scene.depth, planned, np.identity(4), plan.accumulation, scene.motion)
    device.submit(frame)
    return device.read_texture(shown).astype(np.float64), device.read_texture(glow).astype(np.float64), resolve, glow


def bright_of(picture, threshold):
    """What the bloom's bright pass keeps of ``picture``: the mean of each 2 by 2 pixels, scaled by how far its luminance is over ``threshold``."""
    height, width = picture.shape[:2]
    mean = picture[..., :3].reshape(height // 2, 2, width // 2, 2, 3).mean(axis=(1, 3))
    over = np.clip((mean @ (0.2126, 0.7152, 0.0722) - threshold) / max(threshold, 1e-3), 0.0, 1.0)
    return mean * over[..., None]


def test_the_bright_pass_of_the_bloom_is_made_from_the_pixels_the_resolve_writes(device):
    picture, glow, resolve, target = glowing(device, (64, 48), (32, 24))
    assert resolve.glowed is target
    np.testing.assert_allclose(glow[..., :3], bright_of(picture, 1.0), rtol=4e-3, atol=2e-3)
    assert (glow[..., 3] == 1.0).all()
    assert (bright_of(picture, 1.0) > 0.1).any(), 'the scene has a bright part for the pass to keep'


def test_a_glow_target_that_is_not_half_the_picture_is_left_for_the_bloom_to_fill(device):
    _picture, _glow, resolve, _target = glowing(device, (64, 48), (31, 24))
    assert resolve.glowed is None
    _picture, _glow, resolve, _target = glowing(device, (63, 48), (31, 24))
    assert resolve.glowed is None


def test_a_resolve_by_the_draw_leaves_the_bright_pass_to_the_bloom(device):
    _picture, _glow, resolve, _target = glowing(device, (64, 48), (32, 24), compute=False)
    assert resolve.glowed is None


def test_a_glow_target_no_shader_can_write_is_left_for_the_bloom_to_fill(device):
    _picture, _glow, resolve, _target = glowing(device, (64, 48), (32, 24), usage=_USAGE)
    assert resolve.glowed is None
