"""Render targets and passes made through the backends, on desktop GL and on OpenGL ES.

The ops and error cases need no API.  The rest run on both APIs against a real offscreen context:
a target is made from textures and renderbuffers, a pass begins on it, and the results are read
back through the interface.  The few queries that check what the driver holds go through
``backend.resource_kit.api``, the binding the backend was given.
"""
import time

import numpy as np
import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import resources, targets
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    ColorOps, DepthOps, DepthState, DeviceUnavailable, FilterMode, LoadOp, StoreOp, TargetIncomplete, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage,
)
from OpenGLContext.render.state import ColorMask, PipelineState
from OpenGLContext.testing import conformance
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

RENDER = TextureUsage.SAMPLED | TextureUsage.RENDER
RED, GREEN, BLUE = (1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)


class TestTheOps:
    def test_a_colour_op_clears_to_opaque_black_and_stores(self):
        ops = ColorOps()
        assert (ops.load, ops.store, ops.clear) == (LoadOp.CLEAR, StoreOp.STORE, (0.0, 0.0, 0.0, 1.0))

    def test_a_depth_op_clears_to_the_far_plane_and_leaves_stencil(self):
        ops = DepthOps()
        assert (ops.load, ops.store, ops.clear, ops.stencil_clear) == (LoadOp.CLEAR, StoreOp.STORE, 1.0, None)

    def test_incomplete_keeps_the_status(self):
        error = TargetIncomplete('the target is incomplete', 'UNSUPPORTED')
        assert error.status == 'UNSUPPORTED' and 'incomplete' in str(error)


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('targets', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    return backend.resource_kit.api


@pytest.fixture
def cache(backend):
    return render_state.cache()


class Spy:
    """The calls a block makes on a binding, by name."""

    def __init__(self, api, monkeypatch, *names):
        self.calls = []
        for name in names:
            real = getattr(api, name, None)
            if real is not None:
                monkeypatch.setattr(api, name, self.wrap(name, real))

    def wrap(self, name, real):
        def spy(*args):
            self.calls.append(name)
            return real(*args)
        return spy

    def count(self, name):
        return self.calls.count(name)


def colour_texture(size=8, format=TextureFormat.RGBA8_UNORM, **shape):
    return resources.create_texture(TextureDescription(size, size, format, RENDER, **shape))


def one_colour(backend, size=8, format=TextureFormat.RGBA8_UNORM):
    """A target of one colour texture and a depth renderbuffer."""
    texture = colour_texture(size, format)
    depth = backend.create_renderbuffer(size, size, TextureFormat.DEPTH24)
    return backend.create_target([TextureTarget(texture)], TextureTarget(depth), 'test'), texture, depth


def pixel(target, x=0, y=0):
    return tuple(int(v) for v in target.read_color(x, y, 1, 1)[0, 0])


class TestBeginning:
    def test_a_clear_writes_the_clear_value_to_every_texel(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)], DepthOps()):
            pass
        assert np.all(target.read_color(0, 0, 8, 8) == [255, 0, 0, 255])

    def test_a_load_keeps_what_the_attachment_held(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=GREEN)], DepthOps()):
            pass
        with target.begin([ColorOps(load=LoadOp.LOAD)], DepthOps(load=LoadOp.LOAD)):
            pass
        assert pixel(target, 3, 3) == (0, 255, 0, 255)

    def test_no_ops_keep_every_attachment(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=BLUE)], DepthOps()):
            pass
        with target.begin():
            pass
        assert pixel(target) == (0, 0, 255, 255)

    def test_a_second_clear_replaces_the_first(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            pass
        with target.begin([ColorOps(clear=GREEN)]):
            pass
        assert pixel(target) == (0, 255, 0, 255)

    def test_a_clear_ignores_the_colour_mask_and_the_scissor(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        cache.apply(PipelineState(color_mask=ColorMask.RED))
        cache.set_scissor((0, 0, 2, 2))
        with target.begin([ColorOps(clear=(1.0, 1.0, 1.0, 1.0))]):
            pass
        assert np.all(target.read_color(0, 0, 8, 8) == 255)
        assert cache.scissor_test() and cache.snapshot().color_mask == ColorMask.RED

    def test_a_clear_ignores_a_depth_mask(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps()], DepthOps(clear=0.25)):
            pass
        cache.set_depth_write(False)
        with target.begin([ColorOps()], DepthOps(clear=0.75)):
            pass
        assert cache.snapshot().depth is None or cache.snapshot().depth.write is False
        if backend.api == 'gl':
            assert target.read_depth(0, 0)[0, 0] == pytest.approx(0.75, abs=1e-5)

    def test_one_op_is_every_colour_attachments(self, backend):
        first, second = colour_texture(), colour_texture()
        target = backend.create_target([TextureTarget(first), TextureTarget(second)])
        with target.begin([ColorOps(clear=GREEN)]):
            pass
        assert tuple(target.read_color(0, 0, 1, 1, attachment=0)[0, 0]) == (0, 255, 0, 255)
        assert tuple(target.read_color(0, 0, 1, 1, attachment=1)[0, 0]) == (0, 255, 0, 255)

    def test_each_colour_attachment_has_its_own_clear(self, backend):
        first, second = colour_texture(), colour_texture()
        target = backend.create_target([TextureTarget(first), TextureTarget(second)])
        with target.begin([ColorOps(clear=RED), ColorOps(clear=BLUE)]):
            pass
        assert tuple(target.read_color(0, 0, 1, 1, attachment=0)[0, 0]) == (255, 0, 0, 255)
        assert tuple(target.read_color(0, 0, 1, 1, attachment=1)[0, 0]) == (0, 0, 255, 255)

    def test_the_wrong_number_of_ops_is_refused(self, backend):
        target = backend.create_target([TextureTarget(colour_texture()), TextureTarget(colour_texture())])
        with pytest.raises(ValueError, match='colour ops'):
            target.begin([ColorOps(), ColorOps(), ColorOps()])

    def test_the_viewport_is_the_whole_target_unless_one_is_given(self, backend, cache):
        target, _texture, _depth = one_colour(backend, 8)
        with target.begin([ColorOps()]):
            assert cache.viewport() == (0, 0, 8, 8)
            with target.begin([ColorOps()], viewport=(1, 2, 3, 4)):
                assert cache.viewport() == (1, 2, 3, 4)
            assert cache.viewport() == (0, 0, 8, 8)

    def test_the_pass_sets_its_viewport_and_scissor(self, backend, cache):
        target, _texture, _depth = one_colour(backend, 8)
        with target.begin([ColorOps(clear=RED)]) as render:
            render.set_viewport(0, 0, 4, 4)
            assert cache.viewport() == (0, 0, 4, 4)
            render.set_scissor(0, 0, 2, 2)
            assert cache.scissor_test()
            render.clear(color=GREEN)
            render.clear_scissor()
            assert not cache.scissor_test()
        assert pixel(target, 1, 1) == (0, 255, 0, 255) and pixel(target, 5, 5) == (255, 0, 0, 255)


class TestClearingInAPass:
    def test_a_clear_in_a_pass_leaves_the_clear_values_of_the_context(self, backend, api):
        target, _texture, _depth = one_colour(backend)
        api.glClearColor(0.25, 0.5, 0.75, 1.0)
        with target.begin([ColorOps(clear=RED)], DepthOps()) as render:
            render.clear(color=GREEN, depth=1.0)
        assert tuple(float(v) for v in api.glGetFloatv(api.GL_COLOR_CLEAR_VALUE)) == (0.25, 0.5, 0.75, 1.0)
        assert pixel(target, 3, 3) == (0, 255, 0, 255)

    def test_a_clear_in_a_pass_clears_every_colour_attachment(self, backend):
        first, second = colour_texture(), colour_texture()
        target = backend.create_target([TextureTarget(first), TextureTarget(second)])
        with target.begin([ColorOps(clear=RED)]) as render:
            render.clear(color=BLUE)
        assert tuple(target.read_color(1, 1, 1, 1, attachment=1)[0, 0]) == (0, 0, 255, 255)

    def test_a_clear_in_a_pass_obeys_the_colour_mask(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]) as render:
            cache.apply(PipelineState(color_mask=ColorMask.BLUE | ColorMask.ALPHA))
            render.clear(color=(0.0, 1.0, 1.0, 1.0))
        assert pixel(target) == (255, 0, 255, 255)


class TestStencilAndAttachments:
    def test_a_stencil_clear_is_read_back_on_desktop_and_refused_on_es(self, backend):
        depth = backend.create_renderbuffer(4, 4, TextureFormat.DEPTH24_STENCIL8)
        target = backend.create_target([TextureTarget(colour_texture(4))], TextureTarget(depth))
        with target.begin([ColorOps()], DepthOps(clear=1.0, stencil_clear=7)):
            pass
        if backend.api == 'gles':
            with pytest.raises(DeviceUnavailable):
                target.read_stencil(0, 0)
            return
        assert np.all(target.read_stencil(0, 0, 4, 4) == 7)

    def test_one_colour_attachment_is_cleared_alone(self, backend):
        first, second = colour_texture(), colour_texture()
        target = backend.create_target([TextureTarget(first), TextureTarget(second)])
        with target.begin([ColorOps(clear=RED)]) as render:
            render.clear(color=BLUE, attachment=1)
        assert tuple(target.read_color(0, 0, 1, 1, attachment=0)[0, 0]) == (255, 0, 0, 255)
        assert tuple(target.read_color(0, 0, 1, 1, attachment=1)[0, 0]) == (0, 0, 255, 255)

    def test_the_framebuffer_name_is_there_once_a_pass_has_begun(self, backend, api):
        target, _texture, _depth = one_colour(backend)
        assert target.framebuffer == 0
        target.check()
        assert api.glIsFramebuffer(target.framebuffer)
        assert backend.window_target().framebuffer == 0
        assert backend.adopt_target(5).framebuffer == 5

    def test_the_window_reads_its_depth(self, backend):
        window = backend.window_target()
        with window.begin([ColorOps()], DepthOps(clear=0.5)):
            pass
        found = window.read_depth(0, 0, 2, 2)
        assert found.shape == (2, 2)
        assert float(found[0, 0]) == pytest.approx(0.5 if backend.api == 'gl' else 1.0, abs=1e-3)


class TestCopying:
    def test_a_target_copies_a_colour_attachment_into_a_texture(self, backend):
        target, _texture, _depth = one_colour(backend, 4)
        with target.begin([ColorOps(clear=RED)]):
            pass
        copy = colour_texture(4)
        target.copy_color(copy, 0, 0, 4, 4)
        assert np.all(copy.read(floats=False) == [255, 0, 0, 255])

    def test_the_window_copies_the_buffer_that_holds_the_frame(self, backend, api, cache):
        window = backend.window_target()
        with window.begin([ColorOps(clear=GREEN)]):
            pass
        copy = colour_texture(4)
        window.copy_color(copy, 0, 0, 4, 4)
        assert np.all(copy.read(floats=False) == [0, 255, 0, 255])
        assert cache.read_framebuffer() == 0

    def test_the_current_target_copies_what_is_bound(self, backend):
        target, _texture, _depth = one_colour(backend, 4)
        copy = colour_texture(4)
        with target.begin([ColorOps(clear=BLUE)]):
            backend.current_target().copy_color(copy, 0, 0, 4, 4)
        assert tuple(copy.read(floats=False)[2, 2]) == (0, 0, 255, 255)

    def test_a_copy_puts_the_read_buffer_of_a_framebuffer_back(self, backend, api, cache):
        target, _texture, _depth = one_colour(backend, 4)
        target.check()
        adopted = backend.adopt_target(target._fbo, 4, 4)
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, target._fbo)
        cache.forget_framebuffers()
        api.glReadBuffer(api.GL_COLOR_ATTACHMENT0)
        before = int(api.glGetIntegerv(api.GL_READ_BUFFER))
        adopted.copy_color(colour_texture(4), 0, 0, 4, 4)
        assert int(api.glGetIntegerv(api.GL_READ_BUFFER)) == before
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, 0)


class TestEnding:
    def test_the_binding_and_viewport_before_are_put_back(self, backend, cache, api):
        outer, _texture, _depth = one_colour(backend, 16)
        inner, _t2, _d2 = one_colour(backend, 8)
        with outer.begin([ColorOps()]):
            before = (cache.framebuffer(), cache.viewport())
            with inner.begin([ColorOps()]):
                assert cache.viewport() == (0, 0, 8, 8) and cache.framebuffer() != before[0]
            assert (cache.framebuffer(), cache.viewport()) == before
        assert cache.framebuffer() == 0
        assert int(np.ravel(api.glGetIntegerv(api.GL_DRAW_FRAMEBUFFER_BINDING))[0]) == 0

    def test_the_binding_is_put_back_when_the_block_raises(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        with pytest.raises(RuntimeError, match='drawing failed'):
            with target.begin([ColorOps()]):
                raise RuntimeError('drawing failed')
        assert cache.framebuffer() == 0

    def test_ending_twice_ends_once(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        render = target.begin([ColorOps()])
        render.end()
        other, _t, _d = one_colour(backend)
        with other.begin([ColorOps()]):
            render.end()
            assert cache.framebuffer() != 0

    def test_a_pass_ended_by_hand_puts_the_binding_back(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        render = target.begin([ColorOps()])
        assert cache.framebuffer() != 0
        render.end()
        assert cache.framebuffer() == 0

    def test_a_target_that_was_bound_through_the_api_is_found_and_put_back(self, backend, cache, api):
        outside, _texture, _depth = one_colour(backend)
        outside.check()
        name = outside._fbo
        api.glBindFramebuffer(api.GL_FRAMEBUFFER, name)
        cache.forget_framebuffers()
        target, _t, _d = one_colour(backend)
        with target.begin([ColorOps()]):
            pass
        assert cache.framebuffer() == name
        api.glBindFramebuffer(api.GL_FRAMEBUFFER, 0)

    def test_discarding_invalidates_on_es_and_is_ignored_on_desktop(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glInvalidateFramebuffer')
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(store=StoreOp.DISCARD)], DepthOps(store=StoreOp.DISCARD)):
            pass
        assert spy.count('glInvalidateFramebuffer') == (1 if backend.api == 'gles' else 0)

    def test_a_stored_attachment_is_not_invalidated(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glInvalidateFramebuffer')
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps()], DepthOps()):
            pass
        assert spy.count('glInvalidateFramebuffer') == 0


class TestAnAttachmentIsTheObjectAttached:
    """A name the driver hands out again names another texture, which the framebuffer has not got attached."""

    def test_a_new_texture_with_the_name_of_the_old_one_is_attached_again(self, backend, api, monkeypatch):
        target, old, _depth = one_colour(backend)
        with target.begin([ColorOps()]):
            pass
        new = colour_texture()
        api.glDeleteTextures(1, [new.id])
        new.id = old.id             # the driver gave the old name to the new texture
        spy = Spy(api, monkeypatch, 'glFramebufferTexture2D')
        target.set_color(0, TextureTarget(new))
        with target.begin([ColorOps()]):
            pass
        assert spy.count('glFramebufferTexture2D') == 1

    def test_the_same_texture_is_not_attached_again(self, backend, api, monkeypatch):
        target, texture, _depth = one_colour(backend)
        with target.begin([ColorOps()]):
            pass
        spy = Spy(api, monkeypatch, 'glFramebufferTexture2D')
        target.set_color(0, TextureTarget(texture))
        with target.begin([ColorOps()]):
            pass
        assert spy.count('glFramebufferTexture2D') == 0

    def test_a_new_renderbuffer_with_the_name_of_the_old_one_is_attached_again(self, backend, api, monkeypatch):
        target, _texture, old = one_colour(backend)
        with target.begin([ColorOps()], DepthOps()):
            pass
        new = backend.create_renderbuffer(8, 8, TextureFormat.DEPTH24)
        api.glDeleteRenderbuffers(1, [new.id])
        new.id = old.id
        spy = Spy(api, monkeypatch, 'glFramebufferRenderbuffer')
        target.set_depth(TextureTarget(new))
        with target.begin([ColorOps()], DepthOps()):
            pass
        assert spy.count('glFramebufferRenderbuffer') == 1


class TestSwitching:
    def test_a_pass_continues_on_another_target(self, backend, cache):
        first, _t1, _d1 = one_colour(backend, 8)
        second, _t2, _d2 = one_colour(backend, 4)
        with first.begin([ColorOps(clear=RED)]) as render:
            render.switch(second, [ColorOps(clear=GREEN)], DepthOps())
            assert cache.framebuffer() == second.framebuffer and cache.viewport() == (0, 0, 4, 4)
            assert render.target is second
        assert cache.framebuffer() == 0
        assert pixel(first) == (255, 0, 0, 255) and pixel(second) == (0, 255, 0, 255)

    def test_a_switch_puts_back_what_the_pass_found_when_it_began(self, backend, cache):
        outer, _t0, _d0 = one_colour(backend, 16)
        first, _t1, _d1 = one_colour(backend, 8)
        second, _t2, _d2 = one_colour(backend, 4)
        with outer.begin([ColorOps()]):
            before = (cache.framebuffer(), cache.viewport())
            with first.begin([ColorOps()]) as render:
                render.switch(second, [ColorOps()])
            assert (cache.framebuffer(), cache.viewport()) == before

    def test_a_switch_binds_once_and_does_not_restore_between_targets(self, backend, api, monkeypatch):
        first, _t1, _d1 = one_colour(backend)
        second, _t2, _d2 = one_colour(backend)
        first.check()
        second.check()
        spy = Spy(api, monkeypatch, 'glBindFramebuffer')
        with first.begin([ColorOps()]) as render:
            render.switch(second, [ColorOps()])
        assert spy.count('glBindFramebuffer') == 3      # first, second, and the binding before back
        spy.calls.clear()
        with first.begin([ColorOps()]):
            pass
        with second.begin([ColorOps()]):
            pass
        assert spy.count('glBindFramebuffer') == 4

    def test_a_switch_to_the_same_target_clears_it_again(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]) as render:
            render.switch(target, [ColorOps(clear=BLUE)])
        assert pixel(target) == (0, 0, 255, 255)

    def test_a_switch_of_an_ended_pass_is_refused(self, backend):
        target, _texture, _depth = one_colour(backend)
        render = target.begin([ColorOps()])
        render.end()
        with pytest.raises(RuntimeError, match='ended'):
            render.switch(target, [ColorOps()])

    def test_a_switch_to_an_incomplete_target_leaves_the_pass_where_it_was(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        empty = backend.create_target([], None, 'empty')
        with target.begin([ColorOps()]) as render:
            with pytest.raises(TargetIncomplete):
                render.switch(empty, [])
            assert render.target is target
        assert cache.framebuffer() == 0

    def test_the_discarded_attachments_are_invalidated_when_the_pass_moves_on(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glInvalidateFramebuffer')
        first, _t1, _d1 = one_colour(backend)
        second, _t2, _d2 = one_colour(backend)
        with first.begin([ColorOps(store=StoreOp.DISCARD)]) as render:
            render.switch(second, [ColorOps()])
            assert spy.count('glInvalidateFramebuffer') == (1 if backend.api == 'gles' else 0)


class TestTheCost:
    def test_a_pass_asks_the_driver_nothing_once_the_frame_has_asked(self, backend, api, cache, monkeypatch):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps()], DepthOps()):
            pass
        spy = Spy(api, monkeypatch, 'glGetIntegerv', 'glIsEnabled', 'glGetBooleanv', 'glCheckFramebufferStatus',
                  'glGenFramebuffers', 'glFramebufferTexture2D', 'glFramebufferRenderbuffer')
        for _ in range(5):
            with target.begin([ColorOps()], DepthOps()):
                pass
        assert spy.calls == []

    def test_the_first_pass_of_a_frame_asks_for_the_binding_once(self, backend, api, cache, monkeypatch):
        target, _texture, _depth = one_colour(backend)
        target.check()
        cache.forget_framebuffers()
        spy = Spy(api, monkeypatch, 'glGetIntegerv')
        for _ in range(3):
            with target.begin([ColorOps()]):
                pass
        assert spy.count('glGetIntegerv') == 3   # draw, read and viewport, asked for once

    def test_completeness_is_checked_once_and_again_when_a_texture_changes(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glCheckFramebufferStatus')
        target, _texture, _depth = one_colour(backend)
        for _ in range(3):
            with target.begin([ColorOps()]):
                pass
        assert spy.count('glCheckFramebufferStatus') == 1
        target.set_color(0, TextureTarget(colour_texture()))
        with target.begin([ColorOps()]):
            pass
        assert spy.count('glCheckFramebufferStatus') == 2

    def test_another_layer_of_the_same_texture_is_not_checked_again(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glCheckFramebufferStatus', 'glFramebufferTextureLayer')
        layers = colour_texture(8, layers=3)
        target = backend.create_target([TextureTarget(layers, 0, 0)])
        for layer in range(3):
            target.set_color(0, TextureTarget(layers, 0, layer))
            with target.begin([ColorOps()]):
                pass
        assert spy.count('glCheckFramebufferStatus') == 1 and spy.count('glFramebufferTextureLayer') == 3

    def test_the_same_attachment_is_attached_once(self, backend, api, monkeypatch):
        spy = Spy(api, monkeypatch, 'glFramebufferTexture2D')
        target, texture, _depth = one_colour(backend)
        for _ in range(3):
            target.set_color(0, TextureTarget(texture))
            with target.begin([ColorOps()]):
                pass
        assert spy.count('glFramebufferTexture2D') == 1


class TestTheSets:
    def test_each_layer_of_an_array_texture_is_drawn_into_alone(self, backend):
        layers = colour_texture(4, layers=3)
        target = backend.create_target([TextureTarget(layers, 0, 0)])
        for layer, colour in enumerate((RED, GREEN, BLUE)):
            target.set_color(0, TextureTarget(layers, 0, layer))
            with target.begin([ColorOps(clear=colour)]):
                pass
        wanted = [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]
        assert [tuple(layers.read(layer=layer, floats=False)[0, 0]) for layer in range(3)] == wanted

    def test_each_face_of_a_cube_map_is_drawn_into_alone(self, backend):
        cube = colour_texture(4, layers=6, cube=True)
        target = backend.create_target([TextureTarget(cube, 0, 0)])
        for face in range(6):
            target.set_color(0, TextureTarget(cube, 0, face))
            with target.begin([ColorOps(clear=(face / 5.0, 0.0, 0.0, 1.0))]):
                pass
        assert [int(cube.read(layer=face, floats=False)[0, 0, 0]) for face in range(6)] == [0, 51, 102, 153, 204, 255]

    def test_a_mip_level_is_drawn_into_alone(self, backend):
        texture = colour_texture(8, mip_levels=3)
        target = backend.create_target([TextureTarget(texture, 2, 0)])
        assert (target.width, target.height) == (2, 2)
        with target.begin([ColorOps(clear=RED)]):
            pass
        assert tuple(texture.read(level=2, floats=False)[0, 0]) == (255, 0, 0, 255)

    def test_a_depth_texture_alone_is_a_target(self, backend):
        depth = resources.create_texture(TextureDescription(
            8, 8, TextureFormat.DEPTH24, RENDER))
        target = backend.create_target([], TextureTarget(depth))
        with target.begin([], DepthOps(clear=0.5)):
            pass
        assert target.read_depth(0, 0).shape == (1, 1)

    def test_a_depth_layer_of_an_array_is_a_target(self, backend):
        depth = resources.create_texture(TextureDescription(
            8, 8, TextureFormat.DEPTH24, RENDER, layers=2))
        target = backend.create_target([], TextureTarget(depth, 0, 1))
        with target.begin([], DepthOps()):
            pass
        target.set_depth(TextureTarget(depth, 0, 0))
        with target.begin([], DepthOps()):
            pass
        assert target.depth.layer == 0

    def test_a_depth_target_reads_its_depth_back(self, backend):
        depth = resources.create_texture(TextureDescription(8, 8, TextureFormat.DEPTH24, RENDER))
        target = backend.create_target([], TextureTarget(depth))
        with target.begin([], DepthOps(clear=0.25)):
            pass
        assert target.read_depth(0, 0, 2, 2).shape == (2, 2)
        assert float(target.read_depth(3, 3)[0, 0]) == pytest.approx(0.25, abs=1e-4)

    def test_an_attachment_can_be_taken_away(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps()], DepthOps()):
            pass
        target.set_depth(None)
        with target.begin([ColorOps()]):
            pass
        assert target.depth is None

    def test_a_colour_attachment_that_does_not_exist_is_refused(self, backend):
        target, texture, _depth = one_colour(backend)
        with pytest.raises(IndexError):
            target.set_color(3, TextureTarget(texture))

    def test_a_renderbuffer_has_the_shape_of_a_texture(self, backend):
        buffer = backend.create_renderbuffer(6, 5, TextureFormat.DEPTH24)
        assert (buffer.width, buffer.height, buffer.format, buffer.samples) == (6, 5, TextureFormat.DEPTH24, 1)
        assert TextureTarget(buffer).size == (6, 5)
        buffer.delete()
        buffer.delete()

    def test_a_multisampled_renderbuffer_is_made(self, backend):
        buffer = backend.create_renderbuffer(8, 8, TextureFormat.RGBA8_UNORM, samples=4)
        assert buffer.samples == 4
        target = backend.create_target([TextureTarget(buffer)])
        with target.begin([ColorOps()]):
            pass

    def test_a_format_the_api_cannot_store_is_refused(self, backend):
        with pytest.raises(DeviceUnavailable):
            backend.create_renderbuffer(4, 4, TextureFormat.BGRA8_UNORM)


class TestIncompleteTargets:
    def test_a_target_with_nothing_attached_names_the_status(self, backend):
        target = backend.create_target([], None, 'empty')
        with pytest.raises(TargetIncomplete, match='empty') as raised:
            target.begin([])
        assert raised.value.status == 'FRAMEBUFFER_INCOMPLETE_MISSING_ATTACHMENT'

    def test_a_depth_texture_as_colour_is_incomplete(self, backend):
        depth = resources.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH24, RENDER))
        target = backend.create_target([TextureTarget(depth)], None, 'wrong')
        with pytest.raises(TargetIncomplete) as raised:
            target.check()
        assert raised.value.status == 'FRAMEBUFFER_INCOMPLETE_ATTACHMENT'

    def test_an_incomplete_begin_leaves_the_binding_as_it_was(self, backend, cache):
        target = backend.create_target([], None)
        with pytest.raises(TargetIncomplete):
            target.begin([])
        assert cache.framebuffer() == 0

    def test_fixing_the_attachments_makes_the_target_usable(self, backend):
        target = backend.create_target([], None)
        with pytest.raises(TargetIncomplete):
            target.check()
        target.set_color(0, TextureTarget(colour_texture()))
        with target.begin([ColorOps(clear=RED)]):
            pass
        assert pixel(target) == (255, 0, 0, 255)


class TestTheWindow:
    def test_the_window_is_cleared_and_read(self, backend):
        window = backend.window_target()
        with window.begin([ColorOps(clear=GREEN)], DepthOps()):
            pass
        assert tuple(window.read_color(0, 0, 1, 1)[0, 0]) == (0, 255, 0, 255)

    def test_the_window_target_is_one_object_for_the_context(self, backend):
        assert backend.window_target() is backend.window_target()

    def test_the_window_keeps_the_viewport_it_had(self, backend, cache):
        cache.set_viewport(0, 0, 20, 10)
        with backend.window_target().begin([ColorOps()]):
            assert cache.viewport() == (0, 0, 20, 10)

    def test_a_pass_on_the_window_brings_it_back_from_a_target(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            with backend.window_target().begin([ColorOps(clear=BLUE)]):
                assert cache.framebuffer() == 0
            assert cache.framebuffer() != 0
        assert tuple(backend.window_target().read_color(0, 0, 1, 1)[0, 0]) == (0, 0, 255, 255)

    def test_the_window_can_be_given_a_framebuffer_of_its_own(self, backend, cache, api):
        target, _texture, _depth = one_colour(backend)
        target.check()
        cache.default_framebuffer = target._fbo
        try:
            with backend.window_target().begin([ColorOps(clear=RED)]):
                assert cache.framebuffer() == target._fbo
            assert pixel(target) == (255, 0, 0, 255)
        finally:
            cache.default_framebuffer = 0

    def test_the_current_target_is_what_is_bound(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            here = backend.current_target()
            with backend.window_target().begin([ColorOps()]):
                pass
            with here.begin([ColorOps(load=LoadOp.LOAD)]):
                assert cache.framebuffer() == target._fbo

    def test_an_adopted_framebuffer_is_drawn_into_and_not_deleted(self, backend, api):
        target, texture, _depth = one_colour(backend)
        target.check()
        adopted = backend.adopt_target(target._fbo, 8, 8)
        with adopted.begin([ColorOps(clear=BLUE)]):
            pass
        adopted.delete()
        assert api.glIsFramebuffer(target._fbo)
        assert pixel(target) == (0, 0, 255, 255)

    def test_the_attachments_of_the_window_are_not_the_engines_to_change(self, backend):
        with pytest.raises(TypeError):
            backend.window_target().set_depth(None)

    def test_a_clear_in_the_middle_of_a_pass_clears_the_target_bound(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            backend.clear(color=GREEN, depth=1.0)
        assert pixel(target, 2, 2) == (0, 255, 0, 255)


class TestReading:
    def test_a_rectangle_reads_bottom_row_first(self, backend):
        target, _texture, _depth = one_colour(backend, 4)
        with target.begin([ColorOps(clear=RED)]) as render:
            render.set_scissor(0, 0, 4, 1)
            render.clear(color=GREEN)
        rows = target.read_color(0, 0, 4, 4)
        assert tuple(rows[0, 0]) == (0, 255, 0, 255) and tuple(rows[3, 0]) == (255, 0, 0, 255)

    def test_floats_are_the_bytes_over_255(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=(1.0, 0.0, 0.0, 1.0))]):
            pass
        found = target.read_color(0, 0, 1, 1, floats=True)
        assert found.dtype == np.float32 and tuple(found[0, 0]) == (1.0, 0.0, 0.0, 1.0)

    def test_a_float_attachment_reads_its_floats(self, backend):
        target, _texture, _depth = one_colour(backend, 4, TextureFormat.RGBA16_FLOAT)
        with target.begin([ColorOps(clear=(2.5, 0.5, 0.0, 1.0))]):
            pass
        found = target.read_color(0, 0, 1, 1)
        assert found.dtype == np.float32 and tuple(found[0, 0]) == (2.5, 0.5, 0.0, 1.0)

    def test_the_binding_is_put_back_after_a_read(self, backend, cache):
        target, _texture, _depth = one_colour(backend)
        target.read_color(0, 0, 1, 1)
        assert cache.framebuffer() == 0 and cache.read_framebuffer() == 0

    def test_depth_reads_as_far_without_a_readable_depth(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps()], DepthOps(clear=0.5)):
            pass
        found = target.read_depth(0, 0)
        assert found.shape == (1, 1)
        assert float(found[0, 0]) == pytest.approx(0.5 if backend.api == 'gl' else 1.0, abs=1e-4)

    def test_points_are_read_without_waiting_and_in_order(self, backend):
        target, _texture, _depth = one_colour(backend, 4)
        with target.begin([ColorOps(clear=RED)]) as render:
            render.set_scissor(1, 1, 1, 1)
            render.clear(color=GREEN)
        read = target.read_points([(1, 1), (0, 0), (3, 3)])
        found = read.result()
        assert len(found) == 1 and found[0].dtype == np.uint8
        assert found[0].tolist() == [[0, 255, 0, 255], [255, 0, 0, 255], [255, 0, 0, 255]]

    def test_a_point_read_says_when_it_is_ready(self, backend):
        target, _texture, _depth = one_colour(backend)
        read = target.read_points([(0, 0)])
        deadline = time.monotonic() + 10.0         # a fence signals when the GPU gets to it, which a busy machine delays
        while not read.ready() and time.monotonic() < deadline:
            time.sleep(0.001)
        assert read.ready()
        read.result()

    def test_a_point_read_of_two_attachments_and_depth(self, backend):
        ids = colour_texture(4)
        scene = colour_texture(4)
        depth = resources.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH24, RENDER))
        target = backend.create_target([TextureTarget(scene), TextureTarget(ids)], TextureTarget(depth))
        with target.begin([ColorOps(clear=RED), ColorOps(clear=(0.0, 0.0, 0.0, 0.0))], DepthOps(clear=0.5)):
            pass
        found = target.read_points([(1, 2), (3, 0)], color=1, depth=True).result()
        assert found[0].tolist() == [[0, 0, 0, 0], [0, 0, 0, 0]]
        assert found[1].shape == (2, 1) and found[1].dtype == np.float32
        assert float(found[1][0, 0]) == pytest.approx(0.5, abs=1e-4)

    def test_points_of_depth_alone(self, backend):
        depth = resources.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH24, RENDER))
        target = backend.create_target([], TextureTarget(depth))
        with target.begin([], DepthOps(clear=0.25)):
            pass
        found = target.read_points([(0, 0)], color=None, depth=True).result()
        assert len(found) == 1 and float(found[0][0, 0]) == pytest.approx(0.25, abs=1e-4)

    def test_a_point_outside_the_target_is_refused(self, backend):
        target, _texture, _depth = one_colour(backend, 4)
        with pytest.raises(ValueError, match='outside'):
            target.read_points([(4, 0)])

    def test_a_released_read_gives_its_buffers_back(self, backend):
        target, _texture, _depth = one_colour(backend)
        target.read_points([(0, 0)]).release()
        assert len(target._pool) == 1
        again = target.read_points([(1, 1)])
        assert target._pool == []
        again.result()
        assert len(target._pool) == 1

    def test_a_result_asked_for_twice_is_refused(self, backend):
        target, _texture, _depth = one_colour(backend)
        read = target.read_points([(0, 0)])
        read.result()
        with pytest.raises(RuntimeError):
            read.result()


class TestBlitting:
    def test_colour_is_copied_to_another_target(self, backend):
        source, _t1, _d1 = one_colour(backend, 4)
        destination, _t2, _d2 = one_colour(backend, 4)
        with source.begin([ColorOps(clear=RED)]):
            pass
        source.blit(destination)
        assert np.all(destination.read_color(0, 0, 4, 4) == [255, 0, 0, 255])

    def test_a_blit_scales_between_rectangles(self, backend):
        source, _t1, _d1 = one_colour(backend, 4)
        destination, _t2, _d2 = one_colour(backend, 8)
        with source.begin([ColorOps(clear=GREEN)]):
            pass
        source.blit(destination, target=(0, 0, 8, 8), filter=FilterMode.LINEAR)
        assert np.all(destination.read_color(0, 0, 8, 8) == [0, 255, 0, 255])

    def test_a_blit_to_the_window(self, backend):
        source, _t1, _d1 = one_colour(backend, 4)
        with source.begin([ColorOps(clear=BLUE)]):
            pass
        source.blit(backend.window_target(), target=(0, 0, 4, 4))
        assert tuple(backend.window_target().read_color(1, 1, 1, 1)[0, 0]) == (0, 0, 255, 255)

    def test_the_scissor_does_not_clip_a_blit_and_stays_on(self, backend, cache):
        source, _t1, _d1 = one_colour(backend, 4)
        destination, _t2, _d2 = one_colour(backend, 4)
        with source.begin([ColorOps(clear=RED)]):
            pass
        cache.set_scissor((0, 0, 1, 1))
        source.blit(destination)
        assert cache.scissor_test()
        cache.set_scissor(None)
        assert np.all(destination.read_color(0, 0, 4, 4) == [255, 0, 0, 255])

    def test_the_bindings_are_put_back_after_a_blit(self, backend, cache):
        source, _t1, _d1 = one_colour(backend, 4)
        destination, _t2, _d2 = one_colour(backend, 4)
        source.blit(destination)
        assert (cache.framebuffer(), cache.read_framebuffer()) == (0, 0)

    def test_depth_is_copied_where_asked(self, backend):
        if backend.api == 'gles':
            pytest.skip('ES cannot read the copy back')
        source, _t1, _d1 = one_colour(backend, 4)
        destination, _t2, _d2 = one_colour(backend, 4)
        with source.begin([ColorOps()], DepthOps(clear=0.25)):
            pass
        source.blit(destination, color=False, depth=True)
        assert float(destination.read_depth(0, 0)[0, 0]) == pytest.approx(0.25, abs=1e-4)


class TestLifetime:
    def test_deleting_frees_the_framebuffer_and_is_safe_twice(self, backend, api):
        target, _texture, _depth = one_colour(backend)
        target.check()
        name = target._fbo
        assert api.glIsFramebuffer(name)
        target.delete()
        assert not api.glIsFramebuffer(name)
        target.delete()

    def test_deleting_the_bound_target_leaves_the_default_bound(self, backend, cache, api):
        target, _texture, _depth = one_colour(backend)
        target.begin([ColorOps()])
        target.delete()
        assert cache.framebuffer() == 0

    def test_a_deleted_target_makes_its_framebuffer_again_when_used(self, backend, api):
        target, _texture, _depth = one_colour(backend)
        target.check()
        first = target._fbo
        target.delete()
        with target.begin([ColorOps(clear=RED)]):
            pass
        assert api.glIsFramebuffer(target._fbo) and pixel(target) == (255, 0, 0, 255)
        assert first == 0 or target._fbo != 0

    def test_a_target_deleted_with_its_attachments_left_leaves_them_alone(self, backend):
        target, texture, depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            pass
        target.delete()
        assert tuple(texture.read(floats=False)[0, 0]) == (255, 0, 0, 255)
        depth.delete()

    def test_a_second_context_makes_framebuffers_of_its_own(self, backend):
        mine, _t, _d = one_colour(backend)
        mine.check()
        with hidden_window('targets-two', size=(16, 16), api=backend.api):
            other_backend = render_backend.current_gl()
            theirs, _t2, _d2 = one_colour(other_backend)
            with theirs.begin([ColorOps(clear=GREEN)]):
                pass
            assert pixel(theirs) == (0, 255, 0, 255)
            theirs.delete()


class TestFences:
    def test_a_fence_is_reached(self, backend):
        fence = backend.create_fence()
        assert fence.wait(5.0) and fence.ready()
        fence.delete()
        fence.delete()
        assert fence.ready()

    def test_a_fence_after_work_is_reached_once_the_gpu_finishes(self, backend):
        target, _texture, _depth = one_colour(backend)
        with target.begin([ColorOps(clear=RED)]):
            pass
        fence = backend.create_fence()
        assert fence.wait(5.0)
        fence.delete()


class TestTimerQueries:
    def test_desktop_times_the_gpu_and_es_does_not(self, backend):
        assert backend.timer_queries_available() == (backend.api == 'gl')

    def test_a_query_measures_a_pass(self, backend):
        if backend.api == 'gles':
            with pytest.raises(DeviceUnavailable):
                backend.create_timer_queries(2)
            return
        queries = backend.create_timer_queries(2)
        target, _texture, _depth = one_colour(backend)
        queries[0].begin()
        with target.begin([ColorOps(clear=RED)]):
            pass
        queries[0].end()
        assert queries[0].nanoseconds() >= 0 and queries[0].ready()
        backend.delete_timer_queries(queries)


class TestOcclusionQueries:
    def test_both_apis_answer_whether_samples_passed(self, backend):
        assert backend.occlusion_queries_available()

    def test_a_query_around_a_draw_passes_and_one_around_nothing_does_not(self, backend):
        scene = conformance.Scene(backend)
        drawn, empty = backend.create_occlusion_queries(2)
        with scene.target.begin([ColorOps(clear=RED)]):
            backend.use_program(scene.program.id)
            drawn.begin()
            scene.mesh.draw()
            drawn.end()
            empty.begin()
            empty.end()
        backend.finish()
        assert drawn.ready() and empty.ready()
        assert drawn.passed() is True
        assert empty.passed() is False
        backend.delete_occlusion_queries([drawn, empty])

    def test_a_draw_behind_the_depth_passes_no_sample(self, backend, cache):
        scene = conformance.Scene(backend)
        (hidden,) = backend.create_occlusion_queries(1)
        depth = backend.create_renderbuffer(scene.size, scene.size, TextureFormat.DEPTH24)
        target = backend.create_target([TextureTarget(scene.texture)], TextureTarget(depth), 'occluded')
        with target.begin([ColorOps(clear=RED)], DepthOps(clear=0.0)):
            backend.use_program(scene.program.id)
            cache.apply(PipelineState(depth=DepthState()))
            hidden.begin()
            scene.mesh.draw()
            hidden.end()
        backend.finish()
        assert hidden.passed() is False
        cache.apply(PipelineState())
        backend.delete_occlusion_queries([hidden])

    def test_deleting_no_queries_makes_no_call(self, backend, monkeypatch):
        spy = Spy(backend.resource_kit.api, monkeypatch, 'glDeleteQueries')
        backend.delete_occlusion_queries([])
        assert spy.count('glDeleteQueries') == 0

    def test_the_module_functions_use_the_current_backend(self, backend):
        assert targets.occlusion_queries_available()
        queries = targets.create_occlusion_queries(3)
        assert len(queries) == 3
        targets.delete_occlusion_queries(queries)


class TestTheModuleFunctions:
    def test_they_make_objects_on_the_current_backend(self, backend):
        buffer = targets.create_renderbuffer(4, 4, TextureFormat.DEPTH24)
        target = targets.create_target([TextureTarget(colour_texture(4))], TextureTarget(buffer))
        with target.begin([ColorOps(clear=RED)]):
            targets.clear(color=BLUE)
        assert pixel(target) == (0, 0, 255, 255)
        assert targets.window_target() is backend.window_target()
        assert targets.current_target().width == 0
        targets.create_fence().delete()
        assert targets.timer_queries_available() == (backend.api == 'gl')
