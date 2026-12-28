"""Unit tests for shadow-mapping matrix math (no OpenGL context required)."""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath


def _to_h(p):
    return np.array([p[0], p[1], p[2], 1.0], dtype='d')


class TestLookAt:
    def test_eye_maps_to_origin(self):
        """The light position must map to the eye-space origin."""
        eye = (3.0, 4.0, 5.0)
        view = shadowmath.look_at_matrix(eye, forward=(0, 0, -1)).astype('d')
        out = _to_h(eye) @ view
        assert np.allclose(out[:3], [0, 0, 0], atol=1e-5)

    def test_forward_point_is_negative_z(self):
        """A point one unit ahead along the view direction lands at eye -Z."""
        eye = (0.0, 0.0, 0.0)
        forward = (0.0, 0.0, -1.0)
        view = shadowmath.look_at_matrix(eye, forward).astype('d')
        ahead = _to_h((0.0, 0.0, -1.0)) @ view
        assert ahead[2] < 0
        assert np.allclose(ahead[2], -1.0, atol=1e-5)

    def test_forward_point_negative_z_arbitrary_direction(self):
        eye = (2.0, 1.0, -3.0)
        forward = (1.0, -1.0, 0.5)
        view = shadowmath.look_at_matrix(eye, forward).astype('d')
        fwd_unit = np.asarray(forward, 'd') / np.linalg.norm(forward)
        ahead = _to_h(np.asarray(eye) + fwd_unit) @ view
        assert np.allclose(ahead[2], -1.0, atol=1e-5)
        # and laterally centered
        assert np.allclose(ahead[:2], [0, 0], atol=1e-5)

    def test_orthonormal(self):
        view = shadowmath.look_at_matrix((1, 2, 3), (0.3, 0.4, -0.5)).astype('d')
        r = view[:3, :3]
        # rows of the rotation part should be orthonormal
        assert np.allclose(r @ r.T, np.eye(3), atol=1e-5)

    def test_handles_forward_parallel_to_up(self):
        """Looking straight down must not produce NaNs (up auto-selected)."""
        view = shadowmath.look_at_matrix((0, 10, 0), (0, -1, 0))
        assert np.all(np.isfinite(view))
        r = view[:3, :3].astype('d')
        assert np.allclose(r @ r.T, np.eye(3), atol=1e-5)


class TestPerspective:
    def test_point_in_front_maps_inside_ndc(self):
        proj = shadowmath.perspective_matrix(np.pi / 2, 1.0, 0.1, 100.0).astype('d')
        # eye-space point straight ahead, inside the frustum
        eye_pt = np.array([0.0, 0.0, -10.0, 1.0])
        clip = eye_pt @ proj
        ndc = clip[:3] / clip[3]
        assert np.all(ndc >= -1.0) and np.all(ndc <= 1.0)

    def test_w_is_positive_in_front(self):
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 0.1, 100.0).astype('d')
        clip = np.array([0.0, 0.0, -5.0, 1.0]) @ proj
        assert clip[3] > 0


class TestNearFar:
    def test_fits_points_in_front(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        # points between z=0 and z=4 (i.e. 6..10 units in front of the light)
        pts = np.array([[0, 0, 0], [1, 1, 4], [-1, -1, 2]], dtype='d')
        near, far = shadowmath.near_far_from_points(view, pts)
        assert near > 0
        assert far > near
        # nearest point is at z=4 -> depth 6; farthest z=0 -> depth 10
        assert near <= 6.0 and far >= 10.0

    def test_empty_points_safe(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        near, far = shadowmath.near_far_from_points(view, np.zeros((0, 3)))
        assert far > near > 0


class TestSpotMatrices:
    def test_round_trip_point_in_shadow_frustum(self):
        """A point in front of the spot light projects inside the shadow NDC."""
        pos = (0.0, 5.0, 0.0)
        direction = (0.0, -1.0, 0.0)        # pointing down
        view, proj = shadowmath.spot_light_view_projection(
            pos, direction, cutoff_angle=0.6, near=0.5, far=20.0
        )
        ground_pt = _to_h((0.0, 0.0, 0.0))   # directly below the light
        clip = ground_pt @ view.astype('d') @ proj.astype('d')
        ndc = clip[:3] / clip[3]
        assert np.all(np.abs(ndc) <= 1.0)
        # directly under the light -> near center of the map
        assert np.allclose(ndc[:2], [0, 0], atol=1e-4)


class TestShadowMatrixEye:
    def test_eye_space_lookup_matches_world_space(self):
        """shadow_matrix_eye applied to an eye-space point equals the direct
        world->light-clip transform of the same world point."""
        camera_view = shadowmath.look_at_matrix((0, 2, 12), (0, -0.1, -1))
        light_view, light_proj = shadowmath.spot_light_view_projection(
            (0, 8, 0), (0, -1, 0), cutoff_angle=0.7, near=0.5, far=40.0
        )
        world_pt = _to_h((1.0, 0.0, -2.0))
        # direct: world -> light clip
        direct = world_pt @ light_view.astype('d') @ light_proj.astype('d')
        # via eye space
        eye_pt = world_pt @ camera_view.astype('d')
        sme = shadowmath.shadow_matrix_eye(camera_view, light_view, light_proj).astype('d')
        via_eye = eye_pt @ sme
        assert np.allclose(direct, via_eye, atol=1e-4)


class TestOrtho:
    def test_maps_box_to_ndc(self):
        proj = shadowmath.ortho_matrix(-2, 2, -2, 2, 1, 10).astype('d')
        # eye-space point at center of the box, mid-depth
        pt = np.array([0.0, 0.0, -5.5, 1.0])
        clip = pt @ proj
        ndc = clip[:3] / clip[3]
        assert np.all(np.abs(ndc) <= 1.0 + 1e-6)

    def test_corners_map_to_ndc_extremes(self):
        proj = shadowmath.ortho_matrix(-2, 2, -2, 2, 1, 10).astype('d')
        right_top_near = np.array([2.0, 2.0, -1.0, 1.0]) @ proj
        ndc = right_top_near[:3] / right_top_near[3]
        assert np.allclose(ndc[0], 1.0, atol=1e-5)
        assert np.allclose(ndc[1], 1.0, atol=1e-5)


class TestFrustumCorners:
    def test_returns_eight_corners(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 50.0)
        corners = shadowmath.frustum_corners_world(view, proj)
        assert corners.shape == (8, 3)
        assert np.all(np.isfinite(corners))

    def test_near_slice_closer_than_far_slice(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 50.0)
        near_slice = shadowmath.frustum_corners_world(view, proj, 0.0, 0.2)
        far_slice = shadowmath.frustum_corners_world(view, proj, 0.8, 1.0)
        # near slice corners are closer to the camera at z=10 (larger z)
        assert near_slice[:, 2].mean() > far_slice[:, 2].mean()


class TestCascadeSplits:
    def test_monotonic_increasing_within_range(self):
        splits = shadowmath.cascade_splits(1.0, 100.0, 4)
        assert len(splits) == 4
        assert all(splits[i] < splits[i + 1] for i in range(3))
        assert splits[-1] == pytest.approx(100.0, rel=1e-6)
        assert splits[0] > 1.0


class TestDirectionalCascade:
    def test_covers_corners_in_ndc(self):
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 20.0)
        corners = shadowmath.frustum_corners_world(view, proj)
        lview, lproj = shadowmath.directional_cascade((0, -1, -0.3), corners)
        h = np.concatenate([corners, np.ones((8, 1))], axis=1)
        clip = h @ lview.astype('d') @ lproj.astype('d')
        ndc = clip[:, :3] / clip[:, 3:4]
        # every frustum corner must fall inside the cascade's ortho volume
        assert np.all(ndc[:, :2] >= -1.001) and np.all(ndc[:, :2] <= 1.001)
        assert np.all(ndc[:, 2] >= -1.001) and np.all(ndc[:, 2] <= 1.001)

    @staticmethod
    def _tight_cascade():
        """A tight near cascade whose near plane clips a nearby up-sun caster."""
        light = np.array([-0.62, -0.42, -0.28])
        light /= np.linalg.norm(light)
        cam_eye = np.array([-2.0, 1.6, 0.0])
        cam_fwd = np.array([1.0, -0.1, 0.0])
        cam_fwd /= np.linalg.norm(cam_fwd)
        view = shadowmath.look_at_matrix(cam_eye, cam_fwd)
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 0.2, 30.0)

        def depth01(dist):
            clip = np.array([0, 0, -dist, 1.0]) @ proj.astype('d')
            return float(np.clip(0.5 * clip[2] / clip[3] + 0.5, 0.0, 1.0))

        corners = shadowmath.frustum_corners_world(view, proj, depth01(0.2), depth01(1.5))
        receiver = cam_eye + cam_fwd * 1.0            # inside the cascade
        caster = receiver - light * 3.0               # 3m up-sun, same light ray
        return light, corners, receiver, caster

    @staticmethod
    def _ndc(lview, lproj, pt):
        clip = np.append(pt, 1.0) @ lview.astype('d') @ lproj.astype('d')
        return clip[:3] / clip[3]

    def test_up_sun_caster_clipped_without_bounds(self):
        """Precondition: fitting to the receiver frustum alone clips the caster."""
        light, corners, receiver, caster = self._tight_cascade()
        lview, lproj = shadowmath.directional_cascade(light, corners)
        assert -1.0 <= self._ndc(lview, lproj, receiver)[2] <= 1.0
        assert self._ndc(lview, lproj, caster)[2] < -1.0   # clipped by the near plane

    @staticmethod
    def _box(center, half=0.3):
        corners = np.array([[dx, dy, dz] for dx in (-half, half)
                            for dy in (-half, half) for dz in (-half, half)])
        return (center + corners)[None, :, :]        # (1, 8, 3)

    def test_up_sun_caster_kept_with_bounds(self):
        """caster_bounds extends the near plane so the up-sun caster is kept."""
        light, corners, receiver, caster = self._tight_cascade()
        lview, lproj = shadowmath.directional_cascade(
            light, corners, caster_bounds=self._box(caster))
        assert -1.0 <= self._ndc(lview, lproj, caster)[2] <= 1.0     # now inside
        assert -1.0 <= self._ndc(lview, lproj, receiver)[2] <= 1.0   # receiver still covered

    def test_bounds_do_not_change_xy(self):
        """Extending the near plane must not cost XY resolution (finding: precision)."""
        light, corners, receiver, caster = self._tight_cascade()
        lv0, lp0 = shadowmath.directional_cascade(light, corners)
        lv1, lp1 = shadowmath.directional_cascade(
            light, corners, caster_bounds=self._box(caster))
        assert np.allclose(self._ndc(lv0, lp0, receiver)[:2],
                           self._ndc(lv1, lp1, receiver)[:2], atol=1e-6)

    def test_off_footprint_caster_ignored(self):
        """A caster whose XY box is outside the cascade footprint must not move near."""
        light, corners, receiver, caster = self._tight_cascade()
        far_off = caster + np.array([1000.0, 0.0, 1000.0])   # nowhere near the footprint
        lv0, lp0 = shadowmath.directional_cascade(light, corners)
        lv1, lp1 = shadowmath.directional_cascade(
            light, corners, caster_bounds=self._box(far_off))
        assert np.allclose(lp0, lp1)


class TestStableCascade:
    """A cascade fitted with ``texel_snap`` keeps its texels where they are in the world while the camera walks and turns.

    A grid that moves with the camera moves every shadow edge by a fraction of a texel each step, which is seen as shimmer,
    and a texel size that follows the slice's extent changes the edges' steps each step.
    """

    LIGHT = (-0.96, -0.26, 0.08)
    RESOLUTION = 2048
    POINTS = np.array([[3.1, 0.0, -4.2], [-7.3, 1.5, -12.9], [0.4, 3.3, -20.0], [5.5, 0.2, -1.7]])

    @staticmethod
    def _slice(eye, yaw, near=1.0, far=40.0, fov_degrees=70.0, aspect=16.0 / 9.0):
        """The eight world corners of the view from ``eye`` turned ``yaw`` radians about up, between ``near`` and ``far``."""
        fov = np.radians(fov_degrees)
        forward = np.array([np.sin(yaw), 0.0, -np.cos(yaw)])
        view = shadowmath.look_at_matrix(eye, forward)
        proj = shadowmath.perspective_matrix(fov, aspect, 0.1, 500.0)

        def depth01(distance):
            clip = np.array([0, 0, -distance, 1.0]) @ proj.astype('d')
            return float(0.5 * clip[2] / clip[3] + 0.5)

        return shadowmath.frustum_corners_world(view, proj, depth01(near), depth01(far))

    def _texels(self, corners):
        """Where :attr:`POINTS` fall in the map fitted to ``corners``, in texels."""
        view, proj = shadowmath.directional_cascade(self.LIGHT, corners, texel_snap=self.RESOLUTION)
        h = np.concatenate([self.POINTS, np.ones((len(self.POINTS), 1))], axis=1)
        ndc = (h @ view.astype('d') @ proj.astype('d'))[:, :2]
        return (ndc * 0.5 + 0.5) * self.RESOLUTION

    def test_a_step_moves_the_map_by_whole_texels(self):
        before = self._texels(self._slice((0.0, 1.7, 0.0), 0.3))
        after = self._texels(self._slice((0.37, 1.7, -0.29), 0.3))
        moved = after - before
        assert np.allclose(moved, np.round(moved), atol=0.02)

    def test_turning_keeps_the_texel_size(self):
        before = self._texels(self._slice((0.0, 1.7, 0.0), 0.3))
        after = self._texels(self._slice((0.0, 1.7, 0.0), 0.71))
        moved = after - before
        assert np.allclose(moved, np.round(moved), atol=0.02)

    def test_a_slightly_longer_slice_keeps_the_texel_size(self):
        before = self._texels(self._slice((0.0, 1.7, 0.0), 0.3, far=40.0))
        after = self._texels(self._slice((0.0, 1.7, 0.0), 0.3, far=40.6))
        moved = after - before
        assert np.allclose(moved, np.round(moved), atol=0.02)

    def test_the_square_is_as_small_as_the_slices_smallest_sphere_allows(self):
        near, far, fov, aspect = 1.0, 40.0, np.radians(70.0), 16.0 / 9.0
        corners = self._slice((0.0, 1.7, 0.0), 0.3, near=near, far=far)
        view, proj = shadowmath.directional_cascade(self.LIGHT, corners, texel_snap=self.RESOLUTION)
        half = 1.0 / float(proj[0, 0])
        far_half = far * np.tan(fov / 2.0) * np.hypot(1.0, aspect)       # the far face's half diagonal
        near_half = far_half * near / far
        length = far - near
        along = (length ** 2 + far_half ** 2 - near_half ** 2) / (2.0 * length)   # the centre's distance from the near face
        smallest = np.hypot(along, near_half) if along < length else max(far_half, np.hypot(length, near_half))
        assert half <= smallest * 1.1

    def test_the_slice_is_covered(self):
        for yaw in (0.0, 0.3, 1.1, 2.9):
            corners = self._slice((2.0, 1.7, -3.0), yaw)
            view, proj = shadowmath.directional_cascade(self.LIGHT, corners, texel_snap=self.RESOLUTION)
            assert shadowmath.cascade_covers(view, proj, corners, tolerance=0.0)


class TestNormalizeDegenerate:
    def test_zero_vector_returned_unchanged(self):
        """A (near-)zero vector has no direction, so it is returned as-is
        rather than dividing by ~0 and producing inf/nan."""
        z = np.zeros(3, dtype='d')
        out = shadowmath._normalize(z)  # noqa: SLF001 the helper under test is private to shadowmath
        assert np.array_equal(out, z)

    def test_tiny_vector_below_epsilon_returned_unchanged(self):
        tiny = np.array([1e-13, 0.0, 0.0])
        out = shadowmath._normalize(tiny)  # noqa: SLF001 the helper under test is private to shadowmath
        assert np.array_equal(out, tiny)


class TestNearFarDegenerate:
    def test_all_points_behind_light_falls_back(self):
        """Points entirely behind the light (far <= 0) yield the safe default
        instead of a negative/zero far plane."""
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        # points behind the light (z > 10 -> negative depth in front)
        pts = np.array([[0, 0, 20], [1, 1, 30]], dtype='d')
        near, far = shadowmath.near_far_from_points(view, pts, min_near=0.05)
        assert near == pytest.approx(0.05)
        assert far == pytest.approx(1.0)


class TestExtendNearDegenerateBounds:
    def test_empty_caster_bounds_leave_near_unchanged(self):
        """An empty (0,8,3) caster-bounds array must not move the near plane."""
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        proj = shadowmath.perspective_matrix(np.pi / 3, 1.0, 1.0, 20.0)
        corners = shadowmath.frustum_corners_world(view, proj)
        lv0, lp0 = shadowmath.directional_cascade((0, -1, -0.3), corners)
        lv1, lp1 = shadowmath.directional_cascade(
            (0, -1, -0.3), corners, caster_bounds=np.zeros((0, 8, 3)))
        assert np.allclose(lp0, lp1)

    def test_wrong_ndim_caster_bounds_leave_near_unchanged(self):
        """Caster bounds that are not (K,8,3) are ignored, not misinterpreted."""
        view = shadowmath.look_at_matrix((0, 0, 10), (0, 0, -1))
        mins = np.zeros(3)
        maxs = np.ones(3)
        near = shadowmath._extend_near_for_casters(  # noqa: SLF001 the helper under test is private to shadowmath
            np.zeros((8, 3)), view.astype('d'), mins, maxs, 5.0)
        assert near == 5.0


class TestCube:
    def test_six_faces_orthonormal(self):
        for face in range(6):
            v = shadowmath.cube_face_view((1, 2, 3), face).astype('d')
            r = v[:3, :3]
            assert np.allclose(r @ r.T, np.eye(3), atol=1e-5)

    def test_face_points_along_axis(self):
        # +X face: a point one unit in +X from the light maps to eye -Z
        v = shadowmath.cube_face_view((0, 0, 0), 0).astype('d')
        out = np.array([1.0, 0.0, 0.0, 1.0]) @ v
        assert out[2] < 0 and np.allclose(out[:2], 0, atol=1e-6)

    def test_projection_in_front(self):
        proj = shadowmath.cube_projection(0.1, 50.0).astype('d')
        clip = np.array([0.0, 0.0, -5.0, 1.0]) @ proj
        assert clip[3] > 0


class TestWorldBounds:
    """Many objects' world points and boxes in one pass over the arrays.

    A shadow fit asks this of every caster in the scene each frame, so it is
    asked for the whole set at once rather than one object at a time: on the
    eight-corner arrays a bounding volume yields, a numpy call costs far more
    than the arithmetic inside it.
    """

    def _cube(self, scale=1.0):
        return np.array([[x, y, z] for x in (-scale, scale)
                         for y in (-scale, scale)
                         for z in (-scale, scale)], dtype='d')

    def _moved(self, x=0.0, y=0.0, z=0.0):
        matrix = np.eye(4)
        matrix[3, :3] = (x, y, z)
        return matrix

    def test_points_are_placed_by_their_own_matrix(self):
        points = np.stack([self._cube(), self._cube()])
        matrices = np.stack([self._moved(10.0), self._moved(z=-4.0)])
        world, _corners = shadowmath.world_bounds(points, matrices)
        assert world.shape == (2, 8, 3)
        assert np.allclose(world[0].mean(axis=0), [10, 0, 0])
        assert np.allclose(world[1].mean(axis=0), [0, 0, -4])

    def test_corners_span_the_world_points(self):
        points = np.stack([self._cube(2.0)])
        matrices = np.stack([self._moved(1.0, 2.0, 3.0)])
        world, corners = shadowmath.world_bounds(points, matrices)
        assert corners.shape == (1, 8, 3)
        assert np.allclose(corners.min(axis=1), world.min(axis=1))
        assert np.allclose(corners.max(axis=1), world.max(axis=1))

    def test_corner_order_varies_z_fastest(self):
        """The eight corners run x outermost and z innermost."""
        points = np.stack([self._cube()])
        _world, corners = shadowmath.world_bounds(points, np.stack([np.eye(4)]))
        expected = [[x, y, z] for x in (-1, 1) for y in (-1, 1)
                    for z in (-1, 1)]
        assert np.allclose(corners[0], expected)

    def test_a_rotation_bounds_the_turned_shape(self):
        """An AABB of a turned box is the box's extent, not the box."""
        angle = np.pi / 4
        turn = np.eye(4)
        turn[0, 0] = turn[2, 2] = np.cos(angle)
        turn[0, 2], turn[2, 0] = np.sin(angle), -np.sin(angle)
        _world, corners = shadowmath.world_bounds(np.stack([self._cube()]),
                                                  np.stack([turn]))
        assert corners[:, :, 0].max() == pytest.approx(np.sqrt(2.0))
        assert corners[:, :, 1].max() == pytest.approx(1.0)

    def test_homogeneous_points_are_taken_as_they_come(self):
        plain = np.stack([self._cube()])
        homogeneous = np.concatenate(
            [plain, np.ones(plain.shape[:-1] + (1,))], axis=-1)
        matrices = np.stack([self._moved(3.0)])
        assert np.allclose(shadowmath.world_bounds(plain, matrices)[0],
                           shadowmath.world_bounds(homogeneous, matrices)[0])

    def test_a_volume_of_any_point_count_is_bounded(self):
        points = np.random.default_rng(7).normal(size=(3, 21, 3))
        world, corners = shadowmath.world_bounds(
            points, np.stack([np.eye(4)] * 3))
        assert world.shape == (3, 21, 3)
        assert np.allclose(corners.min(axis=1), points.min(axis=1))

    def test_nothing_to_bound_is_an_empty_answer(self):
        world, corners = shadowmath.world_bounds(
            np.zeros((0, 8, 3)), np.zeros((0, 4, 4)))
        assert world.shape == (0, 8, 3) and corners.shape == (0, 8, 3)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))


class TestACascadeThatStillCoversASlice:
    """A cascade drawn some frames ago serves a slice of the view until the slice leaves it."""

    LIGHT = (0.3, -1.0, 0.2)

    def _slice(self, shift=(0.0, 0.0, 0.0)):
        """The corners of a slice of view frustum, as a box 20 m wide, 6 high and 40 deep."""
        x, y, z = np.meshgrid((-10.0, 10.0), (0.0, 6.0), (-60.0, -20.0), indexing='ij')
        return np.stack([x.ravel(), y.ravel(), z.ravel()], 1) + np.asarray(shift)

    def _cascade(self, corners, snap=2048):
        return shadowmath.directional_cascade(self.LIGHT, corners, texel_snap=snap)

    def test_it_covers_the_slice_it_was_fitted_to(self):
        slice_ = self._slice()
        view, proj = self._cascade(slice_)
        assert shadowmath.cascade_covers(view, proj, slice_)

    def test_it_does_not_cover_a_slice_that_has_moved_off_it(self):
        view, proj = self._cascade(self._slice())
        assert not shadowmath.cascade_covers(view, proj, self._slice((0.0, 0.0, -45.0)))

    def test_a_fit_given_room_covers_a_slice_that_has_moved_a_little(self):
        padded = shadowmath.padded_corners(self._slice(), 1.15)
        view, proj = self._cascade(padded)
        assert shadowmath.cascade_covers(view, proj, self._slice((0.0, 0.0, -2.0)))
        assert not shadowmath.cascade_covers(view, proj, self._slice((0.0, 0.0, -45.0)))

    def test_a_fit_given_no_room_does_not_cover_the_slice_moved_the_same_distance(self):
        view, proj = self._cascade(self._slice())
        assert not shadowmath.cascade_covers(view, proj, self._slice((0.0, 0.0, -2.0)))

    def test_padding_grows_the_slice_about_its_centre(self):
        slice_ = self._slice()
        padded = shadowmath.padded_corners(slice_, 1.5)
        assert np.allclose(padded.mean(axis=0), slice_.mean(axis=0))
        assert np.allclose(np.ptp(padded, axis=0), 1.5 * np.ptp(slice_, axis=0))

    def test_no_padding_is_the_corners_as_they_were(self):
        slice_ = self._slice()
        assert np.array_equal(shadowmath.padded_corners(slice_, 1.0), slice_)

    def test_a_slice_the_light_cannot_reach_in_depth_is_not_covered(self):
        view, proj = self._cascade(self._slice())
        assert not shadowmath.cascade_covers(view, proj, self._slice((0.0, 400.0, 0.0)))
