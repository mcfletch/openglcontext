"""Headless tests for the FlatPass effects mixin logic that needs no GL.

Transmissive-record selection, the cluster-cull env gate, the per-object and
cluster-accelerated frustum visibility filters (driven with a REAL frustum and
real axis-aligned bounding volumes), and the once-resolved transmission mode.
"""
import pytest
import numpy as np

from OpenGLContext.passes.flateffects import _FlatEffectsMixin
from OpenGLContext.frustum import Frustum
from OpenGLContext.scenegraph.boundingvolume import AABoundingBox
from OpenGLContext.passes import transmission, bloom
from OpenGLContext.passes.flatcompat import FlatPass as CompatPass


def make_frustum():
    """A frustum from a simple perspective * lookdown-Z view (eye at +Z)."""
    # Perspective projection (fov 60, aspect 1, near 0.1, far 100), row-major.
    f = 1.0 / np.tan(np.radians(30.0))
    n, fa = 0.1, 100.0
    proj = np.array([
        [f, 0, 0, 0],
        [0, f, 0, 0],
        [0, 0, (fa + n) / (n - fa), -1],
        [0, 0, (2 * fa * n) / (n - fa), 0],
    ], 'f')
    # Model-view: translate the world -10 along z so the camera looks at origin.
    model = np.identity(4, 'f')
    model[3][2] = -10.0
    return Frustum.fromViewingMatrix(np.dot(model, proj), normalize=1)


def bbox(size=(1.0, 1.0, 1.0)):
    return AABoundingBox(center=(0, 0, 0), size=size)


def transform(tx=0.0, ty=0.0, tz=0.0, scale=1.0):
    m = np.identity(4, 'f') * 1.0
    m[0][0] = m[1][1] = m[2][2] = scale
    m[3][3] = 1.0
    m[3][0], m[3][1], m[3][2] = tx, ty, tz
    return m


def record(tx=0.0, ty=0.0, tz=0.0, bv=None, key0=False, material=None,
           scale=1.0):
    tm = transform(tx, ty, tz, scale)
    shape = type('S', (), {})()
    shape.appearance = type('A', (), {'material': material})()
    path = [shape]
    return ((key0, [], 0.0), tm, tm, bv, path, shape)


def pass_with_frustum():
    p = _FlatEffectsMixin()
    p.frustum = make_frustum()
    return p


class Material:
    def __init__(self, transmission=0.0):
        self.transmission = transmission


class TestTransmissiveRecords:
    def test_selects_only_transmissive_opaque_records(self):
        p = _FlatEffectsMixin()
        records = [
            record(material=Material(0.0)),        # opaque, no transmission
            record(material=Material(0.7)),        # transmissive -> index 1
            record(material=None),                 # no material
            record(material=Material(0.5), key0=True),  # already routed to blend
        ]
        assert p.transmissiveRecords(records) == {1}

    def test_empty_when_nothing_transmissive(self):
        p = _FlatEffectsMixin()
        assert p.transmissiveRecords([record(material=Material(0.0))]) == set()


class TestFrustumVisibilityFilter:
    def test_keeps_in_view_and_drops_far_offscreen(self):
        p = pass_with_frustum()
        inside = record(tx=0.0, bv=bbox())
        # Far to the side and behind the far plane -> outside the frustum.
        outside = record(tx=0.0, ty=0.0, tz=500.0, bv=bbox())
        kept = p.frustumVisibilityFilter([inside, outside])
        # Records hold numpy arrays, so compare by identity (``x in kept`` would
        # do element-wise array equality and raise on the truth-value ambiguity).
        assert any(r is inside for r in kept)
        assert not any(r is outside for r in kept)

    def test_record_without_bounding_volume_is_always_kept(self):
        p = pass_with_frustum()
        forced = record(tz=500.0, bv=None)      # would be culled if it had a bv
        assert forced in p.frustumVisibilityFilter([forced])


class TestTransmissionMode:
    def test_off_when_program_lacks_transmission(self):
        p = _FlatEffectsMixin()
        p.shader_program = type('P', (), {})()   # no set_transmission
        p._gl_renderer = 'whatever'
        assert p.transmissionMode() == 'off'
        assert p._transmission_mode == 'off'

    def test_resolves_and_caches_from_renderer(self):
        p = _FlatEffectsMixin()
        p.shader_program = type('P', (), {'set_transmission': lambda *_args: None})()
        p._gl_renderer = 'NVIDIA GeForce RTX'
        mode = p.transmissionMode()
        assert mode == transmission.resolve_mode('NVIDIA GeForce RTX')
        # Cached: a second call returns the stored value without re-resolving.
        p.shader_program = None
        assert p.transmissionMode() == mode


class _Window:
    """The context the bloom target is sized from."""

    def __init__(self, width, height):
        self.size = (width, height)

    def getViewPort(self):
        return self.size


class TestBloomWrapDefensive:
    """The bloom-wrap begin/end guard + failure branches (no GL needed)."""

    def test_the_target_holds_the_whole_window_not_one_view(self, monkeypatch):
        sizes = []

        class _Recording:
            def begin(self, w, h, sample_depth=False, gbuffer=False, scene_size=None):
                sizes.append((w, h))

        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: True)
        monkeypatch.setattr(bloom, 'BloomPass', _Recording)
        p = _FlatEffectsMixin()
        p.context = _Window(640, 480)
        p.viewport = (320, 0, 320, 480)       # one of two views
        assert p._begin_bloom() is True
        assert sizes == [(640, 480)]

    def test_begin_bloom_disabled_returns_false(self, monkeypatch):
        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: False)
        p = _FlatEffectsMixin()
        p.context = _Window(64, 64)
        assert p._begin_bloom() is False
        assert p.framePlan.hdr is False

    def test_a_pass_that_cannot_composite_draws_straight_to_the_window(self, monkeypatch):
        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: True)
        p = CompatPass.__new__(CompatPass)
        p.context = _Window(64, 64)
        p.paths = {}      # the frame it asks the probe grids' convergence of has no grids
        assert p._begin_bloom() is False
        assert p.framePlan.hdr is False

    def test_begin_bloom_zero_window_returns_false(self, monkeypatch):
        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: True)
        p = _FlatEffectsMixin()
        p.context = _Window(0, 0)
        assert p._begin_bloom() is False
        assert p.framePlan.hdr is False

    @pytest.mark.tolerates_failures
    def test_a_bloom_that_cannot_start_is_reported_once_and_switched_off(
            self, monkeypatch, caplog):
        calls = []

        class _BoomPass:
            def begin(self, w, h, sample_depth=False, gbuffer=False, scene_size=None):
                calls.append((w, h))
                raise RuntimeError("simulated bloom setup failure")

        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: True)
        monkeypatch.setattr(bloom, 'BloomPass', _BoomPass)
        monkeypatch.setattr(_FlatEffectsMixin, '_bloomOff', lambda _self: None)
        p = _FlatEffectsMixin()
        p.context = _Window(64, 64)
        with caplog.at_level('ERROR'):
            assert p._begin_bloom() is False
            assert p._begin_bloom() is False
        assert p.framePlan.hdr is False
        assert len(calls) == 1
        assert 'simulated bloom setup failure' in caplog.text

    @pytest.mark.tolerates_failures
    def test_a_composite_that_fails_is_reported_once_and_bloom_switched_off(
            self, monkeypatch, caplog):
        class _BoomPass:
            def begin(self, _w, _h, _sample_depth=False, _gbuffer=False, _scene_size=None):
                return True

            def composite(self, *_args, **_named):
                raise RuntimeError("simulated composite failure")

        monkeypatch.setattr(bloom, 'bloom_enabled', lambda _source=None: True)
        monkeypatch.setattr(_FlatEffectsMixin, '_bloomOff', lambda _self: None)
        p = _FlatEffectsMixin()
        p.context = _Window(64, 64)
        p._bloom_pass = _BoomPass()
        with caplog.at_level('ERROR'):
            assert p._begin_bloom() is True
            p._end_bloom()                # must not raise
        assert p.framePlan.hdr is False
        assert 'simulated composite failure' in caplog.text
        assert p._begin_bloom() is False  # off from now on
