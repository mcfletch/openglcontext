"""Unit tests for the shadow-pass frame-to-frame caching (R1/R2/R3).

These exercise the camera-independent caster-data cache (R1), the per-light depth
map reuse (R2), and the once-per-light occluder cull (R3) without a GL context, by
driving the mixin methods with controlled fake records/lights.
"""
import types

import numpy as np
import pytest
from vrml.vrml97 import nodepath, nodetypes

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes.shadowmixin import ShadowMapMixin
from OpenGLContext.passes.shadowcaps import ShadowCapabilities
from OpenGLContext.passes import _flat, flatcore, shadowmath
from OpenGLContext.scenegraph.light import SpotLight, PointLight, DirectionalLight
import OpenGLContext.passes.instancing as inst
from OpenGLContext import frustum
from OpenGLContext.arrays import dot
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.boundingvolume import AABoundingBox, UnboundedVolume
from OpenGLContext.passes.shadowplan import ShadowPlanner
from OpenGLContext.passes import shadowplan


CAPS = ShadowCapabilities.from_features(set(), (3, 3))


def _world_points(records):
    """The world points of every caster among ``records``, worked out afresh"""
    return np.concatenate([found[0] for found in ShadowPlanner._casterGeometryBatch(records) if found is not None])


def _world_boxes(records):
    """The world box of every caster among ``records``, worked out afresh"""
    return np.asarray([found[1] for found in ShadowPlanner._casterGeometryBatch(records) if found is not None], dtype='d')


class FakeVolume:
    def __init__(self, points):
        self._points = np.asarray(points, dtype='f')

    def getPoints(self):
        return self._points

    def visible(self, frustum, matrix=None, occlusion=0, mode=None):
        return 1


def _unit_box(scale=1.0):
    return [(x, y, z, 1) for x in (-scale, scale)
            for y in (-scale, scale) for z in (-scale, scale)]


def _record(tmatrix, volume, shape=None):
    """A caster record: (sortKey, mvmatrix, tmatrix, bvolume, path, node)."""
    node = object() if shape is None else shape
    return (None, None, np.asarray(tmatrix, dtype='d'), volume, [node], node)


def _moved(x=0.0, z=0.0):
    """A row-vector translation matrix, as ``transformMatrix()`` returns."""
    matrix = np.eye(4)
    matrix[3, 0] = x
    matrix[3, 2] = z
    return matrix


class TestCasterDataCache:
    """R1: a caster's world points and AABB are camera-independent, and depend
    only on that caster's bounding volume and world transform. They are computed
    once per caster and kept until *that* caster moves -- the scene a game
    actually renders has one car moving through several hundred still trees, and
    recomputing the still ones because the car moved is the whole cost."""

    def _mixin(self, records):
        """A mixin that records which casters it had to derive.

        One entry per caster actually put through the derivation, so the counts
        below read as "how much of the scene was worked out this frame"
        whatever shape the derivation itself takes.
        """
        self.calls = calls = []

        def counting(batch):
            calls.extend(id(record[3]) for record in batch)
            return ShadowPlanner._casterGeometryBatch(batch)

        m = ShadowMapMixin()
        m.shadows.planner._casterGeometryBatch = counting
        m.shadows.planner.casterRecords = lambda: list(records)
        return m

    def test_static_scene_computes_world_geometry_once(self):
        recs = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m = self._mixin(recs)
        m.shadows.planner.refresh()
        m.shadows.planner.refresh()
        m.shadows.planner.refresh()
        assert len(self.calls) == 1

    def test_cached_values_are_exposed(self):
        recs = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m = self._mixin(recs)
        m.shadows.planner.refresh()
        assert m.shadows.planner.points is not None and m.shadows.planner.points.shape[1] == 3
        assert m.shadows.planner._caster_aabb is not None and m.shadows.planner._caster_aabb.shape[1:] == (8, 3)

    def test_moving_a_caster_recomputes(self):
        vol = FakeVolume(_unit_box())
        rec = _record(np.eye(4), vol)
        records = [rec]
        m = self._mixin(records)
        m.shadows.planner.refresh()
        # Simulate a transform change: a fresh matrix object (as the dependency
        # cache would hand back after a rotation field changed).
        moved = np.eye(4)
        moved[3, 0] = 5.0
        records[0] = _record(moved, vol)
        m.shadows.planner.refresh()
        assert len(self.calls) == 2

    def test_only_the_caster_that_moved_is_recomputed(self):
        """One car among the trees: the trees keep what they had."""
        still = [_record(np.eye(4), FakeVolume(_unit_box(s))) for s in (1, 2, 3)]
        moving_volume = FakeVolume(_unit_box())
        records = still + [_record(np.eye(4), moving_volume)]
        m = self._mixin(records)
        m.shadows.planner.refresh()
        assert len(self.calls) == 4
        for step in range(1, 4):
            moved = np.eye(4)
            moved[3, 0] = float(step)
            records[-1] = _record(moved, moving_volume)
            m.shadows.planner.refresh()
        assert len(self.calls) == 7
        assert all(call == id(moving_volume) for call in self.calls[4:])

    def test_a_caster_that_leaves_and_returns_is_recomputed(self):
        """What is kept is this frame's casters, so a scene paging a landscape in
        and out does not accumulate every tile it has ever held."""
        vol = FakeVolume(_unit_box())
        rec = _record(np.eye(4), vol)
        other = _record(np.eye(4), FakeVolume(_unit_box(2.0)))
        records = [rec, other]
        m = self._mixin(records)
        m.shadows.planner.refresh()
        records[:] = [other]
        m.shadows.planner.refresh()
        records[:] = [rec, other]
        m.shadows.planner.refresh()
        assert len(self.calls) == 3

    def test_adding_a_caster_costs_only_the_new_one(self):
        vol = FakeVolume(_unit_box())
        records = [_record(np.eye(4), vol)]
        m = self._mixin(records)
        m.shadows.planner.refresh()
        records.append(_record(np.eye(4), FakeVolume(_unit_box(2.0))))
        m.shadows.planner.refresh()
        assert len(self.calls) == 2

    def test_cached_points_match_fresh_computation(self):
        recs = [_record(np.eye(4), FakeVolume(_unit_box())),
                _record(np.eye(4), FakeVolume(_unit_box(3.0)))]
        m = self._mixin(recs)
        m.shadows.planner.refresh()
        cached = m.shadows.planner.points
        fresh = _world_points(recs)
        assert np.allclose(np.sort(cached, axis=0), np.sort(fresh, axis=0))

    def test_cached_boxes_match_fresh_computation(self):
        recs = [_record(np.eye(4), FakeVolume(_unit_box())),
                _record(_moved(7.0, -3.0), FakeVolume(_unit_box(3.0)))]
        m = self._mixin(recs)
        m.shadows.planner.refresh()
        fresh = _world_boxes(recs)
        assert np.allclose(m.shadows.planner._caster_aabb, fresh)

    def test_a_caster_with_no_volume_contributes_nothing(self):
        recs = [_record(np.eye(4), None),
                _record(np.eye(4), FakeVolume(_unit_box()))]
        m = self._mixin(recs)
        m.shadows.planner.refresh()
        assert m.shadows.planner._caster_aabb.shape == (1, 8, 3)

    def test_no_casters_at_all_leaves_nothing_to_fit(self):
        m = self._mixin([])
        m.shadows.planner.refresh()
        assert m.shadows.planner.points is None and m.shadows.planner._caster_aabb is None

    def test_the_camera_visible_fit_shares_the_same_work(self):
        """The cascades are fitted to what the camera can see, and the caster
        pool is the whole scene -- the first set is a subset of the second, so
        deriving it twice in one frame derives most of the scene twice."""
        recs = [_record(np.eye(4), FakeVolume(_unit_box(s))) for s in (1, 2, 3)]
        m = self._mixin(recs)
        m.shadows.planner._occluderPoints(recs[:2])          # what the camera sees
        m.shadows.planner.refresh()               # the whole caster pool
        assert len(self.calls) == 3

    def test_the_camera_visible_fit_is_still_right(self):
        recs = [_record(_moved(4.0), FakeVolume(_unit_box())),
                _record(np.eye(4), FakeVolume(_unit_box(2.0)))]
        m = self._mixin(recs)
        fresh = _world_points(recs)
        assert np.allclose(m.shadows.planner._occluderPoints(recs), fresh)


class _FakeDirPath(list):
    def __init__(self, tmatrix):
        super().__init__([DirectionalLight(direction=(0, -1, 0))])
        self._t = np.asarray(tmatrix, dtype='d')

    def transformMatrix(self):
        return self._t


class TestDirectionalCullsOncePerLight:
    """R3: a directional light's occluder cull runs once per light, not once per
    cascade. The shared occluder set is rendered into every cascade layer."""

    def _mixin(self, cascades=3):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.effectiveCascades = lambda _most: cascades
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner._caster_aabb = _world_boxes(m.shadows.planner.casters)
        self.cull_calls = 0
        self.depth_calls = 0
        self.cull_frusta = []

        def cull(tr, view, proj):
            self.cull_calls += 1
            self.cull_frusta.append((np.asarray(view), np.asarray(proj)))
            return list(tr)

        def depth(_occ, _view, _proj, grouping=None):  # noqa: ARG001 _renderDepth is called with grouping=
            self.depth_calls += 1

        m.shadows.planner.cullOccluders = cull
        m.shadows._renderDepth = depth
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            bind_layer=lambda *_a: True, unbind=lambda: None, texture=object())
        return m

    def _render(self, m):
        camera_view = shadowmath.look_at_matrix((0, 3, 12), (0, -0.2, -1))
        camera_proj = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 60.0)
        return m.shadows._renderDirectional(
            _FakeDirPath(np.eye(4)), DirectionalLight(direction=(0, -1, 0)),
            0, 0, camera_view, camera_proj,
            occluder_points=np.array([[0, 0, 0], [2, 0, 2], [-2, 0, -2]], dtype='d'))

    def test_cull_runs_once_regardless_of_cascade_count(self):
        m = self._mixin(cascades=3)
        binding = self._render(m)
        assert binding is not None
        assert self.cull_calls == 1                 # not 3
        assert self.depth_calls == 3                # still one depth pass per cascade

    def test_single_cascade_still_one_cull(self):
        m = self._mixin(cascades=1)
        self._render(m)
        assert self.cull_calls == 1
        assert self.depth_calls == 1


class TestDirectionalGroupsOncePerLight:
    """R4: the instance-group partition depends only on the caster set, so a
    directional light builds it once and every cascade reuses it, instead of
    rebuilding it inside each cascade's depth pass."""

    def _mixin(self, cascades=3):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.effectiveCascades = lambda _most: cascades
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner._caster_aabb = _world_boxes(m.shadows.planner.casters)
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.group_calls = 0
        self.groupings_seen = []

        sentinel = ([], list(m.shadows.planner.casters))

        def grouping(_records):
            self.group_calls += 1
            return sentinel

        def depth(_occ, _view, _proj, grouping=None):
            self.groupings_seen.append(grouping)

        m.shadows._depthGrouping = grouping
        m.shadows._renderDepth = depth
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            bind_layer=lambda *_a: True, unbind=lambda: None, texture=object())
        self.sentinel = sentinel
        return m

    def _render(self, m):
        camera_view = shadowmath.look_at_matrix((0, 3, 12), (0, -0.2, -1))
        camera_proj = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 60.0)
        return m.shadows._renderDirectional(
            _FakeDirPath(np.eye(4)), DirectionalLight(direction=(0, -1, 0)),
            0, 0, camera_view, camera_proj,
            occluder_points=np.array([[0, 0, 0], [2, 0, 2], [-2, 0, -2]], dtype='d'))

    def test_grouping_built_once_and_shared(self):
        m = self._mixin(cascades=3)
        self._render(m)
        assert self.group_calls == 1                       # not 3
        assert len(self.groupings_seen) == 3               # one per cascade
        # every cascade drew from the same precomputed grouping
        assert all(g is self.sentinel for g in self.groupings_seen)


class TestDepthGroupingCache:
    """R5: the instance-group partition is invariant while the caster set is
    unchanged, so it is cached across frames (and reused by both directional
    lights when they share an occluder set) instead of rebuilt every frame."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.instancing_enabled = True
        m.instanceMinimum = lambda: 2
        m.batchingFunctions = lambda: (lambda _path: 'geo', lambda _path: True)
        m.shadows.planner._caster_sig = ('sceneA',)
        return m

    def _records(self, n=3):
        # records whose path identity is stable (what the cache keys on)
        return [(_shared_path(i)) for i in range(n)]

    def setup_method(self):
        self._real = inst.build_instance_groups
        self.calls = 0

        def counting(records, **kw):
            self.calls += 1
            return self._real(records, **kw)

        inst.build_instance_groups = counting
        self._inst = inst

    def teardown_method(self):
        self._inst.build_instance_groups = self._real

    def test_repeated_same_set_builds_once(self):
        m = self._mixin()
        recs = self._records()
        a = m.shadows._depthGrouping(recs)
        b = m.shadows._depthGrouping(recs)
        assert self.calls == 1
        assert a is b

    def test_changed_caster_signature_rebuilds(self):
        m = self._mixin()
        recs = self._records()
        m.shadows._depthGrouping(recs)
        m.shadows.planner._caster_sig = ('sceneB',)     # a caster moved
        m.shadows._depthGrouping(recs)
        assert self.calls == 2

    def test_changed_visible_set_rebuilds(self):
        m = self._mixin()
        m.shadows._depthGrouping(self._records(3))
        m.shadows._depthGrouping(self._records(2))   # a caster left the light frustum
        assert self.calls == 2

    def test_two_lights_same_set_share_one_build(self):
        m = self._mixin()
        recs = self._records()
        # both directional lights cull to the same occluder set this frame
        m.shadows._depthGrouping(recs)
        m.shadows._depthGrouping(recs)
        assert self.calls == 1

    def test_instancing_disabled_returns_singles(self):
        m = self._mixin()
        m.instancing_enabled = False
        recs = self._records()
        groups, singles = m.shadows._depthGrouping(recs)
        assert groups == [] and singles == recs
        assert self.calls == 0


class TestDepthGroupingOfASubset:
    """A cube face or a cascade draws some of the frame's casters: its groups are cut from the frame's own, not grouped again."""

    def _mixin(self, recs):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.instancing_enabled = True
        m.instanceMinimum = lambda: 2
        loner = recs[0][5]
        m.batchingFunctions = lambda: (lambda _shape: 'geo', lambda shape: shape is not loner)
        m.shadows.planner._caster_sig = ('scene',)
        m.shadows.planner.casters = recs
        return m

    def setup_method(self):
        self._real = inst.build_instance_groups
        self.sets = []

        def counting(records, **kw):
            self.sets.append(len(records))
            return self._real(records, **kw)

        inst.build_instance_groups = counting

    def teardown_method(self):
        inst.build_instance_groups = self._real

    def _records(self, n=8):
        return [_shared_path(100 + i) for i in range(n)]

    def test_the_frames_casters_are_grouped_once_whatever_the_views(self):
        recs = self._records()
        m = self._mixin(recs)

        m.shadows._depthGrouping([recs[1], recs[2], recs[3]])
        m.shadows._depthGrouping([recs[2], recs[5], recs[6], recs[7]])

        assert self.sets == [len(recs)]

    def test_a_subset_keeps_the_members_it_holds_in_the_frames_order(self):
        recs = self._records()
        m = self._mixin(recs)

        groups, singles = m.shadows._depthGrouping([recs[0], recs[1], recs[3], recs[6]])

        (group,) = groups
        assert [id(each) for each in group.members] == [id(recs[1]), id(recs[3]), id(recs[6])]
        assert singles == [recs[0]]

    def test_a_subset_world_is_cut_from_the_frames(self):
        recs = []
        for number, rec in enumerate(self._records()):
            world = np.eye(4)
            world[3, 0] = number
            recs.append((None, np.eye(4), world, None, rec[4], rec[5]))
        m = self._mixin(recs)

        (group,), _ = m.shadows._depthGrouping([recs[2], recs[3], recs[5]])

        assert inst.group_world(group)[:, 3, 0].tolist() == [2.0, 3.0, 5.0]

    def test_a_set_that_is_not_the_frames_is_grouped_by_itself(self):
        recs = self._records()
        m = self._mixin(recs)
        stranger = self._records(12)[8:]

        m.shadows._depthGrouping(recs[:3] + stranger)

        assert self.sets == [len(recs), 7]

    def test_a_subset_of_a_moved_scene_is_cut_from_the_regrouped_frame(self):
        recs = self._records()
        m = self._mixin(recs)
        m.shadows._depthGrouping(recs[1:4])

        m.shadows.planner._caster_sig = ('scene', 'moved')
        m.shadows._depthGrouping(recs[1:4])

        assert self.sets == [len(recs), len(recs)]

    def test_the_frames_grouping_is_kept_while_the_shapes_are_the_same(self):
        box = basenodes.Box()
        shapes = [basenodes.Shape(geometry=box, appearance=basenodes.Appearance()) for _ in range(6)]
        recs = [(None, None, np.eye(4), None, [shape], shape) for shape in shapes]
        m = self._mixin(recs)
        (before, *_), _ = m.shadows._depthGrouping(recs)
        before.world = np.zeros((1, 4, 4))
        moved = [(None, None, np.eye(4) * 2, None, rec[4], rec[5]) for rec in recs]

        m.shadows.planner.casters = moved
        m.shadows.planner._caster_sig = ('scene', 'moved')
        (after, *_), _ = m.shadows._depthGrouping(moved)

        assert after is before
        assert after.members[0] is moved[1]
        assert after.world is None


class _Figure:
    """A skinned mesh that answers a joint claim as the palette does: its matrices once, then none."""

    skin_joints = ()

    def __init__(self, base, posed=True):
        self.base = base
        self.posed = posed
        self.claims = 0
        self.pending = np.zeros((2, 4, 4)) + base

    def skin_claim(self, _mode):
        self.claims += 1
        if not self.posed:
            return None
        matrices, self.pending = self.pending, None
        return self.base, matrices


class _Palette:
    def __init__(self):
        self.written = []

    def write_runs(self, entries):
        self.written.append(list(entries))


class TestJointBasesAreClaimedOncePerFrame:
    """Every view of a frame draws some of the same figures; each figure's palette range is claimed once."""

    @pytest.fixture
    def palette(self, monkeypatch):
        from OpenGLContext.scenegraph import skinning
        palette = _Palette()
        monkeypatch.setattr(skinning, 'palette_for', lambda _mode: palette)
        return palette

    @staticmethod
    def _crowd(figures):
        records = []
        for figure in figures:
            node = types.SimpleNamespace(geometry=figure)
            records.append((None, np.eye(4), np.eye(4), None, [node], node))
        master = inst.InstanceGroup('key', figures[0], None, records)
        return master

    def test_each_figure_is_claimed_once_however_many_views_draw_it(self, palette):
        figures = [_Figure(10 * number) for number in range(6)]
        master = self._crowd(figures)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()

        views = [m.shadows._jointBases(master.subset(rows)) for rows in ([0, 1, 2], [2, 3], [1, 5], [0, 1, 2, 3, 4, 5])]

        assert [figure.claims for figure in figures] == [1] * 6
        assert views[1][figures[2]] == 20 and views[1][figures[3]] == 30
        assert len(views[3]) == 6

    def test_the_palette_is_written_once_with_every_figure_posed_this_frame(self, palette):
        figures = [_Figure(10 * number) for number in range(4)]
        master = self._crowd(figures)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()

        m.shadows._jointBases(master.subset([0, 1]))
        m.shadows._jointBases(master.subset([2, 3]))

        assert len(palette.written) == 1
        assert sorted(base for base, _ in palette.written[0]) == [0, 10, 20, 30]

    def test_a_view_of_posed_figures_is_skinned_though_the_crowd_holds_an_unposed_one(self, palette):
        figures = [_Figure(0), _Figure(10, posed=False), _Figure(20)]
        master = self._crowd(figures)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()

        posed = m.shadows._jointBases(master.subset([0, 2]))
        with_unposed = m.shadows._jointBases(master.subset([0, 1]))

        assert posed[figures[0]] == 0 and posed[figures[2]] == 20
        assert with_unposed is None
        assert [figure.claims for figure in figures] == [1, 1, 1]
        # Figure 0 and 2 were posed in this frame, so their matrices went up whatever the unposed one did.
        assert sorted(base for base, _ in palette.written[0]) == [0, 20]

    def test_figures_are_claimed_again_the_next_frame(self, palette):
        figures = [_Figure(0), _Figure(10)]
        master = self._crowd(figures)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()
        m.shadows._jointBases(master)

        m._beginDepthFrame()
        m.shadows._jointBases(master)

        assert [figure.claims for figure in figures] == [2, 2]

    def test_the_colour_pass_reads_the_claims_the_shadow_views_made(self, palette):
        figures = [_Figure(10 * number) for number in range(4)]
        master = self._crowd(figures)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()
        m.shadows._jointBases(master.subset([0, 1, 2]))

        seen = inst.instance_joint_bases(m, self._crowd(figures))

        assert [figure.claims for figure in figures] == [1, 1, 1, 1]
        assert seen == {figure: figure.base for figure in figures}
        assert len(palette.written) == 1

    def test_a_pass_that_keeps_no_claims_claims_the_group_itself(self, palette):
        figures = [_Figure(10 * number) for number in range(3)]

        seen = inst.instance_joint_bases(types.SimpleNamespace(), self._crowd(figures))

        assert [figure.claims for figure in figures] == [1, 1, 1]
        assert seen == {figure: figure.base for figure in figures}

    def test_a_group_of_geometry_without_joints_has_no_bases(self, palette):
        group = self._crowd([_Figure(0)])
        group.geometry = types.SimpleNamespace()
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m._beginDepthFrame()

        assert m.shadows._jointBases(group) is None


class _RecordingShader:
    """The calls a depth pass makes of its shader program, in order."""

    def __init__(self):
        self.calls = []

    def use_depth(self):
        self.calls.append('use')

    def set_matrices(self, modelview, projection, program=None):
        self.calls.append('matrices')

    def set_instancing(self, enabled, program=None):
        self.calls.append(('instancing', enabled))

    def set_wave(self, style, program=None):
        self.calls.append('wave')

    def set_skinning(self, base, program=None, instanced=False):
        self.calls.append(('skinning', base))


class TestDepthGroupsSetTheProgramOnce:
    """A run of instanced groups is drawn with the depth program set up once, not once a group."""

    @pytest.fixture
    def drawn(self, monkeypatch):
        drawn = []
        monkeypatch.setattr(
            inst, 'draw_instanced_mesh',
            lambda gpu, modelviews, ids, material=None, joint_bases=None, copies=0:
                drawn.append(None if joint_bases is None else list(joint_bases)))
        return drawn

    @staticmethod
    def _group(skinned):
        geometry = types.SimpleNamespace(instanceGPU=lambda mode: 'gpu')
        if skinned:
            geometry.skin_joints = ()
        group = inst.InstanceGroup('key', geometry, None, [])
        group.world = np.stack([np.eye(4)] * 3)
        return group

    def _mixin(self, bases):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.projection = np.eye(4, dtype='f')
        m.shadows._jointBases = lambda group: bases.get(group)
        m.instancing_enabled = True
        return m

    def test_matrices_instancing_and_wave_are_set_once_for_the_run(self, drawn):
        shader = _RecordingShader()
        groups = [self._group(False) for _ in range(5)]

        self._mixin({}).shadows._renderDepthGroups(groups, shader, 7, np.eye(4))

        assert len(drawn) == 5
        assert shader.calls.count('matrices') == 1
        assert shader.calls.count(('instancing', True)) == 1
        assert shader.calls.count('wave') == 1
        assert shader.calls[-1] == ('instancing', False)
        assert shader.calls.count(('skinning', None)) == 1

    def test_skinning_is_set_where_it_changes_between_groups(self, drawn):
        shader = _RecordingShader()
        groups = [self._group(skinned) for skinned in (False, True, True, False, True)]
        bases = {group: {'g': 0} for group in groups if hasattr(group.geometry, 'skin_joints')}
        m = self._mixin(bases)
        real = inst.member_joint_bases
        inst.member_joint_bases = lambda bases, members, counts: [0]
        try:
            m.shadows._renderDepthGroups(groups, shader, 7, np.eye(4))
        finally:
            inst.member_joint_bases = real

        skinning = [call for call in shader.calls if isinstance(call, tuple) and call[0] == 'skinning']
        assert skinning == [('skinning', None), ('skinning', 0), ('skinning', None), ('skinning', 0), ('skinning', None)]
        assert drawn == [None, [0], [0], None, [0]]

    def test_the_program_is_left_with_instancing_and_skinning_off(self, drawn):
        shader = _RecordingShader()
        groups = [self._group(True)]
        m = self._mixin({groups[0]: {'g': 0}})
        real = inst.member_joint_bases
        inst.member_joint_bases = lambda bases, members, counts: [0]
        try:
            m.shadows._renderDepthGroups(groups, shader, 7, np.eye(4))
        finally:
            inst.member_joint_bases = real

        assert shader.calls[-2:] == [('instancing', False), ('skinning', None)]

    def test_a_group_that_fails_is_reported_and_the_next_one_sets_the_program_again(self, drawn):
        shader = _RecordingShader()
        broken = self._group(False)
        broken.geometry = types.SimpleNamespace(instanceGPU=lambda mode: 1 / 0)
        groups = [self._group(False), broken, self._group(False)]
        m = self._mixin({})
        failed = []
        m.renderFailed = lambda what, node, err: failed.append(what)

        m.shadows._renderDepthGroups(groups, shader, 7, np.eye(4))

        assert failed == ['instanced shadow depth']
        assert len(drawn) == 2
        assert shader.calls.count('matrices') == 2


class _Shape:
    geometry = object()
    appearance = None


_SHARED_PATHS = {}


def _shared_path(i):
    """A stable (sortKey, mv, tmatrix, bvolume, path, node) record; the path
    identity is reused per index so the cache key is stable across calls."""
    if i not in _SHARED_PATHS:
        _SHARED_PATHS[i] = [_Shape()]
    return (None, np.eye(4), np.eye(4), None, _SHARED_PATHS[i],
            _SHARED_PATHS[i][-1])


class _StableSpotPath(list):
    """A path whose transformMatrix() returns the SAME object until explicitly
    moved -- mirroring the real dependency-cached transform."""

    def __init__(self, tmatrix):
        super().__init__([SpotLight(location=(0, 5, 0), direction=(0, -1, 0),
                                    cutOffAngle=0.5)])
        self._t = np.asarray(tmatrix, dtype='f')

    def transformMatrix(self):
        return self._t

    def move(self, tmatrix):
        self._t = np.asarray(tmatrix, dtype='f')


class TestSpotMapReuse:
    """R2: a spot light's depth map is camera-independent. When neither the light
    nor any caster has moved, the previous frame's depth map is reused and the
    depth pass (bind_layer + _renderDepth) is skipped entirely -- but a binding is
    still returned each frame (its matrix folds in the moving camera)."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner.points = np.array([[0, 0, 0], [2, 2, 2], [-2, -2, -2]], dtype='d')
        m.shadows.planner._caster_sig = ('sceneA',)
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.binds = 0
        self.depths = 0

        def bind_layer(*_a):
            self.binds += 1
            return True

        def render_depth(_occ, _v, _p):
            self.depths += 1

        m.shadows._renderDepth = render_depth
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=7, bind_layer=bind_layer, unbind=lambda: None)
        return m

    def test_first_frame_renders(self):
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        b = m.shadows._renderSpot(path, path[0], 0, 0)
        assert b is not None
        assert self.depths == 1 and self.binds == 1

    def test_a_spot_with_a_radius_culls_by_its_reach(self):
        m = self._mixin()
        reaches = []
        m.shadows.planner.castersWithin = lambda tr, _v, _p, reach=None: reaches.append(reach) or list(tr)
        path = _StableSpotPath(np.eye(4))
        path[0].radius = 9.0
        m.shadows._renderSpot(path, path[0], 0, 0)
        assert len(reaches) == 1 and reaches[0][1] == pytest.approx(9.0)

    def test_static_scene_reuses_map(self):
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        for _ in range(5):
            b = m.shadows._renderSpot(path, path[0], 0, 0)
            assert b is not None            # binding returned every frame
        assert self.depths == 1             # depth pass ran only once
        assert self.binds == 1

    def test_moving_light_rerenders(self):
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        m.shadows._renderSpot(path, path[0], 0, 0)
        moved = np.eye(4)
        moved[3, 0] = 3.0
        path.move(moved)
        m.shadows._renderSpot(path, path[0], 0, 0)
        assert self.depths == 2

    def test_moving_a_caster_rerenders(self):
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        m.shadows._renderSpot(path, path[0], 0, 0)
        m.shadows.planner.casters = [_record(np.eye(4), m.shadows.planner.casters[0][3])]    # a caster moved this frame
        m.shadows._renderSpot(path, path[0], 0, 0)
        assert self.depths == 2

    def test_a_caster_set_that_equals_an_earlier_one_in_value_is_not_the_same_set(self):
        """The map is of the caster objects it was drawn from, so objects that stand where those stood and are others draw it again"""
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        m.shadows._renderSpot(path, path[0], 0, 0)
        first = m.shadows.planner.casters
        m.shadows.planner.casters = [_record(np.eye(4), first[0][3])]
        m.shadows._renderSpot(path, path[0], 0, 0)
        m.shadows.planner.casters = first
        m.shadows._renderSpot(path, path[0], 0, 0)
        assert self.depths == 3

    def test_reallocated_texture_rerenders(self):
        m = self._mixin()
        path = _StableSpotPath(np.eye(4))
        m.shadows._renderSpot(path, path[0], 0, 0)
        # Simulate the depth array being reallocated (new GL texture id).
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=99, bind_layer=lambda *_a: (setattr(self, 'binds', self.binds+1) or True),
            unbind=lambda: None)
        m.shadows._renderSpot(path, path[0], 0, 0)
        assert self.depths == 2


class TestSpotMapFollowsTheLight:
    """A spot light's map is reused only while the light's own fields are as they were.

    The light's transform is the same object after a field of the light is set, so the transform
    alone does not say that the light has moved.
    """

    def _mixin(self, drawn):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner.points = np.array([[0, 0, 0], [2, 2, 2], [-2, -2, -2]], dtype='d')
        m.shadows.planner._caster_sig = ('sceneA',)
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        m.shadows._renderDepth = lambda _occ, view, proj: drawn.append((view.tobytes(), proj.tobytes()))
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=7, bind_layer=lambda *_a: True, unbind=lambda: None)
        return m

    def test_the_map_follows_every_field_of_the_light(self):
        from OpenGLContext.testing.memo import check_memo_inputs
        drawn = []
        path = _StableSpotPath(np.eye(4))
        light = path[0]
        held = self._mixin(drawn)

        def ask():
            held.shadows._renderSpot(path, light, 0, 0)
            return drawn[-1]

        def fresh():
            again = []
            self._mixin(again).shadows._renderSpot(path, light, 0, 0)
            return again[-1]

        check_memo_inputs(ask, [
            ('light.location', lambda: setattr(light, 'location', (2.0, 5.0, 0.0))),
            ('light.direction', lambda: setattr(light, 'direction', (0.2, -1.0, 0.0))),
            ('light.cutOffAngle', lambda: setattr(light, 'cutOffAngle', 0.9)),
        ], fresh=fresh, same=lambda a, b: a == b)

    def test_a_bias_and_a_radius_change_what_is_bound_and_draw_nothing_again(self):
        drawn = []
        path = _StableSpotPath(np.eye(4))
        light = path[0]
        held = self._mixin(drawn)
        first = held.shadows._renderSpot(path, light, 0, 0)
        light.shadowBias = 4 * light.shadowBias
        light.radius = 3.0
        second = held.shadows._renderSpot(path, light, 0, 0)
        assert len(drawn) == 1
        assert not np.array_equal(first['bias'], second['bias'])

    def test_a_flicker_of_intensity_and_colour_draws_nothing_again(self):
        drawn = []
        path = _StableSpotPath(np.eye(4))
        light = path[0]
        held = self._mixin(drawn)
        held.shadows._renderSpot(path, light, 0, 0)
        for n in range(6):
            light.intensity = 0.5 + 0.1 * n
            light.color = (1.0, 0.5 + 0.05 * n, 0.2)
            light.ambientIntensity = 0.01 * n
            assert held.shadows._renderSpot(path, light, 0, 0) is not None
        assert len(drawn) == 1

    def test_a_map_is_the_light_s_to_whom_it_was_drawn(self):
        """Two lights that would draw the same map do not share a layer's claim: a light that reclaims it draws again"""
        drawn = []
        first, second = _StableSpotPath(np.eye(4)), _StableSpotPath(np.eye(4))
        held = self._mixin(drawn)
        held.shadows._renderSpot(first, first[0], 0, 0)
        held.shadows._renderSpot(second, second[0], 0, 0)
        held.shadows._renderSpot(first, first[0], 0, 0)
        assert len(drawn) == 3


class TestPointMapFollowsTheLight:
    """The cube of a point light is reused only while the light's location is where it was drawn from"""

    def test_the_cube_follows_the_location(self):
        from OpenGLContext.testing.memo import check_memo_inputs
        mixin = TestPointMapReuse()
        path = _StablePointPath(np.eye(4))
        light = path[0]

        def make(drawn):
            m = mixin._mixin()
            m.shadows._renderDepth = lambda _occ, view, _p: drawn.append(view.tobytes())
            return m

        held_faces = []
        held = make(held_faces)

        def ask():
            held.shadows._renderPoint(path, light, 0, 0)
            return tuple(held_faces[-6:])

        def fresh():
            faces = []
            make(faces).shadows._renderPoint(path, light, 0, 0)
            return tuple(faces)

        check_memo_inputs(ask, [
            ('light.location', lambda: setattr(light, 'location', (3.0, 5.0, 0.0))),
            ('light.location again', lambda: setattr(light, 'location', (3.0, 5.0, 2.0))),
        ], fresh=fresh, same=lambda a, b: a == b)


class _StablePointPath(list):
    def __init__(self, tmatrix):
        super().__init__([PointLight(location=(0, 5, 0), attenuation=(1, 0, 0),
                                     intensity=1.0)])
        self._t = np.asarray(tmatrix, dtype='f')

    def transformMatrix(self):
        return self._t


class TestPointMapReuse:
    """R2 for point lights: the whole cube map is camera-independent, so an
    unchanged light + caster set reuses every face."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.frustum = None
        m.shader_program = types.SimpleNamespace(
            shadow_cube_array=False, MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_cube_resolution = 256
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner.points = np.array([[0, 0, 0], [1, 1, 1]], dtype='d')
        m.shadows.planner._caster_sig = ('sceneA',)
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.faces = 0
        self.depths = 0

        def bind_face(_face, _size=None):
            self.faces += 1
            return True

        m.shadows._renderDepth = lambda _occ, _v, _p: setattr(self, 'depths', self.depths + 1)
        m.shadows.maps.cube = lambda _slot: types.SimpleNamespace(
            texture=5, bind_face=bind_face, unbind=lambda: None)
        return m

    def test_static_scene_reuses_cube(self):
        m = self._mixin()
        path = _StablePointPath(np.eye(4))
        for _ in range(4):
            b = m.shadows._renderPoint(path, path[0], 0, 0)
            assert b is not None
        assert self.faces == 6      # bound once, on the first frame only
        assert self.depths == 6

    def test_a_flicker_of_intensity_and_colour_draws_no_face_again(self):
        m = self._mixin()
        path = _StablePointPath(np.eye(4))
        light = path[0]
        m.shadows._renderPoint(path, light, 0, 0)
        for n in range(6):
            light.intensity = 0.5 + 0.1 * n
            light.color = (1.0, 0.5 + 0.05 * n, 0.2)
            assert m.shadows._renderPoint(path, light, 0, 0) is not None
        assert self.faces == 6
        assert self.depths == 6


class _PointReachRig:
    """A mixin, two casters and a point light with a radius, drawn with the real reach and the depth render counted"""

    def _mixin(self, radius=10.0):
        self.radius = radius
        self.path = None
        self.near = self._at(-3.0)
        self.far = self._at(-60.0)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.frustum = None
        m.shader_program = types.SimpleNamespace(shadow_cube_array=False, MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_cube_resolution = 256
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.planner.castersWithin = lambda tr, _v, _p, reach=None: list(tr)
        self.depths = 0
        m.shadows._renderDepth = lambda _occ, _v, _p: setattr(self, 'depths', self.depths + 1)
        m.shadows.maps.cube = lambda _slot: types.SimpleNamespace(texture=5, bind_face=lambda _face, _size=None: True, unbind=lambda: None)
        self._place(m)
        return m

    @staticmethod
    def _at(z, node=None):
        moved = np.eye(4)
        moved[3, :3] = (0.0, 0.0, z)
        return _record(moved, AABoundingBox(center=(0, 0, 0), size=(1.0, 1.0, 1.0)), node)

    def _place(self, m):
        m.shadows.planner.casters = [self.near, self.far]
        m.shadows.planner.points = np.array([[0, 0, -60.0], [0, 0, -3.0]], dtype='d')
        m.shadows.planner._caster_sig = (id(self.near[2]), id(self.far[2]))  # noqa: OGC131 the pass's own signature, of nodes the test holds

    def _draw(self, m):
        path = self.path = getattr(self, 'path', None) or _StablePointPath(np.eye(4))
        path[0].radius = self.radius
        m.shadows.planner._caster_poses = m.shadows.planner._casterPoses(m.shadows.planner.casters)   # what _refreshCasterData does at the start of a frame
        return m.shadows._renderPoint(path, path[0], 0, 0)

class TestPointMapOfCastersInReach(_PointReachRig):
    """A point light with a radius lights nothing past it, so its cube follows the casters inside the radius and not the rest of the scene."""

    def test_a_caster_past_the_radius_moving_leaves_the_cube(self):
        m = self._mixin()
        self._draw(m)
        self.far = self._at(-61.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 6

    def test_a_caster_inside_the_radius_moving_redraws_the_cube(self):
        m = self._mixin()
        self._draw(m)
        self.near = self._at(-4.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 12

    def test_a_caster_coming_inside_the_radius_redraws_the_cube(self):
        m = self._mixin()
        self._draw(m)
        self.far = self._at(-5.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 12

    def test_a_pose_inside_the_radius_redraws_the_cube(self):
        figure = types.SimpleNamespace(geometry=types.SimpleNamespace(skin_joints=[0], skin_version=1))
        m = self._mixin()
        self.near = self._at(-3.0, figure)
        self._place(m)
        self._draw(m)
        figure.geometry.skin_version = 2

        self._draw(m)

        assert self.depths == 12

    def test_a_pose_past_the_radius_leaves_the_cube(self):
        figure = types.SimpleNamespace(geometry=types.SimpleNamespace(skin_joints=[0], skin_version=1))
        m = self._mixin()
        self.far = self._at(-60.0, figure)
        self._place(m)
        self._draw(m)
        figure.geometry.skin_version = 2

        self._draw(m)

        assert self.depths == 6

    def test_the_casters_inside_the_radius_are_found_once_while_nothing_moves(self, monkeypatch):
        m = self._mixin()
        asked = []
        real = ShadowPlanner._beyondReach
        monkeypatch.setattr(shadowplan.ShadowPlanner, '_beyondReach', staticmethod(lambda boxes, reach: asked.append(1) or real(boxes, reach)))

        for _ in range(4):
            self._draw(m)

        assert len(asked) == 1

    def test_the_casters_inside_the_radius_are_found_again_for_a_light_that_moves(self, monkeypatch):
        m = self._mixin()
        asked = []
        real = ShadowPlanner._beyondReach
        monkeypatch.setattr(shadowplan.ShadowPlanner, '_beyondReach', staticmethod(lambda boxes, reach: asked.append(1) or real(boxes, reach)))
        self._draw(m)
        self.radius = 20.0

        self._draw(m)

        assert len(asked) == 2

    def test_the_casters_inside_the_radius_are_found_again_when_a_caster_moves(self, monkeypatch):
        m = self._mixin()
        asked = []
        real = ShadowPlanner._beyondReach
        monkeypatch.setattr(shadowplan.ShadowPlanner, '_beyondReach', staticmethod(lambda boxes, reach: asked.append(1) or real(boxes, reach)))
        self._draw(m)
        self.near = self._at(-4.0)
        self._place(m)

        self._draw(m)

        assert len(asked) == 2

    def test_a_light_without_a_radius_follows_the_whole_scene(self):
        m = self._mixin(radius=float('inf'))
        self._draw(m)
        self.far = self._at(-61.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 12

    def test_the_depth_range_is_fitted_to_the_casters_inside_the_radius(self):
        m = self._mixin()

        binding = self._draw(m)

        assert binding['far'] < 15.0


class TestPointFacesCutFromTheCastersInReach(_PointReachRig):
    """Each face of a point light's cube is given the casters in its own frustum, and none where there are none"""

    def _mixin(self, radius=10.0):
        m = super()._mixin(radius)
        del m.shadows.planner.castersWithin   # the real cull
        self.faces = []
        m.shadows._renderDepth = lambda occ, _v, _p: self.faces.append(list(occ))
        return m

    def test_a_caster_is_drawn_into_the_faces_that_see_it_only(self):
        m = self._mixin()

        self._draw(m)

        assert len(self.faces) == 1
        assert self.faces[0][0] is self.near

    def test_a_caster_past_the_radius_is_given_to_no_face(self):
        m = self._mixin()
        self.near = self._at(-30.0)
        self._place(m)

        self._draw(m)

        assert self.faces == []



class _FakeCubeMap:
    """A cube map that records the order in which its faces are cleared and its layers kept"""

    def __init__(self, layers_ok=True):
        self.events = []
        self.layers_ok = layers_ok
        self.texture = 5

    def bind_face(self, *args):
        self.events.append(('face', args[-2] if len(args) == 3 else args[0]))
        return True

    def keep_layers(self, _size=None):
        self.events.append(('layers',))
        return self.layers_ok

    def unbind(self):
        self.events.append(('unbind',))


class TestLayeredCube:
    """A point light's instanced casters are drawn into all six faces by one instanced draw, the rest face by face"""

    def _mixin(self, pool, groups=('group',), singles=(), layered=True):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.frustum = None
        m.shadow_cube_resolution = 256
        m.shadows.planner.caps = types.SimpleNamespace(has_vertex_layer=layered)
        m.shader_program = types.SimpleNamespace(use_layered_depth=lambda: 9)
        m.shadows.planner.casters = pool
        m.shadows._depthGrouping = lambda _casters: (list(groups), list(singles))
        self.draws = []
        m.shadows._renderDepth = lambda occ, view, _proj, grouping=None, layers=None: self.draws.append((list(occ), grouping, layers, view))
        return m

    @staticmethod
    def _at(z):
        moved = np.eye(4)
        moved[3, :3] = (0.0, 0.0, z)
        return _record(moved, AABoundingBox(center=(0, 0, 0), size=(1.0, 1.0, 1.0)), None)

    def _render(self, m, smap, pool, slot=0, cube_array=False, reach=None):
        return m.shadows._renderCubeFaces(smap, np.zeros(3), shadowmath.cube_projection(0.1, 50.0), slot, cube_array, reach, pool)

    def test_the_groups_are_drawn_once_into_every_face_after_the_faces_are_cleared(self):
        pool = [self._at(-3.0)]
        m = self._mixin(pool)
        smap = _FakeCubeMap()

        assert self._render(m, smap, pool) is True

        assert [e for e in smap.events if e[0] != 'unbind'] == [('face', f) for f in range(6)] + [('layers',)]
        (occ, grouping, layers, _view), = self.draws
        assert occ == [] and grouping == (['group'], [])
        assert layers[0].shape == (6, 4, 4) and layers[1] == 0

    def test_a_cube_in_an_array_writes_the_layers_of_its_own_slot(self):
        pool = [self._at(-3.0)]
        m = self._mixin(pool)

        self._render(m, _FakeCubeMap(), pool, slot=2, cube_array=True)

        assert self.draws[0][2][1] == 12

    def test_a_single_is_drawn_into_the_faces_that_see_it_only(self):
        single = self._at(-3.0)
        pool = [single]
        m = self._mixin(pool, groups=(), singles=(single,))

        self._render(m, _FakeCubeMap(), pool)

        assert len(self.draws) == 1
        assert self.draws[0][0] == [single] and self.draws[0][1] == ([], [single]) and self.draws[0][2] is None

    def test_without_a_vertex_layer_every_face_is_drawn_on_its_own(self):
        pool = [self._at(-3.0)]
        m = self._mixin(pool, layered=False)
        m.shadows.planner.castersWithin = lambda casters, _view, _proj, reach=None: list(casters)
        smap = _FakeCubeMap()

        self._render(m, smap, pool)

        assert len(self.draws) == 6 and all(draw[2] is None for draw in self.draws)
        assert ('layers',) not in smap.events

    def test_the_option_turns_it_off(self):
        pool = [self._at(-3.0)]
        m = self._mixin(pool)
        m.shadows.planner.castersWithin = lambda casters, _view, _proj, reach=None: list(casters)
        m.contextDefinition = ContextDefinition(shadowing={'layeredCubes': False})
        smap = _FakeCubeMap()

        self._render(m, smap, pool)

        assert ('layers',) not in smap.events

    def test_a_pass_the_driver_will_not_make_is_drawn_face_by_face_from_then_on(self):
        pool = [self._at(-3.0)]
        m = self._mixin(pool)
        m.shadows.planner.castersWithin = lambda casters, _view, _proj, reach=None: list(casters)
        smap = _FakeCubeMap(layers_ok=False)

        assert self._render(m, smap, pool) is True
        first = len(self.draws)
        self._render(m, _FakeCubeMap(), pool)

        assert first == 6 and len(self.draws) == 12
        assert m.shadows._layered_cubes is False

    def test_a_light_with_no_pool_is_drawn_face_by_face(self):
        m = self._mixin([self._at(-3.0)])
        m.shadows.planner.castersWithin = lambda casters, _view, _proj, reach=None: list(casters)
        smap = _FakeCubeMap()

        self._render(m, smap, None, reach=(np.zeros(3), 10.0))

        assert len(self.draws) == 6 and ('layers',) not in smap.events


class TestCasterBoxesOfASubset:
    """The boxes of the records chosen from a list are those a list of only them has"""

    @staticmethod
    def _records():
        records = []
        for z in (-3.0, -60.0, -5.0, -20.0, -7.0):
            moved = np.eye(4)
            moved[3, :3] = (0.0, 0.0, z)
            records.append(_record(moved, AABoundingBox(center=(0, 0, 0), size=(1.0, 2.0, 3.0)), None))
        records.insert(2, _record(np.eye(4), None, None))   # a record with no box
        return records

    def test_a_subset_has_the_boxes_of_a_list_of_just_those_records(self):
        mixin = ShadowMapMixin()
        records = self._records()
        chosen = np.array([0, 2, 3, 5])

        derived = mixin.shadows.planner.casterBoxes(records).subset(chosen, len(records))
        rebuilt = ShadowMapMixin().shadows.planner.casterBoxes([records[i] for i in chosen.tolist()])

        assert derived.boxed == rebuilt.boxed
        assert derived.others == rebuilt.others
        assert np.array_equal(derived.centres, rebuilt.centres)
        assert np.array_equal(derived.halves, rebuilt.halves)
        assert np.array_equal(derived.matrices, rebuilt.matrices)


class TestSpotSlotOwnership:
    """Finding 2: the depth-map cache is keyed by the physical layer, not the
    light. A light that leaves the view frees its slot to another light; when it
    returns and reclaims that layer it must re-render, not sample the depth the
    other light wrote there."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner.points = np.array([[0, 0, 0], [2, 2, 2], [-2, -2, -2]], dtype='d')
        m.shadows.planner._caster_sig = ('sceneA',)
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.depths = 0
        m.shadows._renderDepth = lambda _occ, _v, _p: setattr(self, 'depths', self.depths + 1)
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=7, bind_layer=lambda *_a: True, unbind=lambda: None)
        return m

    def test_returning_light_reclaiming_layer_rerenders(self):
        m = self._mixin()
        a = _StableSpotPath(np.eye(4))
        b = _StableSpotPath(np.eye(4))
        m.shadows._renderSpot(a, a[0], 0, 0)    # A -> slot0/layer0
        assert self.depths == 1
        m.shadows._renderSpot(b, b[0], 0, 1)    # B reclaims slot0/layer0 (A left view)
        assert self.depths == 2
        m.shadows._renderSpot(a, a[0], 0, 0)    # A returns to slot0/layer0
        assert self.depths == 3                    # must re-render, not reuse B's depth


class TestDepthCacheCommit:
    """Finding 3: a slot is recorded as rendered only AFTER the depth pass
    succeeds, so a failed bind/render does not leave the slot marked fresh and
    skipped forever."""

    def _mixin(self, bind_ok):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.casters = [_record(np.eye(4), FakeVolume(_unit_box()))]
        m.shadows.planner.points = np.array([[0, 0, 0], [2, 2, 2]], dtype='d')
        m.shadows.planner._caster_sig = ('sceneA',)
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.depths = 0
        m.shadows._renderDepth = lambda _occ, _v, _p: setattr(self, 'depths', self.depths + 1)
        m.shadows.maps.shared = lambda: types.SimpleNamespace(
            texture=7, bind_layer=lambda *_a: bind_ok[0], unbind=lambda: None)
        return m

    def test_failed_bind_does_not_mark_fresh(self):
        bind_ok = [False]
        m = self._mixin(bind_ok)
        path = _StableSpotPath(np.eye(4))
        b = m.shadows._renderSpot(path, path[0], 0, 0)
        assert b is None                    # bind failed, light skipped this frame
        assert self.depths == 0
        bind_ok[0] = True                   # allocation succeeds next frame
        b = m.shadows._renderSpot(path, path[0], 0, 0)
        assert b is not None
        assert self.depths == 1             # re-attempted, not wrongly skipped


def _real_transform_shape_path():
    """A REAL scenegraph node path: Transform -> Shape(Box), plus the Transform.

    Returns ``(transform, path)`` where ``path.transformMatrix()`` and
    ``path[-1].boundingVolume(mode)`` are backed by the vrml dependency cache --
    the identity contract _casterSignature relies on.
    """
    shape = basenodes.Shape(geometry=basenodes.Box(size=(2, 2, 2)))
    transform = basenodes.Transform(translation=(0, 0, 0), children=[shape])
    return transform, nodepath.NodePath([transform, shape])


class TestCasterSignatureIdentityContract:
    """S2: the caster signature is keyed on ``id()`` of the dependency-cached
    ``transformMatrix()`` / ``boundingVolume()`` objects. The other cache tests
    fake that contract with hand-built stubs; this one drives a REAL scenegraph
    node so a regression in the actual dependency cache (a matrix reused in place,
    or a fresh wrapper per call) would be caught.

    The signature MUST stay stable across reads while nothing moves, and MUST
    change when the Transform's translation/rotation field is mutated -- otherwise
    the R1/R2/R5 shadow caches either freeze on stale geometry or never reuse.
    """

    def _mixin_with_path(self, path):
        # The caster pool is drawn from the frame's own gather, so this is the
        # real pass with the real path in it -- _casterSignature then runs on
        # real transformMatrix()/boundingVolume() ids, which is the point.
        m = flatcore.FlatPass.__new__(flatcore.FlatPass)
        _flat.SGObserver.__init__(m, None, [])
        m.paths = {nodetypes.Rendering: [path]}
        return m

    def test_real_node_signature_is_stable_while_unmoved(self):
        transform, path = _real_transform_shape_path()
        m = self._mixin_with_path(path)
        sig1 = ShadowPlanner._casterSignature(m.shadows.planner.casterRecords())
        sig2 = ShadowPlanner._casterSignature(m.shadows.planner.casterRecords())
        assert sig1 == sig2                 # same cached objects -> same ids
        assert len(sig1) == 1               # one caster in the pool

    def test_real_node_translation_change_moves_signature(self):
        transform, path = _real_transform_shape_path()
        m = self._mixin_with_path(path)
        # Hold the pre-move records: the signature keys on id() of their cached
        # matrix/volume objects, so those objects must stay alive or a freed
        # address could be reused by the post-move matrix and alias the old id.
        before_recs = m.shadows.planner.casterRecords()
        before = ShadowPlanner._casterSignature(before_recs)
        transform.translation = (5.0, 0.0, 0.0)
        after = ShadowPlanner._casterSignature(m.shadows.planner.casterRecords())
        assert after != before              # fresh transformMatrix object -> new id
        assert before_recs                  # keep alive until after the compare

    def test_real_node_rotation_change_moves_signature(self):
        transform, path = _real_transform_shape_path()
        m = self._mixin_with_path(path)
        before_recs = m.shadows.planner.casterRecords()
        before = ShadowPlanner._casterSignature(before_recs)
        transform.rotation = (0.0, 1.0, 0.0, 1.0)
        after = ShadowPlanner._casterSignature(m.shadows.planner.casterRecords())
        assert after != before
        assert before_recs                  # keep alive until after the compare

    def test_refresh_reuses_then_recomputes_on_real_move(self):
        """Drive the full R1 path (_refreshCasterData) on the real node: a static
        node recomputes world geometry once, a moved node recomputes again."""
        transform, path = _real_transform_shape_path()
        m = self._mixin_with_path(path)
        calls = {'n': 0}
        real = ShadowPlanner._casterGeometryBatch

        def counting(batch):
            calls['n'] += len(batch)
            return real(batch)

        m.shadows.planner._casterGeometryBatch = staticmethod(counting)
        m.shadows.planner.refresh()
        m.shadows.planner.refresh()
        assert calls['n'] == 1              # unmoved -> world geometry cached
        transform.translation = (3.0, 0.0, 0.0)
        m.shadows.planner.refresh()
        assert calls['n'] == 2              # moved -> recomputed


class TestCasterGeometryInBatches:
    """Every caster that has to be derived is derived in one pass.

    A caster's world geometry is an eight-row matrix product, a minimum and a
    maximum -- arrays small enough that numpy's cost is the call rather than
    the arithmetic. A scene's worth of them is therefore asked for together,
    and the answer has to be the one the single-caster form gives.
    """

    def _pairs(self):
        return [
            _record(_moved(4.0, -2.0), FakeVolume(_unit_box())),
            _record(np.eye(4), FakeVolume(_unit_box(3.0))),
            _record(_moved(z=11.0), FakeVolume(_unit_box(0.5))),
        ]

    def test_a_batch_matches_one_at_a_time(self):
        records = self._pairs()
        found = ShadowPlanner._casterGeometryBatch(records)
        assert len(found) == len(records)
        for record, batched in zip(records, found):
            single = ShadowPlanner._casterGeometryBatch([record])[0]
            assert np.allclose(batched[0], single[0])
            assert np.allclose(batched[1], single[1])

    def test_a_caster_with_no_volume_answers_nothing(self):
        records = [_record(np.eye(4), None),
                   _record(np.eye(4), FakeVolume(_unit_box()))]
        found = ShadowPlanner._casterGeometryBatch(records)
        assert found[0] is None and found[1] is not None

    def test_a_caster_whose_volume_yields_no_points_answers_nothing(self):
        records = [_record(np.eye(4), FakeVolume(np.zeros((0, 4)))),
                   _record(np.eye(4), FakeVolume(_unit_box()))]
        found = ShadowPlanner._casterGeometryBatch(records)
        assert found[0] is None and found[1] is not None

    def test_an_unbounded_volume_answers_nothing(self):
        found = ShadowPlanner._casterGeometryBatch(
            [_record(np.eye(4), UnboundedVolume())])
        assert found == [None]

    def test_volumes_of_different_point_counts_mix(self):
        """A batch is not one array: a scene holds boxes and point clouds."""
        cloud = np.random.default_rng(3).normal(size=(17, 3))
        records = [_record(_moved(2.0), FakeVolume(_unit_box())),
                   _record(np.eye(4), FakeVolume(cloud)),
                   _record(_moved(-5.0), FakeVolume(_unit_box(2.0)))]
        found = ShadowPlanner._casterGeometryBatch(records)
        assert [f[0].shape for f in found] == [(8, 3), (17, 3), (8, 3)]
        for record, batched in zip(records, found):
            single = ShadowPlanner._casterGeometryBatch([record])[0]
            assert np.allclose(batched[1], single[1])

    def test_three_component_points_are_placed_like_four(self):
        flat = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1)
                         for z in (-1, 1)], dtype='d')
        records = [_record(_moved(6.0), FakeVolume(flat))]
        found = ShadowPlanner._casterGeometryBatch(records)
        assert np.allclose(found[0][0].mean(axis=0), [6, 0, 0])

    def test_an_empty_batch_is_an_empty_answer(self):
        assert ShadowPlanner._casterGeometryBatch([]) == []


class TestTheMemoHitsAcrossFrames:
    """The memo's whole purpose is a still scene costing nothing to re-derive.

    It tells "still" from the transform matrix being the same object it was
    handed last frame, which is what the scenegraph's transform cache
    guarantees. These drive the two callers the way a frame does -- the
    camera-visible fit first, then the whole caster pool -- over a real
    scenegraph, so the identity under test is the one the gather really hands
    out rather than one a stub arranged.
    """

    def _pass_over(self, count=4):
        moves = [basenodes.Transform(
            translation=(index * 3.0, 0, 0),
            children=[basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1)))])
            for index in range(count)]
        scene = basenodes.sceneGraph(children=moves)
        # The shader pass as a frame drives it, built without its GL setup: the
        # gather and the shadow fit are arithmetic over the scenegraph.
        passing = flatcore.FlatPass.__new__(flatcore.FlatPass)
        _flat.SGObserver.__init__(passing, scene, [])
        passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
        self.derived = derived = []
        real = ShadowPlanner._casterGeometryBatch

        def counting(records):
            derived.extend(id(r[3]) for r in records)
            return real(records)

        passing.shadows.planner._casterGeometryBatch = counting
        return passing, moves

    def _frame(self, passing):
        """What renderShadowMaps asks for, in the order it asks."""
        toRender = passing.renderSet(np.eye(4, dtype='f'))
        passing.shadows.planner._occluderPoints(toRender)
        passing.shadows.planner.refresh()
        return toRender

    def test_a_still_scene_derives_each_caster_once(self):
        passing, _moves = self._pass_over(4)
        for _frame in range(5):
            self._frame(passing)
        assert len(self.derived) == 4

    def test_a_caster_that_moves_is_derived_again(self):
        passing, moves = self._pass_over(4)
        self._frame(passing)
        assert len(self.derived) == 4
        moves[2].translation = (0.0, 7.0, 0.0)
        self._frame(passing)
        self._frame(passing)
        assert len(self.derived) == 5

    def test_the_fit_and_the_pool_agree_on_what_they_derived(self):
        passing, _moves = self._pass_over(3)
        toRender = self._frame(passing)
        fresh = _world_points(toRender)
        assert np.allclose(np.sort(passing.shadows.planner._occluderPoints(toRender), axis=0),
                           np.sort(fresh, axis=0))


class TestFarCascadeCullCompleteness:
    """S4: R3 culls the caster pool ONCE against an ortho fitted to the UNION of
    every cascade's receiver corners, then draws the survivors into each cascade
    layer. The claim (asserted in _renderDirectional, never tested) is that this
    union-cull is a superset of every per-cascade frustum, so a caster that
    shadows ONLY the far cascade still survives the single cull.

    This builds near/far cascade corner sets where a caster lies OUTSIDE the near
    cascade's frustum but INSIDE the far one, runs the same union-cull path the
    mixin uses (``shadowmath.directional_cascade`` over the concatenated corners +
    ``_cullOccluders``), and asserts the far-only caster is retained.
    """

    LIGHT_DIR = (0.0, -1.0, 0.0)

    def _cascade_corners(self):
        """Near + far cascade receiver corners from a real camera split, the way
        _renderDirectional derives them (frustum_corners_world over depth slices)."""
        camera_view = shadowmath.look_at_matrix((0, 3, 0), (0, -0.15, -1))
        camera_proj = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 120.0)
        near, far = 0.5, 120.0
        splits = shadowmath.cascade_splits(near, far, 3)

        def depth01(dist):
            clip = np.array([0, 0, -dist, 1.0]) @ np.asarray(camera_proj, dtype='d')
            return float(np.clip(0.5 * (clip[2] / clip[3]) + 0.5, 0.0, 1.0))

        near_corners = shadowmath.frustum_corners_world(
            camera_view, camera_proj, depth01(near), depth01(splits[0]))
        far_corners = shadowmath.frustum_corners_world(
            camera_view, camera_proj, depth01(splits[1]), depth01(splits[2]))
        return near_corners, far_corners

    @staticmethod
    def _ground_caster(corners, label):
        """An AABoundingBox caster centred on the ground under a corner set."""
        c = corners.mean(axis=0)
        bv = AABoundingBox(center=(float(c[0]), 0.0, float(c[2])), size=(2, 2, 2))
        return (None, None, np.eye(4), bv, label)

    def _labels(self, records):
        return {r[4] for r in records}

    def test_far_only_caster_survives_union_cull(self):
        near_corners, far_corners = self._cascade_corners()
        # A control caster in the near cascade keeps _cullOccluders' non-empty
        # result honest: with a single record, its "fall back to full list if
        # nothing survives" would mask a genuine exclusion.
        control = self._ground_caster(near_corners, 'near_control')
        far_caster = self._ground_caster(far_corners, 'far_only')
        records = [control, far_caster]
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS

        # Per-cascade near cull: the far caster is genuinely outside it (the
        # control survives, so this is a real cull, not the empty-set fallback).
        near_view, near_proj = shadowmath.directional_cascade(
            self.LIGHT_DIR, near_corners, texel_snap=0)
        near_survivors = self._labels(m.shadows.planner.cullOccluders(records, near_view, near_proj))
        assert 'near_control' in near_survivors
        assert 'far_only' not in near_survivors     # only shadows the far cascade

        # Single union cull over the concatenated corners, exactly as R3 does.
        union_view, union_proj = shadowmath.directional_cascade(
            self.LIGHT_DIR, np.concatenate([near_corners, far_corners], axis=0),
            texel_snap=0)
        union_survivors = self._labels(
            m.shadows.planner.cullOccluders(records, union_view, union_proj))
        # The far-only caster survives the union cull -> it is drawn into the
        # depth pass and can still shadow the far cascade.
        assert 'far_only' in union_survivors
        assert 'near_control' in union_survivors     # union is a superset of near


class TestDirectionalCascadesDrawOnlyWhatReachesThem:
    """Each cascade of a directional light is drawn with the casters whose boxes reach its volume, not with every caster the light's
    union of cascades holds: a near cascade over a streamed world is a few tiles, and the far one is the scene."""

    def _render(self, records):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.effectiveCascades = lambda _most: 3
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.casters = records
        m.shadows.planner._caster_aabb = _world_boxes(records)
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.drawn: list[list] = []
        m.shadows._renderDepth = lambda occ, _v, _p, grouping=None: self.drawn.append(list(occ))
        m.shadows.maps.shared = lambda: types.SimpleNamespace(bind_layer=lambda *_a: True, unbind=lambda: None, texture=object())
        camera_view = shadowmath.look_at_matrix((0, 3, 12), (0, 3, -40))
        camera_proj = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 80.0)
        m.shadows._renderDirectional(_FakeDirPath(np.eye(4)), DirectionalLight(direction=(0, -1, 0)), 0, 0, camera_view, camera_proj,
                             occluder_points=np.array([[0, 0, 10], [0, 0, -60]], dtype='d'))

    @staticmethod
    def _holds(cascade, record):
        return any(r is record for r in cascade)

    def test_a_far_caster_is_not_drawn_into_the_near_cascade(self):
        near = _record(_moved(0.0, 8.0), FakeVolume(_unit_box()))
        far = _record(_moved(0.0, -55.0), FakeVolume(_unit_box()))
        self._render([near, far])
        assert len(self.drawn) == 3
        assert self._holds(self.drawn[0], near) and not self._holds(self.drawn[0], far)     # the cascade at the camera
        assert self._holds(self.drawn[-1], far)                                              # the farthest reaches it

    def test_a_caster_with_no_volume_is_drawn_into_every_cascade(self):
        unbounded = _record(np.eye(4), None)
        near = _record(_moved(0.0, 8.0), FakeVolume(_unit_box()))
        self._render([near, unbounded])
        assert all(self._holds(cascade, unbounded) for cascade in self.drawn)


class TestSpotMapOfCastersInItsCone:
    """A spot light's map follows the casters inside its cone and radius, so a figure walking where the light does not reach leaves the map as it is."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.lightInView = lambda _pos, _node: True
        m.shadows.maps.layers = lambda: 4
        self.depths = 0
        self.binds = 0
        self.drawn = []

        def render_depth(occluders, view, proj):
            self.depths += 1
            self.drawn.append((list(occluders), proj.tobytes()))

        def bind_layer(*_a):
            self.binds += 1
            return True

        m.shadows._renderDepth = render_depth
        m.shadows.maps.shared = lambda: types.SimpleNamespace(texture=7, bind_layer=bind_layer, unbind=lambda: None)
        self.under = self._at(0.0, 0.0)
        self.aside = self._at(30.0, 0.0)
        self._place(m)
        return m

    @staticmethod
    def _at(x, z, node=None):
        return _record(_moved(x, z), AABoundingBox(center=(0, 0, 0), size=(1.0, 1.0, 1.0)), node)

    def _place(self, m):
        records = [self.under, self.aside]
        m.shadows.planner.casters = records
        m.shadows.planner.points = _world_points(records)
        m.shadows.planner._caster_sig = tuple((id(r[2]), id(r[3])) for r in records)
        m.shadows.planner._caster_poses = m.shadows.planner._casterPoses(records)

    def _draw(self, m, radius=None):
        path = self.path = getattr(self, 'path', None) or _StableSpotPath(np.eye(4))
        if radius is not None:
            path[0].radius = radius
        return m.shadows._renderSpot(path, path[0], 0, 0)

    def test_a_caster_outside_the_cone_moving_leaves_the_map(self):
        m = self._mixin()
        self._draw(m)
        self.aside = self._at(31.0, 0.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 1

    def test_a_caster_inside_the_cone_moving_redraws_the_map(self):
        m = self._mixin()
        self._draw(m)
        self.under = self._at(0.5, 0.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 2

    def test_a_caster_coming_into_the_cone_redraws_the_map(self):
        m = self._mixin()
        self._draw(m)
        self.aside = self._at(1.0, 0.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 2

    def test_a_caster_leaving_the_cone_redraws_the_map(self):
        m = self._mixin()
        self.aside = self._at(1.0, 0.0)
        self._place(m)
        self._draw(m)
        self.aside = self._at(30.0, 0.0)
        self._place(m)

        self._draw(m)

        assert self.depths == 2

    def test_only_the_casters_inside_the_cone_are_drawn(self):
        m = self._mixin()

        self._draw(m)

        assert len(self.drawn[0][0]) == 1 and self.drawn[0][0][0] is self.under

    def test_a_pose_inside_the_cone_redraws_the_map(self):
        figure = types.SimpleNamespace(geometry=types.SimpleNamespace(skin_joints=[0], skin_version=1))
        m = self._mixin()
        self.under = self._at(0.0, 0.0, figure)
        self._place(m)
        self._draw(m)
        figure.geometry.skin_version = 2
        self._place(m)

        self._draw(m)

        assert self.depths == 2

    def test_a_pose_outside_the_cone_leaves_the_map(self):
        figure = types.SimpleNamespace(geometry=types.SimpleNamespace(skin_joints=[0], skin_version=1))
        m = self._mixin()
        self.aside = self._at(30.0, 0.0, figure)
        self._place(m)
        self._draw(m)
        figure.geometry.skin_version = 2
        self._place(m)

        self._draw(m)

        assert self.depths == 1

    def test_a_caster_past_the_radius_moving_leaves_the_map(self):
        m = self._mixin()
        self.aside = self._at(0.0, 20.0)
        self._place(m)
        self._draw(m, radius=9.0)
        self.aside = self._at(0.0, 21.0)
        self._place(m)

        self._draw(m, radius=9.0)

        assert self.depths == 1

    def test_the_depth_range_is_fitted_to_the_casters_in_the_cone(self):
        m = self._mixin()
        self._draw(m)
        first = self.drawn[0][1]
        self.aside = self._at(0.0, 3000.0)
        self._place(m)

        self._draw(m)

        assert len(self.drawn) == 1 and self.drawn[0][1] == first

    def test_a_cone_holding_no_caster_clears_its_layer_and_draws_nothing(self):
        m = self._mixin()
        self.under = self._at(40.0, 0.0)
        self._place(m)

        binding = self._draw(m)

        assert binding is not None
        assert self.binds == 1 and self.depths == 0


class TestCascadeLayersFollowTheirCasters:
    """A cascade layer is drawn again when its own volume or the casters reaching it change, and a caster in another cascade's volume leaves it as it is."""

    def _mixin(self):
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shader_program = types.SimpleNamespace(MAX_CASCADES=4, MAX_SHADOW_LIGHTS=4)
        m.shadow_resolution = 512
        m.shadows.planner.effectiveCascades = lambda _most: 3
        m.shadows.maps.layers = lambda: 4
        m.shadows.planner.cullOccluders = lambda tr, _v, _p: list(tr)
        self.drawn = []
        m.shadows._renderDepth = lambda occ, _v, proj, grouping=None: self.drawn.append((list(occ), np.asarray(proj).tobytes()))
        self.binds = []
        m.shadows.maps.shared = lambda: types.SimpleNamespace(bind_layer=lambda layer, *_a: self.binds.append(layer) or True,
                                                      unbind=lambda: None, texture=7)
        self.near = self._at(0.0, 8.0)
        self.far = self._at(0.0, -55.0)
        self.light = DirectionalLight(direction=(0, -1, 0))
        self.path = _FakeDirPath(np.eye(4))
        self.frames = 0
        return m

    @staticmethod
    def _at(x, z, node=None):
        return _record(_moved(x, z), FakeVolume(_unit_box()), node)

    def _render(self, m):
        records = [self.near, self.far]
        m.shadows.planner.casters = records
        m.shadows.planner._caster_aabb = _world_boxes(records)
        camera_view = shadowmath.look_at_matrix((0, 3, 12), (0, 3, -40))
        camera_proj = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 80.0)
        self.frames += 1
        # the camera sees one more point each frame, none of which changes the depth the cascades span
        points = np.array([[0, 0, 10], [0, 0, -60]] + [[0.1 * self.frames, 0, 0]], dtype='d')
        self.drawn.clear()
        self.binds.clear()
        return m.shadows._renderDirectional(self.path, self.light, 0, 0, camera_view, camera_proj, occluder_points=points)

    def test_the_first_frame_draws_every_cascade(self):
        m = self._mixin()

        self._render(m)

        assert len(self.drawn) == 3

    def test_a_caster_in_the_far_cascade_moving_leaves_the_near_cascade(self):
        m = self._mixin()
        self._render(m)
        near_proj = self.drawn[0][1]
        self.far = self._at(0.0, -56.0)

        self._render(m)

        assert near_proj not in [proj for _occ, proj in self.drawn]
        assert 0 < len(self.drawn) < 3

    def test_a_caster_moving_in_the_near_cascade_redraws_it(self):
        m = self._mixin()
        self._render(m)
        near_proj = self.drawn[0][1]
        self.near = self._at(0.0, 7.0)

        self._render(m)

        assert near_proj in [proj for _occ, proj in self.drawn]

    def test_nothing_moving_draws_nothing_again(self):
        m = self._mixin()
        self._render(m)

        self._render(m)

        assert self.drawn == []

    def test_a_pose_in_the_far_cascade_leaves_the_near_cascade(self):
        figure = types.SimpleNamespace(geometry=types.SimpleNamespace(skin_joints=[0], skin_version=1))
        m = self._mixin()
        self.far = self._at(0.0, -55.0, figure)
        self._render(m)
        near_proj = self.drawn[0][1]
        figure.geometry.skin_version = 2

        self._render(m)

        assert near_proj not in [proj for _occ, proj in self.drawn]
        assert 0 < len(self.drawn)


class TestCastersWithinAView:
    """The casters a view keeps are the boxes not wholly behind a plane of its frustum."""

    @staticmethod
    def _scene(count=60, seed=3):
        rng = np.random.default_rng(seed)
        records = []
        for _ in range(count):
            moved = np.eye(4)
            angle = rng.uniform(0, 6.28)
            moved[:2, :2] = [[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]]
            moved[3, :3] = rng.uniform(-30, 30, 3)
            records.append(_record(moved, AABoundingBox(center=tuple(rng.uniform(-1, 1, 3)), size=tuple(rng.uniform(0.5, 3, 3)))))
        return records

    @staticmethod
    def _view():
        view = np.eye(4)
        view[3, 2] = -5.0
        projection = np.array([[1.2, 0, 0, 0], [0, 1.2, 0, 0], [0, 0, -1.02, -1], [0, 0, -2.02, 0]], dtype='d')
        return view, projection

    def test_the_casters_kept_are_those_a_box_by_box_test_keeps(self):
        records = self._scene()
        view, projection = self._view()
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        planes = frustum.Frustum.fromViewingMatrix(dot(view, projection).astype('f'), normalize=1).planes
        outside = [bool(frustum.boxes_outside(*self._box_of(record), planes)[0]) for record in records]

        kept = m.shadows.planner.castersWithin(records, view, projection)

        assert 0 < len(kept) < len(records)
        assert kept == [record for record, gone in zip(records, outside) if not gone]

    @staticmethod
    def _box_of(record):
        volume = record[3]
        return np.asarray([volume.center]).reshape(1, 3), np.asarray([volume.size]).reshape(1, 3) / 2.0, np.asarray([record[2]])

    def test_the_boxes_of_a_list_are_made_once_while_other_lists_are_asked_about_between(self):
        records = self._scene()
        pool, half = records, records[::2]
        view, projection = self._view()
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS

        first = m.shadows.planner.casterBoxes(pool)
        other = m.shadows.planner.casterBoxes(half)

        assert m.shadows.planner.casterBoxes(pool) is first
        assert m.shadows.planner.casterBoxes(half) is other
        assert first is not other

    def test_the_casters_past_a_light_are_found_once_for_all_the_views_of_it(self):
        records = self._scene()
        view, projection = self._view()
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        boxes = m.shadows.planner.casterBoxes(records)
        reach = (np.zeros(3), 10.0)

        beyond = boxes.beyond(reach)

        assert boxes.beyond(reach) is beyond
        assert boxes.beyond((np.zeros(3), 12.0)) is not beyond


class TestHeldCasterListsAreLetGo:
    """A held list keeps its records, and the records their shapes and GL objects: a scene that was replaced is not kept."""

    def test_a_list_read_in_the_last_frame_is_kept_for_this_one(self):
        records = TestCastersWithinAView._scene(8)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shadows.planner.ageMemos()
        boxes = m.shadows.planner.casterBoxes(records)

        m.shadows.planner.ageMemos()

        assert m.shadows.planner.casterBoxes(records) is boxes

    def test_a_list_not_read_for_a_frame_is_dropped(self):
        records = TestCastersWithinAView._scene(8)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shadows.planner.ageMemos()
        m.shadows.planner.casterBoxes(records)

        m.shadows.planner.ageMemos()
        m.shadows.planner.ageMemos()

        assert not any(held[0] is records for held in m.shadows.planner._caster_boxes)

    def test_the_answer_for_the_lights_of_a_list_not_read_for_a_frame_is_dropped(self):
        records = TestCastersWithinAView._scene(8)
        m = ShadowMapMixin()
        m.shadows.planner.caps = CAPS
        m.shadows.planner.casters = records
        m.shadows.planner.ageMemos()
        m.shadows.planner.castersInReach((np.zeros(3), 10.0))

        m.shadows.planner.ageMemos()
        m.shadows.planner.ageMemos()

        assert m.shadows.planner._reach_held is None
