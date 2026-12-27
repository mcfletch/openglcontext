"""The opaque depth that volumes and order-independent transparency read is copied by the GPU's blit"""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes.volumepass import OpaqueDepth, OpaqueDepths
from OpenGLContext.render import resources, targets
from OpenGLContext.render.device import TextureDescription, TextureFormat, TextureTarget, TextureUsage

SIZE = 16


def depth_target(format, label='scene'):
    """A target of a colour texture and a depth texture of ``format``, with the depth cleared to a ramp"""
    colour = resources.create_texture(TextureDescription(
        SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.RENDER))
    depth = resources.create_texture(TextureDescription(
        SIZE, SIZE, format, TextureUsage.SAMPLED | TextureUsage.RENDER))
    return targets.create_target([TextureTarget(colour)], TextureTarget(depth), label), colour, depth


def draw_ramp(target):
    """Write a depth that rises from column to column, by a clear of each"""
    api = GL
    with _bound(target):
        api.glViewport(0, 0, SIZE, SIZE)
        api.glEnable(api.GL_SCISSOR_TEST)
        for column in range(SIZE):
            api.glScissor(column, 0, 1, SIZE)
            api.glClearDepth((column + 1) / (SIZE + 1))
            api.glClear(api.GL_DEPTH_BUFFER_BIT)
        api.glDisable(api.GL_SCISSOR_TEST)


class _bound:
    def __init__(self, target):
        self.target = target

    def __enter__(self):
        cache = self.target._kit.cache()
        self.before = (cache.framebuffer(), cache.read_framebuffer())
        cache.bind_framebuffer(self.target._name(cache))
        return self

    def __exit__(self, *exc):
        self.target._kit.cache().bind_framebuffer(*self.before)


def depth_of(copy):
    """The copy's depth, one row, as the ramp it was cleared to"""
    holder = targets.create_target([], TextureTarget(copy.texture), 'read')
    try:
        return holder.read_depth(0, 0, SIZE, 1)[0]
    finally:
        holder.delete()


def captured(format, blit):
    target, colour, depth = depth_target(format)
    draw_ramp(target)
    copy = OpaqueDepth(SIZE, SIZE, blit=blit)
    with _bound(target):
        copy.capture(0, 0)
    ramp = depth_of(copy)
    result = (copy.format, copy.blits, ramp)
    copy.release()
    target.delete()
    colour.delete()
    depth.delete()
    return result


@pytest.mark.parametrize('format', [TextureFormat.DEPTH24, TextureFormat.DEPTH32_FLOAT])
def test_a_scene_depth_is_blitted_into_a_texture_of_its_own_format(gl_context, format):
    found, blits, ramp = captured(format, blit=True)
    assert found == format
    assert blits == 1
    assert ramp == pytest.approx((np.arange(SIZE) + 1) / (SIZE + 1), abs=1e-4)


@pytest.mark.parametrize('format', [TextureFormat.DEPTH24, TextureFormat.DEPTH32_FLOAT])
def test_a_blit_holds_the_depth_a_copy_holds(gl_context, format):
    _, _, blitted = captured(format, blit=True)
    _, copies, copied = captured(format, blit=False)
    assert copies == 0
    assert blitted == pytest.approx(copied, abs=1e-4)


def test_a_copy_is_made_into_a_depth24_texture_where_the_blit_is_switched_off(gl_context):
    found, blits, _ = captured(TextureFormat.DEPTH32_FLOAT, blit=False)
    assert found == TextureFormat.DEPTH24
    assert blits == 0


def test_the_target_names_the_format_its_depth_is_stored_in(gl_context):
    for format in (TextureFormat.DEPTH24, TextureFormat.DEPTH32_FLOAT):
        target, colour, depth = depth_target(format)
        with _bound(target):
            assert targets.current_target().depth_format() == format
        target.delete()
        colour.delete()
        depth.delete()


def test_the_copy_of_a_frame_reads_nothing_back_and_copies_nothing_by_the_driver(gl_context, monkeypatch):
    """No readback and no ``glCopyTexSubImage2D``, which is a copy through the driver's own path"""
    target, colour, depth = depth_target(TextureFormat.DEPTH24)
    draw_ramp(target)
    copy = OpaqueDepth(SIZE, SIZE)
    calls = []
    for name in ('glReadPixels', 'glGetTexImage', 'glFinish', 'glCopyTexSubImage2D', 'glGetBufferSubData'):
        monkeypatch.setattr(GL, name, lambda *a, _name=name, **k: calls.append(_name))
    with _bound(target):
        copy.capture(0, 0)
        copy.capture(0, 0)
    monkeypatch.undo()
    assert calls == []
    assert copy.blits == 2
    copy.release()


def test_a_second_capture_makes_no_texture_and_no_target(gl_context):
    target, colour, depth = depth_target(TextureFormat.DEPTH24)
    copies = OpaqueDepths()
    with _bound(target):
        first = copies.for_view(SIZE, SIZE)
        first.capture(0, 0)
        texture, framebuffer = first.texture, first._target
        copies.for_view(SIZE, SIZE).capture(0, 0)
    assert first.texture is texture and first._target is framebuffer
    copies.release()


def test_a_view_of_another_format_is_copied_into_a_texture_of_that_format(gl_context):
    first = depth_target(TextureFormat.DEPTH24)
    second = depth_target(TextureFormat.DEPTH32_FLOAT)
    copy = OpaqueDepth(SIZE, SIZE)
    with _bound(first[0]):
        copy.capture(0, 0)
    assert copy.format == TextureFormat.DEPTH24
    with _bound(second[0]):
        copy.capture(0, 0)
    assert copy.format == TextureFormat.DEPTH32_FLOAT
    assert copy.blits == 2
    copy.release()


def _volume_frame(blit):
    """A volume behind an opaque box and its frame, with the depth copies the pass made"""
    from OpenGLContext.passes import renderpass
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.volumedata import VolumeData
    from OpenGLContext.testing.scenes import drawn_image, scene_context
    from tests.unit.test_volume_render_gl import opaque_box, uniform
    scene = [VolumeData(dimensions=(4, 4, 4), voxels=uniform(40)), opaque_box((1, 0, 0), 0.0),
             basenodes.Background(skyColor=[(0, 0, 0)])]
    with scene_context(scene, size=(64, 64), drawing={'opaqueDepthBlit': blit},
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        copies = list(renderpass.FLAT._opaque_depths.copies.values())  # noqa: SLF001 what the pass made
        return drawn_image(context).astype(int), sum(copy.blits for copy in copies), len(copies)


def test_a_frame_with_a_volume_blits_its_depth_and_draws_what_the_copy_draws(gl_context):
    blitted, blits, made = _volume_frame(True)
    copied, copies, _ = _volume_frame(False)
    assert made == 1
    assert blits >= 3
    assert copies == 0
    assert np.abs(blitted - copied).max() <= 1
