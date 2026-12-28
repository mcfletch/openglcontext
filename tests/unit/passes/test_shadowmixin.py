"""Unit tests for ShadowMapMixin logic that does not require a GL context."""
import types

import numpy as np
import pytest
from vrml import protofunctions
from vrml.vrml97 import nodepath, nodetypes

from OpenGLContext.passes.shadowmixin import ShadowMapMixin
from OpenGLContext.passes.shadowcaps import ShadowCapabilities
from OpenGLContext.passes import _flat, flatcore, shadowmath, shadowmixin, shadowplan
from OpenGLContext.scenegraph.light import SpotLight, PointLight, DirectionalLight
from OpenGLContext import frustum as frustum_module
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.boundingvolume import AABoundingBox, BoundingVolume, UnboundedVolume
from OpenGLContext.scenegraph.box import Box
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.scenegraph.transform import Transform


CAPS = ShadowCapabilities.from_features(set(), (3, 3))       # cube supported
CAPS_NO_CUBE = ShadowCapabilities.from_features(set(), (2, 1))  # no cube


class FakeVolume:
    def __init__(self, points):
        self._points = np.asarray(points, dtype='f')

    def getPoints(self):
        return self._points


def _record(tmatrix, volume, node=None):
    return (None, None, np.asarray(tmatrix, dtype='d'), volume,
            None if node is None else [node], node)


class TestCastsShadow:
    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_spotlight_casts(self):
        s = SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=0.5)
        assert self.mixin.shadows.planner.castsShadow(s, CAPS) is True

    def test_directional_casts(self):
        d = DirectionalLight(direction=(0, -1, 0))
        assert self.mixin.shadows.planner.castsShadow(d, CAPS) is True

    def test_point_casts_when_cube_supported(self):
        assert self.mixin.shadows.planner.castsShadow(PointLight(), CAPS) is True

    def test_point_skipped_without_cube(self):
        assert self.mixin.shadows.planner.castsShadow(PointLight(), CAPS_NO_CUBE) is False

    def test_castshadows_false_disables(self):
        s = SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=0.5)
        s.shadows = False
        assert self.mixin.shadows.planner.castsShadow(s, CAPS) is False


class TestADocumentsLights:
    """A document's lights cast shadows only where `shadows` is TRUE
    (19775-1, 17.2.1), and a version without the field casts none; the
    engine's lights made in code cast them by default"""

    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def light(self, attributes=b'', version=b'4.0'):
        from OpenGLContext.loaders.loader import Loader  # noqa: PLC0415 kept with its use
        scene = Loader.loads(b'<X3D version="' + version + b'"><Scene><DirectionalLight '
                             + attributes + b'/></Scene></X3D>', 'a.x3d')
        return scene.children[0]

    def test_one_without_shadows_casts_none(self):
        assert self.mixin.shadows.planner.castsShadow(self.light(), CAPS) is False

    @pytest.mark.parametrize('version', [b'3.3', b'3.0'])
    def test_a_version_without_the_field_casts_none(self, version):
        """X3D 3 has no shadows field, and no shadows"""
        assert self.mixin.shadows.planner.castsShadow(self.light(version=version), CAPS) is False

    def test_a_vrml97_worlds_light_casts_none(self):
        from OpenGLContext.loaders.loader import Loader  # noqa: PLC0415 kept with its use
        scene = Loader.loads(b'#VRML V2.0 utf8\nDirectionalLight { }\n', 'world.wrl')
        assert self.mixin.shadows.planner.castsShadow(scene.children[0], CAPS) is False

    def test_one_with_shadows_casts_them(self):
        assert self.mixin.shadows.planner.castsShadow(self.light(b'shadows="true"'), CAPS) is True

    def test_one_built_in_code_casts_them(self):
        assert self.mixin.shadows.planner.castsShadow(DirectionalLight(), CAPS) is True


class TestWideSpotLights:
    """X3D's default SpotLight cone is a half-angle of pi/2: no one perspective
    map covers it, so a wide spot is shadowed as a point light is."""

    def test_a_narrow_spot_uses_a_perspective_map(self):
        assert shadowmixin.spot_shadow_kind(0.5, CAPS) == 'spot'

    def test_a_wide_spot_uses_a_cube_map(self):
        assert shadowmixin.spot_shadow_kind(np.pi / 2, CAPS) == 'point'
        assert shadowmixin.spot_shadow_kind(1.1, CAPS) == 'point'

    def test_without_cube_maps_a_wide_spot_keeps_its_perspective_map(self):
        assert shadowmixin.spot_shadow_kind(np.pi / 2, CAPS_NO_CUBE) == 'spot'

    def test_x3ds_default_spot_is_wide(self):
        assert shadowmixin.spot_shadow_kind(SpotLight().cutOffAngle, CAPS) == 'point'


class TestOccluderPoints:
    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_transforms_points_to_world(self):
        local = [(x, y, z, 1) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        tmat = np.eye(4)
        tmat[3, 0] = 10.0
        pts = self.mixin.shadows.planner._occluderPoints([_record(tmat, FakeVolume(local))])
        assert pts.shape == (8, 3)
        assert np.isclose(pts[:, 0].min(), 9.0) and np.isclose(pts[:, 0].max(), 11.0)

    def test_no_volumes_returns_none(self):
        assert self.mixin.shadows.planner._occluderPoints([_record(np.eye(4), None)]) is None


class TestWorldHelpers:
    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_world_point_translation(self):
        tmat = np.eye(4)
        tmat[3, 1] = 5.0
        out = shadowmath.world_point((0, 0, 0), tmat)
        assert np.allclose(out, [0, 5, 0])

    def test_world_dir_rotation(self):
        tmat = np.eye(4)
        out = shadowmath.world_dir((0, -1, 0), tmat)
        assert np.allclose(out, [0, -1, 0])

    def test_world_dir_zero_returns_none(self):
        assert shadowmath.world_dir((0, 0, 0), np.zeros((4, 4))) is None


class TestDepthHelpers:
    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_depth01_monotonic(self):
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 100.0)
        near = shadowmath.depth01(proj, 2.0)
        far = shadowmath.depth01(proj, 50.0)
        assert 0.0 <= near < far <= 1.0

    def test_scene_depth_range(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        # points 6..10 units in front of the camera
        occ = np.array([[0, 0, 0], [0, 0, 4], [0, 0, 2]], dtype='d')
        near, far = self.mixin.shadows.planner._scene_depth_range(view, occ)
        assert near >= 0.1 and far > near
        assert near <= 6.0 and far >= 10.0


class FakeFrustum:
    # inward-pointing planes of the box [-10,10]^3 (distance >= 0 means inside)
    planes = np.array([
        (1, 0, 0, 10), (-1, 0, 0, 10),
        (0, 1, 0, 10), (0, -1, 0, 10),
        (0, 0, 1, 10), (0, 0, -1, 10),
    ], dtype='d')


class TestLightInView:
    def setup_method(self):
        self.mixin = ShadowMapMixin()
        self.mixin.frustum = FakeFrustum()

    def test_point_inside_frustum_kept(self):
        light = PointLight(attenuation=(0, 0, 1), intensity=1.0)  # finite range
        assert self.mixin.shadows.planner.lightInView((0, 0, 0), light) is True

    def test_point_far_outside_culled(self):
        light = PointLight(attenuation=(0, 0, 1), intensity=1.0)
        assert self.mixin.shadows.planner.lightInView((100, 0, 0), light) is False

    def test_directional_always_in_view(self):
        light = DirectionalLight(direction=(0, -1, 0))
        # directional has unbounded range -> never culled, even far away
        assert self.mixin.shadows.planner.lightInView((100, 100, 100), light) is True

    def test_unbounded_point_range_not_culled(self):
        light = PointLight(attenuation=(1, 0, 0), intensity=1.0)  # constant -> unbounded
        assert self.mixin.shadows.planner.lightInView((100, 0, 0), light) is True

    def test_no_frustum_keeps_light(self):
        m = ShadowMapMixin()
        light = PointLight(attenuation=(0, 0, 1))
        assert m.shadows.planner.lightInView((100, 0, 0), light) is True

    def test_a_light_out_of_view_is_kept_where_a_mirror_may_show_it(self):
        """A mirror view is planned after the shadows, and may see any light."""
        light = PointLight(attenuation=(0, 0, 1), intensity=1.0)
        self.mixin.reflectsScene = lambda: True
        assert self.mixin.shadows.planner.lightInView((100, 0, 0), light) is True
        self.mixin.reflectsScene = lambda: False
        assert self.mixin.shadows.planner.lightInView((100, 0, 0), light) is False


class TestCullOccluders:
    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_none_bvolume_passes_through(self):
        view = shadowmath.look_at_matrix((0, 5, 0), (0, -1, 0))
        proj = shadowmath.perspective_matrix(1.0, 1.0, 0.5, 20.0)
        recs = [_record(np.eye(4), None)]
        assert self.mixin.shadows.planner.cullOccluders(recs, view, proj) == recs

    def test_empty_input_returns_input(self):
        view = shadowmath.look_at_matrix((0, 5, 0), (0, -1, 0))
        proj = shadowmath.perspective_matrix(1.0, 1.0, 0.5, 20.0)
        assert self.mixin.shadows.planner.cullOccluders([], view, proj) == []


class TestSpotViewProjection:
    """4.15: the spot depth pass reuses shadowmath.spot_light_view_projection
    rather than re-deriving the frustum inline."""

    def setup_method(self):
        self.mixin = ShadowMapMixin()

    def test_matches_shared_shadowmath_helper(self):
        pos = (0.0, 5.0, 0.0)
        direction = (0.0, -1.0, 0.0)
        cutoff = 0.5
        occ = np.array([[1, 0, 1], [-1, 0, -1], [0, 0, 0]], dtype='d')
        view, proj = self.mixin.shadows.planner._spotViewProjection(pos, direction, cutoff, occ)
        # near/far derived from the same occluder set through the shared math
        v0 = shadowmath.look_at_matrix(pos, direction)
        near, far = shadowmath.near_far_from_points(v0, occ)
        exp_view, exp_proj = shadowmath.spot_light_view_projection(
            pos, direction, cutoff, near, far)
        assert np.allclose(view, exp_view, atol=1e-5)
        assert np.allclose(proj, exp_proj, atol=1e-5)


class TestSpotUsesCasterPool:
    """3d: _renderSpot fits near/far to the full caster pool (self._caster_points),
    not the camera-culled occluder set, so the shadow doesn't pop as the camera
    moves and a caster leaves/enters the camera frustum."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.casters = []
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda _tr, _v, _p: []
        m.shadows._renderDepth = lambda _occ, _v, _p: None
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=1, bind_layer=lambda *_a: True, unbind=lambda: None)
        return m

    def test_spot_near_far_derived_from_caster_points(self):
        m = self._mixin()
        pool = np.array([[3, 0, 3], [-3, 0, -3], [0, -8, 0]], dtype='d')
        m.shadows.planner.points = pool
        captured = {}
        real = m.shadows.planner._spotViewProjection

        def spy(pos, direction, cutoff, points):
            captured['points'] = points
            return real(pos, direction, cutoff, points)

        m.shadows.planner._spotViewProjection = spy
        light = SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=0.5)
        binding = m.shadows._renderSpot(_FakePath(np.eye(4)), light, 0, 0)
        assert binding is not None
        # The near/far fit saw the whole caster pool, not a camera-culled subset.
        assert captured['points'] is pool


class TestBiasConstants:
    """4.17: acne controls live in named module constants, not magic literals,
    and front-face culling is no longer stacked on top of the offsets (3.14)."""

    def test_bias_uses_named_constant(self):
        assert shadowmixin.light_depth_bias(object()) == shadowmixin.SHADOW_DEPTH_BIAS

    def test_polygon_offset_constants_present(self):
        assert hasattr(shadowmixin, 'SHADOW_POLYGON_OFFSET_FACTOR')
        assert hasattr(shadowmixin, 'SHADOW_POLYGON_OFFSET_UNITS')


class TestLightDirectionConsistency:
    """4.18: the shadow light direction must transform the same way as the lit
    shader's light direction (upper-3x3 + normalize, a direction of travel), so
    a light inside a non-uniformly scaled Transform shines and shadows the same
    way. Inverse-transpose would desynchronise the two."""

    def test_matches_lighting_path_under_nonuniform_scale(self):
        # rotation about Z composed with a non-uniform scale (shear in the 3x3)
        theta = 0.6
        c, s = np.cos(theta), np.sin(theta)
        rot = np.array([[c, s, 0, 0], [-s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], 'd')
        scale = np.diag([2.0, 0.5, 3.0, 1.0])
        mv = scale @ rot                       # row-vector modelview
        local_dir = (1.0, 0.0, 0.0)

        shadow_dir = shadowmath.world_dir(local_dir, mv)
        shadow_dir = shadow_dir / np.linalg.norm(shadow_dir)

        # reproduce the lighting path's transform_direction (upper-3x3 + normalize)
        d = np.array(local_dir, dtype=np.float32) @ mv[:3, :3].astype(np.float32)
        light_dir = d / np.linalg.norm(d)
        assert np.allclose(shadow_dir, light_dir, atol=1e-5)


class TestFrustumPlanesNormalized:
    """4.19: _lightInView treats plane*point as a signed distance, which is only
    valid when the frustum planes are normalized. Lock the builder default."""

    def test_frustum_builder_normalizes_planes(self):
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 100.0)
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        mp = (view.astype('d') @ proj.astype('d')).astype('f')
        fr = frustum_module.Frustum.fromViewingMatrix(mp)   # default normalize=1
        for plane in fr.planes:
            n = np.linalg.norm(np.asarray(plane, dtype='d')[:3])
            assert abs(n - 1.0) < 1e-4


class _FakeCubeMap:
    def __init__(self):
        self.faces_bound = []
        self.texture = 42

    def bind_face(self, face, _size=None):
        self.faces_bound.append(face)
        return True

    def unbind(self):
        pass


class _FakePath(list):
    def __init__(self, tmatrix):
        super().__init__([PointLight()])
        self._t = np.asarray(tmatrix, dtype='d')

    def transformMatrix(self):
        return self._t


class TestCubeFaceClearing:
    """2.5: every cube face must be bound + cleared each frame even when it holds
    no caster, or it keeps undefined (first frame) / stale (caster left the
    frustum) depth and casts phantom shadows. Only the *draw* is skipped."""

    def _mixin(self, cull_result):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.frustum = None
        m.shader_program = types.SimpleNamespace(
            shadow_cube_array=False, MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_cube_resolution = 512
        m.shadows.planner.casters = []
        self.smap = _FakeCubeMap()
        m.shadows.maps.cube = lambda _slot: self.smap
        self.draws = []
        m.shadows._renderDepth = lambda occ, _v, _p: self.draws.append(occ)
        m.shadows.planner.castersWithin = lambda _tr, _v, _p, reach=None: cull_result
        return m

    def _render(self, m):
        light = PointLight(location=(0, 5, 0), attenuation=(1, 0, 0), intensity=1.0)
        # near/far now come from the full caster pool cached on the mixin
        #, not a per-call occluder argument.
        m.shadows.planner.points = np.array([[0, 0, 0], [1, 1, 1]], dtype='d')
        return m.shadows._renderPoint(_FakePath(np.eye(4)), light, 0, 0)

    def test_all_six_faces_bound_without_occluders(self):
        m = self._mixin(cull_result=[])           # no caster in any face
        binding = self._render(m)
        assert sorted(self.smap.faces_bound) == [0, 1, 2, 3, 4, 5]  # all cleared
        assert self.draws == []                    # but nothing drawn
        assert binding is not None

    def test_a_light_with_a_radius_culls_by_its_reach(self):
        reaches = []
        m = self._mixin(cull_result=['occ'])
        m.shadows.planner.casters = None   # no pool to take the casters in reach from: every face is cut by the reach itself
        m.shadows.planner.castersWithin = lambda _tr, _v, _p, reach=None: reaches.append(reach) or ['occ']
        light = PointLight(location=(0, 5, 0), attenuation=(1, 0, 0), intensity=1.0, radius=12.0)
        m.shadows.planner.points = np.array([[0, 0, 0], [1, 1, 1]], dtype='d')
        m.shadows._renderPoint(_FakePath(np.eye(4)), light, 0, 0)
        assert len(reaches) == 6
        assert all(np.allclose(reach[0], (0.0, 5.0, 0.0)) and reach[1] == pytest.approx(12.0) for reach in reaches)

    def test_all_six_faces_bound_and_drawn_with_occluders(self):
        m = self._mixin(cull_result=['occ'])       # a caster in every face
        self._render(m)
        assert sorted(self.smap.faces_bound) == [0, 1, 2, 3, 4, 5]
        assert len(self.draws) == 6                 # drawn into each cleared face


class TestEffectiveCascadesEnvOverride:
    """3.16: OPENGLCONTEXT_SHADOW_CASCADES pins the rendered cascade count,
    bypassing the nondeterministic fps probe so shadow output is reproducible."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4)
        return m

    def test_env_pins_exact_count(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '2')
        assert self._mixin().shadows.planner.effectiveCascades(4) == 2

    def test_env_clamped_to_max_cascades(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '99')
        assert self._mixin().shadows.planner.effectiveCascades(4) == 4

    def test_invalid_env_ignored_falls_back(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', 'nope')
        n = self._mixin().shadows.planner.effectiveCascades(4)      # falls through to adaptive path
        assert isinstance(n, int) and n >= 1


class TestDisposeShadowMaps:
    """3.15: disposeShadowMaps releases every allocated pool so a scenegraph swap
    / context loss doesn't leak the FBOs + depth textures."""

    class _Pool:
        def __init__(self):
            self.cleaned = 0

        def cleanup(self):
            self.cleaned += 1

    def test_all_pools_cleaned_and_nulled(self):
        m = ShadowMapMixin()
        arr, cube_arr, cube = self._Pool(), self._Pool(), self._Pool()
        m.shadows.maps.array = arr
        m.shadows.maps.cube_array = cube_arr
        m.shadows.maps.cubes = {0: cube}
        m.shadows.bindings = [{'kind': 'spot'}]
        m.shadows.planner._depth_map_cache = {123: ('key',)}
        m.shadows._depth_grouping_cache = {('sig', ()): ([], [])}
        m.disposeShadowMaps()
        assert arr.cleaned == cube_arr.cleaned == cube.cleaned == 1
        assert m.shadows.maps.array is None
        assert m.shadows.maps.cube_array is None
        assert m.shadows.maps.cubes is None
        assert m.shadows.bindings is None
        assert m.shadows.planner._depth_map_cache is None
        assert m.shadows._depth_grouping_cache is None

    def test_idempotent(self):
        """A second dispose frees nothing twice and leaves everything empty."""
        m = ShadowMapMixin()
        arr, cube = self._Pool(), self._Pool()
        m.shadows.maps.array = arr
        m.shadows.maps.cubes = {0: cube}
        m.disposeShadowMaps()
        m.disposeShadowMaps()
        assert arr.cleaned == cube.cleaned == 1
        assert m.shadows.maps.array is None
        assert m.shadows.maps.cube_array is None
        assert m.shadows.maps.cubes is None
        assert m.shadows.planner._depth_map_cache is None


class TestRenderShadowMapsGuards:
    """The cheap early-outs of renderShadowMaps (no GL needed to reach them)."""

    def _node(self, casts=True):
        return types.SimpleNamespace(castShadow=casts)

    def _record(self, node):
        return (None, None, np.identity(4, 'd'), None, [node], node)

    def test_disabled_shadows_clears_bindings_and_returns(self):
        m = ShadowMapMixin()
        m.use_shadows = False
        m.renderShadowMaps([self._record(self._node())])
        assert m.shadows.bindings == []

    def _ready(self, fitted):
        """A mixin with a program, whose caster pool offers nothing to cast from.

        ``fitted`` collects what the cascades would be fitted to.
        """
        m = ShadowMapMixin()
        m.use_shadows = True
        m.shader_program = types.SimpleNamespace(
            program=1, use=lambda **_named: None,
            init_shadow_samplers=lambda: None, set_shadow_count=lambda _count: None)
        m.shadows.maps.capabilities = lambda: None
        m.shadows._applyPerLightShadowSettings = lambda: None
        m.getModelView = lambda: np.identity(4)
        m.projection = np.identity(4)
        m.pool = 0

        def refresh():
            m.pool += 1
            m.shadows.planner._caster_points_raw = None
            return []
        m.shadows.planner.refresh = refresh
        m.shadows.planner._occluderPoints = lambda records: fitted.append(records)
        return m

    def test_an_empty_view_still_asks_the_scene_for_casters(self):
        """Another view, or a caster behind this one, may still need a map."""
        fitted = []
        m = self._ready(fitted)
        m.renderShadowMaps([])
        assert m.pool == 1
        assert fitted == []
        assert m.shadows.bindings == []

    def test_a_view_of_opted_out_shapes_still_asks_the_scene_for_casters(self):
        fitted = []
        m = self._ready(fitted)
        m.renderShadowMaps([self._record(self._node(casts=False))])
        assert m.pool == 1
        assert fitted == []

    def test_no_shader_program_returns(self):
        m = ShadowMapMixin()
        m.use_shadows = True
        m.shader_program = None
        m.renderShadowMaps([self._record(self._node(casts=True))])
        assert m.shadows.bindings == []

    def test_no_compiled_program_returns(self):
        m = ShadowMapMixin()
        m.use_shadows = True
        m.shader_program = types.SimpleNamespace(program=None)
        m.renderShadowMaps([self._record(self._node(casts=True))])
        assert m.shadows.bindings == []


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))


class TestWhereACallerSetsTheOptOut:
    """``castShadow`` is a field of ``Shape``, and the shape is what is read.

    A shadow caster is a renderable, so the pass reaches it through the
    rendering paths and reads the flag off the node it finds there -- the
    Shape. Set on the geometry instead it says nothing, and the surface goes
    on being rasterised into every cascade; a sky drawn as a backdrop, or an
    acre of alpha-tested grass, is exactly what the flag exists to keep out.
    """

    def shape(self, **named):
        return Shape(geometry=Box(), **named)

    def test_it_is_a_declared_field(self):
        declared = {f.name for f in protofunctions.getFields(Shape)}
        assert 'castShadow' in declared

    def test_a_shape_casts_unless_it_is_told_not_to(self):
        assert self.shape().castShadow

    def test_it_reads_back_what_was_set(self):
        assert not self.shape(castShadow=False).castShadow

    def test_the_caster_pool_leaves_out_a_shape_that_opted_out(self):
        casting, opted_out = self.shape(), self.shape(castShadow=False)
        # The real pass over real paths: the caster pool is drawn from the
        # frame's own gather, which is what walks a path to its node.
        mixin = flatcore.FlatPass.__new__(flatcore.FlatPass)
        _flat.SGObserver.__init__(mixin, None, [])
        mixin.paths = {nodetypes.Rendering: [
            nodepath.NodePath([Transform(children=[node]), node])
            for node in (casting, opted_out)]}

        found = [record[4][-1] for record in mixin.shadows.planner.casterRecords()]
        assert casting in found
        assert opted_out not in found

    def test_an_impostor_casts_no_shadow(self):
        """Its card faces the camera, which a light's depth pass does not."""

        solid = self.shape()
        card = self.shape(appearance=Appearance(material=PhysicalMaterial(octahedralViews=8)))
        mixin = flatcore.FlatPass.__new__(flatcore.FlatPass)
        _flat.SGObserver.__init__(mixin, None, [])
        mixin.paths = {nodetypes.Rendering: [
            nodepath.NodePath([Transform(children=[node]), node])
            for node in (solid, card)]}

        found = [record[4][-1] for record in mixin.shadows.planner.casterRecords()]
        assert found == [solid]

    def test_the_cascade_fit_leaves_out_a_shape_that_opted_out(self):
        fitted = []
        mixin = TestRenderShadowMapsGuards()._ready(fitted)
        casting, opted_out = self.shape(), self.shape(castShadow=False)
        mixin.renderShadowMaps([_record(np.identity(4, 'd'), None, node)
                                for node in (casting, opted_out)])
        assert [[record[5] for record in records] for records in fitted] == [[casting]]


class TestCullOccludersTogether:
    """Box casters are culled against the light in one test of all of them; the
    answer is each box's own ``visible`` answer."""

    def _light(self):
        view = shadowmath.look_at_matrix((0, 5, 0), (0, -1, 0))
        proj = shadowmath.perspective_matrix(1.0, 1.0, 0.5, 20.0)
        return view, proj

    def _box(self, size=1.0):
        return AABoundingBox(center=(0, 0, 0), size=(size, size, size))

    def test_it_agrees_with_each_box_asked_alone(self):
        view, proj = self._light()
        rng = np.random.default_rng(3)
        records = []
        for _ in range(120):
            moved = np.eye(4)
            moved[:3, :3] = rng.normal(size=(3, 3))
            moved[3, :3] = rng.uniform(-15, 15, 3)
            records.append(_record(moved, self._box(rng.uniform(0.2, 3.0))))
        frust = frustum_module.Frustum.fromViewingMatrix(
            np.dot(np.asarray(view, 'd'), np.asarray(proj, 'd')).astype('f'), normalize=1)
        expected = [r for r in records if r[3].visible(frust, r[2].astype('f'))]
        kept = ShadowMapMixin().shadows.planner.cullOccluders(records, view, proj)
        assert 0 < len(expected) < len(records)
        assert kept == expected

    def test_a_volume_of_another_kind_answers_for_itself(self):
        view, proj = self._light()
        far = np.eye(4)
        far[3, :3] = (500.0, 0.0, 0.0)
        empty, everywhere, gone = (_record(np.eye(4), BoundingVolume()),
                                   _record(np.eye(4), UnboundedVolume()),
                                   _record(far, self._box()))
        kept = ShadowMapMixin().shadows.planner.cullOccluders([empty, everywhere, gone], view, proj)
        assert kept == [everywhere]


class TestCullOccludersByReach:
    """A point light lights nothing past its radius, so a caster whose box is wholly past it casts into no lit surface."""

    def _light(self):
        view = shadowmath.look_at_matrix((0, 0, 0), (0, 0, -1))
        proj = shadowmath.perspective_matrix(np.pi / 2, 1.0, 0.1, 200.0)
        return view, proj

    def _at(self, z, size=1.0, x=0.0):
        moved = np.eye(4)
        moved[3, :3] = (x, 0.0, z)
        return _record(moved, AABoundingBox(center=(0, 0, 0), size=(size, size, size)))

    def test_a_box_wholly_beyond_the_radius_is_dropped(self):
        near, edge, beyond = self._at(-5.0), self._at(-9.8), self._at(-30.0)
        kept = ShadowMapMixin().shadows.planner.cullOccluders([near, edge, beyond], *self._light(), reach=((0.0, 0.0, 0.0), 10.0))
        assert kept == [near, edge]

    def test_the_box_is_measured_by_its_nearest_point_not_its_centre(self):
        straddling = self._at(-12.0, size=6.0)
        kept = ShadowMapMixin().shadows.planner.cullOccluders([straddling, self._at(-60.0)], *self._light(), reach=((0.0, 0.0, 0.0), 10.0))
        assert kept == [straddling]

    def test_a_scaled_box_reaches_by_its_scaled_extent(self):
        moved = np.diag([8.0, 8.0, 8.0, 1.0])
        moved[3, :3] = (0.0, 0.0, -12.0)
        big = _record(moved, AABoundingBox(center=(0, 0, 0), size=(1.0, 1.0, 1.0)))
        kept = ShadowMapMixin().shadows.planner.cullOccluders([big, self._at(-60.0)], *self._light(), reach=((0.0, 0.0, 0.0), 10.0))
        assert kept == [big]

    def test_a_volume_of_another_kind_is_kept(self):
        everywhere = _record(np.eye(4), UnboundedVolume())
        kept = ShadowMapMixin().shadows.planner.cullOccluders([everywhere, self._at(-60.0)], *self._light(), reach=((0.0, 0.0, 0.0), 10.0))
        assert kept == [everywhere]

    def test_no_reach_keeps_what_the_frustum_keeps(self):
        records = [self._at(-5.0), self._at(-60.0)]
        assert ShadowMapMixin().shadows.planner.cullOccluders(records, *self._light()) == records


class TestTheLocalBoxMemo:
    """Each box volume's own centre and half-extents, kept per volume."""

    def _light(self):
        view = shadowmath.look_at_matrix((0, 5, 0), (0, -1, 0))
        proj = shadowmath.perspective_matrix(1.0, 1.0, 0.5, 20.0)
        return view, proj

    def test_a_volume_is_measured_once(self, monkeypatch):
        measured = []
        real = shadowplan._local_box
        monkeypatch.setattr(shadowplan, '_local_box',
                            lambda volume, visible: measured.append(volume)
                            or real(volume, visible))
        mixin = ShadowMapMixin()
        records = [_record(np.eye(4), AABoundingBox(center=(0, 0, 0), size=(1, 1, 1)))]
        for _frame in range(3):
            mixin.shadows.planner.cullOccluders(records, *self._light())
        assert len(measured) == 1

    def test_a_new_volume_is_measured_again(self):
        mixin = ShadowMapMixin()
        near = _record(np.eye(4), AABoundingBox(center=(0, 0, 0), size=(1, 1, 1)))
        assert mixin.shadows.planner.cullOccluders([near], *self._light()) == [near]
        # The shape grew and moved out of the light: a fresh volume object.
        far = _record(np.eye(4), AABoundingBox(center=(500, 0, 0), size=(1, 1, 1)))
        both = [far, near]
        assert mixin.shadows.planner.cullOccluders(both, *self._light()) == [near]


class TestLightsAcrossFrames:
    def test_a_light_follows_the_views_of_each_frame(self):
        """Out of one frame's views and into the next frame's."""
        light = PointLight(attenuation=(0, 0, 1), intensity=1.0)
        mixin = ShadowMapMixin()
        near = types.SimpleNamespace(frustum=FakeFrustum())

        class _Far:
            planes = FakeFrustum.planes - np.array([0, 0, 0, 1000.0])

        far = types.SimpleNamespace(frustum=_Far())
        mixin.viewFrames = [far]
        assert mixin.shadows.planner.lightInView((0, 0, 0), light) is False
        mixin.viewFrames = [far, near]
        assert mixin.shadows.planner.lightInView((0, 0, 0), light) is True
        mixin.viewFrames = [far]
        assert mixin.shadows.planner.lightInView((0, 0, 0), light) is False
