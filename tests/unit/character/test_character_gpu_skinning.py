"""Skinning in the vertex shader, against the CPU deform it replaces.

Against a real driver. The CPU deform is the definition of where a skinned
vertex goes -- it is what every reference image was made with -- so what the
shader has to do is put the figure in the same place: the test renders one
posed figure each way and compares the frames, and separately compares the
joint palette the shader is handed with the matrices the CPU deform applies.
"""
import gc
import os
import subprocess
import sys

import numpy as np
import pytest


from OpenGLContext.testing.paths import tests_root
from tests.helpers._character_assets import skinned_bar_glb
from OpenGLContext.passes.ibl import IBL_UNITS
from OpenGLContext.passes.pbrpass import PBR_EXT_UNITS, PBR_UNITS
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.skinning import MATRIX_FLOATS, SKIN_PALETTE_UNIT, JointPalette
from tests.helpers._crowd_asset import crowd_character_glb

TESTS_DIR = str(tests_root(__file__))
HARNESS = os.path.join(TESTS_DIR, 'helpers', '_skinning_harness.py')


def _run(*args, env=None):
    environ = dict(os.environ)
    environ.update(env or {})
    result = subprocess.run(
        [sys.executable, HARNESS, *args], capture_output=True, text=True,
        env=environ, timeout=300)
    if result.returncode != 0:
        raise AssertionError('harness failed:\n%s\n%s'
                             % (result.stdout[-4000:], result.stderr[-4000:]))
    return result.stdout


# -- what the palette holds (no GL) ----------------------------------------

class TestPaletteLayout:
    def test_a_matrix_is_four_rows_of_four_floats(self):
        assert MATRIX_FLOATS == 16

    def test_the_palette_unit_is_clear_of_every_material_sampler(self):
        """The palette is bound once and left there, so its unit has to be one
        nothing else in a frame touches."""
        used = set(PBR_UNITS.values()) | set(PBR_EXT_UNITS.values()) \
            | set(IBL_UNITS.values())

        assert SKIN_PALETTE_UNIT > max(used)


class _Mesh:
    """A skinned mesh, as far as the palette's ranges read one."""


class TestPaletteRanges:
    @pytest.mark.usefixtures('gl_context')
    def test_a_mesh_asking_again_gets_the_range_it_has(self):
        palette = JointPalette(capacity=8)
        mesh = _Mesh()
        base = palette.reserve(mesh, 4)
        assert palette.reserve(mesh, 4) == base
        assert palette.reserved_base(mesh) == base

    @pytest.mark.usefixtures('gl_context')
    def test_a_mesh_that_has_gone_holds_no_range(self):
        """Ranges are kept by mesh, not by where the mesh was allocated.

        A collected mesh's address is handed to the next object of its size,
        so a table keyed on it would give a new figure the old one's range,
        whatever its own joint count.
        """
        palette = JointPalette(capacity=8)
        mesh = _Mesh()
        palette.reserve(mesh, 4)
        del mesh
        gc.collect()
        assert len(palette._reserved) == 0


class TestPreviousPalette:
    @pytest.mark.usefixtures('gl_context')
    def test_a_frame_begun_copies_the_palette_the_frame_before_left(self):
        palette = JointPalette(capacity=4)
        assert not palette.tracks_previous
        assert palette.track_previous()
        first = np.arange(MATRIX_FLOATS * 2, dtype='f4').reshape(2, 4, 4)
        palette.write(0, first)
        palette.begin_frame()
        assert not palette.previous_ready
        second = first + 100.0
        palette.write(0, second)
        palette.begin_frame()
        assert palette.previous_ready
        previous = np.frombuffer(palette._previous_buffer.read(), dtype='f4')[:MATRIX_FLOATS * 2]
        current = np.frombuffer(palette._buffer.read(), dtype='f4')[:MATRIX_FLOATS * 2]
        assert np.array_equal(previous, second.ravel())
        assert np.array_equal(current, second.ravel())

    @pytest.mark.usefixtures('gl_context')
    def test_a_joint_the_frame_leaves_alone_keeps_its_matrix_in_both(self):
        palette = JointPalette(capacity=4)
        palette.track_previous()
        palette.write(0, np.full((1, 4, 4), 3.0, 'f4'))
        palette.begin_frame()
        palette.begin_frame()
        previous = np.frombuffer(palette._previous_buffer.read(), dtype='f4')[:MATRIX_FLOATS]
        assert (previous == 3.0).all()

    @pytest.mark.usefixtures('gl_context')
    def test_a_palette_not_asked_to_track_copies_nothing(self):
        palette = JointPalette(capacity=4)
        palette.begin_frame()
        assert palette.frames_tracked == 0
        assert not palette.previous_ready


class TestMeshState:
    def test_a_gpu_skinned_mesh_keeps_its_rest_pose_in_its_buffers(self):
        """The point of the shader path: the vertex arrays never change, so
        nothing is re-uploaded per frame."""
        mesh = PBRMesh(positions=np.array([[0, 1, 0], [0, -1, 0]], 'f'),
                       normals=np.array([[0, 0, 1]] * 2, 'f'),
                       skin_joints=np.zeros((2, 4), 'u4'),
                       skin_weights=np.array([[1, 0, 0, 0]] * 2, 'f'))
        rest = mesh.positions.copy()

        mesh.set_skin_matrices(np.tile(np.eye(4) * 2.0, (1, 1, 1)))

        assert mesh.skin_on_gpu
        assert not mesh.deforms_vertices
        assert np.allclose(mesh.positions, rest)

    def test_the_cpu_path_still_deforms_the_arrays(self):
        mesh = PBRMesh(positions=np.array([[0, 1, 0], [0, -1, 0]], 'f'),
                       normals=np.array([[0, 0, 1]] * 2, 'f'),
                       skin_joints=np.zeros((2, 4), 'u4'),
                       skin_weights=np.array([[1, 0, 0, 0]] * 2, 'f'))
        mesh.skin_on_gpu = False
        matrix = np.eye(4)
        matrix[3, :3] = (5.0, 0.0, 0.0)

        mesh.set_skin_matrices(matrix.reshape(1, 4, 4))

        assert mesh.deforms_vertices
        assert np.allclose(mesh.positions[:, 0], 5.0)

    def test_a_morphed_mesh_the_shader_skins_holds_its_morph_unposed(self):
        """The buffers of a mesh the shader skins hold the morphed rest pose:
        the shader poses them, so posing them here as well poses them twice."""
        mesh = PBRMesh(positions=np.array([[0, 1, 0], [0, -1, 0]], 'f'),
                       normals=np.array([[0, 0, 1]] * 2, 'f'),
                       morph_targets=[{'positions': np.array([[1, 0, 0], [1, 0, 0]], 'f')}],
                       skin_joints=np.zeros((2, 4), 'u4'),
                       skin_weights=np.array([[1, 0, 0, 0]] * 2, 'f'))
        matrix = np.eye(4)
        matrix[3, :3] = (5.0, 0.0, 0.0)
        mesh.set_skin_matrices(matrix.reshape(1, 4, 4))

        mesh.set_morph_weights([1.0])

        assert mesh.skin_on_gpu
        assert np.allclose(mesh.positions[:, 0], 1.0)
        assert np.allclose(mesh.posed_positions()[:, 0], 6.0)


class TestThePoseOfAMesh:
    def test_the_pose_is_the_matrices_and_the_version_they_were_given_at(self):
        mesh = TestTheBoundsOfAPosedMesh.figure()
        assert mesh.skin_pose() is None
        matrices = TestTheBoundsOfAPosedMesh.pose(0.4)
        mesh.set_skin_matrices(matrices)
        found, version = mesh.skin_pose()
        assert np.array_equal(found, matrices) and version == mesh.skin_version
        mesh.set_skin_matrices(matrices)
        assert mesh.skin_pose()[1] == mesh.skin_version != version


class TestTheBoundsOfAPosedMesh:
    """A mesh the shader poses is bounded by what its joints reach, with no second skinning of its vertices."""

    @staticmethod
    def figure(morphed=False, idle=False):
        rng = np.random.default_rng(3)
        count = 400
        positions = rng.uniform(-1, 1, (count, 3)).astype('f')
        joints = np.zeros((count, 4), 'u4')
        joints[:, 0] = rng.integers(0, 3, count)
        joints[:, 1] = (joints[:, 0] + 1) % 3
        weights = np.zeros((count, 4), 'f')
        weights[:, 0], weights[:, 1] = 0.7, 0.3
        if idle:
            joints[:, 2] = 4    # joints 3 and 4 are in the rig and weight no vertex
        extra = {'morph_targets': [{'positions': np.ones((count, 3), 'f')}]} if morphed else {}
        return PBRMesh(positions=positions, normals=np.tile([0, 0, 1.0], (count, 1)).astype('f'),
                       skin_joints=joints, skin_weights=weights, **extra)

    @staticmethod
    def pose(angle):
        matrices = np.tile(np.eye(4), (3, 1, 1))
        for index in range(3):
            turn = np.eye(4)
            turn[:2, :2] = ((np.cos(angle * (index + 1)), np.sin(angle * (index + 1))),
                            (-np.sin(angle * (index + 1)), np.cos(angle * (index + 1))))
            turn[3, :3] = (index, 2.0 * angle, 0.0)
            matrices[index] = turn
        return matrices

    def test_the_bounds_hold_every_vertex_of_the_pose(self):
        mesh = self.figure()
        mesh.set_skin_matrices(self.pose(0.7))
        corners = np.asarray(mesh.boundingVolume(None).getPoints())[:, :3]
        posed = mesh.posed_positions()
        assert (posed.min(axis=0) >= corners.min(axis=0) - 1e-6).all()
        assert (posed.max(axis=0) <= corners.max(axis=0) + 1e-6).all()

    def test_a_pose_moves_the_bounds_without_skinning_the_vertices(self, monkeypatch):
        mesh = self.figure()
        mesh.set_skin_matrices(self.pose(0.1))
        before = np.asarray(mesh.boundingVolume(None).getPoints())
        skinned = []
        real = PBRMesh._deformed
        monkeypatch.setattr(PBRMesh, '_deformed', lambda self, skin=True: skinned.append(skin) or real(self, skin))
        mesh.set_skin_matrices(self.pose(0.9))
        after = np.asarray(mesh.boundingVolume(None).getPoints())
        assert not np.allclose(before, after)
        assert skinned == []

    def test_a_joint_that_reaches_no_vertex_does_not_bound_the_figure(self):
        """A rig has joints (a hand's tip, a root) that weight no vertex; the bounds are made of the others."""
        mesh = self.figure(idle=True)
        mesh.set_skin_matrices(np.concatenate([self.pose(0.7), np.tile(np.eye(4), (2, 1, 1)) * 100.0]))
        corners = np.asarray(mesh.boundingVolume(None).getPoints())[:, :3]
        posed = mesh.posed_positions()
        assert (posed.min(axis=0) >= corners.min(axis=0) - 1e-6).all()
        assert corners.max() < 50.0

    def test_the_extent_is_the_two_corners_of_the_box_the_bounds_are(self):
        mesh = self.figure()
        assert mesh.posed_extent() is None, 'a mesh with no pose has no posed extent'
        mesh.set_skin_matrices(self.pose(0.7))
        low, high = mesh.posed_extent()
        corners = np.asarray(mesh.boundingVolume(None).getPoints())[:, :3]
        assert np.allclose(corners.min(axis=0), low) and np.allclose(corners.max(axis=0), high)

    def test_the_extents_of_a_crowd_are_each_figures_own(self):
        from OpenGLContext.passes.device import jointpalette

        figures = [self.figure() for _ in range(5)]
        for index, mesh in enumerate(figures):
            mesh.set_skin_matrices(self.pose(0.1 + 0.3 * index))
        found = jointpalette.posed_corners_of(figures)
        for mesh, corners in zip(figures, found, strict=True):
            low, high = mesh.posed_extent()
            assert np.allclose(corners.min(axis=0), low) and np.allclose(corners.max(axis=0), high)
            assert corners.shape == (8, 3)

    def test_a_crowd_with_a_figure_the_joints_do_not_bound_is_bounded_figure_by_figure(self):
        from OpenGLContext.passes.device import jointpalette

        figures = [self.figure(), self.figure(morphed=True)]
        for mesh in figures:
            mesh.set_skin_matrices(self.pose(0.5))
        found = jointpalette.posed_corners_of(figures)
        for mesh, corners in zip(figures, found, strict=True):
            assert np.allclose(corners, jointpalette.posed_corners(mesh))

    def test_a_morphed_figure_has_no_extent_from_its_joints(self):
        mesh = self.figure(morphed=True)
        mesh.set_skin_matrices(self.pose(0.7))
        assert mesh.posed_extent() is None

    def test_a_morphed_figure_is_bounded_by_its_vertices(self):
        mesh = self.figure(morphed=True)
        mesh.set_morph_weights([1.0])
        mesh.set_skin_matrices(self.pose(0.7))
        corners = np.asarray(mesh.boundingVolume(None).getPoints())[:, :3]
        posed = mesh.posed_positions()
        assert np.allclose(posed.min(axis=0), corners.min(axis=0), atol=1e-5)
        assert np.allclose(posed.max(axis=0), corners.max(axis=0), atol=1e-5)


# -- against a real driver --------------------------------------------------

class TestAgainstTheDriver:
    def test_the_shader_puts_the_figure_where_the_cpu_deform_does(self, tmp_path):
        """One posed figure, rendered both ways, has to come out the same."""
        model = tmp_path / 'figure.glb'
        model.write_bytes(skinned_bar_glb())
        out = _run('compare', str(model), str(tmp_path))

        report = dict(line.split('=', 1) for line in out.strip().split('\n')
                      if '=' in line)

        assert report['skinning_supported'] == '1'
        assert report['skin_on_gpu'] == '1'
        assert float(report['differing_fraction']) < 0.005, out
        assert report['moved'] == '1', 'the pose did not move the figure at all'

    def test_the_vertex_buffers_are_never_re_uploaded(self, tmp_path):
        """A skinned figure animating for many frames uploads its matrices and
        nothing else; the megabytes of deformed vertices stay at home."""
        model = tmp_path / 'figure.glb'
        model.write_bytes(skinned_bar_glb())
        out = _run('uploads', str(model), str(tmp_path))

        report = dict(line.split('=', 1) for line in out.strip().split('\n')
                      if '=' in line)

        assert report['skin_on_gpu'] == '1'
        assert int(report['vertex_uploads']) == 0, out
        assert int(report['palette_writes']) > 0


class TestComposingSkeletonsOnTheGPU:
    """The compute path against the numpy one it replaces.

    The numpy path is the definition of where a joint ends up, so what the
    compute shader has to do is agree with it -- over a rig deep enough that
    the walk to the root is a real walk, and figures at different points in
    their clips so no two skeletons are alike.
    """

    def _report(self, model, tmp_path):
        path = tmp_path / 'rig.glb'
        path.write_bytes(model)
        out = _run('compute', str(path), str(tmp_path))
        return dict(line.split('=', 1) for line in out.strip().split('\n')
                    if '=' in line)

    def test_the_palettes_match_the_numpy_ones(self, tmp_path):
        report = self._report(crowd_character_glb(joints=57, vertices=512),
                              tmp_path)

        assert report['compute_available'] == '1'
        assert report['compute_ran'] == '1'
        assert int(report['matrices_checked']) >= 57 * 4
        # Single precision is what the palette is stored in either way, so that
        # is as close as the two can be asked to come.
        assert float(report['worst_difference']) < 1e-5, report

    def test_a_shallow_rig_agrees_too(self, tmp_path):
        report = self._report(skinned_bar_glb(), tmp_path)

        assert report['compute_ran'] == '1'
        assert float(report['worst_difference']) < 1e-5, report


class TestTheProcessorPathCanStillBeChosen:
    def test_turning_the_shader_path_off_reaches_a_mesh_that_would_batch(
            self, tmp_path):
        """Where a mesh is skinned has to be settled before it is batched.

        A mesh drawn in an instanced batch has no draw of its own to settle it
        in, so settling it at its first draw settles it never -- and the
        renderer goes on skinning in the shader whatever it was asked for,
        which would leave a driver that cannot skin there drawing rest poses.
        """
        path = tmp_path / 'rig.glb'
        path.write_bytes(crowd_character_glb(joints=12, vertices=256))
        out = _run('fallback', str(path), str(tmp_path))
        report = dict(line.split('=', 1) for line in out.strip().split('\n')
                      if '=' in line)

        assert int(report['meshes']) >= 1
        assert report['skin_on_gpu'] == '0', 'the option was not honoured'
        assert report['deforms_vertices'] == '1'
        assert report['moved'] == '1', 'the processor path posed nothing'


class TestBlendingClipsOnTheGPU:
    """The compute blend against the numpy one it replaces.

    The numpy blend is the definition of the pose -- a weighted mean, the
    shortfall taken from where the joint rests -- so what the shader has to do
    is arrive at the same place: over a fifty-seven bone rig, figures on
    different clips at different points, and a cross-fade with the two clips at
    unequal weights.
    """

    def _report(self, tracks, tmp_path, interpolation='LINEAR', equipped=0,
                masked=0):
        path = tmp_path / 'rig.glb'
        path.write_bytes(crowd_character_glb(
            joints=57, vertices=256, clips=6, interpolation=interpolation))
        out = _run('blend', str(path), str(tmp_path),
                   env={'BLEND_TRACKS': str(tracks),
                        'BLEND_EQUIPPED': str(equipped),
                        'BLEND_MASKED': str(masked)})
        return dict(line.split('=', 1) for line in out.strip().split('\n')
                    if '=' in line)

    @pytest.mark.parametrize('tracks', [1, 2])
    def test_a_layer_masked_to_part_of_the_body_matches_too(self, tracks,
                                                            tmp_path):
        """A figure firing while it runs: the upper layer moves the joints it
        is masked to and leaves the rest doing what the layer below says."""
        report = self._report(tracks, tmp_path, masked=30)

        assert report['blend_ran'] == '1'
        for path in ('translation', 'rotation', 'scale'):
            assert float(report['worst_%s' % path]) < 1e-5, (path, report)

    @pytest.mark.parametrize('interpolation', ['LINEAR', 'CUBICSPLINE'])
    @pytest.mark.parametrize('tracks', [1, 2])
    def test_the_pose_matches_the_numpy_one(self, tracks, interpolation,
                                            tmp_path):
        report = self._report(tracks, tmp_path, interpolation)

        assert report['blend_ran'] == '1'
        assert int(report['joints_checked']) >= 57 * 5
        for path in ('translation', 'rotation', 'scale'):
            # Single precision is what the pose is uploaded in, so that is as
            # close as the two can be asked to come.
            assert float(report['worst_%s' % path]) < 1e-5, (path, report)


class TestAFigureCarryingSomething:
    """A weapon on a hand must not push the whole figure back onto numpy.

    The scenegraph reaches what a figure is holding by walking to it, so that
    hand -- and the joints down to it -- have to say where the pose put them.
    That is a handful of joints, and a handful is worked out here while the
    skeleton stays on the GPU.
    """

    def _report(self, tmp_path, equipped, masked=0):
        path = tmp_path / 'rig.glb'
        path.write_bytes(crowd_character_glb(joints=57, vertices=256, clips=6))
        out = _run('blend', str(path), str(tmp_path),
                   env={'BLEND_TRACKS': '2', 'BLEND_EQUIPPED': str(equipped),
                        'BLEND_MASKED': str(masked)})
        return dict(line.split('=', 1) for line in out.strip().split('\n')
                    if '=' in line)

    def test_it_keeps_the_gpu_blend(self, tmp_path):
        report = self._report(tmp_path, equipped=40)

        assert report['blend_ran'] == '1'
        assert int(report['writable']) > 0, 'nothing was hung on a joint'

    def test_the_joints_it_writes_are_where_the_whole_blend_puts_them(
            self, tmp_path):
        report = self._report(tmp_path, equipped=40)

        assert int(report['written_joints']) > 0
        # The scenegraph holds these in single precision, so that is as close
        # as the two can be asked to come.
        assert float(report['worst_written']) < 1e-5, report

    def test_a_figure_carrying_nothing_writes_no_joints(self, tmp_path):
        report = self._report(tmp_path, equipped=0)

        assert report['writable'] == '0'
        assert report['written_joints'] == '0'

    def test_a_masked_layer_reaches_the_joints_it_writes(self, tmp_path):
        """The joints written here are worked out from a few of the skeleton,
        and a layer masked to part of the body has to be honoured in that
        narrowed run exactly as it is in the whole one."""
        report = self._report(tmp_path, equipped=40, masked=30)

        assert report['blend_ran'] == '1'
        assert int(report['written_joints']) > 0
        assert float(report['worst_written']) < 1e-5, report


class TestShadowsFollowThePose:
    """A batched crowd casts the shadows a per-shape one does.

    Collapsing figures into one instanced draw is meant to change nothing
    about the picture. The depth pass batches as well as the colour pass, so
    it too has to hand each instance the range of the joint palette its own
    pose is in -- otherwise the bodies move and their shadows stand still in
    the pose the model was built in.
    """

    def test_a_batched_field_and_a_per_shape_one_draw_the_same_frame(
            self, tmp_path):
        model = tmp_path / 'figure.glb'
        model.write_bytes(skinned_bar_glb())
        out = _run('shadows', str(model), str(tmp_path))

        report = dict(line.split('=', 1) for line in out.strip().split('\n')
                      if '=' in line)

        assert int(report['instanced']) >= 2, (
            'nothing batched, so the batched path was never exercised: %s' % out)
        assert float(report['shadowed_fraction']) > 0.02, (
            'no shadow in the frame to disagree about: %s' % out)
        assert float(report['differing_fraction']) < 0.005, out
