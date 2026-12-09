"""The examples of the rendering guide's animation chapter (``docs/guide/examples/animation_*.py``) show what the page says they do."""
from __future__ import annotations

import math
import pathlib

import numpy as np
import pytest

from tests.unit.guide_examples import load

SHADERS = pathlib.Path(__file__).resolve().parents[2] / 'OpenGLContext' / 'shaders' / 'slang'


class TestLinearBlendSkinning:
    def test_the_blend_of_all_vertices_at_once_is_the_blend_of_one_vertex_at_a_time(self) -> None:
        skinning = load('animation_skinning')
        skin = skinning.bar()
        palette = skinning.bend(math.radians(60.0))
        fast, fast_normals = skinning.skin_vectorised(skin, palette)
        slow, slow_normals = skinning.skin_loop(skin, palette)
        assert np.abs(fast - slow).max() < 1e-12
        assert np.abs(fast_normals - slow_normals).max() < 1e-12
        assert np.abs(fast - skin.positions).max() > 0.3, 'the pose moved the bar'

    def test_the_bind_pose_has_an_identity_palette_and_leaves_the_mesh_where_it_was_modelled(self) -> None:
        skinning = load('animation_skinning')
        palette = skinning.bend(0.0)
        assert np.allclose(palette, np.eye(4), atol=1e-12)
        skin = skinning.bar()
        posed, normals = skinning.skin_vectorised(skin, palette)
        assert np.allclose(posed, skin.positions) and np.allclose(normals, skin.normals)

    def test_a_vertex_follows_the_joint_it_is_fully_bound_to(self) -> None:
        skinning = load('animation_skinning')
        skin = skinning.bar()
        angle = math.radians(60.0)
        posed, _normals = skinning.skin_vectorised(skin, skinning.bend(angle))
        assert np.allclose(posed[0], skin.positions[0]), 'a vertex of joint 0 stays'
        top = len(skin.positions) - 1
        assert skin.weights[top, 1] == 1.0
        wanted = np.append(skin.positions[top], 1.0) @ skinning.rotation_z(angle)
        assert np.allclose(posed[top], wanted[:3]), 'a vertex of joint 1 turns about the middle of the bar'

    def test_a_bent_joint_narrows_the_surface_to_the_cosine_of_half_the_angle(self) -> None:
        skinning = load('animation_skinning')
        skin = skinning.bar()
        rest = skinning.ring_width(skin, skin.positions, skinning.MIDDLE_RING)
        for degrees, kept in ((30, 0.9659), (60, 0.8660), (90, 0.7071)):
            posed, _normals = skinning.skin_vectorised(skin, skinning.bend(math.radians(degrees)))
            share = skinning.ring_width(skin, posed, skinning.MIDDLE_RING) / rest
            assert share == pytest.approx(kept, abs=5e-5)
            assert share == pytest.approx(math.cos(math.radians(degrees) / 2.0), abs=1e-12)

    def test_the_palette_cancels_the_matrix_the_mesh_is_drawn_with(self) -> None:
        skinning = load('animation_skinning')
        local = np.stack([skinning.translation(0.0, -2.0, 0.0), skinning.rotation_z(0.7) @ skinning.translation(0.0, 2.0, 0.0)])
        world = skinning.world_matrices(local, np.array([-1, 0]))
        inverse_bind = np.stack([np.linalg.inv(skinning.translation(0.0, -2.0, 0.0)), np.eye(4)])
        node = skinning.rotation_z(0.4) @ skinning.translation(5.0, 1.0, -2.0)
        plain = skinning.palette_of(world, inverse_bind)
        placed = skinning.palette_of(world, inverse_bind, node)
        point = np.array([0.3, 1.1, 0.2, 1.0])
        for joint in range(2):
            assert np.allclose(point @ placed[joint] @ node, point @ plain[joint], atol=1e-12)

    def test_the_affine_inverse_of_a_rotation_scale_and_shift_is_the_matrix_inverse(self) -> None:
        skinning = load('animation_skinning')
        matrix = np.diag([2.0, 0.5, 3.0, 1.0]) @ skinning.rotation_z(0.9) @ skinning.translation(1.0, -4.0, 2.5)
        assert np.allclose(skinning.affine_inverse(matrix), np.linalg.inv(matrix), atol=1e-12)
        flat = np.diag([1.0, 0.0, 1.0, 1.0])
        assert np.array_equal(skinning.affine_inverse(flat), np.eye(4)), 'a joint scaled to nothing has the identity for its inverse'

    def test_a_joint_is_composed_by_walking_to_the_root_in_whatever_order_the_joints_are_stored(self) -> None:
        skinning = load('animation_skinning')
        rng = np.random.default_rng(2)
        local = np.stack([skinning.rotation_z(float(a)) @ skinning.translation(*rng.uniform(-1, 1, 3)) for a in rng.uniform(-1, 1, 5)])
        parent = np.array([3, 0, 1, -1, 3])
        walked = skinning.world_matrices(local, parent)
        assert np.allclose(walked[3], local[3])
        assert np.allclose(walked[0], local[0] @ local[3])
        assert np.allclose(walked[1], local[1] @ local[0] @ local[3])
        assert np.allclose(walked[2], local[2] @ local[1] @ local[0] @ local[3])
        assert np.allclose(walked[4], local[4] @ local[3])

    def test_the_shaders_blend_four_palette_matrices_and_compose_the_palette_as_the_module_does(self) -> None:
        vertex = (SHADERS / '_lit_vertex.slang').read_text()
        assert 'return weights.x * joint_palette[first + uint(joints.x)] + weights.y * joint_palette[first + uint(joints.y)]' in vertex
        assert 'weights.z * joint_palette[first + uint(joints.z)] + weights.w * joint_palette[first + uint(joints.w)];' in vertex
        assert 'posed.normal = normalize(mul(rotation, input.normal));' in vertex
        palette = (SHADERS / 'skeleton_palette.slang').read_text()
        assert 'palette[entry.w + joint] = mul(mul(node_inverse, joint_world), inverse_bind[entry.y + joint]);' in palette
        world = (SHADERS / 'skeleton_world.slang').read_text()
        assert 'composed = mul(local_of(figure, up), composed);' in world


class TestDualQuaternionSkinning:
    def test_a_twist_narrows_linear_blending_to_the_cosine_of_half_the_angle_and_leaves_dual_quaternions_alone(self) -> None:
        dual = load('animation_dualquat')
        points, weight = dual.tube()
        for degrees, linear in ((90, 0.7071), (180, 0.0)):
            rotation = dual.twist_rotation(math.radians(degrees))
            assert dual.ring_radii(dual.linear_skin(points, weight, rotation)).min() == pytest.approx(linear, abs=5e-5)
            assert dual.ring_radii(dual.linear_skin(points, weight, rotation)).min() == pytest.approx(math.cos(math.radians(degrees) / 2.0), abs=1e-12)
            assert dual.ring_radii(dual.dual_quaternion_skin(points, weight, rotation)).min() == pytest.approx(1.0, abs=1e-9)

    def test_the_two_methods_agree_where_the_joints_do_not_turn_and_at_the_ends_of_the_tube(self) -> None:
        dual = load('animation_dualquat')
        points, weight = dual.tube()
        shift = np.array([0.4, -0.2, 0.9])
        assert np.allclose(dual.dual_quaternion_skin(points, weight, np.eye(3), shift), dual.linear_skin(points, weight, np.eye(3)) + weight[:, None] * shift)
        rotation = dual.twist_rotation(math.radians(130.0))
        posed = dual.dual_quaternion_skin(points, weight, rotation)
        ends = (weight == 0.0) | (weight == 1.0)
        assert np.allclose(posed[ends], dual.linear_skin(points, weight, rotation)[ends], atol=1e-12)

    def test_a_dual_quaternion_blend_is_a_rigid_motion(self) -> None:
        dual = load('animation_dualquat')
        points, weight = dual.tube()
        posed = dual.dual_quaternion_skin(points, weight, dual.bend_rotation(math.radians(110.0)), np.array([0.3, 0.0, 0.1]))
        middle = np.abs(points[:, 1]) < 1e-9
        assert np.allclose(np.linalg.norm(posed[middle][0] - posed[middle][dual.SIDES // 2]), 2.0, atol=1e-12)

    def test_a_bend_narrows_linear_blending_and_keeps_the_width_with_dual_quaternions(self) -> None:
        dual = load('animation_dualquat')
        points, weight = dual.tube()
        bent = dual.bend_rotation(math.radians(90.0))
        middle = np.flatnonzero(np.abs(points[:, 1]) < 1e-9)
        pair = (middle[0], middle[dual.SIDES // 2])
        linear = dual.linear_skin(points, weight, bent)
        rigid = dual.dual_quaternion_skin(points, weight, bent)
        assert np.linalg.norm(linear[pair[0]] - linear[pair[1]]) == pytest.approx(2.0 * math.cos(math.radians(45.0)), abs=1e-9)
        assert np.linalg.norm(rigid[pair[0]] - rigid[pair[1]]) == pytest.approx(2.0, abs=1e-9)

    def test_opposite_signs_of_one_rotation_blend_as_one_rotation(self) -> None:
        dual = load('animation_dualquat')
        motion = dual.dual_quaternion(dual.twist_rotation(0.6), np.array([0.1, 0.2, 0.3]))
        motions = np.stack([motion, -motion])[None]
        blended = dual.blend_dual_quaternions(motions, np.array([[0.5, 0.5]]))
        assert np.allclose(blended[0], motion), 'the second is flipped to the first hemisphere, so the sum does not cancel'


class TestTheCull:
    def setup_method(self) -> None:
        self.cull = load('animation_cull')
        self.view = self.cull.look_matrix((0.0, 2.0, 0.0), 0.0)
        self.planes = self.cull.planes_of(self.view @ self.cull.perspective(math.radians(70.0), 16.0 / 9.0, 0.1, 600.0))

    def test_the_planes_are_those_the_engines_frustum_extracts(self) -> None:
        from OpenGLContext.frustum import Frustum
        matrix = self.cull.look_matrix((1.0, 2.0, 3.0), 0.4) @ self.cull.perspective(1.0, 1.5, 0.1, 300.0)
        engine = np.asarray(Frustum.fromViewingMatrix(matrix.astype('f'), normalize=1).planes).reshape(-1, 4)
        assert np.allclose(self.cull.planes_of(matrix), engine, rtol=1e-4, atol=1e-3)

    @pytest.mark.parametrize('seed', [1, 2, 3])
    def test_the_plane_test_keeps_the_instances_the_eight_corners_keep(self, seed: int) -> None:
        staged = self.cull.rows(3000, side=600.0, seed=seed)
        for disc in (None, (0.0, -80.0, 120.0)):
            cull = self.cull.Cull(self.planes, (3.0, 12.0, 1.0), disc)
            assert np.array_equal(self.cull.cull_vectorised(staged, cull), self.cull.cull_loop(staged, cull))

    def test_the_box_keeps_an_instance_whose_base_point_is_outside_the_view(self) -> None:
        staged = self.cull.rows(20000, side=600.0)
        cull = self.cull.Cull(self.planes, (3.0, 12.0, 0.0))
        by_box = self.cull.cull_vectorised(staged, cull)
        by_point = self.cull.cull_vectorised(staged, self.cull.Cull(self.planes, (0.0, 0.0, 0.0)))
        assert by_point.sum() < by_box.sum()
        assert not (by_point & ~by_box).any(), 'every instance whose base point is in view has a box in view'

    def test_the_command_counts_the_survivors_and_the_output_holds_them_in_any_order(self) -> None:
        staged = self.cull.rows(5000, side=800.0)
        keep = self.cull.cull_vectorised(staged, self.cull.Cull(self.planes, (3.0, 12.0, 0.0)))
        first, count = self.cull.compact(staged, keep, seed=1)
        second, other = self.cull.compact(staged, keep, seed=2)
        assert count == other == int(keep.sum()) > 0
        assert not np.array_equal(first, second), 'two runs place the survivors differently'
        assert np.array_equal(first[np.lexsort(first.T)], staged[keep][np.lexsort(staged[keep].T)])

    def test_the_hundred_thousand_instances_of_the_page_keep_a_share_in_view(self) -> None:
        staged = self.cull.rows(100_000)
        cull = self.cull.Cull(self.cull.planes_of(self.view @ self.cull.perspective(math.radians(70.0), 16.0 / 9.0, 0.1, 600.0)), (3.0, 12.0, 0.0))
        assert int(self.cull.cull_vectorised(staged, cull).sum()) == 11636

    def test_the_shader_tests_the_box_against_each_plane_and_counts_with_an_atomic_add(self) -> None:
        source = (SHADERS / 'vegetation_cull.slang').read_text()
        assert 'if (dot(plane.xyz, centre) + plane.w + dot(abs(plane.xyz), half_extent) < 0.0) return;' in source
        assert 'uint slot = command[1].add(1u);' in source
        assert 'float3 centre = position + float3(0.0, 0.5 * (rise - drop), 0.0);' in source
        assert 'if (length(position.xz - cull.disc.xy) - reach > cull.disc.z) return;' in source


class TestTheCrowdOnTheDevice:
    @pytest.fixture(autouse=True)
    def available(self) -> None:
        from OpenGLContext.testing.glcontext import vulkan_unavailable
        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)

    def test_a_crowd_is_posed_by_one_compute_pass_and_drawn_as_one_instanced_group(self) -> None:
        crowd = load('animation_crowd')
        small = crowd.draw_crowd(4, frames=6, size=48)
        large = crowd.draw_crowd(16, frames=6, size=48)
        assert small.compute_passes == large.compute_passes == ['webgpuskeleton._dispatch']
        assert (small.groups, small.instances) == (1, 4)
        assert (large.groups, large.instances) == (1, 16)
        assert 'motion' in small.targets and 'output' in small.targets

    def test_a_pose_the_device_writes_is_drawn_as_moved_every_frame_and_shifts_only_while_the_clips_play(self) -> None:
        crowd = load('animation_crowd')
        playing = crowd.draw_crowd(4, frames=6, size=48)
        paused = crowd.draw_crowd(4, frames=6, size=48, advance=False)
        assert playing.moving > 0 and paused.moving > 0
        assert playing.shift > 1e-4
        assert paused.shift < 1e-5, "the palette of this frame is the palette of the frame before, to rounding"
