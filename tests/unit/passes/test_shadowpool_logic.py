"""Headless tests for the cascade count and the shadow maps' allocation (no GL).

:meth:`ShadowPlanner.effectiveCascades` (the frame-rate and VRAM adaptive directional cascade count) and
:class:`ShadowMaps` (lazy allocation and release) run over a fake pass, so they need no context. The GL depth
textures they hand out are covered in test_shadowmap_gl.py.
"""
import pytest

from OpenGLContext.passes import shadowcascades
from OpenGLContext.passes.glshadows import Shadows
from OpenGLContext.passes.shadowplan import ShadowPlanner
from OpenGLContext.passes.shadowmap import ShadowMapArray
from OpenGLContext.passes.shadowmap import ShadowMapCubeArray


class FakeProg:
    MAX_CASCADES = 4
    MAX_SHADOW_LIGHTS = 4


class Caps:
    def __init__(self, vram):
        self.total_vram_mb = vram


class FrameCounter:
    def __init__(self, fps):
        self._fps = fps

    def recentFps(self):
        return self._fps


class Ctx:
    def __init__(self, fps):
        self.frameCounter = FrameCounter(fps)


class Pass:
    """What the planner and the maps read of the pass that owns them."""

    def __init__(self, shadow_cascades=4, adaptive=False, fps=0.0):
        self.shadow_cascades = shadow_cascades
        self.shadow_cascades_adaptive = adaptive
        self.shader_program = FakeProg()
        self.shadow_resolution = 1024
        self.shadow_cube_resolution = 512
        self.context = Ctx(fps)


def _cascade(vram=8000, shadow_cascades=4, adaptive=False, fps=0.0):
    planner = ShadowPlanner(Pass(shadow_cascades, adaptive, fps))
    planner.caps = Caps(vram) if vram is not None else None
    return planner


def _effective(planner):
    return planner.effectiveCascades(FakeProg.MAX_CASCADES)


def _cap(planner):
    return planner._vramCascadeCap(FakeProg.MAX_CASCADES)  # noqa: SLF001 the budget alone, apart from the frame rate


class TestVramCascadeCap:
    def test_unknown_vram_is_conservative(self):
        assert _cap(_cascade(vram=None)) == 2
        assert _cap(_cascade(vram=0)) == 2

    def test_small_vram_single_cascade(self):
        assert _cap(_cascade(vram=2000)) == 1

    def test_medium_vram_two_cascades(self):
        assert _cap(_cascade(vram=4000)) == 2

    def test_large_vram_full_budget(self):
        assert _cap(_cascade(vram=8000, shadow_cascades=4)) == 4


class TestEffectiveCascades:
    def test_env_pin_overrides_probe(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '3')
        assert _effective(_cascade(adaptive=True, fps=200)) == 3

    def test_env_pin_clamped_to_max(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '99')
        assert _effective(_cascade()) == FakeProg.MAX_CASCADES

    def test_non_integer_env_pin_ignored(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', 'lots')
        # falls through to the computed value (non-adaptive -> clamped budget)
        assert _effective(_cascade(adaptive=False)) == 4

    def test_non_adaptive_returns_clamped_budget(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_SHADOW_CASCADES', raising=False)
        c = _cascade(vram=8000, shadow_cascades=3, adaptive=False)
        assert _effective(c) == 3

    def test_low_fps_sheds_a_cascade(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_SHADOW_CASCADES', raising=False)
        c = _cascade(vram=8000, adaptive=True, fps=50.0)
        c._cascade_count.count = 3
        c._cascade_count._cooldown = 5
        result = _effective(c)
        assert result == 2                      # shed one from the effective 3
        assert c._cascade_count._cooldown == shadowcascades.COOLDOWN
        assert c._cascade_count._streak == 0

    def test_high_fps_ramps_up_after_sustained_headroom(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_SHADOW_CASCADES', raising=False)
        c = _cascade(vram=8000, adaptive=True, fps=200.0)
        c._cascade_count.count = 1
        # one frame short of the streak: still 1, streak incremented
        c._cascade_count._streak = shadowcascades.UP_FRAMES - 1
        assert _effective(c) == 2      # earns a cascade this frame

    def test_steady_fps_holds_and_resets_streak(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_SHADOW_CASCADES', raising=False)
        c = _cascade(vram=8000, adaptive=True, fps=75.0)   # between down and up
        c._cascade_count.count = 2
        c._cascade_count._streak = 10
        assert _effective(c) == 2
        assert c._cascade_count._streak == 0


# --------------------------------------------------------------------------- #
# ShadowMaps
# --------------------------------------------------------------------------- #
class _RaisingPool:
    def cleanup(self):
        raise RuntimeError("cleanup failed")


def _pool():
    return Shadows(Pass())


class TestShadowMaps:
    def test_array_layers_is_lights_times_cascades(self):
        assert _pool().maps.layers() == FakeProg.MAX_SHADOW_LIGHTS * FakeProg.MAX_CASCADES

    def test_shared_map_created_and_cached(self):
        p = _pool()
        arr = p.maps.shared()
        assert isinstance(arr, ShadowMapArray)
        assert arr.layers == FakeProg.MAX_SHADOW_LIGHTS * FakeProg.MAX_CASCADES
        assert p.maps.shared() is arr             # cached

    def test_cube_array_map_created_and_cached(self):
        p = _pool()
        ca = p.maps.cubeArray()
        assert isinstance(ca, ShadowMapCubeArray)
        assert ca.num_cubes == FakeProg.MAX_SHADOW_LIGHTS
        assert p.maps.cubeArray() is ca

    def test_map_cube_created_and_cached_per_slot(self):
        p = _pool()
        a = p.maps.cube(0)
        assert a is p.maps.cube(0)               # cached per slot
        b = p.maps.cube(1)
        assert b is not a
        assert set(p.maps.cubes) == {0, 1}
        assert a.size == 512

    @pytest.mark.tolerates_failures
    def test_dispose_swallows_pool_cleanup_errors(self):
        p = _pool()
        p.maps.array = _RaisingPool()
        p.maps.cube_array = _RaisingPool()
        p.maps.cubes = {0: _RaisingPool()}
        p.release()                    # every cleanup throws; must not raise
        assert p.maps.array is None
        assert p.maps.cube_array is None
        assert p.maps.cubes is None
        assert p.planner._depth_map_cache is None
        assert p._depth_grouping_cache is None


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))
