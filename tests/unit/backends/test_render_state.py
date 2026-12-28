"""Pipeline state: the immutable description, and the per-context cache that applies it.

The description cases need no API.  The cache cases run on desktop GL and on OpenGL ES against a
real offscreen context, and count the calls the cache makes by recording them on the binding the
backend was given (``backend.resource_kit.api``).
"""
import dataclasses

import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    BlendFactor, BlendOperation, BlendState, CompareFunction, CullMode, DepthState, FrontFace,
    PipelineDescription, PrimitiveTopology, ProgramDescription, ShaderStage, ShaderStageSource,
    TextureFormat,
)
from OpenGLContext.render.state import ColorMask, PipelineState, StencilOperation, StencilState
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

ALPHA = BlendState.same(BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)


class TestTheDescription:
    def test_equal_descriptions_are_equal_and_hash_alike(self):
        one = PipelineState(cull=CullMode.BACK, depth=DepthState())
        two = PipelineState(cull=CullMode.BACK, depth=DepthState())
        assert one == two and hash(one) == hash(two) and len({one, two}) == 1

    def test_each_field_makes_a_description_different(self):
        base = PipelineState()
        variants = [
            PipelineState(topology=PrimitiveTopology.LINE_LIST),
            PipelineState(cull=CullMode.FRONT),
            PipelineState(front_face=FrontFace.CW),
            PipelineState(depth=DepthState()),
            PipelineState(depth=DepthState(write=False)),
            PipelineState(depth=DepthState(compare=CompareFunction.LESS_EQUAL)),
            PipelineState(depth=DepthState(bias=2, slope_bias=1.0)),
            PipelineState(blend=ALPHA),
            PipelineState(color_mask=ColorMask.RED | ColorMask.ALPHA),
            PipelineState(attachment_masks=((1, ColorMask.NONE),)),
            PipelineState(stencil=StencilState()),
        ]
        assert all(variant != base for variant in variants)
        assert len({base, *variants}) == len(variants) + 1

    def test_a_description_cannot_be_changed(self):
        state = PipelineState()
        with pytest.raises(dataclasses.FrozenInstanceError):
            state.cull = CullMode.BACK  # type: ignore[misc]  # the assignment is the case

    def test_but_gives_a_changed_copy_and_leaves_the_original(self):
        state = PipelineState(cull=CullMode.BACK)
        other = state.but(blend=ALPHA)
        assert other.blend == ALPHA and other.cull is CullMode.BACK
        assert state.blend is None

    def test_but_of_the_same_changes_gives_the_same_object(self):
        state = PipelineState(cull=CullMode.BACK)
        assert state.but(blend=ALPHA) is state.but(blend=ALPHA)

    def test_but_refuses_a_field_the_description_lacks(self):
        with pytest.raises(TypeError, match='nothing'):
            PipelineState().but(nothing=1)

    def test_blend_same_sets_the_alpha_factors_as_glBlendFunc_does(self):
        blend = BlendState.same(BlendFactor.SRC_ALPHA, BlendFactor.ONE)
        assert (blend.alpha_source, blend.alpha_destination) == (BlendFactor.SRC_ALPHA, BlendFactor.ONE)

    def test_attachment_masks_are_a_sorted_tuple(self):
        with pytest.raises(ValueError, match='attachment'):
            PipelineState(attachment_masks=((2, ColorMask.NONE), (1, ColorMask.NONE)))

    def test_a_pipeline_description_is_made_from_it(self):
        program = ProgramDescription((ShaderStageSource(ShaderStage.VERTEX, 'v'),))
        state = PipelineState(
            topology=PrimitiveTopology.LINE_LIST, cull=CullMode.BACK, front_face=FrontFace.CW, blend=ALPHA,
            depth=DepthState(write=False))
        made = state.pipeline(program, color_formats=(TextureFormat.RGBA8_UNORM,),
                              depth_format=TextureFormat.DEPTH24)
        assert isinstance(made, PipelineDescription)
        assert (made.topology, made.cull, made.front_face, made.blend, made.depth) == (
            state.topology, state.cull, state.front_face, state.blend, state.depth)

    def test_a_pipeline_of_a_state_with_depth_needs_a_depth_format(self):
        with pytest.raises(ValueError, match='depth_format'):
            PipelineState(depth=DepthState()).pipeline(None)


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('state', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    return backend.resource_kit.api


@pytest.fixture
def cache(backend):
    return render_state.cache()


class Spy:
    """The state calls a block makes on a binding, by name."""

    NAMES = (
        'glEnable', 'glDisable', 'glDepthMask', 'glDepthFunc', 'glBlendFuncSeparate', 'glBlendEquationSeparate',
        'glCullFace', 'glFrontFace', 'glColorMask', 'glColorMaski', 'glPolygonOffset', 'glScissor',
        'glViewport', 'glStencilFuncSeparate', 'glStencilOpSeparate', 'glStencilMaskSeparate', 'glGetIntegerv',
        'glIsEnabled', 'glGetBooleanv', 'glGetBooleani_v', 'glGetFloatv',
    )

    def __init__(self, api, monkeypatch):
        self.calls = []
        for name in self.NAMES:
            real = getattr(api, name, None)
            if real is not None:
                monkeypatch.setattr(api, name, self.wrap(name, real))

    def wrap(self, name, real):
        def spy(*args):
            self.calls.append(name)
            return real(*args)
        return spy

    def writes(self):
        return [name for name in self.calls if not name.startswith(('glGet', 'glIs'))]

    def clear(self):
        self.calls.clear()


@pytest.fixture
def spy(api, monkeypatch):
    return Spy(api, monkeypatch)


def enabled(api, name):
    return bool(api.glIsEnabled(getattr(api, name)))


def integer(api, name):
    import numpy as np
    return int(np.ravel(api.glGetIntegerv(getattr(api, name)))[0])


class TestApplying:
    def test_a_state_is_what_the_context_then_has(self, cache, api):
        cache.apply(PipelineState(
            cull=CullMode.BACK, front_face=FrontFace.CW, depth=DepthState(write=False, compare=CompareFunction.LESS_EQUAL),
            blend=ALPHA))
        assert enabled(api, 'GL_CULL_FACE') and integer(api, 'GL_CULL_FACE_MODE') == api.GL_BACK
        assert integer(api, 'GL_FRONT_FACE') == api.GL_CW
        assert enabled(api, 'GL_DEPTH_TEST') and integer(api, 'GL_DEPTH_FUNC') == api.GL_LEQUAL
        assert not bool(api.glGetBooleanv(api.GL_DEPTH_WRITEMASK))
        assert enabled(api, 'GL_BLEND')
        assert integer(api, 'GL_BLEND_SRC_RGB') == api.GL_SRC_ALPHA
        assert integer(api, 'GL_BLEND_DST_ALPHA') == api.GL_ONE_MINUS_SRC_ALPHA

    def test_a_state_of_nothing_switches_the_features_off(self, cache, api):
        cache.apply(PipelineState(cull=CullMode.FRONT, depth=DepthState(), blend=ALPHA))
        cache.apply(PipelineState())
        assert not enabled(api, 'GL_CULL_FACE') and not enabled(api, 'GL_DEPTH_TEST') and not enabled(api, 'GL_BLEND')

    def test_a_polygon_offset_comes_from_the_depth_bias(self, cache, api):
        cache.apply(PipelineState(depth=DepthState(bias=3, slope_bias=1.5)))
        assert enabled(api, 'GL_POLYGON_OFFSET_FILL')
        assert float(api.glGetFloatv(api.GL_POLYGON_OFFSET_FACTOR)) == 1.5
        assert float(api.glGetFloatv(api.GL_POLYGON_OFFSET_UNITS)) == 3.0
        cache.apply(PipelineState(depth=DepthState()))
        assert not enabled(api, 'GL_POLYGON_OFFSET_FILL')

    def test_a_colour_mask_applies_to_every_attachment_and_overrides_to_one(self, cache, api):
        cache.apply(PipelineState(color_mask=ColorMask.RED | ColorMask.GREEN))
        assert api.glGetBooleanv(api.GL_COLOR_WRITEMASK).tolist() == [True, True, False, False]
        if not hasattr(api, 'glColorMaski'):
            pytest.skip('indexed colour masks need ES 3.2')
        cache.apply(PipelineState(attachment_masks=((1, ColorMask.NONE),)))
        assert api.glGetBooleani_v(api.GL_COLOR_WRITEMASK, 1).tolist() == [False] * 4
        assert api.glGetBooleani_v(api.GL_COLOR_WRITEMASK, 0).tolist() == [True] * 4

    def test_a_stencil_state_is_applied(self, cache, api):
        cache.apply(PipelineState(stencil=StencilState(
            compare=CompareFunction.EQUAL, reference=3, read_mask=0x0F, write_mask=0xF0,
            pass_operation=StencilOperation.REPLACE)))
        assert enabled(api, 'GL_STENCIL_TEST')
        assert integer(api, 'GL_STENCIL_FUNC') == api.GL_EQUAL and integer(api, 'GL_STENCIL_REF') == 3
        assert integer(api, 'GL_STENCIL_VALUE_MASK') == 0x0F and integer(api, 'GL_STENCIL_WRITEMASK') == 0xF0
        assert integer(api, 'GL_STENCIL_PASS_DEPTH_PASS') == api.GL_REPLACE
        cache.apply(PipelineState())
        assert not enabled(api, 'GL_STENCIL_TEST')


class TestTheRedundancyFilter:
    STATE = PipelineState(
        cull=CullMode.BACK, depth=DepthState(), blend=ALPHA, color_mask=ColorMask.ALL,
        stencil=StencilState(compare=CompareFunction.ALWAYS))

    def test_a_state_already_in_force_makes_no_call(self, cache, spy):
        cache.apply(self.STATE)
        spy.clear()
        cache.apply(self.STATE)
        cache.apply(PipelineState(
            cull=CullMode.BACK, depth=DepthState(), blend=ALPHA, color_mask=ColorMask.ALL,
            stencil=StencilState(compare=CompareFunction.ALWAYS)))
        assert spy.calls == []

    def test_a_change_of_one_field_makes_the_calls_of_that_field_only(self, cache, spy):
        cache.apply(self.STATE)
        spy.clear()
        cache.apply(self.STATE.but(depth=DepthState(write=False)))
        assert spy.writes() == ['glDepthMask']
        spy.clear()
        cache.apply(self.STATE.but(depth=DepthState(write=False), cull=CullMode.FRONT))
        assert spy.writes() == ['glCullFace']

    def test_blending_off_and_on_again_sets_the_function_once(self, cache, spy):
        cache.apply(self.STATE)
        cache.apply(self.STATE.but(blend=None))
        spy.clear()
        cache.apply(self.STATE)
        assert spy.writes() == ['glEnable']

    def test_a_new_blend_function_makes_one_call(self, cache, spy):
        cache.apply(self.STATE)
        spy.clear()
        cache.apply(self.STATE.but(blend=BlendState.same(BlendFactor.ONE, BlendFactor.ONE)))
        assert spy.writes() == ['glBlendFuncSeparate']

    def test_a_new_blend_equation_makes_one_call(self, cache, spy):
        cache.apply(self.STATE)
        spy.clear()
        cache.apply(self.STATE.but(blend=dataclasses.replace(ALPHA, operation=BlendOperation.MAX, alpha_operation=BlendOperation.MAX)))
        assert spy.writes() == ['glBlendEquationSeparate']

    def test_the_first_application_makes_every_call_since_nothing_is_known(self, cache, spy):
        cache.forget()
        cache.apply(self.STATE)
        assert {'glEnable', 'glDisable', 'glDepthMask', 'glBlendFuncSeparate', 'glCullFace', 'glFrontFace'} <= set(spy.writes())

    def test_forgetting_makes_the_next_application_issue_again(self, cache, spy):
        cache.apply(self.STATE)
        cache.forget()
        spy.clear()
        cache.apply(self.STATE)
        assert spy.writes() != []

    def test_the_single_field_calls_are_filtered_too(self, cache, spy):
        cache.apply(self.STATE)
        spy.clear()
        cache.set_cull(CullMode.BACK, FrontFace.CCW)
        cache.set_depth_write(True)
        cache.set_blend(ALPHA)
        cache.set_color_mask(ColorMask.ALL)
        assert spy.calls == []
        cache.set_depth_write(False)
        cache.set_cull(CullMode.NONE, FrontFace.CCW)
        assert spy.writes() == ['glDepthMask', 'glDisable']


class TestTheHookBeforeAChange:
    def test_the_hook_runs_before_the_first_call_of_a_change_and_not_for_none(self, cache, spy):
        events = []
        cache.apply(PipelineState(depth=DepthState()))
        cache.before_change = lambda: events.append(len(spy.calls))
        spy.clear()
        cache.apply(PipelineState(depth=DepthState()))
        assert events == []
        cache.apply(PipelineState(depth=DepthState(write=False), cull=CullMode.BACK))
        assert events and events[0] == 0

    def test_a_scissor_viewport_and_scope_call_it(self, cache):
        events = []
        cache.before_change = lambda: events.append(1)
        cache.set_viewport(0, 0, 4, 4)
        with cache.scissor(0, 0, 2, 2):
            pass
        assert len(events) >= 3
        cache.before_change = None


class TestAClearThatLeavesTheMasksAlone:
    """``clear_buffers`` opens the stencil write mask for the clear; the next application puts the state's own mask back."""

    STATE = PipelineState(
        depth=DepthState(write=True), stencil=StencilState(compare=CompareFunction.EQUAL, reference=1, write_mask=0))

    def test_a_stencil_clear_leaves_the_states_write_mask_to_the_next_application(self, cache, api):
        cache.apply(self.STATE)
        assert integer(api, 'GL_STENCIL_WRITEMASK') == 0
        cache.clear_buffers([], None, 0, False)
        cache.apply(self.STATE)
        assert integer(api, 'GL_STENCIL_WRITEMASK') == 0, 'the mask the clear opened is still open'

    def test_the_state_applied_again_after_any_clear_is_in_force(self, cache, api):
        cache.apply(self.STATE)
        cache.clear_buffers([(0, (0.0, 0.0, 0.0, 1.0))], 1.0, 0, False)
        cache.apply(self.STATE)
        assert integer(api, 'GL_STENCIL_WRITEMASK') == 0
        assert bool(api.glIsEnabled(api.GL_STENCIL_TEST))


class TestAChangeIsMadeAfterTheQueuedDraws:
    """A draw queued under one box, binding or viewport is made before the call that changes it."""

    @pytest.fixture
    def order(self, cache, api, monkeypatch):
        events = []
        for name in ('glScissor', 'glBindFramebuffer', 'glViewport', 'glEnable', 'glDisable'):
            real = getattr(api, name)
            monkeypatch.setattr(api, name, lambda *a, _n=name, _r=real: (events.append(_n), _r(*a))[1])
        cache.before_change = lambda: events.append('FLUSH')
        yield events
        cache.before_change = None

    def test_set_scissor_flushes_before_it_moves_the_box(self, cache, order):
        cache.set_scissor((1, 2, 3, 4))
        assert order.index('FLUSH') < order.index('glScissor')

    def test_a_scissor_scope_flushes_before_it_moves_the_box(self, cache, order):
        with cache.scissor(1, 2, 3, 4):
            first = order.index('glScissor')
            assert 'FLUSH' in order[:first]

    def test_binding_the_read_framebuffer_flushes_first(self, cache, order):
        cache.forget_framebuffers()
        cache.bind_read_framebuffer(0)
        cache.bind_read_framebuffer(0)
        assert order[:2] == ['FLUSH', 'glBindFramebuffer'] and order.count('glBindFramebuffer') == 1


class TestSnapshotsAndScopes:
    def test_the_snapshot_is_what_was_applied(self, cache):
        state = PipelineState(cull=CullMode.FRONT, front_face=FrontFace.CW, depth=DepthState(write=False), blend=ALPHA)
        cache.apply(state)
        assert cache.snapshot() == state

    def test_the_snapshot_of_a_forgotten_cache_reads_the_context(self, cache, spy):
        state = PipelineState(cull=CullMode.BACK, depth=DepthState(compare=CompareFunction.GREATER), blend=ALPHA)
        cache.apply(state)
        cache.forget()
        spy.clear()
        found = cache.snapshot()
        assert found.cull is CullMode.BACK and found.depth.compare is CompareFunction.GREATER
        assert found.blend.source is BlendFactor.SRC_ALPHA and found.depth.write
        assert 'glGetIntegerv' in spy.calls or 'glIsEnabled' in spy.calls
        assert spy.writes() == []

    def test_a_scope_applies_the_state_and_puts_the_previous_back(self, cache, api):
        before = PipelineState(cull=CullMode.BACK, depth=DepthState())
        cache.apply(before)
        with cache.scoped(PipelineState(blend=ALPHA, cull=CullMode.NONE)):
            assert enabled(api, 'GL_BLEND') and not enabled(api, 'GL_CULL_FACE') and not enabled(api, 'GL_DEPTH_TEST')
        assert cache.snapshot() == before
        assert not enabled(api, 'GL_BLEND') and enabled(api, 'GL_CULL_FACE') and enabled(api, 'GL_DEPTH_TEST')

    def test_a_scope_puts_the_state_back_when_the_block_raises(self, cache, api):
        before = PipelineState(depth=DepthState())
        cache.apply(before)
        with pytest.raises(RuntimeError), cache.scoped(PipelineState(blend=ALPHA)):
            raise RuntimeError('draw failed')
        assert not enabled(api, 'GL_BLEND') and enabled(api, 'GL_DEPTH_TEST')

    def test_a_scope_asks_the_context_nothing_where_the_state_is_known(self, cache, spy):
        cache.apply(PipelineState(depth=DepthState()))
        spy.clear()
        with cache.scoped(PipelineState(blend=ALPHA)):
            pass
        assert not [name for name in spy.calls if name.startswith(('glGet', 'glIs'))]

    def test_a_scope_of_the_same_state_makes_no_call(self, cache, spy):
        state = PipelineState(depth=DepthState(), cull=CullMode.BACK)
        cache.apply(state)
        spy.clear()
        with cache.scoped(state):
            pass
        assert spy.calls == []

    def test_a_scope_puts_back_the_depth_mask_a_switched_off_test_kept(self, cache, api):
        cache.apply(PipelineState(depth=DepthState(write=True)))
        cache.apply(PipelineState())
        with cache.scoped(PipelineState(depth=DepthState(write=False))):
            assert not bool(api.glGetBooleanv(api.GL_DEPTH_WRITEMASK))
        assert bool(api.glGetBooleanv(api.GL_DEPTH_WRITEMASK))

    def test_a_scope_puts_back_the_blend_function_a_switched_off_blend_kept(self, cache, api):
        cache.apply(PipelineState(blend=BlendState.same(BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)))
        cache.apply(PipelineState())
        with cache.scoped(PipelineState(blend=BlendState.same(BlendFactor.ONE, BlendFactor.ONE))):
            pass
        assert integer(api, 'GL_BLEND_SRC_RGB') == api.GL_SRC_ALPHA

    def test_scopes_nest(self, cache):
        outer = PipelineState(depth=DepthState())
        cache.apply(outer)
        with cache.scoped(outer.but(blend=ALPHA)):
            with cache.scoped(outer.but(cull=CullMode.BACK)):
                assert cache.snapshot().cull is CullMode.BACK and cache.snapshot().blend is None
            assert cache.snapshot().blend == ALPHA and cache.snapshot().cull is CullMode.NONE
        assert cache.snapshot() == outer


class TestScissorAndViewport:
    def test_a_scissor_scope_clips_and_puts_the_test_and_box_back(self, cache, api):
        import numpy as np
        with cache.scissor(2, 3, 10, 12):
            assert enabled(api, 'GL_SCISSOR_TEST')
            assert np.ravel(api.glGetIntegerv(api.GL_SCISSOR_BOX)).tolist() == [2, 3, 10, 12]
        assert not enabled(api, 'GL_SCISSOR_TEST')

    def test_a_scissor_scope_inside_another_restores_the_outer_box(self, cache, api):
        import numpy as np
        with cache.scissor(1, 1, 20, 20):
            with cache.scissor(5, 5, 4, 4):
                pass
            assert np.ravel(api.glGetIntegerv(api.GL_SCISSOR_BOX)).tolist() == [1, 1, 20, 20]
            assert enabled(api, 'GL_SCISSOR_TEST')

    def test_a_negative_size_is_clamped_to_nothing(self, cache, api):
        import numpy as np
        with cache.scissor(0, 0, -4, 5):
            assert np.ravel(api.glGetIntegerv(api.GL_SCISSOR_BOX)).tolist()[2] == 0

    def test_set_scissor_none_turns_the_test_off(self, cache, api):
        cache.set_scissor((1, 1, 4, 4))
        assert enabled(api, 'GL_SCISSOR_TEST')
        cache.set_scissor(None)
        assert not enabled(api, 'GL_SCISSOR_TEST')

    def test_a_viewport_is_set_and_read(self, cache):
        cache.set_viewport(1, 2, 16, 8)
        assert cache.viewport() == (1, 2, 16, 8)


class TestOwnership:
    def test_each_activation_has_a_cache_of_its_own(self, backend):
        mine = render_state.cache()
        with hidden_window('other', size=(16, 16), api=backend.api):
            theirs = render_state.cache()
        assert theirs is not mine

    def test_the_cache_is_the_same_object_each_ask(self, backend):
        assert render_state.cache() is render_state.cache()

    def test_a_thread_with_no_activation_gets_a_cache_of_its_own_that_knows_nothing(self, backend):
        import threading
        found = {}

        def other(name):
            first = render_state.cache()
            first._applied = object()  # noqa: SLF001 stands for what a call through the cache would have kept
            second = render_state.cache()
            found[name] = (first, second, second._applied)  # noqa: SLF001 read as the case states

        threads = [threading.Thread(target=other, args=(name,)) for name in ('a', 'b')]
        for thread in threads:
            thread.start()
            thread.join()
        assert found['a'][0] is found['a'][1], 'one cache for the thread, not one for each ask'
        assert found['a'][2] is None, 'what was kept is dropped at the next ask'
        assert found['a'][0] is not found['b'][0]
        assert found['a'][0] is not render_state.cache()


class TestTheCacheIsFoundWithoutAnImport:
    def test_finding_the_cache_executes_no_import_statement(self, monkeypatch):
        """Every draw asks for the cache, and an import statement in a function costs more where an import hook (PySide6's) is installed."""
        import builtins

        render_state.cache()
        imports = []
        real = builtins.__import__

        def counting(name, *args, **kwargs):
            imports.append(name)
            return real(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', counting)
        render_state.cache()
        assert imports == []
