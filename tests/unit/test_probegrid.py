"""The light-probe grid's arithmetic: SH projection, irradiance, layout, weights, visibility, schedule.

No GL. Analytic radiance functions have a known irradiance (Ramamoorthi and Hanrahan, SIGGRAPH 2001),
and the cube projection is held to them.
"""
import math
import os

import numpy as np
import pytest

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph import imagebasedlight

SIZE = 48


def sphere(count=400, seed=11):
    rng = np.random.default_rng(seed)
    points = rng.normal(size=(count, 3))
    return points / np.linalg.norm(points, axis=1, keepdims=True)


def cube_of(function, size=SIZE):
    """``function`` of a direction (N by 3) as the (6, size, size, 3) radiance cube a capture reads back."""
    faces = np.empty((6, size, size, 3))
    for face in range(6):
        faces[face] = function(imagebasedlight.face_directions(face, size))
    return faces


def constant(value):
    return lambda d: np.broadcast_to(np.asarray(value, 'd'), d.shape[:-1] + (3,)).copy()


def linear(base, slope):
    base, slope = np.asarray(base, 'd'), np.asarray(slope, 'd')
    return lambda d: base + d @ slope.T            # slope is (3 colour, 3 axis)


# Solid angle ------------------------------------------------------------------------------------------

def test_the_texel_solid_angles_sum_to_the_sphere_exactly():
    angles = probegrid.texel_solid_angles(SIZE)
    assert angles.shape == (SIZE, SIZE)
    assert 6.0 * angles.sum() == pytest.approx(4.0 * math.pi, abs=1e-12)


def test_a_corner_texel_covers_less_than_a_centre_texel():
    angles = probegrid.texel_solid_angles(SIZE)
    assert angles[0, 0] < angles[SIZE // 2, SIZE // 2]


def test_the_exact_solid_angle_is_closer_than_the_differential_one():
    """A constant radiance has an exact DC coefficient; the sampled-differential weights miss it by about 1e-3."""
    cube = cube_of(constant((1.0, 1.0, 1.0)), 16)
    exact = probegrid.project_cube(cube)[0, 0]
    approximate = imagebasedlight.sh_fit(list(cube))[0, 0]
    target = math.sqrt(4.0 * math.pi)
    assert abs(exact - target) < 1e-12
    assert abs(approximate - target) > 1e-4


# Projection -------------------------------------------------------------------------------------------

def test_the_basis_is_orthonormal_over_the_sphere():
    angles = probegrid.texel_solid_angles(SIZE)
    gram = np.zeros((9, 9))
    for face in range(6):
        basis = probegrid.sh_basis(imagebasedlight.face_directions(face, SIZE))
        gram += np.einsum('rci,rcj,rc->ij', basis, basis, angles)
    assert gram == pytest.approx(np.eye(9), abs=2e-4)


def test_constant_radiance_projects_to_the_first_coefficient_alone():
    coefficients = probegrid.project_cube(cube_of(constant((0.5, 1.0, 2.0))))
    assert coefficients[0] == pytest.approx(np.array([0.5, 1.0, 2.0]) * math.sqrt(4.0 * math.pi), abs=1e-10)
    assert np.abs(coefficients[1:]).max() < 1e-4


def test_a_band_two_radiance_is_recovered_to_a_tenth_of_a_percent():
    """Radiance made of the nine basis functions projects to the coefficients that made it."""
    rng = np.random.default_rng(2)
    truth = rng.uniform(-1.0, 1.0, (9, 3))

    def radiance(d):
        return np.einsum('...i,ic->...c', probegrid.sh_basis(d), truth)

    found = probegrid.project_cube(cube_of(radiance, 64))
    assert np.abs(found - truth).max() / np.abs(truth).max() < 1e-3


def test_the_reconstruction_of_a_smooth_function_is_exact_where_its_bands_are_kept():
    base = (0.4, 0.3, 0.2)
    slope = np.array([[0.2, 0.0, 0.1], [0.0, 0.3, 0.0], [-0.1, 0.0, 0.2]])
    coefficients = probegrid.project_cube(cube_of(linear(base, slope)))
    directions = sphere()
    rebuilt = np.einsum('...i,ic->...c', probegrid.sh_basis(directions), coefficients)
    assert rebuilt == pytest.approx(np.asarray(base) + directions @ slope.T, abs=1e-3)


# Irradiance -------------------------------------------------------------------------------------------

def test_constant_radiance_has_that_radiance_as_irradiance_over_pi():
    stored = probegrid.irradiance_coefficients(probegrid.project_cube(cube_of(constant((0.7, 0.2, 0.1)))))
    found = probegrid.evaluate(stored, sphere())
    assert found == pytest.approx(np.broadcast_to([0.7, 0.2, 0.1], found.shape), abs=1e-4)


def test_a_linear_radiance_has_two_thirds_of_its_slope_as_irradiance():
    """E(n) / pi of L = a + s . w is a + 2/3 s . n: the cosine lobe's first band is 2/3."""
    base = np.array([0.5, 0.5, 0.5])
    slope = np.array([[0.3, 0.0, 0.0], [0.0, 0.3, 0.0], [0.0, 0.0, 0.3]])
    stored = probegrid.irradiance_coefficients(probegrid.project_cube(cube_of(linear(base, slope))))
    normals = sphere()
    found = probegrid.evaluate(stored, normals)
    assert found == pytest.approx(base + (2.0 / 3.0) * normals @ slope.T, abs=1e-3)


def test_the_second_band_of_the_cosine_lobe_is_a_quarter():
    """L = P2(w . z) gives E(n) / pi = P2(n . z) / 4."""
    def radiance(d):
        z = d[..., 2]
        return np.repeat((0.5 * (3.0 * z * z - 1.0))[..., None], 3, axis=-1) + 1.0
    stored = probegrid.irradiance_coefficients(probegrid.project_cube(cube_of(radiance, 64)))
    normals = sphere()
    found = probegrid.evaluate(stored, normals)[:, 0]
    z = normals[:, 2]
    assert found == pytest.approx(1.0 + 0.25 * 0.5 * (3.0 * z * z - 1.0), abs=1e-3)


def test_a_bright_cone_matches_the_cosine_integral_it_stands_for():
    """The SH irradiance of a bright patch against brute-force integration of the cosine over the cube."""
    sun = np.array([0.3, 0.8, 0.5])
    sun /= np.linalg.norm(sun)

    def radiance(d):
        return np.repeat((np.maximum(d @ sun, 0.0) ** 8 * 4.0)[..., None], 3, axis=-1)

    cube = cube_of(radiance, 64)
    stored = probegrid.irradiance_coefficients(probegrid.project_cube(cube))
    normals = sphere(60)
    directions = np.stack([imagebasedlight.face_directions(f, 64) for f in range(6)])
    angles = probegrid.texel_solid_angles(64)
    truth = np.array([
        (cube[..., 0] * np.maximum(directions @ n, 0.0) * angles).sum() / math.pi for n in normals])
    found = probegrid.evaluate(stored, normals)[:, 0]
    # L2 truncates a sharp lobe: the error is the band limit, a few per cent of the peak.
    assert np.abs(found - truth).max() < 0.05 * truth.max()
    assert found.mean() == pytest.approx(truth.mean(), rel=0.02)


def test_the_stored_irradiance_is_never_negative():
    cube = cube_of(lambda d: np.repeat((np.maximum(d[..., 1], 0.0) ** 20 * 5.0)[..., None], 3, -1), 32)
    stored = probegrid.irradiance_coefficients(probegrid.project_cube(cube))
    assert probegrid.evaluate(stored, sphere(2000)).min() >= 0.0


def test_evaluate_takes_one_probe_for_many_normals_and_many_probes_for_many_normals():
    stored = np.random.default_rng(1).uniform(0.0, 1.0, (5, 9, 3))
    normals = sphere(5)
    together = probegrid.evaluate(stored, normals)
    one_by_one = np.stack([probegrid.evaluate(stored[i], normals[i:i + 1])[0] for i in range(5)])
    assert together == pytest.approx(one_by_one)


# Layout -----------------------------------------------------------------------------------------------

def layout(counts=(3, 2, 4), size=(4.0, 2.0, 6.0), center=(10.0, 1.0, -3.0)):
    return probegrid.ProbeLayout(center, size, counts)


def test_probes_span_the_box_and_index_with_x_fastest():
    grid = layout()
    positions = grid.positions()
    assert positions.shape == (24, 3)
    assert positions[0] == pytest.approx((8.0, 0.0, -6.0))
    assert positions[-1] == pytest.approx((12.0, 2.0, 0.0))
    assert positions[1] == pytest.approx((10.0, 0.0, -6.0))
    assert positions[3] == pytest.approx((8.0, 2.0, -6.0))
    assert grid.index(2, 1, 3) == 23


def test_an_axis_with_one_probe_puts_it_at_the_centre():
    grid = layout(counts=(1, 1, 1))
    assert grid.positions()[0] == pytest.approx((10.0, 1.0, -3.0))
    indices, weights = grid.trilinear(np.array([[50.0, -9.0, 0.0]]))
    assert set(indices[0]) == {0}
    assert weights[0].sum() == pytest.approx(1.0)


def test_trilinear_weights_sum_to_one_and_reproduce_a_linear_field():
    grid = layout()
    positions = grid.positions()
    points = np.random.default_rng(4).uniform(grid.minimum, grid.maximum, (200, 3))
    indices, weights = grid.trilinear(points)
    assert indices.shape == (200, 8)
    assert weights.sum(axis=1) == pytest.approx(1.0)
    assert np.einsum('pk,pkc->pc', weights, positions[indices]) == pytest.approx(points, abs=1e-9)


def test_a_point_on_a_probe_takes_that_probe_alone():
    grid = layout()
    target = grid.index(1, 1, 2)
    indices, weights = grid.trilinear(grid.positions()[target][None])
    assert weights[0][indices[0] == target].sum() == pytest.approx(1.0)


def test_points_outside_the_box_clamp_to_the_boundary_probes():
    grid = layout()
    indices, weights = grid.trilinear(np.array([[-100.0, -100.0, -100.0]]))
    assert weights[0][indices[0] == 0].sum() == pytest.approx(1.0)


def test_tetrahedral_weights_use_four_probes_and_reproduce_a_linear_field():
    grid = layout()
    positions = grid.positions()
    points = np.random.default_rng(6).uniform(grid.minimum, grid.maximum, (300, 3))
    indices, weights = grid.tetrahedral(points)
    assert indices.shape == (300, 4)
    assert weights.min() >= -1e-12
    assert weights.sum(axis=1) == pytest.approx(1.0)
    assert np.einsum('pk,pkc->pc', weights, positions[indices]) == pytest.approx(points, abs=1e-9)


def test_the_tetrahedron_is_the_one_the_point_is_in():
    grid = layout(counts=(2, 2, 2), size=(1.0, 1.0, 1.0), center=(0.5, 0.5, 0.5))
    indices, weights = grid.tetrahedral(np.array([[0.9, 0.5, 0.2]]))
    # x is the largest fraction, then y, then z: the corner path (0,0,0) -> +x -> +x+y -> (1,1,1).
    assert list(indices[0]) == [grid.index(0, 0, 0), grid.index(1, 0, 0), grid.index(1, 1, 0), grid.index(1, 1, 1)]
    assert list(weights[0]) == pytest.approx([0.1, 0.4, 0.3, 0.2])


def test_a_layout_refuses_a_count_below_one_and_a_negative_size():
    with pytest.raises(ValueError):
        probegrid.ProbeLayout((0, 0, 0), (1, 1, 1), (0, 2, 2))
    with pytest.raises(ValueError):
        probegrid.ProbeLayout((0, 0, 0), (-1, 1, 1), (2, 2, 2))


def test_coverage_is_one_inside_the_box_and_eases_to_nought_one_spacing_outside_it():
    grid = layout(counts=(3, 3, 3), size=(4.0, 4.0, 4.0), center=(0.0, 0.0, 0.0))
    assert grid.fade == pytest.approx(2.0)
    inside = grid.coverage(np.array([[0.0, 0.0, 0.0], [2.0, 2.0, 2.0]]))
    assert inside == pytest.approx([1.0, 1.0])
    halfway = grid.coverage(np.array([[3.0, 0.0, 0.0]]))
    assert halfway[0] == pytest.approx(0.5)
    assert grid.coverage(np.array([[4.0, 0.0, 0.0], [9.0, 9.0, 9.0]])) == pytest.approx([0.0, 0.0])


def test_a_margin_lights_fully_past_the_outermost_probes_and_fades_beyond_it():
    grid = probegrid.ProbeLayout((0.0, 0.0, 0.0), (4.0, 4.0, 4.0), (3, 3, 3), margin=1.0)
    assert grid.box_minimum == pytest.approx((-3.0, -3.0, -3.0)) and grid.box_maximum == pytest.approx((3.0, 3.0, 3.0))
    assert grid.minimum == pytest.approx((-2.0, -2.0, -2.0)), 'the probes stay where the size puts them'
    assert grid.coverage(np.array([[3.0, 3.0, 3.0], [4.0, 0.0, 0.0]])) == pytest.approx([1.0, 0.5])


def test_a_negative_or_unbounded_margin_is_refused():
    for margin in (-1.0, float('inf'), float('nan')):
        with pytest.raises(ValueError):
            probegrid.ProbeLayout((0.0, 0.0, 0.0), (4.0, 4.0, 4.0), (3, 3, 3), margin=margin)


def test_a_single_probe_fades_over_half_its_box():
    grid = layout(counts=(1, 1, 1), size=(2.0, 2.0, 2.0), center=(0.0, 0.0, 0.0))
    assert grid.fade == pytest.approx(1.0)


# Visibility -------------------------------------------------------------------------------------------

def test_a_surface_nearer_than_the_mean_distance_is_fully_visible():
    assert probegrid.chebyshev_visibility(2.0, 3.0, 9.5) == pytest.approx(1.0)


def test_a_surface_beyond_a_wall_of_no_spread_is_hidden():
    assert probegrid.chebyshev_visibility(5.0, 3.0, 9.0) == pytest.approx(0.0)


def test_chebyshev_weight_follows_variance_over_variance_plus_the_gap():
    mean, second, gap = 3.0, 10.0, 2.0
    variance = second - mean * mean
    assert probegrid.chebyshev_visibility(mean + gap, mean, second) == pytest.approx(variance / (variance + gap * gap))


def test_chebyshev_weight_falls_as_the_receiver_moves_behind_the_occluder():
    near = probegrid.chebyshev_visibility(np.array([3.5, 4.0, 6.0]), 3.0, 9.5)
    assert np.all(np.diff(near) < 0.0)


def tile_of(distance):
    """A visibility record of ``distance`` everywhere, as the 8 x 8 tile a bake writes."""
    interior = np.empty((6, 6, 2))
    interior[..., 0] = distance
    interior[..., 1] = distance * distance
    return probegrid.visibility_tile(interior)


def test_a_visibility_tile_is_eight_by_eight_with_the_interior_inside_a_border():
    interior = np.random.default_rng(8).uniform(1.0, 9.0, (6, 6, 2))
    tile = probegrid.visibility_tile(interior)
    assert tile.shape == (8, 8, 2)
    assert tile[1:7, 1:7] == pytest.approx(interior)


def test_the_border_holds_the_texels_across_the_octahedron_fold():
    interior = np.random.default_rng(9).uniform(1.0, 9.0, (6, 6, 2))
    tile = probegrid.visibility_tile(interior)
    # column -1 is the first column read upside down; row -1 the first row read right to left
    assert tile[1:7, 0] == pytest.approx(interior[::-1, 0])
    assert tile[1:7, 7] == pytest.approx(interior[::-1, 5])
    assert tile[0, 1:7] == pytest.approx(interior[0, ::-1])
    assert tile[7, 1:7] == pytest.approx(interior[5, ::-1])
    assert tile[0, 0] == pytest.approx(interior[5, 5])
    assert tile[7, 7] == pytest.approx(interior[0, 0])


def test_a_lookup_in_a_uniform_tile_answers_that_distance_in_every_direction():
    found = probegrid.visibility_lookup(tile_of(4.0), sphere(100))
    assert found[:, 0] == pytest.approx(4.0)
    assert found[:, 1] == pytest.approx(16.0)


def test_the_lookup_finds_the_texel_the_direction_encodes_to():
    interior = np.zeros((6, 6, 2))
    direction = np.array([[0.2, 0.3, 0.9]])
    direction /= np.linalg.norm(direction)
    code = probegrid.normalcoding.encode(direction)[0]
    column, row = (int(v) for v in np.floor((code * 0.5 + 0.5) * 6.0))
    interior[row, column] = (7.0, 49.0)
    found = probegrid.visibility_lookup(probegrid.visibility_tile(interior), direction)
    assert found[0, 0] > 0.3 * 7.0


def test_projecting_a_distance_cube_gives_the_distance_to_a_sphere_and_a_nearer_one_toward_a_wall():
    sphere_cube = np.full((6, 32, 32), 5.0)
    interior = probegrid.project_visibility(sphere_cube)
    assert interior.shape == (6, 6, 2)
    assert interior[..., 0] == pytest.approx(5.0, abs=1e-6)
    assert interior[..., 1] == pytest.approx(25.0, abs=1e-5)

    # a plane at x = 2: the distance along each direction is 2 / dx for directions toward +x
    distances = np.empty((6, 32, 32))
    for face in range(6):
        d = imagebasedlight.face_directions(face, 32)
        distances[face] = np.where(d[..., 0] > 0.05, 2.0 / np.maximum(d[..., 0], 1e-6), 50.0)
    wall = probegrid.project_visibility(distances)
    towards = probegrid.visibility_lookup(probegrid.visibility_tile(wall), np.array([[1.0, 0.0, 0.0]]))
    away = probegrid.visibility_lookup(probegrid.visibility_tile(wall), np.array([[-1.0, 0.0, 0.0]]))
    assert towards[0, 0] < 4.0
    assert away[0, 0] > 30.0


def test_the_weights_of_a_cube_size_are_made_once_and_cannot_be_written():
    first = probegrid.visibility_weights(16)
    assert probegrid.visibility_weights(16) is first
    assert probegrid.visibility_weights(8) is not first
    assert first.shape == (36, 6 * 16 * 16)
    with pytest.raises(ValueError):
        first[0, 0] = 1.0


def test_projecting_with_the_kept_weights_matches_projecting_from_the_directions():
    rng = np.random.default_rng(3)
    distances = rng.uniform(0.5, 20.0, size=(6, 16, 16))
    directions = probegrid.cube_directions(16).reshape(-1, 3)
    angles = np.broadcast_to(probegrid.texel_solid_angles(16), (6, 16, 16)).reshape(-1)
    tile = probegrid._tile_directions().reshape(-1, 3)
    weights = np.maximum(tile @ directions.T, 0.0) ** 50.0 * angles
    flat = distances.reshape(-1)
    expected = np.stack([weights @ flat / weights.sum(axis=1), weights @ (flat * flat) / weights.sum(axis=1)], axis=-1)
    assert probegrid.project_visibility(distances) == pytest.approx(expected.reshape(6, 6, 2), rel=1e-12)


# Sampling the whole grid -----------------------------------------------------------------------------

def flat_probes(grid, colour):
    """Every probe lit by one colour: DC only, as constant radiance projects."""
    stored = np.zeros((grid.count, 9, 3))
    stored[:, 0] = np.asarray(colour) * probegrid.DC_SCALE
    return stored


def test_a_grid_of_one_colour_answers_that_colour_anywhere():
    grid = layout()
    stored = flat_probes(grid, (0.5, 0.25, 0.125))
    points = np.random.default_rng(2).uniform(grid.minimum, grid.maximum, (40, 3))
    found = probegrid.sample_irradiance(grid, stored, None, points, sphere(40))
    assert found == pytest.approx(np.broadcast_to([0.5, 0.25, 0.125], found.shape), abs=1e-6)


def test_the_grid_blends_two_probes_in_proportion_to_distance():
    grid = probegrid.ProbeLayout((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2, 1, 1))
    stored = np.zeros((2, 9, 3))
    stored[0, 0] = probegrid.DC_SCALE * 1.0
    stored[1, 0] = probegrid.DC_SCALE * 3.0
    found = probegrid.sample_irradiance(grid, stored, None, np.array([[-0.5, 0.0, 0.0]]),
                                        np.array([[0.0, 1.0, 0.0]]), bias=0.0)
    assert found[0] == pytest.approx([1.5] * 3, abs=1e-6)


def test_tetrahedral_sampling_blends_four_probes_and_agrees_on_a_constant():
    grid = layout()
    stored = flat_probes(grid, (0.3, 0.3, 0.3))
    points = np.random.default_rng(3).uniform(grid.minimum, grid.maximum, (30, 3))
    found = probegrid.sample_irradiance(grid, stored, None, points, sphere(30), mode='tetrahedral')
    assert found == pytest.approx(np.full((30, 3), 0.3), abs=1e-6)


def wall_grid():
    """Two probes either side of a wall at x = 0: left sees red, right sees blue, each with a distance record."""
    grid = probegrid.ProbeLayout((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2, 1, 1))
    stored = np.zeros((2, 9, 3))
    stored[0, 0] = probegrid.DC_SCALE * np.array([1.0, 0.0, 0.0])
    stored[1, 0] = probegrid.DC_SCALE * np.array([0.0, 0.0, 1.0])
    # probe 0 at x = -1 sees the wall 1 m toward +x; probe 1 at x = +1 sees it 1 m toward -x; open elsewhere.
    tiles = []
    for toward in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)):
        cube = np.empty((6, 24, 24))
        axis = np.asarray(toward)
        for face in range(6):
            d = imagebasedlight.face_directions(face, 24)
            facing = d @ axis
            cube[face] = np.where(facing > 0.2, 1.0 / np.maximum(facing, 1e-6), 40.0)
        tiles.append(probegrid.visibility_tile(probegrid.project_visibility(cube)))
    return grid, stored, np.stack(tiles)


def test_a_probe_behind_a_wall_contributes_nothing():
    grid, stored, tiles = wall_grid()
    # A point just left of the wall, facing away from it: the right probe is hidden behind the wall.
    point, normal = np.array([[-0.3, 0.0, 0.0]]), np.array([[-1.0, 0.0, 0.0]])
    seen = probegrid.sample_irradiance(grid, stored, tiles, point, normal, bias=0.0)
    unseen = probegrid.sample_irradiance(grid, stored, None, point, normal, bias=0.0)
    assert seen[0, 0] > 0.99 * seen.sum()
    assert seen[0, 2] < 0.02 * unseen[0, 2]
    # the same on the other side
    right = probegrid.sample_irradiance(grid, stored, tiles, np.array([[0.3, 0.0, 0.0]]),
                                        np.array([[1.0, 0.0, 0.0]]), bias=0.0)
    assert right[0, 2] > 0.99 * right.sum()
    assert unseen[0, 2] > 0.0


def test_when_every_probe_is_hidden_the_blend_still_answers_a_colour():
    grid, stored, tiles = wall_grid()
    found = probegrid.sample_irradiance(grid, stored, tiles, np.array([[0.0, 0.0, 0.0]]),
                                        np.array([[0.0, 1.0, 0.0]]), bias=0.0)
    assert np.isfinite(found).all()
    assert found.sum() > 0.0


# Schedule ---------------------------------------------------------------------------------------------

def schedule(per_frame=3, **keywords):
    grid = probegrid.ProbeLayout((4.5, 0.0, 0.0), (9.0, 0.0, 0.0), (10, 1, 1))
    return grid, probegrid.ProbeSchedule(grid.positions(), per_frame, **keywords)


def test_a_new_schedule_wants_every_probe_captured_nearest_the_camera_first():
    grid, plan = schedule()
    assert plan.pending == 10
    first = plan.batch(camera=(0.1, 0.0, 0.0))
    assert first == [0, 1, 2]
    assert plan.batch(camera=(0.1, 0.0, 0.0)) == [3, 4, 5]


def test_a_batch_is_never_longer_than_the_budget_and_the_schedule_empties():
    grid, plan = schedule(per_frame=4)
    sizes = []
    while plan.pending:
        sizes.append(len(plan.batch(camera=(5.0, 0.0, 0.0))))
    assert sizes == [4, 4, 2]
    assert plan.batch(camera=(5.0, 0.0, 0.0)) == []


def test_nearest_is_measured_from_the_camera_or_a_dynamic_light_whichever_is_nearer():
    grid, plan = schedule(per_frame=3)
    batch = plan.batch(camera=(0.0, 0.0, 0.0), lights=[(9.0, 0.0, 0.0)])
    assert sorted(batch) == [0, 1, 9]


def test_ties_go_to_the_lower_index():
    grid, plan = schedule(per_frame=2)
    assert plan.batch(camera=(0.5, 0.0, 0.0)) == [0, 1]


def test_requesting_probes_makes_those_probes_wanted_again():
    grid, plan = schedule(per_frame=10)
    plan.batch(camera=(0.0, 0.0, 0.0))
    assert plan.pending == 0
    plan.request([4, 5])
    assert plan.pending == 2
    assert sorted(plan.batch(camera=(0.0, 0.0, 0.0))) == [4, 5]


def test_requesting_near_a_point_wants_the_probes_within_the_radius():
    grid, plan = schedule(per_frame=10)
    plan.batch(camera=(0.0, 0.0, 0.0))
    plan.request_near((5.0, 0.0, 0.0), 1.5)
    assert sorted(plan.batch(camera=(0.0, 0.0, 0.0))) == [4, 5, 6]


def test_a_probe_not_recaptured_for_max_age_frames_is_wanted_again():
    grid, plan = schedule(per_frame=10, max_age=3)
    plan.batch(camera=(0.0, 0.0, 0.0))
    assert plan.batch(camera=(0.0, 0.0, 0.0)) == []
    assert plan.batch(camera=(0.0, 0.0, 0.0)) == []
    assert len(plan.batch(camera=(0.0, 0.0, 0.0))) == 10


def test_a_stale_refresh_takes_the_nearest_probes_within_the_budget():
    grid, plan = schedule(per_frame=10, max_age=3)
    plan.batch(camera=(0.0, 0.0, 0.0))
    plan.per_frame = 2
    assert plan.batch(camera=(9.0, 0.0, 0.0)) == []
    assert plan.batch(camera=(9.0, 0.0, 0.0)) == []
    assert plan.batch(camera=(9.0, 0.0, 0.0)) == [9, 8]


def test_a_schedule_with_no_probes_is_empty_and_a_bad_budget_is_refused():
    plan = probegrid.ProbeSchedule(np.zeros((0, 3)), 4)
    assert plan.batch(camera=(0.0, 0.0, 0.0)) == []
    with pytest.raises(ValueError):
        probegrid.ProbeSchedule(np.zeros((2, 3)), 0)


# Texture layouts --------------------------------------------------------------------------------------

def test_the_sh_volume_puts_probe_ijk_coefficient_n_at_ij_9k_plus_n():
    grid = layout()
    stored = np.random.default_rng(5).uniform(0.0, 2.0, (grid.count, 9, 3))
    volume = probegrid.sh_volume(grid, stored)
    nx, ny, nz = grid.counts
    assert volume.shape == (9 * nz, ny, nx, 3)
    assert volume.dtype == np.float16
    probe = grid.index(2, 1, 3)
    assert volume[9 * 3 + 4, 1, 2] == pytest.approx(stored[probe, 4], abs=2e-3)


def test_the_visibility_atlas_puts_probe_ijk_at_8i_8_j_plus_ny_k():
    grid = layout()
    tiles = np.random.default_rng(6).uniform(0.5, 4.0, (grid.count, 8, 8, 2))
    atlas = probegrid.visibility_atlas(grid, tiles)
    nx, ny, nz = grid.counts
    assert atlas.shape == (8 * ny * nz, 8 * nx, 2)
    probe = grid.index(1, 1, 2)
    origin_row, origin_column = 8 * (1 + ny * 2), 8 * 1
    assert atlas[origin_row + 3, origin_column + 5] == pytest.approx(tiles[probe, 3, 5], abs=2e-3)


# From a capture to a probe ---------------------------------------------------------------------------

NEAR, FAR = 0.1, 100.0


def window_depth(eye_depth):
    """The 0 to 1 depth a perspective projection with :data:`NEAR` and :data:`FAR` writes for a depth along the view."""
    ndc = ((FAR + NEAR) - 2.0 * FAR * NEAR / eye_depth) / (FAR - NEAR)
    return 0.5 * ndc + 0.5


def depth_cube_of_room(half, size=SIZE):
    """What the capture's depth buffer holds at the middle of a closed cubic room ``half`` metres to a wall."""
    depths = np.empty((6, size, size))
    t = (np.arange(size) + 0.5) / size * 2.0 - 1.0
    u, v = np.meshgrid(t, t)
    # a face of a 90 degree capture looks straight at a wall: the depth along the view is ``half`` everywhere
    depths[:] = window_depth(half)
    return depths, np.sqrt(1.0 + u * u + v * v)


def test_window_depth_goes_back_to_the_distance_along_each_texels_ray():
    depths, spread = depth_cube_of_room(3.0)
    found = probegrid.depth_to_distance(depths, NEAR, FAR)
    assert found.shape == (6, SIZE, SIZE)
    assert found == pytest.approx(np.broadcast_to(3.0 * spread, found.shape), rel=1e-6)


def test_a_texel_nothing_was_drawn_at_is_as_far_as_the_cap():
    depths = np.ones((6, 8, 8))
    found = probegrid.depth_to_distance(depths, NEAR, FAR, cap=12.0)
    assert found == pytest.approx(12.0)


def test_a_distance_never_exceeds_the_cap():
    depths = np.full((6, 8, 8), window_depth(50.0))
    assert probegrid.depth_to_distance(depths, NEAR, FAR, cap=20.0).max() == pytest.approx(20.0)


def test_baking_a_capture_in_a_lit_closed_room_gives_its_light_and_its_walls():
    depths, spread = depth_cube_of_room(3.0)
    radiance = cube_of(constant((0.5, 0.25, 1.0)))
    coefficients, tile = probegrid.bake_capture(radiance, probegrid.depth_to_distance(depths, NEAR, FAR))
    assert coefficients.shape == (9, 3) and tile.shape == (8, 8, 2)
    assert probegrid.evaluate(coefficients, sphere(20)) == pytest.approx(np.tile([0.5, 0.25, 1.0], (20, 1)), abs=1e-3)
    # the room is a cube, so the nearest wall is 3 m along an axis and the corners are 3 sqrt 3 away
    along_axis = probegrid.visibility_lookup(tile, np.array([[0.0, 0.0, 1.0]]))
    assert 2.9 < along_axis[0, 0] < 3.6
    assert along_axis[0, 1] == pytest.approx(along_axis[0, 0] ** 2, rel=0.2)


def test_baking_a_capture_refuses_arrays_of_different_sizes():
    with pytest.raises(ValueError):
        probegrid.bake_capture(np.zeros((6, 8, 8, 3)), np.zeros((6, 16, 16)))


# What a capture's size fixes -------------------------------------------------------------------------

def reference_projection(radiance, distances):
    """The coefficients and the visibility record of a cube by their definitions, texel by texel."""
    size = distances.shape[1]
    directions = np.stack([imagebasedlight.face_directions(face, size) for face in range(6)])
    angles = probegrid.texel_solid_angles(size)
    coefficients = np.zeros((9, 3))
    for face in range(6):
        coefficients += np.einsum('rci,rcn->in', probegrid.sh_basis(directions[face]) * angles[..., None], radiance[face])
    tile = probegrid._tile_directions().reshape(-1, 3)
    weights = np.maximum(tile @ directions.reshape(-1, 3).T, 0.0) ** 50.0 * np.tile(angles.reshape(-1), 6)
    flat = distances.reshape(-1)
    mean = (weights @ flat) / weights.sum(axis=1)
    second = (weights @ (flat * flat)) / weights.sum(axis=1)
    return coefficients, np.stack([mean, second], axis=-1).reshape(6, 6, 2)


def test_a_capture_projects_to_what_its_definition_gives():
    rng = np.random.default_rng(5)
    radiance = rng.uniform(0.0, 4.0, (6, 16, 16, 3))
    distances = rng.uniform(0.5, 9.0, (6, 16, 16))
    coefficients, record = reference_projection(radiance, distances)
    assert probegrid.project_cube(radiance) == pytest.approx(coefficients, rel=1e-9, abs=1e-12)
    assert probegrid.project_visibility(distances) == pytest.approx(record, rel=1e-9, abs=1e-12)


def test_a_second_capture_of_a_size_makes_none_of_what_the_size_fixes(monkeypatch):
    """The directions, solid angles and weights of a cube depend on its size alone, so a probe after the first of its size only reads them."""
    radiance, distances = np.ones((6, 16, 16, 3)), np.full((6, 16, 16), 2.0)
    probegrid.bake_capture(radiance, distances)
    made = []
    for owner, name in ((imagebasedlight, 'face_directions'), (probegrid, 'texel_solid_angles'), (probegrid, '_tile_directions')):
        held = getattr(owner, name)
        monkeypatch.setattr(owner, name, lambda *args, _held=held, _name=name, **named: made.append(_name) or _held(*args, **named))
    probegrid.bake_capture(radiance, distances)
    assert made == []


# Probe normalisation ----------------------------------------------------------------------------------

def test_a_grid_as_bright_as_the_probe_or_brighter_leaves_the_reflection_alone():
    probe = np.array([0.4, 0.4, 0.4])
    assert probegrid.specular_normalisation(probe, probe) == pytest.approx(1.0)
    assert probegrid.specular_normalisation(probe * 3.0, probe) == pytest.approx(1.0)


def test_a_dark_corner_reflects_in_proportion_to_the_light_the_grid_knows_there():
    probe = np.array([1.0, 1.0, 1.0])
    assert probegrid.specular_normalisation(probe * 0.25, probe) == pytest.approx(0.25)
    assert probegrid.specular_normalisation(np.zeros(3), probe) == pytest.approx(0.0)


def test_the_ratio_is_of_luminance_not_of_each_channel():
    probe = np.array([0.5, 0.5, 0.5])
    grid_light = np.array([0.0, 0.25, 0.0])           # luminance 0.7152 * 0.25 against 0.5
    assert probegrid.specular_normalisation(grid_light, probe) == pytest.approx(0.7152 * 0.25 / 0.5)


def test_coverage_eases_the_factor_in():
    probe, dark = np.ones(3), np.zeros(3)
    assert probegrid.specular_normalisation(dark, probe, 0.0) == pytest.approx(1.0)
    assert probegrid.specular_normalisation(dark, probe, 0.25) == pytest.approx(0.75)


def test_the_light_of_local_lights_counts_with_the_grids():
    probe, dark = np.ones(3), np.full(3, 0.25)
    assert probegrid.specular_normalisation(dark, probe, direct=np.full(3, 0.5)) == pytest.approx(0.75)
    assert probegrid.specular_normalisation(dark, probe, direct=np.full(3, 2.0)) == pytest.approx(1.0)
    many = probegrid.specular_normalisation(np.zeros((2, 3)), np.ones((2, 3)), direct=np.array([[0.1] * 3, [0.4] * 3]))
    assert many == pytest.approx([0.1, 0.4])


def test_a_probe_with_no_light_of_its_own_is_left_alone_and_many_rows_are_read_at_once():
    assert probegrid.specular_normalisation(np.ones(3), np.zeros(3)) == pytest.approx(1.0)
    many = probegrid.specular_normalisation(np.array([[0.5, 0.5, 0.5], [2.0, 2.0, 2.0]]), np.ones((2, 3)))
    assert many == pytest.approx([0.5, 1.0])


# Probes inside solids ----------------------------------------------------------------------------------

def box_triangles(half, inward=False):
    """``(triangles, facing)`` of a closed box about the origin, its faces looking out (or in, for a room)."""
    triangles, facing = [], []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            u, v = [a for a in range(3) if a != axis]
            corners = []
            for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                point = np.zeros(3)
                point[axis], point[u], point[v] = sign * half[axis], du * half[u], dv * half[v]
                corners.append(point)
            out = np.zeros(3)
            out[axis] = sign
            for a, b, c in ((0, 1, 2), (0, 2, 3)):
                triangles.append([corners[a], corners[b], corners[c]])
                facing.append(-out if inward else out)
    return np.array(triangles), np.array(facing)


def test_a_probe_inside_a_wall_is_buried():
    triangles, facing = box_triangles(np.array([0.5, 3.0, 4.0]))
    found = probegrid.buried_probes(np.array([[0.1, 0.0, 0.0], [3.0, 0.0, 0.0], [-0.6, 1.0, 0.0]]), triangles, facing, reach=20.0)
    assert found.tolist() == [True, False, False]


def test_a_probe_in_a_closed_room_is_not_buried():
    triangles, facing = box_triangles(np.array([3.0, 3.0, 3.0]), inward=True)
    found = probegrid.buried_probes(np.array([[0.0, 0.0, 0.0], [2.9, -2.9, 0.0]]), triangles, facing, reach=20.0)
    assert found.tolist() == [False, False]


def test_with_nothing_about_no_probe_is_buried():
    found = probegrid.buried_probes(np.zeros((2, 3)), np.zeros((0, 3, 3)), np.zeros((0, 3)), reach=20.0)
    assert found.tolist() == [False, False]


def test_probes_counted_captured_are_not_wanted_until_they_age():
    grid, plan = schedule(per_frame=3, max_age=4)
    plan.captured([0, 1, 2])
    assert plan.batch(camera=(0.1, 0.0, 0.0)) == [3, 4, 5]
    plan.captured(range(6, 10))
    assert plan.pending == 0


SPINNING_CHECK = """
import time

import numpy as np

from OpenGLContext.passes import probegrid

faces = np.random.default_rng(1).random((6, 64, 64, 3), dtype='f4')
distances = np.random.default_rng(2).random((6, 64, 64), dtype='f4') * 5.0
probegrid.bake_capture(faces, distances)
cpu, wall = time.process_time(), time.perf_counter()
for _ in range(20):
    probegrid.bake_capture(faces, distances)
    time.sleep(0.05)
print((time.process_time() - cpu) / (time.perf_counter() - wall))
"""


def test_a_capture_does_not_leave_threads_spinning_after_it():
    """A matrix product of this size wakes the BLAS threads, which then spin and use a core each for as long as captures keep coming.

    The process's CPU time is the measure, so it is taken in a process of its own: threads that earlier tests left running would count.
    """
    import subprocess
    import sys
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(entry for entry in sys.path if entry))
    answer = subprocess.run([sys.executable, '-c', SPINNING_CHECK], capture_output=True, text=True, env=environment, check=True, timeout=120)
    assert float(answer.stdout.split()[-1]) < 1.5


def test_a_batch_may_be_cut_short_of_the_budget_and_never_to_nothing():
    grid, plan = schedule(per_frame=3)
    assert plan.batch(camera=(0.1, 0.0, 0.0), limit=1) == [0]
    assert plan.batch(camera=(0.1, 0.0, 0.0), limit=0) == [1]
    assert plan.batch(camera=(0.1, 0.0, 0.0), limit=9) == [2, 3, 4]


def test_probes_never_captured_come_before_those_that_are_only_due_by_their_age():
    grid, plan = schedule(per_frame=1, max_age=2)
    first = [plan.batch(camera=(0.0, 0.0, 0.0))[0] for _ in range(10)]
    assert first == list(range(10))


@pytest.mark.parametrize('solid,probes,expected', [
    (True, [[0.0, 0.0, 0.0]], [True]),                              # a solid, whatever it holds
    (False, [[0.0, 0.0, 0.0], [2.0, -2.0, 2.0]], [False, False]),   # a room with its normals out, the grid in it
    (False, [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [6.0, 0.0, 0.0]], [True, False, False]),  # a body standing in the grid
])
def test_a_grid_in_a_two_sided_room_keeps_its_probes(solid, probes, expected):
    """A room exported with double-sided walls, their normals pointing out, has no inside to be buried in."""
    from OpenGLContext.passes import probegridbake
    from OpenGLContext.scenegraph.basenodes import Appearance, Group, Shape
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    triangles, facing = box_triangles(np.array([3.0, 3.0, 3.0]))
    mesh = PBRMesh(positions=triangles.reshape(-1, 3).astype('f'), normals=np.repeat(facing, 3, axis=0).astype('f'), solid=solid)
    scene = Group(children=[Shape(geometry=mesh, appearance=Appearance())])
    found = probegridbake.buried_in(scene, np.array(probes), reach=20.0)
    assert found.tolist() == expected
